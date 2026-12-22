"""Offline durable ledger tests; no API, production jobs, or notifications."""
import tempfile
from pathlib import Path
import unittest

from v34_research.event_ledger import ResearchEventLedger


def event(event_id="id-1", observed=300000):
    return {
        "event_id": event_id,
        "symbol": "TEST-USDT-SWAP",
        "timeframe": "1m",
        "type": "regular_bearish",
        "confirmed_close_ms": 240000,
        "observed_ms": observed,
        "research_only": True,
    }


class LedgerTests(unittest.TestCase):
    def test_insert_and_repeat(self):
        with ResearchEventLedger(":memory:") as ledger:
            self.assertTrue(ledger.record(event()))
            self.assertFalse(ledger.record(event(observed=360000)))
            row = ledger.get("id-1")
            self.assertEqual(row["observations"], 2)
            self.assertEqual(row["first_observed_ms"], 300000)
            self.assertEqual(row["last_observed_ms"], 360000)

    def test_persistence_across_reopen(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "research" / "events.sqlite"
            with ResearchEventLedger(path) as ledger:
                self.assertTrue(ledger.record(event()))
            with ResearchEventLedger(path) as ledger:
                self.assertFalse(ledger.record(event(observed=420000)))
                self.assertEqual(ledger.get("id-1")["observations"], 2)

    def test_collision_rejected(self):
        with ResearchEventLedger(":memory:") as ledger:
            ledger.record(event())
            changed = event()
            changed["symbol"] = "OTHER-USDT-SWAP"
            with self.assertRaises(ValueError):
                ledger.record(changed)
            self.assertEqual(ledger.get("id-1")["observations"], 1)

    def test_reject_production_and_premature_event(self):
        with ResearchEventLedger(":memory:") as ledger:
            live = event()
            live["research_only"] = False
            with self.assertRaises(ValueError):
                ledger.record(live)
            with self.assertRaises(ValueError):
                ledger.record(event(observed=239999))
            self.assertIsNone(ledger.get("id-1"))

    def test_late_backfill_does_not_rewrite_first_seen(self):
        with ResearchEventLedger(":memory:") as ledger:
            ledger.record(event(observed=420000))
            ledger.record(event(observed=300000))
            row = ledger.get("id-1")
            self.assertEqual(row["first_observed_ms"], 420000)
            self.assertEqual(row["last_observed_ms"], 420000)

    def test_reopen_after_rejected_collision_preserves_data(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "events.sqlite"
            with ResearchEventLedger(path) as ledger:
                self.assertTrue(ledger.record(event()))
                collision = event()
                collision["timeframe"] = "4H"
                with self.assertRaises(ValueError):
                    ledger.record(collision)
            with ResearchEventLedger(path) as ledger:
                self.assertEqual(ledger.get("id-1")["observations"], 1)
                self.assertFalse(ledger.record(event(observed=360000)))
                self.assertEqual(ledger.get("id-1")["observations"], 2)

    def test_reject_incomplete_event_without_insert(self):
        with ResearchEventLedger(":memory:") as ledger:
            incomplete = event()
            del incomplete["confirmed_close_ms"]
            with self.assertRaises(ValueError):
                ledger.record(incomplete)
            self.assertIsNone(ledger.get("id-1"))

    def test_reject_nonfinite_payload_without_partial_insert(self):
        with ResearchEventLedger(":memory:") as ledger:
            invalid = event()
            invalid["extra_score"] = float("nan")
            with self.assertRaises(ValueError):
                ledger.record(invalid)
            self.assertIsNone(ledger.get("id-1"))
            self.assertTrue(ledger.record(event()))

    def test_observation_counter_survives_three_restarts(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "events.sqlite"
            for observed in (300000, 360000, 420000):
                with ResearchEventLedger(path) as ledger:
                    ledger.record(event(observed=observed))
            with ResearchEventLedger(path) as ledger:
                row = ledger.get("id-1")
                self.assertEqual(row["observations"], 3)
                self.assertEqual(row["first_observed_ms"], 300000)
                self.assertEqual(row["last_observed_ms"], 420000)

    def test_multiple_independent_ids(self):
        with ResearchEventLedger(":memory:") as ledger:
            self.assertTrue(ledger.record(event("id-1")))
            self.assertTrue(ledger.record(event("id-2")))
            self.assertEqual(ledger.get("id-1")["observations"], 1)
            self.assertEqual(ledger.get("id-2")["observations"], 1)


if __name__ == "__main__":
    unittest.main()
