"""Offline-only unit tests; no workflow, network, or notification sending."""
import datetime as dt
import unittest
from okx_radar_ledger_identity import derive, IdentityError


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 12, 22, 12, 30, tzinfo=dt.timezone.utc)
        self.report = {
            "engine": "V3.3",
            "rule": "strict-v3.3-liquidity",
            "config": {"mode": "multi"},
            "snapshot_utc": "2026-12-22T12:15:00Z",
        }

    def test_digest_identity_matches_cache_hash(self):
        import hashlib
        result = derive("success", self.report, now=self.now)
        self.assertEqual(result["identity"], "digest-v1:20261222-3")
        self.assertEqual(result["utc_day"], "2026-12-22")
        self.assertEqual(result["cache_key_sha256"], hashlib.sha256(result["identity"].encode()).hexdigest())

    def test_error_identity(self):
        self.assertEqual(derive("failure", None, now=self.now)["identity"], "scan-error-v1:20261222")

    def test_stale_window_rejected(self):
        self.report["snapshot_utc"] = "2026-12-22T07:59:00Z"
        with self.assertRaises(IdentityError):
            derive("success", self.report, now=self.now)

    def test_cross_day_rejected(self):
        self.report["snapshot_utc"] = "2026-12-21T23:59:00Z"
        with self.assertRaises(IdentityError):
            derive("success", self.report, now=self.now)

    def test_future_snapshot_rejected(self):
        self.report["snapshot_utc"] = "2026-12-22T12:31:00Z"
        with self.assertRaises(IdentityError):
            derive("success", self.report, now=self.now)

    def test_invalid_engine_rejected(self):
        self.report["engine"] = "V2"
        with self.assertRaises(IdentityError):
            derive("success", self.report, now=self.now)

    def test_missing_snapshot_rejected(self):
        self.report.pop("snapshot_utc")
        with self.assertRaises(IdentityError):
            derive("success", self.report, now=self.now)


if __name__ == "__main__":
    unittest.main()
