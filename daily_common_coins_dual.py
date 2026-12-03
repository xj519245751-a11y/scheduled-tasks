# -*- coding: utf-8 -*-
"""Dual-exchange V2+V4 common-coins report. Keeps OKX and Binance intersections separate."""
import io, json, os, re, sys, zipfile
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
import requests

V2_REPO = "xj519245751-a11y/scheduled-tasks"
V4_REPO = "xj519245751-a11y/okx-quant-v4"
BEIJING = ZoneInfo("Asia/Shanghai")
API = "https://api.github.com"
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
V4_TOKEN = os.environ.get("V4_READ_TOKEN", "").strip()
S = requests.Session()
V4 = requests.Session()
for client in (S, V4):
    client.headers.update({"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"dual-exchange-v2-v4-common-coins"})
if TOKEN: S.headers["Authorization"] = f"Bearer {TOKEN}"
if V4_TOKEN: V4.headers["Authorization"] = f"Bearer {V4_TOKEN}"

def api_json(url, params=None, private_v4=False):
    client = V4 if private_v4 else S
    response = client.get(url, params=params, timeout=60)
    response.raise_for_status()
    return response.json()

def day_window():
    now = datetime.now(BEIJING)
    start = datetime.combine(now.date(), time.min, tzinfo=BEIJING)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc), now.date()

def zulu(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

def list_runs(repo, workflow, start, end, private_v4=False):
    created = f"{zulu(start)}..{zulu(end-timedelta(seconds=1))}"
    if private_v4:
        # Match the proven original OKX joint scanner path: repository-wide
        # listing is more compatible with fine-grained tokens than the
        # workflow-by-filename endpoint. Filter to the exact workflow path.
        data = api_json(f"{API}/repos/{repo}/actions/runs",
                        {"per_page":100,"created":created}, private_v4=True)
        expected_path = f".github/workflows/{workflow}"
        return [run for run in data.get("workflow_runs",[])
                if run.get("path") == expected_path]
    data = api_json(f"{API}/repos/{repo}/actions/workflows/{workflow}/runs",
                    {"per_page":100,"created":created})
    return data.get("workflow_runs", [])

def parse_v2_log(text, platform, run_url):
    found = {}
    color = ""
    for line in text.splitlines():
        if "🔴红柱" in line or "红柱" in line: color = "红柱"
        elif "🟢绿柱" in line or "绿柱" in line: color = "绿柱"
        # Original OKX V2 final report format
        flip = re.search(r"-\s+\*\*([A-Z0-9]{2,})\*\*\s+[红绿]\d+根后转([红绿]).*?（(转多|转空)", line)
        streak = re.search(r"-\s+\*\*([A-Z0-9]{2,})\*\*\s+([红绿])(\d+)根(?:｜|$)", line)
        # Binance V2 report format: only final qualifying signal bullets are printed.
        bflip = re.search(r"-\s+\*\*([A-Z0-9]{2,})\*\*\s+(转红/转多|转绿/转空)", line)
        bstr = re.search(r"-\s+\*\*([A-Z0-9]{2,})\*\*\s+(\d+)根｜", line)
        symbol = detail = None
        if flip:
            symbol, detail = flip.group(1), f"转为{flip.group(2)}柱（{flip.group(3)}）"
        elif streak:
            symbol, detail = streak.group(1), f"连续{streak.group(3)}根{streak.group(2)}柱"
        elif bflip:
            symbol, detail = bflip.group(1), bflip.group(2)
        elif bstr:
            symbol, detail = bstr.group(1), f"{color or 'MACD'}连续{bstr.group(2)}根"
        if symbol:
            item = found.setdefault(symbol, {"symbol":symbol,"details":[],"runs":[]})
            if detail not in item["details"]: item["details"].append(detail)
            if run_url and run_url not in item["runs"]: item["runs"].append(run_url)
    return found

def is_valid_v2_report(log_text, platform):
    """Distinguish a completed zero-signal report from missing scanner output."""
    if platform == "OKX":
        return "共扫描" in log_text
    if platform == "Binance USDⓈ-M":
        return "平台：Binance USDⓈ-M USDT永续" in log_text
    return False


def get_v2_signals(workflow, platform, start, end):
    runs = list_runs(V2_REPO, workflow, start, end)
    found, log_count, successful_runs = {}, 0, 0
    for run in runs:
        if run.get("status") != "completed" or run.get("conclusion") != "success": continue
        successful_runs += 1
        jobs = api_json(run["jobs_url"]).get("jobs", [])
        for job in jobs:
            if job.get("conclusion") != "success": continue
            response = S.get(f"{API}/repos/{V2_REPO}/actions/jobs/{job['id']}/logs", timeout=60)
            response.raise_for_status()
            try: archive = zipfile.ZipFile(io.BytesIO(response.content))
            except zipfile.BadZipFile:
                print(f"Warning: {platform} V2 job log was not ZIP", job["id"]); continue
            for name in archive.namelist():
                if not name.lower().endswith((".txt",".log")): continue
                log_text = archive.read(name).decode("utf-8",errors="replace")
                # A successful job log is not necessarily a completed scanner
                # report. Count only logs containing the platform's final
                # report signature, so missing output cannot masquerade as
                # a valid zero-signal day.
                valid_report = is_valid_v2_report(log_text, platform)
                if not valid_report:
                    continue
                log_count += 1
                parsed = parse_v2_log(log_text, platform, run.get("html_url",""))
                for symbol, item in parsed.items():
                    target = found.setdefault(symbol, {"symbol":symbol, "details":[], "runs":[]})
                    for detail in item["details"]:
                        if detail not in target["details"]: target["details"].append(detail)
                    for url in item["runs"]:
                        if url not in target["runs"]: target["runs"].append(url)
    return found, successful_runs, log_count

def parse_v4_artifact_archive(archive_bytes):
    """Extract the scanner JSON report from an Actions artifact ZIP."""
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        files = sorted(
            name for name in archive.namelist()
            if name.startswith("reports/") and name.endswith(".json")
        )
        if not files:
            raise RuntimeError("V4 artifact ZIP contains no reports/*.json file.")
        payload = json.loads(archive.read(files[-1]).decode("utf-8-sig"))
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("results"), list):
        return payload["results"]
    raise RuntimeError("V4 JSON report has an unsupported schema; expected a list or {results: [...]}.")


def latest_v4_report(workflow, artifact_name, start, end):
    runs = list_runs(V4_REPO, workflow, start, end, private_v4=True)
    runs = sorted([r for r in runs if r.get("status")=="completed" and r.get("conclusion")=="success"],
                  key=lambda r:r.get("created_at",""), reverse=True)
    for run in runs:
        artifacts = api_json(run["artifacts_url"], private_v4=True).get("artifacts",[])
        artifact = next((a for a in artifacts if a.get("name")==artifact_name and not a.get("expired")),None)
        if not artifact: continue
        response = V4.get(artifact["archive_download_url"],timeout=90)
        response.raise_for_status()
        try:
            rows = parse_v4_artifact_archive(response.content)
        except (zipfile.BadZipFile, json.JSONDecodeError, RuntimeError) as exc:
            print(f"Warning: skip invalid V4 artifact {artifact_name} from run {run.get('id')}: {exc}")
            continue
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            print(f"Warning: skip V4 artifact {artifact_name} from run {run.get('id')}: rows must be a list of objects")
            continue
        try:
            build_v4_symbol_map(rows)
        except (TypeError, ValueError, RuntimeError) as exc:
            print(f"Warning: skip invalid V4 rows in {artifact_name} from run {run.get('id')}: {exc}")
            continue
        return rows, run
    raise RuntimeError(f"当天没有找到 {artifact_name} 成功扫描报告。")

def base_symbol(value):
    value = str(value or "").strip().upper()
    if "/" in value: value = value.split("/",1)[0]
    if "-" in value: value = value.split("-",1)[0]
    if value.endswith(":USDT"): value = value[:-5]
    if value.endswith("USDT"): value = value[:-4]
    return value

def validated_v4_score(row):
    """Require a finite numeric V4 score in the scanner's 0-100 scoring range."""
    raw = row.get("score")
    if isinstance(raw, bool) or raw is None:
        raise RuntimeError("V4 report row has a missing or invalid score.")
    try:
        score = float(raw)
    except (TypeError, ValueError):
        raise RuntimeError(f"V4 report row has a non-numeric score: {raw!r}")
    import math
    if not math.isfinite(score) or not 0 <= score <= 100:
        raise RuntimeError(f"V4 report score is outside the valid 0-100 range: {raw!r}")
    return score


def build_v4_symbol_map(v4_rows):
    """Validate V4 rows, normalize symbols, and reject collisions."""
    v4map = {}
    allowed_directions = {"偏多", "偏空", "观望"}
    for row in v4_rows:
        symbol = base_symbol(row.get("symbol") or row.get("base"))
        if not symbol:
            raise RuntimeError("V4 report contains a row without a recognizable symbol.")
        if row.get("direction") not in allowed_directions:
            raise RuntimeError(f"V4 report row has an invalid direction for {symbol}.")
        validated_v4_score(row)
        if symbol in v4map:
            previous = v4map[symbol].get("symbol") or v4map[symbol].get("base")
            current = row.get("symbol") or row.get("base")
            raise RuntimeError(
                f"V4 report has duplicate normalized symbol {symbol}: {previous} / {current}"
            )
        v4map[symbol] = row
    return v4map


def v4_qualified_symbol_map(v4_rows):
    """Only formal candidates and watch-list rows can qualify for a V2+V4 intersection."""
    qualified = []
    for row in v4_rows:
        direction = row.get("direction")
        score = validated_v4_score(row)
        if (direction in ("偏多", "偏空") and score >= 80) or (
            direction == "观望" and 70 <= score < 80
        ):
            qualified.append(row)
    return build_v4_symbol_map(qualified)


def render_exchange(platform, v2, v2_runs, v2_logs, v4_rows, v4_run):
    v4map = build_v4_symbol_map(v4_rows)
    qualified_map = v4_qualified_symbol_map(v4_rows)
    common = [(v2[s],qualified_map[s]) for s in sorted(v2) if s in qualified_map]
    v2_lines = [f"【{platform}】V2独立筛选",f"成功运行：{v2_runs}次；读取日志：{v2_logs}份；有效币种：{len(v2)}"]
    if v2:
        for symbol in sorted(v2):
            v2_lines.append(f"{symbol}：{'；'.join(v2[symbol]['details'])}")
    else:
        v2_lines.append("当日没有提取到有效V2信号。")
    v4_lines = [f"【{platform}】V4独立筛选",f"扫描币种：{len(v4map)}；报告时间：{v4_run.get('created_at','')} UTC"]
    formal = [x for x in v4_rows if x.get("direction") in ("偏多","偏空") and float(x.get("score",0) or 0) >= 80]
    watch = [x for x in v4_rows if x.get("direction") == "观望" and 70 <= float(x.get("score",0) or 0) < 80]
    v4_lines.extend([f"正式候选：{len(formal)}；观察名单：{len(watch)}"])
    for x in sorted(formal,key=lambda x:float(x.get("score",0) or 0),reverse=True)[:10]:
        v4_lines.append(f"{x.get('symbol')}｜{x.get('direction')}｜评分{x.get('score')}｜量比{x.get('volume_ratio')}｜RSI{x.get('rsi_1h')}｜{x.get('reasons','')}")
    if not formal: v4_lines.append("没有正式候选。")
    for x in sorted(watch,key=lambda x:float(x.get("score",0) or 0),reverse=True)[:10]:
        v4_lines.append(f"观察：{x.get('symbol')}｜评分{x.get('score')}｜{x.get('risk_notes','')}")
    joint_lines = [f"【{platform}】V2 + V4联合筛选",f"V2有效币种：{len(v2)}；V4扫描币种：{len(v4map)}；V4正式/观察对象：{len(qualified_map)}；交集：{len(common)}"]
    for a,b in common:
        v4_class = "正式候选" if b.get("direction") in ("偏多","偏空") and float(b.get("score",0) or 0) >= 80 else "观察名单"
        joint_lines.extend([f"币种：{a['symbol']}",f"V2：{'；'.join(a['details'])}",
                            f"V4分类：{v4_class}",f"V4：{b.get('direction','未知')}｜评分 {b.get('score','未知')}",
                            f"趋势：1小时 {b.get('trend_1h','未知')} / 4小时 {b.get('trend_4h','未知')}",
                            f"量比：{b.get('volume_ratio','未知')}｜RSI：{b.get('rsi_1h','未知')}",
                            f"依据：{b.get('reasons','无')}",f"风险：{b.get('risk_notes','无')}","----------------"])
    if not common: joint_lines.append("当前日期没有找到同时出现在V2有效信号和V4扫描报告中的币种。")
    return v2_lines, v4_lines, joint_lines, len(common)

MAX_PUSH_BODY_CHARS = 28000


def prepare_push_body(body, max_chars=MAX_PUSH_BODY_CHARS):
    """Keep the WeChat payload bounded and make any omission explicit."""
    if len(body) <= max_chars:
        return body
    marker = "\n\n【推送内容过长，已截断；完整报告请查看本次 GitHub Actions 日志】"
    keep = max_chars - len(marker)
    if keep <= 0:
        raise ValueError("Push body limit is too small.")
    return body[:keep].rstrip() + marker


def push(title, body):
    key = os.environ.get("SERVERCHAN_KEY_2","").strip()
    if not key: raise RuntimeError("缺少 SERVERCHAN_KEY_2，无法推送微信。")
    match = re.match(r"sctp(\d+)t",key)
    url = f"https://{match.group(1)}.push.ft07.com/send/{key}.send" if match else f"https://sctapi.ftqq.com/{key}.send"
    push_body = prepare_push_body(body)
    if len(push_body) < len(body):
        print(f"微信推送正文已按 {MAX_PUSH_BODY_CHARS} 字符限制截断；完整报告保留在 Actions 日志。")
    response = requests.post(url,json={"title":title[:30],"desp":push_body},timeout=30)
    response.raise_for_status()
    result = response.json()
    try:
        code = int(result.get("code"))
    except (TypeError, ValueError):
        code = -1
    if code != 0:
        raise RuntimeError(f"Server酱推送失败：{result}")

def main():
    if not V4_TOKEN: raise RuntimeError("缺少 V4_READ_TOKEN，无法读取私有 okx-quant-v4 仓库。")
    start,end,day = day_window()
    print(f"双平台 V2/V4 汇总｜北京时间 {day}｜UTC {zulu(start)} 至 {zulu(end)}")
    sections = {"v2":[],"v4":[],"joint":[]}
    counts = {}
    specs = [
      ("OKX","scan2.yml","market_scan_v4.yml","okx-quant-v4-reports"),
      ("Binance USDⓈ-M","binance_v2_scan.yml","binance_v4_scan.yml","binance-quant-v4-reports")
    ]
    for platform,v2wf,v4wf,artifact in specs:
        v2,nruns,nlogs = get_v2_signals(v2wf,platform,start,end)
        if nruns == 0 or nlogs == 0:
            raise RuntimeError(f"{platform} V2当天没有成功运行或没有可读取日志；拒绝将数据缺失当作零信号。")
        v4,run = latest_v4_report(v4wf,artifact,start,end)
        v2_lines,v4_lines,joint_lines,count = render_exchange(platform,v2,nruns,nlogs,v4,run)
        sections["v2"].extend(v2_lines + [""])
        sections["v4"].extend(v4_lines + [""])
        sections["joint"].extend(joint_lines + [""])
        counts[platform] = count
    message = "\n".join(
        [f"【双平台量化筛选日报｜北京时间 {day}】","",
         "========== 第一部分：V2独立筛选 =========="] + sections["v2"] +
        ["========== 第二部分：V4独立筛选 =========="] + sections["v4"] +
        ["========== 第三部分：V2 + V4联合筛选 =========="] + sections["joint"] +
        [f"共同币种统计：OKX {counts['OKX']}个；Binance {counts['Binance USDⓈ-M']}个",
         "联合筛选只比较同一交易所内的V2与V4，不跨交易所混合币种。",
         "仅作信号交叉核对，不构成投资建议，不会自动下单。"])
    print(message)
    push(f"双平台量化日报 OKX{counts['OKX']} BN{counts['Binance USDⓈ-M']}",message)
    print("Dual-exchange three-section report pushed successfully.")

if __name__ == "__main__":
    try: main()
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}")
        sys.exit(1)
