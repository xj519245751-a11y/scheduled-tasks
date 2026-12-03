import importlib.util
import unittest
from unittest.mock import patch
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

    def test_actions_log_report_is_not_limited_like_wechat_push(self):
        original_limit = v2.SHOW_PER_GROUP
        v2.SHOW_PER_GROUP = 1
        try:
            rows = []
            for symbol in ("BTCUSDT", "ETHUSDT"):
                rows.append({
                    "symbol": symbol, "kind": "flip", "sign": 1,
                    "prev_count": 16, "count": 1, "change": 0.01,
                    "vol_3d": 100.0, "vol_24h": 10.0, "vol_2d": 20.0,
                    "ratio": 1.0
                })
            push_report, *_ = v2.build_report(rows, 2, 0, 0)
            log_report = v2.build_full_log_report(rows, 2, 0, 0)
            self.assertIn("BTC", push_report)
            self.assertNotIn("ETH", push_report)
            self.assertIn("BTC", log_report)
            self.assertIn("ETH", log_report)
        finally:
            v2.SHOW_PER_GROUP = original_limit

    def test_v2_report_shows_filtered_low_turnover_count(self):
        report, *_ = v2.build_report([], total=120, n_low=37, failed=2)
        self.assertIn("24h成交额不足过滤 37", report)

    def test_v2_push_fails_loudly_when_secret_missing(self):
        with patch.dict(v2.os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "缺少 SERVERCHAN_KEY_2"):
                v2.push("test", "test")

if __name__ == "__main__":
    unittest.main()
