"""Read-only, bounded research collection with a frozen on-disk fixture.

The caller supplies the observation cutoff and retrieval timestamp. This
module does not schedule collection, notify, or trade.
"""
import json
from pathlib import Path
from .okx_fetch import fetch_frozen_history
from .asof_contract import validate_history_asof
from .collection_audit import assess_collection
from .provenance import freeze_fixture_manifest
from .report_store import save_research_report


def collect_and_freeze(symbol, timeframe, period_ms, destination,
                       retrieved_at_utc, asof_ms, pages=3,
                       min_bars=200, opener=None):
    """Fetch public candles and freeze exact canonical bytes for research.

    Does not claim provenance authenticity beyond declared public endpoint.
    Rejects future/unclosed candles before writing.
    """
    kwargs = {} if opener is None else {"opener": opener}
    fixture = fetch_frozen_history(symbol, timeframe, period_ms,
                                   pages=pages, **kwargs)
    validate_history_asof(fixture, asof_ms, min_bars=min_bars)
    quality = assess_collection(fixture, pages, min_bars=min_bars)
    if not quality["history_sufficient"]:
        raise ValueError("insufficient confirmed history for research")
    path = Path(destination)
    if path.exists():
        raise FileExistsError("frozen fixture already exists")
    raw = (json.dumps(fixture, sort_keys=True, separators=(",", ":"),
                      allow_nan=False) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive create prevents silently overwriting historical evidence.
    with path.open("xb") as stream:
        stream.write(raw)
    manifest = freeze_fixture_manifest(
        path, "okx-public-rest", retrieved_at_utc,
        endpoint="https://www.okx.com/api/v5/market/history-candles")
    return {"path": str(path), "manifest": manifest,
            "quality": quality, "asof_ms": asof_ms,
            "research_only": True}
