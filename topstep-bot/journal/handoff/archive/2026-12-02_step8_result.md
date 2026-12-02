# Result: Step 8 live system (no TopstepX access)

Commits: 171e75e (build), b319642 / 53cf0af (liquidation switch). Full suite:
201 passed (63 new: 18 risk, 22 broker/client/alerts, 27 bot).
No test opens a network connection: `tests/conftest.py` makes every socket
connect fail, and a test proves the guard works.

## What was built

- `research/backtester.py`: the fill rules pulled out of the engine loop into
  pure functions (`entry_fill`, `bracket_prices`, `bar_exit`, `cutoff_exit`,
  `entry_allowed`, `market_exit`, `round_trip`, `update_adjusted`). The engine
  calls them and so does the fake broker. Regression: the seed-1 dummy runs on
  nq and es (2010-2022) give byte-identical trades.csv and daily.csv.
  `research/topstep_sim.py`: `combine_floor_after_eod` / `xfa_floor_after_eod`
  used by both simulators and the fake broker.
- `live/broker.py`: `BrokerClient` ABC and dataclasses. Stops and targets are
  tick distances from the fill (approved), `place_bracket` and
  `close_position` are idempotent by `client_order_id`.
- `live/fake_broker.py`: replay broker, development period only (refuses
  2023+ and anything outside 2010-06-07..2018-12-31). Imports the backtester
  fill rules (a test checks none are redefined), fees from contracts.yaml,
  balance and floor via topstep_sim. Faults: rejected orders, stop not
  confirmed, stale feed, duplicate fill reports, silent position change,
  disconnect, lost acknowledgement. A liquidated account takes no more
  entries (`halt_on_liquidation`, switched off only for long parity runs).
- `live/risk_manager.py`: pure `check()` with every rule from the brief, plus
  `forced_exit_reason()` (daily loss and floor distance). Exits are always
  approved. `config/risk.yaml` has the approved values plus
  `mll_flatten_distance: 300`.
- `live/executor.py`: only accepts `Approved`; deterministic client_order_id;
  retries reuse it; `verify_stop()` waits `stop_confirm_seconds` then
  flattens and alerts.
- `live/reconciler.py`: `LocalBook` is built only from broker events, so a
  mismatch means the broker changed something silently. Mismatch (position,
  working orders, position without a stop) halts the loop; a restart rebuilds
  from the broker.
- `live/flatten_all.py`: kill switch CLI plus the STOP file (`STOP` in the
  project root, gitignored), checked every bar. Without the real client it
  writes STOP and says so (exit code 2).
- `live/alerts.py`: console + log, Discord is a stub that raises
  NotImplementedError if switched on (no network code); known secrets are
  redacted.
- `live/run_bot.py`: replay (default), dry-run and live modes; live is refused
  unless `config/live.yaml` has `live_enabled: true` AND
  `--i-understand-real-orders` is given, and even then exits (no real client).
  `config/live.yaml` ships with `live_enabled: false`, `account_mode: combine`
  and an empty `calendar_file:`.
- `live/api_client.py`: `ProjectXClient`, every method raises
  `NotImplementedError("Needs TopstepX API access. ...")`; notes for whoever
  builds it (ticks vs prices, build order).
- `live/state.py`: per-session counters rebuilt from fills.

## Parity with the backtester (dummy seed 1, no limits vs real limits)

Test `test_parity_dummy_seed1_nq_2018_relaxed_limits_equals_the_backtester`:
nq 2018 through `run_bot` + FakeBroker with every risk limit off equals the
backtester row for row (entry and exit times, sides, contracts, prices, fees,
net P&L, exit reasons).

Same comparison over the whole development period (one-off run, not a test):

| market | limits | trades (bot / backtester) | identical |
|---|---|---|---|
| nq | relaxed | 2600 / 2600 | yes |
| es | relaxed | 2454 / 2454 | yes |
| nq | real risk.yaml | 410 / 2600 | identical until the first logged event |
| es | real risk.yaml | 345 / 2454 | identical until the first logged event |

With relaxed limits the only logged rejections are FLATTEN_TIME on
early-close sessions (nq 1, es 3): the backtester also cancels those entries
at the cutoff, so no trade differs.

With the real limits every difference follows a logged rejection: nq 2,619
rejections (MLL_BUFFER 2,616, CONSEC_LOSSES 2, FLATTEN_TIME 1), es 2,669
(MLL_BUFFER 2,664, FLATTEN_TIME 4, CONSEC_LOSSES 1), no forced exits. The
dummy loses money, so its account sinks to within $600 of the floor and the
MLL_BUFFER rule then blocks every entry for the rest of the period (there is
no reset or new Combine in the replay). The 2018-only test with real limits
asserts the same property: trades closed before the first logged rejection or
forced exit are identical.

Replay speed: about 12-15 s for 9 years on one market.

## Judgement calls to check

- Replay decisions go to `results/replay/<run>/decisions.csv` (gitignored),
  not `journal/live/`. Bars where the strategy returns nothing are counted, not
  written, in replay (`log_idle` is for live); every signal, rejection, forced
  exit, order, fill and end-of-day summary is written with its reason.
- Daily-loss and floor-distance forced exits use the bar's worst price for the
  open position and fill at the next bar open (as approved). The real client
  checks on every price update.
- A reconciler mismatch stops the loop (status `halted`); the broker-side
  stop and target stay in place. A restart rebuilds from the broker.
- After a restart mid-session the strategy is warmed up on the session's
  earlier bars with its signals ignored, so a restarted run is safe but not
  identical to an uninterrupted one.
- The bot flattens on the clock (`pre_open`) at the cutoff, the same bar and
  price the backtester uses, including its two gap rules.
- Early-close handling in replay comes from the sessions data. Live and
  dry-run need a calendar of future early closes (`calendar_file`, empty) and
  would refuse to start without one.

## Still needs the real API

- All of `live/api_client.py`: auth, account, positions, orders, brackets,
  cancel, flatten, fills/events, the bar stream.
- The bar history arrays the strategy sees (`broker.bar_arrays()`): the real
  client must build raw and point-in-time back-adjusted arrays that match the
  backtester's (roll handling, session dates, Chicago minute).
- A calendar of future early closes and holidays.
- Discord webhook sender (stub today), real-time P&L checks per price update,
  a place-the-stop-after-the-fill path if the API cannot attach brackets.
- Verify against Topstep's own behaviour: how a real MLL liquidation shows up,
  and fees per fill.

## Tests

tests/test_live_risk.py
- test_config_values_match_the_approved_risk_yaml
- test_clean_entry_is_approved
- test_rule_refuse_entry_without_a_stop
- test_rule_daily_loss_counts_realised_plus_open
- test_rule_buffer_above_the_mll_floor
- test_rule_no_entries_at_or_after_the_flatten_time
- test_rule_cap_contracts_per_trade
- test_rule_xfa_scaling_plan_caps_contracts_but_combine_ignores_it
- test_rule_max_trades_per_day
- test_rule_stop_after_consecutive_losses
- test_rule_refuse_when_the_last_bar_is_too_old
- test_rule_refuse_when_the_reconciler_flagged_a_mismatch
- test_rule_one_position_at_a_time
- test_rule_locked_after_a_forced_exit
- test_exits_are_always_approved_even_when_everything_else_says_no
- test_unknown_request_kind_is_rejected
- test_a_null_limit_switches_the_rule_off
- test_forced_exit_reason_daily_loss_and_floor_distance

tests/test_live_broker.py
- test_replay_refuses_data_outside_the_development_period
- test_replay_refuses_holdout_dates
- test_fake_broker_imports_the_backtester_fill_rules_instead_of_copying_them
- test_market_entry_fills_at_next_open_plus_slippage_with_a_working_stop
- test_same_client_order_id_returns_the_same_order_and_never_a_second_position
- test_stop_and_target_use_the_backtester_rules
- test_session_end_closes_what_is_left_at_the_last_close
- test_balance_and_floor_follow_topstep_sim_rules_at_end_of_day
- test_floor_breach_marks_the_account_liquidated
- test_fault_orders_rejected
- test_fault_stop_not_confirmed_leaves_a_position_without_a_stop
- test_fault_stale_feed_pushes_the_clock_past_the_last_bar
- test_fault_duplicate_fill_reports_arrive_twice_but_count_once
- test_fault_position_silently_changed_at_the_broker
- test_fault_disconnect_raises_on_every_call
- test_day_counters_reset_each_session_and_rebuild_from_fills
- test_projectx_client_methods_all_raise_not_implemented
- test_stub_client_reads_credential_names_from_the_environment_only
- test_alerts_log_to_console_and_file_and_redact_secrets
- test_discord_is_a_stub_with_no_network_code
- test_the_network_guard_blocks_connections
- test_a_liquidated_account_takes_no_more_entries_unless_parity_mode_is_on

tests/test_live_bot.py
- test_parity_dummy_seed1_nq_2018_relaxed_limits_equals_the_backtester
- test_parity_with_the_real_risk_limits_every_difference_is_explained
- test_bot_flattens_at_the_cutoff_like_the_backtester
- test_decisions_csv_records_trades_and_no_trade_reasons
- test_stale_feed_rejection_is_logged_with_its_reason
- test_executor_only_sends_orders_the_risk_manager_approved
- test_a_retry_after_a_lost_acknowledgement_never_duplicates_the_order
- test_unconfirmed_stop_flattens_everything_and_alerts
- test_executor_waits_up_to_stop_confirm_seconds_before_flattening
- test_a_silent_position_change_halts_new_entries_until_a_human_restarts
- test_run_replay_stops_with_status_halted_after_a_mismatch
- test_a_position_without_a_working_stop_is_flagged
- test_startup_reconcile_rebuilds_the_local_view_from_the_broker
- test_stop_file_flattens_and_stops_the_loop
- test_run_replay_stops_when_the_stop_file_exists
- test_flatten_all_leaves_no_position_and_no_working_order
- test_kill_switch_cli_writes_the_stop_file_and_flattens
- test_restart_with_an_open_position_rebuilds_state_and_never_duplicates
- test_restart_with_a_pending_entry_does_not_send_a_second_one
- test_daily_loss_limit_closes_the_position_and_locks_entries
- test_floor_distance_closes_the_position_and_locks_entries
- test_forced_exit_locks_only_the_current_session
- test_max_trades_per_day_counts_entries_from_the_brokers_fills
- test_live_mode_is_refused_without_both_the_config_flag_and_the_cli_flag
- test_dry_run_exits_with_a_clear_message
- test_replay_cli_end_to_end
- test_replay_mode_refuses_the_holdout_and_other_non_development_dates

Also: `test_run_backtest_equals_prepare_plus_run_prepared_and_prep_is_reusable`
and the whole backtester/validation/topstep_sim suites still pass after the
refactors.

## Files changed

- research/backtester.py, research/topstep_sim.py (shared functions)
- live/broker.py, fake_broker.py, risk_manager.py, executor.py, reconciler.py,
  state.py, alerts.py, flatten_all.py, api_client.py, run_bot.py
- config/risk.yaml (approved values), config/live.yaml (new)
- .env.example (PROJECTX_ACCOUNT_ID), .gitignore (STOP)
- tests/conftest.py, tests/livefix.py, tests/test_live_risk.py,
  tests/test_live_broker.py, tests/test_live_bot.py
- journal/handoff/plan.md, review.md, archive/2026-12-02_step8_brief.md,
  result.md
