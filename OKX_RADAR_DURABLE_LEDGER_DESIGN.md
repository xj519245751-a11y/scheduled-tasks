# OKX Radar — durable notification ledger design

Status: STANDALONE IMPLEMENTATION ADDED; NOT CONNECTED TO WORKFLOW
No GitHub Actions run, schedule, or ServerChan request is authorized by this document.

## Why
The current workflow uses GitHub Actions Cache receipts for per-window suppression and four UTC daily slots. Cache entries can be evicted, and an accepted ServerChan request can be followed by a failed cache save. Cache is not a durable transactional ledger.

## Proposed state
Store private radar-only state in a dedicated protected repository location or a separate durable store. Suggested record, scoped by UTC day:
```json
{
  "schema_version": 1,
  "utc_day": "YYYY-MM-DD",
  "budget": 4,
  "reservations": [
    {
      "identity": "digest-v1:YYYYMMDD-window",
      "status": "reserved",
      "run_id": "github-actions-run-id",
      "reserved_at_utc": "ISO-8601"
    }
  ]
}
```
Never store ServerChan credentials, message content, personal identifiers, or market-sensitive private data in this ledger.

## Conservative reservation protocol
1. Serialize all radar notification attempts with one shared GitHub Actions concurrency group.
2. Load the durable ledger for the UTC day. If inaccessible, malformed, or incompatible, **do not send**.
3. If identity already exists, suppress it, including identities with uncertain or failed delivery. This deliberately sacrifices some delivery opportunities to avoid duplicate sends.
4. If four reservations already exist, suppress the notification. Normal digest and scan-failure alerts share the same budget.
5. Persist a new reservation **before** calling ServerChan. Verify the write completed; if not, **do not send**.
6. Call the existing ServerChan endpoint unchanged. Treat `code=0` as provider acceptance, not proof of final WeChat delivery.
7. Update status to `accepted` if possible. If this final update fails, retain the earlier reservation and do not retry automatically.
8. Keep an audit record of each suppression, reservation, provider acceptance, and uncertainty.
9. On an ambiguous network timeout, retain the reservation. Manual review is required before any reattempt.

## Atomicity and permissions
- A GitHub Contents API implementation needs `contents: write` for the relevant workflow token, plus a repository location where writes are permitted.
- Use the existing file SHA as a compare-and-swap precondition for updates. On a conflict, reload and re-evaluate; never send based on stale state.
- A workflow concurrency group serializes participating jobs but does not protect against other workflows or actors writing the same ledger. A branch or file protection strategy is still required.
- Do not silently enable extra write permissions or switch the existing notification workflow to this backend before controlled acceptance.
- A GitHub repository ledger cannot enforce the provider's account-wide quota if unrelated jobs also send through the same ServerChan key.

## Day boundary
Use the same UTC day for budget identity, reservation record, and audit. The provider's actual quota reset timezone may differ; verify before relying on four UTC sends as an account-wide cap.

## Acceptance criteria
- [ ] New day starts with an empty ledger and can reserve at most four identities.
- [ ] Repeated identity never reserves or sends again.
- [ ] Five distinct identities in one UTC day result in four reservations and one suppression.
- [ ] Missing permission, HTTP error, malformed ledger, and write conflict fail closed.
- [ ] Accepted send followed by status-update failure remains reserved.
- [ ] Ambiguous timeout does not trigger automatic resend.
- [ ] No credential or ServerChan URL appears in the ledger or audit.
- [ ] Existing ServerChan notification formatting and secret stay unchanged.
- [ ] Explicit approval obtained for any schedule trigger.

## Deployment gate
Keep `okx-radar-notify.yml` manual-only and using its current cache-based best-effort protection until the durable backend is implemented, statically reviewed, and explicitly approved for a controlled acceptance run. This document does not claim that durable quota enforcement is active.

## Implementation progress
- Standalone prototype: [`okx_radar_ledger.py`](okx_radar_ledger.py). It supports `reserve` and `accept` with SHA-conditional writes and read-back verification.
- It does not call ServerChan, and the current manual workflow has not been changed to invoke it.
- No ledger branch, write permission, acceptance test, or runtime integration has been activated.
- The first-write 404 case must be verified with a dedicated writable branch during acceptance; a missing file and a hidden/inaccessible repository can both return 404, but a failed write blocks sending.
- SHA comparison is a best-effort concurrency safeguard; enforce a single workflow concurrency group and review branch protection before deployment.

## Additional prototype safeguards
- Preflight checks that the target ledger branch is visible before interpreting a missing day file as a first write.
- Strictly decode GitHub base64 file content; reject malformed state and invalid reservation timestamps.
- Only allow reservations for the current UTC day and recognized digest window indices.
- GitHub 409/422 write conflicts fail closed; automatic conflict retries are intentionally deferred until controlled acceptance.
- These safeguards are source-level changes only; no GitHub Actions workflow uses this prototype yet.
