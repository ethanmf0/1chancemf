# Result: mkt_intraday_mom 1.0.0, development grid

Built and run 2026-12-02. Development period only (2010-06-07 to 2018-12-31).
No validation run, no registration, nothing pushed. Full test suite: 229 passed
(28 new).

## Short answer

None of the 48 combinations has a usable edge, and none is worth registering.
47 of 48 lose money at the standard 1 tick of slippage. The only positive ones
are NQ variant B with T=1.0 and stop 60 or 80 ticks (net +$350 over 437 trades,
profit factor 1.10), and they turn negative at 2 ticks of slippage. Their profit
is concentrated: 78% of it comes from one day and the best 5% of trades make
580% of it, and 2018 alone is +$1,063 while 2010-2017 sum to -$713. That is
noise-level, not a result.

The stop-and-report conditions did not trip: every grid point has at least 382
trades, nothing looks too good (best expectancy +0.027R, best profit factor
1.10), and variant B with T=0 loses in every year on ES, and on NQ it is positive
only in 2015 (stops 60 and 80, +$92 and +$124) and in 2018 (stops 40, 60 and 80,
up to +$825), so there is no big edge in a flat year.

## Counting the runs (for the Bonferroni family count)

48 parameter combinations were tried: 2 variants x 3 T x 4 stop levels x 2
markets. The other 48 rows in journal/backtest_runs.csv are the SAME 48
combinations again at 2-tick slippage (slippage_ticks = 2), not new
combinations. 96 rows in total. The run ids start with 20261202-221741 and end
in _sl1 or _sl2.

## Files changed

- strategies/mkt_intraday_mom.py (new): class MktIntradayMom, version 1.0.0.
- tests/test_mkt_intraday_mom.py (new, 22 tests).
- research/run_mom_grid.py (new): the grid runner. Uses only the backtester's
  public functions (load_market, prepare, run_prepared, append_journal,
  git_state, default_engine_config, load_contract). Refuses any end date after
  2018-12-31 before loading data. Output: results/mom_grid/20261202-221741/
  grid.csv, yearly.csv, summary.txt (results/ is gitignored).
- tests/test_run_mom_grid.py (new, 6 tests).
- live/api_client.py: one note line (30-session warm-up).
- journal/backlog.md: the same warm-up note.
- journal/backtest_runs.csv: the 96 rows.
- Not touched: backtester, topstep_sim, validation, live code, config.

## Tests (tests/test_mkt_intraday_mom.py)

- test_the_only_signal_is_at_the_1429_close_and_it_fills_at_the_1430_open
  (also: stop attached, no target, exit at the 15:00 cutoff)
- test_signal_carries_the_stop_and_no_target_and_one_contract
- test_the_decision_uses_no_bar_after_1429 (A and B; look-ahead: every bar
  after 14:29 changed and extra sessions added, decision identical)
- test_variant_a_uses_the_previous_15_00_reference_variant_b_uses_the_0830_open
- test_returns_use_adjusted_prices_across_a_roll (proves a price stored earlier
  would give a different, wrong return: the test you asked to keep)
- test_the_volatility_window_is_on_adjusted_prices_across_a_roll
- test_filter_threshold_and_t_zero
- test_filter_is_on_the_absolute_return_and_short_side
- test_zero_signal_is_no_trade
- test_fewer_than_20_prior_returns_means_no_trade_even_with_t_zero
- test_missing_references_inside_the_window_lenient_but_capped_at_30_sessions
  (both cases: 20 valid returns found inside 30 sessions; fewer than 20 inside
  30 sessions, older valid ones ignored)
- test_missing_1429_bar_means_no_trade
- test_variant_b_needs_the_exact_0830_bar
- test_the_15_00_reference_may_be_up_to_5_minutes_back_not_more
- test_early_close_session_never_trades
- test_a_repeated_session_start_is_idempotent
- test_without_prior_sessions_there_is_no_trade
- test_params_grid_and_constructor_rules
- test_replay_of_synthetic_sessions_equals_the_backtester
- test_parity_2018_nq_replay_equals_the_backtester[A] and [B] (real NQ 2018
  data, relaxed limits, T=0.5: same trades as the backtester)

tests/test_run_mom_grid.py: grid is 48 combinations, dates after 2018-12-31
refused (also before any data is loaded), best-5%-share and best-day-share
helpers, yearly sums, stop-and-report flags.

## The 48 runs (1 tick slippage; last column is the same run at 2 ticks)

best-day share is shown only when net profit is positive.

| mkt | var | T | stop (ticks) | trades | net $ | exp R | PF | max DD $ | best-day share | net @2 ticks $ |
|---|---|---|---|---|---|---|---|---|---|---|
| es | A | 0 | 8 | 2026 | -8590 | -0.424 | 0.45 | 8618 | n/a (net<0) | -13558 |
| es | A | 0 | 12 | 2026 | -8070 | -0.266 | 0.52 | 8098 | n/a (net<0) | -13137 |
| es | A | 0 | 16 | 2026 | -7227 | -0.178 | 0.58 | 7254 | n/a (net<0) | -12573 |
| es | A | 0 | 24 | 2026 | -6592 | -0.108 | 0.62 | 6619 | n/a (net<0) | -11672 |
| es | A | 0.5 | 8 | 1139 | -4805 | -0.422 | 0.47 | 4805 | n/a (net<0) | -7766 |
| es | A | 0.5 | 12 | 1139 | -4547 | -0.266 | 0.54 | 4547 | n/a (net<0) | -7447 |
| es | A | 0.5 | 16 | 1139 | -3725 | -0.164 | 0.63 | 3725 | n/a (net<0) | -6821 |
| es | A | 0.5 | 24 | 1139 | -3095 | -0.091 | 0.69 | 3095 | n/a (net<0) | -5965 |
| es | A | 1 | 8 | 561 | -1809 | -0.323 | 0.59 | 1844 | n/a (net<0) | -3391 |
| es | A | 1 | 12 | 561 | -1687 | -0.200 | 0.65 | 1748 | n/a (net<0) | -3057 |
| es | A | 1 | 16 | 561 | -1247 | -0.111 | 0.75 | 1327 | n/a (net<0) | -2642 |
| es | A | 1 | 24 | 561 | -938 | -0.056 | 0.82 | 1127 | n/a (net<0) | -2319 |
| es | B | 0 | 8 | 2072 | -8184 | -0.395 | 0.49 | 8338 | n/a (net<0) | -13444 |
| es | B | 0 | 12 | 2072 | -7495 | -0.241 | 0.56 | 7689 | n/a (net<0) | -12593 |
| es | B | 0 | 16 | 2072 | -6577 | -0.159 | 0.62 | 6799 | n/a (net<0) | -11913 |
| es | B | 0 | 24 | 2072 | -6250 | -0.101 | 0.65 | 6352 | n/a (net<0) | -11439 |
| es | B | 0.5 | 8 | 967 | -3713 | -0.384 | 0.52 | 3898 | n/a (net<0) | -6025 |
| es | B | 0.5 | 12 | 967 | -3333 | -0.230 | 0.61 | 3592 | n/a (net<0) | -5685 |
| es | B | 0.5 | 16 | 967 | -2520 | -0.130 | 0.70 | 2891 | n/a (net<0) | -5018 |
| es | B | 0.5 | 24 | 967 | -2086 | -0.072 | 0.76 | 2561 | n/a (net<0) | -4515 |
| es | B | 1 | 8 | 382 | -1531 | -0.401 | 0.52 | 1730 | n/a (net<0) | -2397 |
| es | B | 1 | 12 | 382 | -1340 | -0.234 | 0.63 | 1549 | n/a (net<0) | -2226 |
| es | B | 1 | 16 | 382 | -779 | -0.102 | 0.79 | 1122 | n/a (net<0) | -1706 |
| es | B | 1 | 24 | 382 | -431 | -0.038 | 0.88 | 883 | n/a (net<0) | -1454 |
| nq | A | 0 | 24 | 2046 | -4477 | -0.182 | 0.66 | 4637 | n/a (net<0) | -6512 |
| nq | A | 0 | 40 | 2046 | -3935 | -0.096 | 0.73 | 4144 | n/a (net<0) | -6226 |
| nq | A | 0 | 60 | 2046 | -2985 | -0.049 | 0.80 | 3608 | n/a (net<0) | -4955 |
| nq | A | 0 | 80 | 2046 | -3178 | -0.039 | 0.79 | 3514 | n/a (net<0) | -5181 |
| nq | A | 0.5 | 24 | 1133 | -2655 | -0.195 | 0.65 | 2784 | n/a (net<0) | -3817 |
| nq | A | 0.5 | 40 | 1133 | -1895 | -0.084 | 0.77 | 2535 | n/a (net<0) | -3196 |
| nq | A | 0.5 | 60 | 1133 | -1172 | -0.034 | 0.86 | 2189 | n/a (net<0) | -2261 |
| nq | A | 0.5 | 80 | 1133 | -1200 | -0.026 | 0.86 | 2119 | n/a (net<0) | -2306 |
| nq | A | 1 | 24 | 583 | -909 | -0.130 | 0.76 | 1195 | n/a (net<0) | -1496 |
| nq | A | 1 | 40 | 583 | -534 | -0.046 | 0.88 | 1088 | n/a (net<0) | -1195 |
| nq | A | 1 | 60 | 583 | -111 | -0.006 | 0.98 | 899 | n/a (net<0) | -670 |
| nq | A | 1 | 80 | 583 | -79 | -0.003 | 0.98 | 863 | n/a (net<0) | -644 |
| nq | B | 0 | 24 | 2098 | -4366 | -0.173 | 0.68 | 4837 | n/a (net<0) | -6479 |
| nq | B | 0 | 40 | 2098 | -3586 | -0.085 | 0.76 | 4152 | n/a (net<0) | -5854 |
| nq | B | 0 | 60 | 2098 | -2627 | -0.042 | 0.82 | 3496 | n/a (net<0) | -4672 |
| nq | B | 0 | 80 | 2098 | -2894 | -0.034 | 0.81 | 3488 | n/a (net<0) | -4945 |
| nq | B | 0.5 | 24 | 1019 | -1652 | -0.135 | 0.76 | 2368 | n/a (net<0) | -2674 |
| nq | B | 0.5 | 40 | 1019 | -966 | -0.047 | 0.87 | 2166 | n/a (net<0) | -2092 |
| nq | B | 0.5 | 60 | 1019 | -615 | -0.020 | 0.92 | 2129 | n/a (net<0) | -1586 |
| nq | B | 0.5 | 80 | 1019 | -605 | -0.015 | 0.92 | 2052 | n/a (net<0) | -1600 |
| nq | B | 1 | 24 | 437 | -814 | -0.155 | 0.74 | 1213 | n/a (net<0) | -1218 |
| nq | B | 1 | 40 | 437 | -23 | -0.003 | 0.99 | 828 | n/a (net<0) | -487 |
| nq | B | 1 | 60 | 437 | 350 | 0.027 | 1.10 | 743 | 78% | -63 |
| nq | B | 1 | 80 | 437 | 350 | 0.020 | 1.10 | 736 | 78% | -74 |

## Why it loses

Costs explain part of it, but the signal itself does not make money before
costs. Gross P&L before fees and slippage, three examples (1 tick slippage):
ES A T=0 stop 12: gross -$5,599 on 2,026 trades (fees $2,472, slippage $5,065);
ES B T=0: gross -$4,968; NQ A T=0: gross -$1,438. Only NQ B T=1.0 stop 60 has a
positive gross (+$883) and costs ($970) take it down to +$350. I did not test
the reversed direction: that would be tuning around a result, and the
brief says not to.

## Best 3 grid points per market (a description, not a selection)

Ranked by net $ at 1 tick. Net by year, 2010-2018 (trades per year in brackets):

- ES B T=1.0 stop 24: net -$431, best 5% of trades share n/a (net is negative).
  2010 -173 (17), 2011 -286 (49), 2012 +81 (42), 2013 +56 (41), 2014 -251 (53),
  2015 +64 (41), 2016 -235 (42), 2017 -111 (40), 2018 +424 (57).
- ES B T=1.0 stop 16: net -$779. 2010 -182 (17), 2011 -326 (49), 2012 +65 (42),
  2013 +37 (41), 2014 -340 (53), 2015 +21 (41), 2016 -244 (42), 2017 -146 (40),
  2018 +335 (57).
- ES A T=1.0 stop 24: net -$938, 561 trades. 2010 -228 (25), 2011 -175 (71),
  2012 +127 (60), 2013 +128 (59), 2014 -245 (73), 2015 -178 (68), 2016 -434 (68),
  2017 -106 (55), 2018 +174 (82).
- NQ B T=1.0 stop 80: net +$350, best 5% of trades = 580% of profit.
  2010 -20 (20), 2011 -296 (55), 2012 +41 (52), 2013 -84 (53), 2014 -87 (58),
  2015 +71 (49), 2016 -134 (43), 2017 -205 (45), 2018 +1,063 (62).
- NQ B T=1.0 stop 60: net +$350, same trades, best 5% = 580%.
  2018 +1,077 (62); 2010-2017 sum -$727.
- NQ B T=1.0 stop 40: net -$23. 2018 +789 (62); 2010-2017 sum -$812.

(The full per-year numbers for all 48 are in yearly.csv; trades per year are
17-82 for the T=1.0 points.) The pattern: the only positive result depends on
one year (2018) and on a handful of trades.

## Decision for you and the Research chat

Which versions to register: I see none. Reasons: negative or near zero before
costs, negative at 2 ticks everywhere, and the one positive point rests on 2018
and a few trades. Registering any of them would spend a Bonferroni look on a
result that costs would erase. If the family is worth another try, that is a
new hypothesis decision (for example the direction, the hold time or the entry
time), and it has to come from you, not from tuning on these numbers.

## Things I decided that you should check

1. 15:00 reference tolerance. "Within 5 minutes" is implemented as ct_minute
   895..899 (the 14:55 bar through the 14:59 bar), as in the plan. A 14:54 bar
   is not accepted.
2. stop_level and stop_ticks. params() records market, stop_level and the
   resolved stop_ticks, as agreed. The constructor takes both, and an explicit
   stop_ticks wins over stop_level. Consequence for later: validation's
   make_strategy merges overrides into the registered params, so a G6 grid on
   stop_level would be ignored (the registered stop_ticks wins), while G4
   (stop_ticks) works. For G6 pass a per-market grid with --grid on stop_ticks
   (ES 8/12/16/24, NQ 24/40/60/80) or change this. For the registry
   sensitivity: stop_ticks min/max ES 4-40, NQ 12-120.
3. The strategy needs the prior sessions replayed before trading. The first 21
   sessions after any start cannot trade (20 returns need 21 references). The
   bot's mid-session resume only replays the current session, so live needs the
   30-session warm-up (noted in live/api_client.py and journal/backlog.md).
4. Variant A on a Monday measures from Friday's 15:00, so it includes the
   weekend.
5. last_eval on the strategy (signal return and volatility of the last
   decision) is kept only so tests can check the numbers.
6. results/ is gitignored, so grid.csv, yearly.csv and summary.txt live only on
   this computer.
