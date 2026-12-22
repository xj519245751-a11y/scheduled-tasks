"""Standalone, NOT WIRED: durable GitHub Contents API reservation ledger.

Requires explicit integration approval and a token scoped to a separate ledger repository.
Never calls ServerChan. Reserve before send; uncertain deliveries remain reserved.
"""
import argparse
import base64
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

BUDGET = 4
IDENTITY = re.compile(r"^(digest-v1:\d{8}-\d{1,2}|scan-error-v1:\d{8})$")
RUN_ID = re.compile(r"^[0-9]{1,30}$")


class LedgerError(RuntimeError):
    pass


def api(method, url, token, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        url, data=data, method=method,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "okx-radar-ledger",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        # Never echo HTTP response bodies or URLs (may contain sensitive data).
        return exc.code, None
    except Exception:
        raise LedgerError("GitHub ledger API unavailable") from None


def validate(document, day):
    if not isinstance(document, dict) or set(document) != {"schema_version", "utc_day", "budget", "reservations"}:
        raise LedgerError("Malformed ledger")
    if document["schema_version"] != 1 or document["utc_day"] != day or type(document["budget"]) is not int or document["budget"] != BUDGET:
        raise LedgerError("Ledger schema/day/budget mismatch")
    rows = document["reservations"]
    if not isinstance(rows, list) or len(rows) > BUDGET:
        raise LedgerError("Invalid reservation count")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"identity", "status", "run_id", "reserved_at_utc"}:
            raise LedgerError("Invalid reservation entry")
        identity = row["identity"]
        if not isinstance(identity, str) or not IDENTITY.fullmatch(identity) or identity in seen:
            raise LedgerError("Invalid or duplicate reservation identity")
        if identity.split(":")[1][:8] != day.replace("-", ""):
            raise LedgerError("Reservation belongs to another day")
        if row["status"] not in ("reserved", "accepted") or not isinstance(row["run_id"], str) or not RUN_ID.fullmatch(row["run_id"]):
            raise LedgerError("Invalid reservation status or run")
        if not isinstance(row["reserved_at_utc"], str):
            raise LedgerError("Invalid reservation timestamp")
        try:
            reserved_at = dt.datetime.fromisoformat(row["reserved_at_utc"].replace("Z", "+00:00"))
            if reserved_at.tzinfo is None or reserved_at.astimezone(dt.timezone.utc).date() != dt.date.fromisoformat(day):
                raise ValueError()
        except ValueError:
            raise LedgerError("Invalid reservation timestamp") from None
        seen.add(identity)
    return document


def verify_branch(repository, branch, token):
    """Check repository default branch and state branch before any ledger writes."""
    repo_url = "https://api.github.com/repos/" + repository
    repo_status, repo_info = api("GET", repo_url, token)
    if repo_status != 200 or not isinstance(repo_info, dict):
        raise LedgerError("Ledger repository unavailable or inaccessible")
    default_branch = repo_info.get("default_branch")
    if not isinstance(default_branch, str) or not default_branch:
        raise LedgerError("Cannot verify repository default branch")
    if branch == default_branch:
        raise LedgerError("Ledger must not write to repository default branch")
    url = (repo_url + "/branches/" + urllib.parse.quote(branch, safe=""))
    status, payload = api("GET", url, token)
    if status != 200 or not isinstance(payload, dict) or payload.get("name") != branch:
        raise LedgerError("Ledger branch unavailable or inaccessible")


def load(url, token, day):
    status, payload = api("GET", url, token)
    if status == 404:
        return {"schema_version": 1, "utc_day": day, "budget": BUDGET, "reservations": []}, None
    if status != 200 or not isinstance(payload, dict):
        raise LedgerError("Cannot read ledger")
    try:
        if payload.get("encoding") != "base64" or payload.get("type") != "file":
            raise ValueError()
        raw = base64.b64decode(payload["content"], validate=True)
        doc = json.loads(raw.decode("utf-8"))
        sha = payload["sha"]
        if not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ValueError()
    except Exception:
        raise LedgerError("Cannot decode ledger") from None
    return validate(doc, day), sha


def save(url, token, branch, doc, sha, message):
    payload = {
        "message": message,
        "branch": branch,
        "content": base64.b64encode((json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode()).decode(),
    }
    if sha:
        payload["sha"] = sha
    status, _ = api("PUT", url, token, payload)
    if status not in (200, 201):
        raise LedgerError("Ledger write failed or conflicted")


def require_current_day(day):
    if dt.datetime.now(dt.timezone.utc).date().isoformat() != day:
        raise LedgerError("UTC day changed during ledger operation")


def execute(action, day, identity, run_id, repository, branch, token):
    # Enforce the action allowlist in the callable API as well as argparse.
    # Unknown actions must not fall through to the acceptance path.
    if action not in ("reserve", "accept"):
        raise LedgerError("Unsupported ledger action")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise LedgerError("Invalid repository")
    if not re.fullmatch(r"[A-Za-z0-9_./-]+", branch) or ".." in branch:
        raise LedgerError("Invalid branch")
    if branch in ("main", "master", "okx-radar-validation"):
        raise LedgerError("Ledger must not write to a code or scan branch")
    if not IDENTITY.fullmatch(identity) or identity.split(":")[1][:8] != day.replace("-", ""):
        raise LedgerError("Invalid identity or day")
    if not RUN_ID.fullmatch(run_id):
        raise LedgerError("Invalid run ID")
    try:
        parsed_day = dt.date.fromisoformat(day)
    except ValueError:
        raise LedgerError("Invalid UTC day") from None
    if parsed_day != dt.datetime.now(dt.timezone.utc).date():
        raise LedgerError("Ledger day is not current UTC day")
    if identity.startswith("digest-v1:") and not 0 <= int(identity.rsplit("-", 1)[1]) <= 5:
        raise LedgerError("Invalid digest window")
    verify_branch(repository, branch, token)
    path = "okx-radar-ledger/" + day + ".json"
    url = "https://api.github.com/repos/" + repository + "/contents/" + path + "?ref=" + urllib.parse.quote(branch, safe="")
    write_url = "https://api.github.com/repos/" + repository + "/contents/" + path
    doc, sha = load(url, token, day)
    rows = doc["reservations"]
    existing = next((row for row in rows if row["identity"] == identity), None)
    if action == "reserve":
        if existing:
            return "duplicate_suppressed"
        if len(rows) >= BUDGET:
            return "daily_budget_suppressed"
        rows.append({
            "identity": identity,
            "status": "reserved",
            "run_id": run_id,
            "reserved_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        })
        require_current_day(day)
        save(write_url, token, branch, doc, sha, "Reserve OKX radar notification")
        verified, _ = load(url, token, day)
        if not any(r["identity"] == identity and r["status"] == "reserved" and r["run_id"] == run_id for r in verified["reservations"]):
            raise LedgerError("Reservation verification failed")
        require_current_day(day)
        return "reserved"
    if not existing or existing["run_id"] != run_id:
        raise LedgerError("Cannot finalize missing or foreign reservation")
    if existing["status"] == "accepted":
        return "already_accepted"
    existing["status"] = "accepted"
    # Fail closed if midnight passed after initial validation/read.
    # An already delivered notification may remain 'reserved' in this case.
    require_current_day(day)
    save(write_url, token, branch, doc, sha, "Record OKX radar provider acceptance")
    verified, _ = load(url, token, day)
    if not any(r["identity"] == identity and r["status"] == "accepted" and r["run_id"] == run_id for r in verified["reservations"]):
        raise LedgerError("Acceptance verification failed")
    require_current_day(day)
    return "accepted_recorded"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("reserve", "accept"))
    parser.add_argument("--day", required=True)
    parser.add_argument("--identity", required=True)
    args = parser.parse_args()
    token = os.environ.get("RADAR_LEDGER_TOKEN", "")
    repository = os.environ.get("RADAR_LEDGER_REPOSITORY", "")
    source_repository = os.environ.get("GITHUB_REPOSITORY", "")
    branch = os.environ.get("RADAR_LEDGER_BRANCH", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    if not token or not repository or not source_repository or not branch:
        raise LedgerError("Dedicated ledger token, repository, source repository or branch missing")
    if repository.casefold() == source_repository.casefold():
        raise LedgerError("Ledger must use a separate repository from radar code")
    result = execute(args.action, args.day, args.identity, run_id, repository, branch, token)
    print("LEDGER_STATUS", result)
    # Caller must gate ServerChan strictly on exact 'reserved' result.
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write("ledger_status=" + result + "\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("LEDGER_FAILED:", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
