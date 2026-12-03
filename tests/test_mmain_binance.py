import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mmain_binance as scanner


class BinanceV2AdapterTests(unittest.TestCase):
    def test_instrument_filter_keeps_only_trading_usdt_perpetuals(self):
        fixture = {
            "symbols": [
                {"symbol": "BTCUSDT", "contractType": "PERPETUAL", "quoteAsset": "USDT", "status": "TRADING"},
                {"symbol": "ETHUSDC", "contractType": "PERPETUAL", "quoteAsset": "USDC", "status": "TRADING"},
                {"symbol": "BTCUSDT_260327", "contractType": "CURRENT_QUARTER", "quoteAsset": "USDT", "status": "TRADING"},
                {"symbol": "OLDUSDT", "contractType": "PERPETUAL", "quoteAsset": "USDT", "status": "PENDING_TRADING"},
            ]
        }
        with patch.object(scanner, "api_get", return_value=fixture):
            self.assertEqual(scanner.get_instruments(), ["BTCUSDT"])

    def test_candles_use_binance_exact_quote_turnover_and_closed_bars(self):
        now_ms = int(time.time() * 1000)
        rows = []
        for i in range(60):
            rows.append([
                now_ms - (60-i) * 4 * 60 * 60 * 1000,
                "100", "102", "99", str(100+i), "12",
                now_ms - 1000, str(1234.5+i), 100, "0", "0", "0"
            ])
        # An unclosed candle must be discarded.
        rows.append([now_ms, "100", "102", "99", "101", "12", now_ms+1000, "9999", 100, "0", "0", "0"])
        with patch.object(scanner, "api_get", return_value=rows):
            frame = scanner.get_candles("BTCUSDT")
        self.assertIsNotNone(frame)
        self.assertEqual(len(frame), 60)
        self.assertEqual(frame["qvol"].iloc[-1], 1293.5)


if __name__ == "__main__":
    unittest.main()
