"""Historical collection sufficiency tests."""
import unittest
from v34_research.collection_audit import assess_collection


def fixture(n):
    return {"symbol": "BTC-USDT-SWAP", "timeframe": "15m",
            "period_ms": 900000, "source": "synthetic",
            "candles": [{"open_ms": i * 900000, "open": 2.0,
                         "high": 3.0, "low": 1.0, "close": 2.0}
                        for i in range(n)]}


class CollectionAuditTests(unittest.TestCase):
    def test_exact_200_ready(self):
        r = assess_collection(fixture(200), 2)
        self.assertTrue(r["history_sufficient"])
        self.assertEqual(r["status"], "READY")

    def test_199_insufficient(self):
        r = assess_collection(fixture(199), 2)
        self.assertFalse(r["history_sufficient"])
        self.assertEqual(r["status"], "INSUFFICIENT_WARMUP")

    def test_no_claim_of_exchange_exhaustion(self):
        self.assertIsNone(assess_collection(fixture(200), 2)[
            "exchange_history_exhausted"])

    def test_page_bound(self):
        with self.assertRaises(ValueError):
            assess_collection(fixture(200), 21)

    def test_boolean_pages_rejected(self):
        with self.assertRaises(ValueError):
            assess_collection(fixture(200), True)

    def test_gap_rejected(self):
        data = fixture(200)
        data["candles"][10]["open_ms"] += 1
        with self.assertRaises(ValueError):
            assess_collection(data, 2)

    def test_bad_ohlc_rejected(self):
        data = fixture(200)
        data["candles"][10]["high"] = 0
        with self.assertRaises(ValueError):
            assess_collection(data, 2)


if __name__ == "__main__":
    unittest.main()
