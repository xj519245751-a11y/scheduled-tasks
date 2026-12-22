"""Offline-only checks for radar framework safety invariants.

No GitHub API calls, OKX requests, or ServerChan delivery.
"""
import json
import os
import unittest
import datetime as dt
import tempfile
from unittest.mock import patch
from pathlib import Path
import okx_radar_notify as notifier

ROOT = Path(__file__).resolve().parent


class FrameworkContractTests(unittest.TestCase):
    def test_notification_preparation_rejects_stale_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            result = Path(folder) / "radar-result.json"
            stale = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat()
            result.write_text(json.dumps({
                "engine": "V3.3",
                "rule": "strict-v3.3-liquidity",
                "config": {"mode": "multi"},
                "snapshot_utc": stale,
            }), encoding="utf-8")
            with patch.dict(os.environ, {"RADAR_SCAN_STATUS": "success"}), patch.object(notifier, "RESULT", result):
                with self.assertRaisesRegex(RuntimeError, "Stale"):
                    notifier.prepare()

    def test_notification_preparation_rejects_future_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            result = Path(folder) / "radar-result.json"
            future = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).isoformat()
            result.write_text(json.dumps({
                "engine": "V3.3",
                "rule": "strict-v3.3-liquidity",
                "config": {"mode": "multi"},
                "snapshot_utc": future,
            }), encoding="utf-8")
            with patch.dict(os.environ, {"RADAR_SCAN_STATUS": "success"}), patch.object(notifier, "RESULT", result):
                with self.assertRaisesRegex(RuntimeError, "future"):
                    notifier.prepare()

    def test_schedule_disabled_and_trading_disabled(self):
        cfg = notifier.load_config()
        self.assertIs(cfg["schedule"]["enabled"], False)
        self.assertIs(cfg["execution"]["automatic_trading"], False)
        self.assertIs(cfg["execution"]["legacy_scanner_changes_allowed"], False)

    def test_expected_engine_and_rank_settings(self):
        cfg = notifier.load_config()
        self.assertEqual(cfg["engine"]["version"], "V3.3")
        self.assertEqual(cfg["engine"]["rule"], "strict-v3.3-liquidity")
        self.assertEqual(cfg["engine"]["mode"], "multi")
        self.assertEqual(cfg["engine"]["timeframes"], ["1D", "4H", "1H", "15m"])
        self.assertEqual(cfg["ranking"]["max_per_direction"], 10)
        self.assertEqual(cfg["ranking"]["grades"], ["A", "B", "C"])
        self.assertEqual(cfg["notification"]["digest_window_hours"], 4)
        self.assertEqual(cfg["notification"]["daily_delivery_budget"], 4)

    def test_workflows_remain_manual_only(self):
        for name in ("okx-radar-offline-tests.yml", "okx-radar-notify.yml"):
            content = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
            self.assertIn("workflow_dispatch:", content, name)
            self.assertNotIn("schedule:", content, name)
            self.assertNotIn("push:", content, name)
            self.assertIn("contents: read", content, name)

    def test_offline_runner_never_imports_engine(self):
        content = (ROOT / "run_okx_radar_offline_tests.py").read_text(encoding="utf-8")
        self.assertNotIn("import okx_radar_engine", content)
        self.assertIn("socket.socket.connect = blocked", content)

    def test_preview_mode_is_not_a_send_mode(self):
        content = (ROOT / "okx_radar_preview.py").read_text(encoding="utf-8")
        self.assertNotIn("SERVERCHAN_KEY", content)
        self.assertNotIn("urlopen(", content)
        self.assertIn('"sent": False', content)


if __name__ == "__main__":
    unittest.main()
