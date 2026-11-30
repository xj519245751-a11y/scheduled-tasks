"""Research-only entry/exit comparison using the existing BASE + V2 event file.
No source filters are changed. Uses point-in-time 1H data and conservative OHLC handling.
"""
import json, time
import numpy as np
import pandas as pd
import requests

INPUT = "combined_signal_validation.csv"
OUT = "entry_exit_experiment.csv"
SUMMARY = "entry_exit_experiment_summary.json"
HOLD_HOURS = 72
PULLBACK_WAIT_HOURS = 8
TP_R = 1.5
session = requests.Session()
session.headers.update({"User-Agent": "isolated-entry-exit-research/1.0"})

def get_candles(inst):
    r = session.get("https://www.okx.com/api/v5/market/candles",
                    params={"instId": inst, "bar": "1H", "limit": "300"}, timeout=25)
    r.raise_for_status()
    j = r.json()
    if j.get("code") != "0":
        raise RuntimeError(f"OKX {j.get('code')}: {j.get('msg')}")
    data = []
    for x in j.get("data", []):
        if len(x) >= 9 and x[8] == "1":
            data.append({"ts": int(x[0]), "open": float(x[1]), "high": float(x[2]),
                         "low": float(x[3]), "close": float(x[4])})
    return sorted(data, key=lambda z: z["ts"])

def summarize_trade(candles, entry_i, entry_price, direction, stop_price, method):
    # The supplied stop must be on the loss side of the entry.
    # Do not silently mirror a structurally invalid stop to the opposite side.
    risk = direction * (entry_price - stop_price)
    if not np.isfinite(risk) or risk <= 0:
        return {"method": method, "status": "INVALID_STOP_SIDE"}
    tp = entry_price + direction * TP_R * risk
    stop = stop_price
    future = candles[entry_i:entry_i + HOLD_HOURS]
    if len(future) < HOLD_HOURS:
        return {"method": method, "status": "INCOMPLETE_72H", "bars": len(future)}
    for k, c in enumerate(future):
        if direction == 1:
            hit_tp, hit_sl = c["high"] >= tp, c["low"] <= stop
        else:
            hit_tp, hit_sl = c["low"] <= tp, c["high"] >= stop
        if hit_tp and hit_sl:
            return {"method": method, "status": "AMBIGUOUS_SAME_1H_BAR", "bars": k+1}
        if hit_tp:
            return {"method": method, "status": "TP_FIRST", "r_multiple": TP_R,
                    "bars": k+1, "exit_price": tp}
        if hit_sl:
            return {"method": method, "status": "SL_FIRST", "r_multiple": -1.0,
                    "bars": k+1, "exit_price": stop}
    exit_price = future[-1]["close"]
    return {"method": method, "status": "TIME_EXIT_72H",
            "r_multiple": direction * (exit_price-entry_price)/risk,
            "bars": HOLD_HOURS, "exit_price": exit_price}

def point_in_time_levels(candles, signal_ms):
    closed = [c for c in candles if c["ts"] + 3600000 <= signal_ms]
    if len(closed) < 30:
        return None
    closes = pd.Series([c["close"] for c in closed], dtype="float64")
    ema20 = float(closes.ewm(span=20, adjust=False).mean().iloc[-1])
    swing = closed[-12:]
    swing_low = min(c["low"] for c in swing)
    swing_high = max(c["high"] for c in swing)
    return {"ema20": ema20, "swing_low": swing_low, "swing_high": swing_high,
            "closed_bars": len(closed)}

def run_one(row, candles):
    signal_ms = int(pd.Timestamp(row["entry_observed_utc"]).timestamp()*1000)
    direction = 1 if row["direction"] == "LONG" else -1
    levels = point_in_time_levels(candles, signal_ms)
    if levels is None:
        return []
    first_i = next((i for i,c in enumerate(candles) if c["ts"] >= signal_ms), None)
    if first_i is None:
        return []
    # 1) Immediate market entry at the next 1H candle open.
    direct = candles[first_i]
    direct_price = direct["open"]
    atr_pct = pd.to_numeric(pd.Series([row.get("4h_atr14_pct")]), errors="coerce").iloc[0]
    outputs = []
    if pd.notna(atr_pct) and atr_pct > 0:
        atr_stop = direct_price * (1 - direction * float(atr_pct)/100)
        trade = summarize_trade(candles, first_i, direct_price, direction, atr_stop,
                                "DIRECT_ATR_1R")
        if trade:
            outputs.append(trade)
    structure_stop = levels["swing_low"] if direction == 1 else levels["swing_high"]
    trade = summarize_trade(candles, first_i, direct_price, direction, structure_stop,
                            "DIRECT_STRUCTURE_12H")
    if trade:
        outputs.append(trade)
    # 2) Passive pullback limit at the signal-time 1H EMA20. No look-ahead:
    # the EMA is calculated only from 1H candles fully closed before signal time.
    limit_price = levels["ema20"]
    end_i = min(len(candles), first_i + PULLBACK_WAIT_HOURS)
    fill_i = None
    for i in range(first_i, end_i):
        c = candles[i]
        touched = (c["low"] <= limit_price) if direction == 1 else (c["high"] >= limit_price)
        if touched:
            fill_i = i
            break
    if fill_i is not None:
        # Conservative: fill at the limit price, never assume favorable gap improvement.
        if pd.notna(atr_pct) and atr_pct > 0:
            stop = limit_price * (1 - direction * float(atr_pct)/100)
            trade = summarize_trade(candles, fill_i, limit_price, direction, stop,
                                    "EMA20_PULLBACK_ATR_1R")
            if trade:
                outputs.append(trade)
        trade = summarize_trade(candles, fill_i, limit_price, direction, structure_stop,
                                "EMA20_PULLBACK_STRUCTURE_12H")
        if trade:
            outputs.append(trade)
    else:
        outputs.append({"method": "EMA20_PULLBACK", "status": "NO_FILL_8H", "bars": end_i-first_i})
    common = {"source": row["source"], "symbol": row["symbol"], "direction": row["direction"],
              "signal_type": row.get("signal_type",""), "job_id": row.get("job_id",""),
              "signal_time": row["entry_observed_utc"], "ema20_limit": limit_price,
              "structure_low": levels["swing_low"], "structure_high": levels["swing_high"]}
    return [dict(common, **x) for x in outputs]

def main():
    df = pd.read_csv(INPUT)
    df = df[(df["status"] == "OK") & df["entry_observed_utc"].notna()].copy()
    all_rows = []
    for n, symbol in enumerate(sorted(df["symbol"].unique()), 1):
        inst = symbol + "-USDT-SWAP"
        subset = df[df["symbol"] == symbol]
        try:
            candles = get_candles(inst)
            for _, row in subset.iterrows():
                all_rows.extend(run_one(row, candles))
            print(f"[{n}/{df.symbol.nunique()}] {symbol}: {len(candles)} closed 1H bars")
        except Exception as exc:
            print(f"{symbol}: DATA_ERROR {str(exc)[:160]}")
        time.sleep(0.08)
    result = pd.DataFrame(all_rows)
    result.to_csv(OUT, index=False, encoding="utf-8-sig")
    summary = {"methodology": {
        "entry": "next 1H open vs passive signal-time 1H EMA20 touch within 8 bars",
        "stops": "1x signal-time 4H ATR14% vs previous 12 fully closed 1H bars swing",
        "target": "1.5R; maximum holding period 72 complete 1H bars",
        "same_bar": "TP and SL touched in the same 1H bar is marked ambiguous",
        "costs": "fees, slippage and funding excluded; not a production backtest",
        "limits": "OHLC cannot resolve intrabar ordering; EMA20 pullback is a simple limit-touch model"
    }, "methods": {}}
    if not result.empty:
        for method, g in result.groupby("method"):
            complete = g[g["status"].isin(["TP_FIRST","SL_FIRST","TIME_EXIT_72H"])]
            rs = pd.to_numeric(complete.get("r_multiple"), errors="coerce").dropna()
            summary["methods"][method] = {
                "events": int(len(g)), "complete_trades": int(len(rs)),
                "win_rate": round(float((rs > 0).mean()), 4) if len(rs) else None,
                "mean_R": round(float(rs.mean()), 4) if len(rs) else None,
                "median_R": round(float(rs.median()), 4) if len(rs) else None,
                "no_fill": int((g["status"] == "NO_FILL_8H").sum()),
                "ambiguous": int((g["status"] == "AMBIGUOUS_SAME_1H_BAR").sum()),
                "incomplete": int((g["status"] == "INCOMPLETE_72H").sum())
            }
        for source, sg in result.groupby("source"):
            summary.setdefault("by_source", {})[source] = {}
            for method, g in sg.groupby("method"):
                complete = g[g["status"].isin(["TP_FIRST","SL_FIRST","TIME_EXIT_72H"])]
                rs = pd.to_numeric(complete.get("r_multiple"), errors="coerce").dropna()
                summary["by_source"][source][method] = {
                    "n": int(len(rs)), "win_rate": round(float((rs>0).mean()),4) if len(rs) else None,
                    "mean_R": round(float(rs.mean()),4) if len(rs) else None}
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
