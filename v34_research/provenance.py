"""Offline provenance manifest for frozen historical research fixtures.

No HTTP requests, exchange access, or production side effects.
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ALLOWED_SOURCES = {"okx-public-rest", "synthetic"}


def _utc_timestamp(value):
    if not isinstance(value, str):
        raise ValueError("UTC timestamp string required")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid ISO8601 timestamp") from exc
    if dt.tzinfo is None or dt.utcoffset().total_seconds() != 0:
        raise ValueError("timestamp must be UTC")
    return dt


def freeze_fixture_manifest(fixture_path, source, retrieved_at_utc,
                            endpoint=None):
    """Fingerprint exact bytes; don't imply an unverified source is authentic."""
    if source not in ALLOWED_SOURCES:
        raise ValueError("unsupported source")
    _utc_timestamp(retrieved_at_utc)
    if source == "okx-public-rest" and (
        not isinstance(endpoint, str) or
        not endpoint.startswith("https://www.okx.com/api/v5/market/")
    ):
        raise ValueError("OKX public market endpoint required")
    if source == "synthetic" and endpoint is not None:
        raise ValueError("synthetic fixture cannot have exchange endpoint")
    path = Path(fixture_path)
    raw = path.read_bytes()
    parsed = json.loads(raw)
    if not isinstance(parsed, dict) or not isinstance(parsed.get("candles"), list):
        raise ValueError("invalid fixture structure")
    if parsed.get("source") != source:
        raise ValueError("fixture source does not match manifest")
    return {
        "schema": "v34-fixture-provenance-v1",
        "source": source,
        "retrieved_at_utc": retrieved_at_utc,
        "endpoint": endpoint,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "candle_count": len(parsed["candles"]),
    }


def verify_fixture_manifest(fixture_path, manifest):
    """Verify bytes and declared source; cannot prove upstream authenticity."""
    if not isinstance(manifest, dict) or manifest.get("schema") != "v34-fixture-provenance-v1":
        return False
    try:
        expected = freeze_fixture_manifest(
            fixture_path, manifest["source"], manifest["retrieved_at_utc"],
            manifest.get("endpoint"),
        )
    except (ValueError, KeyError, OSError, TypeError):
        return False
    return expected == manifest
