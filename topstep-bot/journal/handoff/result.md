# Result: handoff review.md tasks 1-4

Code commit for the runs below: cdcd479 (clean, code_dirty = False).
Full test suite: 70 passed.

## Task 1: multi-seed sanity check (seeds 1-20, 2010-2022)

`python -m research.sanity_random`. Engine unchanged for this check. The 80
runs are not in journal/backtest_runs.csv.

Pre-cost P&L per trade = gross_pnl + slippage_cost, in $ of the traded micro
(MNQ, MES), pooled over all trades of all 20 seeds. z (by seed) uses the
spread of the 20 per-seed means; the seeds share one price history, so it is
the more honest of the two.

| market | config | trades | mean $/trade | SE | z (pooled) | z (by seed) |
|---|---|---:|---:|---:|---:|---:|
| nq (MNQ) | A | 79,447 | -0.120 | 0.075 | -1.61 | -1.24 |
| nq (MNQ) | B | 70,278 | -0.109 | 0.273 | -0.40 | -0.46 |
| es (MES) | A | 72,907 | -0.155 | 0.122 | -1.27 | -1.07 |
| es (MES) | B | 70,435 | +0.019 | 0.185 | +0.10 | +0.07 |

A = current dummy parameters (stop 40, target 80 ticks). B = stop 4000 ticks,
no target (exits by flat signal or cutoff only).

**Pass condition (B, |z| < 2 on both markets): PASS.** No engine bias found.
Config A is also near zero on both markets (|z| < 1.7). The ES seed-1 result
in the review (+$1.25/trade, z +2.26) was noise from that one seed: the 20-seed
mean is -$0.155.

Exit reasons, all seeds:
- nq A: stop 31150, signal 31034, target 11350, cutoff 5904, cutoff_lastclose 9
- nq B: signal 56440, cutoff 13833, cutoff_lastclose 5
- es A: signal 49076, stop 10600, cutoff 10525, target 2698, cutoff_lastclose 7, stop_gap 1
- es B: signal 56789, cutoff 13640, cutoff_lastclose 6

## Task 2: min_intraday_pnl on stopped bars

Fixed in research/backtester.py (step 3 of run_backtest): when the stop fills
in the bar, the worst point of the bar is the stop fill price (with slippage,
or the gapped open), not the bar low/high. Behaviour is unchanged when the
stop does not trigger (target bars still use the extreme).

Tests (tests/test_backtester.py):
- `test_min_intraday_pnl_uses_stop_fill_not_bar_extreme_when_stopped` (long,
  low far below the stop; equals the realised stop loss incl. both fees)
- `test_min_intraday_pnl_uses_stop_fill_not_bar_extreme_when_stopped_short`
- `test_min_intraday_pnl_still_uses_bar_extreme_when_not_stopped`

Note: min_intraday_pnl on a stopped bar equals the realised trade net P&L, so
it includes the exit fee as well as the entry fee. Only the worst-day figure
for NQ seed 1 changed (worst intraday -122.75 -> -110.00).

## Task 3: clean provenance

Re-ran the dummy, seed 1, 2010-2022, after committing tasks 1-2. Old
code_dirty = True rows left in place. New rows are code_dirty = False.

NQ (MNQ):
```
20261202-012221_dummy_nq_MNQ_s1 | 2010-06-07..2022-12-30 | 3209 sessions (24 excluded)
trades 3997 | win rate 35.6% | profit factor 0.72
net $-11,413.50 | gross $-5,418.00 | fees $5,995.50 | slippage $3,716.50
expectancy $-2.86 / -0.14R | avg win $21.08 | avg loss $-16.37
max drawdown $11,540.00 | worst day $-110.00 | worst intraday $-110.00
fees VERIFY placeholders ($0.75/side MNQ) | ignored 0 | cancelled 6 | runtime 4.0s
```
ES (MES):
```
20261202-012226_dummy_es_MES_s1 | 2010-06-07..2022-12-30 | 3209 sessions (24 excluded)
trades 3659 | win rate 37.9% | profit factor 0.79
net $-9,878.50 | gross $-4,390.00 | fees $5,488.50 | slippage $8,960.00
expectancy $-2.70 / -0.05R | avg win $27.59 | avg loss $-21.15
max drawdown $11,194.75 | worst day $-163.50 | worst intraday $-181.50
fees VERIFY placeholders ($0.75/side MES) | ignored 0 | cancelled 6 | runtime 4.1s
```
Trades and P&L are identical to the earlier runs; only the NQ worst-intraday
figure moved (task 2).

## Task 4: handoff rule

Added to CLAUDE.md under "How to work".

## Files changed

- research/backtester.py (task 2 fix)
- research/sanity_random.py (new, task 1)
- tests/test_backtester.py (3 new tests, task 2)
- CLAUDE.md (handoff rule, task 4)
- journal/backtest_runs.csv (2 new rows, task 3)
- journal/handoff/result.md (this file)
