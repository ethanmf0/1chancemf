# Design look D2 (POST-LOOK): P1 and P1b on ES/NQ menu v1 + v2, rounds R1-R3

**POST-LOOK.** The limit fade triggers T2L / T5L came from looking at design look D1 (ES T5), on the same ES/NQ design data. This is weaker evidence than a first look and is not pooled with D3. Universe: the 2,744 stored menu v1 combos plus the 784 new T2L / T5L combos.

Run `20261205-192022_design_D2` (research/design_run.py). Design partition only (2010-06-07 to 2015-12-31); the sealed partition was not opened and R4-R6 were not run. P1 and P1b exactly as registered (config/procedures.yaml); PE v2 per the owner's Task 3 review.

## CHECKPOINT C1

| procedure | PE v2 passes | null (ii) design-screen false-pass rate | <= 5% | C1 |
|---|---|---|---|---|
| P1 | no | 0.4% | yes | FAIL |
| P1b | no | 1.8% | yes | FAIL |

Practical gate (limit round): at least one round with a non-zero selection.

| procedure | C1 | rounds with a selection | gate | C1 and gate |
|---|---|---|---|---|
| P1 | FAIL | 0 of 3 | no | FAIL |
| P1b | FAIL | 0 of 3 | no | FAIL |

Either way the work stops here: the sealed partition stays closed until the owner's freeze decision.

## Persistence

- PE v2 (drift-adjusted gross Sharpe, cells meeting rule 1, best training exit): Spearman 0.095 over 693 cell-rounds (216, 238, 239 per round). Null (ii) 90th percentile 0.100 (500 draws); share of null draws at or above the real value 0.114. Plain within-round permutation p 0.0057. Verdict: FAIL.
- PE v1 as first registered (net Sharpe; reported only, it measures cost drag): Spearman 0.223, permutation p 0.0001 (n 693).

## Rounds

### P1

| round | eligible combos | eligible cells | stand aside | selected cells (training Sharpe, t) | trades | net 1 tick | net 2 ticks |
|---|---|---|---|---|---|---|---|
| R1 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |
| R2 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |
| R3 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |

Combined out-of-sample stream 2013-2015: 0 trades, net $0.00 at 1 tick, $0.00 at 2 ticks per side; annualised Sharpe n/a over 757 sessions. By year: 2013 $0.00 / $0.00, 2014 $0.00 / $0.00, 2015 $0.00 / $0.00.
Deflated Sharpe probability: n/a (no variance).

### P1b

| round | eligible combos | eligible cells | stand aside | selected cells (training Sharpe, t) | trades | net 1 tick | net 2 ticks |
|---|---|---|---|---|---|---|---|
| R1 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |
| R2 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |
| R3 | 0 | 0 | yes | none | 0 | $0.00 | $0.00 |

Combined out-of-sample stream 2013-2015: 0 trades, net $0.00 at 1 tick, $0.00 at 2 ticks per side; annualised Sharpe n/a over 757 sessions. By year: 2013 $0.00 / $0.00, 2014 $0.00 / $0.00, 2015 $0.00 / $0.00.
Deflated Sharpe probability: n/a (no variance).

## Procedure-level nulls (500 shuffles each)

| null | procedure | screen v2 (OOS and PE v2 > null q90) | screen v1 (OOS and PE v1 p < 0.10) | OOS > 0 at 1 and 2 ticks | mean stand-aside rounds |
|---|---|---|---|---|---|
| (ii) shuffle + sign flip | P1 | 0.4% | 1.4% | 1.4% | 2.95 |
| (ii) shuffle + sign flip | P1b | 1.8% | 8.8% | 8.8% | 2.35 |
| (i) shuffle | P1 | 1.4% | 11.6% | 11.6% | 2.70 |
| (i) shuffle | P1b | 4.6% | 35.0% | 35.0% | 1.48 |

## Multiple testing over the 3,528 combos (design 2010-06-07 to 2015-12-31, daily net at 1 tick)

- Effective independent trials: clustering (average linkage, cut at correlation 0.5) 333; eigenvalue (Li-Ji, cross-check) 812.0; raw 3528.
- Variance of annualised Sharpe across combos: 1.6214.
- PBO (CSCV, 16 blocks, 12,870 splits, 1408 sessions): 0.092; median logit 3.00; OOS-on-IS Sharpe slope 0.542.
- Hansen SPA (stationary bootstrap, mean block 5, flat benchmark): p 0.9965 (lower 0.6977, upper 1.0000); White RC p 1.0000; best combo nq|S2-|T6|E5.

Runtime 256 s.

## Eligibility rules, combos passing (training windows)

| round | rule 1 | rule 2 P1 / P1b | rule 3 | rule 4 P1 / P1b | rule 5 | rules 1-3 P1 / P1b | rules 1-5 P1 / P1b | highest t among rules 1 and 3 |
|---|---|---|---|---|---|---|---|---|
| R1 | 2,980 | 9 / 21 | 27 | 0 / 0 | 5 | 8 / 19 | 0 / 0 | 1.63 |
| R2 | 3,253 | 12 / 31 | 36 | 0 / 0 | 6 | 9 / 23 | 0 / 0 | 1.99 |
| R3 | 3,269 | 6 / 24 | 37 | 0 / 0 | 2 | 5 / 21 | 0 / 0 | 1.17 |

## Per trigger: gross against net (all combos, design 2010-06-07 to 2015-12-31)

T2L / T5L are resting limit orders, T2 / T5 market entries. The pairs also differ in which trades they take, so the difference is not the entry cost alone. Ticks per trade in the market's tradable ticks.

| market | trigger | combos | trades | gross ticks | cost ticks (1 tick slip) | net ticks (1) | net ticks (2) | net $ (1) | combos net > 0 (1 / 2) |
|---|---|---|---|---|---|---|---|---|---|
| es | T1 | 196 | 163,995 | -0.460 | 2.81 | -3.270 | -5.105 | $-670,386 | 0 / 0 |
| es | T2 | 196 | 189,725 | -0.619 | 2.81 | -3.433 | -5.270 | $-814,058 | 0 / 0 |
| es | T3 | 196 | 58,332 | -0.697 | 2.84 | -3.538 | -5.402 | $-257,945 | 0 / 0 |
| es | T4 | 196 | 211,191 | -0.297 | 2.80 | -3.099 | -4.926 | $-818,168 | 0 / 0 |
| es | T5 | 196 | 217,968 | 0.183 | 2.83 | -2.646 | -4.498 | $-720,857 | 6 / 0 |
| es | T6 | 196 | 49,668 | -0.721 | 2.82 | -3.540 | -5.383 | $-219,766 | 1 / 0 |
| es | T7 | 196 | 88,526 | -0.089 | 2.81 | -2.903 | -4.741 | $-321,205 | 11 / 1 |
| nq | T1 | 196 | 192,151 | -0.132 | 4.26 | -4.391 | -6.209 | $-421,833 | 5 / 0 |
| nq | T2 | 196 | 199,861 | -0.442 | 4.26 | -4.704 | -6.526 | $-470,065 | 0 / 0 |
| nq | T3 | 196 | 66,850 | -0.351 | 4.28 | -4.634 | -6.478 | $-154,903 | 9 / 0 |
| nq | T4 | 196 | 202,955 | -0.037 | 4.26 | -4.297 | -6.118 | $-436,060 | 11 / 6 |
| nq | T5 | 196 | 216,127 | 0.118 | 4.30 | -4.180 | -6.037 | $-451,653 | 8 / 6 |
| nq | T6 | 196 | 86,759 | -0.210 | 4.27 | -4.484 | -6.319 | $-194,531 | 26 / 15 |
| nq | T7 | 196 | 139,806 | -0.379 | 4.27 | -4.648 | -6.477 | $-324,884 | 6 / 2 |
| es | T2L | 196 | 187,648 | -0.876 | 1.80 | -2.679 | -3.506 | $-628,294 | 0 / 0 |
| es | T5L | 196 | 95,640 | -0.921 | 1.80 | -2.726 | -3.555 | $-325,900 | 1 / 0 |
| nq | T2L | 196 | 197,834 | -1.158 | 3.26 | -4.423 | -5.248 | $-437,513 | 4 / 1 |
| nq | T5L | 196 | 95,743 | -2.062 | 3.28 | -5.339 | -6.176 | $-255,585 | 2 / 1 |

## Worst single day of selected T5 / T5L combos (net at 1 tick, 1 contract)

No T5 or T5L cell was selected by either procedure in any round.

## Where PE v2 stands (diagnostic, computed after the run; not part of C1)
Same scores and pool as PE v2, split afterwards. Drift-adjusted gross Sharpe, mean over pooled cell-rounds.
- By training-score quintile, next-year means: -0.11, -0.21, -0.12, -0.15 (quintiles 1-4), +0.16 (top).
- Without the T2L / T5L cells the Spearman is 0.131 over 541 cell-rounds (the D1 value and pool); with them it
  is 0.095. The limit cells score near zero or below in training and in the next year (T2L ES -0.14, NQ -0.35,
  T5L ES -0.06, NQ -0.05 next year). ES T5 is unchanged from D1 (training 1.40, next year 1.22).
