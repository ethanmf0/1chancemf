# Brief: extra validation gates, round 1 (G7 delay, G8 concentration, G9 bootstrap CI, regime report)

From: Build chat, 2026-12-03. Owner (Ethan) approved adding these to the exam now, BEFORE any real strategy has been examined (only dummy-2.0.0 has validation runs), so the exam is fixed in advance.
Usual round: plan to journal/handoff/plan.md and wait for approval, build, test, write journal/handoff/result.md, commit.

## Scope
research/validation.py and config/validation.yaml only, plus tests. No backtester, simulator, live or strategy changes (a strategy WRAPPER for the delay test is fine, inside research/).
Thresholds go in config/validation.yaml, not code. All new gates run on the validation period (2019-2022) with the same contracts, costs and data as the existing gates.

## New gates
- G7 delay: re-run the strategy with every signal (entries and flats) emitted one bar later than the strategy asked. Implement as a wrapper Strategy (e.g. DelayedSignals(inner, bars=1)) that queues the inner strategy's signals; stop/target ticks unchanged (they are measured from the actual fill). Pass: net > 0 at the normal costs (1 tick/side). Report net, trades and expectancy R beside the base run.
- G8 concentration: pass only if BOTH (a) net after removing the best 5% of trades (by net $, rounded up to whole trades) > 0 and (b) net excluding the single best calendar year > 0. Report both numbers and the best year.
- G9 bootstrap confidence interval: stationary/block bootstrap of DAILY net P&L (reuse the existing block bootstrap settings: block 5, seed from config), 10,000 resamples of the mean daily net. Pass: the lower bound of the two-sided 90% interval (i.e. 5th percentile) > 0. Report mean daily net and the interval.
- Regime breakdown (report only, NOT a gate): net, trades and expectancy R per calendar year, and per volatility tercile, where a day's volatility = the market's own realised volatility over the previous 20 sessions (adjusted 15:00 CT close to close, known before the day starts; no look-ahead). Terciles are computed over the validation period's days.

## Config (config/validation.yaml)
Add under gates, with comments:
  g7_delay_bars: 1
  g8: {drop_best_trades_share: 0.05}
  g9: {resamples: 10000, ci: 0.90}
  regime: {vol_lookback_sessions: 20, buckets: 3}

## Verdict and records
- Overall PASS now needs G0-G9 all PASS (G6 stays N/A for non-grid strategies as now).
- journal/validation_runs.csv: add columns G7, G8, G9 plus the key numbers (delay_net, net_wo_best5pct, net_wo_best_year, best_year, ci_low, ci_high). Use the existing header migration; old rows get blank values for the new columns, and their recorded verdict is NOT recomputed (they stay as they were).
- The markdown report gets a section per new gate and the regime table.
- validator_version bump (e.g. 1.1.0) so old and new runs are distinguishable.
- Re-run the exam for dummy-2.0.0 on nq and es ONLY if the plan says it is needed to prove the new gates on real data. If you do, say so; those runs count as family looks for "dummy" (that family is a control, so this is acceptable).

## Tests (synthetic, hand-checkable)
- DelayedSignals: a signal at bar k fills at the open of bar k+2 instead of k+1; flats delayed too; stop/target unchanged; no signal lost or duplicated at session end (a signal queued at the last bar before cutoff is dropped, and counted).
- G8 on a hand-made trade list: best-5% rounding, best year removal, pass and fail cases.
- G9: a series with clearly positive mean passes, a zero-mean noisy series fails; same seed gives the same interval.
- Regime: volatility uses only past closes (changing future bars does not change a day's bucket); tercile cut points correct.
- Verdict: one failing new gate makes the overall verdict FAIL.
- validation_runs.csv migration keeps old rows unchanged.
- All existing tests still pass (never weaken a test).

## Later round (do NOT build now, just list in result.md as next)
Shuffled-data test, +-1 tick price noise test, deflated Sharpe / idea count, probability of backtest overfitting for grids.

---

# Plan review (Build chat, 2026-12-03): APPROVED, build it

Solid plan. Answers:
1. Real-data proof: one --no-write exam of dummy-2.0.0 on nq, as you recommend. No new CSV rows. Paste its new-gate section (G7, G8, G9, regime tables) and runtime into result.md.
2. G7: the inner strategy sees the real, lagging position. Keep it (that is what a late bot does).
3. G9: the existing fixed-block bootstrap is fine. Write "moving-block bootstrap, block 5" in the yaml comment and the report so nobody thinks it is stationary.

Also approved: the two existing-test fixture changes as described (they keep each test's meaning).
In result.md also list the round-2 items as next (shuffled data, +-1 tick noise, deflated Sharpe / idea count, PBO).
