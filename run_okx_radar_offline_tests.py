"""Run isolated OKX radar ledger, preview and contract tests with networking blocked.

Usage from repository root:
    python run_okx_radar_offline_tests.py

Does not execute the OKX scanner, send notifications or start workflows.\nThe preview tests import the notifier only for offline message formatting.
No credentials required. Exits nonzero on any failure.
"""
import os
import json
import datetime as dt
import socket
import sys
import unittest
from pathlib import Path


def blocked(*args, **kwargs):
    raise RuntimeError("NETWORK_DISABLED_IN_OFFLINE_LEDGER_TESTS")


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    sys.path.insert(0, str(root))
    # Unit tests patch ledger.api. These guards also catch accidental
    # network calls from a future test or imported helper.
    socket.socket.connect = blocked
    socket.socket.connect_ex = blocked
    socket.socket.create_connection = blocked
    socket.getaddrinfo = blocked
    suite = unittest.defaultTestLoader.loadTestsFromNames(
        ("test_okx_radar_ledger", "test_okx_radar_ledger_identity", "test_okx_radar_preview", "test_okx_radar_framework_contract")
    )
    count = suite.countTestCases()
    if count == 0:
        raise RuntimeError("No offline tests were discovered")
    print("OFFLINE_ONLY: network blocked; tests discovered:", count, flush=True)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {
        "schema_version": 1,
        "mode": "offline_only",
        "network_blocked": True,
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "expected": count,
        "executed": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "passed": result.wasSuccessful() and result.testsRun == count and not result.skipped,
    }
    Path("radar-offline-test-report.json").write_text(
        json.dumps(report, indent=2) + "\\n", encoding="utf-8"
    )
    print(
        "OFFLINE_RESULT:",
        "PASS" if result.wasSuccessful() else "FAIL",
        "tests=", result.testsRun,
        "failures=", len(result.failures),
        "errors=", len(result.errors),
        flush=True,
    )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
