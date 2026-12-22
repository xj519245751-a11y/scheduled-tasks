# OKX independent radar — framework and operating boundaries

## Scope
- Independent V3.3 research radar on `okx-radar-validation`; legacy scanner is untouched.
- Default branch hosts only the isolated manual notification workflow and notifier.
- No trading, order placement, or automatic schedule.

## Current pipeline
1. Manual `workflow_dispatch` checks out the independent radar branch.
2. V3.3 scans OKX public USDT swap market and produces `radar-result.json`.
3. Artifact is retained for seven days.
4. Isolated notifier reads result, filters four-timeframe and liquidity-ineligible candidates, excludes contradictory A/B directions, ranks the remaining directional A/B candidates, and sends a ServerChan digest.
5. The notification workflow uses GitHub Actions cache as a best-effort per-four-hour-window receipt. Failed scans have a daily UTC error key.

## Configuration
`okx-radar-config.json` is a **framework contract and future integration target**, not yet wired into the engine or notifier. Do not claim its numeric settings are enforced until code reads and validates the file.
- A/B/C are research grades, not win probabilities.
- Ranking is not a trade signal or a guarantee of price movement.
- No scheduled workflow trigger is enabled.

## Outstanding safeguards
- A best-effort four-slot UTC daily notification budget is implemented with GitHub Actions Cache. This is **not** an atomic or guaranteed quota ceiling; cache eviction, save failures and other workflows using the same ServerChan account can still consume additional quota.
- Cache receipts are best effort; GitHub may evict caches. This is not a transactional or permanent notification database.
- Notification audit summary and seven-day audit artifact have been added to the manual workflow; these additions are not yet runtime-validated. Keep keys out of logs.
- Test same-window repeated manual runs, next-window behavior, failed scans, and cache misses before production scheduling.
- A scan is allowed to fail; incomplete four-timeframe data must not be presented as complete.
- Obtain explicit authorization before adding a `schedule` trigger.

## Operations
Manual workflow: `.github/workflows/okx-radar-notify.yml`.
Notifier: `okx_radar_notify.py`.
Research request: `okx-radar-request.json` on independent radar branch.
No test runs should be triggered solely by changes to these framework documents.

## Release gate
See [`OKX_RADAR_RELEASE_CHECKLIST.md`](OKX_RADAR_RELEASE_CHECKLIST.md) for static checks, deferred acceptance tests, and explicit schedule authorization. No production-readiness claim until acceptance passes.
