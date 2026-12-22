# V3.4 shadow foundation (research-only)

This directory is intentionally NOT imported by `okx_radar_engine.py` or any
production workflow. No OKX API requests, credentials, notifications, orders,
or deployment are performed by these modules.

## Offline tests

```bash
python -m unittest discover -s tests -p 'test_v34_shadow.py' -v
```

## Boundaries

- `summarize_scan_health` classifies a supplied *same-universe* count
  summary; it does not yet parse actual GitHub job logs. `completed`
  defaults to False to avoid false SUCCESS classifications.
- `detect_regular_divergence` uses strict two-left/two-right price pivots,
  comparing DIF at the price pivots. It enumerates adjacent pivot pairs
  rather than V3.3's latest-two, last-10-bars behavior. It is not a
  production signal or a drop-in replacement.
- `confirmed_close_ms` is the close of the second right-side bar.
  `observed_ms` is the observation timestamp of this invocation, not
  a durable first-seen timestamp. Persistence must establish first-seen.
- Input DIF must be computed from historical data available as of
  observation; caller must verify candle confirmation and data provenance.
- No changes to A/B/C grading, liquidity filters, schedules or alerts.
- Golden fixture parity against V3.3 and real GitHub Actions CI remain
  separate future acceptance gates.
