"""Fail-closed completeness assessment for bounded OKX research collection."""
from .history_audit import audit_history_fixture


def assess_collection(fixture, requested_pages, min_bars=200):
    """Distinguish structurally valid but insufficient history from ready.

    Cannot prove that the exchange has no older data. Never claim completeness
    beyond the returned contiguous candles.
    """
    if type(requested_pages) is not int or not 1 <= requested_pages <= 20:
        raise ValueError("requested_pages must be 1..20")
    audit = audit_history_fixture(fixture, min_bars=min_bars)
    count = audit["count"]
    return {
        "status": audit["status"],
        "count": count,
        "min_bars": min_bars,
        "requested_pages": requested_pages,
        "max_requested_rows": requested_pages * 100,
        "history_sufficient": count >= min_bars,
        "exchange_history_exhausted": None,
        "research_only": True,
    }
