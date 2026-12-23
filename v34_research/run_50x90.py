#!/usr/bin/env python3
"""Isolated read-only OKX 50-contract 90-day 4H historical research."""
import datetime as dt, hashlib, json, math, os, random, statistics, time, urllib.parse, urllib.request
from pathlib import Path
BASE="https://www.okx.com"
OUT=Path("v34_research/results"); OUT.mkdir(parents=True,exist_ok=True)
UTC=dt.timezone.utc
def api(path,params):
    url=BASE+path+"?"+urllib.parse.urlencode(params)
    for attempt in range(7):
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"EBUS-OKX-Historical-Research/1.0","Accept":"application/json"})
            with urllib.request.urlopen(req,timeout=25) as r: obj=json.load(r)
            if obj.get("code")!="0": raise ValueError(str(obj)[:250])
            return obj["data"]
        except Exception:
            if attempt==6: raise
            time.sleep(min(20,1.4**attempt+random.random()))
def ms(t): return int(t.timestamp()*1000)
def iso(x): return dt.datetime.fromtimestamp(x/1000,UTC).isoformat()
def ema(values,n):
    a=2/(n+1); out=[]; v=None
    for x in values:
        v=x if v is None else a*x+(1-a)*v
        out.append(v)
    return out
def main():
    # Freeze evaluation window at most recent completed 4H bar; allow 48h outcomes.
    now=dt.datetime.now(UTC)
    end_ms=(ms(now)//14400000)*14400000
    evaluation_end=end_ms-48*3600000
    start=evaluation_end-90*86400000
    fetch_start=start-220*14400000
    instruments={x["instId"] for x in api("/api/v5/public/instruments",{"instType":"SWAP"}) if x.get("settleCcy")=="USDT" and x.get("instId","").endswith("-USDT-SWAP") and x.get("state")=="live"}
    tickers=api("/api/v5/market/tickers",{"instType":"SWAP"})
    ranked=sorted(((float(x.get("volCcy24h") or 0)*float(x.get("last") or 0),x["instId"]) for x in tickers if x.get("instId") in instruments),reverse=True)
    # Note: volCcy24h in base currency for swaps; multiply by last to approximate USDT turnover.
    chosen=[name for volume,name in ranked if volume>=1000000][:50]
    result={"run_utc":now.isoformat(),"source":"OKX public API","instruments_endpoint":"/api/v5/public/instruments","tickers_endpoint":"/api/v5/market/tickers","candles_endpoint":"/api/v5/market/history-candles","bar":"4H","window_start_utc":iso(start),"window_end_utc":iso(evaluation_end),"selection":"top 50 by approximate 24h USDT turnover >= 1m","chosen":chosen,"contracts":[],"errors":[],"research_only":True,"not_production_grade":True}
    if len(chosen)!=50: result["errors"].append("Only "+str(len(chosen))+" eligible instruments")
    for rank,inst in enumerate(chosen,1):
        try:
            candles={}; cursor=end_ms+14400000; pages=0
            while pages<18:
                data=api("/api/v5/market/history-candles",{"instId":inst,"bar":"4H","after":str(cursor),"limit":"100"})
                if not data: break
                pages+=1
                oldest=cursor
                for r in data:
                    ts=int(r[0]);oldest=min(oldest,ts)
                    if r[8]=="1" and ts<end_ms and ts>=fetch_start: candles[ts]=[ts,float(r[1]),float(r[2]),float(r[3]),float(r[4]),float(r[5])]
                if oldest>=cursor: break
                cursor=oldest
                if oldest<=fetch_start: break
                time.sleep(.16)
            arr=[candles[k] for k in sorted(candles)]
            raw=json.dumps(arr,separators=(",",":")).encode()
            digest=hashlib.sha256(raw).hexdigest()
            (OUT/(inst+".json")).write_bytes(raw)
            gaps=sum(arr[i][0]-arr[i-1][0]!=14400000 for i in range(1,len(arr)))
            valid=not gaps and len(arr)>=200 and arr[0][0]<=start-200*14400000 and arr[-1][0]>=evaluation_end
            record={"instrument":inst,"rank":rank,"candles":len(arr),"pages":pages,"sha256":digest,"first":iso(arr[0][0]) if arr else None,"last":iso(arr[-1][0]) if arr else None,"gaps":gaps,"complete":valid,"signals":[]}
            if valid:
                closes=[r[4] for r in arr]; dif=[a-b for a,b in zip(ema(closes,12),ema(closes,26))]
                # Research-only causal pivot confirmation: a pivot at i is first knowable at i+2.
                piv_hi=[];piv_lo=[]
                for i in range(2,len(arr)-2):
                    if arr[i][2]>max(arr[j][2] for j in range(i-2,i+3) if j!=i): piv_hi.append(i)
                    if arr[i][3]<min(arr[j][3] for j in range(i-2,i+3) if j!=i): piv_lo.append(i)
                for direction,pivots in (("short",piv_hi),("long",piv_lo)):
                    for p,q in zip(pivots,pivots[1:]):
                        confirm=q+2; ts=arr[confirm][0]+14400000
                        if not(start<=ts<evaluation_end):continue
                        divergence=(arr[q][2]>arr[p][2] and dif[q]<dif[p]) if direction=="short" else (arr[q][3]<arr[p][3] and dif[q]>dif[p])
                        if not divergence:continue
                        entry=confirm+1
                        if entry+12>=len(arr):continue
                        entry_px=arr[entry][1]
                        outcomes={}
                        for hours in (12,24,48):
                            idx=entry+hours//4
                            if idx<len(arr):
                                change=(arr[idx][1]/entry_px-1)*(1 if direction=="long" else -1)
                                outcomes[str(hours)+"h"]={"signed_return_pct":round(change*100,5),"correct":change>0}
                        record["signals"].append({"direction":direction,"confirmation_utc":iso(ts),"entry_utc":iso(arr[entry][0]),"entry_open":entry_px,"pivot_a_utc":iso(arr[p][0]),"pivot_b_utc":iso(arr[q][0]),"outcomes":outcomes})
            result["contracts"].append(record)
            print(f"{rank}/50 {inst}: {len(arr)} bars, {len(record['signals'])} research signals, complete={valid}",flush=True)
        except Exception as e:
            result["errors"].append(inst+": "+str(e))
            print("ERROR",inst,str(e),flush=True)
    complete=[x for x in result["contracts"] if x["complete"]]
    signals=[s for c in complete for s in c["signals"]]
    summary={"selected":len(chosen),"complete_contracts":len(complete),"signals":len(signals)}
    for h in ("12h","24h","48h"):
        sample=[s["outcomes"][h] for s in signals if h in s["outcomes"]]
        summary[h]={"n":len(sample),"correct":sum(x["correct"] for x in sample),"accuracy_pct":round(100*sum(x["correct"] for x in sample)/len(sample),3) if sample else None,"mean_signed_return_pct":round(statistics.mean(x["signed_return_pct"] for x in sample),4) if sample else None}
    result["summary"]=summary
    result["acceptance"]="PASS" if len(complete)==50 and not result["errors"] else "FAIL_INCOMPLETE"
    (OUT/"report.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    lines=["# OKX 50 contracts × 90 days | independently reproducible research","",f"Run UTC: {result['run_utc']}","",f"**Acceptance: {result['acceptance']}**","",f"Complete contracts: {len(complete)}/50. Research divergence events: {len(signals)}.","","| Horizon | N | Direction accuracy | Mean signed return |","|---|---:|---:|---:|"]
    for h in ("12h","24h","48h"):
        v=summary[h];lines.append(f"| {h} | {v['n']} | {v['accuracy_pct']}% | {v['mean_signed_return_pct']}% |")
    lines+=["","## Method and caveats","- Source: public OKX 4H confirmed candles, independently fetched at run time; each frozen instrument JSON has a SHA256 recorded in report.json.","- Selection: current top 50 liquid USDT-settled swaps (survivorship and selection bias); historical delistings not represented.","- 90-day evaluation period ends 48 hours before the latest closed 4H candle; 220-bar earlier warmup requested.","- Research-only regular DIF divergence; NOT production V3.3/V3.4 A/B/C signal grading or actual WeChat push accuracy.","- Two-right-bar pivot confirmation, then next bar open as entry. No future candles are used to create signals.","- Returns omit fees, spread, slippage, funding and liquidation; not investable strategy performance.","- Exact historical 4H candle gaps and missing samples cause contract failure; no fabricated samples.","- Signal horizons use next bar opens after 12/24/48 hours; see report.json for timestamps and individual outcomes.","- No trading, account credentials, secrets, production notifications, or production files are used.","","## Data errors"]
    lines+=["- "+e for e in result["errors"]] or ["- None"]
    (OUT/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("ACCEPTANCE",result["acceptance"],json.dumps(summary),flush=True)
if __name__=="__main__": main()
