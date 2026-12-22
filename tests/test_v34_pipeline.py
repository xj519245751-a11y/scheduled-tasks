"""Offline frozen research pipeline integration tests."""
import json
import tempfile
import unittest
from pathlib import Path

from v34_research.pipeline import run_frozen_research
from v34_research.report_store import load_research_report


def fixture(n=200):
    return {"symbol": "BTC-USDT-SWAP", "timeframe": "15m",
            "period_ms": 900000, "source": "synthetic",
            "candles": [{"open_ms": i * 900000, "open": 2.0,
                         "high": 3.0, "low": 1.0, "close": 2.0}
                        for i in range(n)]}


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / "fixture.json"
        self.report = Path(self.temp.name) / "report.json"

    def run_pipeline(self, data):
        self.source.write_text(json.dumps(data))
        return run_frozen_research(
            self.source, self.report, "2026-12-22T00:00:00Z")

    def test_end_to_end_ready(self):
        result = self.run_pipeline(fixture())
        self.assertEqual(result["report"]["replay_status"], "READY")
        self.assertEqual(
            load_research_report(self.report, result["report_sha256"]),
            result["report"])
        self.assertEqual(result["receipt"]["fixture_sha256"],
                         result["manifest"]["sha256"])

    def test_short_history_report(self):
        result = self.run_pipeline(fixture(199))
        self.assertEqual(result["report"]["replay_status"],
                         "INSUFFICIENT_WARMUP")

    def test_invalid_ohlc_no_report(self):
        data = fixture()
        data["candles"][10]["high"] = 0.1
        with self.assertRaises(ValueError):
            self.run_pipeline(data)
        self.assertFalse(self.report.exists())

    def test_missing_bar_no_report(self):
        data = fixture()
        data["candles"][10]["open_ms"] += 1
        with self.assertRaises(ValueError):
            self.run_pipeline(data)
        self.assertFalse(self.report.exists())

    def test_asof_boundary_rejects_unclosed_candle(self):
        self.source.write_text(json.dumps(fixture()))
        with self.assertRaises(ValueError):
            run_frozen_research(self.source, self.report,
                                "2026-12-22T00:00:00Z",
                                asof_ms=200 * 900000 - 1)
        self.assertFalse(self.report.exists())

    def test_asof_boundary_exact_close_allowed(self):
        self.source.write_text(json.dumps(fixture()))
        result = run_frozen_research(self.source, self.report,
                                     "2026-12-22T00:00:00Z",
                                     asof_ms=200 * 900000)
        self.assertEqual(result["asof_ms"], 200 * 900000)

    def test_asof_changes_persisted_report_digest(self):
        self.source.write_text(json.dumps(fixture()))
        first = run_frozen_research(self.source, self.report,
                                    "2026-12-22T00:00:00Z",
                                    asof_ms=200 * 900000)
        second = run_frozen_research(self.source, self.report,
                                     "2026-12-22T00:00:00Z",
                                     asof_ms=201 * 900000)
        self.assertNotEqual(first["report_sha256"], second["report_sha256"])
        self.assertNotEqual(first["receipt_sha256"], second["receipt_sha256"])
        self.assertEqual(second["report"]["asof_ms"], 201 * 900000)

    def test_warmup_changes_report_digest(self):
        self.source.write_text(json.dumps(fixture()))
        first = run_frozen_research(self.source, self.report,
                                    "2026-12-22T00:00:00Z", warmup_bars=200)
        second = run_frozen_research(self.source, self.report,
                                     "2026-12-22T00:00:00Z", warmup_bars=100)
        self.assertNotEqual(first["report_sha256"], second["report_sha256"])
        self.assertEqual(second["receipt"]["warmup_bars"], 100)

    def test_collection_readiness_blocks_short_history(self):
        self.source.write_text(json.dumps(fixture(199)))
        with self.assertRaises(ValueError):
            run_frozen_research(self.source, self.report,
                                "2026-12-22T00:00:00Z",
                                asof_ms=199 * 900000,
                                requested_pages=2)
        self.assertFalse(self.report.exists())

    def test_asof_after_retrieval_rejected_before_report(self):
        self.source.write_text(json.dumps(fixture()))
        with self.assertRaisesRegex(ValueError, "retrieval time"):
            run_frozen_research(self.source, self.report,
                                "1970-01-02T00:00:00Z",
                                asof_ms=200 * 900000)
        self.assertFalse(self.report.exists())

    def test_asof_boolean_rejected_before_report(self):
        self.source.write_text(json.dumps(fixture()))
        with self.assertRaises(ValueError):
            run_frozen_research(self.source, self.report,
                                "2026-12-22T00:00:00Z", asof_ms=True)
        self.assertFalse(self.report.exists())

    def test_collection_readiness_in_report(self):
        self.source.write_text(json.dumps(fixture()))
        result = run_frozen_research(self.source, self.report,
                                     "2026-12-22T00:00:00Z",
                                     asof_ms=200 * 900000,
                                     requested_pages=2)
        self.assertTrue(result["report"]["collection_readiness"]["allow_replay"])

    def test_collection_readiness_requires_asof(self):
        self.source.write_text(json.dumps(fixture()))
        with self.assertRaises(ValueError):
            run_frozen_research(self.source, self.report,
                                "2026-12-22T00:00:00Z", requested_pages=2)

    def test_receipt_reproducible(self):
        first = self.run_pipeline(fixture())
        second = self.run_pipeline(fixture())
        self.assertEqual(first["receipt_sha256"], second["receipt_sha256"])


if __name__ == "__main__":
    unittest.main()
