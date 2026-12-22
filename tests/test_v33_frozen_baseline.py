"""V3.3 production grading freeze checks; offline, no network requests.

Pin the exact source blob and assert deterministic grading for six horizon/direction
combinations. These are compatibility smoke checks, NOT a historical candle golden
fixture or proof of trading effectiveness.
"""
import hashlib
from pathlib import Path
import unittest

from okx_radar_engine import V3_BARS, V3_GROUPS, v3_grade

BASELINE_GIT_BLOB_SHA = "eb9f1ef18844cf39f883e9446364695d9da2b7c7"


def fixture(trend):
    bullish = trend == "bullish"
    return {
        "trend": trend,
        "count": 249,
        "histogram_x2": [1.0, 2.0] if bullish else [-1.0, -2.0],
        "breakout_up": bullish,
        "breakout_down": not bullish,
        "quote_volume_ratio_to_prior20_median": 1.5,
        "atr14": 2.0,
        "close": 101 if bullish else 99,
        "support_20": 95 if bullish else 100,
        "resistance_20": 100 if bullish else 105,
    }


class V33FrozenBaseline(unittest.TestCase):
    def test_production_source_unchanged(self):
        raw = Path("okx_radar_engine.py").read_bytes()
        blob = b"blob " + str(len(raw)).encode() + bytes([0]) + raw
        self.assertEqual(hashlib.sha1(blob).hexdigest(), BASELINE_GIT_BLOB_SHA)

    def test_all_six_aligned_grades_a(self):
        for horizon in V3_GROUPS:
            for direction, trend in (("up", "bullish"), ("down", "bearish")):
                with self.subTest(horizon=horizon, direction=direction):
                    details = {bar: fixture(trend) for bar in V3_BARS}
                    result = v3_grade(details, horizon, direction)
                    self.assertEqual(result["grade"], "A")
                    self.assertEqual(result["reasons"], [])

    def test_missing_warmup_remains_b(self):
        details = {bar: fixture("bullish") for bar in V3_BARS if bar != "1D"}
        result = v3_grade(details, "short", "up")
        self.assertEqual(result["grade"], "B")
        self.assertEqual(result["reasons"], ["missing or insufficient warm-up: 1D"])

    def test_opposite_direction_remains_c(self):
        details = {bar: fixture("bullish") for bar in V3_BARS}
        result = v3_grade(details, "short", "down")
        self.assertEqual(result, {
            "grade": "C",
            "reasons": ["no requested-direction structure in principal periods"],
        })

    def test_volume_breakout_guard_remains_b(self):
        details = {bar: fixture("bullish") for bar in V3_BARS}
        details["15m"]["quote_volume_ratio_to_prior20_median"] = 0.8
        result = v3_grade(details, "long", "up")
        self.assertEqual(result["grade"], "B")
        self.assertIn("no confirmed 15m breakout with relative notional >=1.2",
                      result["reasons"])


if __name__ == "__main__":
    unittest.main()
