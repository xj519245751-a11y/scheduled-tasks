"""Synthetic OHLC quality audit tests."""
import unittest
from v34_research.history_audit import audit_history_fixture


def fixture(n=200):
    return {"symbol": "BTC-USDT-SWAP", "timeframe": "15m",
            "period_ms": 900000, "source": "synthetic",
            "candles": [{"open_ms": i * 900000, "open": 2.0,
                         "high": 3.0, "low": 1.0, "close": 2.0}
                        for i in range(n)]}


class HistoryAuditTests(unittest.TestCase):
    def test_ready_history(self):
        result = audit_history_fixture(fixture())
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["research_only"])
        self.assertEqual(result["last_close_ms"], 200 * 900000)

    def test_short_history(self):
        self.assertEqual(audit_history_fixture(fixture(199))["status"],
                         "INSUFFICIENT_WARMUP")

    def test_missing_bar_rejected(self):
        data = fixture()
        data["candles"][20]["open_ms"] += 900000
        with self.assertRaises(ValueError):
            audit_history_fixture(data)

    def test_inverted_ohlc_rejected(self):
        data = fixture()
        data["candles"][20]["high"] = 1.0
        with self.assertRaises(ValueError):
            audit_history_fixture(data)

    def test_nonfinite_ohlc_rejected(self):
        data = fixture()
        data["candles"][20]["close"] = float("nan")
        with self.assertRaises(ValueError):
            audit_history_fixture(data)

    def test_invalid_timeframe_rejected(self):
        data = fixture()
        data["timeframe"] = "1W"
        with self.assertRaises(ValueError):
            audit_history_fixture(data)

    def test_non_mapping_candle_rejected(self):
        data = fixture()
        data["candles"][10] = None
        with self.assertRaisesRegex(ValueError, "invalid candle timestamp structure"):
            audit_history_fixture(data)

    def test_missing_open_timestamp_rejected(self):
        data = fixture()
        del data["candles"][10]["open_ms"]
        with self.assertRaisesRegex(ValueError, "invalid candle timestamp structure"):
            audit_history_fixture(data)

    def test_boolean_open_timestamp_rejected(self):
        data = fixture()
        data["candles"][10]["open_ms"] = True
        with self.assertRaisesRegex(ValueError, "invalid candle timestamp structure"):
            audit_history_fixture(data)

    def test_invalid_minimum_rejected(self):
        with self.assertRaises(ValueError):
            audit_history_fixture(fixture(), min_bars=True)


if __name__ == "__main__":
    unittest.main()
