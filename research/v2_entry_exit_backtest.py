#!/usr/bin/env python3
"""V2-only, point-in-time 1H entry/exit research backtest. Never changes production filters."""
import os, sys, csv, json, time
from datetime import datetime, timezone
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import v2_historical_validation as base

HORIZON_H=72
PULLBACK_WAIT_H=8
TP_R=1.5
OUT="v2_entry_exit_backtest"

def ms(dt):
    return int(datetime.fromisoformat(dt.replace("Z","+00:00")).timestamp()*1000)

def feat(c1,c4,asof):
    h1=[x for x in c1 if x["ts"]+3600000<=asof]
    h4=[x for x in c4 if x["ts"]+14400000<=asof]
    if len(h1)<30 or len(h4)<20: return None
    close1=[x["close"] for x in h1]
    ema20=float(pd.Series(close1).ewm(span=20,adjust=False).mean().iloc[-1])
    tr=[]
    for i,x in enumerate(h4):
        prev=h4[i-1]["close"] if i else x["close"]
        tr.append(max(x["high"]-x["low"],abs(x["high"]-prev),abs(x["low"]-prev)))
    atr=float(pd.Series(tr).rolling(14).mean().iloc[-1])
    prior=h1[-12:]
    return {"ema20_1h":ema20,"atr14_4h":atr,
            "struct_low_12":min(x["low"] for x in prior),
            "struct_high_12":max(x["high"] for x in prior),
            "closed_1h_bars":len(h1),"closed_4h_bars":len(h4)}

def fill_price(c,limit,direction):
    # Conservative limit fill; favorable opening gaps receive the opening price.
    if direction=="LONG":
        if c["open"]<=limit: return c["open"] if c["low"]<=c["open"] else None
        return limit if c["low"]<=limit else None
    if c["open"]>=limit: return c["open"] if c["high"]>=c["open"] else None
    return limit if c["high"]>=limit else None

def simulate(candles,entry_i,entry,stop,direction,scenario,skip_entry_bar=False):
    risk=entry-stop if direction=="LONG" else stop-entry
    if risk<=0: return {"status":"INVALID_STOP","entry":entry,"stop":stop}
    target=entry+(TP_R*risk if direction=="LONG" else -TP_R*risk)
    # A passive EMA20 limit may fill intrabar. Its fill candle contains price
    # action from before the fill, so exclude that entire candle to avoid look-ahead.
    future_start=entry_i+(1 if skip_entry_bar else 0)
    future=candles[future_start:future_start+HORIZON_H]
    if not future: return {"status":"NO_FUTURE","entry":entry,"stop":stop}
    for j,c in enumerate(future):
        if direction=="LONG":
            hit_sl=c["low"]<=stop; hit_tp=c["high"]>=target
        else:
            hit_sl=c["high"]>=stop; hit_tp=c["low"]<=target
        if hit_sl and hit_tp:
            return {"status":"AMBIGUOUS_SAME_BAR","entry":entry,"stop":stop,"target":target,"bars_to_exit":j+1}
        if hit_sl:
            return {"status":"SL","entry":entry,"stop":stop,"target":target,"bars_to_exit":j+1,"R":-1.0}
        if hit_tp:
            return {"status":"TP","entry":entry,"stop":stop,"target":target,"bars_to_exit":j+1,"R":TP_R}
    if len(future)<HORIZON_H:
        return {"status":"INCOMPLETE_72H","entry":entry,"stop":stop,"target":target,"bars_to_exit":len(future)}
    last=future[-1]["close"]
    pnl=(last-entry) if direction=="LONG" else (entry-last)
    return {"status":"TIME_EXIT_72H","entry":entry,"stop":stop,"target":target,"bars_to_exit":HORIZON_H,"R":pnl/risk}

def main():
    token=os.environ.get("GH_READ_TOKEN")
    if not token: raise RuntimeError("GH_READ_TOKEN missing")
    events=[e for e in base.parse_events() if e.get("source")=="V2"]
    if not events: raise RuntimeError("No V2 events parsed; refusing empty report")
    jobs=sorted({e["job_id"] for e in events})
    starts={j:base.run_start_for_job(j) for j in jobs}
    for e in events: e["feature_asof"]=starts[e["job_id"]].isoformat()
    instruments=base.get("/api/v5/public/instruments",{"instType":"SWAP"})
    live={x["instId"]:x for x in instruments if x.get("state")=="live"}
    out=[]
    for n,symbol in enumerate(sorted({e["symbol"] for e in events}),1):
        inst=symbol+"-USDT-SWAP"
        es=[e for e in events if e["symbol"]==symbol]
        if inst not in live:
            for e in es: out.append({**e,"scenario":"ALL","status":"NOT_LIVE_SWAP"})
            continue
        try:
            c1=base.candles(inst,"1H"); c4=base.candles(inst,"4H")
            for e in es:
                asof=ms(e["feature_asof"]); signal=ms(e["reported_utc"])
                f=feat(c1,c4,asof)
                common={k:e.get(k) for k in ("source","rule_version","job_id","symbol","direction","signal_type","reported_utc","feature_asof")}
                if not f:
                    out.append({**common,"scenario":"ALL","status":"INSUFFICIENT_PRE_SIGNAL_DATA"}); continue
                direction=e["direction"]
                # A: immediate next 1H open; C: limit at the last closed 1H EMA20.
                future_idx=[i for i,c in enumerate(c1) if c["ts"]>=signal]
                if not future_idx:
                    out.append({**common,"scenario":"ALL","status":"NO_POST_SIGNAL_CANDLE"}); continue
                first=future_idx[0]
                # ATR distance is always positive; direction is applied only when
                # converting the distance into an absolute stop price.
                stops={
                    "ATR": f["atr14_4h"],
                    "STRUCTURE": f["struct_low_12"] if direction=="LONG" else f["struct_high_12"]
                }
                for entry_name in ("IMMEDIATE","EMA20_RETEST"):
                    if entry_name=="IMMEDIATE":
                        ei=first; entry=c1[ei]["open"]
                    else:
                        ei=None; entry=None
                        for j in future_idx:
                            if c1[j]["ts"]>=signal+PULLBACK_WAIT_H*3600000: break
                            entry=fill_price(c1[j],f["ema20_1h"],direction)
                            if entry is not None: ei=j; break
                        if ei is None:
                            for stop_name in ("ATR","STRUCTURE"):
                                out.append({**common,**f,"scenario":entry_name+"_"+stop_name,"status":"NOT_FILLED"})
                            continue
                    for stop_name,stop_val in stops.items():
                        if stop_name=="ATR":
                            stop=entry-stop_val if direction=="LONG" else entry+stop_val
                        else:
                            stop=stop_val
                        result=simulate(c1,ei,entry,stop,direction,entry_name+"_"+stop_name,
                                        skip_entry_bar=(entry_name=="EMA20_RETEST"))
                        out.append({**common,**f,"scenario":entry_name+"_"+stop_name,**result,
                                    "entry_utc":datetime.fromtimestamp(c1[ei]["ts"]/1000,tz=timezone.utc).isoformat(),
                                    "entry_delay_minutes":round((c1[ei]["ts"]-signal)/60000,2),
                                    "risk_pct":round(abs(entry-stop)/entry*100,4) if entry else None})
            print(f"[{n}] {symbol}: {len(es)} V2 events")
        except Exception as ex:
            for e in es: out.append({**e,"scenario":"ALL","status":"DATA_ERROR:"+str(ex)[:120]})
            print(f"{symbol}: {ex}")
        time.sleep(.06)
    df=pd.DataFrame(out)
    df.to_csv(OUT+".csv",index=False,encoding="utf-8-sig")
    summary=[]
    for scenario,g in df.groupby("scenario",dropna=False):
        filled=g[~g["status"].isin(["NOT_FILLED","NOT_LIVE_SWAP","NO_POST_SIGNAL_CANDLE","INSUFFICIENT_PRE_SIGNAL_DATA"])]
        valid=filled[filled["status"].isin(["TP","SL","TIME_EXIT_72H"])]
        r=pd.to_numeric(valid.get("R"),errors="coerce").dropna()
        summary.append({"scenario":scenario,"events":len(g),"filled_or_attempted":len(filled),
                        "not_filled":int((g["status"]=="NOT_FILLED").sum()),
                        "valid_completed_trades":len(r),
                        "TP":int((valid["status"]=="TP").sum()),"SL":int((valid["status"]=="SL").sum()),
                        "ambiguous":int((g["status"]=="AMBIGUOUS_SAME_BAR").sum()),
                        "incomplete":int((g["status"]=="INCOMPLETE_72H").sum()),
                        "mean_R":round(r.mean(),4) if len(r) else None,
                        "win_rate":round((r>0).mean(),4) if len(r) else None})
    pd.DataFrame(summary).to_csv(OUT+"_summary.csv",index=False,encoding="utf-8-sig")
    with open(OUT+"_summary.json","w") as f: json.dump(summary,f,ensure_ascii=False,indent=2)
    print(json.dumps(summary,ensure_ascii=False,indent=2))

if __name__=="__main__": main()
