"""Synthetic historical timeline tests, no network and no live claims."""
import unittest
from v34_research.replay import replay_confirmed_candles
from v34_research.divergence_timing import detect_regular_divergence


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.period = 60000
        self.opens = [i * self.period for i in range(10)]
        self.highs = [1, 2, 5, 2, 1, 2, 3, 6, 3, 2]
        self.lows = [x - 0.5 for x in self.highs]
        self.dif = [0, 1, 4, 1, 0, 1, 2, 3, 2, 1]

    def replay(self):
        return replay_confirmed_candles(
            "TEST-USDT-SWAP", "1m", self.opens, self.highs,
            self.lows, self.dif, self.period,
        )

    def test_exact_confirmation_close(self):
        events = [e for e in self.replay() if e["type"] == "regular_bearish"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["confirmed_close_ms"], 10 * self.period)
        self.assertEqual(events[0]["replay_first_seen_ms"], 10 * self.period)

    def test_no_duplicate_event_in_replay(self):
        events = self.replay()
        self.assertEqual(len(events), len({e["event_id"] for e in events}))

    def test_replay_matches_final_prefix(self):
        events = self.replay()
        final = detect_regular_divergence(
            "TEST-USDT-SWAP", "1m", self.opens, self.highs,
            self.lows, self.dif, self.period, 10 * self.period,
        )
        self.assertEqual({e["event_id"] for e in events},
                         {e["event_id"] for e in final})

    def test_unconfirmed_final_bar_does_not_create_signal(self):
        events = replay_confirmed_candles(
            "TEST-USDT-SWAP", "1m", self.opens[:-1],
            self.highs[:-1], self.lows[:-1], self.dif[:-1], self.period,
        )
        self.assertFalse(any(e["type"] == "regular_bearish" for e in events))

    def test_bullish_confirmation_timeline(self):
        lows = [9, 8, 5, 8, 9, 8, 7, 4, 7, 8]
        highs = [x + 1 for x in lows]
        dif = [0, -1, -4, -1, 0, -1, -2, -3, -2, -1]
        events = replay_confirmed_candles(
            "TEST-USDT-SWAP", "1m", self.opens, highs,
            lows, dif, self.period,
        )
        bullish = [e for e in events if e["type"] == "regular_bullish"]
        self.assertEqual(len(bullish), 1)
        self.assertEqual(bullish[0]["replay_first_seen_ms"], 10 * self.period)

    def test_empty_history(self):
        self.assertEqual(replay_confirmed_candles(
            "TEST", "1m", [], [], [], [], self.period,
        ), [])


if __name__ == "__main__":
    unittest.main()
