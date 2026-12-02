# Result: matched null fix and re-run

Code commits: 8404f44 (review's fix), 717a943 (second bug found while checking).
Full suite: 134 passed (31 in tests/test_validation.py).

## What changed

1. **Review's fix** (8404f44): the null samples (stop_ticks, target_ticks,
   max hold) as ONE record from one strategy trade. Only trades that exited by
   a flat signal carry a max hold (their holding minutes); stop, stop_gap,
   target, cutoff and cutoff_lastclose exits carry none. Variance diagnostic
   added to every report and journal row (daily and trade P&L std, mean
   holding minutes, exit mix, null/strategy daily std ratio; WARNING outside
   the 0.80-1.25 band from config/validation.yaml, direction stated, never a
   gate). The journal header gained 6 columns; the file is migrated once,
   old rows keep their values.
2. **Second bug, found by me while checking the diagnostics** (717a943): the
   null scheduled entries by Chicago minute of day, but a session runs
   17:00 CT -> 16:00 CT, so minutes wrap at midnight. An 08:30 slot (510)
   compared as "510 <= 1020" and fired at the 17:00 session open. Null entries
   were ~85% in the evening (hours 17-23) instead of 08:30-14:30. This affected
   both the original null and the review's fix. Now slots are compared in
   session order (minutes since 17:00). The two validation runs made after
   the review's fix alone (family runs 3 and 4) used the buggy schedule;
   their holding-time numbers below are inflated by thin evening trades.
   Runs 1-2 (original null) also had it.
   Not tuning: the schedule was simply wrong against the spec ("entries drawn
   from the strategy's own Chicago time-of-day distribution").

## Final dummy gate tables (run 5 and 6, code 717a943), 10 micros, 2019-2022, null seeds 1-100

nq / MNQ, 1,303 trades, null realised 98%:
```
G0 PASS 1303 trades (need >= 100)
G1 FAIL net $-38,142, expectancy -0.146R
G2 FAIL p(net) = 0.7723 vs alpha used 0.0100 (raw 0.05, family runs 5)
G3 FAIL net $-63,860 at 2 ticks slippage, fees x1.5
G4 FAIL base net $-38,142 <= 0
G5 FAIL exp net/attempt $-83 (null p95 $-67); pass 3.4% (null p95 10.2%)
G6 N/A  n/a: no parameter grid          verdict FAIL, runtime 65 s
```
es / MES, 1,157 trades, null realised 91%:
```
G0 PASS 1157 trades (need >= 100)
G1 FAIL net $-37,528, expectancy -0.065R
G2 FAIL p(net) = 0.4554 vs alpha used 0.0083 (raw 0.05, family runs 6)
G3 FAIL net $-67,673 at 2 ticks slippage, fees x1.5
G4 FAIL base net $-37,528 <= 0
G5 FAIL exp net/attempt $-61 (null p95 $+20); pass 12.4% (null p95 18.8%)
G6 N/A  n/a: no parameter grid          verdict FAIL, runtime 66 s
```
The dummy fails G2 on both markets, as expected. The es report also warns that
alpha used (0.0083) is below the smallest p-value 100 null runs can give
(0.0099): the dummy family has now had 6 validation runs (2 original + 4
re-runs), so G2 cannot pass for it without more null seeds. This is the
Bonferroni rule working as intended. Both families of reports are kept in
journal/validation/ (original and re-runs, nothing overwritten).

## Variance diagnostic: old vs new (1 contract, validation 2019-2022)

Strategy (dummy seed 1) is the same in every row. "Null" is the mean of the
null runs (v1: 10 seeds, one-off diagnostic, nq only; v2 and v3: all 100).

| version | market | daily std strat / null (ratio) | mean hold min strat / null | dummy pass % vs null p95 |
|---|---|---|---|---|
| v1 original spec | nq | 30.2 / 17.6 (0.58) | 13.9 / 8.7 | 3.4 vs 1.0 (ABOVE) |
| v1 original spec | es | n/m | n/m | 12.4 vs 4.8 (ABOVE) |
| v2 review's fix only | nq | 30.18 / 30.88 (1.02) | 13.9 / 65.8 | 3.4 vs 11.1 (below) |
| v2 review's fix only | es | 47.31 / 51.85 (1.10) | 55.1 / 238.8 | 12.4 vs 16.6 (below) |
| **v3 final** | nq | 30.18 / 30.68 (1.02) | 13.9 / 17.2 | 3.4 vs 10.2 (below) |
| **v3 final** | es | 47.31 / 51.07 (1.08) | 55.1 / 68.2 | 12.4 vs 18.8 (below) |

n/m = not measured (ES old null was only reported through the gate table).

- Daily std ratio is now 1.02 (nq) and 1.08 (es): inside the band, no
  WARNING.
- **The dummy is no longer above the null's 95th percentile on pass %** on
  either market (3.4% vs 10.2%, 12.4% vs 18.8%), as expected.
- v2's ratio near 1 was partly an accident: the buggy null traded thin
  evening hours (hold 66 and 239 minutes). In v3 the null still holds
  somewhat longer than the strategy (17 vs 14, 68 vs 55 minutes) and has more
  cutoff exits (es 19% vs 10%) and fewer signal exits (es 34% vs 54%): signal
  exits are capped at the strategy's own holding time but a flat signal only
  fires on a bar after the cap, and carried slots enter later in the day. Not
  a gate; the diagnostic shows it.
- p-values (final): nq net 0.77, es net 0.46; nothing near significant.

## Tests added or changed (tests/test_validation.py)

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
- test_null_slots_are_compared_in_session_order_not_clock_order
- test_null_entries_follow_the_strategys_time_of_day_with_evening_bars
- test_null_sampled_record_keeps_stop_target_and_hold_from_the_same_trade
- test_stop_target_exits_get_no_max_hold_and_signal_exits_get_theirs
- test_trade_stats_and_variance_diagnostic_ratio_and_warning
- test_variance_diagnostic_is_in_the_report_and_the_journal_row
- test_journal_header_migration_keeps_old_rows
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

New for this change: `test_null_sampled_record_keeps_stop_target_and_hold_from_the_same_trade`,
`test_stop_target_exits_get_no_max_hold_and_signal_exits_get_theirs`,
`test_trade_stats_and_variance_diagnostic_ratio_and_warning`,
`test_variance_diagnostic_is_in_the_report_and_the_journal_row`,
`test_journal_header_migration_keeps_old_rows`,
`test_null_slots_are_compared_in_session_order_not_clock_order`,
`test_null_entries_follow_the_strategys_time_of_day_with_evening_bars`.
Changed: the null-input and planted-edge/dummy tests now use the record
format; the dummy's exact p-value vs its null is 17/41.

## Files changed

- research/validation.py, config/validation.yaml (variance_ratio_warn),
  tests/test_validation.py
- journal/validation_runs.csv (header migrated, 4 new rows),
  journal/validation/ (4 new reports)
- journal/handoff/: result.md, review.md, archive/ (step 7 plan, plan review,
  result)
