import unittest
from research.v2_stage2_review_engine import evaluate

def base_row():
    return {
        "status": "OK", "direction": "LONG",
        "1h_bars": "100", "4h_bars": "100", "1d_bars": "100",
        "1d_trend": "BULL", "4h_trend": "BULL", "1h_trend": "BULL",
        "4h_macd_hist": "2", "4h_macd_hist_prev": "1",
        "1h_macd_hist": "1", "1h_macd_hist_prev": "0.5",
        "1h_vol_ratio20": "1.2", "1h_dist_ema20_atr": "0.2",
        "4h_room_to_resistance_atr": "2.0", "4h_atr14": "1",
        "4h_close": "100", "research_structure_stop_reference": "98",
        "market_4h": "RISK_ON", "opposing_v2_24h": "false",
        "source": "V2",
    }

class ReviewEngineTests(unittest.TestCase):
    def test_insufficient_history_fails_closed(self):
        row = base_row()
        row["1d_bars"] = "20"
        result = evaluate(row)
        self.assertEqual(result["review_status"], "DATA_INSUFFICIENT")
        self.assertEqual(result["decision"], "REJECT_DATA")

    def test_invalid_direction_fails_closed(self):
        row = base_row()
        row["direction"] = "SIDEWAYS"
        result = evaluate(row)
        self.assertEqual(result["review_status"], "DATA_INSUFFICIENT")
        self.assertEqual(result["decision"], "REJECT_DATA")

    def test_opposing_higher_timeframes_are_not_priority(self):
        row = base_row()
        row["1d_trend"] = "BEAR"
        row["4h_trend"] = "BEAR"
        result = evaluate(row)
        self.assertNotEqual(result["decision"], "PRIORITY_REVIEW")
        self.assertIn("TREND_CONFLICT", result["risk_flags"])

    def test_output_never_authorizes_execution(self):
        result = evaluate(base_row())
        self.assertEqual(result["execution_authorized"], "NO")
        self.assertEqual(result["cost_adjusted_rr"], "NOT_CALCULATED")
        self.assertNotIn("grade", result)
        self.assertNotIn("A/B/C", result)

if __name__ == "__main__":
    unittest.main()
