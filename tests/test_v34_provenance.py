"""Frozen fixture provenance tests; no live data retrieval."""
import json
from pathlib import Path
import tempfile
import unittest

from v34_research.provenance import (
    freeze_fixture_manifest, verify_fixture_manifest,
)


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "fixture.json"
        self.path.write_text(json.dumps({
            "source": "synthetic",
            "candles": [{"open_ms": 0, "high": 2, "low": 1, "dif": 0}],
        }), encoding="utf-8")
        self.at = "2026-12-22T06:00:00Z"

    def test_round_trip_manifest(self):
        manifest = freeze_fixture_manifest(self.path, "synthetic", self.at)
        self.assertEqual(manifest["candle_count"], 1)
        self.assertEqual(len(manifest["sha256"]), 64)
        self.assertTrue(verify_fixture_manifest(self.path, manifest))

    def test_modified_bytes_rejected(self):
        manifest = freeze_fixture_manifest(self.path, "synthetic", self.at)
        self.path.write_text(self.path.read_text() + " ", encoding="utf-8")
        self.assertFalse(verify_fixture_manifest(self.path, manifest))

    def test_unverified_source_rejected(self):
        with self.assertRaises(ValueError):
            freeze_fixture_manifest(self.path, "unknown-exchange", self.at)

    def test_missing_timezone_rejected(self):
        with self.assertRaises(ValueError):
            freeze_fixture_manifest(self.path, "synthetic", "2026-12-22T06:00:00")

    def test_source_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            freeze_fixture_manifest(
                self.path, "okx-public-rest", self.at,
                "https://www.okx.com/api/v5/market/history-candles",
            )

    def test_invalid_okx_endpoint_rejected(self):
        with self.assertRaises(ValueError):
            freeze_fixture_manifest(
                self.path, "okx-public-rest", self.at,
                "https://example.com/fake",
            )

    def test_manifest_tamper_rejected(self):
        manifest = freeze_fixture_manifest(self.path, "synthetic", self.at)
        manifest["candle_count"] = 100
        self.assertFalse(verify_fixture_manifest(self.path, manifest))


if __name__ == "__main__":
    unittest.main()
