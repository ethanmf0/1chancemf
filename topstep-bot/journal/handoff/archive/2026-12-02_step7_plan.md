# Plan: Step 7 validation (research/validation.py)

Written 2026-12-02 by Claude Code, for journal/handoff/review.md (Step 7 brief).
No code written yet.

## Files

| File | Change |
|---|---|
| `config/validation.yaml` | New. Periods, gate thresholds, null/bootstrap sizes, defaults |
| `research/validation.py` | New. Registry, matched null, stress, sensitivity, walk-forward, gates, report, CLI |
| `research/backtester.py` | Small refactor, no behaviour change: split `run_backtest` into `prepare` + `run_prepared(prep, ...)` so ~130 runs share one data load and one `prepare` |
| `strategies/base.py` | Optional `param_grid()` hook (default `None` = no walk-forward) |
| `tests/test_validation.py` | New, synthetic data only |
| `journal/strategy_registry.csv` | New, append-only |
| `journal/validation_runs.csv` | New, append-only, one row per validation run |
| `journal/validation/` | New, one report per run |

Everything stays in one `validation.py` (about 600 lines) unless it grows
past that; `MatchedRandom` lives there, not in `strategies/`, so the
backtester's strategy loader never picks it up.

## config/validation.yaml

```yaml
periods:
  development: {start: "2010-06-07", end: "2018-12-31"}
  validation:  {start: "2019-01-01", end: "2022-12-31"}
  # holdout (2023+) is never loaded; sessions.yaml holdout_start is enforced
defaults: {contracts: 10, dll: false, null_seeds: 100,
           null_bootstrap_paths: 1000, bootstrap_seed: 1, block: 5}
gates:
  g0_min_trades: 100
  g2_alpha: 0.05
  g3: {slippage_ticks: 2, fee_multiplier: 1.5}
  g4: {steps: [-0.20, -0.10, 0.10, 0.20], min_share_profitable: 0.70,
       max_drop_of_base_net: 0.50}
  g5_null_percentile: 95
  walk_forward: {train_years: 3, test_years: 1, step_years: 1,
                 select_by: net_profit}
family_warn_after_runs: 3
```

## 1. Registry (journal/strategy_registry.csv, append-only)

Columns: `strategy_id` (`<name>-<version>`), `family` (name), `version`,
`module` (`strategies/<module>.py`), `registered_utc`, `hypothesis`,
`markets`, `params` (JSON, must equal `strategy.params()`), `sensitivity`
(JSON: param -> `{type: int|float, min, max}`), `param_grid` (JSON or
empty).

- `python -m research.validation register --strategy example_dummy --param seed=1 --hypothesis "..." --markets nq,es --sensitivity stop_ticks,target_ticks,entry_prob,flat_prob`
- Refuses: duplicate id, or (at run time) an unregistered id, or a strategy
  whose `params()` differ from the registered ones.
- Family count = rows in `validation_runs.csv` for that family with
  period = validation, including this run. Every report prints a WARNING
  once it is above 3.

## 2. Matched random null

Built from the strategy's own validation-period trades:

- Trades per year: count per `session_date` year.
- Schedule: for each year, draw that many (session, Chicago minute) slots:
  session uniform over that year's sessions, minute drawn from the
  strategy's signal-bar minutes. Fixed by the null seed.
- At each scheduled bar (signal at bar close, like any strategy): if flat
  and before the cutoff, send buy/sell (50/50) with a (stop_ticks,
  target_ticks) PAIR sampled from the strategy's trades. Stop and target
  ticks are recovered from trades.csv as |entry - stop| / tick (target may
  be None).
- Slot missed (in a position, no bar at that minute): it carries to the
  next flat bar in the same session before the cutoff; otherwise it is
  dropped. Realised vs target trade count is reported for every run.
- Max holding time: sampled from the strategy's holding times
  (exit - entry minutes); a flat signal is sent once it is reached.
- Runs through the same engine, so one position at a time, cutoffs,
  slippage and fees are identical.
- Per null run: net $, expectancy R, profit factor, Topstep bootstrap pass
  % and expected net $ per attempt (1,000 paths, DLL off by default).
- The SAME bootstrap index paths are used for the strategy and every null
  run (same sessions), so the comparison is paired and less noisy.

p-value per metric: `(1 + k) / (1 + N)` with k = null runs >= strategy
(ties count against the strategy). See question 1.

## 3. Cost stress (G3)

Re-run the strategy with slippage 2 ticks per side and every fee x1.5.

## 4. Sensitivity (G4)

Each registered sensitivity parameter moved alone to -20, -10, +10, +20 %.
Ints rounded to the nearest valid int and clamped to min/max; floats
clamped. Variations that round back to the base value or to a duplicate are
dropped and listed. Report net and expectancy per variation, share
profitable, worst variation.

## 5. Walk-forward (G6)

Only if the strategy declares `param_grid()`. Development period only:
train 2010-2012 test 2013, ..., train 2015-2017 test 2018 (6 windows; the
first train window starts at the first session, 2010-06-07). Each grid
point is backtested once over the whole development period and sliced by
window (same as trading continuously). For each window pick the grid point
with the best train net, take its test-year trades, join all test years.
No grid: "n/a".

## 6. Gates (validation period, at `contracts`, default 10 micros)

Backtests run at 1 contract. Dollar figures are scaled to `contracts`;
pass/fail of G1-G4 and the p-values do not depend on size.

- G0 >= 100 trades, else verdict "insufficient evidence".
- G1 net > 0 and expectancy R > 0.
- G2 p(net $) < 0.05 against the matched null.
- G3 net > 0 under cost stress.
- G4 >= 70 % of variations profitable and none below 50 % of base net. If
  base net <= 0, G4 FAILs (nothing to keep).
- G5 bootstrap expected net/attempt > 0 and > null 95th percentile, and
  pass % > null 95th percentile.
- G6 joined out-of-sample net > 0, or n/a.
- Advisory: same strategy on the other market, validation period. Not a
  gate.
- Verdict: insufficient evidence if G0 fails; PASS only if G1-G5 pass and
  G6 passes or is n/a; else FAIL.

## 7. Report

`journal/validation/<strategy_id>_<market>_<period>_<date>.md` (market
added so nq and es on one day do not collide) and one row in
`journal/validation_runs.csv`: id, family, market, period, contracts,
gate results and key numbers, verdict, family run count, code commit,
dirty flag, runtime. Null, stress and sensitivity runs are NOT written to
`backtest_runs.csv` (engine runs, not strategy versions). Chat: gate table
only.

CLI: `python -m research.validation run --id dummy-2.0.0 --market nq --contracts 10`

## Tests (tests/test_validation.py)

- registry: unregistered id refused; changed params refused; duplicate
  refused; family count and warning above 3
- matched null (fixed seed): trade count per year, stop/target pairs drawn
  only from the strategy's set, time-of-day only from its minutes, holding
  times respected, one position at a time
- p-value arithmetic incl. ties and all-greater / all-smaller
- planted edge: synthetic 2019-2022 sessions (bars 09:00-11:00 CT, random
  walk, but the 10:00 bar always rises 5 ticks). A strategy buying at the
  09:59 close and exiting after 1 bar passes G1 and G2; the dummy on the
  same bars fails G2. Null N = 40 in the test for speed
- cost stress: slippage 2 ticks and fees x1.5 reach the engine
- sensitivity: -20/-10/+10/+20 values, int rounding, clamping, duplicates
  dropped
- walk-forward: window dates, no train/test overlap, never outside the
  development period; selection picks the best train net
- holdout guard: any period or data date >= 2023-01-01 refused
- gate thresholds read from config (change a threshold, verdict changes)

## Runtime estimate (one market, dummy)

Validation period is about 1.4 M bars. One backtest about 1.5 s after a
single shared `prepare`; one 1,000-path bootstrap about 0.3 s. Null 100
runs about 3 min, sensitivity (4 params x 4) about 30 s, stress and
advisory a few seconds. Expect about 4-5 min per market, under the 20 min
budget. Measured and reported after the build.

## Questions

1. p-value: `(1 + k) / (1 + N)` instead of `k / N`. Same cut-off at N = 100
   (k <= 4 passes either way), but it can never be 0. OK?
2. G4 when base net <= 0: FAIL. OK?
3. Report name includes the market. OK?
4. The backtester refactor (prepare once, run many) is the only engine
   change. OK?
5. Missed null slots carry to the next flat bar in the session, else are
   dropped, and the realised count is reported. OK?
6. Walk-forward selects by train net $. OK, or expectancy R?
7. G2 has a 5 % false-positive rate by design, so the dummy can pass it by
   chance about 1 run in 20. If that happens I will stop and report as the
   brief says, but it would not by itself prove a bug.
