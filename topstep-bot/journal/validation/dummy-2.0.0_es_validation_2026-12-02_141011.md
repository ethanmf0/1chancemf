# Validation: dummy-2.0.0 on es (MES), validation period

Run 2026-12-02 14:10 UTC | validator 1.0.0 | 10 contracts | 1017 sessions | null seeds 1..100 | 1000 bootstrap paths per run | DLL off

## Verdict: FAIL

**WARNING: family `dummy` has had 6 validation runs (more than 3). Every extra look makes a lucky pass more likely.**

**WARNING: alpha used (0.0083) is below the smallest p-value 100 null runs can give (0.0099): G2 cannot pass. Use more null seeds.**

| Gate | Result | Numbers |
|---|---|---|
| G0 sample | PASS | 1157 trades (need >= 100) |
| G1 after-cost edge | FAIL | net $-37,528, expectancy -0.065R |
| G2 beats random | FAIL | p(net) = 0.4554 vs alpha used 0.0083 (raw 0.05, family runs 6) |
| G3 cost stress | FAIL | net $-67,673 at 2 ticks slippage, fees x1.5 |
| G4 sensitivity | FAIL | base net $-37,528 <= 0 |
| G5 Topstep economics | FAIL | exp net/attempt $-61 (null p95 $+20); pass 12.4% (null p95 18.8%) |
| G6 walk-forward | N/A | n/a: no parameter grid |

## Strategy (validation period)

- trades 1157, net $-37,528, expectancy -0.065R, profit factor 0.83, win rate 40.7%
- Topstep bootstrap: pass 12.4%, expected net per attempt $-61
- G2 alpha: raw 0.05, used 0.0083 (bonferroni, family runs including this one: 6)

## Matched random null (100 runs; realised 91% of the target 1157 trades)

| metric | strategy | null mean | null p95 | p-value |
|---|---:|---:|---:|---:|
| net $ | -37,527.90 | -39,053.99 | -13,564.93 | 0.4554 |
| expectancy R | -0.06 | -0.07 | -0.03 | 0.3960 |
| profit factor | 0.83 | 0.83 | 0.94 | 0.4950 |
| Topstep pass % | 12.40 | 13.03 | 18.78 | 0.5248 |
| Topstep net/attempt $ | -61.21 | -31.14 | 20.30 | 0.9802 |

## Variance diagnostic (1 contract, per-run means for the null)

| | strategy | null |
|---|---:|---:|
| daily P&L std $ | 47.31 | 51.07 |
| trade P&L std $ | 44.79 | 49.83 |
| mean holding minutes | 55.1 | 68.2 |
| exit mix | cutoff 10%, signal 54%, stop 28%, target 8% | cutoff 19%, signal 34%, stop 35%, target 12% |

Daily std ratio null/strategy: 1.08 (warning outside 0.8-1.25; warning only, not a gate).

## Cost stress

- slippage 2 ticks, fees x1.5: net $-67,673, expectancy -0.117R

## Sensitivity

| parameter | change | value | net $ | expectancy R |
|---|---:|---:|---:|---:|
| entry_prob | -20% | 0.0032 | -46,383 | -0.095 |
| entry_prob | -10% | 0.0036 | -45,967 | -0.086 |
| entry_prob | +10% | 0.0044 | -38,436 | -0.059 |
| entry_prob | +20% | 0.0048 | -49,723 | -0.070 |
| flat_prob | -20% | 0.008 | -22,369 | -0.039 |
| flat_prob | -10% | 0.009 | -16,779 | -0.029 |
| flat_prob | +10% | 0.011 | -26,935 | -0.046 |
| flat_prob | +20% | 0.012 | -36,723 | -0.063 |
| stop_ticks | -20% | 32 | -25,122 | -0.053 |
| stop_ticks | -10% | 36 | -27,490 | -0.053 |
| stop_ticks | +10% | 44 | 9,121 | +0.014 |
| stop_ticks | +20% | 48 | -11,756 | -0.017 |
| target_ticks | -20% | 64 | -25,372 | -0.043 |
| target_ticks | -10% | 72 | -22,051 | -0.038 |
| target_ticks | +10% | 88 | -32,553 | -0.056 |
| target_ticks | +20% | 96 | -40,128 | -0.069 |

6% of 16 variations profitable. 

## Walk-forward

n/a: the strategy declares no parameter grid.

## Advisory: nq (MNQ), same period (not a gate)

- trades 1303, net $-38,142, expectancy -0.146R, profit factor 0.78

Runtime 66s. Holdout (2023+) not loaded.
