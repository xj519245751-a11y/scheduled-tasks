import base64, csv, io, json, re, time, zipfile
from datetime import datetime, timezone
import requests

OWNER = "xj519245751-a11y"
GH_TOKEN = __import__("os").environ["GH_READ_TOKEN"]
START = "2026-11-27T16:00:00Z"  # Beijing 2026-11-28 00:00
END = "2026-12-04T16:00:00Z"    # Beijing 2026-12-05 00:00
HOURS = (1, 4, 8, 24)
gh = requests.Session()
gh.headers.update({"Authorization": "Bearer " + GH_TOKEN, "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
okx = requests.Session()
okx.headers.update({"User-Agent": "five-system-weekly-research/1.0"})

def api(url, **kw):
    r = gh.get(url, timeout=45, **kw)
    r.raise_for_status()
    return r

def file_text(repo, path, ref="main"):
    j = api(f"https://api.github.com/repos/{OWNER}/{repo}/contents/{path}", params={"ref": ref}).json()
    return base64.b64decode(j["content"]).decode("utf-8")

def jsonl(repo, path, ref="main"):
    rows=[]
    for line in file_text(repo,path,ref).splitlines():
        try: rows.append(json.loads(line))
        except Exception: pass
    return rows

def iso_in_window(s):
    if not s: return False
    try:
        d=datetime.fromisoformat(s.replace("Z","+00:00"))
        return datetime.fromisoformat(START.replace("Z","+00:00")) <= d < datetime.fromisoformat(END.replace("Z","+00:00"))
    except Exception: return False

def job_log(job_id):
    r=api(f"https://api.github.com/repos/{OWNER}/scheduled-tasks/actions/jobs/{job_id}/logs")
    raw=r.content
    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            return "\n".join(z.read(n).decode("utf-8-sig",errors="replace") for n in z.namelist() if n.endswith(".txt"))
    return raw.decode("utf-8-sig",errors="replace")

def workflow_runs(repo, start=START, end=END):
    j=api(f"https://api.github.com/repos/{OWNER}/{repo}/actions/runs",
          params={"per_page":100,"created":start+".."+end}).json()
    return j.get("workflow_runs",[])

def scan_events(workflow_path, source):
    events=[]
    for run in workflow_runs("scheduled-tasks"):
        if run.get("path") != workflow_path: continue
        jobs=api(f"https://api.github.com/repos/{OWNER}/scheduled-tasks/actions/runs/{run['id']}/jobs",
                 params={"per_page":100}).json().get("jobs",[])
        for job in jobs:
            try: log=job_log(job["id"])
            except Exception as ex:
                print(f"LOG ERROR {source} {job.get('id')}: {ex}")
                continue
            for line in log.splitlines():
                if source=="BASE":
                    m=re.search(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z).*?\[\d+/\d+\]\s+检查\s+([A-Z0-9]+)-USDT-SWAP\s+\.\.\.\s+✅ 发现！(红柱\(多头\)|绿柱\(空头\)) 连续 (\d+) 根",line)
                    if not m: continue
                    ts,sym,side,streak=m.groups()
                    events.append({"system":"BASE","symbol":sym,"direction":"LONG" if "多头" in side else "SHORT","signal_time":ts,"detail":f"{side} 连续 {streak} 根"})
                else:
                    m=re.search(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z)\s+-\s+\*\*([A-Z0-9]+)\*\*\s+(.+)$",line)
                    if not m: continue
                    ts,sym,detail=m.groups()
                    if "转多" in detail or detail.startswith("红"): direction="LONG"
                    elif "转空" in detail or detail.startswith("绿"): direction="SHORT"
                    else: continue
                    events.append({"system":"V2","symbol":sym,"direction":direction,"signal_time":ts,"detail":detail.strip()})
    # deduplicate repeated log lines, preserve the earliest observed instance
    seen=set(); out=[]
    for e in sorted(events,key=lambda x:x["signal_time"]):
        k=(e["system"],e["symbol"],e["direction"],e["signal_time"])
        if k not in seen and iso_in_window(e["signal_time"]): seen.add(k); out.append(e)
    return out

def candles(inst):
    for attempt in range(5):
        r=okx.get("https://www.okx.com/api/v5/market/candles",
                  params={"instId":inst,"bar":"1H","limit":"300"},timeout=25)
        r.raise_for_status(); j=r.json()
        if j.get("code")=="0":
            return sorted([{"ts":int(x[0]),"open":float(x[1]),"high":float(x[2]),"low":float(x[3]),"close":float(x[4])}
                           for x in j.get("data",[]) if len(x)>=9 and x[8]=="1"],key=lambda x:x["ts"])
        if j.get("code") in ("50011","50013"): time.sleep(1+attempt); continue
        raise RuntimeError(f"OKX {j.get('code')} {j.get('msg')}")
    raise RuntimeError("OKX retry exhausted")

cache={}
def price_outcomes(e):
    sym=e["symbol"]; inst=sym if "-USDT-SWAP" in sym else sym+"-USDT-SWAP"
    if inst not in cache:
        cache[inst]=candles(inst); time.sleep(.12)
    bars=cache[inst]
    try: t=int(datetime.fromisoformat(e["signal_time"].replace("Z","+00:00")).timestamp()*1000)
    except Exception: return None
    idx=next((i for i,c in enumerate(bars) if c["ts"]>=t),None)
    if idx is None: return None
    entry=bars[idx]["open"]; d=1 if e["direction"]=="LONG" else -1
    out={"entry_price":entry,"entry_utc":datetime.fromtimestamp(bars[idx]["ts"]/1000,tz=timezone.utc).isoformat()}
    for h in HOURS:
        w=bars[idx:idx+h]
        if len(w)<h: out[f"ret_{h}h_pct"]=None; continue
        out[f"ret_{h}h_pct"]=round((w[-1]["close"]/entry-1)*100*d,4)
    return out

def from_ledger(system, path, is_v5=False):
    out=[]
    with open(path,encoding="utf-8") as f:
        ledger_rows=[json.loads(line) for line in f if line.strip()]
    for x in ledger_rows:
        ts=x.get("signal_time") or x.get("created_at")
        if not iso_in_window(ts): continue
        raw=x.get("direction","")
        direction=("LONG" if raw in ("LONG","LONG_WATCH","偏多","long") else
                   "SHORT" if raw in ("SHORT","SHORT_WATCH","偏空","short") else None)
        if not direction: continue
        e={"system":system,"symbol":x.get("symbol","").replace("/USDT:USDT","").replace("-USDT-SWAP",""),
           "direction":direction,"signal_time":ts,"detail":x.get("signal_type") or x.get("signal")}
        outcomes=x.get("outcomes",{})
        for h in HOURS:
            k=str(h) if is_v5 else f"{h}h"
            obj=outcomes.get(k,{})
            v=obj.get("reference_return_pct_before_costs") if is_v5 else obj.get("directional_return_pct")
            e[f"ret_{h}h_pct"]=v if isinstance(v,(int,float)) else None
        out.append(e)
    return out

def cross_audit():
    rows=[]
    for run in workflow_runs("scheduled-tasks"):
        if run.get("path")!=".github/workflows/daily_common_coins.yml": continue
        jobs=api(f"https://api.github.com/repos/{OWNER}/scheduled-tasks/actions/runs/{run['id']}/jobs",
                 params={"per_page":100}).json().get("jobs",[])
        for job in jobs:
            try: log=job_log(job["id"])
            except Exception: continue
            date=re.search(r"V2 \+ V4 当日共同币种｜北京时间 (\d{4}-\d\d-\d\d)",log)
            n=re.search(r"两边共同出现：(\d+) 个",log)
            rows.append({"date_bj":date.group(1) if date else run.get("created_at","")[:10],
                         "run_conclusion":run.get("conclusion"),"common_count":int(n.group(1)) if n else None,
                         "log_status":"REPORT" if n else "NO_VALID_REPORT"})
    return rows

def main():
    events=[]
    events += scan_events(".github/workflows/scheduled.yml","BASE")
    events += scan_events(".github/workflows/scan2.yml","V2")
    events += from_ledger("V4","research/data/v4_signal_ledger.jsonl",False)
    events += from_ledger("V5","research/data/v5_signal_ledger.jsonl",True)
    # Cross-filter is a daily intersection system, not a market-wide independent signal generator.
    cross=cross_audit()
    for e in events:
        if "ret_1h_pct" not in e:
            try:
                o=price_outcomes(e)
                if o: e.update(o)
            except Exception as ex:
                e["data_error"]=str(ex)[:160]
    # Directional accuracy is measured as positive direction-adjusted close-to-close return.
    summary={}
    for system in ("BASE","V2","V4","V5"):
        rows=[e for e in events if e["system"]==system]
        s={"signals":len(rows),"long":sum(e["direction"]=="LONG" for e in rows),
           "short":sum(e["direction"]=="SHORT" for e in rows),"horizons":{}}
        for h in HOURS:
            vals=[e.get(f"ret_{h}h_pct") for e in rows if isinstance(e.get(f"ret_{h}h_pct"),(int,float))]
            s["horizons"][f"{h}h"]={"n":len(vals),"wins":sum(v>0 for v in vals),
                "accuracy_pct":round(sum(v>0 for v in vals)/len(vals)*100,2) if vals else None,
                "mean_directional_return_pct":round(sum(vals)/len(vals),4) if vals else None}
            for d in ("LONG","SHORT"):
                dv=[e.get(f"ret_{h}h_pct") for e in rows if e["direction"]==d and isinstance(e.get(f"ret_{h}h_pct"),(int,float))]
                s["horizons"][f"{h}h"][d.lower()]={"n":len(dv),"wins":sum(v>0 for v in dv),
                    "accuracy_pct":round(sum(v>0 for v in dv)/len(dv)*100,2) if dv else None,
                    "mean_directional_return_pct":round(sum(dv)/len(dv),4) if dv else None}
        summary[system]=s
    summary["V2+V4交叉筛选"]={"daily_reports":len(cross),
        "successful_reports":sum(x["log_status"]=="REPORT" for x in cross),
        "reported_common_signals":sum(x["common_count"] or 0 for x in cross),
        "days":cross,"note":"仅统计交叉系统日志实际报告的共同币种；未成功获取的日期不按零信号处理。"}
    with open("five_system_weekly_backtest.json","w",encoding="utf-8") as f: json.dump({"period_beijing":"2026-11-28 00:00 to 2026-12-04 23:59","method":"next available closed 1H candle open; direction-adjusted close returns; no leverage, fees or slippage","summary":summary},f,ensure_ascii=False,indent=2)
    with open("five_system_weekly_backtest_signals.csv","w",newline="",encoding="utf-8-sig") as f:
        cols=sorted({k for e in events for k in e})
        w=csv.DictWriter(f,fieldnames=cols); w.writeheader(); w.writerows(events)
    with open("five_system_cross_audit.csv","w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=["date_bj","run_conclusion","common_count","log_status"]); w.writeheader(); w.writerows(cross)
    print(json.dumps(summary,ensure_ascii=False,indent=2))

if __name__=="__main__": main()
