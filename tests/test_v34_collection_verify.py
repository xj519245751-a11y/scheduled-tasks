"""Frozen collection verification tests with synthetic local fixtures."""
import json
import tempfile
import unittest
from pathlib import Path
from v34_research.collection_verify import verify_frozen_collection
from v34_research.provenance import freeze_fixture_manifest


class CollectionVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "fixture.json"
        self.fixture = {
            "symbol": "BTC-USDT-SWAP", "timeframe": "15m",
            "period_ms": 900000, "source": "okx-public-rest",
            "candles": [{"open_ms": i * 900000, "open": 2.0,
                         "high": 3.0, "low": 1.0, "close": 2.0}
                        for i in range(200)]}
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.fixture))
        self.manifest = freeze_fixture_manifest(
            self.path, "okx-public-rest", "2026-12-22T00:00:00Z",
            endpoint="https://www.okx.com/api/v5/market/history-candles")

    def verify(self, **kwargs):
        return verify_frozen_collection(
            self.path, kwargs.get("manifest", self.manifest),
            kwargs.get("asof_ms", 200 * 900000),
            kwargs.get("requested_pages", 2),
            kwargs.get("min_bars", 200))

    def test_valid_frozen_evidence(self):
        result = self.verify()
        self.assertTrue(result["readiness"]["allow_replay"])
        self.assertEqual(result["verified_sha256"], self.manifest["sha256"])

    def test_tampered_bytes_rejected(self):
        self.path.write_bytes(self.path.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            self.verify()

    def test_source_disagreement_rejected(self):
        self.fixture["source"] = "synthetic"
        self.path.write_text(json.dumps(self.fixture))
        with self.assertRaises(ValueError):
            self.verify()

    def test_wrong_manifest_source_rejected(self):
        manifest = dict(self.manifest, source="synthetic")
        with self.assertRaises(ValueError):
            self.verify(manifest=manifest)

    def test_future_candle_rejected(self):
        with self.assertRaises(ValueError):
            self.verify(asof_ms=200 * 900000 - 1)

    def test_insufficient_warmup_rejected(self):
        with self.assertRaises(ValueError):
            self.verify(min_bars=201)

    def test_asof_after_declared_retrieval_rejected(self):
        with self.assertRaises(ValueError):
            self.verify(asof_ms=1893456000000)

    def test_asof_boolean_rejected(self):
        with self.assertRaises(ValueError):
            self.verify(asof_ms=True)

    def test_bad_page_count_rejected(self):
        with self.assertRaises(ValueError):
            self.verify(requested_pages=0)


if __name__ == "__main__":
    unittest.main()
