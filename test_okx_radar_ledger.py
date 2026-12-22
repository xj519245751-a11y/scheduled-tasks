"""Offline-only tests for the standalone OKX radar ledger.

Mocks GitHub API calls. Does not access GitHub, ServerChan or OKX.
Run locally when user authorizes static/offline acceptance.
"""
import datetime as dt
import unittest
from unittest.mock import patch

import okx_radar_ledger as ledger


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.day = dt.datetime.now(dt.timezone.utc).date().isoformat()
        self.compact = self.day.replace("-", "")
        self.identity = f"digest-v1:{self.compact}-0"
        self.repo = "example/private-repo"
        self.branch = "radar-ledger-state"
        self.token = "fake-test-token"
        self.storage = None
        self.storage_revision = 0

    def fake_api(self, method, url, token, payload=None):
        if method == "GET" and url.rstrip("/") == "https://api.github.com/repos/" + self.repo:
            return 200, {"default_branch": "main"}
        if method == "GET" and "/branches/" in url:
            return 200, {"name": self.branch}
        if method == "GET":
            if self.storage is None:
                return 404, None
            import base64
            import json
            return 200, {
                "type": "file",
                "encoding": "base64",
                "sha": f"{self.storage_revision:040x}",
                "content": base64.b64encode(json.dumps(self.storage).encode()).decode(),
            }
        if method == "PUT":
            import base64
            import json
            if self.storage is None:
                if "sha" in payload:
                    return 409, None
            elif payload.get("sha") != f"{self.storage_revision:040x}":
                return 409, None
            self.storage = json.loads(base64.b64decode(payload["content"]).decode())
            self.storage_revision += 1
            return (201 if self.storage_revision == 1 else 200), {}
        raise AssertionError("Unexpected API call")

    def execute(self, action, identity=None, run_id="123"):
        return ledger.execute(
            action, self.day, identity or self.identity, run_id,
            self.repo, self.branch, self.token,
        )

    def test_unknown_action_fails_without_network(self):
        with patch.object(ledger, "api", side_effect=AssertionError("API must not be called")):
            with self.assertRaises(ledger.LedgerError):
                self.execute("unknown")

    def test_unknown_action_cannot_accept_existing_reservation(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.assertEqual(self.execute("reserve"), "reserved")
            revision = self.storage_revision
        with patch.object(ledger, "api", side_effect=AssertionError("API must not be called")):
            with self.assertRaises(ledger.LedgerError):
                self.execute("typo")
        self.assertEqual(self.storage_revision, revision)
        self.assertEqual(self.storage["reservations"][0]["status"], "reserved")

    def test_reserve_and_duplicate(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.assertEqual(self.execute("reserve"), "reserved")
            self.assertEqual(self.execute("reserve"), "duplicate_suppressed")
            self.assertEqual(len(self.storage["reservations"]), 1)

    def test_four_reservations_then_budget_suppression(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            for window in range(4):
                self.assertEqual(self.execute("reserve", f"digest-v1:{self.compact}-{window}"), "reserved")
            self.assertEqual(self.execute("reserve", f"digest-v1:{self.compact}-4"), "daily_budget_suppressed")
            self.assertEqual(len(self.storage["reservations"]), 4)

    def test_accept_and_no_replay(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.assertEqual(self.execute("reserve"), "reserved")
            self.assertEqual(self.execute("accept"), "accepted_recorded")
            self.assertEqual(self.execute("accept"), "already_accepted")
            self.assertEqual(self.execute("reserve"), "duplicate_suppressed")

    def test_missing_branch_fails_closed(self):
        with patch.object(ledger, "api", return_value=(404, None)):
            with self.assertRaises(ledger.LedgerError):
                self.execute("reserve")

    def test_write_conflict_fails_closed(self):
        def conflicting_api(method, url, token, payload=None):
            if method == "PUT":
                return 409, None
            return self.fake_api(method, url, token, payload)
        with patch.object(ledger, "api", side_effect=conflicting_api):
            with self.assertRaises(ledger.LedgerError):
                self.execute("reserve")

    def test_corrupt_state_fails_closed(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.storage = {"schema_version": 1, "utc_day": self.day, "budget": 99, "reservations": []}
            with self.assertRaises(ledger.LedgerError):
                self.execute("reserve")

    def test_foreign_run_cannot_accept(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.execute("reserve")
            with self.assertRaises(ledger.LedgerError):
                self.execute("accept", run_id="456")

    def test_reject_renamed_default_branch(self):
        def custom_api(method, url, token, payload=None):
            if method == "GET" and url.rstrip("/") == "https://api.github.com/repos/" + self.repo:
                return 200, {"default_branch": self.branch}
            return self.fake_api(method, url, token, payload)
        with patch.object(ledger, "api", side_effect=custom_api):
            with self.assertRaises(ledger.LedgerError):
                self.execute("reserve")
            self.assertIsNone(self.storage)

    def test_repository_preflight_failure(self):
        with patch.object(ledger, "api", return_value=(403, None)):
            with self.assertRaises(ledger.LedgerError):
                self.execute("reserve")

    def test_reject_main_branch_without_network(self):
        with patch.object(ledger, "api", side_effect=AssertionError("network must not be used")):
            with self.assertRaises(ledger.LedgerError):
                ledger.execute("reserve", self.day, self.identity, "123",
                               self.repo, "main", self.token)

    def test_reject_scan_branch_without_network(self):
        with patch.object(ledger, "api", side_effect=AssertionError("network must not be used")):
            with self.assertRaises(ledger.LedgerError):
                ledger.execute("reserve", self.day, self.identity, "123",
                               self.repo, "okx-radar-validation", self.token)

    def test_day_rollover_blocks_reservation(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            with patch.object(ledger, "require_current_day", side_effect=ledger.LedgerError("UTC rollover")):
                with self.assertRaises(ledger.LedgerError):
                    self.execute("reserve")
            self.assertIsNone(self.storage)

    def test_unprocessable_write_fails_closed(self):
        def rejecting_api(method, url, token, payload=None):
            if method == "PUT":
                return 422, None
            return self.fake_api(method, url, token, payload)
        with patch.object(ledger, "api", side_effect=rejecting_api):
            with self.assertRaises(ledger.LedgerError):
                self.execute("reserve")
            self.assertIsNone(self.storage)

    def test_accept_rollover_blocks_update(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.assertEqual(self.execute("reserve"), "reserved")
            revision = self.storage_revision
            with patch.object(ledger, "require_current_day", side_effect=ledger.LedgerError("UTC rollover")):
                with self.assertRaises(ledger.LedgerError):
                    self.execute("accept")
            self.assertEqual(self.storage_revision, revision)
            self.assertEqual(self.storage["reservations"][0]["status"], "reserved")

    def test_accept_readback_rollover_fails_closed(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.assertEqual(self.execute("reserve"), "reserved")
            checks = {"count": 0}
            def rollover_on_second_check(day):
                checks["count"] += 1
                if checks["count"] == 2:
                    raise ledger.LedgerError("UTC rollover")
            with patch.object(ledger, "require_current_day", side_effect=rollover_on_second_check):
                with self.assertRaises(ledger.LedgerError):
                    self.execute("accept")
            self.assertEqual(self.storage["reservations"][0]["status"], "accepted")
            self.assertEqual(checks["count"], 2)

    def test_failed_accept_update_keeps_reservation(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.assertEqual(self.execute("reserve"), "reserved")
        def rejecting_accept(method, url, token, payload=None):
            if method == "PUT":
                return 409, None
            return self.fake_api(method, url, token, payload)
        with patch.object(ledger, "api", side_effect=rejecting_accept):
            with self.assertRaises(ledger.LedgerError):
                self.execute("accept")
        self.assertEqual(self.storage["reservations"][0]["status"], "reserved")

    def test_failed_readback_blocks_reservation(self):
        calls = {"written": False}
        def stale_read_api(method, url, token, payload=None):
            if method == "PUT":
                calls["written"] = True
                return self.fake_api(method, url, token, payload)
            if method == "GET" and "/contents/" in url and calls["written"]:
                return 503, None
            return self.fake_api(method, url, token, payload)
        with patch.object(ledger, "api", side_effect=stale_read_api):
            with self.assertRaises(ledger.LedgerError):
                self.execute("reserve")
        self.assertTrue(calls["written"])
        self.assertEqual(self.storage["reservations"][0]["status"], "reserved")

    def test_error_alert_shares_daily_budget(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.assertEqual(self.execute("reserve", f"scan-error-v1:{self.compact}"), "reserved")
            for window in range(3):
                self.assertEqual(self.execute("reserve", f"digest-v1:{self.compact}-{window}"), "reserved")
            self.assertEqual(self.execute("reserve", f"digest-v1:{self.compact}-3"), "daily_budget_suppressed")

    def test_malformed_base64_fails_closed(self):
        def malformed_api(method, url, token, payload=None):
            if method == "GET" and "/contents/" in url:
                return 200, {"type": "file", "encoding": "base64",
                             "sha": "a" * 40, "content": "not valid base64!!!"}
            return self.fake_api(method, url, token, payload)
        with patch.object(ledger, "api", side_effect=malformed_api):
            with self.assertRaises(ledger.LedgerError):
                self.execute("reserve")

    def test_duplicate_existing_identity_fails_closed(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.assertEqual(self.execute("reserve"), "reserved")
            self.storage["reservations"].append(dict(self.storage["reservations"][0]))
            with self.assertRaises(ledger.LedgerError):
                self.execute("reserve")

    def test_wrong_ledger_day_fails_closed(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.storage = {"schema_version": 1, "utc_day": "2000-01-01",
                            "budget": 4, "reservations": []}
            with self.assertRaises(ledger.LedgerError):
                self.execute("reserve")

    def test_cli_rejects_same_repository_without_network(self):
        import os
        from unittest.mock import patch
        env = {"RADAR_LEDGER_TOKEN": "fake", "RADAR_LEDGER_REPOSITORY": self.repo,
               "GITHUB_REPOSITORY": self.repo, "RADAR_LEDGER_BRANCH": self.branch,
               "GITHUB_RUN_ID": "123"}
        with patch.dict(os.environ, env, clear=True):
            with patch("sys.argv", ["ledger", "reserve", "--day", self.day,
                                    "--identity", self.identity]):
                with patch.object(ledger, "api", side_effect=AssertionError("network not allowed")):
                    with self.assertRaises(ledger.LedgerError):
                        ledger.main()

    def test_cli_requires_dedicated_token_without_network(self):
        import os
        env = {"RADAR_LEDGER_REPOSITORY": self.repo,
               "GITHUB_REPOSITORY": "example/radar-code",
               "RADAR_LEDGER_BRANCH": self.branch, "GITHUB_RUN_ID": "123"}
        with patch.dict(os.environ, env, clear=True):
            with patch("sys.argv", ["ledger", "reserve", "--day", self.day,
                                    "--identity", self.identity]):
                with patch.object(ledger, "api", side_effect=AssertionError("network not allowed")):
                    with self.assertRaises(ledger.LedgerError):
                        ledger.main()

    def test_mock_rejects_stale_sha(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.assertEqual(self.execute("reserve"), "reserved")
            self.assertEqual(self.storage_revision, 1)
            import base64
            import json
            url = "https://api.github.com/repos/" + self.repo + "/contents/okx-radar-ledger/" + self.day + ".json"
            stale_payload = {
                "branch": self.branch, "message": "stale test",
                "sha": "0" * 40,
                "content": base64.b64encode(json.dumps(self.storage).encode()).decode(),
            }
            status, _ = ledger.api("PUT", url, self.token, stale_payload)
            self.assertEqual(status, 409)
            self.assertEqual(self.storage_revision, 1)

    def test_mock_requires_sha_for_existing_file(self):
        with patch.object(ledger, "api", side_effect=self.fake_api):
            self.assertEqual(self.execute("reserve"), "reserved")
            import base64
            import json
            url = "https://api.github.com/repos/" + self.repo + "/contents/okx-radar-ledger/" + self.day + ".json"
            status, _ = ledger.api("PUT", url, self.token, {
                "branch": self.branch, "message": "missing sha",
                "content": base64.b64encode(json.dumps(self.storage).encode()).decode(),
            })
            self.assertEqual(status, 409)
            self.assertEqual(self.storage_revision, 1)

    def test_reject_other_day(self):
        yesterday = (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)).isoformat()
        with patch.object(ledger, "api", side_effect=self.fake_api):
            with self.assertRaises(ledger.LedgerError):
                ledger.execute("reserve", yesterday, f"scan-error-v1:{yesterday.replace('-', '')}",
                               "123", self.repo, self.branch, self.token)


if __name__ == "__main__":
    unittest.main()
