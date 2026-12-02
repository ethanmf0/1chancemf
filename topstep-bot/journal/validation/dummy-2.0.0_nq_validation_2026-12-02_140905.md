# Validation: dummy-2.0.0 on nq (MNQ), validation period

Run 2026-12-02 14:09 UTC | validator 1.0.0 | 10 contracts | 1017 sessions | null seeds 1..100 | 1000 bootstrap paths per run | DLL off

## Verdict: FAIL

**WARNING: family `dummy` has had 5 validation runs (more than 3). Every extra look makes a lucky pass more likely.**

| Gate | Result | Numbers |
|---|---|---|
| G0 sample | PASS | 1303 trades (need >= 100) |
| G1 after-cost edge | FAIL | net $-38,142, expectancy -0.146R |
| G2 beats random | FAIL | p(net) = 0.7723 vs alpha used 0.0100 (raw 0.05, family runs 5) |
| G3 cost stress | FAIL | net $-63,860 at 2 ticks slippage, fees x1.5 |
| G4 sensitivity | FAIL | base net $-38,142 <= 0 |
| G5 Topstep economics | FAIL | exp net/attempt $-83 (null p95 $-67); pass 3.4% (null p95 10.2%) |
| G6 walk-forward | N/A | n/a: no parameter grid |

## Strategy (validation period)

- trades 1303, net $-38,142, expectancy -0.146R, profit factor 0.78, win rate 33.6%
- Topstep bootstrap: pass 3.4%, expected net per attempt $-83
- G2 alpha: raw 0.05, used 0.0100 (bonferroni, family runs including this one: 5)

## Matched random null (100 runs; realised 98% of the target 1303 trades)

| metric | strategy | null mean | null p95 | p-value |
|---|---:|---:|---:|---:|
| net $ | -38,141.60 | -30,548.35 | -15,405.04 | 0.7723 |
| expectancy R | -0.15 | -0.12 | -0.06 | 0.7525 |
| profit factor | 0.78 | 0.83 | 0.91 | 0.8515 |
| Topstep pass % | 3.40 | 5.96 | 10.24 | 0.7921 |
| Topstep net/attempt $ | -83.38 | -84.04 | -67.40 | 0.4059 |

## Variance diagnostic (1 contract, per-run means for the null)

| | strategy | null |
|---|---:|---:|
| daily P&L std $ | 30.18 | 30.68 |
| trade P&L std $ | 25.92 | 27.27 |
| mean holding minutes | 13.9 | 17.2 |
| exit mix | cutoff 1%, signal 14%, stop 61%, target 24% | cutoff 3%, signal 4%, stop 64%, target 29% |

Daily std ratio null/strategy: 1.02 (warning outside 0.8-1.25; warning only, not a gate).

## Cost stress

- slippage 2 ticks, fees x1.5: net $-63,860, expectancy -0.245R

## Sensitivity

| parameter | change | value | net $ | expectancy R |
|---|---:|---:|---:|---:|
| entry_prob | -20% | 0.0032 | -30,472 | -0.138 |
| entry_prob | -10% | 0.0036 | -27,758 | -0.113 |
| entry_prob | +10% | 0.0044 | -44,636 | -0.154 |
| entry_prob | +20% | 0.0048 | -33,954 | -0.107 |
| flat_prob | -20% | 0.008 | -30,372 | -0.117 |
| flat_prob | -10% | 0.009 | -33,242 | -0.128 |
| flat_prob | +10% | 0.011 | -36,152 | -0.139 |
| flat_prob | +20% | 0.012 | -35,747 | -0.137 |
| stop_ticks | -20% | 32 | -33,313 | -0.157 |
| stop_ticks | -10% | 36 | -43,239 | -0.182 |
| stop_ticks | +10% | 44 | -42,534 | -0.148 |
| stop_ticks | +20% | 48 | -24,948 | -0.080 |
| target_ticks | -20% | 64 | -26,411 | -0.100 |
| target_ticks | -10% | 72 | -35,521 | -0.136 |
| target_ticks | +10% | 88 | -33,517 | -0.129 |
| target_ticks | +20% | 96 | -34,789 | -0.134 |

0% of 16 variations profitable. 

## Walk-forward

n/a: the strategy declares no parameter grid.

## Advisory: es (MES), same period (not a gate)

- trades 1157, net $-37,528, expectancy -0.065R, profit factor 0.83

Runtime 65s. Holdout (2023+) not loaded.
