"""Conservative offline readiness gate for historical divergence research."""
from .collection_audit import assess_collection
from .asof_contract import validate_history_asof


def research_readiness(fixture, requested_pages, asof_ms, min_bars=200):
    """Fail closed before research replay; never infer exchange completeness."""
    collection = assess_collection(fixture, requested_pages,
                                   min_bars=min_bars)
    cutoff = validate_history_asof(fixture, asof_ms, min_bars=min_bars)
    ready = collection["history_sufficient"] and cutoff["status"] == "READY"
    return {
        "status": "READY" if ready else "INSUFFICIENT_WARMUP",
        "allow_replay": bool(ready),
        "collection": collection,
        "asof_ms": cutoff["asof_ms"],
        "last_close_ms": cutoff["last_close_ms"],
        "research_only": True,
    }
