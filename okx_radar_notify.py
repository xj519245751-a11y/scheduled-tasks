"""Read-only V3.3 research digest delivered through ServerChan."""
import datetime as dt
import hashlib
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

RESULT = Path("radar-result.json")
CONFIG = Path(__file__).with_name("okx-radar-config.json")

def load_config():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    if cfg.get("schema_version") != 1 or cfg.get("schedule", {}).get("enabled") is not False:
        raise RuntimeError("Unsupported configuration or schedule flag")
    if cfg.get("execution", {}).get("automatic_trading") is not False:
        raise RuntimeError("Automatic trading must remain disabled")
    if cfg.get("engine", {}).get("version") != "V3.3" or cfg["engine"].get("rule") != "strict-v3.3-liquidity":
        raise RuntimeError("Unsupported radar engine or rule")
    n = cfg.get("ranking", {}).get("max_per_direction")
    hours = cfg.get("notification", {}).get("digest_window_hours")
    if type(n) is not int or not 1 <= n <= 30 or type(hours) is not int or hours not in (1, 2, 3, 4, 6, 8, 12, 24):
        raise RuntimeError("Invalid ranking limit or digest window")
    budget = cfg["notification"].get("daily_delivery_budget")
    if type(budget) is not int or budget != 4:
        raise RuntimeError("This workflow currently supports exactly four daily notification slots")
    if cfg["notification"].get("provider") != "serverchan":
        raise RuntimeError("Unsupported notification provider")
    return cfg

HORIZONS = ("long", "medium", "short")
LABELS = {"long": "长期", "medium": "中期", "short": "短期"}
SIDES = {"up": "看涨", "down": "看跌"}

def send(title, message):
    key = os.environ.get("SERVERCHAN_KEY", "").strip()
    if not key:
        raise RuntimeError("SERVERCHAN_KEY is missing")
    url = "https://sctapi.ftqq.com/" + key + ".send"
    body = urllib.parse.urlencode({"title": title, "desp": message}).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        raise RuntimeError("ServerChan request/response failed") from None
    if payload.get("code") != 0:
        raise RuntimeError("ServerChan rejected notification") from None
    print("SERVERCHAN_ACCEPTED code=0; verify final delivery on phone")

def qualified(record):
    if set(record.get("multi_timeframe", {})) != {"1D", "4H", "1H", "15m"}:
        return False
    if record.get("detail_errors"):
        return False
    return record.get("liquidity_quality", {}).get("liquidity_pass") is True

def rank(record, side):
    groups = record["groups"]
    grades = [groups.get(f"{h}_{side}", {}).get("grade", "C") for h in HORIZONS]
    opposite = "down" if side == "up" else "up"
    opposing_b = sum(groups.get(f"{h}_{opposite}", {}).get("grade") in ("A", "B") for h in HORIZONS)
    if opposing_b:
        return None  # Do not advertise contradictory directional signals.
    score = sum(3 if g == "A" else 1 if g == "B" else 0 for g in grades)
    if score == 0:
        return None
    return score, grades

def prepare():
    """Create stable per-window notification key; no network calls."""
    cfg = load_config()
    status = os.environ.get("RADAR_SCAN_STATUS", "unknown")
    now = dt.datetime.now(dt.timezone.utc)
    if status == "success" and RESULT.is_file():
        report = json.loads(RESULT.read_text(encoding="utf-8"))
        if report.get("engine") != "V3.3" or report.get("rule") != "strict-v3.3-liquidity" or report.get("config", {}).get("mode") != "multi":
            raise RuntimeError("Unexpected radar output")
        snapshot = dt.datetime.fromisoformat(report["snapshot_utc"].replace("Z", "+00:00"))
        if snapshot.tzinfo is None:
            raise RuntimeError("Snapshot missing timezone")
        snapshot = snapshot.astimezone(dt.timezone.utc)
        # Sending stale/future reports is unsafe. Offline preview uses main(),
        # not prepare(), and can still render historical snapshots.
        hours = cfg["notification"]["digest_window_hours"]
        if snapshot.date() != now.date() or snapshot.hour // hours != now.hour // hours or snapshot > now:
            raise RuntimeError("Stale, future, or cross-window radar snapshot")
        # One successful digest per 4-hour UTC candle window, even on manual reruns.
        hours = cfg["notification"]["digest_window_hours"]
        window = snapshot.strftime("%Y%m%d") + f"-{snapshot.hour // hours}"
        identity = "digest-v1:" + window
    else:
        # Scan failures alert at most once per UTC day.
        identity = "scan-error-v1:" + now.strftime("%Y%m%d")
    Path(".radar-notify-key").write_text(hashlib.sha256(identity.encode()).hexdigest())
    Path(".radar-notify-day").write_text(now.strftime("%Y%m%d"))
    print("NOTIFICATION_WINDOW_PREPARED", identity)


def main():
    cfg = load_config()
    status = os.environ.get("RADAR_SCAN_STATUS", "unknown")
    if status != "success" or not RESULT.is_file():
        send("OKX 雷达扫描异常", "独立雷达扫描失败或缺少结果文件，请查看 GitHub Actions。")
        return
    report = json.loads(RESULT.read_text(encoding="utf-8"))
    if report.get("engine") != "V3.3" or report.get("rule") != "strict-v3.3-liquidity":
        raise RuntimeError("Unexpected radar engine/rule")
    if report.get("config", {}).get("mode") != "multi":
        raise RuntimeError("Unexpected radar scan mode")
    records = report.get("records")
    if not isinstance(records, list) or not records:
        raise RuntimeError("Missing radar records")
    snapshot = report.get("snapshot_utc", "unknown")
    errors = report.get("errors", [])
    counts = report.get("groups", {})
    sections = []
    for side in ("up", "down"):
        candidates = []
        for record in records:
            if not qualified(record):
                continue
            result = rank(record, side)
            if result is None:
                continue
            score, grades = result
            candidates.append((score, record["instId"], grades))
        candidates.sort(key=lambda x: (-x[0], x[1]))
        limit = cfg["ranking"]["max_per_direction"]
        sections.append(f"### {SIDES[side]}观察榜（展示前{limit}，符合筛选 {len(candidates)} 个）")
        if not candidates:
            sections.append("本次没有满足完整四周期、流动性及方向冲突排除条件的候选。")
        for score, symbol, grades in candidates[:limit]:
            grade_text = " / ".join(f"{LABELS[h]}{g}" for h, g in zip(HORIZONS, grades))
            sections.append(f"- {symbol}: {grade_text}")
        sections.append("")
    a_count = sum(counts.get(f"{h}_{side}", {}).get("A", 0) for h in HORIZONS for side in ("up", "down"))
    b_count = sum(counts.get(f"{h}_{side}", {}).get("B", 0) for h in HORIZONS for side in ("up", "down"))
    c_count = sum(counts.get(f"{h}_{side}", {}).get("C", 0) for h in HORIZONS for side in ("up", "down"))
    message = "\n".join([
        f"行情快照（UTC）：{snapshot}",
        f"A/B/C 方向记录：{a_count}/{b_count}/{c_count}（非去重币数）",
        f"完整四周期：{report.get('four_period_complete', '未知')}",
        f"数据缺失：{len(errors)}；流动性未通过或周期不完整的合约不入榜。",
        "",
        *sections,
        "榜单排序仅按同向 A/B 等级数量，非预测胜率。",
        "C 类保留在完整结果中，不作为优先方向候选。",
        "本结果为历史快照，研究等级不等于确定涨跌或交易建议。",
        "完整逐币四周期与流动性指标见 GitHub Actions 的 radar-result.json。",
    ])
    send(f"OKX 雷达 A/B/C 方向观察榜（A:{a_count}）", message)

if __name__ == "__main__":
    try:
        if len(sys.argv) == 2 and sys.argv[1] == "--prepare":
            prepare()
        elif len(sys.argv) == 2 and sys.argv[1] == "--send":
            main()
        else:
            raise RuntimeError("Specify --prepare or --send")
    except Exception as exc:
        print("NOTIFICATION_FAILED:", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
