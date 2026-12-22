"""Read-only, bounded research collection with a frozen on-disk fixture.

The caller supplies the observation cutoff and retrieval timestamp. This
module does not schedule collection, notify, or trade.
"""
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from .okx_fetch import fetch_frozen_history
from .asof_contract import validate_history_asof
from .collection_audit import assess_collection
from .provenance import freeze_fixture_manifest


def collect_and_freeze(symbol, timeframe, period_ms, destination,
                       retrieved_at_utc, asof_ms, pages=3,
                       min_bars=200, opener=None):
    """Fetch public candles and freeze exact canonical bytes for research.

    Does not claim provenance authenticity beyond declared public endpoint.
    Rejects future/unclosed candles before writing.
    """
    try:
        retrieved_dt = datetime.fromisoformat(retrieved_at_utc.replace("Z", "+00:00"))
        if retrieved_dt.tzinfo is None or retrieved_dt.utcoffset().total_seconds() != 0:
            raise ValueError("retrieval timestamp must be UTC")
        retrieved_ms = int(retrieved_dt.timestamp() * 1000)
    except (AttributeError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid UTC retrieval timestamp") from exc
    if type(asof_ms) is not int or asof_ms < 0 or asof_ms > retrieved_ms:
        raise ValueError("as-of cutoff cannot exceed retrieval timestamp")
    path = Path(destination)
    if path.exists():
        raise FileExistsError("frozen fixture already exists")
    kwargs = {} if opener is None else {"opener": opener}
    fixture = fetch_frozen_history(symbol, timeframe, period_ms,
                                   pages=pages, **kwargs)
    validate_history_asof(fixture, asof_ms, min_bars=min_bars)
    quality = assess_collection(fixture, pages, min_bars=min_bars)
    if not quality["history_sufficient"]:
        raise ValueError("insufficient confirmed history for research")
    raw = (json.dumps(fixture, sort_keys=True, separators=(",", ":"),
                      allow_nan=False) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write a complete fsynced temp file, then publish without overwriting.
    fd, temporary = tempfile.mkstemp(prefix=".v34-fixture-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        # Atomic no-overwrite publication on the same filesystem.
        os.link(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    manifest = freeze_fixture_manifest(
        path, "okx-public-rest", retrieved_at_utc,
        endpoint="https://www.okx.com/api/v5/market/history-candles")
    return {"path": str(path), "manifest": manifest,
            "quality": quality, "asof_ms": asof_ms,
            "research_only": True}
