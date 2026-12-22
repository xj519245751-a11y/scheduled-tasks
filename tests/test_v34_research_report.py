"""End-to-end offline research report tests."""
import unittest
from v34_research.research_report import research_replay_report


def fixture(n):
    return {"symbol": "BTC-USDT-SWAP", "timeframe": "15m",
            "period_ms": 900000, "source": "synthetic",
            "candles": [{"open_ms": i * 900000, "open": 2.0,
                         "high": 3.0, "low": 1.0, "close": 2.0}
                        for i in range(n)]}


class ResearchReportTests(unittest.TestCase):
    def test_ready_report(self):
        report = research_replay_report(fixture(200))
        self.assertEqual(report["replay_status"], "READY")
        self.assertEqual(report["event_count"], 0)
        self.assertTrue(report["research_only"])
        self.assertTrue(report["simulated_historical_observation"])

    def test_short_history_report(self):
        report = research_replay_report(fixture(199))
        self.assertEqual(report["replay_status"], "INSUFFICIENT_WARMUP")
        self.assertEqual(report["event_count"], 0)

    def test_bad_ohlc_rejected(self):
        data = fixture(200)
        data["candles"][1]["low"] = 4
        with self.assertRaises(ValueError):
            research_replay_report(data)

    def test_gap_rejected(self):
        data = fixture(200)
        data["candles"][10]["open_ms"] += 1
        with self.assertRaises(ValueError):
            research_replay_report(data)


if __name__ == "__main__":
    unittest.main()
