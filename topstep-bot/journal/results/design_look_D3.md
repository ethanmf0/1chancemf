# Design look D3 (clean): P1 and P1b on ZN menu v2, rounds R1-R3

ZN had not been looked at before this run (its Stage 1 setup scan, design data, set the E1 horizons). 6E is parked (check C). Not pooled with D2. Universe: 1,764 ZN combos.

Run `20261205-192441_design_D3` (research/design_run.py). Design partition only (2010-06-07 to 2015-12-31); the sealed partition was not opened and R4-R6 were not run. P1 and P1b exactly as registered (config/procedures.yaml); PE v2 per the owner's Task 3 review. The cost bar of rule 2 for ZN is the same multiple of ZN's own round trip (P1 4.4, P1b 3.3 ticks; config/combos_v2.yaml).

## CHECKPOINT C1

| procedure | PE v2 passes | null (ii) design-screen false-pass rate | <= 5% | C1 |
|---|---|---|---|---|
| P1 | yes | 0.0% | yes | PASS |
| P1b | yes | 0.0% | yes | PASS |

Practical gate (limit round): at least one round with a non-zero selection.

| procedure | C1 | rounds with a selection | gate | C1 and gate |
|---|---|---|---|---|
| P1 | PASS | 0 of 3 | no | FAIL |
| P1b | PASS | 0 of 3 | no | FAIL |

Either way the work stops here: the sealed partition stays closed until the owner's freeze decision.

## Persistence

- PE v2 (drift-adjusted gross Sharpe, cells meeting rule 1, best training exit): Spearman 0.200 over 297 cell-rounds (99, 101, 97 per round). Null (ii) 90th percentile 0.094 (500 draws); share of null draws at or above the real value 0.006. Plain within-round permutation p 0.0003. Verdict: PASS.
- PE v1 as first registered (net Sharpe; reported only, it measures cost drag): Spearman 0.347, permutation p 0.0001 (n 297).

## Rounds

### P1

| round | eligible combos | eligible cells | stand aside | selected cells (training Sharpe, t) | trades | net 1 tick | net 2 ticks |
|---|---|---|---|---|---|---|---|
| R1 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |
| R2 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |
| R3 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |

Combined out-of-sample stream 2013-2015: 0 trades, net $0.00 at 1 tick, $0.00 at 2 ticks per side; annualised Sharpe n/a over 756 sessions. By year: 2013 $0.00 / $0.00, 2014 $0.00 / $0.00, 2015 $0.00 / $0.00.
Deflated Sharpe probability: n/a (no variance).

### P1b

| round | eligible combos | eligible cells | stand aside | selected cells (training Sharpe, t) | trades | net 1 tick | net 2 ticks |
|---|---|---|---|---|---|---|---|
| R1 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |
| R2 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |
| R3 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |

Combined out-of-sample stream 2013-2015: 0 trades, net $0.00 at 1 tick, $0.00 at 2 ticks per side; annualised Sharpe n/a over 756 sessions. By year: 2013 $0.00 / $0.00, 2014 $0.00 / $0.00, 2015 $0.00 / $0.00.
Deflated Sharpe probability: n/a (no variance).

## Procedure-level nulls (500 shuffles each)

| null | procedure | screen v2 (OOS and PE v2 > null q90) | screen v1 (OOS and PE v1 p < 0.10) | OOS > 0 at 1 and 2 ticks | mean stand-aside rounds |
|---|---|---|---|---|---|
| (ii) shuffle + sign flip | P1 | 0.0% | 0.0% | 0.0% | 3.00 |
| (ii) shuffle + sign flip | P1b | 0.0% | 0.6% | 0.6% | 2.97 |
| (i) shuffle | P1 | 0.0% | 0.2% | 0.2% | 2.99 |
| (i) shuffle | P1b | 0.6% | 1.6% | 1.6% | 2.91 |

## Multiple testing over the 1,764 combos (design 2010-06-07 to 2015-12-31, daily net at 1 tick)

- Effective independent trials: clustering (average linkage, cut at correlation 0.5) 194; eigenvalue (Li-Ji, cross-check) 489.0; raw 1764.
- Variance of annualised Sharpe across combos: 3.6228.
- PBO (CSCV, 16 blocks, 12,870 splits, 1408 sessions): 0.065; median logit 1.46; OOS-on-IS Sharpe slope -0.668.
- Hansen SPA (stationary bootstrap, mean block 5, flat benchmark): p 1.0000 (lower 0.9180, upper 1.0000); White RC p 1.0000; best combo zn|S6|T4|E6_60.

Runtime 128 s.

## Eligibility rules, combos passing (training windows)

| round | rule 1 | rule 2 P1 / P1b | rule 3 | rule 4 P1 / P1b | rule 5 | rules 1-3 P1 / P1b | rules 1-5 P1 / P1b | highest t among rules 1 and 3 |
|---|---|---|---|---|---|---|---|---|
| R1 | 1,336 | 0 / 6 | 1 | 0 / 0 | 0 | 0 / 0 | 0 / 0 | n/a |
| R2 | 1,335 | 0 / 2 | 1 | 0 / 0 | 0 | 0 / 0 | 0 / 0 | n/a |
| R3 | 1,280 | 1 / 3 | 1 | 0 / 0 | 0 | 0 / 0 | 0 / 0 | n/a |

## Per trigger: gross against net (all combos, design 2010-06-07 to 2015-12-31)

T2L / T5L are resting limit orders, T2 / T5 market entries. The pairs also differ in which trades they take, so the difference is not the entry cost alone. Ticks per trade in the market's tradable ticks.

| market | trigger | combos | trades | gross ticks | cost ticks (1 tick slip) | net ticks (1) | net ticks (2) | net $ (1) | combos net > 0 (1 / 2) |
|---|---|---|---|---|---|---|---|---|---|
| zn | T1 | 196 | 108,837 | -0.361 | 2.05 | -2.410 | -4.291 | $-4,098,372 | 3 / 0 |
| zn | T2 | 196 | 136,136 | -0.464 | 2.05 | -2.512 | -4.392 | $-5,342,661 | 0 / 0 |
| zn | T3 | 196 | 54,703 | -0.228 | 2.07 | -2.293 | -4.190 | $-1,959,587 | 0 / 0 |
| zn | T4 | 196 | 241,346 | -0.243 | 2.04 | -2.279 | -4.146 | $-8,592,545 | 3 / 0 |
| zn | T5 | 196 | 272,940 | -0.419 | 2.06 | -2.481 | -4.375 | $-10,581,056 | 0 / 0 |
| zn | T6 | 196 | 51,072 | -0.069 | 2.04 | -2.110 | -3.983 | $-1,683,481 | 0 / 0 |
| zn | T7 | 196 | 21,006 | -0.518 | 2.04 | -2.555 | -4.424 | $-838,473 | 0 / 0 |
| zn | T2L | 196 | 157,467 | -0.922 | 1.03 | -1.954 | -2.819 | $-4,807,954 | 0 / 0 |
| zn | T5L | 196 | 90,134 | -1.178 | 1.03 | -2.206 | -3.067 | $-3,106,964 | 0 / 0 |

## Worst single day of selected T5 / T5L combos (net at 1 tick, 1 contract)

No T5 or T5L cell was selected by either procedure in any round.

## What carries the PE v2 pass (diagnostic, computed after the run; not part of C1)
Same scores and pool as PE v2, split afterwards. Drift-adjusted gross Sharpe, mean over pooled cell-rounds.
- By training-score quintile, next-year means: -0.87, -0.36, 0.00, -0.19, -0.11 (quintile 5 = top). The cells
  that persist are the BAD ones; the top quintile is not positive the next year.
- T2L and T5L are persistently the worst triggers (training -0.33 / -0.57, next year -0.73 / -1.27).
- Without the T2L / T5L cells the Spearman falls from 0.200 to 0.044 (225 cell-rounds). Within market x trigger
  and round (demeaned) it is 0.040. The null (ii) threshold was not recomputed for these reduced pools, so they
  have no pass or fail verdict.
- The one trigger with a positive next-year mean is T5 (training 0.29, next year 0.54); over all combos and the
  whole design period its gross is still -0.419 ticks per trade.
