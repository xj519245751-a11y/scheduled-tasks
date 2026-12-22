"""Immutable research run receipt for frozen fixture + report checksums."""
import hashlib
import json
from pathlib import Path

from .provenance import verify_fixture_manifest
from .report_store import load_research_report


def build_research_receipt(fixture_path, fixture_manifest, report_path,
                           report_sha256):
    """Bind exact fixture and report bytes without asserting market authenticity."""
    if not verify_fixture_manifest(fixture_path, fixture_manifest):
        raise ValueError("fixture provenance verification failed")
    report = load_research_report(report_path, report_sha256)
    fixture = json.loads(Path(fixture_path).read_bytes())
    if report.get("fixture_sha256") is not None and report["fixture_sha256"] != fixture_manifest["sha256"]:
        raise ValueError("report fixture fingerprint mismatch")
    if fixture.get("symbol") != report.get("symbol"):
        raise ValueError("fixture/report symbol mismatch")
    if fixture.get("timeframe") != report.get("timeframe"):
        raise ValueError("fixture/report timeframe mismatch")
    return {
        "schema": "v34-research-receipt-v1",
        "fixture_sha256": fixture_manifest["sha256"],
        "report_sha256": report_sha256,
        "symbol": fixture["symbol"],
        "timeframe": fixture["timeframe"],
        "source_declared": fixture_manifest["source"],
        "asof_ms": report.get("asof_ms"),
        "warmup_bars": report.get("warmup_bars"),
        "research_only": True,
    }


def receipt_fingerprint(receipt):
    if not isinstance(receipt, dict) or receipt.get("schema") != "v34-research-receipt-v1":
        raise ValueError("invalid receipt")
    raw = json.dumps(receipt, sort_keys=True, separators=(",", ":"),
                     allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
