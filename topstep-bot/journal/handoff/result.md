# Result: Step 6 Topstep rules simulator

Code commit: aa20eca. Full suite: 102 passed (31 new in tests/test_topstep_sim.py).

## Task 1: real fees (earlier commits, unchanged)

fee_per_side ES/NQ 1.89, MES/MNQ 0.61; fees_unverified now read from config.
Seed-1 dummy rows with real fees are in journal/backtest_runs.csv.

## Task 2: research/topstep_sim.py as built

Rules come only from config/topstep_50k.yaml (verified 2026-12-02), incl.
`xfa.mll_after_payout`. Input: a run folder's daily.csv; P&L scaled linearly
by `contracts` (micros only).

- Combine, per day in this order: DLL cap (optional) -> floor check
  (start balance + day low <= floor fails) -> balance update and floor
  (highest EOD - 2,000, never falls, capped at 50,000) -> pass check
  (>= 2 days with a trade, profit >= max(3,000, best day / 0.55), best day
  includes today) -> timeout after 60 sessions (counts all sessions).
  Cost: $49 per started 30-calendar-day block (real dates when rolling,
  1.45 calendar days/session for bootstrap paths) + $149 on pass.
- XFA from the next session: balance 0, floor -2,000 trailing EOD, locked at
  0; contracts = min(requested, scaling lots from previous EOD x 10, 50);
  winning day >= $150; payout after 5 winning days (and balance above the
  post-last-payout balance after the first payout): min(50% of balance,
  2,000) if >= 125, trader gets 90%; first payout sets the floor to 0; count
  restarts and the payout day does not count; 120-session horizon; policy
  parameter asap (default) or full_cap.
- Rolling: one Combine per start with >= 180 sessions left (skipped count
  reported; starts overlap, so it is one sample, not many). Bootstrap: seeded
  5-day block bootstrap, 5,000 paths of 180 sessions, same paths reused for
  every config; refuses < 180 sessions. `--start/--end` select the range
  (holdout dates refused). Contracts above 50 are capped with a warning.
- Outputs: results/topstep_sim/<id>/summary.json, console summary,
  journal/topstep_sim_runs.csv (one row per contracts x DLL config).
- Not modelled: resets/re-buys, Live Funded Account, 4,000 cap, minis,
  unpaid XFA balance at the horizon (counts $0). DLL mode is an
  approximation (day P&L set to -1,000).

## Results: dummy strategy, seed 1, real fees, no tuning

Source runs: 20261202-015553_dummy_nq_MNQ_s1 and 20261202-015559_dummy_es_MES_s1.
Ranges: 2010-06..2018-12 (2,192 sessions, 2,013 rolling starts) and
2019-01..2022-12 (1,017 sessions, 838 rolling starts). Net = expected trader
payout minus fees, per Combine attempt. Benchmarks (Topstep 2025): Combine
pass 16.8%, funded traders paid 33.3% (definitions differ from ours).

| mkt | years | micros | DLL | roll pass/fail/tmo % | roll net $ | MC pass/fail/tmo % | MC XFA paid % | MC fees $ | MC net $ (SE) |
|---|---|---:|---|---|---:|---|---:|---:|---|
| nq | 2010-2018 | 1 | off | 0.0/0.0/100.0 | -149 | 0.0/0.0/100.0 | n/a | 147 | -147 (0.0) |
| nq | 2010-2018 | 1 | on | 0.0/0.0/100.0 | -149 | 0.0/0.0/100.0 | n/a | 147 | -147 (0.0) |
| nq | 2010-2018 | 3 | off | 0.0/0.0/100.0 | -149 | 0.0/0.2/99.8 | n/a | 147 | -147 (0.0) |
| nq | 2010-2018 | 3 | on | 0.0/0.0/100.0 | -149 | 0.0/0.2/99.8 | n/a | 147 | -147 (0.0) |
| nq | 2010-2018 | 10 | off | 0.2/72.3/27.5 | -119 | 0.3/76.2/23.5 | 21.4 | 115 | -114 (0.5) |
| nq | 2010-2018 | 10 | on | 0.2/72.3/27.5 | -119 | 0.3/76.1/23.6 | 21.4 | 115 | -115 (0.5) |
| nq | 2019-2022 | 1 | off | 0.0/0.0/100.0 | -151 | 0.0/0.0/100.0 | n/a | 147 | -147 (0.0) |
| nq | 2019-2022 | 1 | on | 0.0/0.0/100.0 | -151 | 0.0/0.0/100.0 | n/a | 147 | -147 (0.0) |
| nq | 2019-2022 | 3 | off | 0.0/1.8/98.2 | -151 | 0.0/3.8/96.2 | n/a | 147 | -147 (0.0) |
| nq | 2019-2022 | 3 | on | 0.0/1.8/98.2 | -151 | 0.0/3.8/96.2 | n/a | 147 | -147 (0.0) |
| nq | 2019-2022 | 10 | off | 4.1/74.8/21.1 | -100 | 5.1/84.2/10.8 | 50.2 | 99 | -86 (1.5) |
| nq | 2019-2022 | 10 | on | 4.1/74.8/21.1 | -100 | 5.1/84.2/10.7 | 50.0 | 99 | -86 (1.5) |
| es | 2010-2018 | 1 | off | 0.0/0.0/100.0 | -149 | 0.0/0.0/100.0 | n/a | 147 | -147 (0.0) |
| es | 2010-2018 | 1 | on | 0.0/0.0/100.0 | -149 | 0.0/0.0/100.0 | n/a | 147 | -147 (0.0) |
| es | 2010-2018 | 3 | off | 0.0/2.0/98.0 | -149 | 0.0/3.5/96.5 | n/a | 147 | -147 (0.0) |
| es | 2010-2018 | 3 | on | 0.0/2.0/98.0 | -149 | 0.0/3.5/96.5 | n/a | 147 | -147 (0.0) |
| es | 2010-2018 | 10 | off | 0.5/83.7/15.8 | -104 | 1.2/85.8/13.0 | 33.9 | 99 | -97 (0.9) |
| es | 2010-2018 | 10 | on | 0.5/83.7/15.8 | -104 | 1.1/85.7/13.1 | 35.1 | 99 | -97 (0.8) |
| es | 2019-2022 | 1 | off | 0.0/0.0/100.0 | -151 | 0.0/0.0/100.0 | n/a | 147 | -147 (0.0) |
| es | 2019-2022 | 1 | on | 0.0/0.0/100.0 | -151 | 0.0/0.0/100.0 | n/a | 147 | -147 (0.0) |
| es | 2019-2022 | 3 | off | 0.0/7.0/93.0 | -151 | 0.9/11.7/87.4 | 59.6 | 146 | -144 (0.7) |
| es | 2019-2022 | 3 | on | 0.0/7.0/93.0 | -151 | 0.9/11.7/87.4 | 59.6 | 146 | -144 (0.7) |
| es | 2019-2022 | 10 | off | 17.5/79.1/3.3 | -89 | 22.1/76.3/1.6 | 42.8 | 102 | +33 (8.9) |
| es | 2019-2022 | 10 | on | 17.8/78.9/3.3 | -80 | 22.9/75.3/1.9 | 45.9 | 104 | +46 (9.4) |

Reading it:
- At 1 and 3 micros the dummy almost never reaches the $3,000 target in 60
  sessions: it times out and loses about $147-151 in fees per attempt.
- At 10 micros the bootstrap pass rate is 0.3-23%. Fail rates are high
  (72-86%). Rolling net is negative in all 24 cells; bootstrap net is
  negative in 22 of 24.
- **Exception: ES 2019-2022 at 10 micros shows a positive expected net
  (+$33 off, +$46 DLL on; bootstrap SE about $9).** The brief expected a
  negative net, so I checked it. Seed 1 is the luckiest of 10 seeds on that
  range: its 4-year P&L at 1 micro is -$231; seeds 2-10 range from -$2,466 to
  -$6,650. Across seeds 1-10 the bootstrap net at 10 micros averages -$29
  (DLL on -$29), pass rate 5-22%. So the positive cell is seed-1 luck, not a
  simulator bug. This diagnostic was a one-off (not committed, not in the
  journal). Nothing was tuned.
- DLL on vs off makes almost no difference for this strategy: its worst
  intraday losses rarely reach $1,000 at these sizes.

## Tests (tests/test_topstep_sim.py)

- test_rules_come_from_config
- test_floor_trails_eod_highs_never_falls_and_locks_at_start_balance
- test_intraday_touch_of_floor_fails_even_if_day_closes_above_target
- test_touching_the_floor_exactly_fails
- test_target_rises_when_best_day_exceeds_55_percent_of_profit
- test_two_trading_day_minimum_counts_days_with_trades
- test_dll_mode_caps_the_day_at_minus_1000
- test_dll_capped_low_still_hits_the_floor
- test_combine_cap_is_50_micros
- test_linear_contract_scaling_of_daily_pnl
- test_timeout_is_a_separate_outcome_with_fees
- test_fees_blocks_and_activation_on_pass
- test_blocks_without_dates_use_1_45_calendar_days_per_session
- test_xfa_floor_trails_then_locks_at_zero
- test_xfa_scaling_plan_limits_contracts_from_previous_eod_balance
- test_payout_amount_is_50_percent_with_cap_and_minimum
- test_payout_needs_five_winning_days_not_necessarily_consecutive
- test_payout_pays_trader_90_percent_and_reduces_balance
- test_winning_day_count_restarts_and_payout_day_does_not_count
- test_profit_since_last_payout_is_required_after_the_first_payout
- test_first_payout_sets_floor_to_zero_even_when_it_was_lower
- test_xfa_dll_caps_the_day_too
- test_aggregate_per_attempt_economics
- test_run_attempt_combine_pass_then_xfa_continues_next_day
- test_rolling_skips_starts_without_180_sessions_left
- test_bootstrap_is_reproducible_with_a_seed_and_uses_blocks
- test_bootstrap_refuses_ranges_shorter_than_180_sessions
- test_bootstrap_results_reproducible
- test_grid_warns_when_contracts_exceed_the_combine_cap
- test_select_range_and_holdout_guard
- test_cli_writes_summary_and_journal_rows

## Files changed

- research/topstep_sim.py (new)
- tests/test_topstep_sim.py (new)
- config/topstep_50k.yaml (added xfa.mll_after_payout, by Claude chat;
  committed as given)
- journal/handoff/archive/2026-12-02_step6_brief.md (committed as given)
- journal/topstep_sim_runs.csv (new, 24 rows)
- journal/handoff/result.md (this file)
