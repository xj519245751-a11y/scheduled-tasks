"""Atomic offline report storage tests."""
import json
import tempfile
import unittest
from pathlib import Path

from v34_research.report_store import (
    load_research_report, save_research_report,
)


def report():
    return {"schema": "v34-research-replay-report-v1",
            "research_only": True, "symbol": "BTC-USDT-SWAP",
            "event_count": 0, "events": []}


class ReportStoreTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "reports" / "sample.json"
            result = save_research_report(path, report())
            self.assertEqual(load_research_report(path, result["sha256"]),
                             report())
            self.assertEqual(result["bytes"], path.stat().st_size)

    def test_tampering_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sample.json"
            result = save_research_report(path, report())
            path.write_text("{}")
            with self.assertRaises(ValueError):
                load_research_report(path, result["sha256"])

    def test_nonresearch_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                save_research_report(Path(d) / "a.json",
                                     {**report(), "research_only": False})

    def test_wrong_schema_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                save_research_report(Path(d) / "a.json",
                                     {**report(), "schema": "production"})

    def test_nonfinite_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                save_research_report(Path(d) / "a.json",
                                     {**report(), "score": float("nan")})

    def test_wrong_checksum_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.json"
            save_research_report(path, report())
            with self.assertRaises(ValueError):
                load_research_report(path, "0" * 64)

    def test_atomic_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.json"
            save_research_report(path, report())
            changed = {**report(), "event_count": 1}
            result = save_research_report(path, changed)
            self.assertEqual(load_research_report(path, result["sha256"]),
                             changed)


if __name__ == "__main__":
    unittest.main()
