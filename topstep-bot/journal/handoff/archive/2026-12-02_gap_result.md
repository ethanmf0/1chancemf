# Result: gap_fade 1.0.0 (opening gap fade), development grid

Built and run 2026-12-02. Development period only (2010-06-07 to 2018-12-31).
No validation run, no registration, nothing pushed. Full test suite: 285
passed (25 new this round: 17 gap_fade, 7 dev_criteria, 1 run_grid).

## Short answer

Killed. The kill test fires on both counts: ES gross <= 0 in all 12
combinations, and net at 1 tick is negative in 12 of 12 combinations on BOTH
markets. Not one of the 24 combinations is positive even before costs
(every gross is negative). Development fails on every criterion except
frequency. Do not register.

The fade loses at the stops: in the best cell per market, about 60-65% of
the trades are stopped out (ES 587 stops, 292 targets, 17 time exits; NQ
704 stops, 360 targets, 129 time exits; checked in an extra unlogged run).
Gaps that are still open at 08:39 tend to keep going rather than reverse in
this sample. This matches the paper's warning about costs, and it goes further:
here there is no gross reversal to be eaten by costs in the first place.

## Counting the runs

24 combinations were tried: 2 g_thr x 2 F x 3 stops x 2 markets. The other 24
rows in journal/backtest_runs.csv are the same combinations at 2-tick
slippage. 48 rows in total, run ids starting 20261202-235436_gap_fade.
Development runs, not validation looks.

## Grid: ES (MES), 1 tick slippage; "net @2t" = same run at 2 ticks

| g_thr | F | stop | trades | net $ | gross $ | PF | net @2t $ | long net (n) | short net (n) | net 10-13 | net 14-18 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.002 | 0.5 | 12 | 1184 | -5294 | -3850 | 0.59 | -8089 | -2176 (511) | -3119 (673) | -2294 | -3001 |
| 0.002 | 0.5 | 16 | 1184 | -5662 | -4218 | 0.62 | -8034 | -2450 (511) | -3212 (673) | -2287 | -3375 |
| 0.002 | 0.5 | 24 | 1184 | -5708 | -4264 | 0.66 | -8363 | -2497 (511) | -3211 (673) | -2346 | -3362 |
| 0.002 | 1.0 | 12 | 1184 | -5961 | -4516 | 0.60 | -9084 | -2498 (511) | -3462 (673) | -2359 | -3602 |
| 0.002 | 1.0 | 16 | 1184 | -6351 | -4906 | 0.63 | -8824 | -2672 (511) | -3679 (673) | -2344 | -4007 |
| 0.002 | 1.0 | 24 | 1184 | -5949 | -4505 | 0.70 | -8999 | -2411 (511) | -3539 (673) | -2144 | -3806 |
| 0.003 | 0.5 | 12 | 896 | -3947 | -2854 | 0.62 | -6074 | -1498 (385) | -2448 (511) | -1901 | -2046 |
| 0.003 | 0.5 | 16 | 896 | -4309 | -3216 | 0.64 | -5962 | -1835 (385) | -2475 (511) | -1982 | -2327 |
| 0.003 | 0.5 | 24 | 896 | -4246 | -3152 | 0.69 | -6186 | -1905 (385) | -2341 (511) | -1940 | -2306 |
| 0.003 | 1.0 | 12 | 896 | -4307 | -3214 | 0.63 | -6659 | -1633 (385) | -2673 (511) | -1773 | -2534 |
| 0.003 | 1.0 | 16 | 896 | -4604 | -3511 | 0.66 | -6366 | -1822 (385) | -2782 (511) | -1838 | -2766 |
| 0.003 | 1.0 | 24 | 896 | -4082 | -2989 | 0.74 | -6489 | -1546 (385) | -2536 (511) | -1583 | -2499 |

## Grid: NQ (MNQ)

| g_thr | F | stop | trades | net $ | gross $ | PF | net @2t $ | long net (n) | short net (n) | net 10-13 | net 14-18 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.002 | 0.5 | 40 | 1193 | -3478 | -2022 | 0.74 | -4354 | -1607 (487) | -1871 (706) | -952 | -2526 |
| 0.002 | 0.5 | 60 | 1193 | -4694 | -3239 | 0.71 | -5632 | -2202 (487) | -2493 (706) | -1281 | -3413 |
| 0.002 | 0.5 | 80 | 1193 | -4566 | -3111 | 0.74 | -5431 | -1646 (487) | -2921 (706) | -1241 | -3325 |
| 0.002 | 1.0 | 40 | 1193 | -2923 | -1468 | 0.81 | -4019 | -1176 (487) | -1747 (706) | -1011 | -1912 |
| 0.002 | 1.0 | 60 | 1193 | -3820 | -2365 | 0.80 | -4788 | -1603 (487) | -2218 (706) | -1076 | -2744 |
| 0.002 | 1.0 | 80 | 1193 | -3328 | -1872 | 0.84 | -4329 | -731 (487) | -2597 (706) | -1127 | -2201 |
| 0.003 | 0.5 | 40 | 1002 | -3271 | -2049 | 0.73 | -3899 | -1531 (418) | -1740 (584) | -945 | -2326 |
| 0.003 | 0.5 | 60 | 1002 | -4526 | -3304 | 0.69 | -5190 | -2167 (418) | -2358 (584) | -1314 | -3212 |
| 0.003 | 0.5 | 80 | 1002 | -4451 | -3229 | 0.72 | -4962 | -1718 (418) | -2733 (584) | -1304 | -3147 |
| 0.003 | 1.0 | 40 | 1002 | -2923 | -1701 | 0.79 | -3859 | -1329 (418) | -1594 (584) | -907 | -2016 |
| 0.003 | 1.0 | 60 | 1002 | -4019 | -2796 | 0.76 | -4898 | -1899 (418) | -2120 (584) | -1090 | -2929 |
| 0.003 | 1.0 | 80 | 1002 | -3546 | -2324 | 0.81 | -4320 | -1170 (418) | -2376 (584) | -1152 | -2394 |

All 24 have a profit factor between 0.59 and 0.84 and an expectancy between
-0.34R and -0.07R. Best-day share and best-5%-of-trades share are n/a
everywhere (no combination has a positive net). The runner raised no flags:
every combination has at least 896 trades, nothing is too good, and no
positive combination exists to depend on one direction.

## Long / short split

Both directions lose in every combination. Summed over the 12 combinations
per market: ES longs (gap-down fades) $-24,944, shorts (gap-up
fades) $-35,477; NQ longs $-18,778, shorts
$-26,770. Shorts lose more, consistent with fading gap-ups
in a bull market, but longs lose too.

## Day counters (per market, sessions 2010-06-07..2018-12-31 = 2,192)

Stop level and F do not change them. Every session gets exactly one status
(the first rule that fails):

| market | g_thr | early close today | no prior close | no 08:30 / 08:39 bar | below threshold | already filled | signal |
|---|---|---|---|---|---|---|---|
| ES | 0.002 | 65 | 55 | 0 | 842 | 46 | 1,184 |
| ES | 0.003 | 65 | 55 | 0 | 1,166 | 10 | 896 |
| NQ | 0.002 | 65 | 55 | 0 | 760 | 119 | 1,193 |
| NQ | 0.003 | 65 | 55 | 0 | 1,022 | 48 | 1,002 |

"No prior close" days are mostly the sessions after an early close (the
previous session had no 14:55-14:59 bar) plus the first session. A gap of
0.2% or more happens on about 60% of the sessions, and few of them are
already filled by 08:39, so the strategy trades on more than half of all days.

## Yearly net of the best cell per market (1 tick)

- ES g_thr 0.003, F 0.5, stop 12 (net -$3,947, 896 trades): 2010 -171,
  2011 -901, 2012 -500, 2013 -329, 2014 -10, 2015 -420, 2016 -689, 2017 -219,
  2018 -708. Every year negative.
- NQ g_thr 0.002, F 1.0, stop 40 (net -$2,923, 1,193 trades): 2010 -69,
  2011 -582, 2012 -40, 2013 -321, 2014 -283, 2015 -995, 2016 -874, 2017 +143,
  2018 +97.

## dev_criteria output (python -m research.dev_criteria results/grid/gap_fade/20261202-235436)

```
Development pass criteria (8.57 years, 2010-06-07..2018-12-31)

[es] best region: g_thr=0.003, F=0.5, stop_level=0 (net $-3947, 896 trades)
  1 gross expectancy  $-3.18/trade  FAIL
  2 robustness        0% of combinations net > 0 (need >= 60%)  FAIL
  3 costs             net at 2 ticks $-6074  FAIL
  4 years             net without best year $-3937, best year = n/a of positive years (need <= 50%)  FAIL
  5 concentration     best 5% of trades = n/a (net <= 0) of net (need <= 50%)  FAIL
  6 frequency         104.6 trades/year (need >= 25)  PASS
  yearly net: 2010 -171, 2011 -901, 2012 -500, 2013 -329, 2014 -10, 2015 -420, 2016 -689, 2017 -219, 2018 -708

[nq] best region: g_thr=0.002, F=1.0, stop_level=0 (net $-2923, 1193 trades)
  1 gross expectancy  $-1.23/trade  FAIL
  2 robustness        0% of combinations net > 0 (need >= 60%)  FAIL
  3 costs             net at 2 ticks $-4019  FAIL
  4 years             net without best year $-3066, best year = 59% of positive years (need <= 50%)  FAIL
  5 concentration     best 5% of trades = n/a (net <= 0) of net (need <= 50%)  FAIL
  6 frequency         139.2 trades/year (need >= 25)  PASS
  yearly net: 2010 -69, 2011 -582, 2012 -40, 2013 -321, 2014 -283, 2015 -995, 2016 -874, 2017 143, 2018 97

Kill test:
  ES gross <= 0 in every combination: True
  share of combinations with net < 0 at 1 tick: es 100%, nq 100% (kill if >= 83% on every market): True
  KILLED: True

Passes development on every market: False
```

Reading notes: criterion 4 for NQ shows "best year = 59% of positive years"
because only two years are positive (2017 +143 and 2018 +97); it fails anyway,
as the net without the best year is negative. Criterion 1 fails on both
markets with no market-specific reason: the gross loss is general, not an ES
quirk.

## Kill test

- ES gross <= 0 in every combination: TRUE (all 12 negative gross).
- Net at 1 tick negative in >= 10 of 12 on both markets: TRUE (12 of 12 on
  each).
- Killed.

## Known risks, as briefed

- Costs: they did not matter in the end, because the gross is already
  negative. Fees and slippage make it worse (1 tick to 2 ticks costs another
  $500 to $3,100 per combination).
- Decay since 1987-2002: consistent with what we see; this sample shows no
  reversal at all.
- Percent gaps: the qualifying gap in points grows with the price level (a
  0.2% ES gap is about 2.6 points at 1,300 and 5.4 points at 2,700), so the
  target in ticks grows too while the stops stay fixed. The early half
  (2010-2013) and the late half (2014-2018) both lose, so this did not
  change the verdict.
- FOMC at 13:00 CT: the time exit happens at the 13:00 open, before the
  statement. Only 17 (ES) and 129 (NQ) trades reached the time exit in the
  best cells; no filter added, as briefed.

## Files changed

- strategies/gap_fade.py (new): GapFade, version 1.0.0, name and family
  "gap_fade". STATUSES and skip_counts() for the day counters.
- tests/test_gap_fade.py (new, 17 tests).
- research/dev_criteria.py (new, generic): the six criteria and the kill test
  from grid.csv and yearly.csv.
- tests/test_dev_criteria.py (new, 7 tests).
- research/run_grid.py: day-counter columns are written for every status a
  strategy lists in STATUSES and zero-filled (fill_day_counters); no other
  column or meaning changed. tests/test_run_grid.py: one new test.
- journal/backtest_runs.csv: 48 rows.
- Not touched: journal/strategy_results.xlsx, backtester, simulator,
  validation, live code, config.

## Tests (tests/test_gap_fade.py)

- test_gap_up_not_filled_sells_at_the_0840_open_with_stop_and_target
- test_time_exit_flat_at_the_1259_close_fills_at_the_1300_open
- test_time_exit_when_the_1259_bar_is_missing_uses_the_next_bar
- test_target_hit_before_the_time_exit
- test_gap_up_filled_before_0839_is_no_trade_equal_counts_as_filled
- test_gap_below_threshold_is_no_trade_and_equal_threshold_trades
- test_gap_down_mirror_buys_with_target_above
- test_previous_session_without_a_1455_1459_bar_means_no_trade (early close
  and missing data; the 14:55 bar is used when 14:59 is missing)
- test_missing_0830_or_0839_bar_means_no_trade
- test_early_close_today_or_unknown_cutoff_means_no_trade
- test_roll_between_sessions_uses_the_adjusted_gap_not_the_raw_jump
- test_changing_bars_after_the_0839_bar_does_not_change_the_decision
- test_target_rounding_half_up_and_never_zero
- test_one_signal_per_session_state_resets_and_restart_is_idempotent
- test_params_grid_and_constructor_rules
- test_replay_of_synthetic_sessions_equals_the_backtester
- test_parity_2018_nq_replay_equals_the_backtester

tests/test_dev_criteria.py: test_dev_years_is_8_57,
test_everything_passes_on_a_clean_grid, test_each_criterion_can_fail,
test_years_criterion_details, test_concentration_fails_when_net_is_not_positive,
test_kill_rules, test_report_prints_every_criterion_and_the_verdict.
tests/test_run_grid.py: test_day_counters_are_zero_filled_and_other_columns_untouched.

Full suite: 285 passed.
