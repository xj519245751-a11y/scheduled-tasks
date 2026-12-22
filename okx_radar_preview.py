"""Offline-only preview of the existing OKX radar notification formatter.

Never calls ServerChan or the scanner. Reads an existing radar-result.json,
renders the same ranked digest, and writes a JSON preview artifact.
"""
import argparse
import datetime as dt
import json
from pathlib import Path
import okx_radar_notify as notifier


def preview(report_path, output_path):
    source = Path(report_path)
    if not source.is_file():
        raise ValueError("Radar result file missing")
    output = Path(output_path)
    if source.resolve() == output.resolve():
        raise ValueError("Preview output must not overwrite radar result")
    original_result = notifier.RESULT
    original_send = notifier.send
    captured = []
    try:
        notifier.RESULT = source
        notifier.send = lambda title, message: captured.append((title, message))
        # Never pass a scan failure to the preview: it could produce an
        # operational failure alert instead of a research digest.
        import os
        previous = os.environ.get("RADAR_SCAN_STATUS")
        os.environ["RADAR_SCAN_STATUS"] = "success"
        try:
            notifier.main()
        finally:
            if previous is None:
                os.environ.pop("RADAR_SCAN_STATUS", None)
            else:
                os.environ["RADAR_SCAN_STATUS"] = previous
    finally:
        notifier.RESULT = original_result
        notifier.send = original_send
    if len(captured) != 1:
        raise RuntimeError("Expected exactly one rendered digest")
    title, message = captured[0]
    result = {
        "schema_version": 1,
        "mode": "offline_preview",
        "sent": False,
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "source": source.name,
        "title": title,
        "message": message,
    }
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("RADAR_PREVIEW_CREATED", output)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default="radar-result.json")
    parser.add_argument("--output", default="radar-notification-preview.json")
    args = parser.parse_args()
    preview(args.report, args.output)
