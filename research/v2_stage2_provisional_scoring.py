#!/usr/bin/env python3
"""Research-only provisional A/B/C second-stage scoring for original V2 signals.
Uses only candles fully closed at workflow-start feature timestamp. Does not alter V2.
"""
import os, sys, json, time
from datetime import datetime, timezone
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import v2_historical_validation as base

H1=3600000
DUR={"1h":H1,"4h":4*H1,"1d":24*H1}

def ms(s):
    return int(datetime.fromisoformat(s.replace("Z","+00:00")).timestamp()*1000)

def calc(bars, asof, duration):
    xs=[x for x in bars if x["ts"]+duration<=asof]
    if len(xs)<55:
        return {"bars":len(xs),"trend":"INSUFFICIENT"}
    c=pd.Series([x["close"] for x in xs],dtype="float64")
    e20=c.ewm(span=20,adjust=False).mean()
    e50=c.ewm(span=50,adjust=False).mean()
    delta=c.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    rs=gain/loss.replace(0,float("nan"))
    rsi=float((100-100/(1+rs)).iloc[-1])
    macd=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
    hist=macd-macd.ewm(span=9,adjust=False).mean()
    hv=float(hist.iloc[-1]); prev=float(hist.iloc[-2])
    sign=1 if hv>0 else (-1 if hv<0 else 0)
    trend="BULL" if c.iloc[-1]>e20.iloc[-1] and e20.iloc[-1]>e50.iloc[-1] else ("BEAR" if c.iloc[-1]<e20.iloc[-1] and e20.iloc[-1]<e50.iloc[-1] else "MIXED")
    tr=[]
    for i,x in enumerate(xs):
        pc=xs[i-1]["close"] if i else x["close"]
        tr.append(max(x["high"]-x["low"],abs(x["high"]-pc),abs(x["low"]-pc)))
    atr=float(pd.Series(tr).rolling(14).mean().iloc[-1])
    vols=[float(x.get("vol_quote",0)) for x in xs]
    avg=sum(vols[-20:])/20
    vratio=vols[-1]/avg if avg>0 else None
    support=min(x["low"] for x in xs[-20:])
    resistance=max(x["high"] for x in xs[-20:])
    last=float(c.iloc[-1])
    return {"bars":len(xs),"trend":trend,"close":last,"ema20":float(e20.iloc[-1]),"ema50":float(e50.iloc[-1]),
            "dist_ema20_pct":(last/float(e20.iloc[-1])-1)*100,"rsi14":rsi,
            "macd_hist":hv,"macd_hist_prev":prev,"macd_sign":sign,"macd_rising":hv>prev,
            "atr14":atr,"atr14_pct":atr/last*100 if last else None,
            "dist_ema20_atr":(last-float(e20.iloc[-1]))/atr if atr else None,
            "vol_ratio20":vratio,"support20":support,"resistance20":resistance,
            "room_to_resistance_atr":(resistance-last)/atr if atr else None,
            "room_to_support_atr":(last-support)/atr if atr else None}

def aligned(value,direction):
    return value==("BULL" if direction=="LONG" else "BEAR")

def score_event(e, f, market, opposing_24h):
    d=e["direction"]; sign=1 if d=="LONG" else -1
    score=0; reasons=[]; penalties=[]
    # Trend hierarchy: 1D carries the most weight; 1H is tactical only.
    for tf,pts in (("1d",3),("4h",2),("1h",1)):
        tr=f[tf].get("trend","INSUFFICIENT")
        if aligned(tr,d): score+=pts; reasons.append(f"{tf}趋势同向 +{pts}")
        elif tr in ("BULL","BEAR"): score-=pts; penalties.append(f"{tf}趋势反向 -{pts}")
    # MACD direction and momentum slope.
    for tf,pts in (("4h",2),("1h",1)):
        z=f[tf]
        if z.get("macd_sign")==sign:
            score+=pts; reasons.append(f"{tf} MACD同向 +{pts}")
            if z.get("macd_rising") if sign==1 else (z.get("macd_hist_prev",0)>z.get("macd_hist",0)):
                score+=1; reasons.append(f"{tf} MACD动能改善 +1")
        elif z.get("macd_sign") in (-1,1):
            score-=pts; penalties.append(f"{tf} MACD反向 -{pts}")
    # RSI: avoid blindly rewarding extreme readings.
    r=f["4h"].get("rsi14")
    if r is not None:
        good=(45<=r<=68) if d=="LONG" else (32<=r<=55)
        extreme=(r>75) if d=="LONG" else (r<25)
        if good: score+=1; reasons.append("4H RSI处于相对合理区间 +1")
        elif extreme: score-=2; penalties.append("4H RSI极端，追价风险 -2")
    # Volume confirmation / lack of participation.
    vr=f["1h"].get("vol_ratio20")
    if vr is not None:
        if vr>=1.5: score+=1; reasons.append("1H成交额放大 +1")
        elif vr<0.6: score-=1; penalties.append("1H成交额明显萎缩 -1")
    # Overextension measured in ATR, not arbitrary percent.
    ext=f["1h"].get("dist_ema20_atr")
    if ext is not None:
        directional_ext=ext*sign
        if directional_ext>2.5: score-=2; penalties.append("价格远离1H EMA20，过度延伸 -2")
        elif directional_ext>1.5: score-=1; penalties.append("价格偏离1H EMA20 -1")
        elif -0.5<=directional_ext<=1.0: score+=1; reasons.append("价格位置未明显过度延伸 +1")
    # Nearby opposing structure can cap upside / downside room.
    room=f["4h"].get("room_to_resistance_atr") if d=="LONG" else f["4h"].get("room_to_support_atr")
    if room is not None and room<0.8:
        score-=1; penalties.append("前方支撑/阻力空间不足 -1")
    # BTC+ETH regime is contextual, never a standalone entry signal.
    m4=market.get("4h","MIXED"); m1=market.get("1d","MIXED")
    if m4==("RISK_ON" if d=="LONG" else "RISK_OFF"):
        score+=1; reasons.append("BTC/ETH 4H环境同向 +1")
    elif m4==("RISK_OFF" if d=="LONG" else "RISK_ON"):
        score-=2; penalties.append("BTC/ETH 4H环境逆风 -2")
    if m1==("RISK_ON" if d=="LONG" else "RISK_OFF"):
        score+=1; reasons.append("BTC/ETH 1D环境同向 +1")
    elif m1==("RISK_OFF" if d=="LONG" else "RISK_ON"):
        score-=2; penalties.append("BTC/ETH 1D环境逆风 -2")
    if opposing_24h:
        score-=2; penalties.append("24小时内出现同币种反向V2信号 -2")
    # Provisional research bands; deliberately labelled, not production rules.
    grade="A" if score>=8 else ("B" if score>=3 else "C")
    return score,grade,reasons,penalties

def main():
    # Reuse the event/feature timestamps produced by the immediately preceding
    # V2 backtest step. This avoids downloading the same GitHub job logs twice
    # (which can hit the Actions artifact/log egress quota).
    source_df=pd.read_csv("v2_entry_exit_backtest.csv")
    source_df=source_df[source_df["source"]=="V2"].copy()
    dedupe=["source","job_id","symbol","direction","signal_type","reported_utc","feature_asof"]
    source_df=source_df.drop_duplicates(subset=dedupe)
    events=source_df.to_dict("records")
    if not events: raise RuntimeError("No V2 events in v2_entry_exit_backtest.csv; refusing empty scoring file")
    instruments=base.get("/api/v5/public/instruments",{"instType":"SWAP"})
    live={x["instId"]:x for x in instruments if x.get("state")=="live"}
    syms=sorted({e["symbol"] for e in events})
    bench={}
    for sym in ("BTC","ETH"):
        inst=sym+"-USDT-SWAP"
        if inst in live:
            bench[sym]={tf:base.candles(inst,bar) for tf,bar in (("4h","4H"),("1d","1D"))}
    rows=[]
    bysym={}
    for e in events: bysym.setdefault(e["symbol"],[]).append(e)
    for i,sym in enumerate(syms,1):
        inst=sym+"-USDT-SWAP"; es=bysym[sym]
        if inst not in live:
            for e in es: rows.append({**e,"grade":"C","score":None,"status":"NOT_LIVE_SWAP"})
            continue
        try:
            bars={tf:base.candles(inst,bar) for tf,bar in (("1h","1H"),("4h","4H"),("1d","1D"))}
            for e in es:
                asof=ms(e["feature_asof"])
                f={tf:calc(bars[tf],asof,DUR[tf]) for tf in DUR}
                m={}
                for tf in ("4h","1d"):
                    tr=[]
                    for sym2 in ("BTC","ETH"):
                        if sym2 in bench:
                            z=calc(bench[sym2][tf],asof,DUR[tf]).get("trend","INSUFFICIENT")
                            tr.append(z)
                    m[tf]="RISK_ON" if tr==["BULL","BULL"] else ("RISK_OFF" if tr==["BEAR","BEAR"] else "MIXED")
                t=ms(e["feature_asof"])
                opposing=any(x["direction"]!=e["direction"] and ms(x["reported_utc"])<ms(e["reported_utc"]) and ms(e["reported_utc"])-ms(x["reported_utc"])<=24*H1 for x in es)
                score,grade,reasons,penalties=score_event(e,f,m,opposing)
                row={**e,"status":"OK","score":score,"grade":grade,"market_4h":m["4h"],"market_1d":m["1d"],
                     "reasons":"; ".join(reasons),"penalties":"; ".join(penalties),"opposing_v2_24h":opposing}
                for tf,z in f.items():
                    for k,v in z.items(): row[f"{tf}_{k}"]=v
                # Candidate invalidation/risk reference only; no trade recommendation.
                z=f["4h"]; row["research_structure_stop_reference"]=z.get("support20") if e["direction"]=="LONG" else z.get("resistance20")
                rows.append(row)
            print(f"[{i}/{len(syms)}] {sym}: {len(es)} events scored")
        except Exception as ex:
            for e in es: rows.append({**e,"status":"DATA_ERROR","error":str(ex)[:160]})
        time.sleep(.06)
    df=pd.DataFrame(rows)
    df.to_csv("v2_stage2_provisional_scores.csv",index=False,encoding="utf-8-sig")
    summary={"events":len(df),"status_counts":df["status"].value_counts().to_dict(),
             "grade_counts":df[df["status"]=="OK"]["grade"].value_counts().to_dict(),
             "method":"Provisional transparent score; point-in-time closed candles; not optimized or production validated",
             "limitations":["Historical OKX candles are limited to the latest 300 bars per timeframe; old events may lack full lookback.",
             "No fees/slippage/funding; no out-of-sample validation; correlated events are not independent.",
             "No VR signal source included; no automatic execution."]}
    with open("v2_stage2_provisional_scores_summary.json","w") as f: json.dump(summary,f,ensure_ascii=False,indent=2)
    print(json.dumps(summary,ensure_ascii=False,indent=2))

if __name__=="__main__": main()
