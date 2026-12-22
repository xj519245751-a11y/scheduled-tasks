# OKX Radar — executable framework contract

## Current modes and outputs

| Mode | Entry | Output | External effects |
|---|---|---|---|
| Offline tests | `python run_okx_radar_offline_tests.py` | `OFFLINE_RESULT: PASS/FAIL`, case counts | None; network socket calls blocked |
| Offline digest preview | `python okx_radar_preview.py --report radar-result.json --output radar-notification-preview.json` | UTF-8 JSON with `schema_version`, `mode=offline_preview`, `sent=false`, `generated_utc`, `source`, `title`, `message` | No scan or notification |
| Manual research scan | `okx-radar-validation` engine / existing manually triggered radar workflow | `radar-result.json` artifact (six long/medium/short up/down groups; A/B/C; 1D, 4H, 1H, 15m; liquidity filtering) | Reads public OKX market data |
| Manual notification | `.github/workflows/okx-radar-notify.yml` (manual only) | ServerChan digest and `radar-notification-audit.json` artifact | **Sends external notification**; only on separate authorization |
| Durable ledger prototype | `okx_radar_ledger.py` and `okx_radar_ledger_identity.py` | reservation state / identity JSON | **Not integrated**, requires separately approved repository and credential |

## Preview usage

A radar result must already exist locally. The preview does **not** create or fetch one:

```bash
python okx_radar_preview.py --report radar-result.json --output radar-notification-preview.json
```

The preview reuses the notifier's existing ranking and message formatting but intercepts the send function. It never uses `SERVERCHAN_KEY`. It rejects missing reports, invalid engine/rule/mode and output paths that overwrite the input. The JSON is a *research-message preview*, not proof of provider acceptance or delivery. Preview text may contain historical market symbols and timestamps from the input report.

## Verification and release boundary

- Verified earlier: [31/31 mocked offline tests](https://github.com/xj519245751-a11y/scheduled-tasks/actions/runs/51077294774) at commit `6ddfa72910ef7be03d59436b0a5f9657f4fcfad1`.
- After that run, the ledger acceptance rollover guards and offline preview tests were added. **The current source revision is not yet validated by a new test run.**
- The current offline suite contains 28 ledger tests, 7 identity tests, 6 preview tests and 5 framework-contract tests: **46 authored cases**, subject to test discovery and actual execution.
- No scheduled scanning, automatic trading, live ledger repository, new credential or live notification was enabled by this framework update.
- The existing cache-based daily budget is best-effort, not a strict global delivery cap. The durable ledger is not connected.
- Production authorization requires controlled scan/notification acceptance, strict budget design decision, credentials and explicit schedule approval.

## Additional safety checks
- Offline preview tests patch the actual URL-opening primitive (not merely the notifier send function), and check restoration of notifier state and scan-status environment after both success and failure.
- Framework-contract tests check manual-only workflow triggers, read-only permissions, disabled trading/scheduling, ranking/timeframe configuration, and absence of direct notification/network code in the preview.
- The 46-case current source revision has not been run; the 31-case baseline is the only independently verified offline result.

## Ledger action validation hardening
- The callable ledger API now rejects any action other than `reserve` and `accept` before making API calls. Previously an unknown action could reach the acceptance branch even though the CLI parser restricted input.
- Two additional mocked tests assert that unknown actions cannot make a GitHub API call or modify a previously reserved state.
- This is a framework hardening change, **not** evidence of a passing current test run.
