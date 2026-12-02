# Brief: Step 7 validation tests and strategy journal

Written 2026-12-02 by Claude (chat). Read CLAUDE.md and Step 7 of
docs/BUILD_GUIDE.md first. Write the plan to journal/handoff/plan.md and
wait for approval. No strategy work in this step: build the exam, test it
with the dummy and synthetic data only.

## Why this design

Step 6 showed the random dummy at 10 micros passes the bootstrap Combine
5-22% of the time and loses only about $29 per attempt (10 seeds, ES
2019-2022). Topstep's published 2025 pass rate is 16.8%. So beating 16.8%,
or a slightly positive expected net, proves nothing. Every strategy is
judged against a MATCHED RANDOM baseline: random entries that copy the
strategy's trade count, timing, stops, targets and holding times. A
strategy counts only if it clearly beats that baseline.

## Periods (fixed, write them in config/validation.yaml)

- development: 2010-06-07 to 2018-12-31 (ideas, tuning)
- validation: 2019-01-01 to 2022-12-31 (gates below; no re-tuning after
  looking at these results)
- holdout: 2023+ (never loaded in this step; keep the existing guards)

## Components (research/validation.py unless the plan argues otherwise)

1. Strategy registry: journal/strategy_registry.csv, append-only.
   Before a strategy version is tested, register it: id, name, version,
   date, one-sentence hypothesis (why it should work), market(s),
   parameter values and the sensitivity ranges. Validation refuses
   unregistered versions. Count validation-period runs per strategy
   family; print a warning in every report once a family has had more
   than 3 (each extra look makes a lucky pass more likely).

2. Matched random baseline (null).
   From a strategy's backtest trades.csv, build a MatchedRandom strategy:
   same number of trades per session_date-year, entries drawn from the
   strategy's own Chicago time-of-day distribution, sides 50/50, same
   stop_ticks and target_ticks per trade (sample from the strategy's own
   list), max holding time sampled from the strategy's own holding times
   (exit by flat signal when reached). Run it through the same backtester
   for N seeds (default 100, configurable). It must respect one position
   at a time and the same cutoffs as every strategy.
   Output the null distribution of: net $, expectancy R, profit factor,
   and the Topstep sim bootstrap pass % and expected net $ per attempt
   (use 1,000 bootstrap paths per null run to keep it fast).
   p-value = share of null runs >= the strategy, per metric.

3. Cost stress: rerun with slippage 2 ticks per side and fees x1.5.

4. Sensitivity: each parameter listed in the registry moved one at a time
   to -20%, -10%, +10%, +20% (rounded to valid values). Report net and
   expectancy for each, the share that stay profitable, and the worst one.

5. Walk-forward (only if the strategy declares a parameter grid): tune on
   3 years, test on the next 1 year, slide by 1 year, development period
   only; report the joined out-of-sample results. Strategies without a
   grid skip it with "n/a".

6. Report: journal/validation/<strategy_id>_<period>_<date>.md plus a row
   in journal/validation_runs.csv. One PASS/FAIL line per gate, the
   numbers behind it, and the overall verdict.

## Gates (all on the validation period, at the chosen contract size)

- G0 sample: at least 100 trades in the validation period, else verdict
  "insufficient evidence" (not FAIL, not PASS).
- G1 after-cost edge: net > 0 AND expectancy R > 0.
- G2 beats random: p < 0.05 for net $ against the matched null.
- G3 cost stress: still net > 0 with 2-tick slippage and fees x1.5.
- G4 sensitivity: at least 70% of the variations profitable and none
  losing more than 50% of the base net.
- G5 Topstep economics: bootstrap expected net $ per attempt > 0 AND above
  the null's 95th percentile; pass % above the null's 95th percentile.
- G6 walk-forward: joined out-of-sample net > 0 (or n/a).
- Advisory (not a gate): the same strategy on the other market. Report
  it; do not fail on it.

Thresholds live in config/validation.yaml, not in code.

## Tests (synthetic data, hand-checkable)

- Registry: unregistered version refused; family run count and warning.
- Matched null copies trade count per year, stop/target sets and the
  time-of-day distribution (check with a fixed seed).
- p-value arithmetic, including ties.
- Planted edge: synthetic bars where price always rises 5 ticks in the
  minute after 10:00 CT. A strategy that buys 09:59 CT must PASS G1-G2;
  the dummy on the same bars must FAIL G2. This proves the exam can tell
  an edge from noise.
- Cost stress and sensitivity produce the expected variations.
- Walk-forward windows: correct dates, no overlap of train and test,
  never outside the development period.
- Holdout guard: any date >= 2023 refused.
- Gate thresholds read from config.

## Run when built

Register the dummy (hypothesis: "none, random baseline") and run the full
validation for nq and es at 10 micros, 2019-2022, null seeds 100. Expected
result: G1/G2/G5 FAIL (no edge). If the dummy passes G2, something is
wrong: stop and report.

Then time it: full validation for one market should finish in under
about 20 minutes. If it is slower, say so and propose a fix before
optimising anything.

## When done

Commit, do not push. Write journal/handoff/result.md: what was built,
test names, the dummy reports (gate table for nq and es), runtime, files
changed.
