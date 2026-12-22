"""Offline fixed-duration timeframe contract tests."""
import unittest
from v34_research.timeframe_contract import (
    PERIOD_MS, validate_radar_timeframe, check_candle_continuity,
)


class TimeframeTests(unittest.TestCase):
    def test_all_four_radar_bars(self):
        for bar, period in PERIOD_MS.items():
            with self.subTest(bar=bar):
                self.assertEqual(validate_radar_timeframe(bar, period), period)
                self.assertEqual(check_candle_continuity(
                    [0, period, period * 2], bar, period), 3)

    def test_wrong_duration_rejected(self):
        with self.assertRaises(ValueError):
            validate_radar_timeframe("4H", 3_600_000)

    def test_calendar_bars_not_silently_accepted(self):
        for bar in ("1Dutc", "1W", "1M", "2H"):
            with self.subTest(bar=bar):
                with self.assertRaises(ValueError):
                    validate_radar_timeframe(bar, 86_400_000)

    def test_missing_candle_rejected(self):
        with self.assertRaises(ValueError):
            check_candle_continuity(
                [0, 900000, 2700000], "15m", 900000)

    def test_duplicate_candle_rejected(self):
        with self.assertRaises(ValueError):
            check_candle_continuity(
                [0, 900000, 900000], "15m", 900000)

    def test_nonmonotonic_rejected(self):
        with self.assertRaises(ValueError):
            check_candle_continuity(
                [0, 900000, 0], "15m", 900000)

    def test_boolean_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            check_candle_continuity(
                [0, True], "15m", 900000)

    def test_empty_history_rejected(self):
        with self.assertRaises(ValueError):
            check_candle_continuity([], "15m", 900000)


if __name__ == "__main__":
    unittest.main()
