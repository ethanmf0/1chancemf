# Result: orb_tr 1.0.0 (timely opening range breakout), development grid

Built and run 2026-12-02. Development period only (2010-06-07 to 2018-12-31).
No validation run, no registration, nothing pushed. Full test suite: 260
passed (31 new for this round).

## Short answer

None of the 40 combinations has a usable edge, and none is worth registering.

- ES: all 20 combinations lose money, before costs as well (gross P&L is
  negative in every one).
- NQ: 11 of 20 have a positive GROSS result (before fees and slippage),
  but costs turn 19 of 20 negative at 1 tick, and all 20 are negative at 2
  ticks.
- The only positive combination, NQ P=1 stop 80 ticks (net +$578 over 2,127
  trades, profit factor 1.01), is noise: one day makes 97% of the profit, the
  best 5% of trades make 3,070% of it, 2018 alone is +$2,485 while 2010-2013
  is -$1,337, and the profit comes entirely from shorts (long -$80, short
  +$658). It is the one flag the runner raised (ONE DIRECTION).
- Bull-market check: longs do not beat shorts. Summed over the grid, longs lose
  $69,545 and shorts $94,343 on ES; on NQ longs lose $27,453 and shorts $21,367.
- Paper-overlap check: 2010-2013 (overlaps the paper's sample) loses in all
  40 combinations; 2014-2018 (independent) loses in 37 of 40 (the three
  positive ones are NQ P=1 stop 60 and 80 and NQ P=2 stop 80). Neither
  sub-period supports the paper.

The stop-and-report conditions did not trip apart from the one-direction flag
above: every combination has at least 2,122 trades, and nothing looks too
good (best expectancy +0.007R, best profit factor 1.01).

## Counting the runs

40 combinations were tried: 5 P x 4 stop levels x 2 markets. The other 40
rows in journal/backtest_runs.csv are the SAME combinations at 2-tick slippage
(slippage_ticks = 2). 80 rows in total, run ids starting 20261202-230343_orb_tr.
These are development runs, not validation looks.

## Skipped days (per market, every stop level gives the same counts)

Out of 2,192 development sessions per market:

| P | early close | missing 08:30 bar | too few window bars | zero range | no break by 14:29 | signal days |
|---|---|---|---|---|---|---|
| 1 | 65 | 0 | 0 | 0 | 0 | 2,127 |
| 2 | 65 | 0 | 0 | 0 | 0 | 2,127 |
| 5 | 65 | 0 | 0 | 0 | 0 | 2,127 |
| 10 | 65 | 0 | 0 | 0 | ES 3, NQ 0 | ES 2,124, NQ 2,127 |
| 15 | 65 | 0 | 0 | 0 | ES 5, NQ 5 | 2,122 |

The window-bar rule never skipped a day, even on pre-2013 NQ: the 08:30 to
08:44 bars are always present in this data. Almost every eligible day breaks
one side before 14:29, so the strategy trades nearly every day.

## Files changed

Task 1, the approved infrastructure change (commit 4f525f5):
- strategies/base.py: BarContext.cutoff_ct_minute (None outside an engine).
- research/backtester.py: Prepared.cutoff_ct and cutoff_ct_minutes() (the
  one conversion from the UTC cutoff to a Chicago minute of day); the engine
  sets ctx.cutoff_ct_minute at each session start. Nothing else changed.
- live/fake_broker.py: SessionInfo.cutoff_ct_minute from Prepared.cutoff_ct.
- live/run_bot.py: the bot copies it into its context (session start and
  mid-session resume).
- tests/test_cutoff_field.py (new, 4 tests).
- Regression, run as a check and not logged: the seed-1 dummy on NQ and ES
  2010-2022 and mkt_intraday_mom NQ B T=1.0 stop 60 (2010-06-07..2018-12-31):
  trades.csv and daily.csv byte-identical before and after.
- In 2010-2018 the cutoff is 900 on 2,127 sessions per market and earlier
  on 65. The early-close values are 715, 730, 625, 490, 491, 505, 716 and
  731 (11:55, 12:10, 10:25, 08:10, 08:11, 08:25, 11:56 and 12:11).

Task 2:
- strategies/orb_tr.py (new): class OrbTr, version 1.0.0. Also skip_counts()
  (sessions per status, for the report; not part of the trading rule).
- tests/test_orb_tr.py (new, 26 tests).

Task 3:
- research/run_grid.py (new): the generic grid runner (strategy and grid from
  param_grid(), `market` added; dates outside 2010-06-07..2018-12-31 refused
  before loading data; public backtester functions only; every run logged at
  1 and 2 ticks). Adds gross, long/short, 2010-2013 / 2014-2018 nets,
  skip counts and the one-direction flag. Output:
  results/grid/<strategy>/<run_id>/grid.csv, yearly.csv, summary.txt.
- research/run_mom_grid.py: now a thin wrapper (`run_grid --strategy
  mkt_intraday_mom`). The grid order is unchanged (variant, T, stop_level).
  The 96 mom runs were not re-run.
- tests/test_run_grid.py (new, 7 tests) replaces tests/test_run_mom_grid.py
  (its tests moved and generalised). It includes a reproducibility test: one mom
  combination over 2018-01..06 through run_grid equals a direct backtest. That
  test uses a capture list instead of the journal, so nothing is logged.

Task 4: journal/backtest_runs.csv (80 rows). Output in
results/grid/orb_tr/20261202-230343/ (gitignored, this computer only).

Not touched: topstep_sim, validation, risk manager, executor, config.

## Tests

tests/test_cutoff_field.py:
- test_cutoff_ct_minutes_converts_utc_epoch_minutes_to_chicago
- test_backtester_sets_the_cutoff_field_each_session (normal winter day 900,
  normal summer day 900, old 15:15-close day 900, early close 12:15 gives 730)
- test_replay_bot_sets_the_same_cutoff_field (same four sessions in replay)
- test_the_field_defaults_to_none_outside_an_engine

tests/test_orb_tr.py:
- test_p1_range_is_the_0830_bar_only
- test_p5_range_is_max_high_min_low_of_five_bars_and_breaks_inside_are_not_signals
- test_missing_0830_bar_means_no_trade
- test_zero_range_means_no_trade
- test_minimum_window_bars_is_half_rounded_up[P=1,2,5,10,15]
- test_signal_search_starts_at_the_next_bar_present_after_the_window
- test_first_close_beyond_the_range_triggers_and_equal_is_not_a_break
- test_only_one_signal_per_session_even_if_the_other_side_breaks_later
- test_no_signal_after_the_1429_close
- test_bars_before_0830_are_ignored
- test_entry_next_open_stop_attached_no_target_exit_at_the_cutoff
- test_signal_fields
- test_changing_bars_after_the_signal_bar_does_not_change_the_signal[P=1,5,15]
- test_early_close_session_never_trades (also: the engine sets the field, and an
  old 15:15-close day still trades)
- test_unknown_cutoff_means_no_trade
- test_state_resets_each_session
- test_a_repeated_session_start_is_idempotent_and_skip_counts
- test_params_grid_and_constructor_rules
- test_replay_of_synthetic_sessions_equals_the_backtester
- test_parity_2018_nq_replay_equals_the_backtester (real NQ 2018, P=5,
  stop 40, relaxed limits)

tests/test_run_grid.py: test_grid_points_follow_param_grid,
test_dates_outside_the_development_period_are_refused,
test_main_and_the_wrapper_refuse_before_loading_any_data,
test_best_share_and_best_day_share, test_yearly_and_split_stats,
test_flags_few_trades_too_good_and_one_direction,
test_run_market_reproduces_a_direct_backtest_and_logs_both_slippages.

## The 40 combinations (1 tick slippage)

"net @2t" is the same run at 2 ticks. Gross is before fees and slippage.
Best-day share is shown only when the net is positive.

| mkt | P | stop | trades | net $ | gross $ | exp R | PF | max DD $ | best-day share | net @2t $ | long net (n) | short net (n) | net 10-13 | net 14-18 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| es | 1 | 8 | 2127 | -6492 | -3898 | -0.305 | 0.71 | 6811 | n/a | -12007 | -2569 (1074) | -3923 (1053) | -3463 | -3029 |
| es | 1 | 12 | 2127 | -7492 | -4898 | -0.235 | 0.74 | 8200 | n/a | -12327 | -3332 (1074) | -4161 (1053) | -4119 | -3373 |
| es | 1 | 16 | 2127 | -6879 | -4284 | -0.162 | 0.79 | 7227 | n/a | -12135 | -3617 (1074) | -3262 (1053) | -3908 | -2970 |
| es | 1 | 24 | 2127 | -5131 | -2536 | -0.080 | 0.87 | 5991 | n/a | -10769 | -2264 (1074) | -2867 (1053) | -4036 | -1095 |
| es | 2 | 8 | 2127 | -7795 | -5200 | -0.366 | 0.66 | 7924 | n/a | -13471 | -3813 (1052) | -3982 (1075) | -3064 | -4730 |
| es | 2 | 12 | 2127 | -7966 | -5371 | -0.250 | 0.72 | 8257 | n/a | -13442 | -3050 (1052) | -4916 (1075) | -3337 | -4629 |
| es | 2 | 16 | 2127 | -7582 | -4988 | -0.178 | 0.77 | 7906 | n/a | -13595 | -3807 (1052) | -3775 (1075) | -2949 | -4633 |
| es | 2 | 24 | 2127 | -6140 | -3545 | -0.096 | 0.85 | 6941 | n/a | -12054 | -3452 (1052) | -2688 (1075) | -2884 | -3255 |
| es | 5 | 8 | 2127 | -8691 | -6096 | -0.409 | 0.62 | 9260 | n/a | -14774 | -4045 (1058) | -4647 (1069) | -3702 | -4989 |
| es | 5 | 12 | 2127 | -9884 | -7289 | -0.310 | 0.66 | 10214 | n/a | -15462 | -4115 (1058) | -5769 (1069) | -4193 | -5690 |
| es | 5 | 16 | 2127 | -9935 | -7340 | -0.234 | 0.71 | 10319 | n/a | -15022 | -4690 (1058) | -5245 (1069) | -3893 | -6042 |
| es | 5 | 24 | 2127 | -10057 | -7462 | -0.158 | 0.75 | 10220 | n/a | -15477 | -4952 (1058) | -5105 (1069) | -4322 | -5735 |
| es | 10 | 8 | 2124 | -8939 | -6348 | -0.421 | 0.61 | 9162 | n/a | -14099 | -3231 (1042) | -5708 (1082) | -3712 | -5227 |
| es | 10 | 12 | 2124 | -7980 | -5389 | -0.250 | 0.72 | 8447 | n/a | -13718 | -2640 (1042) | -5340 (1082) | -3741 | -4239 |
| es | 10 | 16 | 2124 | -9306 | -6715 | -0.219 | 0.72 | 9899 | n/a | -13859 | -3469 (1042) | -5838 (1082) | -3951 | -5356 |
| es | 10 | 24 | 2124 | -10141 | -7550 | -0.159 | 0.75 | 10613 | n/a | -15369 | -3460 (1042) | -6681 (1082) | -3404 | -6737 |
| es | 15 | 8 | 2122 | -9989 | -7400 | -0.471 | 0.56 | 9991 | n/a | -14624 | -3698 (1074) | -6291 (1048) | -3938 | -6051 |
| es | 15 | 12 | 2122 | -7150 | -4561 | -0.225 | 0.75 | 8069 | n/a | -12973 | -2608 (1074) | -4542 (1048) | -2823 | -4327 |
| es | 15 | 16 | 2122 | -7250 | -4661 | -0.171 | 0.78 | 8288 | n/a | -12370 | -3093 (1074) | -4157 (1048) | -2407 | -4843 |
| es | 15 | 24 | 2122 | -9088 | -6499 | -0.143 | 0.77 | 10395 | n/a | -14015 | -3643 (1074) | -5445 (1048) | -3030 | -6058 |
| nq | 1 | 24 | 2127 | -1522 | 1073 | -0.060 | 0.93 | 3183 | n/a | -3675 | -1001 (1109) | -521 (1018) | -1214 | -307 |
| nq | 1 | 40 | 2127 | -1547 | 1048 | -0.036 | 0.95 | 3391 | n/a | -3396 | -1323 (1109) | -223 (1018) | -1105 | -441 |
| nq | 1 | 60 | 2127 | -374 | 2221 | -0.006 | 0.99 | 3439 | n/a | -2341 | -413 (1109) | 40 (1018) | -1464 | 1090 |
| nq | 1 | 80 | 2127 | 578 | 3172 | 0.007 | 1.01 | 3641 | 97% | -1635 | -80 (1109) | 658 (1018) | -1337 | 1915 |
| nq | 2 | 24 | 2127 | -1785 | 810 | -0.070 | 0.92 | 3160 | n/a | -3937 | -1000 (1121) | -786 (1006) | -1266 | -519 |
| nq | 2 | 40 | 2127 | -2549 | 46 | -0.060 | 0.92 | 4231 | n/a | -4979 | -1686 (1121) | -863 (1006) | -678 | -1871 |
| nq | 2 | 60 | 2127 | -1441 | 1154 | -0.023 | 0.96 | 3553 | n/a | -3530 | -1301 (1121) | -140 (1006) | -807 | -633 |
| nq | 2 | 80 | 2127 | -246 | 2348 | -0.003 | 0.99 | 2836 | n/a | -2380 | -1229 (1121) | 982 (1006) | -803 | 557 |
| nq | 5 | 24 | 2127 | -2771 | -176 | -0.109 | 0.88 | 3141 | n/a | -4708 | -1334 (1121) | -1437 (1006) | -1552 | -1219 |
| nq | 5 | 40 | 2127 | -3134 | -539 | -0.074 | 0.90 | 4485 | n/a | -4901 | -1868 (1121) | -1266 (1006) | -1339 | -1794 |
| nq | 5 | 60 | 2127 | -3969 | -1374 | -0.062 | 0.90 | 4866 | n/a | -6405 | -1611 (1121) | -2359 (1006) | -696 | -3273 |
| nq | 5 | 80 | 2127 | -2126 | 469 | -0.025 | 0.95 | 3472 | n/a | -4051 | -1671 (1121) | -455 (1006) | -769 | -1357 |
| nq | 10 | 24 | 2127 | -2584 | 11 | -0.101 | 0.89 | 2778 | n/a | -4511 | -1476 (1069) | -1108 (1058) | -1165 | -1418 |
| nq | 10 | 40 | 2127 | -3628 | -1033 | -0.085 | 0.88 | 4030 | n/a | -5783 | -1500 (1069) | -2128 (1058) | -1173 | -2455 |
| nq | 10 | 60 | 2127 | -3758 | -1164 | -0.059 | 0.90 | 4996 | n/a | -6328 | -1437 (1069) | -2321 (1058) | -1557 | -2201 |
| nq | 10 | 80 | 2127 | -4552 | -1957 | -0.054 | 0.89 | 5866 | n/a | -6586 | -2391 (1069) | -2161 (1058) | -1074 | -3478 |
| nq | 15 | 24 | 2122 | -1541 | 1048 | -0.061 | 0.93 | 2496 | n/a | -3220 | -894 (1093) | -646 (1029) | -1185 | -356 |
| nq | 15 | 40 | 2122 | -2961 | -372 | -0.070 | 0.90 | 4133 | n/a | -4850 | -1131 (1093) | -1830 (1029) | -1172 | -1789 |
| nq | 15 | 60 | 2122 | -3605 | -1016 | -0.057 | 0.90 | 5066 | n/a | -5490 | -1816 (1093) | -1789 (1029) | -2156 | -1449 |
| nq | 15 | 80 | 2122 | -5302 | -2713 | -0.062 | 0.87 | 6414 | n/a | -7203 | -2290 (1093) | -3011 (1029) | -2002 | -3300 |

## Best 3 per market by net $ (a description, not a selection)

Net by year, 2010-2018. Trades per year are the same for every combination of
a market: 145 (2010, from June), 251, 248, 249, 239, 250, 251, 247, 247.

- ES P=1 stop 24: net -$5,131; best 5% share n/a (net negative).
  2010 -478, 2011 -1,190, 2012 -1,649, 2013 -719, 2014 +196, 2015 +235,
  2016 -835, 2017 -948, 2018 +256.
- ES P=2 stop 24: net -$6,140. 2010 -299, 2011 -592, 2012 -1,024, 2013 -969,
  2014 -169, 2015 -161, 2016 -1,487, 2017 -1,524, 2018 +86.
- ES P=1 stop 8: net -$6,492. 2010 -661, 2011 -710, 2012 -1,015,
  2013 -1,078, 2014 -318, 2015 -526, 2016 -789, 2017 -1,203, 2018 -194.
- NQ P=1 stop 80: net +$578; the best 5% of trades = 3,070% of the profit.
  2010 -624, 2011 -359, 2012 -499, 2013 +145, 2014 -16, 2015 -1,511,
  2016 +570, 2017 +386, 2018 +2,485.
- NQ P=2 stop 80: net -$246. 2010 -278, 2011 -621, 2012 -41, 2013 +137,
  2014 +446, 2015 -1,155, 2016 -311, 2017 -341, 2018 +1,917.
- NQ P=1 stop 60: net -$374. 2010 -588, 2011 -387, 2012 -544, 2013 +55,
  2014 +221, 2015 -1,057, 2016 -128, 2017 +137, 2018 +1,917.

As with mkt_intraday_mom, the NQ numbers lean on 2018.

## Which versions to register

None. ES loses before costs. NQ shows a small gross effect at P=1-2 with the
widest stops, but costs at 1 tick erase it, 2 ticks make every combination
negative, and the one positive point depends on 2018, a few trades and the
short side. Registering it would spend a Bonferroni look on noise.

## Notes for you

1. cutoff_ct_minute is None when no engine sets it; orb_tr treats None as
   "do not trade". The real client must set it from the calendar (open item
   calendar_file in config/live.yaml).
2. Same stop_level / stop_ticks note as mkt_intraday_mom: a later G6 run
   needs --grid on stop_ticks per market; G4 varies stop_ticks.
3. orb_tr keeps per-session state only, so a restart needs just the current
   session's bars (the bot's existing resume does that).
4. The handoff folder's archive files and the deleted plan/result files from
   the previous round are left for you to commit, as before.
