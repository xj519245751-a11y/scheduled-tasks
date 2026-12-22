# OKX Radar — independent ChatGPT and WeChat channel policy

Status: approved product direction; **not** evidence that either channel is fully operational. 2026-12-22.

## ChatGPT: short/mid-horizon, timely research alerts
- Use the existing enabled ChatGPT automations "OKX 雷达自动扫描" and "OKX A级结果核验"; do not create duplicate jobs.
- Only a new, verified, fresh, final A-grade research event from a completed GitHub run is eligible. If no final A, remain quiet. Never promote B/C or claim a calibrated probability.
- Evaluate 15m/1H/4H evidence, distinguishing short from mid horizon, and show conflict, liquidity, invalidation, scan run URL and confirmed candle close time.
- Deduplicate by symbol + direction + horizon + confirmed candle close, compare with prior successful run, and never replay stale signals.
- GitHub scanner completion must be verified by exact request_id, SHA and logs. A scheduled ChatGPT task run does not imply a successful GitHub scan.
- A ChatGPT scheduled-task notification is the active delivery mechanism; the private plugin is an on-demand GitHub research interface, not itself a push server.

## WeChat: longer-horizon, stronger-confirmation research alerts
- Prefer persistent 1D plus 4H agreement, complete 1H/15m supporting data, strict liquidity pass, no opposing A/B, and multi-snapshot persistence before classifying a candidate as long-horizon. Define and test persistence before live enabling; do not silently reuse the short-term A trigger.
- Use ServerChan only after dedup, audit and strict daily budget gates have been verified.
- Existing manual workflow and best-effort cache are **not** production-grade strict quota; dedicated private ledger and token remain pending.
- No automatic schedule or live sends are activated by this policy document.

## Reliability fault found
- ChatGPT automation "OKX A级结果核验" latest 2026-12-22 22:28 Beijing report says 21:05 and 22:05 expected scans missing, most recent success 20:12; report links run 51053816387.
- ChatGPT automation "OKX 雷达自动扫描" shows scheduled runs completed around 21:09 and 22:09 Beijing, but task completion alone does **not** establish a GitHub commit or successful scan. Investigate actual GitHub request commit, workflow event, run and logs, and permissions before calling this fixed.
- The independent branch workflow `.github/workflows/okx-radar-validation.yml` has `push` on request-file updates, plus manual dispatch; no schedule. Latest observed request_id `auto-watch-20261222T200938+0800`. It relies on ChatGPT automation submitting a new request to trigger the push.
- The main notification workflow `.github/workflows/okx-radar-notify.yml` is manual-only, cache best-effort; do not mistake it for an active WeChat schedule.
- Do not silently add push/schedule triggers, send messages, grant secrets or modify legacy scanners while repairing this incident.

## Required acceptance
1. For 4 consecutive expected hourly ChatGPT scan periods, record scheduled-task status, actual request SHA, GitHub workflow run, conclusion, V3_SUMMARY timestamp and confirmed candle close; all must match. Missing GitHub run is a failure, not zero signals.
2. ChatGPT notification: inject/observe fresh synthetic new A and repeat A in an isolated offline test, verify first candidate eligible, duplicate silent, stale and incomplete blocked, audit event recorded. Actual mobile delivery needs a user-received confirmation.
3. WeChat: test long-horizon persistence, duplicate suppression, failure paths and ledger reservation in offline mocks; live sending needs separate approval.
4. Neither channel executes trades. Do not equate A grade with numerical win probability without out-of-sample calibration.
