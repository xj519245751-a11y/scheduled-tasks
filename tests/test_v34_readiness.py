"""Readiness gate tests; mock-only, no network."""
import unittest
from v34_research.readiness import research_readiness


def fixture(n=200):
    return {"symbol": "BTC-USDT-SWAP", "timeframe": "15m",
            "period_ms": 900000, "source": "synthetic",
            "candles": [{"open_ms": i * 900000, "open": 2.0,
                         "high": 3.0, "low": 1.0, "close": 2.0}
                        for i in range(n)]}


class ReadinessTests(unittest.TestCase):
    def test_exact_ready(self):
        result = research_readiness(fixture(), 2, 200 * 900000)
        self.assertTrue(result["allow_replay"])
        self.assertEqual(result["status"], "READY")

    def test_short_history_blocks_replay(self):
        result = research_readiness(fixture(199), 2, 199 * 900000)
        self.assertFalse(result["allow_replay"])
        self.assertEqual(result["status"], "INSUFFICIENT_WARMUP")

    def test_unclosed_candle_rejected(self):
        with self.assertRaises(ValueError):
            research_readiness(fixture(), 2, 200 * 900000 - 1)

    def test_gapped_history_rejected(self):
        data = fixture()
        data["candles"][10]["open_ms"] += 1
        with self.assertRaises(ValueError):
            research_readiness(data, 2, 200 * 900000)

    def test_invalid_page_count_rejected(self):
        with self.assertRaises(ValueError):
            research_readiness(fixture(), 0, 200 * 900000)

    def test_no_false_exchange_completeness_claim(self):
        result = research_readiness(fixture(), 2, 200 * 900000)
        self.assertIsNone(result["collection"]["exchange_history_exhausted"])


if __name__ == "__main__":
    unittest.main()
