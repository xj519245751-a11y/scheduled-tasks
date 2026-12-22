"""Historical as-of contract regression tests."""
import unittest
from v34_research.asof_contract import validate_history_asof


def fixture():
    return {"symbol": "BTC-USDT-SWAP", "timeframe": "15m",
            "period_ms": 900000, "source": "synthetic",
            "candles": [{"open_ms": i * 900000, "open": 2.0,
                         "high": 3.0, "low": 1.0, "close": 2.0}
                        for i in range(200)]}


class AsofTests(unittest.TestCase):
    def test_exact_last_close_accepted(self):
        result = validate_history_asof(fixture(), 200 * 900000)
        self.assertEqual(result["future_candles"], 0)

    def test_one_ms_before_last_close_rejected(self):
        with self.assertRaises(ValueError):
            validate_history_asof(fixture(), 200 * 900000 - 1)

    def test_later_cutoff_accepted(self):
        self.assertEqual(
            validate_history_asof(fixture(), 201 * 900000)["status"],
            "READY")

    def test_boolean_cutoff_rejected(self):
        with self.assertRaises(ValueError):
            validate_history_asof(fixture(), True)

    def test_negative_cutoff_rejected(self):
        with self.assertRaises(ValueError):
            validate_history_asof(fixture(), -1)

    def test_gap_rejected_even_with_late_cutoff(self):
        data = fixture()
        data["candles"][10]["open_ms"] += 1
        with self.assertRaises(ValueError):
            validate_history_asof(data, 300 * 900000)

    def test_unclosed_last_candle_rejected(self):
        with self.assertRaises(ValueError):
            validate_history_asof(fixture(), 199 * 900000)


if __name__ == "__main__":
    unittest.main()
