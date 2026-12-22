"""ServerChan notifier for the independent OKX V3.3 research radar."""
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

RESULT = Path("radar-result.json")
GROUP_NAMES = {
    "long_up": "长期向上", "long_down": "长期向下",
    "medium_up": "中期向上", "medium_down": "中期向下",
    "short_up": "短期向上", "short_down": "短期向下",
}

def send(title, message):
    key = os.environ.get("SERVERCHAN_KEY", "").strip()
    if not key:
        raise RuntimeError("SERVERCHAN_KEY is missing")
    url = "https://sctapi.ftqq.com/" + key + ".send"
    body = urllib.parse.urlencode({"title": title, "desp": message}).encode()
    request = urllib.request.Request(url, data=body, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        # Never print exceptions that might contain the secret-bearing URL.
        raise RuntimeError("ServerChan request or response failed") from None
    if payload.get("code") != 0:
        raise RuntimeError("ServerChan rejected notification (nonzero code)")
    print("SERVERCHAN_ACCEPTED code=0; verify final delivery on phone")

def main():
    status = os.environ.get("RADAR_SCAN_STATUS", "unknown")
    if status != "success" or not RESULT.is_file():
        send("OKX 雷达扫描异常", "独立雷达扫描失败或缺少结果文件，请查看 GitHub Actions。")
        return
    report = json.loads(RESULT.read_text(encoding="utf-8"))
    if report.get("engine") != "V3.3" or report.get("config", {}).get("mode") != "multi":
        raise RuntimeError("Unexpected radar engine or scan mode")
    if report.get("rule") != "strict-v3.3-liquidity":
        raise RuntimeError("Unexpected radar rule")
    signals = []
    groups = report.get("groups_symbols", {})
    for group, label in GROUP_NAMES.items():
        for symbol in groups.get(group, {}).get("A", []):
            signals.append(f"- {label}: {symbol}")
    errors = report.get("errors", [])
    if not signals and not errors:
        print("NO_A_SIGNALS: notification skipped")
        return
    snapshot = report.get("snapshot_utc", "unknown")
    request_id = report.get("config", {}).get("request_id", "unknown")
    header = f"快照：{snapshot}\n请求：{request_id}\n数据缺失：{len(errors)}"
    if signals:
        title = f"OKX 雷达 A 级研究信号 {len(signals)} 条"
        message = header + "\n\n" + "\n".join(signals[:40])
        if len(signals) > 40:
            message += f"\n另有 {len(signals)-40} 条，详见 Actions 结果。"
        message += "\n\nA/B/C 为研究等级，不是交易建议或胜率。"
    else:
        title = "OKX 雷达数据覆盖异常"
        message = header + "\n本次没有 A 级信号，请检查 Actions 结果。"
    send(title, message)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("NOTIFICATION_FAILED:", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
