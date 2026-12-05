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
