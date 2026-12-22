# OKX Radar — autonomous verification and research iteration protocol

Status: engineering protocol, not an enabled scheduler or trading system.

## Non-negotiable boundaries
- Radar produces research candidates only. Human approves every trade; no order placement.
- Do not modify legacy `main.py` or `.github/workflows/scheduled.yml`.
- No recurring scan, live ServerChan send, repository/token permission expansion, or production ledger activation without explicit approval.
- Never send historical signals as current alerts.
- Current 48/48 offline test pass verifies software invariants, **not** predictive accuracy.

## Iteration gates
1. Freeze a baseline revision and record config, engine version, sample period, market universe and selection criteria.
2. Run network-blocked unit/contract tests and require zero failures/errors/skips.
3. Replay archived OKX results to verify deterministic grades, liquidity exclusion, ranking and digest formatting.
4. For historical predictive backtests, require timestamped *historical OHLCV* and point-in-time contract universe; a single saved snapshot is insufficient.
5. Predefine long/short prediction horizons (e.g. 4h, 24h, 7d), entry observation timestamp, exit price convention, fees, funding, slippage, missing-data policy and baseline comparison **before** evaluating.
6. Use chronological train/validation/test splits and a genuinely held-out final period; avoid look-ahead, survivorship bias, parameter tuning on test data, and repeated test-set reuse.
7. Report per-side precision, recall or hit rate with sample counts and uncertainty, coverage, drawdown or adverse excursion where calculable, baseline performance and cost assumptions. No win-rate claims without measured evidence.
8. Change one bounded hypothesis at a time; run regression tests and out-of-sample evaluation; reject regressions, preserve versioned evidence, and stop if evidence is insufficient.
9. Audit notification dedup, cache failure, daily quota and receipt statuses with simulated provider; actual delivery needs separate controlled authorization.
10. Move to strict persistent daily quota only after separate private ledger repo and dedicated least-privilege credential are approved; reserve-before-send, fail closed, never retry uncertain delivery.

## Current evidence
- Offline workflow run 51085698669: 48/48 PASS, zero errors/failures; synthetic preview sent=false.
- Historical scan run 51060978963: actual OKX snapshot and ServerChan provider accepted; this predates the current cache dedup/audit workflow.
- Real historical snapshot → formatter preview: content matched independent reconstruction; this is formatting evidence only.
- Live current-workflow dedup/audit: NOT VERIFIED.
- Historical predictive backtest: NOT PERFORMED; a multi-period historical market dataset is needed.
- Durable ledger: standalone prototype, NOT WIRED.
- Four-hour schedule and automatic trading: DISABLED.

## Decision and handoff
Autonomous engineering edits and offline research are permitted within the radar-only scope. External messages, permission grants, scheduling, production-state changes, payments, destructive actions and final acceptance remain explicit user decisions. GitHub connector currently supports repository edits and reading workflow runs, but not dispatching a fresh workflow. Do not bypass this by adding push/schedule triggers.
