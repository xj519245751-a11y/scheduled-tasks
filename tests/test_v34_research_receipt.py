"""Research receipt fixture/report binding tests."""
import json
import tempfile
import unittest
from pathlib import Path

from v34_research.provenance import freeze_fixture_manifest
from v34_research.report_store import save_research_report
from v34_research.research_receipt import (
    build_research_receipt, receipt_fingerprint,
)


def fixture():
    return {"symbol": "BTC-USDT-SWAP", "timeframe": "15m",
            "source": "synthetic", "candles": []}


def report():
    return {"schema": "v34-research-replay-report-v1",
            "symbol": "BTC-USDT-SWAP", "timeframe": "15m",
            "research_only": True, "events": []}


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.fixture_path = Path(self.temp.name) / "fixture.json"
        self.report_path = Path(self.temp.name) / "report.json"
        self.fixture_path.write_text(json.dumps(fixture()))
        self.manifest = freeze_fixture_manifest(
            self.fixture_path, "synthetic", "2026-12-22T00:00:00Z")
        self.saved = save_research_report(self.report_path, report())

    def build(self):
        return build_research_receipt(
            self.fixture_path, self.manifest,
            self.report_path, self.saved["sha256"])

    def test_receipt_binds_two_checksums(self):
        result = self.build()
        self.assertEqual(result["fixture_sha256"], self.manifest["sha256"])
        self.assertEqual(result["report_sha256"], self.saved["sha256"])
        self.assertTrue(result["research_only"])

    def test_fingerprint_stable(self):
        self.assertEqual(receipt_fingerprint(self.build()),
                         receipt_fingerprint(self.build()))

    def test_fixture_tampering_rejected(self):
        self.fixture_path.write_text(json.dumps({**fixture(), "extra": 1}))
        with self.assertRaises(ValueError):
            self.build()

    def test_report_tampering_rejected(self):
        self.report_path.write_text("{}")
        with self.assertRaises(ValueError):
            self.build()

    def test_symbol_mismatch_rejected(self):
        save_research_report(self.report_path,
                             {**report(), "symbol": "ETH-USDT-SWAP"})
        saved = self.report_path.read_bytes()
        import hashlib
        with self.assertRaises(ValueError):
            build_research_receipt(
                self.fixture_path, self.manifest, self.report_path,
                hashlib.sha256(saved).hexdigest())

    def test_report_fixture_fingerprint_mismatch_rejected(self):
        mismatched = {**report(), "fixture_sha256": "0" * 64}
        saved = save_research_report(self.report_path, mismatched)
        with self.assertRaises(ValueError):
            build_research_receipt(self.fixture_path, self.manifest,
                                   self.report_path, saved["sha256"])

    def test_bad_receipt_fingerprint_rejected(self):
        with self.assertRaises(ValueError):
            receipt_fingerprint({"schema": "unknown"})


if __name__ == "__main__":
    unittest.main()
