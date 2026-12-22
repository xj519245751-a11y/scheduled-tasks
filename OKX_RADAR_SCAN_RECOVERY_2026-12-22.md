# OKX Radar — hourly scan recovery incident, 2026-12-22

## Confirmed facts
- The independent branch workflow `.github/workflows/okx-radar-validation.yml` is push-triggered on `okx-radar-request.json`, with no native schedule. Its prior latest successful auto-watch run was 51053816387 (request `auto-watch-20261222T200938+0800`, SHA `4b80fa23a5c7141cc4120e7f996c5eab494acdb8`).
- At the 2026-12-22 22:59 Beijing inspection, the GitHub branch history contained no automatic 21:xx or 22:xx request commit. The ChatGPT hourly scan task was enabled and its recent scheduled executions were marked completed, but that status did not imply a GitHub commit.
- The specific reason those scheduled executions did not submit is **not yet proven**; do not claim a GitHub runner outage or a permissions failure without task-level error evidence.
- The ChatGPT hourly scan task instructions were updated in place, retaining its hourly schedule and write scope. New text requires actual GitHub commit verification and explicit error reporting instead of silent success on a missed scan.
- One authorized immediate recovery invocation was performed, no historical backfill: new request `auto-watch-20261222T225948+0800` committed only to `okx-radar-validation:okx-radar-request.json`, commit `0746cb13f2c3bc6b5b625fff7c1ce5ec8dea1c39`.
- GitHub Actions run `51089435641` appeared for that exact SHA as event push, status **queued** when last checked. This proves the request-to-Actions trigger works for the recovery invocation, not that scanning or future hourly automation is reliable.

## Acceptance still open
- Verify run 51089435641 finishes success and contains matching V3_SUMMARY, actual OKX snapshot, coverage, and result artifact.
- Observe four consecutive scheduled hourly task periods without manually triggering or repairing any of them; for each, match task execution → request_id → exact SHA → Actions run → success → fresh V3_SUMMARY. If any missing, incident remains open.
- No new notification, ServerChan send, cron or auto trading was activated by recovery.
- Do not interpret a task's `completed` flag as a successful GitHub scan.
