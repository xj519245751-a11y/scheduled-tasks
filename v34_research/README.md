# V3.4 shadow foundation — research-only

This package is not imported by the production radar or its notification
workflow. No orders, production alerts, deployment, scheduled jobs, or VPS
access are performed.

## Components

- `scan_health.py`: classify supplied same-universe scan coverage.
- `divergence_timing.py`: strict confirmed-candle regular top/bottom
  divergence; event identity and exact confirmation-close timestamps.
- `event_ledger.py`: local SQLite research event persistence and idempotent
  insertion; **not** a production notification outbox or concurrency SLA.
- `replay.py`: prefix-by-prefix synthetic historical event replay.
- `fixture_loader.py`: strict offline candle+DIF fixture input.
- `provenance.py`: SHA-256 frozen-file fingerprint and declared source
  metadata; a fingerprint does not prove upstream authenticity.
- `okx_history.py`: offline conversion of OKX-shaped public history responses
  and causal EMA12/EMA26 DIF. It performs **no HTTP requests**.
- `warmup_replay.py`: research replay with default 200-bar warm-up gate;
  it now invokes the strict OHLC quality audit before any early return.
- `history_audit.py`: reject invalid OHLC, nonfinite values, gaps and
  incompatible timeframe intervals before replay.
- `history_pages.py`: offline merging of frozen OKX history pages, rejecting
  conflicting overlaps and gaps.
- `okx_fetch.py`: explicitly invoked, bounded read-only public history
  retrieval; never imported or run by production workflows.
- `timeframe_contract.py`: fixed-duration contract for 15m, 1H, 4H and
  1D radar bars. The warm-up replay now checks interval continuity before
  classifying short histories, so malformed data cannot be mislabeled as
  merely insufficient warm-up.

## Run tests

```bash
python -m unittest discover -s tests -p 'test_v34_shadow.py' -v
python -m unittest discover -s tests -p 'test_v33_frozen_baseline.py' -v
python -m unittest discover -s tests -p 'test_v34_event_ledger.py' -v
python -m unittest discover -s tests -p 'test_v34_replay.py' -v
python -m unittest discover -s tests -p 'test_v34_fixture_loader.py' -v
python -m unittest discover -s tests -p 'test_v34_provenance.py' -v
python -m unittest discover -s tests -p 'test_v34_okx_history.py' -v
python -m unittest discover -s tests -p 'test_v34_warmup_replay.py' -v
python -m unittest discover -s tests -p 'test_v34_timeframe_contract.py' -v
python -m unittest discover -s tests -p 'test_v34_history_pages.py' -v
python -m unittest discover -s tests -p 'test_v34_okx_fetch.py' -v
python -m unittest discover -s tests -p 'test_v34_history_audit.py' -v
```

The V3.3 freeze suite pins the engine's Git blob and deterministic grading
smoke cases. It is not complete historical parity evidence.

## Offline real-data preparation

To prepare a real-data research sample, independently obtain a frozen,
confirmed-only OKX `/api/v5/market/history-candles` JSON response, record
the retrieval time and endpoint, normalize it with `okx_history.py`,
compute causal DIF, save a JSON fixture, and validate/fingerprint the exact
bytes. Verify the actual response source separately; never label a
synthetic or copied payload as authenticated exchange data.

**Important:** A single page of OKX history is usually too short for the
default 200-candle warm-up. Multiple pages require strict chronological
continuity and no duplicate opens before replay. No production API is
called by this research package.

## Limits / release gates

- `confirmed_close_ms` is the close of the second right-side pivot
  confirmation candle; `observed_ms` is the invocation observation time.
  Historical replay first-seen timestamps are simulated, not live sightings.
- Research detector enumerates adjacent pivot pairs, unlike V3.3's
  latest-two and last-10-bars behavior; it is not a drop-in replacement.
- Causal DIF starts its EMA at the first close. Default 200-bar warm-up
  is conservative, not proof of convergence to a specific tolerance.
- No real OKX candle fixture has been authenticated and replayed here.
- No forward outcome study, realistic transaction costs, phone delivery
  audit, production-grade outbox, or shadow-live validation is complete.
- Never alter A/B/C grading, production liquidity filters, schedules,
  notifications, or trading without a separate explicit authorization.

## Reproducible offline pipeline

`v34_research.pipeline.run_frozen_research` accepts an already frozen JSON
fixture, saves a canonical research-only report and binds the fixture SHA256,
optional `asof_ms` cutoff, and `warmup_bars` into the saved report and receipt.
Changing these research assumptions changes the report checksum. A fixture
source declaration or checksum alone does **not** authenticate the exchange.
No network calls, trading orders, production alerts, or schedules are made by
this offline pipeline. `okx_fetch.fetch_frozen_history` is a separate,
explicitly invoked read-only network adapter.
