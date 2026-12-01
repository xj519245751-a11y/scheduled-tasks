#!/usr/bin/env python3
"""Explainable, research-only second-stage review for original V2 events.

Consumes v2_stage2_provisional_scores.csv. It deliberately does not emit A/B/C
or trading instructions: the historical A/B/C prototype did not validate.
"""
import csv, json, math, os
from collections import Counter

INPUT = "v2_stage2_provisional_scores.csv"
OUT = "v2_stage2_review"
MIN_BARS = 55
ATR_ROOM_TIGHT = 0.8
EXTENDED_ATR = 2.5
MODERATELY_EXTENDED_ATR = 1.5
MIN_GROSS_RR = 1.5


def number(row, key):
    try:
        value = float(row.get(key, ""))
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def same_direction_trend(value, direction):
    return value == ("BULL" if direction == "LONG" else "BEAR")


def evaluate(row):
    reasons, risks, missing = [], [], []
    result = dict(row)
    direction = row.get("direction", "")
    if row.get("status") != "OK":
        result.update(review_status="DATA_INSUFFICIENT", decision="REJECT_DATA",
                      reasons="原始特征计算未成功", risk_flags="SOURCE_FEATURE_ERROR",
                      missing_fields="source_status")
        return result
    if direction not in ("LONG", "SHORT"):
        result.update(review_status="DATA_INSUFFICIENT", decision="REJECT_DATA",
                      reasons="方向字段无效", risk_flags="INVALID_DIRECTION",
                      missing_fields="direction")
        return result

    # Gate 1: point-in-time feature completeness. Missing history is never
    # silently converted into a neutral or favorable score.
    for tf in ("1h", "4h", "1d"):
        bars = number(row, f"{tf}_bars")
        trend = row.get(f"{tf}_trend", "INSUFFICIENT")
        if bars is None or bars < MIN_BARS or trend == "INSUFFICIENT":
            missing.append(f"{tf}_history")
    if missing:
        result.update(review_status="DATA_INSUFFICIENT", decision="REJECT_DATA",
                      reasons="至少一个周期缺少足够的历史K线",
                      risk_flags="INSUFFICIENT_LOOKBACK", missing_fields=";".join(missing))
        return result

    # Gate 2: multi-timeframe structure. Higher timeframe is contextual;
    # disagreement is surfaced, not hidden by a weighted average.
    trend_matches = {tf: same_direction_trend(row.get(f"{tf}_trend"), direction)
                     for tf in ("1d", "4h", "1h")}
    aligned = sum(bool(v) for v in trend_matches.values())
    opposed = [tf for tf, ok in trend_matches.items()
               if not ok and row.get(f"{tf}_trend") in ("BULL", "BEAR")]
    if trend_matches["1d"] and trend_matches["4h"]:
        reasons.append("1D与4H结构同向")
        structure = "ALIGNED"
    elif trend_matches["1d"] or trend_matches["4h"]:
        reasons.append("高周期结构部分同向，周期之间仍有分歧")
        structure = "MIXED"
    else:
        reasons.append("1D与4H均未确认信号方向")
        structure = "OPPOSED" if len(opposed) >= 2 else "MIXED"
    if opposed:
        risks.append("TREND_CONFLICT_" + "_".join(opposed).upper())

    # Gate 3: MACD histogram direction and slope on H4/H1.
    sign = 1 if direction == "LONG" else -1
    momentum_states = []
    for tf in ("4h", "1h"):
        hist = number(row, f"{tf}_macd_hist")
        prev = number(row, f"{tf}_macd_hist_prev")
        if hist is None or prev is None:
            missing.append(f"{tf}_macd")
            continue
        hist_sign = 1 if hist > 0 else (-1 if hist < 0 else 0)
        if hist_sign != sign:
            momentum_states.append("OPPOSED")
            risks.append(f"{tf.upper()}_MACD_OPPOSED")
        else:
            improving = (hist > prev) if sign == 1 else (hist < prev)
            momentum_states.append("IMPROVING" if improving else "WEAKENING")
            if improving:
                reasons.append(f"{tf.upper()} MACD柱体朝信号方向改善")
            else:
                risks.append(f"{tf.upper()}_MOMENTUM_WEAKENING")
    if "OPPOSED" in momentum_states:
        momentum = "OPPOSED"
    elif momentum_states and all(x == "IMPROVING" for x in momentum_states):
        momentum = "IMPROVING"
    elif momentum_states:
        momentum = "MIXED_OR_WEAKENING"
    else:
        momentum = "NOT_ASSESSABLE"

    # Volume: use the instrument's own trailing baseline, not absolute volume.
    vol_ratio = number(row, "1h_vol_ratio20")
    if vol_ratio is None:
        missing.append("1h_volume_ratio")
        volume_state = "NOT_ASSESSABLE"
    elif vol_ratio >= 1.5:
        volume_state = "EXPANDING"
        reasons.append("1H成交额高于自身20根均值的1.5倍")
    elif vol_ratio < 0.6:
        volume_state = "THIN"
        risks.append("LOW_PARTICIPATION")
    else:
        volume_state = "NORMAL"

    # Location/extension is measured in ATR units and direction-adjusted.
    ext = number(row, "1h_dist_ema20_atr")
    if ext is None:
        missing.append("1h_ema20_atr_distance")
        location = "NOT_ASSESSABLE"
    else:
        directional_ext = ext * sign
        if directional_ext > EXTENDED_ATR:
            location = "OVEREXTENDED"
            risks.append("PRICE_OVEREXTENDED_GT_2_5_ATR")
        elif directional_ext > MODERATELY_EXTENDED_ATR:
            location = "EXTENDED"
            risks.append("PRICE_EXTENDED_GT_1_5_ATR")
        elif directional_ext < -1.0:
            location = "DEEP_COUNTER_MOVE"
            risks.append("PRICE_MORE_THAN_1_ATR_AGAINST_DIRECTION_FROM_EMA20")
        else:
            location = "NOT_EXTREME"

    # Structure room and gross R/R. Gross R/R is diagnostic only; no fee,
    # slippage or funding assumption is silently invented.
    room_key = "4h_room_to_resistance_atr" if direction == "LONG" else "4h_room_to_support_atr"
    room_atr = number(row, room_key)
    atr = number(row, "4h_atr14")
    close = number(row, "4h_close")
    stop = number(row, "research_structure_stop_reference")
    room_state = "NOT_ASSESSABLE"
    gross_rr = None
    if room_atr is not None:
        if room_atr < ATR_ROOM_TIGHT:
            room_state = "TIGHT"
            risks.append("STRUCTURE_ROOM_LT_0_8_ATR")
        else:
            room_state = "AVAILABLE"
            reasons.append("前方结构空间不少于0.8个4H ATR")
    else:
        missing.append("4h_structure_room")

    if close is not None and stop is not None and atr is not None and atr > 0:
        valid_stop = stop < close if direction == "LONG" else stop > close
        risk_distance = abs(close - stop)
        if valid_stop and risk_distance > 0:
            room_price = (room_atr * atr) if room_atr is not None else None
            if room_price is not None:
                gross_rr = room_price / risk_distance
                if gross_rr < MIN_GROSS_RR:
                    risks.append("GROSS_STRUCTURE_RR_BELOW_1_5")
                else:
                    reasons.append("按20根4H结构参考位估算的毛空间/风险比达到1.5")
        else:
            risks.append("INVALID_STRUCTURE_STOP_REFERENCE")
    else:
        missing.append("structure_risk_inputs")

    # BTC/ETH regime is contextual. Mixed regime is not treated as a veto.
    regime_key = "market_4h"
    regime = row.get(regime_key, "MIXED")
    supportive = regime == ("RISK_ON" if direction == "LONG" else "RISK_OFF")
    adverse = regime == ("RISK_OFF" if direction == "LONG" else "RISK_ON")
    if supportive:
        reasons.append("BTC/ETH 4H环境支持信号方向")
    elif adverse:
        risks.append("BTC_ETH_4H_HEADWIND")

    if str(row.get("opposing_v2_24h", "")).lower() in ("true", "1"):
        risks.append("RECENT_OPPOSING_V2_SIGNAL")
    if missing:
        risks.append("SOME_SECONDARY_FEATURES_UNAVAILABLE")

    # Decision labels are review priorities, never buy/sell instructions.
    severe = any(x in risks for x in (
        "PRICE_OVEREXTENDED_GT_2_5_ATR", "INVALID_STRUCTURE_STOP_REFERENCE",
        "GROSS_STRUCTURE_RR_BELOW_1_5", "RECENT_OPPOSING_V2_SIGNAL",
        "TREND_CONFLICT_1D_4H", "LOW_PARTICIPATION"))
    if structure == "OPPOSED" and momentum == "OPPOSED":
        decision = "NO_TRADE_REVIEW"
    elif severe or (momentum == "OPPOSED" and adverse):
        decision = "HIGH_RISK_REVIEW"
    elif structure == "ALIGNED" and momentum == "IMPROVING" and room_state == "AVAILABLE":
        decision = "PRIORITY_REVIEW"
    else:
        decision = "WATCH"

    result.update(
        review_status="REVIEWED",
        decision=decision,
        structure_state=structure,
        trend_aligned_count=aligned,
        momentum_state=momentum,
        volume_state=volume_state,
        location_state=location,
        structure_room_state=room_state,
        gross_structure_rr=round(gross_rr, 3) if gross_rr is not None else "",
        market_4h_context=regime,
        reasons="; ".join(reasons),
        risk_flags="; ".join(sorted(set(risks))),
        missing_fields="; ".join(sorted(set(missing))),
        cost_adjusted_rr="NOT_CALCULATED",
        execution_authorized="NO",
    )
    return result


def main():
    if not os.path.exists(INPUT):
        raise RuntimeError(f"Missing input artifact: {INPUT}")
    with open(INPUT, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise RuntimeError("Input score file is empty; refusing to emit an empty success report")
    # The source file is expected to contain V2 only. Fail closed if a different
    # source appears, rather than accidentally treating BASE as VR.
    sources = {r.get("source", "") for r in rows}
    if sources - {"V2"}:
        raise RuntimeError(f"Unexpected signal sources in V2-only review: {sorted(sources)}")
    reviewed = [evaluate(r) for r in rows]
    fields = sorted({k for r in reviewed for k in r})
    with open(OUT + ".csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(reviewed)
    summary = {
        "input_events": len(rows),
        "reviewed_events": sum(r.get("review_status") == "REVIEWED" for r in reviewed),
        "data_insufficient": sum(r.get("review_status") == "DATA_INSUFFICIENT" for r in reviewed),
        "decisions": dict(Counter(r.get("decision", "") for r in reviewed)),
        "structure_states": dict(Counter(r.get("structure_state", "NOT_ASSESSABLE") for r in reviewed)),
        "momentum_states": dict(Counter(r.get("momentum_state", "NOT_ASSESSABLE") for r in reviewed)),
        "source_scope": sorted(sources),
        "status": "RESEARCH_ONLY_NOT_PRODUCTION_VALIDATED",
        "cost_adjusted_rr": "NOT_CALCULATED",
        "execution_authorized": False,
        "notes": [
            "No A/B/C grade is emitted because the previous provisional grades failed to show stable discrimination.",
            "Gross structure R/R is a diagnostic based on a 20-bar 4H reference, not a validated stop model.",
            "Fees, slippage and funding are not included; cost-adjusted R/R is intentionally not calculated.",
            "This report is an audit/review layer, not an order signal or trading recommendation."
        ]
    }
    with open(OUT + "_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
