# OKX Radar — durable ledger integration contract

Status: PROPOSED / NOT ACTIVATED. The existing manual workflow remains unchanged.

## Boundary and permissions
- Keep the existing independent V3.3 scan, ranking, message formatting, `SERVERCHAN_KEY`, and ServerChan HTTP request unchanged.
- Prefer a **separate private state repository** or a dedicated state branch with strict protections. A standard `GITHUB_TOKEN` with `contents: write` is repository-wide, **not path-scoped**; merely writing under `okx-radar-ledger/` does not limit token permissions to that folder.
- If a separate state repository is selected, use a fine-grained GitHub App installation token or other scoped credential restricted to that repository and necessary Contents permission. Do not copy its credential into logs or artifacts.
- Do not grant `contents: write` to the current radar workflow or create credentials without explicit authorization.
- All notification attempts must use the same concurrency group. This only serializes participating workflows, not other writers.

## Planned execution sequence
1. Scan V3.3 and preserve `radar-result.json` regardless of notification outcome.
2. Prepare and validate the result. Standalone bridge `okx_radar_ledger_identity.py` now derives a **plain identity**, UTC day, and legacy-compatible hashed key. It is not yet invoked by the workflow. The identity must come from the validated snapshot, not be recomputed in a later step.
3. Validate that the selected ledger day is the current UTC day. If a scan crosses midnight or a snapshot is stale, **suppress and audit**, rather than silently switching days or sending.
4. With authorized scoped credentials, call `okx_radar_ledger.py reserve --day ... --identity ...`. Only exact output `reserved` permits sending. All errors, conflicts, duplicates and exhausted budgets must block the send.
5. Call the **existing** `okx_radar_notify.py --send` using the existing `SERVERCHAN_KEY`. No second send on ambiguous timeout.
6. If ServerChan returns acceptance, call `okx_radar_ledger.py accept`. If this status update fails, retain the earlier reservation and mark the audit as uncertain; do not retry the message.
7. Save a sanitized audit artifact and GitHub Actions summary. Keep result artifact separate.
8. The legacy GitHub Cache path may be retired **only after** the durable flow passes acceptance. Do not run both quota systems indefinitely as independent sources of truth.

## Interface requirements before wiring
- Identity must match `digest-v1:YYYYMMDD-window` or `scan-error-v1:YYYYMMDD`; one identity must correspond to one deduplication window.
- Use one consistent UTC day for identity, ledger filename, quota, and audit.
- Preserve a unique GitHub run ID for the reservation owner; a different run cannot finalize it.
- Treat a ledger reservation as consuming one quota slot even if provider delivery later fails or is uncertain.
- A GitHub API read returning 404 is not by itself proof that a repository or branch is accessible. Verify the selected state branch/repository separately and require the first write to succeed before sending.
- SHA-based updates can reject conflicts, but the state store and workflow concurrency must be reviewed together. No automatic retries of ServerChan.
- Keep the four-per-UTC-day budget as an internal ceiling, not a guarantee of ServerChan account-wide quota, which may be shared or reset on a different timezone.

## Authorization and acceptance gate
- [ ] User chooses and approves state storage location and credential scope.
- [ ] Static and mocked offline tests pass.
- [ ] Dry-run verification of branch visibility and token permission succeeds without sending ServerChan messages.
- [ ] Authorized controlled end-to-end acceptance confirms reserve -> send -> accept, duplicates, quota, midnight boundary, malformed state, write conflict, ambiguous send, and audit.
- [ ] Only after approval, replace cache-based workflow logic and keep manual-only trigger.
- [ ] Any automatic four-hour schedule requires a **separate explicit approval**.
- [ ] No automatic trading, no changes to legacy scanner.

## Current state
This document defines the migration contract only. The standalone ledger program exists, but the manual workflow still uses best-effort GitHub Actions Cache receipts and has `contents: read`. No durable ledger token, branch, state file, or workflow integration is active.

## Identity bridge implementation
- `okx_radar_ledger_identity.py` is standalone and fails closed on stale, future, or cross-window snapshots.
- `test_okx_radar_ledger_identity.py` adds seven offline test cases; tests have been authored but **not run**.
- The current notifier's cache preparation is unchanged. The new freshness restriction applies only if the ledger bridge is explicitly integrated later.

## Additional source-level safeguards
- The standalone ledger rejects `main`, `master`, and `okx-radar-validation` as ledger write branches, to avoid accidental state commits to existing code/scan branches. A separate state repository/branch and scoped credential are still required.
- It checks the current UTC day again immediately before saving a reservation and after read-back verification. A midnight rollover blocks sending, even if a reservation was already written; that slot remains conservatively consumed.
- Three more mocked offline test cases cover protected branch names and UTC rollover. These tests are authored but not executed.

## Repository default-branch preflight
- Before reading or writing state, the standalone ledger checks the repository metadata for its actual `default_branch` and refuses to use that branch as a ledger target, even if it is renamed.
- If repository metadata is inaccessible or invalid, operations fail closed. Existing hardcoded branch guards remain as defense in depth.
- Two additional mocked test cases cover renamed default branches and repository preflight failures. These tests are written but not executed.

## Dedicated ledger CLI credential contract
- Standalone CLI now requires `RADAR_LEDGER_REPOSITORY`, `RADAR_LEDGER_TOKEN`, `RADAR_LEDGER_BRANCH`, `GITHUB_REPOSITORY` (source repository), and `GITHUB_RUN_ID`.
- It rejects a target repository equal to the source repository (case-insensitive) and never falls back to the default `GITHUB_TOKEN`.
- The target repository and token do not exist yet; this is a source-level safeguard, not a permission grant or live integration.
- Two offline tests cover same-repository rejection and missing dedicated token. Authored, not executed.
