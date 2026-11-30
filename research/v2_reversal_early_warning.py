#!/usr/bin/env python3
"""Point-in-time hourly path study for V2 streak -> opposite flip pairs.
Research-only: does not modify production V2 rules or emit trading instructions.
"""
import os, sys, json, time
from datetime import datetime, timezone
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import v2_historical_validation as base

H1=3600000
H4=4*H1

def ms(value):
    return int(datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()*1000)

def iso(value):
    return datetime.fromtimestamp(value/1000,tz=timezone.utc).isoformat()

def indicators(bars, asof, duration):
    xs=[x for x in bars if x["ts"]+duration<=asof]
    if len(xs)<55:
        return {"bars":len(xs),"trend":"INSUFFICIENT","rsi14":None,"ema20":None,"ema50":None,
                "macd_hist":None,"macd_sign":None,"macd_streak":None,"vol_ratio20":None}
    close=pd.Series([x["close"] for x in xs],dtype="float64")
    delta=close.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    rs=gain/loss.replace(0,float("nan"))
    rsi=float((100-100/(1+rs)).iloc[-1])
    e20=close.ewm(span=20,adjust=False).mean()
    e50=close.ewm(span=50,adjust=False).mean()
    trend="BULL" if close.iloc[-1]>e20.iloc[-1] and e20.iloc[-1]>e50.iloc[-1] else ("BEAR" if close.iloc[-1]<e20.iloc[-1] and e20.iloc[-1]<e50.iloc[-1] else "MIXED")
    macd=close.ewm(span=12,adjust=False).mean()-close.ewm(span=26,adjust=False).mean()
    hist=macd-macd.ewm(span=9,adjust=False).mean()
    hv=hist.tolist()
    sign=1 if hv[-1]>0 else (-1 if hv[-1]<0 else 0)
    streak=0
    for z in reversed(hv):
        s=1 if z>0 else (-1 if z<0 else 0)
        if s!=sign or sign==0: break
        streak+=1
    vols=[float(x.get("vol_quote",0)) for x in xs]
    avg=sum(vols[-20:])/20 if len(vols)>=20 else 0
    return {"bars":len(xs),"trend":trend,"rsi14":round(rsi,3) if pd.notna(rsi) else None,
            "ema20":float(e20.iloc[-1]),"ema50":float(e50.iloc[-1]),
            "macd_hist":float(hv[-1]),"macd_sign":sign,"macd_streak":streak,
            "vol_ratio20":round(vols[-1]/avg,3) if avg>0 else None}

def build_pairs(events):
    rows=[]
    for symbol,group in pd.DataFrame(events).groupby("symbol"):
        es=sorted(group.to_dict("records"),key=lambda x:x["reported_utc"])
        for i,a in enumerate(es):
            if a["signal_type"]!="streak": continue
            for b in es[i+1:]:
                gap=(ms(b["reported_utc"])-ms(a["reported_utc"]))/H1
                if gap>24: break
                if b["signal_type"]=="flip" and b["direction"]!=a["direction"]:
                    rows.append((a,b,gap))
    return rows

def main():
    # Reuse V2 event rows from the preceding entry/exit backtest. The feature
    # timestamp is the workflow start used by that script; this avoids a second
    # full download of all historical GitHub job logs.
    source_df=pd.read_csv("v2_entry_exit_backtest.csv")
    source_df=source_df[source_df["source"]=="V2"].copy()
    dedupe=["source","job_id","symbol","direction","signal_type","reported_utc","feature_asof"]
    source_df=source_df.drop_duplicates(subset=dedupe)
    events=source_df.to_dict("records")
    if not events: raise RuntimeError("No V2 events in v2_entry_exit_backtest.csv; refusing empty result")
    for e in events: e["run_started_utc"]=e["feature_asof"]
    pairs=build_pairs(events)
    if not pairs: raise RuntimeError("No streak-to-opposite-flip pairs; refusing empty result")
    by_symbol={}
    for a,b,gap in pairs:
        by_symbol.setdefault(a["symbol"],[]).append((a,b,gap))
    path_rows=[]; pair_rows=[]
    for n,symbol in enumerate(sorted(by_symbol),1):
        try:
            inst=symbol+"-USDT-SWAP"
            c1=base.candles(inst,"1H")
            c4=base.candles(inst,"4H")
            for pair_no,(a,b,gap) in enumerate(by_symbol[symbol],1):
                # Strict event-time path: only fully closed 1H snapshots after the
                # actual alert/report timestamp and before the opposite alert.
                start=ms(a["reported_utc"])
                end=ms(b["reported_utc"])
                direction=1 if a["direction"]=="LONG" else -1
                snapshots=[]
                for c in c1:
                    asof=c["ts"]+H1
                    if asof<=start or asof>=end: continue
                    f1=indicators(c1,asof,H1)
                    f4=indicators(c4,asof,H4)
                    if f1["trend"]=="INSUFFICIENT" or f4["trend"]=="INSUFFICIENT": continue
                    row={"symbol":symbol,"pair_no":pair_no,"original_direction":a["direction"],
                         "first_rule_version":a.get("rule_version","V2_UNKNOWN"),"flip_rule_version":b.get("rule_version","V2_UNKNOWN"),
                                                  "first_signal_utc":a["reported_utc"],"flip_signal_utc":b["reported_utc"],
                         "snapshot_utc":iso(asof),"hours_until_flip":round((end-asof)/H1,3),
                         "h1_trend":f1["trend"],"h1_rsi14":f1["rsi14"],"h1_macd_hist":f1["macd_hist"],
                         "h1_macd_sign":f1["macd_sign"],"h1_macd_streak":f1["macd_streak"],
                         "h1_vol_ratio20":f1["vol_ratio20"],"h4_trend":f4["trend"],
                         "h4_rsi14":f4["rsi14"],"h4_macd_hist":f4["macd_hist"],
                         "h4_macd_sign":f4["macd_sign"],"h4_macd_streak":f4["macd_streak"],
                         "h4_vol_ratio20":f4["vol_ratio20"]}
                    snapshots.append(row); path_rows.append(row)
                if not snapshots:
                    pair_rows.append({"symbol":symbol,"pair_no":pair_no,"first_rule_version":a.get("rule_version","V2_UNKNOWN"),"flip_rule_version":b.get("rule_version","V2_UNKNOWN"),"status":"INSUFFICIENT_PATH_DATA","gap_hours":round(gap,2)})
                    continue
                first=snapshots[0]
                # Deterioration is defined relative to the original signal direction.
                for r in snapshots:
                    rsi_delta=(r["h1_rsi14"]-first["h1_rsi14"])*direction
                    r["direction_adjusted_h1_rsi_change"]=round(rsi_delta,3)
                    r["h1_macd_against_original"]=r["h1_macd_sign"]==-direction
                    r["h1_trend_against_original"]=r["h1_trend"]==("BEAR" if direction==1 else "BULL")
                    r["h4_trend_against_original"]=r["h4_trend"]==("BEAR" if direction==1 else "BULL")
                def first_cross(test):
                    hit=next((r for r in snapshots if test(r)),None)
                    return hit
                # A warning is only counted as an early transition if the
                # first available post-scan snapshot was aligned with the original
                # signal. If already opposite at baseline, report that separately;
                # never mislabel it as an early warning.
                first_directional = snapshots[0]
                baseline = {
                    "h1_macd_aligned": first_directional["h1_macd_sign"] == direction,
                    "h1_trend_aligned": first_directional["h1_trend"] == ("BULL" if direction==1 else "BEAR"),
                    "h4_trend_aligned": first_directional["h4_trend"] == ("BULL" if direction==1 else "BEAR"),
                }
                later = snapshots[1:]
                def first_later(test):
                    return next((r for r in later if test(r)),None)
                checks={
                    "h1_rsi_adverse_5":first_later(lambda r:(r["h1_rsi14"]-first_directional["h1_rsi14"])*direction<=-5),
                    "h1_macd_sign_flip":first_later(lambda r:r["h1_macd_sign"]==-direction) if baseline["h1_macd_aligned"] else None,
                    "h1_trend_flip":first_later(lambda r:r["h1_trend"]==("BEAR" if direction==1 else "BULL")) if baseline["h1_trend_aligned"] else None,
                    "h4_trend_flip":first_later(lambda r:r["h4_trend"]==("BEAR" if direction==1 else "BULL")) if baseline["h4_trend_aligned"] else None,
                }
                summary={"symbol":symbol,"pair_no":pair_no,"original_direction":a["direction"],
                         "first_signal_utc":a["reported_utc"],"flip_signal_utc":b["reported_utc"],
                         "gap_hours":round(gap,3),"snapshots":len(snapshots),
                                                  "baseline_lag_minutes":round((ms(first_directional["snapshot_utc"])-start)/60000,2),
                         "initial_h1_rsi":first_directional["h1_rsi14"],"last_h1_rsi":snapshots[-1]["h1_rsi14"],
                         "initial_h4_rsi":first_directional["h4_rsi14"],"last_h4_rsi":snapshots[-1]["h4_rsi14"],
                         "h1_macd_aligned_at_baseline":baseline["h1_macd_aligned"],
                         "h1_trend_aligned_at_baseline":baseline["h1_trend_aligned"],
                         "h4_trend_aligned_at_baseline":baseline["h4_trend_aligned"]}
                for name,hit in checks.items():
                    summary[name+"_seen"]=bool(hit)
                    summary[name+"_lead_hours"]=round(hit["hours_until_flip"],2) if hit else None
                    summary[name+"_already_against_at_baseline"]=(
                        name=="h1_macd_sign_flip" and not baseline["h1_macd_aligned"] or
                        name=="h1_trend_flip" and not baseline["h1_trend_aligned"] or
                        name=="h4_trend_flip" and not baseline["h4_trend_aligned"])
                pair_rows.append(summary)
            print(f"[{n}/{len(by_symbol)}] {symbol}: {len(by_symbol[symbol])} reversal pairs")
        except Exception as exc:
            pair_rows.append({"symbol":symbol,"status":"DATA_ERROR","error":str(exc)[:180]})
        time.sleep(.08)
    pd.DataFrame(path_rows).to_csv("v2_reversal_early_warning_path.csv",index=False,encoding="utf-8-sig")
    p=pd.DataFrame(pair_rows)
    p.to_csv("v2_reversal_early_warning_pairs.csv",index=False,encoding="utf-8-sig")
    valid=p[p.get("status",pd.Series(index=p.index,dtype=object)).isna()] if "status" in p else p
    metrics={}
    for c in ("h1_rsi_adverse_5_seen","h1_macd_sign_flip_seen","h1_trend_flip_seen","h4_trend_flip_seen"):
        if c in valid: metrics[c]={"pairs":int(valid[c].notna().sum()),"count":int(valid[c].fillna(False).astype(bool).sum())}
    with open("v2_reversal_early_warning_summary.json","w") as f:
        json.dump({"pair_count":len(pairs),"symbols":len(by_symbol),"valid_pairs":len(valid),
                   "warning_metrics":metrics},f,ensure_ascii=False,indent=2)
    print(json.dumps({"pair_count":len(pairs),"symbols":len(by_symbol),"warning_metrics":metrics},ensure_ascii=False,indent=2))

if __name__=="__main__": main()
