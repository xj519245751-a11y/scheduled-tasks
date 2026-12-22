"""Standalone ledger identity bridge; not invoked by any workflow.

Derives the same digest identity as the existing notifier, then fails closed
when the snapshot belongs to a different UTC day or window.
No network, secrets, trading, or notification sending.
"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

ALLOWED_HOURS = (1, 2, 3, 4, 6, 8, 12, 24)


class IdentityError(ValueError):
    pass


def derive(scan_status, report, hours=4, now=None):
    if type(hours) is not int or hours not in ALLOWED_HOURS:
        raise IdentityError("Unsupported digest window")
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        raise IdentityError("Current time must be timezone aware")
    now = now.astimezone(dt.timezone.utc)
    if scan_status == "success":
        if not isinstance(report, dict):
            raise IdentityError("Successful scan has no report")
        if (report.get("engine"), report.get("rule"), report.get("config", {}).get("mode")) != (
            "V3.3", "strict-v3.3-liquidity", "multi"
        ):
            raise IdentityError("Unexpected radar report")
        try:
            snapshot = dt.datetime.fromisoformat(report["snapshot_utc"].replace("Z", "+00:00"))
        except (KeyError, AttributeError, ValueError):
            raise IdentityError("Invalid snapshot") from None
        if snapshot.tzinfo is None:
            raise IdentityError("Snapshot has no timezone")
        snapshot = snapshot.astimezone(dt.timezone.utc)
        if snapshot.date() != now.date() or snapshot.hour // hours != now.hour // hours or snapshot > now:
            raise IdentityError("Stale, future, or cross-window snapshot")
        identity = f"digest-v1:{snapshot:%Y%m%d}-{snapshot.hour // hours}"
    else:
        identity = f"scan-error-v1:{now:%Y%m%d}"
    day = now.date().isoformat()
    return {"identity": identity, "utc_day": day, "cache_key_sha256": hashlib.sha256(identity.encode()).hexdigest()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scan-status", choices=("success", "failure", "cancelled", "skipped"), required=True)
    parser.add_argument("--report", default="radar-result.json")
    parser.add_argument("--hours", type=int, default=4)
    parser.add_argument("--output", default=".radar-ledger-identity.json")
    args = parser.parse_args()
    report = None
    if args.scan_status == "success":
        report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    result = derive(args.scan_status, report, args.hours)
    Path(args.output).write_text(json.dumps(result, sort_keys=True) + "\n", encoding="utf-8")
    print("LEDGER_IDENTITY_PREPARED", result["identity"])


if __name__ == "__main__":
    main()
