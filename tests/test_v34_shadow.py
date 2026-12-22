"""Offline unittest suite: python -m unittest discover -s tests -p 'test_v34_shadow.py'."""
import unittest
from v34_research.scan_health import ScanStatus, summarize_scan_health
from v34_research.divergence_timing import (
    confirmed_pivots, detect_regular_divergence,
)


class HealthTests(unittest.TestCase):
    def test_success(self):
        self.assertEqual(summarize_scan_health(155, 155, completed=True).status,
                         ScanStatus.SUCCESS)

    def test_partial(self):
        x = summarize_scan_health(155, 154, detail_errors=1, completed=True)
        self.assertEqual(x.status, ScanStatus.PARTIAL)
        self.assertEqual(x.missing, 1)

    def test_unverified_is_unknown(self):
        self.assertEqual(summarize_scan_health(155, 155).status,
                         ScanStatus.UNKNOWN)

    def test_fatal(self):
        self.assertEqual(summarize_scan_health(155, 50, fatal_error="API error").status,
                         ScanStatus.FAILED)

    def test_empty(self):
        self.assertEqual(summarize_scan_health(0, 0, completed=True).status,
                         ScanStatus.FAILED)

    def test_invalid_counts(self):
        with self.assertRaises(ValueError):
            summarize_scan_health(3, 4)
        with self.assertRaises(ValueError):
            summarize_scan_health(-1, 0)


class DivergenceTests(unittest.TestCase):
    def setUp(self):
        self.highs = [1, 2, 5, 2, 1, 2, 3, 6, 3, 2]
        self.lows = [x - 0.5 for x in self.highs]
        self.dif = [0, 1, 4, 1, 0, 1, 2, 3, 2, 1]
        self.period = 60000
        self.opens = [i * self.period for i in range(10)]

    def detect(self, observed):
        return detect_regular_divergence(
            "TEST-USDT-SWAP", "1m", self.opens, self.highs, self.lows,
            self.dif, self.period, observed,
        )

    def test_requires_two_right_bars(self):
        self.assertEqual(confirmed_pivots([1, 2, 5, 3], True), [])
        self.assertEqual(confirmed_pivots([1, 2, 5, 3, 2], True), [2])

    def test_no_lookahead(self):
        self.assertFalse(any(x["type"] == "regular_bearish"
                             for x in self.detect(9 * self.period)))
        x = [x for x in self.detect(10 * self.period)
             if x["type"] == "regular_bearish"]
        self.assertEqual(len(x), 1)
        self.assertEqual(x[0]["confirmed_close_ms"], 10 * self.period)

    def test_stable_event_id(self):
        early = self.detect(10 * self.period)[0]["event_id"]
        later = self.detect(11 * self.period)[0]["event_id"]
        self.assertEqual(early, later)

    def test_noncontiguous_rejected(self):
        opens = self.opens[:]
        opens[6] += 1
        with self.assertRaises(ValueError):
            detect_regular_divergence(
                "TEST", "1m", opens, self.highs, self.lows,
                self.dif, self.period, 10 * self.period,
            )

    def test_nonfinite_rejected(self):
        dif = self.dif[:]
        dif[3] = float("nan")
        with self.assertRaises(ValueError):
            detect_regular_divergence(
                "TEST", "1m", self.opens, self.highs, self.lows,
                dif, self.period, 10 * self.period,
            )

    def test_bullish_divergence_confirmation(self):
        lows = [9, 8, 5, 8, 9, 8, 7, 4, 7, 8]
        highs = [x + 1 for x in lows]
        dif = [0, -1, -4, -1, 0, -1, -2, -3, -2, -1]
        early = detect_regular_divergence(
            "TEST", "1m", self.opens, highs, lows,
            dif, self.period, 9 * self.period,
        )
        self.assertFalse(any(x["type"] == "regular_bullish" for x in early))
        confirmed = detect_regular_divergence(
            "TEST", "1m", self.opens, highs, lows,
            dif, self.period, 10 * self.period,
        )
        bullish = [x for x in confirmed if x["type"] == "regular_bullish"]
        self.assertEqual(len(bullish), 1)
        self.assertEqual(bullish[0]["confirmed_close_ms"], 10 * self.period)

    def test_invalid_short_series_still_rejected(self):
        with self.assertRaises(ValueError):
            detect_regular_divergence(
                "TEST", "1m", [0, 60000, 120001], [2, 2, 2],
                [1, 1, 1], [0, 0, 0], 60000, 180000,
            )

    def test_no_pivot_on_equal_neighbors(self):
        self.assertEqual(confirmed_pivots([1, 2, 5, 5, 1, 0], True), [])

    def test_equal_high_is_not_divergence(self):
        highs = self.highs[:]
        highs[7] = 5
        lows = [min(lo, hi - 0.5) for lo, hi in zip(self.lows, highs)]
        events = detect_regular_divergence(
            "TEST", "1m", self.opens, highs, lows,
            self.dif, self.period, 10 * self.period,
        )
        self.assertFalse(any(x["type"] == "regular_bearish" for x in events))


if __name__ == "__main__":
    unittest.main()
