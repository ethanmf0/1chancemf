# Plan: research/precheck_eu_open.py (eu_open gross pre-check)

Status: PLAN ONLY, nothing built. Waiting for approval and answers to the
questions in section 6. Brief: journal/handoff/review.md (2026-12-03).
A standalone event study: not a Strategy, no run_grid, no backtester run, no
changes to the backtester, simulator, validation or live code.

## 1. What I checked in the data first (dev period, both markets)

These numbers change what the rules do, so they come before the build:

- Bars exist only for minutes with trades. Overnight, especially on NQ, many
  minutes have no bar. That is not missing data; it is a quiet minute.
- Window 22:30 (D-1) to 02:30 (D) has 240 one-minute slots:
  - ES: median 238 bars present; 674 of 2,186 sessions (31%) miss more than 5.
  - NQ: median 209 bars present; 1,758 of 2,186 sessions (80%) miss more than 5.
  The brief's "more than 5 missing bars: skip" would therefore drop most NQ
  sessions and keep the busy nights, which overlaps with what the Q2
  volatility filter selects. See question 1.
- Longest run of missing minutes inside the window: ES at most 8 (never over
  15); NQ over 15 on only 13 sessions (max 31).
- Exact 22:30 bar missing: ES 16 sessions, NQ 274. A bar between 22:30 and
  22:35 exists on 2,186 (ES) and 2,178 (NQ) sessions. Exact 02:30 bar
  missing: ES 3, NQ 10. See question 2.
- Monday sessions: the 22:30 bar is on Sunday (432 ES Monday sessions
  checked), as the brief says.
- No session has more than one adj_offset value, so inside one session the
  point-in-time adjusted price equals the raw price. Entry, exit and V_D all
  sit inside one session, so they are computed on that session's prices
  (point-in-time adjusted = raw). No roll can fall inside the window.
- Excluded sessions in the dev period: 7 per market.

Engine note (asked for in the brief): nothing blocks a later eu_open strategy
from entering at 22:30 through the normal engine. entry_allowed only needs
t < cutoff (15:00 of D) and no gap over 15 minutes before the fill bar: inside
the window that gap never happens on ES and on 13 NQ sessions only. One thing
to know: the engine fills at the NEXT bar's open, so a strategy has to signal
on the 22:29 bar close to fill at 22:30 (and the 22:29 bar has to exist; with
quiet minutes it may not). The exit at 02:30 would be a flat signal at the
02:29 close, filled at the next bar open. That is a strategy design point for
later, not an engine change.

## 2. Script: research/precheck_eu_open.py

`python -m research.precheck_eu_open [--start 2010-06-07 --end 2018-12-31]`

- Loads data/processed/{es,nq}_1m_front.parquet and {es,nq}_sessions.parquet
  only (never *_holdout). Refuses an end after 2018-12-31 or a start before
  2010-06-07 before opening any file. Drops excluded sessions (counted).
- Per session D (Globex session date): entry = open of the 22:30 CT bar on
  the previous calendar day (Sunday for Monday), exit = open of the 02:30 CT
  bar on day D. Gross ticks = (exit - entry) / 0.25.
- Skip rules (counted separately): missing entry bar, missing exit bar, too
  many missing bars (rule per question 1).
- V_D = sqrt(sum of squared log returns of consecutive bar closes, for bars
  with time 17:00..22:29 CT on day D-1). Consecutive = consecutive bars
  present (a quiet minute makes one return span two minutes). V_D needs at
  least 2 bars, else V_D is missing.
- Q1: every valid session (entry, exit and gap rules pass).
- Q2: Q1 sessions where V_D > median(V of the previous 60 sessions with a
  V value), strictly greater; V_D itself is not in the median. Fewer than 60
  prior V values: no trade (counted). "Previous sessions with a V value"
  include sessions skipped for entry/exit reasons, because V_D is known at
  22:29 whatever happens later (question 3).
- Costs (reported only): fees MES 1.22 / 1.25 = 0.976 ticks round trip,
  MNQ 1.22 / 0.50 = 2.44 ticks, both from config/contracts.yaml
  (fee_per_side x 2 / tick value). Net ticks at 2 and 4 ticks of round-trip
  slippage. Gross $ per micro = ticks x tick value (MES $1.25, MNQ $0.50).
- Statistics per rule and market: count, mean, median, sd (sample, ddof=1),
  t = mean / (sd / sqrt(n)), hit rate (gross > 0), mean gross per year
  2010..2018 (year of the session date) and the number of positive years,
  mean net at 2 and 4 ticks round trip, mean gross $ per micro.
- Session counters per market: total, excluded, missing entry bar, missing
  exit bar, too many missing bars, Q2: no 60-session history, Q2: filter off,
  traded (Q1 and Q2).
- Verdict, fixed before running:
  PASS if Q2 on at least one market has mean gross >= 2 x reference
  round-trip cost (ES >= 10, NQ >= 13 ticks), t >= 2 and a positive mean in
  >= 6 of 9 years. KILL if all four cells have mean gross <= 4 ticks, or Q2
  has t < 1 on both markets. Otherwise INCONCLUSIVE. (PASS and KILL cannot
  both hold: each KILL branch makes PASS impossible.) The thresholds 10 and 13
  are the brief's (2 x (4 slippage + fee) rounded up: ES 2 x 4.976 = 9.95,
  NQ 2 x 6.44 = 12.88).
- Output: results/precheck/eu_open/<run_id>/summary.csv, yearly.csv,
  trades.csv (one row per Q1 session with V_D, the median, the Q2 flag),
  report.txt. Appends 4 rows (Q1/Q2 x ES/NQ) to journal/precheck_runs.csv:
  run_id, run_utc, family (eu_open), variation (Q1 / Q2), market, n,
  mean_gross_ticks, t, positive_years, verdict, code_commit. (run_utc and
  code_commit added for provenance, like backtest_runs.csv.)
- The report states that Q2's filter is our version of the paper's claim,
  not its definition, and lists the known limits (fixed CT clock vs EU
  daylight saving; Rule 1 expected small).

The code is written as pure functions over a DataFrame (session table,
window, V_D, rolling median, stats, costs, verdict), so the tests run on
synthetic bars without the data files.

## 3. Tests: tests/test_precheck_eu_open.py (synthetic, hand-checkable)

- Window crosses midnight: entry at 22:30 on D-1, exit at 02:30 on D;
  Monday uses Sunday 22:30.
- Gross ticks on a hand-made session.
- Missing 22:30 bar, missing 02:30 bar, and the missing-bars rule: skipped
  and counted.
- V_D on a hand-made series (squared log returns summed by hand); bars after
  22:29 and before 17:00 are not used.
- Trailing median: only the previous 60 values (V_D excluded); strict >;
  equal to the median does not trade; fewer than 60: no trade.
- Excluded sessions skipped and counted.
- Date guard: a 2019 end and a pre-2010-06-07 start are refused before any
  file is read; the loader never builds a *_holdout path (checked with a
  patched reader).
- Costs: MES 0.976 and MNQ 2.44 fee ticks; net at 2 and 4 ticks.
- Statistics: t-stat, hit rate, yearly means and positive-year count by hand.
- Verdict: a PASS, a KILL (both branches) and an INCONCLUSIVE case.
- Journal row format (written to a temp path).

## 4. Files

New: research/precheck_eu_open.py, tests/test_precheck_eu_open.py,
journal/precheck_runs.csv (created by the run), journal/handoff/result.md.
Nothing else changes.

## 5. Not looks

Q1 and Q2 are logged as 2 variations of family eu_open in
journal/precheck_runs.csv. Nothing is registered; no validation.

## 6. Questions

1. Missing-bars rule. "More than 5 missing one-minute bars between 22:30 and
   02:30" would skip 31% of ES and 80% of NQ sessions, because quiet minutes
   have no bar. Options:
   (a) recommended: skip only if a run of missing minutes inside the window
       is longer than 15 (the engine's max fill gap): skips 0 ES and 13 NQ
       sessions;
   (b) keep "more than 5 missing in total" as written (NQ keeps about 430
       sessions, mostly busy nights);
   (c) another threshold.
2. Missing exact 22:30 / 02:30 bar (ES 16 / 3, NQ 274 / 10 sessions). Keep
   "skip" as written (my default), or use the first bar within 5 minutes after
   (22:30..22:35 / 02:30..02:35)? Skipping is simple and the counts are small
   except NQ entry (12%).
3. Q2 history: count every session that has a V_D value as "valid" for the
   60-session median, including sessions skipped for entry/exit reasons (my
   plan), or only Q1-valid sessions?
4. journal/precheck_runs.csv: OK to add run_utc and code_commit columns to the
   ones listed?

Side note: journal/~$strategy_results.xlsx is an Excel lock file (the workbook
is open). I will not commit it; you may want it in .gitignore.
