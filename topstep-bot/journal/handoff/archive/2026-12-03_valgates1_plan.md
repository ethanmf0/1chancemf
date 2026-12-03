# Plan: extra validation gates, round 1 (G7 delay, G8 concentration, G9 bootstrap CI, regime report)

Brief: journal/handoff/review.md (2026-12-03). Validator 1.0.0 -> 1.1.0.

## Files

| File | Change |
|---|---|
| research/delay.py (new) | `DelayedSignals(inner, bars=1)` wrapper Strategy |
| research/validation.py | G7/G8/G9 runners, regime breakdown, gates, verdict, report, CSV columns, VERSION 1.1.0 |
| config/validation.yaml | `g7_delay_bars`, `g8`, `g9`, `regime` under `gates`, with comments |
| tests/test_delay.py (new) | wrapper tests |
| tests/test_validation.py | new gate/regime/verdict/migration tests; two existing fixtures extended (see "Existing tests") |

Not touched: backtester, topstep_sim, live/, strategies/, risk/topstep configs.

## G7 delay (research/delay.py)

- `DelayedSignals(inner, bars=1)` is a Strategy. Each `on_bar` calls `inner.on_bar(ctx)` with the real, unchanged ctx, pushes the result (signal or None) into a FIFO of length `bars`, and returns the item that falls out. A signal from bar k is therefore returned at bar k+1 and the engine fills it at the open of bar k+2. Flats go through the same queue.
- Stop/target ticks are passed through unchanged (the engine measures them from the actual fill).
- `on_session_start` forwards to the inner strategy, then clears the queue. Signals still queued (sent on the last `bars` bars of a session) are dropped and counted in `dropped`. `dropped_total()` also counts what is left after the final session. Delayed entries that land at/after the cutoff are cancelled by the engine exactly as in the base run.
- The inner strategy sees the REAL position, which now lags its own request by one bar. Example: it asks to buy at bar k, and at k+1 it still sees itself flat. If it asks again, the engine ignores the second buy (already in a position) unless the first trade has closed by then. That is how a late-executing bot would behave, so I keep it rather than faking a position for the inner strategy. The wrapper itself never loses or duplicates a signal: each inner signal is returned exactly once or counted as dropped.
- `name`, `version` = the inner's; `params()` = inner params + `delay_bars`.
- validation.py: `run_delay(pdata, make, spec, eng, contracts, cfg)` runs `DelayedSignals(make(None), cfg g7_delay_bars)` at normal costs on the validation period. Gate G7: delayed net > 0. Report: delayed net, trades, expectancy R next to the base run, and dropped signal count.

## G8 concentration

`concentration(trades, contracts, share)` on the base validation trades:
- k = ceil(share x n), computed as `math.ceil(round(share * n, 9))` so 0.05 x 100 gives 5, not 6 through float error. Remove the k trades with the highest net $ (ties make no difference to the sum).
- Best year = calendar year (by session_date) with the highest net $. Net excluding it = sum of the other years.
- PASS only if both numbers > 0. No trades: FAIL. Only one year with trades: excluding it leaves $0, so FAIL.
- Report: n, k, net without the best k, best year and its net, net without the best year.

## G9 bootstrap confidence interval

`daily_ci(daily, contracts, cfg)`:
- Series = daily net P&L for EVERY validation session (no-trade days count as $0, same as the G5 input), scaled to `contracts`.
- Index paths from the existing `ts.make_paths(n, resamples, n, block, bootstrap_seed)`: block 5, seed from `defaults.bootstrap_seed`. Note: this is the existing moving-block bootstrap (fixed block length), not a stationary one with random block lengths. The brief says to reuse the existing settings, so I reuse the same function.
- 10,000 resamples of length n; statistic = mean. Interval = 5th and 95th percentiles (from `ci: 0.90`, two-sided). PASS: lower bound > 0.
- Memory: about 10,000 x 1,000 int64 indices, roughly 80 MB once. Acceptable; it can be chunked later if needed.
- Report: mean daily net and the interval.

## Regime breakdown (report only)

`regime_breakdown(pdata, trades, cfg)`:
- Daily close per session = close of the last bar that opens before that session's cutoff (15:00 CT, or the early-close cutoff), taken from `prep.arrays["close"]`. These are raw closes plus `prep.offset`, read only. The adj_* arrays are not used because the engine overwrites them during runs.
- Return for session d: `log(raw_d / (raw_{d-1} + off_{d-1} - off_d))`. The previous close is re-expressed in session d's contract, so a roll is not counted as a move. Nothing after session d's close is used.
- Volatility of day D = std (ddof=1) of the returns of sessions D-20..D-1. These are known before D's session opens (17:00 CT the evening before). It is shown annualised (x sqrt(252)) for readability. A day with fewer than 20 prior returns is labelled "unknown". The 60-day warm-up gives about 40 sessions, so this should not happen in 2019-2022.
- Cut points = `np.quantile(vol over the validation days, [1/3, 2/3])`. Bucket low if vol <= q1, mid if <= q2, else high.
- Caveat: the per-day vol uses no future data, but the cut points are computed over the whole validation period (as the brief says). Changing a future bar can move the cut points, though never a day's vol value. That is fine because this is a report, not a gate. The test therefore checks (a) a day's vol value does not change when future bars change, and (b) bucket assignment against fixed cut points.
- Tables: per calendar year and per bucket: days, trades, net $, expectancy R. Bucket rows also show the vol range.

## Gates, verdict, records

- `evaluate_gates` adds G7, G8, G9. Verdict: G0 FAIL means INSUFFICIENT EVIDENCE (unchanged). Otherwise PASS only if G1-G9 are all PASS or N/A (only G6 can be N/A). If there are no trades, G7, G8 and G9 FAIL. That case is already caught by G0.
- `RUN_FIELDS`: append at the END (the migration needs the old header to be a prefix): `G7, G8, G9, delay_net, net_wo_best5pct, net_wo_best_year, best_year, ci_low, ci_high`. Old rows get blanks through the existing `_migrate_header`, and their verdicts are not recomputed.
- Report: a section per new gate plus the regime tables. Gate names are added to the gate table. `gate_table` (CLI) shows them automatically.
- VERSION = "1.1.0".

## Config (config/validation.yaml, under gates)

```yaml
  g7_delay_bars: 1                  # G7: every signal (entries and flats) sent this many bars late; pass if net > 0 at normal costs
  g8: {drop_best_trades_share: 0.05}  # G8: net > 0 without the best 5% of trades (rounded up) AND without the best calendar year
  g9: {resamples: 10000, ci: 0.90}    # G9: block bootstrap (defaults.block, defaults.bootstrap_seed) of mean daily net; lower bound of the two-sided CI > 0
  regime: {vol_lookback_sessions: 20, buckets: 3}   # report only: 20-session realised vol of the 15:00 CT close, terciles over validation days
```

`buckets` is general (quantiles at i/buckets), so 3 gives terciles.

## Tests (synthetic, hand-checkable)

tests/test_delay.py:
- Signal at bar k: entry fill at the open of bar k+2 (base run: k+1). A flat signal is delayed the same way. stop_price / target_price are the same distance in ticks from the fill.
- A signal on the last bar of a session is dropped, counted in `dropped`, and not fired in the next session. Every inner signal is either returned once or counted as dropped (no loss, no duplicates).
- Planted Edge strategy (buys at 09:59, the 10:00 bar rises 5 ticks): delayed, it misses the edge bar, so G7 FAILs. Exact net checked by hand where the synthetic path allows it, otherwise net < 0 and trades = 250.

tests/test_validation.py:
- G8: a hand-made trade list. n=100 gives k=5, n=101 gives k=6, n=20 gives k=1. Best-year removal. One pass case, one fail on (a) only, one fail on (b) only.
- G9: constant +$10/day plus small noise passes (interval around 10). A zero-mean noisy series fails. The same seed gives the identical interval; a different seed gives a different one.
- Regime: the vol value of day D does not change when bars after D's close are changed. A hand-made close series with known returns gives the expected vol. Cut points and bucket assignment are checked on a known array. A roll (offset jump) is not counted as a return.
- Verdict: `_R()` passing on G0-G9; flipping any one of G7, G8, G9 to failing gives a FAIL verdict.
- Migration: a 1.0.0-header CSV with an old row keeps all its values (including verdict) and gets blanks for G7..ci_high.
- End to end: validate() on the planted Edge fills R["delay"], R["conc"], R["ci"], R["regime"], the report sections and the CSV columns.

## Existing tests (extended, not weakened)

1. `_R()` in test_validation.py builds a fake result for `evaluate_gates`. It has no G7-G9 inputs, so `test_gate_thresholds_come_from_config` (expects PASS) would hit a KeyError. I add passing `delay`, `conc` and `ci` entries to `_R()`. All existing assertions stay as they are.
2. `test_journal_header_migration_keeps_old_rows` builds its "old" header as `RUN_FIELDS[:-6]` (the six variance columns). Once 9 columns are appended, that slice no longer means "the header before the variance columns". I change it to slice at the index of `strat_daily_std`, which keeps the test's meaning, and add a separate 1.0.0 to 1.1.0 migration test.
3. The planted-edge test keeps its assertions. Its verdict is already FAIL because of G3/G5.

## Runtime

G7 adds one backtest per exam. G9 is about 10k means of ~1,000 days (seconds). The regime report is negligible. Overall about +1 base backtest.

## Questions for approval

1. Real-data proof: I recommend NOT writing new dummy-2.0.0 exam rows. Instead I would run one `--no-write` exam of dummy-2.0.0 on nq to check the new code on real data (rolls, early closes, ~1,000 sessions, G9 memory). It writes no CSV row, so it is not a recorded family look. Alternative: write full runs on nq and es (2 more "dummy" family looks, acceptable per the brief). Which do you want?
2. Inner strategy sees the real (lagging) position under G7 (see the G7 section). OK, or do you want a virtual position shown to the inner strategy?
3. G9 uses the existing fixed-block bootstrap, not a stationary bootstrap. OK?
