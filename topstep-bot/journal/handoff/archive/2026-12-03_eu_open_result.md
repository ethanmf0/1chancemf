# Result: eu_open pre-check (gross event study, not a strategy)

Run 2026-12-03, run id 20261203-002406_eu_open. Development sessions only
(2010-06-07 to 2018-12-31). No strategy, no grid, no registration, no
validation, nothing pushed. Full test suite: 301 passed (16 new).

## Verdict

**INCONCLUSIVE.** Neither the pass bar nor a kill condition is met.

- Pass needs Q2 on one market with mean gross >= 10 ticks (ES) or >= 13 ticks
  (NQ), t >= 2 and >= 6 of 9 positive years. Q2 has t and years (ES t 5.35,
  NQ t 4.49, 8 of 9 positive years each) but not the size: ES 4.12 ticks
  (needs 10), NQ 8.42 ticks (needs 13).
- Kill needs all four cells <= 4 ticks (Q2 ES 4.12 and Q2 NQ 8.42 are above)
  or Q2 t < 1 on both markets (both are above 4). Neither holds.

As the brief says: inconclusive, reported as such, no new variations.

In plain words: there IS a gross effect, the first one in this project that
is clearly non-zero (t between 4 and 5.4 in all four cells, positive in 8 or 9
of 9 years), and the Q2 volatility filter roughly doubles it. But it is
small against micro costs: at the reference 2 ticks per side (4 round trip)
plus fees, Q1 is negative on both markets (ES -3.12, NQ -2.49 ticks per trade)
and Q2 is about break-even on ES (-0.86) and slightly positive on NQ (+1.98
ticks, about $1 per micro per trade).

## Summary per rule and market (ticks of 0.25; costs reported, not in the rules)

| rule | market | n | mean | median | sd | t | hit | pos. years | net @2 RT | net @4 RT | mean gross $/micro |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Q1 | ES (MES) | 2,186 | 1.86 | 1.00 | 18.15 | 4.79 | 51.6% | 8/9 | -1.12 | -3.12 | $2.32 |
| Q1 | NQ (MNQ) | 2,159 | 3.95 | 2.00 | 45.14 | 4.06 | 53.4% | 9/9 | -0.49 | -2.49 | $1.97 |
| Q2 | ES (MES) | 974 | 4.12 | 2.00 | 24.02 | 5.35 | 55.2% | 8/9 | 1.14 | -0.86 | $5.15 |
| Q2 | NQ (MNQ) | 1,002 | 8.42 | 4.00 | 59.31 | 4.49 | 55.9% | 8/9 | 3.98 | 1.98 | $4.21 |

Fees in ticks (round trip): MES 0.976, MNQ 2.44. Net = gross - slippage round
trip - fee. "@4 RT" is the reference (2 ticks per side overnight).

## Yearly mean gross (ticks; 2010 is June-December only)

| rule | market | 2010 | 2011 | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1 | ES | -0.04 | 1.51 | 1.28 | 1.40 | 1.83 | 4.00 | 1.94 | 0.78 | 3.18 |
| Q1 | NQ | 0.01 | 2.69 | 2.19 | 2.07 | 3.95 | 9.19 | 3.97 | 2.03 | 7.49 |
| Q2 | ES | -2.38 | 1.79 | 2.26 | 2.83 | 3.44 | 8.56 | 4.06 | 1.55 | 7.93 |
| Q2 | NQ | -3.20 | 4.18 | 2.24 | 3.63 | 5.48 | 18.24 | 9.31 | 3.86 | 18.86 |

The only negative year is the partial 2010 (Q2 ES and NQ; Q1 ES -0.04). The
size varies a lot: 2015 and 2018 (the two volatile years) are 2-4 times the
others, so the mean leans on the volatile years.

## Session counters

| | ES | NQ |
|---|---|---|
| total sessions | 2,199 | 2,199 |
| excluded | 7 | 7 |
| missing entry bar (none 22:30..22:34) | 6 | 23 |
| missing exit bar (none 02:30..02:34) | 0 | 1 |
| run of > 15 missing minutes | 0 | 9 |
| Q1 traded | 2,186 | 2,159 |
| entry used a later bar than 22:30 | 16 | 251 |
| exit used a later bar than 02:30 | 3 | 6 |
| Q2: fewer than 60 prior V values | 60 | 58 |
| Q2: no V_D (fewer than 2 evening bars) | 0 | 0 |
| Q2: filter off (V_D <= median) | 1,152 | 1,099 |
| Q2 traded | 974 | 1,002 |

The approved entry rule (first bar 22:30..22:34) kept 251 NQ sessions that
the exact-22:30 rule would have dropped.

## Context (my addition, not a criterion)

Long-only results in a bull market need a baseline. Over the development
period the back-adjusted price rose about 2.94 ticks per session on ES and
8.25 on NQ (whole sessions, all 23 hours). Q1 earns 1.86 (ES) and 3.95 (NQ)
ticks in 4 of those hours: about 63% and 48% of the whole-session drift.
That is the paper's direction (a disproportionate share of the return around
the European open), but not "the whole average return". This is a rough
comparison (first and last bar of the period), not a test.

## Files

- research/precheck_eu_open.py (new): standalone script; loads data only
  through bt.load_market (never *_holdout); refuses dates outside
  2010-06-07..2018-12-31 before reading anything.
- tests/test_precheck_eu_open.py (new, 16 tests).
- .gitignore: `~$*` (Excel lock files), in the same commit as the script.
- journal/precheck_runs.csv (new): 4 rows (Q1/Q2 x ES/NQ), family eu_open,
  2 variations, verdict INCONCLUSIVE, with run_utc and code_commit.
- Output (gitignored): results/precheck/eu_open/20261203-002406_eu_open/
  summary.csv, yearly.csv, trades.csv, report.txt.
- Not touched: journal/strategy_results.xlsx, backtester, simulator,
  validation, live code, config.

## Tests (tests/test_precheck_eu_open.py)

- test_window_crosses_midnight_and_gross_ticks
- test_monday_session_uses_sunday_2230
- test_missing_exact_bars_use_the_next_bar_within_5_minutes (counted as later bars)
- test_no_entry_or_exit_bar_within_5_minutes_is_skipped_and_counted (22:35 is too late)
- test_gap_rule_skips_only_runs_longer_than_15_minutes (15 kept, 16 skipped,
  many short quiet runs kept)
- test_excluded_sessions_are_skipped_and_counted
- test_v_d_uses_only_bars_1700_to_2229
- test_v_d_with_a_quiet_minute_uses_consecutive_bars_present
- test_trailing_median_uses_only_the_previous_60_and_is_strict (V_D not in
  its own median; equal does not trade; fewer than 60 does not trade)
- test_sessions_skipped_for_entry_or_exit_still_count_toward_the_median
- test_date_guard_refuses_2019_and_pre_2010 (no file read)
- test_the_loader_never_opens_holdout_files
- test_fee_ticks_for_micros_and_net (MES 0.976, MNQ 2.44; net at 2 and 4)
- test_stats_by_hand
- test_verdict_pass_kill_and_inconclusive (PASS, both KILL branches, two
  INCONCLUSIVE cases)
- test_journal_rows

Full suite: 301 passed.

## Known limits

- Fixed CT clock: for about 3 weeks a year US and EU daylight saving differ,
  and the window is one hour off the EU open. A DST-aligned window would be a
  third variation (not approved, not run).
- Q1 was expected to be small (2-3 ticks): it is 1.86 (ES) and 3.95 (NQ).
- Q2's filter (evening 17:00-22:29 realised volatility above its 60-session
  median) is our version of the paper's claim, not its definition.
- The data overlaps the paper's (2004-2018), so this confirms rather than
  tests it; 2019-2022 stays the fresh test.
- Bug found and fixed while testing (before the run): the minute timestamps
  were first computed with a unit assumption; they now use a Timedelta
  division, and the gap test proves the 15/16-minute boundary.

## Engine note (from the plan, unchanged)

A later eu_open strategy can enter through the normal engine: it signals at
the 22:29 close and fills at the next bar open; the exit is a flat signal at
the 02:29 close. Inside the window, gaps over 15 minutes occur on 0 ES and 9
NQ sessions (the engine would cancel those entries).
