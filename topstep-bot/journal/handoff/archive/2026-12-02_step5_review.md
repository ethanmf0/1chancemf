# Review: Step 5 backtester (commits b73b347, 17b48cc)

Reviewed 2026-12-02 by Claude (chat), against docs/BUILD_GUIDE.md Step 5.

## Verdict

Approved with three changes below. The engine follows every Step 5 rule,
the code matches the approved plan, and all 38 backtester/strategy tests
pass on an independent run. The look-ahead test includes a cheating
strategy that it catches. Full-history runs take 7-8 seconds.

## What I checked

- Read research/backtester.py, strategies/base.py, strategies/example_dummy.py,
  config/contracts.yaml and the test list.
- Re-ran tests/test_backtester.py and tests/test_strategies.py: 38 passed.
- Analysed both dummy trades.csv files (seed 1):
  - NQ/MNQ: pre-cost mean -$0.43/trade, z = -1.29. Consistent with zero.
  - ES/MES: pre-cost mean +$1.25/trade, z = +2.26. Longs and shorts both
    positive; most of it comes from 2020 and 2022.
  Costs match expectations: slippage is 2 ticks per round trip on both.

The ES result is not proof of a bug. A random entry with a stop and a
wider target can earn a little before costs in trending, volatile years.
But one seed cannot tell that apart from a subtle engine bias, so task 1
settles it before any real strategy is tested.

## Tasks (do in order)

### 1. Multi-seed sanity check (blocking before Step 6)

Add research/sanity_random.py (do not change the engine for this). For
each market (es, nq), run the dummy strategy with seeds 1-20 in two
configurations:

  A. Current dummy parameters.
  B. Time exits only: stop_ticks large enough that it never triggers in
     practice (e.g. 4000), no target, exits only by flat signal or cutoff.

For each (market, config) report: mean pre-cost P&L per trade
(gross_pnl + slippage_cost) averaged over all trades of all 20 seeds,
its standard error, and z-score. Write the table to
journal/handoff/result.md.

Pass condition: configuration B has |z| < 2 on both markets. With no
stop/target asymmetry, a random strategy must earn zero before costs.
If B fails, there is an engine bias: stop and report, do not fix
silently. Configuration A may legitimately differ from zero; just report it.

Do not write these 80 runs to journal/backtest_runs.csv (they are
engine checks, not strategy tests). One summary row in the journal note
is enough.

### 2. min_intraday_pnl overstates losses on stopped bars

In run_backtest step 3, `cand` uses the bar's low (long) or high (short)
even when the stop fills inside that bar. The position was closed at the
stop, so the unrealised loss never went past the stop fill price. This
makes min_intraday_pnl too negative, which will cause false daily loss
limit breaches in the Step 6 Topstep simulator.

Fix: when the stop triggers on this bar, use the stop fill price
(including slippage, or the gapped open) instead of the bar extreme for
`cand`. Keep the current behaviour when the stop does not trigger. Add a
test: long, stop hit, bar low far below the stop; min_intraday_pnl must
equal the realised stop loss (plus entry fee), not the loss at the low.

### 3. Clean provenance

The two journal rows have code_dirty = True (run before 17b48cc was
committed). After tasks 1-2 are committed, re-run the dummy on nq and es,
seed 1, so the journal has clean rows. Leave the old rows in place (the
journal is append-only).

### 4. Add the handoff rule to CLAUDE.md

Under "How to work", add:

- After each task, write a short summary to journal/handoff/result.md,
  then commit. If journal/handoff/review.md exists, read it before
  starting work.

## When done

Commit, do not push. Write journal/handoff/result.md with: the task 1
table, the task 2 test name, the two new seed-1 summaries, and the files
changed.
