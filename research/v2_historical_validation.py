import csv, io, json, os, re, time, zipfile
from datetime import datetime, timezone
import requests, pandas as pd

REPO = "xj519245751-a11y/scheduled-tasks"
TOKEN = os.environ["GH_READ_TOKEN"]
V2_JOBS = [133173298888,133596866131,133824809786,134302922895,134563003237,134832835644,135202268365,135702710682,136111469142,136397796395,136748672392,136885705999,137103293108,137250290788,137512229953,137935783000,138315317525,139037809413,139744969971,140077597378,140356900850,140645513601,140890739359,141032947823,141244209462,141404649608,141669280835]
RULE_VERSION_BY_JOB = {
    133173298888:"V2_1_3D_VOLUME_FLIP",
    133596866131:"V2_1_3D_VOLUME_FLIP",
    133824809786:"V2_1_3D_VOLUME_FLIP",
    134302922895:"V2_1_3D_VOLUME_FLIP",
    134563003237:"V2_1_3D_VOLUME_FLIP",
    134832835644:"V2_1_3D_VOLUME_FLIP",
    135202268365:"V2_1_3D_VOLUME_FLIP",
    135702710682:"V2_1_3D_VOLUME_FLIP",
    136111469142:"V2_1_3D_VOLUME_FLIP",
    136397796395:"V2_1_3D_VOLUME_FLIP",
    136748672392:"V2_1_3D_VOLUME_FLIP",
    136885705999:"V2_1_3D_VOLUME_FLIP",
    137103293108:"V2_1_3D_VOLUME_FLIP",
    137250290788:"V2_1_3D_VOLUME_FLIP",
    137512229953:"V2_1_3D_VOLUME_FLIP",
    137935783000:"V2_1_3D_VOLUME_FLIP",
    138315317525:"V2_1_3D_VOLUME_FLIP",
    139037809413:"V2_1_3D_VOLUME_FLIP",
    139744969971:"V2_1_3D_VOLUME_FLIP",
    140077597378:"V2_1_3D_VOLUME_FLIP",
    140356900850:"V2_1_3D_VOLUME_FLIP",
    140645513601:"V2_1_3D_VOLUME_FLIP",
    140890739359:"V2_1_3D_VOLUME_FLIP",
    141032947823:"V2_1_3D_VOLUME_FLIP",
    141244209462:"V2_1_3D_VOLUME_FLIP",
    141404649608:"V2_1_3D_VOLUME_FLIP",
    141669280835:"V2_2_24H_3D_VOLUME_FLIP"
}
BASE_JOBS = [138888893784,139268264046,139601384173,139954999747,140239936880,140544069631,140794539371,140985496025,141139956128,141358571943,141522594371]
JOBS = BASE_JOBS + V2_JOBS
HORIZONS = (1,4,8,24,48,72)
gh = requests.Session()
gh.headers.update({"Authorization": "Bearer "+TOKEN, "Accept":"application/vnd.github+json", "X-GitHub-Api-Version":"2022-11-28"})
okx = requests.Session()
okx.headers.update({"User-Agent":"v2-historical-validation/1.0"})

def job_log(job):
    r=gh.get(f"https://api.github.com/repos/{REPO}/actions/jobs/{job}/logs",timeout=45); r.raise_for_status()
    b=io.BytesIO(r.content)
    if zipfile.is_zipfile(b):
        with zipfile.ZipFile(b) as z:
            return "\n".join(z.read(n).decode("utf-8-sig",errors="replace") for n in z.namelist() if n.lower().endswith(".txt"))
    return r.content.decode("utf-8-sig",errors="replace")

def parse_events():
    # V2 writes a grouped report after the scan completes, so its exact per-symbol
    # request time is unavailable. We retain report time separately and later use
    # the workflow start as a conservative point-in-time timestamp.
    v2_rx=re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z)\s+-\s+\*\*([A-Z0-9]+)\*\*\s+(.+?)\s*$")
    base_rx=re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z).*?\[\d+/\d+\]\s+检查\s+([A-Z0-9]+)-USDT-SWAP\s+\.\.\.\s+✅ 发现！(红柱\(多头\)|绿柱\(空头\)) 连续 (\d+) 根")
    out=[]
    for job in V2_JOBS:
        for line in job_log(job).splitlines():
            m=v2_rx.search(line)
            if not m: continue
            detail=m.group(3).strip()
            if "转多" in detail: direction="LONG"
            elif "转空" in detail: direction="SHORT"
            elif detail.startswith("红"): direction="LONG"
            elif detail.startswith("绿"): direction="SHORT"
            else: continue
            kind="flip" if "转多" in detail or "转空" in detail else "streak"
            out.append({"source":"V2","rule_version":RULE_VERSION_BY_JOB.get(job,"V2_UNKNOWN"),"job_id":job,"symbol":m.group(2),
                        "observed_utc":datetime.fromisoformat(m.group(1).replace("Z","+00:00")).isoformat(),
                        "reported_utc":datetime.fromisoformat(m.group(1).replace("Z","+00:00")).isoformat(),
                        "direction":direction,"signal_type":kind,"signal_detail":detail,"source_bar_policy":"CLOSED_4H_CANDLES_ONLY"})
    for job in BASE_JOBS:
        for line in job_log(job).splitlines():
            m=base_rx.search(line)
            if not m: continue
            out.append({"source":"BASE","job_id":job,"symbol":m.group(2),
                        "observed_utc":datetime.fromisoformat(m.group(1).replace("Z","+00:00")).isoformat(),
                        "reported_utc":datetime.fromisoformat(m.group(1).replace("Z","+00:00")).isoformat(),
                        "direction":"LONG" if "红柱" in m.group(3) else "SHORT",
                        "signal_type":"streak","signal_detail":m.group(3)+" 连续 "+m.group(4)+" 根",
                        "source_bar_policy":"POTENTIALLY_OPEN_4H_CANDLE_INCLUDED",
                        "macd_streak_bars":int(m.group(4))})
    return sorted(out,key=lambda x:(x["observed_utc"],x["symbol"],x["source"]))

def run_start_for_job(job_id):
    job=gh.get(f"https://api.github.com/repos/{REPO}/actions/jobs/{job_id}",timeout=20)
    job.raise_for_status()
    run_id=job.json()["run_id"]
    run=gh.get(f"https://api.github.com/repos/{REPO}/actions/runs/{run_id}",timeout=20)
    run.raise_for_status()
    return datetime.fromisoformat(run.json()["run_started_at"].replace("Z","+00:00"))

def get(path,params):
    for attempt in range(5):
        r=okx.get("https://www.okx.com"+path,params=params,timeout=20); r.raise_for_status()
        j=r.json()
        if j.get("code")=="0": return j["data"]
        if j.get("code") in ("50011","50013"): time.sleep(1+attempt); continue
        raise RuntimeError(f"OKX {j.get('code')}: {j.get('msg')}")
    raise RuntimeError("OKX rate limit/retry exhausted")

def candles(inst,bar):
    rows=get("/api/v5/market/candles",{"instId":inst,"bar":bar,"limit":"300"})
    return sorted([{"ts":int(x[0]),"open":float(x[1]),"high":float(x[2]),"low":float(x[3]),"close":float(x[4]),"vol":float(x[5]),"vol_ccy":float(x[6]),"vol_quote":float(x[7])} for x in rows if len(x)>=9 and x[8]=="1"],key=lambda x:x["ts"])

def hist(closes):
    s=pd.Series(closes,dtype="float64")
    return (s.ewm(span=12,adjust=False).mean()-s.ewm(span=26,adjust=False).mean()).pipe(lambda m:m-m.ewm(span=9,adjust=False).mean()).tolist()

def ema(values,span):
    return pd.Series(values,dtype="float64").ewm(span=span,adjust=False).mean().tolist()

def rsi(values,period=14):
    s=pd.Series(values,dtype="float64")
    delta=s.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/period,adjust=False,min_periods=period).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/period,adjust=False,min_periods=period).mean()
    rs=gain/loss.replace(0,float("nan"))
    return (100-100/(1+rs)).tolist()

def timeframe_features(candles,asof_ms,duration_ms):
    # Strict point-in-time features: only candles fully closed before this signal timestamp.
    eligible=[x for x in candles if x["ts"]+duration_ms<=asof_ms]
    if len(eligible)<55:
        return {"bars":len(eligible),"trend":"INSUFFICIENT","rsi14":"","ema20":"","ema50":"","close":"","dist_ema20_pct":"","support20":"","resistance20":""}
    closes=[x["close"] for x in eligible]
    e20=ema(closes,20)[-1]; e50=ema(closes,50)[-1]; last=closes[-1]
    rv=rsi(closes,14)[-1]
    trend="BULL" if last>e20 and e20>e50 else ("BEAR" if last<e20 and e20<e50 else "MIXED")
    prior=eligible[-20:]
    support=min(x["low"] for x in prior); resistance=max(x["high"] for x in prior)
    tr=[]
    for i,x in enumerate(eligible):
        prev=eligible[i-1]["close"] if i else x["close"]
        tr.append(max(x["high"]-x["low"],abs(x["high"]-prev),abs(x["low"]-prev)))
    atr14=float(pd.Series(tr).rolling(14).mean().iloc[-1])
    vols=[x.get("vol_quote",0.0) for x in eligible]
    vol20=sum(vols[-20:])/max(1,len(vols[-20:]))
    vol_ratio=(vols[-1]/vol20) if vol20>0 else float("nan")
    return {"bars":len(eligible),"trend":trend,"rsi14":round(rv,2) if pd.notna(rv) else "",
            "ema20":e20,"ema50":e50,"close":last,"dist_ema20_pct":round((last/e20-1)*100,3),
            "support20":support,"resistance20":resistance,
            "support_dist_pct":round((last/support-1)*100,3) if support else "",
            "resistance_dist_pct":round((resistance/last-1)*100,3) if last else "",
            "range_position20":round((last-support)/(resistance-support),3) if resistance>support else "",
            "atr14_pct":round(atr14/last*100,3) if last else "",
            "last_bar_quote_volume":vols[-1],"avg20_quote_volume":round(vol20,2),
            "quote_volume_ratio20":round(vol_ratio,3) if pd.notna(vol_ratio) else ""}

def validate(e,c1,c4,c1d,run_started,instrument):
    out=dict(e); out["inst_id"]=e["symbol"]+"-USDT-SWAP"
    out["inst_family"]=instrument.get("instFamily","")
    out["underlying"]=instrument.get("uly","")
    out["contract_type"]=instrument.get("ctType","")
    observed=int(datetime.fromisoformat(e["observed_utc"]).timestamp()*1000)
    entry_observed=int(datetime.fromisoformat(e.get("reported_utc",e["observed_utc"])).timestamp()*1000) if e.get("source")=="V2" else observed
    run_ms=int(run_started.timestamp()*1000)
    for label,candles_data,duration in (("1h",c1,3600000),("4h",c4,14400000),("1d",c1d,86400000)):
        feats=timeframe_features(candles_data,observed,duration)
        for k,v in feats.items():
            out[f"{label}_{k}"]=v
    out["run_started_utc"]=run_started.isoformat()
    out["signal_validation_basis"]=("last fully closed 4H candle; BASE source may also have used the in-progress candle" if e.get("source")=="BASE" else "workflow start time used conservatively; V2 source uses closed candles only")
    # If the scan job straddled a 4H boundary, the logs do not record the
    # per-symbol request timestamp. Mark the signal-bar reconstruction ambiguous.
    next_boundary=((run_ms//14400000)+1)*14400000
    reported_ms=int(datetime.fromisoformat(e.get("reported_utc",e["observed_utc"])).timestamp()*1000)
    crossed_boundary=(e.get("source")=="V2" and next_boundary<=reported_ms)
    signal_asof_ms=run_ms if e.get("source")=="V2" else observed
    eligible=[c for c in c4 if c["ts"]+14400000<=signal_asof_ms]
    out["signal_4h_close_utc"]=""; out["macd_direction_match"]=""; out["macd_streak_bars"]=""
    if crossed_boundary:
        out["macd_direction_match"]="AMBIGUOUS_SCAN_CROSSED_4H_BOUNDARY"
    elif eligible:
        bar=eligible[-1]; idx=c4.index(bar)+1; hs=hist([c["close"] for c in c4[:idx]])
        sign=1 if hs[-1]>0 else (-1 if hs[-1]<0 else 0); wanted=1 if e["direction"]=="LONG" else -1
        streak=0
        for v in reversed(hs):
            s=1 if v>0 else (-1 if v<0 else 0)
            if s!=sign or sign==0: break
            streak+=1
        out["signal_4h_close_utc"]=datetime.fromtimestamp((bar["ts"]+14400000)/1000,tz=timezone.utc).isoformat()
        out["macd_direction_match"]=sign==wanted; out["macd_streak_bars"]=streak
    out["entry_observed_utc"]=datetime.fromtimestamp(entry_observed/1000,tz=timezone.utc).isoformat()
    entry=next((c for c in c1 if c["ts"]>=entry_observed),None)
    if not entry:
        out["status"]="NO_POST_ALERT_1H_CANDLE"; return out
    out["entry_utc"]=datetime.fromtimestamp(entry["ts"]/1000,tz=timezone.utc).isoformat()
    price=entry["open"]; out["entry_price"]=price; out["status"]="OK"
    direction=1 if e["direction"]=="LONG" else -1
    for h in HORIZONS:
        w=[c for c in c1 if entry["ts"]<=c["ts"]<entry["ts"]+h*3600000]
        out[f"bars_{h}h"]=len(w)
        if len(w)<h:
            out[f"return_{h}h_pct"]=out[f"mfe_{h}h_pct"]=out[f"mae_{h}h_pct"]=""; continue
        out[f"return_{h}h_pct"]=round((w[-1]["close"]/price-1)*100*direction,4)
        if direction==1:
            mfe=(max(c["high"] for c in w)/price-1)*100; mae=(min(c["low"] for c in w)/price-1)*100
        else:
            mfe=(price/min(c["low"] for c in w)-1)*100; mae=(price/max(c["high"] for c in w)-1)*100
        out[f"mfe_{h}h_pct"]=round(mfe,4); out[f"mae_{h}h_pct"]=round(mae,4)
    # Diagnostic ATR-based bracket simulation. This is research only, not a
    # recommended trading rule. Use the 4H ATR known at signal time, then walk
    # forward 1H OHLC candles. If TP and SL are both touched in one candle,
    # mark the event ambiguous rather than assuming a favorable ordering.
    atr_pct=out.get("4h_atr14_pct","")
    if atr_pct not in ("",None):
        try:
            risk_pct=float(atr_pct)/100.0
            direction=1 if e["direction"]=="LONG" else -1
            future=[c for c in c1 if c["ts"]>=entry["ts"] and c["ts"]<entry["ts"]+72*3600000]
            for tp_r in (1.5,2.0):
                target=price*(1+direction*tp_r*risk_pct)
                stop=price*(1-direction*1.0*risk_pct)
                outcome="NO_HIT_72H"; hit_time=""
                if len(future)<72:
                    outcome="INCOMPLETE_72H_WINDOW"
                else:
                    for candle in future[:72]:
                        if direction==1:
                            hit_tp=candle["high"]>=target
                            hit_sl=candle["low"]<=stop
                        else:
                            hit_tp=candle["low"]<=target
                            hit_sl=candle["high"]>=stop
                        if hit_tp and hit_sl:
                            outcome="AMBIGUOUS_SAME_1H_BAR"; hit_time=datetime.fromtimestamp(candle["ts"]/1000,tz=timezone.utc).isoformat(); break
                        if hit_tp:
                            outcome="TP_FIRST"; hit_time=datetime.fromtimestamp(candle["ts"]/1000,tz=timezone.utc).isoformat(); break
                        if hit_sl:
                            outcome="SL_FIRST"; hit_time=datetime.fromtimestamp(candle["ts"]/1000,tz=timezone.utc).isoformat(); break
                key=f"bracket_1R_stop_{tp_r:g}R_tp"
                out[key+"_outcome"]=outcome
                out[key+"_bars_available"]=len(future)
                out[key+"_hit_utc"]=hit_time
                out[key+"_risk_atr4h_pct"]=round(risk_pct*100,4)
        except (TypeError,ValueError):
            pass
    return out

def main():
    events=parse_events()
    print(f"Parsed {len(events)} combined actual BASE + V2 signal events from {len(JOBS)} scan jobs")
    if not events: raise RuntimeError("No signal rows parsed; refusing to fabricate results")
    instruments=get("/api/v5/public/instruments",{"instType":"SWAP"})
    instrument_map={x["instId"]:x for x in instruments if x.get("state")=="live"}
    live=set(instrument_map)
    run_starts={job:run_start_for_job(job) for job in JOBS}
    # For V2, use workflow start for pre-signal features to avoid intrarun look-ahead,
    # but use the grouped report timestamp for entry/forward returns. BASE logs expose
    # per-symbol timestamps and use those for both.
    for e in events:
        if e.get("source")=="V2":
            e["observed_utc"]=run_starts[e["job_id"]].isoformat()
    results=[]
    for i,symbol in enumerate(sorted({e["symbol"] for e in events}),1):
        inst=symbol+"-USDT-SWAP"
        matching=[e for e in events if e["symbol"]==symbol]
        if inst not in live:
            results.extend(dict(e,inst_id=inst,status="NOT_LIVE_OKX_SWAP") for e in matching); continue
        try:
            c1=candles(inst,"1H"); c4=candles(inst,"4H"); c1d=candles(inst,"1D")
            results.extend(validate(e,c1,c4,c1d,run_starts[e["job_id"]],instrument_map[inst]) for e in matching)
            print(f"[{i}] {symbol}: loaded {len(c1)} 1H, {len(c4)} 4H, {len(c1d)} 1D candles")
        except Exception as ex:
            results.extend(dict(e,inst_id=inst,status="DATA_ERROR:"+str(ex)[:100]) for e in matching)
            print(f"[{i}] {symbol}: {ex}")
        time.sleep(.06)
    # Market-regime context: fetch BTC/ETH once, then calculate only fully
    # closed benchmark candles as of each signal's point-in-time timestamp.
    benchmarks={}
    for benchmark in ("BTC","ETH"):
        inst=benchmark+"-USDT-SWAP"
        if inst in live:
            try:
                benchmarks[benchmark]={
                    "1h":candles(inst,"1H"),
                    "4h":candles(inst,"4H"),
                    "1d":candles(inst,"1D")
                }
            except Exception as ex:
                print(f"Benchmark {benchmark} unavailable: {ex}")
    for row in results:
        if row.get("status")!="OK": continue
        asof=int(datetime.fromisoformat(row["observed_utc"]).timestamp()*1000)
        for benchmark,data in benchmarks.items():
            for tf,duration in (("4h",14400000),("1d",86400000)):
                feat=timeframe_features(data[tf],asof,duration)
                row[f"{benchmark.lower()}_{tf}_trend"]=feat.get("trend","INSUFFICIENT")
                row[f"{benchmark.lower()}_{tf}_rsi14"]=feat.get("rsi14","")
        btc4=row.get("btc_4h_trend","INSUFFICIENT")
        eth4=row.get("eth_4h_trend","INSUFFICIENT")
        btc1=row.get("btc_1d_trend","INSUFFICIENT")
        eth1=row.get("eth_1d_trend","INSUFFICIENT")
        row["market_4h_regime"]="RISK_ON" if btc4==eth4=="BULL" else ("RISK_OFF" if btc4==eth4=="BEAR" else "MIXED")
        row["market_1d_regime"]="RISK_ON" if btc1==eth1=="BULL" else ("RISK_OFF" if btc1==eth1=="BEAR" else "MIXED")
    results.sort(key=lambda x:(x.get("observed_utc",""),x.get("symbol","")))
    fields=sorted({k for row in results for k in row})
    with open("combined_signal_validation.csv","w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(results)
    with open("combined_signal_validation.json","w",encoding="utf-8") as f: json.dump(results,f,ensure_ascii=False,indent=2)
    ok=[r for r in results if r.get("status")=="OK"]
    summary={"events_total":len(results),"events_with_post_alert_entry":len(ok),"sources":{}}
    for source in ("BASE","V2"):
        group=[r for r in ok if r.get("source")==source]
        summary["sources"][source]={"events":len(group),"unique_symbols":len({r["symbol"] for r in group}),
                                    "unique_symbol_directions":len({(r["symbol"],r["direction"]) for r in group})}
        for h in HORIZONS:
            vals=[float(r[f"return_{h}h_pct"]) for r in group if r.get(f"return_{h}h_pct") not in ("",None)]
            summary["sources"][source][f"{h}h"]={"n":len(vals),"win_rate":round(sum(v>0 for v in vals)/len(vals),4) if vals else None,
                                                  "mean_pct":round(sum(vals)/len(vals),4) if vals else None}
    with open("combined_signal_summary.json","w",encoding="utf-8") as f: json.dump(summary,f,ensure_ascii=False,indent=2)
    print(f"Finished {len(results)} combined signal events; {len(ok)} have a post-alert entry")
    for source,stats in summary["sources"].items():
        print(f"{source}: {stats['events']} events, {stats['unique_symbols']} symbols, {stats['unique_symbol_directions']} symbol-direction pairs")
        for h in HORIZONS:
            x=stats[f"{h}h"]
            if x["n"]: print(f"  {h}h: n={x['n']}, directional win rate={x['win_rate']:.1%}, mean={x['mean_pct']:.3f}%")
            else: print(f"  {h}h: no complete forward windows")
if __name__=="__main__": main()
