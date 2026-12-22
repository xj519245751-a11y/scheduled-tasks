"""Pure scan-health classification; no network or production side effects."""
from dataclasses import dataclass
from enum import Enum


class ScanStatus(str, Enum):
    SUCCESS = "SUCCESS"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class ScanHealth:
    status: ScanStatus
    expected: int
    processed: int
    missing: int
    reasons: tuple[str, ...]


def summarize_scan_health(
    expected: int,
    processed: int,
    volume_errors: int = 0,
    detail_errors: int = 0,
    fatal_error: str | None = None,
    completed: bool = False,
) -> ScanHealth:
    """Expected and processed must refer to the SAME eligible universe.

    Volume exclusions are normal screening outcomes, not errors.
    An unverified final summary must not be interpreted as SUCCESS.
    """
    if any(type(x) is not int or x < 0 for x in
           (expected, processed, volume_errors, detail_errors)):
        raise ValueError("Counts must be nonnegative integers")
    if processed > expected:
        raise ValueError("processed exceeds expected")
    missing = expected - processed
    if fatal_error:
        return ScanHealth(ScanStatus.FAILED, expected, processed, missing,
                          (str(fatal_error),))
    if not completed:
        return ScanHealth(ScanStatus.UNKNOWN, expected, processed, missing,
                          ("final completion not verified",))
    if expected == 0 or processed == 0:
        return ScanHealth(ScanStatus.FAILED, expected, processed, missing,
                          ("no usable records",))
    reasons = []
    if missing:
        reasons.append(f"missing records: {missing}")
    if volume_errors:
        reasons.append(f"volume errors: {volume_errors}")
    if detail_errors:
        reasons.append(f"detail errors: {detail_errors}")
    return ScanHealth(ScanStatus.PARTIAL if reasons else ScanStatus.SUCCESS,
                      expected, processed, missing, tuple(reasons))
