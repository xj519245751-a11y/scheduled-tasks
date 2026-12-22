"""Atomic local persistence for research-only reports.

Not a notification outbox. No network, orders, or production integrations.
"""
import hashlib
import json
import os
import tempfile
from pathlib import Path


def _canonical(report):
    if not isinstance(report, dict) or report.get("research_only") is not True:
        raise ValueError("research-only report required")
    if report.get("schema") != "v34-research-replay-report-v1":
        raise ValueError("unexpected report schema")
    return (json.dumps(report, sort_keys=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("utf-8")


def save_research_report(path, report):
    """Atomic replacement, with SHA256 of exact canonical bytes."""
    destination = Path(path)
    raw = _canonical(report)
    digest = hashlib.sha256(raw).hexdigest()
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=".v34-report-", dir=str(destination.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return {"path": str(destination), "sha256": digest,
            "bytes": len(raw), "research_only": True}


def load_research_report(path, expected_sha256):
    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64:
        raise ValueError("expected SHA256 required")
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("research report checksum mismatch")
    report = json.loads(raw)
    if _canonical(report) != raw:
        raise ValueError("noncanonical or invalid research report")
    return report
