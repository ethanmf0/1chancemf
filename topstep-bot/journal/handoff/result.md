# Result: Step 7 validation exam

Code commit: 675cca3. Full suite: 127 passed (24 new in tests/test_validation.py,
1 new regression test in tests/test_backtester.py).

## What was built

- `config/validation.yaml`: periods (development 2010-06-07..2018-12-31,
  validation 2019-01-01..2022-12-31, holdout never loaded), defaults, every gate
  threshold, `g2_alpha_adjust: bonferroni`.
- `research/validation.py`: registry (journal/strategy_registry.csv,
  append-only; unregistered versions and changed parameters refused), matched
  random null (`MatchedRandom`), cost stress, sensitivity, walk-forward
  (only with a parameter grid), gates G0-G6 + advisory other market, markdown
  report in journal/validation/ and a row in journal/validation_runs.csv.
- `research/backtester.py`: `run_backtest` split into `prepare` +
  `run_prepared` (no behaviour change). `strategies/base.py`: optional
  `Strategy.param_grid()` hook.
- Bars before a period start (60 calendar days) are run as indicator warm-up;
  trades there are ignored.
- G2 alpha = 0.05 / family validation runs including this one (shown raw and
  used in the report). With 100 null seeds the smallest possible p is 1/101 =
  0.0099, so from the 6th validation run of a family G2 cannot pass without
  more null seeds; the report warns.

## Change (a): refactor regression check

Dummy seed 1 on nq and es, 2010-2022, rerun after the split (not written to the
journal). trades.csv and daily.csv are byte-identical to the earlier runs
20261202-015553_dummy_nq_MNQ_s1 and 20261202-015559_dummy_es_MES_s1. nq: 3997
trades, net -10,294.34, fees 4,876.34, max DD 10,423.08. es: 3659 trades, net
-8,853.98, fees 4,463.98, max DD 10,220.63. All match the journal rows.
Test: `test_run_backtest_equals_prepare_plus_run_prepared_and_prep_is_reusable`.

## Dummy validation, 10 micros, 2019-2022, 100 null seeds (1-100)

Registered as dummy-2.0.0 (hypothesis "None: random-entry baseline, no edge
expected."). The dummy FAILS G2 on both markets, as it should. Full reports:
journal/validation/dummy-2.0.0_{nq,es}_validation_2026-12-02.md.

```
dummy-2.0.0 | nq/MNQ | 10 micros | trades 1303 | verdict FAIL
  G0 PASS 1303 trades (need >= 100)
  G1 FAIL net $-38,142, expectancy -0.146R
  G2 FAIL p(net) = 0.9406 vs alpha used 0.0500 (raw 0.05, family runs 1)
  G3 FAIL net $-63,860 at 2 ticks slippage, fees x1.5
  G4 FAIL base net $-38,142 <= 0
  G5 FAIL exp net/attempt $-83 (null p95 $-114); pass 3.4% (null p95 1.0%)
  G6 N/A  n/a: no parameter grid
```
```
dummy-2.0.0 | es/MES | 10 micros | trades 1157 | verdict FAIL
  G0 PASS 1157 trades (need >= 100)
  G1 FAIL net $-37,528, expectancy -0.065R
  G2 FAIL p(net) = 0.2376 vs alpha used 0.0250 (raw 0.05, family runs 2)
  G3 FAIL net $-67,673 at 2 ticks slippage, fees x1.5
  G4 FAIL base net $-37,528 <= 0
  G5 FAIL exp net/attempt $-61 (null p95 $-85); pass 12.4% (null p95 4.8%)
  G6 N/A  n/a: no parameter grid
```

Null realised 100% of the strategy's trade count on both markets. The es run
used alpha 0.025 (second family run, Bonferroni).

## Runtime

About 59 s (nq) and 57 s (es), including the advisory run on the other
market: well under the 20-minute budget. No optimisation needed.

## Finding: the matched null is lower-variance than the strategy (needs a decision)

The dummy beats the null's 95th percentile on Topstep pass % on both markets
(nq 3.4% vs 1.0%, es 12.4% vs 4.8%) even though it has no edge and loses money
(p(net) 0.94 and 0.24). G5 still fails because its expected net per attempt is
negative, but the pass-% comparison is biased in the strategy's favour.

Cause (diagnostic, nq validation, seed 1 vs null seeds 1-10): the null samples
its maximum holding time from the strategy's holding times, but those times
already include the strategy's stop and target exits. The null then ALSO has
its own stop and target, so it exits earlier.

| | strategy | null (mean of 10) |
|---|---:|---:|
| mean holding time (min) | 13.9 | 8.7 |
| daily P&L std ($, 1 micro) | 30.2 | 17.6 |
| trade P&L std ($, 1 micro) | 25.9 | 15.7 |

Strategy exits: stop 790, target 319, signal 178, cutoff 16.

Pass % is driven by variance, so a lower-variance null makes the strategy look
better on G5. The spec as written (sample max hold from all holding times)
causes this. Proposed fix, not applied: sample (stop, target, max hold) as one
triple from the same trade and set max hold to none for trades that exited by
stop or target, so the null reaches those exits through price like the
strategy does. Waiting for your decision before changing the null.

## Tests (tests/test_validation.py)

- test_unregistered_version_is_refused
- test_registered_parameters_and_version_must_match_the_code
- test_registration_is_append_only_and_validated
- test_registry_stores_the_declared_param_grid
- test_family_run_count_and_warning
- test_report_warns_once_family_has_more_than_three_runs
- test_g2_alpha_bonferroni_and_none
- test_p_value_arithmetic_including_ties
- test_bonferroni_tightens_g2_for_a_retested_family
- test_matched_null_copies_counts_minutes_pairs_and_holds
- test_matched_null_run_respects_one_position_and_copied_sets
- test_planted_edge_passes_g1_and_g2_and_the_dummy_fails_g2
- test_cost_stress_uses_two_tick_slippage_and_fees_times_1_5
- test_sensitivity_values_rounding_clamping_and_duplicates
- test_run_sensitivity_runs_each_variation_and_reports_the_worst
- test_gate_thresholds_come_from_config
- test_g4_fails_when_base_net_is_not_positive_or_a_variation_collapses
- test_insufficient_evidence_is_not_fail_or_pass
- test_walk_forward_windows_dates_and_no_overlap
- test_walk_forward_picks_best_train_param_and_joins_test_years_only
- test_holdout_dates_are_refused_everywhere
- test_market_must_be_registered
- test_report_and_journal_row_written_append_only
- test_advisory_other_market_is_reported_and_not_a_gate

## Files changed

- config/validation.yaml (new)
- research/validation.py (new)
- research/backtester.py (prepare / run_prepared split)
- strategies/base.py (param_grid hook)
- tests/test_validation.py (new), tests/test_backtester.py (+1 test)
- journal/strategy_registry.csv, journal/validation_runs.csv (new, append-only)
- journal/validation/dummy-2.0.0_nq_validation_2026-12-02.md, ..._es_... (new)
- journal/handoff/plan.md, review.md, archive/2026-12-02_step7_brief.md
- journal/handoff/result.md (this file)
