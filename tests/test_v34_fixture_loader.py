"""Offline fixture parsing and replay integration tests."""
import json
from pathlib import Path
import tempfile
import unittest

from v34_research.fixture_loader import load_candle_fixture
from v34_research.replay import replay_confirmed_candles


class FixtureTests(unittest.TestCase):
    def setUp(self):
        highs = [1, 2, 5, 2, 1, 2, 3, 6, 3, 2]
        dif = [0, 1, 4, 1, 0, 1, 2, 3, 2, 1]
        self.fixture = {
            "symbol": "TEST-USDT-SWAP", "timeframe": "1m",
            "period_ms": 60000, "source": "synthetic",
            "candles": [
                {"open_ms": i * 60000, "high": hi,
                 "low": hi - 0.5, "dif": d}
                for i, (hi, d) in enumerate(zip(highs, dif))
            ],
        }

    def load(self, fixture):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "fixture.json"
            path.write_text(json.dumps(fixture), encoding="utf-8")
            return load_candle_fixture(path)

    def test_fixture_to_replay(self):
        data = self.load(self.fixture)
        events = replay_confirmed_candles(
            data["symbol"], data["timeframe"], data["opens_ms"],
            data["highs"], data["lows"], data["dif"], data["period_ms"],
        )
        bearish = [e for e in events if e["type"] == "regular_bearish"]
        self.assertEqual(len(bearish), 1)
        self.assertEqual(bearish[0]["confirmed_close_ms"], 600000)

    def test_gap_rejected(self):
        self.fixture["candles"][5]["open_ms"] += 1
        with self.assertRaises(ValueError):
            self.load(self.fixture)

    def test_duplicate_timestamp_rejected(self):
        self.fixture["candles"][5]["open_ms"] = 240000
        with self.assertRaises(ValueError):
            self.load(self.fixture)

    def test_nonfinite_dif_rejected(self):
        self.fixture["candles"][5]["dif"] = float("nan")
        with self.assertRaises(ValueError):
            self.load(self.fixture)

    def test_inverted_ohlc_rejected(self):
        self.fixture["candles"][5]["low"] = 100
        with self.assertRaises(ValueError):
            self.load(self.fixture)

    def test_invalid_period_rejected(self):
        self.fixture["period_ms"] = True
        with self.assertRaises(ValueError):
            self.load(self.fixture)

    def test_empty_history_rejected(self):
        self.fixture["candles"] = []
        with self.assertRaises(ValueError):
            self.load(self.fixture)


if __name__ == "__main__":
    unittest.main()
