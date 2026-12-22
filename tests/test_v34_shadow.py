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

    def test_partial_even_if_all_records_processed_but_detail_failed(self):
        result = summarize_scan_health(
            155, 155, detail_errors=2, completed=True,
        )
        self.assertEqual(result.status, ScanStatus.PARTIAL)
        self.assertEqual(result.missing, 0)
        self.assertIn("detail errors: 2", result.reasons)

    def test_fatal_error_precedes_completion(self):
        result = summarize_scan_health(
            155, 154, fatal_error="upstream unavailable", completed=True,
        )
        self.assertEqual(result.status, ScanStatus.FAILED)
        self.assertIn("upstream unavailable", result.reasons)

    def test_bool_counts_are_not_valid_integers(self):
        with self.assertRaises(ValueError):
            summarize_scan_health(True, 1, completed=True)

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

    def test_backfill_replay_keeps_event_identity(self):
        full = self.detect(10 * self.period)
        replay = self.detect(20 * self.period)
        self.assertEqual(
            [(x["event_id"], x["confirmed_close_ms"]) for x in full],
            [(x["event_id"], x["confirmed_close_ms"]) for x in replay],
        )
        self.assertNotEqual(full[0]["observed_ms"], replay[0]["observed_ms"])

    def test_no_future_candle_can_change_past_event(self):
        before = self.detect(10 * self.period)
        highs = self.highs + [3, 10, 2, 1, 2]
        lows = self.lows + [2.5, 9.5, 1.5, 0.5, 1.5]
        dif = self.dif + [0, 9, 0, -1, 0]
        opens = self.opens + [i * self.period for i in range(10, 15)]
        after = detect_regular_divergence(
            "TEST-USDT-SWAP", "1m", opens, highs, lows,
            dif, self.period, 10 * self.period,
        )
        self.assertEqual(before, after)

    def test_event_id_is_timeframe_and_symbol_scoped(self):
        first = self.detect(10 * self.period)[0]["event_id"]
        other_symbol = detect_regular_divergence(
            "OTHER-USDT-SWAP", "1m", self.opens, self.highs,
            self.lows, self.dif, self.period, 10 * self.period,
        )[0]["event_id"]
        other_timeframe = detect_regular_divergence(
            "TEST-USDT-SWAP", "alternate-1m", self.opens, self.highs,
            self.lows, self.dif, self.period, 10 * self.period,
        )[0]["event_id"]
        self.assertEqual(len({first, other_symbol, other_timeframe}), 3)

    def test_unclosed_second_confirmation_bar_is_not_eligible(self):
        self.assertFalse(any(
            x["type"] == "regular_bearish"
            for x in self.detect(10 * self.period - 1)
        ))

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
