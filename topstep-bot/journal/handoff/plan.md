# Plan: strategies/gap_fade.py (gap_fade 1.0.0, family gap_rev)

Status: PLAN ONLY, nothing built. Waiting for approval and answers to the
questions in section 7. Brief: journal/handoff/review.md (2026-12-02).
Pattern: mkt_intraday_mom (bar indices, adjusted prices) plus orb_tr
(per-session status counters, cutoff field), run through research/run_grid.py.
No backtester, simulator, validation or live changes.

## 1. Strategy: strategies/gap_fade.py

Class `GapFade`, name "gap_fade", version "1.0.0", constructor
`(g_thr=0.002, F=0.5, stop_level=1, market="es", stop_ticks=None)`.
Stops by stop_level 0..2: ES 12/16/24, NQ 40/60/80 ticks; an explicit
stop_ticks wins (G4). params() = {g_thr, F, market, stop_level, stop_ticks};
param_grid() = {g_thr: [0.002, 0.003], F: [0.5, 1.0], stop_level: [0, 1, 2]}.
Bad values are refused (g_thr <= 0, F <= 0, unknown market or level).

State (indices only, read from ctx.adj_* at decision time, as in
mkt_intraday_mom):
- per session: `ref` = index of the last bar with ct_minute 895..899 (the
  latest wins); `open_i` = index of the 08:30 bar (ct 510); running
  min adjusted low / max adjusted high over bars 510..519 are NOT stored as
  prices: at 08:39 the strategy scans the indices it recorded for 510..519
  (at most 10) and reads ctx.adj_low / adj_high then, on today's basis.
- `prev_ref`: the previous session's `ref` (None if it had no bar in
  895..899), moved over when a new session starts. The previous session is
  the previous session the strategy saw (excluded sessions never reach it).
- idempotent session start for the same date (mid-session restart), as in
  the other two strategies.

Decision at the close of the 08:39 bar (ct 519), when flat, checked in this
order (the first failure is the day's status for the counters):
1. early_close: ctx.cutoff_ct_minute is None or < 900.
2. no_prior_close: prev_ref is None.
3. no_open_bar: no 08:30 bar or no 08:39 bar (a missing 08:39 bar means
   ct 519 never arrives; the status is set at session end).
4. below_threshold: |G| < g_thr, with G = (adj_open[08:30] - PC) / PC and
   PC = adj_close[prev_ref]. G == 0 counts here.
5. already_filled: gap up and min adj_low of bars 510..519 <= PC, or gap
   down and max adj_high of bars 510..519 >= PC ("still above / below PC"
   means strictly). Bars missing inside 511..518 are skipped: the bars present
   are used.
6. signal: gap up sells, gap down buys. Signal(side, 1, stop_ticks,
   target_ticks), target_ticks = max(1, round_half_up(F * |adj_close[519] -
   PC| / tick_size)), tick_size from ctx. The engine fills at the next open
   (08:40) and measures stop and target from the fill.

Time exit: while in a position, the first bar with ct_minute >= 779 (the
12:59 bar, or the next bar present if it is missing; see question 2) returns
Signal("flat"); the engine fills it at the next open (13:00). Stop-first and
the 15:00 flatten are the engine's.

One signal per session, decided only at ct 519.

Rolls: no roll-day skip needed. The roll takes effect at the session's
first bar; at 08:39 the previous session's 15:00 reference is read from
adj_close on today's basis, and today's bars are on the current contract
(adjusted == raw). A test proves the gap is the adjusted one, not the raw jump.

Status counters: skip_counts() as in orb_tr (early_close, no_prior_close,
no_open_bar, below_threshold, already_filled, signal). run_grid already
writes them as days_* columns; I will make it write every status column for
every row, including zeros, so the table never has blanks.

## 2. Tests: tests/test_gap_fade.py (synthetic, hand-checkable)

- gap up >= g_thr and not filled: sell at the 08:40 open (+ slippage),
  stop_ticks and target_ticks as computed by hand (through run_backtest:
  stop_price and target_price checked).
- gap up but a low touches PC before 08:39 (equal counts as filled): no trade.
- gap below g_thr (and exactly at g_thr trades: >=).
- gap down mirror: buy, target above.
- time exit: flat at the 12:59 close, filled at the 13:00 open (exit
  reason "signal", exit 13:00); and the missing-12:59-bar case (question 2).
- previous session without a 895..899 bar (early close and missing data):
  no trade; 14:55 bar used when 14:59 is missing; missing 08:30 bar and
  missing 08:39 bar: no trade.
- early-close TODAY (cutoff < 900) and unknown cutoff (None): no trade.
- roll between sessions: gap from adjusted prices; the raw jump would be a
  large gap and is not used.
- look-ahead: changing every bar after the 08:39 bar (and later sessions)
  leaves the decision unchanged.
- target rounding: tiny distance gives 1 tick, never 0; half-up rounding.
- one signal per session; state resets; idempotent restart; skip_counts.
- params()/param_grid(), stop mapping per market, stop_ticks override,
  rebuild through bt.load_strategy, bad values refused.
- parity: synthetic replay and NQ 2018 replay through live/run_bot with
  relaxed limits equal the backtester (targets and the flat exit included).

## 3. Grid run

`python -m research.run_grid --strategy gap_fade`: 24 combinations at 1 tick
and again at 2 ticks, 48 rows in journal/backtest_runs.csv, output in
results/grid/gap_fade/<run_id>/. Development dates only (the runner refuses
anything else). Same columns as orb_tr plus the day counters.

## 4. Pass criteria evaluation (fixed now, before running)

A small script, research/dev_criteria.py, reads grid.csv and yearly.csv of a
run and prints each criterion with PASS/FAIL and the numbers, per market. It
is generic (no gap_fade code) and has its own tests. My reading of the
criteria (please confirm or correct, question 1):

- "Best region" = per market, the single combination with the highest net
  at 1 tick. Criteria 1, 3, 4, 5, 6 are judged on it. The same numbers are
  also listed for every combination, so a lucky cell is visible.
1. Gross: gross expectancy (gross $ / trades) > 0 in the best region, for
   ES and for NQ.
2. Robustness: net > 0 at 1 tick in >= 60% of the 12 combinations
   (>= 8 of 12), per market.
3. Costs: net at 2 ticks > 0 in the best region.
4. Years: net minus the best single year > 0, and the best year <= 50% of
   the sum of the positive years' nets.
5. Concentration: best 5% of trades <= 50% of net (only defined when net
   > 0; a negative net fails).
6. Frequency: trades / number of years >= 25, with 2010 counted as 0.57 of
   a year (June 7 to December 31), so 8.57 years: >= 215 trades.
Kill: ES gross <= 0 in all 12 combinations, or net at 1 tick < 0 in >= 10 of
12 combinations on BOTH markets.

The result reports each criterion per market and the kill test, and says
"passes development" only if every criterion passes on both markets (or one
market fails with a stated reason under criterion 1). Registration stays a
Build chat decision.

## 5. Files

New: strategies/gap_fade.py, tests/test_gap_fade.py, research/dev_criteria.py,
tests/test_dev_criteria.py, journal/handoff/result.md.
Changed: research/run_grid.py (status columns written with zeros; nothing
else), journal/backtest_runs.csv (48 rows).
Not touched: journal/strategy_results.xlsx (yours, untracked).

## 6. Notes

- Percent gaps: a 0.2% gap is about 8 ES points at 1,000 and 22 points at
  2,800, so the target in ticks grows with the price level and the fixed-tick
  stops are relatively tighter late in the sample. Reported, not adjusted
  (that would be a new idea).
- Family: the registry's "family" column is filled from strategy.name, so a
  later registration would record family "gap_fade", not "gap_rev". No
  change now (no registration this round); flagging it for that day.
- FOMC at 13:00 CT: no filter, as the brief says.

## 7. Questions

1. Pass criteria reading (section 4): is "best region" the single best
   cell by net at 1 tick per market? Is criterion 4's "total positive net"
   the sum of the positive years? Is 2010 counted as part of a year for
   criterion 6?
2. Time exit when the 12:59 bar is missing: flat at the first bar at or
   after 12:59 (my plan), or no time exit that day (then only stop, target or
   the 15:00 flatten)?
3. Target rounding: round half up (12.5 ticks -> 13). OK?
4. Gap fill "still above PC": strict (a low equal to PC counts as filled).
   OK?
