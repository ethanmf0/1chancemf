# Result: limit-order entries + new markets (brief in review.md, plan in plan.md)

## Task 1: limit-order fill model (done 2026-12-05)

### Changed files
- strategies/base.py: Signal gains `order_type` ("market" default | "limit"), `limit_price`,
  `expiry_bars`, `expiry_ct`; new side "cancel".
- research/backtester.py: `limit_fill`, `expiry_epoch_min`, signal checks, resting orders in the bar loop.
- components/exits.py: `limit_entry_bar`; `simulate(..., limit=, until=)` on the same fill function;
  `Trade.limit`; `costs()` charges entry slippage only for market entries.
- live/run_bot.py: a signal with `order_type` other than "market" is rejected (BAD_SIGNAL). Without this the
  new field would have been ignored and a limit signal sent as a market order.
- tests/test_limit_orders.py (new), tests/test_live_bot.py (one test for the rejection).

### Rules as built
- Fill: a later bar trades 1 tick through the limit; fill = limit; no entry slippage; fees unchanged.
- Cancelled: expiry, cutoff, data gap > max_fill_gap_minutes, session end, "cancel". A new entry signal
  replaces the resting order (not counted as cancelled). A "flat" signal while flat leaves it resting.
- `expiry_bars` = N: may fill in the next N bars. `expiry_ct` = M: no fill in a bar starting at or after M;
  M >= 17:00 means the evening that opens the session.
- Fill bar: only the stop is checked (owner answer 1), filled at the stop price - slippage, also when the bar
  opened beyond it.
- Limit prices off the tick grid raise an error.

### One reading not covered by the plan (components/exits, E6)
For a limit entry, the E6 "best excursion" counts only the fill bar's CLOSE, not its high (low for shorts),
because that extreme may have traded before the fill. Same reasoning as owner answer 1. Affects E6 limit
trades only.

### Checks
- Tests: 506 passed before; 541 passed after. No existing test changed.
- Parity, limit trades: backtester = combo engine on synthetic data for E1, E2 (two variants), E4, E5, E6_30.
  E3 cannot be expressed as a backtester Signal; its fill-bar rule has a direct test.
- Market orders unchanged: trades, daily and counters digests identical before and after on synthetic data
  and on ES design data 2010-06-07..2015-12-31 (dummy strategy, seeds 1 and 2).
- Stored menu v1 combos: parity_check, 20 per market on design data, all identical to the stored trades and
  to the backtester.
- These runs are engine checks: no trial rows, no result files, workbook not refreshed.

### Note for Task 5
Stored combo trades have no entry-type column; c1/c2 already carry the right costs. Any code that rebuilds
costs from the exit reason alone must be checked before T2L/T5L results are used.

## Task 2: data quotes and purchase proposal (done 2026-12-05, nothing bought)

Changed: research/cost_quotes.py (mode `markets`; `stype_in` allow-list parent | continuous; the endpoint
allow-list is unchanged), tests/test_cost_quotes.py (3 tests added; file: 10 passed),
journal/results/data_purchase_proposal.md (new).

Calls: 24 free metadata quotes (results/cost_quotes/20261205-164150_markets.json). No data endpoint called.
Result: v.0 + v.1 is cheaper than parent for all four markets. ZN $22.80, 6E $24.60, GC $30.04, CL $38.28.
Proposal: ZN + 6E v.0 + v.1, full window, $47.40 (credit about $66, owner's figure, not checked). No three
markets fit.
Not verified: that v.0 + v.1 holds both contracts at every roll; raw-symbol mapping for continuous downloads.
Both are Task 3 checks.
No strategy results written: workbook not refreshed.

STOP: waiting for the owner's written approval of an exact list and total.

## Task 3: download and pipeline for ZN and 6E (2026-12-05) - one part waiting for a decision

Owner approval: ZN.FUT + 6E.FUT parent, ohlcv-1m, quoted $53.52, stop above $56. Re-quote $53.5201.
Billed (Databento job details): ZN $24.909, 6E $28.611, total $53.52. Ledger: journal/data_purchases.json.
Inspection report: journal/2026-12-05_raw_data_inspection_zn_6e.md.

### Done
- research/data_download.py (new; tests/test_data_download.py): only the approved list, re-quote with the $56
  cap, one batch job per market, never retried, hashes checked, billed cost recorded.
- research/data_pipeline.py + config/sessions.yaml `markets:`: per-market roll rule, expiry rule, no 15:15 halt,
  own closure calendar. 2023+ in *_holdout.parquet.
- ES/NQ: all 12 processed parquet files and the report rebuilt byte-identical (rebuilt into a scratch folder;
  no automated test for this, only for the unchanged ES/NQ settings).
- Forced-roll backstops: ZN 11 weekdays, 6E 0. My first values (17 and 2) fired before volume moved (64 of 67
  and 66 of 66 rolls forced). New values set from volume crossover timing in 2010-2015 (volumes only).
- research/inspect_raw.py: new markets list no price examples from 2016 on.
- config/contracts.yaml: ZN, 6E, M6E; `new_market_contract` (separate key, so the existing test on
  `default_contract` stays as it is); correlation-group note. GC and CL not bought, not added.
- research/backtester.py load_market, components/data.py: accept configured markets; seal and holdout tests for
  zn and 6e (tests/test_new_markets.py).
- Tests: 567 passed. parity_check on stored menu v1 combos (10 per market, seed 2): all ok.

### Not done: waiting for the owner (new design decisions, Opus rule in the plan review)
A. Research tick for new markets. The plan says: thread tick size through features, intraday, setups, triggers,
   exits, procedure, combo_engine, stage1, proc_null. 6E/M6E prices are decimals: comparisons such as
   close >= level + 2 ticks then fail on float error unless tolerances are added in many places, including the
   shared fill functions. Proposed instead: convert new-market prices once, at load, to research units
   (price / tradable tick x 0.25). All grids become exact, the engine and fill rules stay untouched, ES/NQ
   cannot change, and $ P&L is the same (point value = tick value / 0.25). Cost: stored new-market prices and
   limit prices are in research units, not quoted prices.
B. 6E roll gap (see the inspection report, point 1). Proposed: for ZN and 6E use the median of new minus old
   over the last 60 common minutes of the decision session; ES/NQ unchanged. Changes adj_offset only.

Until A is decided the combo engine does not run on zn or 6e (no round-level setting for them in
config/combos_v1.yaml).

