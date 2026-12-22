"""Offline end-to-end research pipeline for an already frozen OKX fixture.

No network calls, notifications, orders, or production imports.
"""
from pathlib import Path
from datetime import datetime
import json

from .asof_contract import validate_history_asof
from .readiness import research_readiness
from .provenance import freeze_fixture_manifest
from .research_report import research_replay_report
from .report_store import save_research_report
from .research_receipt import build_research_receipt, receipt_fingerprint


def run_frozen_research(fixture_path, report_path, retrieved_at_utc,
                        warmup_bars=200, asof_ms=None,
                        requested_pages=None):
    """Audit, replay, persist, and bind immutable source/report fingerprints.

    Source metadata is a declaration, not proof of exchange authenticity.
    """
    path = Path(fixture_path)
    fixture = json.loads(path.read_bytes())
    source = fixture.get("source")
    endpoint = ("https://www.okx.com/api/v5/market/history-candles"
                if source == "okx-public-rest" else None)
    manifest = freeze_fixture_manifest(
        path, source, retrieved_at_utc, endpoint=endpoint)
    if asof_ms is not None:
        retrieved = datetime.fromisoformat(
            manifest["retrieved_at_utc"].replace("Z", "+00:00"))
        if type(asof_ms) is not int or asof_ms < 0 or asof_ms > int(retrieved.timestamp() * 1000):
            raise ValueError("as-of cutoff exceeds declared retrieval time")
        validate_history_asof(fixture, asof_ms, min_bars=warmup_bars)
    readiness = None
    if requested_pages is not None:
        if asof_ms is None:
            raise ValueError("asof_ms required for collection readiness")
        readiness = research_readiness(fixture, requested_pages, asof_ms,
                                       min_bars=warmup_bars)
        if not readiness["allow_replay"]:
            raise ValueError("insufficient confirmed history for research replay")
    report = research_replay_report(fixture, warmup_bars=warmup_bars)
    # Persist the research boundary with the report itself, so its digest
    # changes when the historical as-of assumption changes.
    report = {**report, "asof_ms": asof_ms,
              "warmup_bars": warmup_bars,
              "fixture_sha256": manifest["sha256"],
              "collection_readiness": readiness}
    saved = save_research_report(report_path, report)
    receipt = build_research_receipt(
        path, manifest, report_path, saved["sha256"])
    return {"manifest": manifest, "asof_ms": asof_ms, "report": report,
            "report_sha256": saved["sha256"],
            "receipt": receipt,
            "receipt_sha256": receipt_fingerprint(receipt),
            "research_only": True}
