"""Independent public-market research; no authentication, orders or alerts."""
import datetime as dt
import json
import math
import statistics
import time
import urllib.request
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://www.okx.com/api/v5/"
PERIODS = {"5m":5,"15m":15,"30m":30,"1H":60,"2H":120,"4H":240,"6H":360,"12H":720,"1D":1440}
SIGNALS = {"all","top","bottom","gold","dead","red","green","red_shrinking","green_shrinking","breakout_up","breakout_down"}
DEFAULTS = {"bar":"4H","min_quote_volume":10000000,"signal":"all","symbols":[],"mode":"scan","deep_limit":8,"hist_count":3,"volume_bar":"4H"}

def utc(ms):
    return dt.datetime.fromtimestamp(int(ms)/1000,dt.timezone.utc).isoformat()

def api(path,**params):
    url=BASE+path+"?"+urllib.parse.urlencode(params)
    for attempt in range(3):
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"Independent-OKX-Radar/2","Accept":"application/json"})
            with urllib.request.urlopen(req,timeout=12) as res:
                obj=json.load(res)
            if obj.get("code")!="0":
                raise RuntimeError(str(obj.get("code"))+": "+str(obj.get("msg")))
            return obj["data"]
        except Exception:
            if attempt==2: raise
            time.sleep(1+attempt)

def ema(values,n):
    a=2/(n+1)
    out=[values[0]]
    for v in values[1:]: out.append(a*v+(1-a)*out[-1])
    return out

def wilder(values,n):
    if len(values)<n: raise ValueError("insufficient data for Wilder average")
    avg=sum(values[:n])/n
    for v in values[n:]: avg=(avg*(n-1)+v)/n
    return avg

def macd(closes):
    dif=[a-b for a,b in zip(ema(closes,12),ema(closes,26))]
    dea=ema(dif,9)
    return dif,dea,[2*(a-b) for a,b in zip(dif,dea)]

def pivot(xs,high,lookback=60):
    return [i for i in range(max(2,len(xs)-lookback),len(xs)-2)
            if all(xs[i]>xs[j] if high else xs[i]<xs[j] for j in (i-2,i-1,i+1,i+2))]

def div_evidence(rows,dif,high):
    prices=[float(r[2 if high else 3]) for r in rows]
    ix=pivot(prices,high)
    if len(ix)<2: return None
    a,b=ix[-2:]
    ok=(prices[b]>prices[a] and dif[b]<dif[a]) if high else (prices[b]<prices[a] and dif[b]>dif[a])
    if not ok or len(rows)-1-b>10: return None
    return {"type":"bearish" if high else "bullish",
            "first":{"open_utc":utc(rows[a][0]),"price":prices[a],"dif":dif[a]},
            "second":{"open_utc":utc(rows[b][0]),"price":prices[b],"dif":dif[b]},
            "confirmed_by_bar_open_utc":utc(rows[b+2][0]),"bars_since_second_pivot":len(rows)-1-b}

def candles(symbol,bar,limit=250):
    raw=api("market/candles",instId=symbol,bar=bar,limit=limit)
    rows=sorted({int(r[0]):r for r in raw if len(r)>=9 and r[8]=="1"}.values(),key=lambda r:int(r[0]))
    width=PERIODS[bar]*60000
    if len(rows)<35: raise ValueError("insufficient confirmed candles")
    if any(int(b[0])-int(a[0])!=width for a,b in zip(rows,rows[1:])):
        raise ValueError("gap in confirmed K-lines")
    for r in rows:
        vals=list(map(float,r[1:8]))
        if not all(math.isfinite(x) for x in vals) or min(vals[:4])<=0 or vals[1]<max(vals[0],vals[2],vals[3]) or vals[2]>min(vals[0],vals[3]) or min(vals[4:])<0:
            raise ValueError("invalid candle")
    return rows

def indicator(rows,bar):
    c=[float(r[4]) for r in rows]; high=[float(r[2]) for r in rows]; low=[float(r[3]) for r in rows]
    d,s,h=macd(c)
    e20,e50=ema(c,20)[-1],ema(c,50)[-1]
    changes=[b-a for a,b in zip(c,c[1:])]
    gain=wilder([max(x,0) for x in changes],14); loss=wilder([max(-x,0) for x in changes],14)
    rsi=50 if gain==loss==0 else 100 if loss==0 else 100-100/(1+gain/loss)
    tr=[max(hi-lo,abs(hi-prev),abs(lo-prev)) for hi,lo,prev in zip(high[1:],low[1:],c)]
    atr=wilder(tr,14)
    hi,lo=pivot(high,True),pivot(low,False)
    structure="mixed_or_insufficient"
    if len(hi)>=2 and len(lo)>=2:
        if high[hi[-1]]>high[hi[-2]] and low[lo[-1]]>low[lo[-2]]: structure="HH_HL"
        elif high[hi[-1]]<high[hi[-2]] and low[lo[-1]]<low[lo[-2]]: structure="LH_LL"
        else: structure="range_or_transition"
    trend="bullish" if c[-1]>e20>e50 and structure=="HH_HL" else "bearish" if c[-1]<e20<e50 and structure=="LH_LL" else "mixed"
    resistance=max(high[-21:-1]); support=min(low[-21:-1])
    notionals=[float(r[7]) for r in rows]
    baseline=statistics.median(notionals[-21:-1])
    vol_ratio=notionals[-1]/baseline if baseline>0 else None
    top=div_evidence(rows,d,True); bottom=div_evidence(rows,d,False)
    return {"bar":bar,"confirmed_open_utc":utc(rows[-1][0]),
        "confirmed_close_utc":utc(int(rows[-1][0])+PERIODS[bar]*60000),
        "count":len(rows),"history_warning":None if len(rows)>=200 else "EMA warm-up may be insufficient",
        "close":c[-1],"dif":d[-1],"dea":s[-1],"histogram_x2":h[-10:],
        "ema20":e20,"ema50":e50,"rsi14":rsi,"atr14":atr,"atr_pct":100*atr/c[-1],
        "structure":structure,"trend":trend,"support_20":support,"resistance_20":resistance,
        "quote_volume_ratio_to_prior20_median":vol_ratio,
        "top":bool(top),"bottom":bool(bottom),"top_evidence":top,"bottom_evidence":bottom,
        "gold":d[-2]<=s[-2] and d[-1]>s[-1],"dead":d[-2]>=s[-2] and d[-1]<s[-1],
        "red":h[-1]>0,"green":h[-1]<0,
        "breakout_up":c[-1]>resistance,"breakout_down":c[-1]<support,
        "rejected_high":high[-1]>resistance and c[-1]<=resistance,
        "rejected_low":low[-1]<support and c[-1]>=support}

def matches(a,signal,count):
    if signal=="all": return True
    h=a["histogram_x2"][-count:]
    if signal=="red_shrinking": return len(h)==count and all(x>0 for x in h) and all(b<a for a,b in zip(h,h[1:]))
    if signal=="green_shrinking": return len(h)==count and all(x<0 for x in h) and all(abs(b)<abs(a) for a,b in zip(h,h[1:]))
    return a[signal]

def volume24(rows,bar):
    n=1440//PERIODS[bar]
    if len(rows)<n: raise ValueError("incomplete 24h quote-volume window")
    q=rows[-n:]
    return {"quote_usdt":sum(float(r[7]) for r in q),"start_utc":utc(q[0][0]),
            "end_utc":utc(int(q[-1][0])+PERIODS[bar]*60000),"bar":bar,
            "method":"sum of complete contiguous quote-currency candles; not exact rolling-to-now volume"}

def research_backtest(rows,bar,signal):
    # Signal only on confirmed close; reference next bar open, no trade simulation.
    horizons=[24*60//PERIODS[bar],48*60//PERIODS[bar]]
    if signal not in {"top","bottom","gold","dead"}: raise ValueError("backtest signal must be top,bottom,gold,dead")
    direction=1 if signal in ("bottom","gold") else -1
    events=[]; last=-100000
    for i in range(99,len(rows)-1-max(horizons)):
        if i-last<max(horizons): continue
        a=indicator(rows[:i+1],bar)
        if not a[signal]: continue
        if signal in ("top","bottom") and a[signal+"_evidence"]["bars_since_second_pivot"]!=2: continue
        entry=float(rows[i+1][1])
        returns=[direction*(float(rows[i+n][4])/entry-1) for n in horizons]
        events.append({"signal_close_utc":a["confirmed_close_utc"],"reference_open":entry,"directional_return_24h":returns[0],"directional_return_48h":returns[1]})
        last=i
    return {"sample":len(events),"events":events,
            "direction_accuracy_24h":sum(e["directional_return_24h"]>0 for e in events)/len(events) if events else None,
            "direction_accuracy_48h":sum(e["directional_return_48h"]>0 for e in events)/len(events) if events else None,
            "limits":"direction study only; limited recent history, non-overlapping samples, no fee/funding/slippage, not profitability or predictive proof"}

def selftest():
    assert all(abs(x)<1e-9 for series in macd([5.0]*100) for x in series)
    assert pivot([0,1,4,1,0],True)==[2]
    assert pivot([4,3,0,3,4],False)==[2]
    assert matches({"histogram_x2":[3,2,1]},"red_shrinking",3)
    assert not matches({"histogram_x2":[3,-2,1]},"red_shrinking",3)
    assert matches({"histogram_x2":[-3,-2,-1]},"green_shrinking",3)
    rows=[[str(i*14400000),"5","5","5","5","1","1","5","1"] for i in range(100)]
    flat=indicator(rows,"4H")
    assert flat["rsi14"]==50 and flat["atr14"]==0 and flat["trend"]=="mixed"
    assert volume24(rows,"4H")["quote_usdt"]==30
    assert not research_backtest(rows,"4H","top")["events"]
    print("SELFTEST PASS 9 assertions",flush=True)

def main():
    selftest()
    cfg=DEFAULTS.copy()
    p=Path("okx-radar-request.json")
    if p.exists(): cfg.update(json.loads(p.read_text()))
    if cfg["bar"] not in PERIODS or cfg["signal"] not in SIGNALS or cfg["mode"] not in {"scan","deep","train","backtest"} or cfg["volume_bar"] not in {"4H","15m"}: raise ValueError("invalid query")
    if not isinstance(cfg["symbols"],list) or not 2<=int(cfg["hist_count"])<=10 or not 0<=int(cfg["deep_limit"])<=20: raise ValueError("invalid query limits")
    if not math.isfinite(float(cfg["min_quote_volume"])) or float(cfg["min_quote_volume"])<0: raise ValueError("invalid volume threshold")
    instruments=api("public/instruments",instType="SWAP")
    live={i["instId"] for i in instruments if i.get("settleCcy")=="USDT" and i.get("state")=="live" and i["instId"].endswith("-USDT-SWAP")}
    tickers={t["instId"]:t for t in api("market/tickers",instType="SWAP") if t["instId"] in live}
    targets=sorted(set(cfg["symbols"]) if cfg["symbols"] else live)
    if cfg["mode"] in ("deep","train","backtest") and (not cfg["symbols"] or len(targets)>10): raise ValueError("deep/train/backtest requires 1-10 named symbols")
    def calc(symbol):
        try:
            if symbol not in tickers: raise ValueError("not active or ticker unavailable")
            t=tickers[symbol]
            rows=candles(symbol,cfg["bar"])
            a=indicator(rows,cfg["bar"])
            vb=cfg["volume_bar"]; vrows=rows if cfg["bar"]==vb else candles(symbol,vb)
            a.update({"instId":symbol,"last":t["last"],"ticker_utc":utc(t["ts"]),"volume24":volume24(vrows,vb),
                      "volume_base_rolling24h":t.get("volCcy24h"),"bid":t.get("bidPx"),"ask":t.get("askPx")})
            if cfg["mode"]=="backtest": a["backtest"]=research_backtest(rows,cfg["bar"],cfg["signal"])
            if cfg["mode"]!="scan": a["last_candles"]=rows[-30:]
            return a,None
        except Exception as e: return None,{"instId":symbol,"error":str(e)}
    records=[]; errors=[]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i in range(0,len(targets),4):
            for a,e in pool.map(calc,targets[i:i+4]):
                if e: errors.append(e)
                else: records.append(a)
            time.sleep(.45)
    hits=sorted([a for a in records if a["volume24"]["quote_usdt"]>=float(cfg["min_quote_volume"]) and matches(a,cfg["signal"],int(cfg["hist_count"]))],key=lambda a:a["volume24"]["quote_usdt"],reverse=True)
    detail_targets=records if cfg["mode"] in ("deep","train") else hits[:int(cfg["deep_limit"])] if cfg["mode"]=="scan" else []
    for a in detail_targets:
        details={}; detail_errors={}
        for bar in ("1D","4H","1H","15m"):
            try:
                details[bar]=indicator(candles(a["instId"],bar),bar) if bar!=cfg["bar"] else {k:v for k,v in a.items() if k not in ("last_candles","backtest","volume24")}
            except Exception as e: detail_errors[bar]=str(e)
            time.sleep(.2)
        a["multi_timeframe"]=details
        a["detail_errors"]=detail_errors
        trends=[details.get(b,{}).get("trend") for b in ("1D","4H","1H","15m")]
        a["alignment"]="unanimous_bullish" if all(t=="bullish" for t in trends) else "unanimous_bearish" if all(t=="bearish" for t in trends) else "mixed_or_missing"
        a["risk_notes"]=["divergence is not a reversal confirmation","ATR measures volatility, not a stop recommendation","support/resistance can fail","risk/reward requires independently specified entry, invalidation and target"]
        if cfg["mode"]=="train": a["training_questions"]=["Identify higher-timeframe trend and structure independently.","Is lower-timeframe movement pullback, reversal or unresolved? What confirms or invalidates it?","Compare price, MACD, relative volume and ATR.","Propose hypothetical entry, invalidation and target; calculate R/R. Do not reveal answer until learner responds."]
    report={"source":BASE,"finished_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"config":cfg,"live_contracts":len(live),"ticker_count":len(tickers),
            "target_count":len(targets),"scanned":len(records),"error_count":len(errors),"errors":errors,"hits":hits,"records":records,"market_symbols":sorted(live)}
    Path("radar-result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    print("RADAR_SUMMARY",json.dumps({k:v for k,v in report.items() if k not in ("records","hits","market_symbols","errors")}|{"hits":len(hits)}),flush=True)
    for a in (records if cfg["mode"]!="scan" else hits):
        clean={k:v for k,v in a.items() if k!="last_candles"}
        print("RADAR_RESULT",json.dumps(clean,allow_nan=False),flush=True)
    for e in errors: print("RADAR_MISSING",json.dumps(e),flush=True)
    if not records: raise SystemExit("No usable records")
    if errors: print("PARTIAL_COVERAGE: missing records explicitly excluded",flush=True)
    if any(a.get("detail_errors") for a in detail_targets): print("PARTIAL_DETAILS: see detail_errors",flush=True)

if __name__=="__main__": main()
