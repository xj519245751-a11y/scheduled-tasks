"""Research-only SQLite event ledger. Never imports or sends production alerts."""
import json
import sqlite3
from pathlib import Path


class ResearchEventLedger:
    """Persistent, idempotent divergence observations. Local SQLite only."""

    def __init__(self, path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=5)
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS research_events (
                event_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                event_type TEXT NOT NULL,
                confirmed_close_ms INTEGER NOT NULL,
                first_observed_ms INTEGER NOT NULL,
                last_observed_ms INTEGER NOT NULL,
                observations INTEGER NOT NULL CHECK(observations >= 1),
                payload_json TEXT NOT NULL
            )
        """)
        self.db.commit()

    def record(self, event):
        """Return True only for a newly inserted event; False for a repeat.

        Reject a reused event ID with inconsistent immutable identity.
        first_observed_ms is the first actual invocation, not an inferred
        historical detection time. Never emit a notification.
        """
        required = ("event_id", "symbol", "timeframe", "type",
                    "confirmed_close_ms", "observed_ms", "research_only")
        if not isinstance(event, dict) or any(k not in event for k in required):
            raise ValueError("incomplete research event")
        if event["research_only"] is not True:
            raise ValueError("only research events accepted")
        identity = (event["event_id"], event["symbol"], event["timeframe"],
                    event["type"], event["confirmed_close_ms"])
        if any(not isinstance(x, str) or not x for x in identity[:4]):
            raise ValueError("invalid event identity")
        if any(type(x) is not int or x < 0 for x in
               (event["confirmed_close_ms"], event["observed_ms"])):
            raise ValueError("invalid timestamps")
        if event["observed_ms"] < event["confirmed_close_ms"]:
            raise ValueError("observation predates confirmation")
        payload = json.dumps(event, sort_keys=True, allow_nan=False)
        with self.db:
            row = self.db.execute(
                "SELECT symbol,timeframe,event_type,confirmed_close_ms "
                "FROM research_events WHERE event_id=?", (identity[0],)
            ).fetchone()
            if row:
                if tuple(row) != identity[1:]:
                    raise ValueError("event ID collision or changed identity")
                self.db.execute(
                    "UPDATE research_events SET observations=observations+1, "
                    "last_observed_ms=MAX(last_observed_ms, ?) WHERE event_id=?",
                    (event["observed_ms"], identity[0]),
                )
                return False
            self.db.execute(
                "INSERT INTO research_events VALUES (?,?,?,?,?,?,?,?,?)",
                (*identity, event["observed_ms"], event["observed_ms"], 1,
                 payload),
            )
            return True

    def get(self, event_id):
        row = self.db.execute(
            "SELECT event_id,first_observed_ms,last_observed_ms,observations "
            "FROM research_events WHERE event_id=?", (event_id,)
        ).fetchone()
        return dict(zip(("event_id", "first_observed_ms",
                         "last_observed_ms", "observations"), row)) if row else None

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
