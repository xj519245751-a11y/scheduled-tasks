"""Warm-up gating tests on synthetic OHLC series."""
import unittest
from v34_research.warmup_replay import replay_okx_fixture


def fixture(n):
    return {"symbol": "TEST-USDT-SWAP", "timeframe": "15m",
            "period_ms": 900000, "source": "synthetic",
            "candles": [
                {"open_ms": i * 900000, "open": 100.0,
                 "high": 101.0, "low": 99.0, "close": 100.0}
                for i in range(n)
            ]}


class WarmupReplayTests(unittest.TestCase):
    def test_short_history_is_not_ready(self):
        result = replay_okx_fixture(fixture(199))
        self.assertEqual(result["status"], "INSUFFICIENT_WARMUP")
        self.assertEqual(result["events"], [])

    def test_exact_200_is_ready(self):
        result = replay_okx_fixture(fixture(200))
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["available_bars"], 200)

    def test_flat_history_has_no_divergences(self):
        result = replay_okx_fixture(fixture(240))
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["events"], [])

    def test_reject_unsafe_warmup(self):
        for count in (0, 1, 34, True):
            with self.subTest(count=count):
                with self.assertRaises(ValueError):
                    replay_okx_fixture(fixture(200), warmup_bars=count)

    def test_reject_noninteger_warmup(self):
        with self.assertRaises(ValueError):
            replay_okx_fixture(fixture(200), warmup_bars=200.0)

    def test_gap_is_not_mislabeled_insufficient_warmup(self):
        data = fixture(100)
        data["candles"][30]["open_ms"] += 1
        with self.assertRaises(ValueError):
            replay_okx_fixture(data)

    def test_wrong_timeframe_interval_rejected(self):
        data = fixture(200)
        data["period_ms"] = 60000
        with self.assertRaises(ValueError):
            replay_okx_fixture(data)

    def test_duplicate_open_rejected(self):
        data = fixture(200)
        data["candles"][30]["open_ms"] = data["candles"][29]["open_ms"]
        with self.assertRaises(ValueError):
            replay_okx_fixture(data)

    def test_invalid_ohlc_rejected_before_short_history(self):
        data = fixture(100)
        data["candles"][20]["close"] = float("nan")
        with self.assertRaises(ValueError):
            replay_okx_fixture(data)

    def test_inverted_ohlc_rejected_before_replay(self):
        data = fixture(200)
        data["candles"][20]["low"] = 200.0
        with self.assertRaises(ValueError):
            replay_okx_fixture(data)

    def test_custom_warmup(self):
        self.assertEqual(
            replay_okx_fixture(fixture(50), warmup_bars=50)["status"],
            "READY",
        )


if __name__ == "__main__":
    unittest.main()
