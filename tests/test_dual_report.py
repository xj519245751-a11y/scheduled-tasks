import importlib.util
import io
import json
import zipfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("dual_report", ROOT / "daily_common_coins_dual.py")
dual = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dual)


class DualReportTests(unittest.TestCase):
    def test_joint_intersection_only_contains_shared_symbols(self):
        v2 = {
            "BTC": {"symbol": "BTC", "details": ["转红/转多"], "runs": []},
            "ETH": {"symbol": "ETH", "details": ["连续17根红柱"], "runs": []},
            "DOGE": {"symbol": "DOGE", "details": ["转绿/转空"], "runs": []},
        }
        v4_rows = [
            {"symbol": "BTC/USDT:USDT", "direction": "偏多", "score": 88,
             "trend_1h": "多头", "trend_4h": "多头", "volume_ratio": 1.4,
             "rsi_1h": 56, "reasons": "趋势确认", "risk_notes": "人工复核"},
            {"symbol": "SOL/USDT:USDT", "direction": "偏空", "score": 84,
             "trend_1h": "空头", "trend_4h": "空头", "volume_ratio": 1.1,
             "rsi_1h": 43, "reasons": "趋势确认", "risk_notes": "人工复核"},
        ]
        v2_lines, v4_lines, joint_lines, count = dual.render_exchange(
            "Binance USDⓈ-M", v2, 2, 2, v4_rows, {"created_at": "2026-12-03T00:00:00Z"}
        )
        report = "\n".join(joint_lines)
        self.assertEqual(count, 1)
        self.assertIn("币种：BTC", report)
        self.assertNotIn("币种：ETH", report)
        self.assertNotIn("币种：SOL", report)
        self.assertIn("评分 88", report)

    @patch.object(dual, "api_json")
    def test_private_v4_runs_use_repository_endpoint_and_exact_workflow_path(self, api_mock):
        api_mock.return_value = {"workflow_runs": [
            {"id": 1, "path": ".github/workflows/binance_v4_scan.yml"},
            {"id": 2, "path": ".github/workflows/market_scan_v4.yml"},
            {"id": 3, "path": ".github/workflows/other.yml"},
        ]}
        start = datetime(2026, 12, 3, tzinfo=timezone.utc)
        end = datetime(2026, 12, 4, tzinfo=timezone.utc)
        runs = dual.list_runs(
            dual.V4_REPO, "binance_v4_scan.yml", start, end, private_v4=True
        )
        self.assertEqual([item["id"] for item in runs], [1])
        args, kwargs = api_mock.call_args
        self.assertEqual(args[0], f"{dual.API}/repos/{dual.V4_REPO}/actions/runs")
        self.assertTrue(kwargs["private_v4"])

    def test_push_body_is_capped_with_explicit_notice(self):
        body = "A" * (dual.MAX_PUSH_BODY_CHARS + 100)
        pushed = dual.prepare_push_body(body)
        self.assertLessEqual(len(pushed), dual.MAX_PUSH_BODY_CHARS)
        self.assertIn("完整报告请查看本次 GitHub Actions 日志", pushed)
        self.assertEqual(dual.prepare_push_body("short report"), "short report")

    def test_v4_symbol_map_rejects_duplicate_normalized_symbols(self):
        with self.assertRaisesRegex(RuntimeError, "duplicate normalized symbol BTC"):
            dual.build_v4_symbol_map([
                {"symbol": "BTC/USDT:USDT", "direction": "偏多", "score": 85},
                {"symbol": "BTC-USDT-SWAP", "direction": "偏空", "score": 82},
            ])

    def test_v4_symbol_map_rejects_missing_symbol(self):
        with self.assertRaisesRegex(RuntimeError, "without a recognizable symbol"):
            dual.build_v4_symbol_map([{"direction": "偏多", "score": 85}])

    def test_v4_symbol_map_rejects_invalid_direction(self):
        with self.assertRaisesRegex(RuntimeError, "invalid direction"):
            dual.build_v4_symbol_map([
                {"symbol": "BTC/USDT:USDT", "direction": "未知", "score": 85}
            ])

    def test_v4_symbol_map_rejects_non_numeric_score(self):
        with self.assertRaisesRegex(RuntimeError, "non-numeric score"):
            dual.build_v4_symbol_map([
                {"symbol": "BTC/USDT:USDT", "direction": "偏多", "score": "high"}
            ])

    def test_v4_symbol_map_rejects_non_finite_score(self):
        for score in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(score=score):
                with self.assertRaisesRegex(RuntimeError, "outside the valid 0-100 range"):
                    dual.build_v4_symbol_map([
                        {"symbol": "BTC/USDT:USDT", "direction": "偏多", "score": score}
                    ])

    def test_v4_symbol_map_rejects_score_outside_scanner_range(self):
        for score in (-1, 100.1):
            with self.subTest(score=score):
                with self.assertRaisesRegex(RuntimeError, "outside the valid 0-100 range"):
                    dual.build_v4_symbol_map([
                        {"symbol": "BTC/USDT:USDT", "direction": "偏多", "score": score}
                    ])

    def test_symbol_normalization_across_okx_and_binance_v4_formats(self):
        self.assertEqual(dual.base_symbol("BTC-USDT-SWAP"), "BTC")
        self.assertEqual(dual.base_symbol("BTC/USDT:USDT"), "BTC")
        self.assertEqual(dual.base_symbol("1000SHIBUSDT"), "1000SHIB")
        self.assertEqual(dual.base_symbol("1000SHIB/USDT:USDT"), "1000SHIB")
        self.assertEqual(dual.base_symbol("ETH"), "ETH")

    def test_valid_zero_signal_report_is_not_confused_with_missing_log(self):
        self.assertTrue(dual.is_valid_v2_report(
            "共扫描 320 个合约｜连续同色", "OKX"
        ))
        self.assertTrue(dual.is_valid_v2_report(
            "平台：Binance USDⓈ-M USDT永续｜扫描合约 300", "Binance USDⓈ-M"
        ))
        self.assertFalse(dual.is_valid_v2_report(
            "Process completed with exit code 0", "OKX"
        ))
        self.assertFalse(dual.is_valid_v2_report(
            "Process completed with exit code 0", "Binance USDⓈ-M"
        ))

    def test_okx_real_report_line_formats_parse(self):
        flip = "- **BTC** 绿18根后转红（转多，已2根）｜转色后+1.2%"
        streak = "- **ETH** 红17根｜期间+2.0%｜柱子放大"
        parsed = dual.parse_v2_log(
            "共扫描 300 个合约\n" + flip + "\n## 🔴红柱\n" + streak,
            "OKX", "https://example.invalid/okx-run"
        )
        self.assertIn("BTC", parsed)
        self.assertIn("ETH", parsed)
        self.assertIn("转为红柱（转多）", parsed["BTC"]["details"])
        self.assertIn("连续17根红柱", parsed["ETH"]["details"])

    def test_v4_artifact_extracts_report_json(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("reports/binance_swap_report_v4_20261203.json",
                             json.dumps([{"symbol": "BTC/USDT:USDT"}]))
            archive.writestr("data/ignored.csv", "symbol")
        rows = dual.parse_v4_artifact_archive(buffer.getvalue())
        self.assertEqual(rows, [{"symbol": "BTC/USDT:USDT"}])

    def test_v4_artifact_rejects_unknown_json_schema(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("reports/report.json", json.dumps({"unexpected": []}))
        with self.assertRaisesRegex(RuntimeError, "unsupported schema"):
            dual.parse_v4_artifact_archive(buffer.getvalue())

    def test_v4_artifact_rejects_zip_without_report(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("data/report.csv", "symbol")
        with self.assertRaisesRegex(RuntimeError, "no reports"):
            dual.parse_v4_artifact_archive(buffer.getvalue())

    def test_v4_formal_and_watch_lists_are_separated(self):
        v2 = {}
        rows = [
            {"symbol": "BTC/USDT:USDT", "direction": "偏多", "score": 80},
            {"symbol": "ETH/USDT:USDT", "direction": "观望", "score": 75},
        ]
        _, v4_lines, _, count = dual.render_exchange(
            "Binance USDⓈ-M", v2, 1, 1, rows, {"created_at": "2026-12-03T00:00:00Z"}
        )
        report = "\n".join(v4_lines)
        self.assertEqual(count, 0)
        self.assertIn("正式候选：1；观察名单：1", report)
        self.assertIn("BTC/USDT:USDT", report)
        self.assertIn("观察：ETH/USDT:USDT", report)

    def test_joint_intersection_excludes_unqualified_v4_scan_rows(self):
        v2 = {
            "BTC": {"symbol": "BTC", "details": ["转红/转多"], "runs": []},
            "ETH": {"symbol": "ETH", "details": ["连续17根红柱"], "runs": []},
            "DOGE": {"symbol": "DOGE", "details": ["转绿/转空"], "runs": []},
        }
        rows = [
            {"symbol": "BTC/USDT:USDT", "direction": "偏多", "score": 85},
            {"symbol": "ETH/USDT:USDT", "direction": "观望", "score": 75},
            {"symbol": "DOGE/USDT:USDT", "direction": "观望", "score": 69},
            {"symbol": "SOL/USDT:USDT", "direction": "偏空", "score": 88},
        ]
        _, _, joint, count = dual.render_exchange(
            "Binance USDⓈ-M", v2, 1, 1, rows, {"created_at": "2026-12-03T00:00:00Z"}
        )
        report = "\\n".join(joint)
        self.assertEqual(count, 2)
        self.assertIn("币种：BTC", report)
        self.assertIn("币种：ETH", report)
        self.assertIn("V4分类：观察名单", report)
        self.assertNotIn("币种：DOGE", report)
        self.assertNotIn("币种：SOL", report)


if __name__ == "__main__":
    unittest.main()
