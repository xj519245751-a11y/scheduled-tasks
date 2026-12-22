"""Offline-only preview tests. No network, secrets, or real notifications."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import okx_radar_notify as notifier
from okx_radar_preview import preview


def sample_report():
    return {
        "engine": "V3.3",
        "rule": "strict-v3.3-liquidity",
        "config": {"mode": "multi"},
        "snapshot_utc": "2026-12-22T12:00:00Z",
        "errors": [],
        "groups": {},
        "four_period_complete": 1,
        "records": [
            {
                "instId": "TEST-USDT-SWAP",
                "multi_timeframe": {"1D": {}, "4H": {}, "1H": {}, "15m": {}},
                "detail_errors": [],
                "liquidity_quality": {"liquidity_pass": True},
                "groups": {
                    "long_up": {"grade": "A"},
                    "medium_up": {"grade": "B"},
                    "short_up": {"grade": "C"},
                    "long_down": {"grade": "C"},
                    "medium_down": {"grade": "C"},
                    "short_down": {"grade": "C"},
                },
            }
        ],
    }


class PreviewTests(unittest.TestCase):
    def test_preview_outputs_ranked_json_without_sending(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "radar-result.json"
            target = Path(folder) / "preview.json"
            source.write_text(json.dumps(sample_report()), encoding="utf-8")
            # Patch the actual network primitive: preview temporarily replaces
            # notifier.send, so patching send alone would not prove isolation.
            with patch("urllib.request.urlopen", side_effect=AssertionError("network forbidden")) as network:
                result = preview(source, target)
            network.assert_not_called()
            self.assertFalse(result["sent"])
            self.assertEqual(result["mode"], "offline_preview")
            self.assertIn("TEST-USDT-SWAP", result["message"])
            self.assertIn("长期A", result["message"])
            self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["sent"], False)

    def test_preview_restores_notifier_and_environment(self):
        import os
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "radar-result.json"
            target = Path(folder) / "preview.json"
            source.write_text(json.dumps(sample_report()), encoding="utf-8")
            old_result, old_send = notifier.RESULT, notifier.send
            with patch.dict(os.environ, {"RADAR_SCAN_STATUS": "failure"}):
                preview(source, target)
                self.assertEqual(os.environ["RADAR_SCAN_STATUS"], "failure")
            self.assertIs(notifier.RESULT, old_result)
            self.assertIs(notifier.send, old_send)

    def test_preview_preserves_original_after_render_error(self):
        import os
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "radar-result.json"
            target = Path(folder) / "preview.json"
            report = sample_report()
            report["records"] = []
            source.write_text(json.dumps(report), encoding="utf-8")
            old_result, old_send = notifier.RESULT, notifier.send
            with patch.dict(os.environ, {"RADAR_SCAN_STATUS": "failure"}):
                with self.assertRaises(RuntimeError):
                    preview(source, target)
                self.assertEqual(os.environ["RADAR_SCAN_STATUS"], "failure")
            self.assertIs(notifier.RESULT, old_result)
            self.assertIs(notifier.send, old_send)
            self.assertFalse(target.exists())

    def test_missing_result_fails_without_artifact(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "missing.json"
            target = Path(folder) / "preview.json"
            with self.assertRaises(ValueError):
                preview(source, target)
            self.assertFalse(target.exists())

    def test_preview_refuses_to_overwrite_source(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "radar-result.json"
            source.write_text(json.dumps(sample_report()), encoding="utf-8")
            with self.assertRaises(ValueError):
                preview(source, source)
            self.assertEqual(json.loads(source.read_text())["engine"], "V3.3")

    def test_invalid_engine_does_not_create_preview(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "radar-result.json"
            target = Path(folder) / "preview.json"
            report = sample_report()
            report["engine"] = "unexpected"
            source.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                preview(source, target)
            self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
