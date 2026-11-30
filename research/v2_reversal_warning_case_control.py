#!/usr/bin/env python3
"""V2 reversal-warning case/control test with a fixed 24h outcome horizon.
Research only. Uses actual alert timestamps and complete closed 1H candles.
"""
import json, time
from datetime import datetime, timezone
import pandas as pd
import v2_reversal_early_warning as ew
import v2_historical_validation as base

H1=3600000
HORIZON=24*H1

def iso(ms):
    return datetime.fromtimestamp(ms/1000,tz=timezone.utc).isoformat()

def load_events():
    df=pd.read_csv("v2_entry_exit_backtest.csv")
    df=df[df["source"]=="V2"].copy()
    keys=["source","job_id","symbol","direction","signal_type","reported_utc","feature_asof"]
    df=df.drop_duplicates(subset=keys)
    return df.to_dict("records")

def main():
    events=load_events()
    streaks=[e for e in events if e["signal_type"]=="streak"]
    flips=[e for e in events if e["signal_type"]=="flip"]
    if not streaks: raise RuntimeError("No V2 streak events in backtest output")
    by_symbol={}
    for e in streaks: by_symbol.setdefault(e["symbol"],[]).append(e)
    flip_by_symbol={}
    for e in flips: flip_by_symbol.setdefault(e["symbol"],[]).append(e)
    instruments=base.get("/api/v5/public/instruments",{"instType":"SWAP"})
    live={x["instId"] for x in instruments if x.get("state")=="live"}
    results=[]
    for n,symbol in enumerate(sorted(by_symbol),1):
        inst=symbol+"-USDT-SWAP"
        if inst not in live:
            for e in by_symbol[symbol]:
                results.append({"symbol":symbol,"direction":e["direction"],"signal_utc":e["reported_utc"],"status":"NOT_LIVE_SWAP"})
            continue
        try:
            c1=base.candles(inst,"1H")
            c4=base.candles(inst,"4H")
            last_closed=max((x["ts"]+H1 for x in c1),default=0)
            for e in by_symbol[symbol]:
                start=ew.ms(e["reported_utc"])
                deadline=start+HORIZON
                direction=1 if e["direction"]=="LONG" else -1
                opposing=[f for f in flip_by_symbol.get(symbol,[])
                          if f["direction"]!=e["direction"]
                          and start<ew.ms(f["reported_utc"])<=deadline]
                flip=min(opposing,key=lambda x:ew.ms(x["reported_utc"])) if opposing else None
                reversed_24h=flip is not None
                end=ew.ms(flip["reported_utc"]) if flip else deadline
                common={"symbol":symbol,"rule_version":e.get("rule_version","V2_UNKNOWN"),"job_id":e["job_id"],"direction":e["direction"],
                        "signal_type":"streak","signal_utc":e["reported_utc"],
                        "outcome":"REVERSAL_24H" if reversed_24h else "NO_REVERSAL_24H",
                        "flip_signal_utc":flip["reported_utc"] if flip else "",
                        "hours_to_flip":round((end-start)/H1,3) if flip else ""}
                if not reversed_24h and last_closed<deadline:
                    results.append({**common,"status":"RIGHT_CENSORED_24H"})
                    continue
                if reversed_24h and last_closed<end:
                    results.append({**common,"status":"RIGHT_CENSORED_BEFORE_FLIP"})
                    continue
                snapshots=[]
                for candle in c1:
                    asof=candle["ts"]+H1
                    if asof<=start or asof>=end: continue
                    f1=ew.indicators(c1,asof,H1)
                    f4=ew.indicators(c4,asof,4*H1)
                    if f1["trend"]=="INSUFFICIENT" or f4["trend"]=="INSUFFICIENT": continue
                    snapshots.append({"asof":asof,"h1":f1,"h4":f4})
                if not snapshots:
                    results.append({**common,"status":"NO_POST_ALERT_SNAPSHOT"})
                    continue
                first=snapshots[0]
                base_macd=first["h1"]["macd_sign"]==direction
                base_h1=first["h1"]["trend"]==("BULL" if direction==1 else "BEAR")
                base_h4=first["h4"]["trend"]==("BULL" if direction==1 else "BEAR")
                later=snapshots[1:]
                rsi_deltas=[(x["h1"]["rsi14"]-first["h1"]["rsi14"])*direction for x in later if first["h1"]["rsi14"] is not None and x["h1"]["rsi14"] is not None]
                max_rsi_adverse=max([0.0]+[-z for z in rsi_deltas])
                rsi_hit_5=max_rsi_adverse>=5
                rsi_hit_10=max_rsi_adverse>=10
                rsi_hit_15=max_rsi_adverse>=15
                rsi_hit_5_snapshot=next((x for x in later if first["h1"]["rsi14"] is not None and x["h1"]["rsi14"] is not None and (x["h1"]["rsi14"]-first["h1"]["rsi14"])*direction<=-5),None)
                macd_hit=next((x for x in later if x["h1"]["macd_sign"]==-direction),None) if base_macd else None
                h1_hit=next((x for x in later if x["h1"]["trend"]==("BEAR" if direction==1 else "BULL")),None) if base_h1 else None
                h4_hit=next((x for x in later if x["h4"]["trend"]==("BEAR" if direction==1 else "BULL")),None) if base_h4 else None
                def lead(hit):
                    return round((end-hit["asof"])/H1,3) if hit else ""
                results.append({**common,"status":"OK","snapshots":len(snapshots),
                    "baseline_lag_minutes":round((first["asof"]-start)/60000,2),
                    "baseline_h1_macd_aligned":base_macd,"baseline_h1_trend_aligned":base_h1,
                    "baseline_h4_trend_aligned":base_h4,
                    "max_rsi_adverse_points":round(max_rsi_adverse,3),"rsi_adverse_5":rsi_hit_5,"rsi_adverse_10":rsi_hit_10,"rsi_adverse_15":rsi_hit_15,"rsi_5_lead_hours":lead(rsi_hit_5_snapshot),
                    "h1_macd_flip":macd_hit is not None,"h1_macd_lead_hours":lead(macd_hit),
                    "h1_trend_flip":h1_hit is not None,"h1_trend_lead_hours":lead(h1_hit),
                    "h4_trend_flip":h4_hit is not None,"h4_trend_lead_hours":lead(h4_hit)})
            print(f"[{n}/{len(by_symbol)}] {symbol}: {len(by_symbol[symbol])} streak events")
        except Exception as ex:
            for e in by_symbol[symbol]:
                results.append({"symbol":symbol,"job_id":e["job_id"],"direction":e["direction"],
                    "signal_utc":e["reported_utc"],"status":"DATA_ERROR","error":str(ex)[:160]})
        time.sleep(.06)
    df=pd.DataFrame(results)
    df.to_csv("v2_reversal_warning_case_control.csv",index=False,encoding="utf-8-sig")
    valid=df[df["status"]=="OK"].copy()
    summary={"events":len(df),"valid_events":len(valid),"symbols":int(valid["symbol"].nunique()),
             "status_counts":df["status"].value_counts().to_dict(),
             "outcome_counts":valid["outcome"].value_counts().to_dict(),
             "indicators":{},"method":"Actual alert-time; first complete 1H close after alert; positive outcome = opposite V2 flip within 24h; controls require full 24h follow-up."}
    for label,col in (("H1_RSI_adverse_5","rsi_adverse_5"),("H1_RSI_adverse_10","rsi_adverse_10"),("H1_RSI_adverse_15","rsi_adverse_15"),("H1_MACD_flip","h1_macd_flip"),
                      ("H1_trend_flip","h1_trend_flip"),("H4_trend_flip","h4_trend_flip")):
        flags=valid[col].fillna(False).astype(bool)
        tp=int(((valid.outcome=="REVERSAL_24H") & flags).sum())
        fn=int(((valid.outcome=="REVERSAL_24H") & ~flags).sum())
        fp=int(((valid.outcome=="NO_REVERSAL_24H") & flags).sum())
        tn=int(((valid.outcome=="NO_REVERSAL_24H") & ~flags).sum())
        summary["indicators"][label]={"TP":tp,"FN":fn,"FP":fp,"TN":tn,
            "precision":round(tp/(tp+fp),4) if tp+fp else None,
            "recall":round(tp/(tp+fn),4) if tp+fn else None,
            "specificity":round(tn/(tn+fp),4) if tn+fp else None,
            "false_positive_rate":round(fp/(fp+tn),4) if fp+tn else None}
    summary["baseline_alignment"]={
        "reversal_events_h1_macd_aligned":int(valid.loc[valid.outcome=="REVERSAL_24H","baseline_h1_macd_aligned"].fillna(False).sum()),
        "reversal_events_h1_trend_aligned":int(valid.loc[valid.outcome=="REVERSAL_24H","baseline_h1_trend_aligned"].fillna(False).sum()),
        "reversal_events_h4_trend_aligned":int(valid.loc[valid.outcome=="REVERSAL_24H","baseline_h4_trend_aligned"].fillna(False).sum())}
    with open("v2_reversal_warning_case_control_summary.json","w") as f:
        json.dump(summary,f,ensure_ascii=False,indent=2)
    print(json.dumps(summary,ensure_ascii=False,indent=2))

if __name__=="__main__": main()
