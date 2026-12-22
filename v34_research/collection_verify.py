"""Verification of frozen research collection evidence before replay."""
from pathlib import Path
import json
from datetime import datetime
from .provenance import verify_fixture_manifest
from .readiness import research_readiness


def verify_frozen_collection(path, manifest, asof_ms, requested_pages,
                             min_bars=200):
    """Check exact bytes, declared source, and replay readiness.

    SHA-256 integrity does not authenticate the exchange as the data source.
    """
    if not isinstance(manifest, dict):
        raise ValueError("fixture manifest required")
    if manifest.get("source") != "okx-public-rest":
        raise ValueError("expected declared public OKX source")
    if not verify_fixture_manifest(path, manifest):
        raise ValueError("frozen fixture checksum mismatch")
    retrieved = datetime.fromisoformat(
        manifest["retrieved_at_utc"].replace("Z", "+00:00"))
    if type(asof_ms) is not int or asof_ms < 0 or asof_ms > int(retrieved.timestamp() * 1000):
        raise ValueError("as-of cutoff exceeds declared retrieval time")
    fixture = json.loads(Path(path).read_bytes())
    if fixture.get("source") != "okx-public-rest":
        raise ValueError("fixture source does not match manifest")
    readiness = research_readiness(fixture, requested_pages, asof_ms,
                                   min_bars=min_bars)
    if not readiness["allow_replay"]:
        raise ValueError("frozen fixture not ready for replay")
    return {"verified_sha256": manifest["sha256"],
            "symbol": fixture["symbol"],
            "timeframe": fixture["timeframe"],
            "readiness": readiness, "research_only": True}
