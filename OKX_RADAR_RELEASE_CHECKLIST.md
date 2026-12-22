# OKX Radar — production readiness checklist

Status: FRAMEWORK ONLY / NOT PRODUCTION APPROVED
Last reviewed: 2026-12-22

## 1. Scope and invariants
- Independent research engine remains on `okx-radar-validation`.
- Do not modify the legacy scanner, existing legacy workflows, secrets, or order/trading systems.
- The default-branch notification workflow remains **manual-only** until the user explicitly authorizes scheduling.
- Keep the existing ServerChan endpoint and `SERVERCHAN_KEY` secret; never log the secret or its URL.
- A/B/C are research grades, not calibrated win probabilities or trade instructions.

## 2. Already demonstrated
- Independent OKX V3.3 manual market scan completed in GitHub Actions.
- A/B/C directional digest was accepted by ServerChan (`code=0`).
- User confirmed receiving the digest on WeChat.
- These facts establish the earlier end-to-end notification route, **not** that later cache, quota, configuration, or audit changes have been run successfully.

## 3. Current framework
- `okx-radar-config.json`: versioned settings and safeguards.
- `okx_radar_notify.py`: strict V3.3 result validation, ranking, stable UTC window identity, ServerChan send.
- `.github/workflows/okx-radar-notify.yml`: manual scan, result artifact, best-effort per-window cache receipt, four UTC daily cache slots, audit summary and artifact.
- `radar-result.json` is an output artifact, not a source of guaranteed future returns.
- Cache-based suppression is **best effort**. Cache eviction, race conditions, a failed save after accepted delivery, or other workflows using the same ServerChan account can exceed the nominal daily budget.

## 4. Required static checks before first production run
- [ ] Python compile and JSON configuration parse succeed.
- [ ] Workflow YAML syntax and expressions validate; `workflow_dispatch` is present.
- [ ] `schedule` is absent until explicit approval.
- [ ] No changes to legacy scanner files, legacy workflows, or trading/order code.
- [ ] Secret appears only as `secrets.SERVERCHAN_KEY`; no literal key or secret-bearing URL in logs.
- [ ] Config and code agree on the four-hour window, top-ten ranking and four-slot daily budget.
- [ ] Failure states do not present incomplete four-timeframe data as fully validated.
- [ ] Audit output distinguishes accepted delivery, persisted receipts, suppression and failure.

## 5. Required controlled acceptance tests (deferred at user's request)
- [ ] First same-window manual run: scan result generated, ServerChan accepted, both cache receipts saved.
- [ ] Second same-window manual run: duplicate suppressed, no second ServerChan call.
- [ ] New-window run: notification permitted if daily budget remains.
- [ ] Exhausted daily budget: notification suppressed with audit reason.
- [ ] Failed scan / missing result: daily error alert handling verified.
- [ ] Invalid configuration or malformed result: fail closed with clear log; no misleading market signal.
- [ ] Cache unavailable or evicted: document and verify fallback behavior.
- [ ] Artifact and audit retention verified.
- [ ] User explicitly authorizes any schedule trigger.

## 6. Production gates
Do **not** describe the framework as fully production-ready before the above tests pass.
If the notification quota must be a strict ceiling, replace the cache-based counter with an atomic durable state store or provider-side quota enforcement before scheduling.
A four-hour scan cadence would create six scans per day; a four-message daily budget means some scans will intentionally not notify.
The ServerChan account quota may be shared with other jobs and cannot be guaranteed from this workflow alone.

## 7. Operating modes
- Framework development: GitHub code/document updates only, no scans.
- Manual acceptance: user-authorized `workflow_dispatch`, no automatic scheduling.
- Scheduled research: only after explicit user approval, acceptance tests, and quota decision.
- Automatic trading: permanently outside this project scope.

## Additional offline corruption cases (authored; not run)
- [ ] Reject invalid base64 GitHub Contents payload before any write.
- [ ] Reject duplicate identities already present in ledger state.
- [ ] Reject a ledger document with a mismatched UTC day.
- [ ] Record actual unittest output separately before marking offline validation complete.

## Offline mock fidelity (authored; not run)
- [ ] Mocked GitHub Contents writes enforce SHA compare-and-swap on existing state files.
- [ ] Stale SHA and missing SHA for existing state return simulated 409 conflicts without changing state.
- [ ] Confirm full suite remains green after mock hardening; a test definition is not a test result.

## Local offline test runner (not yet executed)
- [ ] From a local checkout, run `python run_okx_radar_offline_tests.py` (stdlib only; no secrets).
- [ ] Runner disables socket connect, connect_ex, create_connection, and DNS lookup; imports only ledger unit tests, not the scanner or notifier.
- [ ] Capture actual `OFFLINE_RESULT` output and failures before marking the 31 authored cases as passed.
- [ ] A runner file committed to GitHub is not evidence that tests executed; no GitHub Actions run was triggered.

## Verified offline acceptance result — 2026-12-22
- GitHub Actions manual-only offline workflow run [51077294774](https://github.com/xj519245751-a11y/scheduled-tasks/actions/runs/51077294774) completed successfully against commit `6ddfa72910ef7be03d59436b0a5f9657f4fcfad1`.
- Log evidence: `OFFLINE_ONLY: network blocked; tests discovered: 31`; `Ran 31 tests in 0.009s`; `OK`; `OFFLINE_RESULT: PASS tests= 31 failures= 0 errors= 0`.
- Python compile step and network-blocked unittest step both passed; permissions were `contents: read`.
- This confirms only the 31 mocked/offline unit tests, not live GitHub Contents writes, actual ServerChan delivery, OKX scanning, cache-to-ledger migration, or schedule readiness.
- Earlier unchecked items referring to offline test execution are superseded by this verified run; live integration and operational acceptance remain pending.

## Post-baseline hardening — pending offline rerun
- Added UTC-day guards before and after the `accept` write, and run-owner verification on acceptance readback.
- Added two mocked tests: rollover before acceptance write leaves reservation unchanged; rollover after acceptance readback fails closed even though acceptance may have persisted.
- Baseline 31/31 pass applies only to earlier commit `6ddfa72910ef7be03d59436b0a5f9657f4fcfad1`. The current 33-test source has **not yet been executed**. Do not mark the current revision validated until a new offline-only run is inspected.
- No production ledger integration, credentials, scheduled scanning, or notification sending enabled.

## Current executable framework additions — 2026-12-22
- [x] Created `okx_radar_preview.py` for JSON digest preview using existing notifier formatting without ServerChan calls.
- [x] Added four offline preview tests: ranked JSON output, missing source, source-overwrite rejection, invalid engine rejection.
- [x] Added preview tests and Python compilation to the **manual-only** offline workflow; no new run triggered.
- [x] Published `OKX_RADAR_RUNBOOK.md` defining execution modes, JSON output contracts, safety boundaries, and source-of-truth links.
- [x] Added acceptance-side UTC rollover guards and two mocked tests after the verified 31-test baseline.
- [ ] **Re-run current 37-case offline suite and inspect logs**. Previous run 51077294774 verified 31 cases at an older commit only.
- [ ] Validate an actual existing `radar-result.json` through offline preview, then inspect output; synthetic fixture tests alone do not prove compatibility with every real report.
- [ ] Perform separately authorized controlled notification/cache acceptance; no send was triggered in this development phase.
- [ ] Approve separate ledger repository and scoped token before any live durable-state integration.
- [ ] Decide strict daily notification budget and schedule before enabling periodic scanning.

## Current hardening additions (awaiting validation)
- [x] Preview test now patches real urllib URL-opening primitive to detect accidental network access.
- [x] Preview tests verify notifier state and scan-status environment restored on success and failure.
- [x] Five offline framework-contract tests verify manual-only triggers, read-only permissions, disabled trading/scheduling, configured engine/ranking, and preview isolation.
- [ ] Execute current **44 authored offline cases** and inspect real GitHub Actions logs; baseline 31/31 does not validate these changes.

## Ledger action validation review
- [x] Corrected callable `execute()` to reject unknown action values before any GitHub API call; only `reserve` and `accept` are supported.
- [x] Added two mocked tests to check no API access and no mutation of an existing reservation for invalid actions.
- [ ] **46 authored offline cases require a new verified run**. Do not treat authored tests or a successful GitHub commit as runtime evidence.

## Acceptance evidence package (implemented, not yet run)
- [x] Manual-only offline workflow now uploads `okx-radar-offline-acceptance` (7-day retention), including `radar-offline-test-report.json`, synthetic `radar-fixture.json`, and `radar-notification-preview.json` when produced.
- [x] Offline runner records expected/executed/failure/error/skipped counts and a machine-readable pass flag; skipped cases prevent a passing status.
- [x] Synthetic preview is asserted to contain the fixture symbol and `sent=false`; it does not scan OKX or call ServerChan.
- [ ] Execute current 46-case suite via an explicitly authorized offline-only workflow and verify artifact contents and run logs. **No new workflow was started as part of this update.**
- [ ] Inspect preview generated from an actual saved radar result separately; synthetic fixture is not real-market acceptance evidence.

## VERIFIED offline acceptance — 2026-12-22 (latest)
- [x] GitHub Actions [run 51081223012](https://github.com/xj519245751-a11y/scheduled-tasks/actions/runs/51081223012) completed successfully on commit `1e8d592782e8414f5630a6cf54a5d672aa8ea287`.
- [x] Inspected job 157726573365 logs: `OFFLINE_ONLY: network blocked; tests discovered: 46`; `Ran 46 tests in 0.010s`; `OK`; `OFFLINE_RESULT: PASS tests= 46 failures= 0 errors= 0`.
- [x] Synthetic digest preview acceptance: `PREVIEW_ACCEPTANCE: PASS; sent=false`.
- [x] Artifact `okx-radar-offline-acceptance` uploaded (artifact ID `17555528768`, 7-day retention configured).
- [ ] Real saved OKX scan result -> preview compatibility remains unverified.
- [ ] Live manual notification, cache dedup, delivery quota, and audit acceptance remain unverified for the current workflow revision.
- [ ] No scheduled scan or trading enabled; no production readiness claim.

## Real historical OKX artifact preview review — 2026-12-22
- [x] Retrieved the actual `radar-result.json` artifact (artifact ID `17546764403`) from [historical scan run 51060978963](https://github.com/xj519245751-a11y/scheduled-tasks/actions/runs/51060978963). Snapshot: `2026-12-22T12:46:14.795000+00:00`.
- [x] Independently reproduced the notifier's qualification, opposite-direction filtering, A/B scoring and top-10 sorting on all 157 saved records, without network calls or notification delivery.
- [x] Observed A/B/C direction records `0/247/695`; qualified directional candidates `up=18`, `down=97`. Produced local JSON preview and summary for user review.
- [ ] **Direct invocation of the repository's exact `okx_radar_preview.py` and `okx_radar_notify.py` on this historical artifact has not yet been verified**; independent reproduction is not a substitute.
- [ ] This historical snapshot must never be treated as a fresh trading signal or automatically sent through ServerChan.
- [ ] Any real WeChat notification test requires separate explicit approval.

## Real historical artifact → original preview code compatibility — 2026-12-22
- [x] Used historical artifact `radar-result.json` from run 51060978963 (157 records) as direct input to a locally reconstructed copy of the repository's `okx_radar_preview.py` and `okx_radar_notify.py` formatter logic; configuration values matched the active config.
- [x] Invoked `python okx_radar_preview.py --report radar-result.json --output radar-original-preview.json` in an isolated local directory; output created successfully, `sent=false`.
- [x] Compared the original formatter output with the independently produced preview: exact equality of `title` and `message` (964 characters). The generation timestamps differ by design.
- [ ] For byte-for-byte provenance, repeat with repository files checked out directly; local files were reconstructed from GitHub source content, with nonfunctional comments omitted and a reduced equivalent config. This is **functional compatibility evidence**, not a GitHub Actions integration run.
- [ ] Actual WeChat/ServerChan sending, dedup and delivery audit are **not approved by this preview-only acceptance** and remain pending a separate explicit send authorization.

## Closeout review and stale-snapshot safety — 2026-12-22
- [x] Historical live scan and ServerChan provider acceptance confirmed by run 51060978963; **this predates** cache dedup and audit changes.
- [x] Added fail-closed UTC day/window/future snapshot guard to `okx_radar_notify.py --prepare`; offline historical previews remain supported through `--send` interception in the preview module.
- [x] Added two network-free tests for stale and future snapshots, bringing the authored suite to **48 cases**.
- [ ] **48-case revision not yet executed**; previous 46/46 PASS applies only to older commit. No workflow started and no WeChat notification sent.
- [ ] Current cache-based 4/day budget is best-effort, not a strict guarantee; durable ledger integration requires explicit credential/repository authorization.
- [ ] New manual notification workflow's cache dedup and audit statuses have not been verified by an actual current-workflow run.

## VERIFIED 48/48 offline acceptance — 2026-12-22
- [x] [GitHub Actions run 51085698669](https://github.com/xj519245751-a11y/scheduled-tasks/actions/runs/51085698669), job 157742205259, completed **success**.
- [x] Verified actual logs: `OFFLINE_ONLY: network blocked; tests discovered: 48`; `Ran 48 tests in 0.015s`; `OFFLINE_RESULT: PASS tests= 48 failures= 0 errors= 0`.
- [x] Synthetic preview accepted: `PREVIEW_ACCEPTANCE: PASS; sent=false`.
- [x] Acceptance artifact uploaded: `okx-radar-offline-acceptance`, ID `17557942882`, 1602 bytes, not expired (7-day retention configured).
- [ ] Cache-based notification dedup and audit are not yet runtime-verified for the current manual notification workflow; no ServerChan message sent by this offline run.
- [ ] Strict durable ledger remains standalone; needs separate private ledger repo and dedicated token before live integration.
