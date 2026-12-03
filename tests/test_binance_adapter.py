import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

v2 = load_module("binance_v2", "mmain_binance.py")
dual = load_module("dual_report", "daily_common_coins_dual.py")

class ScannerTests(unittest.TestCase):
    def test_binance_v2_flip_parser(self):
        line = "- **BTC** 转红/转多｜前序连续18根｜转色后2根｜+1.2%"
        parsed = dual.parse_v2_log(line, "Binance USDⓈ-M", "https://example.invalid/run")
        self.assertIn("BTC", parsed)
        self.assertEqual(parsed["BTC"]["details"], ["转红/转多"])

    def test_binance_v2_streak_parser(self):
        line = "- **ETH** 17根｜期间+2.0%｜柱子放大"
        parsed = dual.parse_v2_log(line, "Binance USDⓈ-M", "https://example.invalid/run")
        self.assertIn("ETH", parsed)

    def test_symbol_normalization(self):
        self.assertEqual(dual.base_symbol("BTC/USDT:USDT"), "BTC")
        self.assertEqual(dual.base_symbol("ETHUSDT"), "ETH")

    def test_v2_turnover_threshold_constant(self):
        self.assertEqual(v2.MIN_VOL_24H, 1_000_000)

if __name__ == "__main__":
    unittest.main()
