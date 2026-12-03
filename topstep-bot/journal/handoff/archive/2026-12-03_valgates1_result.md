# Result: extra validation gates, round 1 (G7 delay, G8 concentration, G9 bootstrap CI, regime report)

Brief and plan approval: journal/handoff/review.md (2026-12-03). Plan: journal/handoff/plan.md. Built as approved. Validator 1.0.0 -> 1.1.0.

## Files changed

| File | Why |
|---|---|
| research/delay.py (new) | `DelayedSignals(inner, bars)`: returns each inner signal `bars` bars later, so a signal at bar k fills at the open of bar k+1+bars. Stop/target ticks unchanged. Session starts are forwarded; signals still queued at a session start are dropped and counted (`dropped`, `dropped_total()`). The inner strategy sees the real, lagging position. |
| research/validation.py | `run_delay` (G7), `concentration` (G8), `daily_ci` (G9), `session_closes` / `session_vol` / `vol_buckets` / `regime_breakdown` (report), gates G7-G9 in `evaluate_gates`, verdict needs G1-G9 PASS/N/A, report sections (`render_new_gates`), 9 new CSV columns, VERSION 1.1.0. |
| config/validation.yaml | `g7_delay_bars: 1`, `g8: {drop_best_trades_share: 0.05}`, `g9: {resamples: 10000, ci: 0.90}`, `regime: {vol_lookback_sessions: 20, buckets: 3}`, with comments. The G9 comment says "moving-block bootstrap", not stationary. |
| tests/test_delay.py (new) | wrapper tests |
| tests/test_validation.py | new gate, regime, verdict and migration tests, plus three changes to existing tests (below) |

Not touched: backtester, topstep_sim, live/, strategies/, other configs. journal/validation_runs.csv has no new rows.

## Implementation notes

- G7: the delayed run uses the same data, contract and costs (1 tick/side). The gate detail shows delayed net, trades and expectancy R beside the base run. The report also shows dropped signals.
- G8: k = ceil(0.05 x n), with float error guarded (100 trades give 5, 101 give 6). Best year = highest net $ (first on ties). With only one year of trades, removing it leaves $0, so G8 fails.
- G9: daily net of every validation session (no-trade days = $0), scaled to `contracts`. It uses `ts.make_paths` (moving-block, block 5, `bootstrap_seed`), 10,000 resamples as long as the series, and the 5th/95th percentiles of the mean.
- Regime: the daily close is the close of the last bar that opens before the session cutoff (15:00 CT, or the early-close cutoff). The return re-expresses the previous close in today's contract via `adj_offset`, so rolls are not counted as moves. Day D's vol = std of the returns of sessions D-20..D-1 (20 returns need 21 closes). Cut points = quantiles over the validation days. A day's vol value never uses future bars; the cut points do span the whole period (report only, as the brief says).

## Changes to existing tests (approved; each test keeps its meaning)

1. `_R()` fixture: added passing `delay`, `conc`, `ci` inputs. All existing assertions are unchanged.
2. `test_journal_header_migration_keeps_old_rows`: the "old header" is now cut at `strat_daily_std` instead of `RUN_FIELDS[:-6]`. The meaning is the same (the header before the variance columns), and it stays correct now that 9 columns are appended.
3. `test_advisory_other_market_is_reported_and_not_a_gate` (not listed in the plan, found while running the suite): it asserted `"G7" not in R["gates"]`, meaning "the advisory run adds no gate". G7 is now a real gate, so that line had to change. It now asserts that the gates are exactly G0-G9 AND that a run without the advisory gives identical gates and verdict. This is stronger than the old check, not weaker.

## Tests

`python -m pytest -q`: **315 passed** (36.7 s).

New tests cover:
- Delay: a signal at bar 2 fills at bar 4 instead of 3, and a flat at bar 5 exits at bar 7 instead of 6. Exact prices are checked, and stop/target sit at the same tick distance from the fill. A 2-bar delay works. A signal on the last bar is dropped, counted and not carried into the next session, across 3 sessions. Every signal comes out once, as the same object and in order, or is counted as dropped (sent = released + dropped). Bad `bars` values are rejected.
- G8: rounding at n = 1, 20, 100, 101, 119, 121. One pass case, a fail on (a) only, a fail on (b) only, and a one-year fail.
- G9: a positive series passes (interval inside 9-11). A zero-mean series fails. The same seed gives an identical interval and a different seed a different one. Contracts scale the interval linearly. The interval equals the 5th/95th percentile computed directly.
- Verdict: each of G7, G8, G9 failing on its own (including exactly 0 and missing inputs) makes the overall verdict FAIL.
- Regime: a hand-made close series gives the exact rolling std. Changing a future close leaves vol unchanged up to and including that day. A roll with offsets gives zero returns, not a jump. Cut points and buckets are checked on [0..6] (a vol equal to a cut point goes to the lower bucket) and NaN gives "unknown". On real `prepare()` output, the close is the 14:59 bar. Changing every bar from day 30 on leaves vol for days 0-30, and buckets against fixed cut points, unchanged.
- End to end on the planted Edge: G7 FAILs with net equal to the hand-computed 10:01-open to 10:03-open P&L. G8 = (k 13, $2,370, best year 2019, $0) FAIL. G9 interval [10, 10] PASS. The regime tables, CSV columns, validator_version 1.1.0 and report sections are all checked.
- Migration 1.0.0 -> 1.1.0: the old row keeps every value, including its verdict, and the 9 new columns are blank.

## Real-data check: dummy-2.0.0 on nq, `--no-write` (no CSV row, not a recorded family look)

Run in-process with the default config (100 null seeds, 1,000 bootstrap paths, 10 micros), same as the CLI with `--no-write`. **Runtime 68 s**, against 57-66 s for the six 1.0.0 runs in validation_runs.csv. Verdict FAIL, as expected for the control.

| Gate | Result | Numbers |
|---|---|---|
| G7 delay | FAIL | net $-33,304 with signals 1 bar(s) late (1304 trades, -0.128R; base $-38,142, 1303 trades) |
| G8 concentration | FAIL | net $-63,736 without best 66 trades (5%); $-35,241 without best year 2021 |
| G9 bootstrap CI | FAIL | mean daily net $-37.50, 90% CI [$-52.64, $-21.89] (moving-block, block 5) |

G7 delay (every signal 1 bar late, normal costs):

| run | trades | net $ | expectancy R |
|---|---:|---:|---:|
| base | 1303 | -38,142 | -0.146 |
| delayed | 1304 | -33,304 | -0.128 |

Signals dropped at session ends: 1. The extra delayed trade is the expected lagging-position effect: the inner strategy saw itself flat one bar longer.

G8: net without the best 66 of 1303 trades: $-63,736 (those trades made $25,595). Best year 2021 ($-2,901); net without it: $-35,241.

G9: moving-block bootstrap, block 5, seed 1, 10,000 resamples of 1017 sessions. Mean daily net $-37.50; 90% interval [$-52.64, $-21.89].

Regime breakdown (report only):

| year | days | trades | net $ | expectancy R |
|---|---:|---:|---:|---:|
| 2019 | 251 | 292 | -10,657 | -0.182 |
| 2020 | 252 | 335 | -14,322 | -0.214 |
| 2021 | 258 | 330 | -2,901 | -0.044 |
| 2022 | 256 | 346 | -10,261 | -0.148 |

Volatility: 20-session annualised, cut points 16.6%, 27.0%.

| vol bucket | vol range | days | trades | net $ | expectancy R |
|---|---|---:|---:|---:|---:|
| 1 of 3 | 6.5% - 16.6% | 339 | 425 | -6,725 | -0.079 |
| 2 of 3 | 16.6% - 27.0% | 339 | 417 | -20,557 | -0.246 |
| 3 of 3 | 27.1% - 94.8% | 339 | 461 | -10,859 | -0.118 |

On real data, every validation day has a vol bucket: the 60-day warm-up is enough, so there is no "unknown" row. The vol range is plausible for NQ (the 2020 crash is at the top). Rolls and early-close days ran without errors.

## Next (round 2, not built)

- Shuffled-data test
- +-1 tick price noise test
- Deflated Sharpe / idea count
- Probability of backtest overfitting (PBO) for grids
