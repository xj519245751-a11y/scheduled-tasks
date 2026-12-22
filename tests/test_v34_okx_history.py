"""Offline tests using synthetic OKX-shaped payloads, not real exchange data."""
import unittest
from v34_research.okx_history import (
    normalize_okx_history_response, add_causal_macd_dif,
)


class OKXHistoryTests(unittest.TestCase):
    def setUp(self):
        self.payload = {"code": "0", "data": [
            ["120000", "2", "3", "1", "2.5", "1", "1", "1", "1"],
            ["60000", "2", "2.5", "1.5", "2", "1", "1", "1", "1"],
            ["0", "1.5", "2", "1", "1.5", "1", "1", "1", "1"],
        ]}

    def normalize(self):
        return normalize_okx_history_response(
            self.payload, "BTC-USDT-SWAP", "1m", 60000,
        )

    def test_reverse_chronological_okx_rows_sorted(self):
        fixture = self.normalize()
        self.assertEqual([x["open_ms"] for x in fixture["candles"]],
                         [0, 60000, 120000])
        self.assertEqual(fixture["source"], "okx-public-rest")

    def test_unconfirmed_row_rejected(self):
        self.payload["data"][0][8] = "0"
        with self.assertRaises(ValueError):
            self.normalize()

    def test_duplicate_row_rejected(self):
        self.payload["data"][0][0] = "60000"
        with self.assertRaises(ValueError):
            self.normalize()

    def test_gap_rejected(self):
        self.payload["data"][0][0] = "180000"
        with self.assertRaises(ValueError):
            self.normalize()

    def test_inverted_ohlc_rejected(self):
        self.payload["data"][0][2] = "1"
        with self.assertRaises(ValueError):
            self.normalize()

    def test_unsuccessful_response_rejected(self):
        self.payload["code"] = "500"
        with self.assertRaises(ValueError):
            self.normalize()

    def test_causal_dif_prefix_stability(self):
        fixture = self.normalize()
        full = add_causal_macd_dif(fixture)
        prefix = add_causal_macd_dif(
            {**fixture, "candles": fixture["candles"][:2]}
        )
        self.assertEqual(
            [x["dif"] for x in full["candles"][:2]],
            [x["dif"] for x in prefix["candles"]],
        )
        self.assertEqual(full["candles"][0]["dif"], 0)

    def test_invalid_symbol_rejected(self):
        with self.assertRaises(ValueError):
            normalize_okx_history_response(
                self.payload, "BTC-USDT", "1m", 60000,
            )


if __name__ == "__main__":
    unittest.main()
