# Design look D1: P1 and P1b on menu v1, rounds R1-R3 (verification round, Task 5)

Run `20261205-035734_design_D1` (research/design_run.py). Design partition only (2010-06-07 to 2015-12-31); the sealed partition was not opened and R4-R6 were not run. P1 and P1b exactly as registered (config/procedures.yaml); PE v2 per the owner's Task 3 review.

## CHECKPOINT C1

| procedure | PE v2 passes | null (ii) design-screen false-pass rate | <= 5% | C1 |
|---|---|---|---|---|
| P1 | yes | 0.4% | yes | PASS |
| P1b | yes | 1.4% | yes | PASS |

Either way the work stops here: the sealed partition stays closed until the owner's freeze decision.

## Persistence

- PE v2 (drift-adjusted gross Sharpe, cells meeting rule 1, best training exit): Spearman 0.131 over 541 cell-rounds (168, 186, 187 per round). Null (ii) 90th percentile 0.101 (500 draws); share of null draws at or above the real value 0.054. Plain within-round permutation p 0.0006. Verdict: PASS.
- PE v1 as first registered (net Sharpe; reported only, it measures cost drag): Spearman 0.242, permutation p 0.0001 (n 541).

## Why both procedures stand aside (design data, diagnostic)
No combo passes eligibility rule 4 (t of mean net per trade at 1 tick) in any round, so no cell is eligible for
either procedure. Combos passing each rule on its own / jointly:

| round | rule 1 | rule 2 P1 / P1b | rule 3 | rule 4 (t >= 3 / >= 2) | rule 5 | rules 1-3 P1 / P1b | highest t among rule 1 & 3 |
|---|---|---|---|---|---|---|---|
| R1 | 2,308 | 8 / 18 | 20 | 0 / 0 | 5 | 7 / 17 | 1.63 |
| R2 | 2,525 | 11 / 30 | 30 | 0 / 0 | 5 | 9 / 23 | 1.99 |
| R3 | 2,541 | 6 / 22 | 26 | 0 / 0 | 0 | 5 / 20 | 1.17 |

Only 20-30 of ~2,500 rule-1 combos are net positive at both 1 and 2 ticks in a training window, none with t >= 2.

## Where PE v2's persistence comes from (diagnostic)
Mean drift-adjusted gross Sharpe by training-score quintile (pooled over rounds): next-year means are -0.17,
-0.14, -0.28, -0.12 for quintiles 1-4 and +0.37 for the top quintile, so the rank correlation is carried by the
top fifth. By market and trigger, ES T5 (VWAP band fade) stands out: mean training score 1.40, next-year 1.22
(every other ES trigger is negative next year). ES T5 trades very often with a small gross edge per trade; its
combos fail rules 2-4 after costs. So PE v2 finds a persistent GROSS effect that the registered eligibility rules
(correctly) do not let through. Training scores are biased upward by taking each cell's best of 14 exits.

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
| (ii) shuffle + sign flip | P1 | 0.4% | 0.8% | 0.8% | 2.97 |
| (ii) shuffle + sign flip | P1b | 1.4% | 5.8% | 5.8% | 2.60 |
| (i) shuffle | P1 | 1.6% | 11.4% | 11.4% | 2.71 |
| (i) shuffle | P1b | 5.0% | 35.8% | 35.8% | 1.52 |

## Multiple testing over the 2,744 combos (design 2010-06-07 to 2015-12-31, daily net at 1 tick)

- Effective independent trials: clustering (average linkage, cut at correlation 0.5) 256; eigenvalue (Li-Ji, cross-check) 682.0; raw 2744.
- Variance of annualised Sharpe across combos: 1.4878.
- PBO (CSCV, 16 blocks, 12,870 splits, 1408 sessions): 0.076; median logit 3.16; OOS-on-IS Sharpe slope 0.517.
- Hansen SPA (stationary bootstrap, mean block 5, flat benchmark): p 0.9770 (lower 0.6422, upper 1.0000); White RC p 1.0000; best combo nq|S2-|T6|E5 (t 2.02). The upper p printed by the run (0.9155) came from a bug in overfit.spa_test (upper used no recentring instead of Hansen's full recentring); fixed after the run and recomputed on the same matrix; the consistent and lower p and the RC p are unchanged.

Runtime 193 s.