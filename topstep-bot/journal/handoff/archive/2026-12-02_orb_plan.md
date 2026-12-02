# Plan: strategies/orb_tr.py (family orb_tr) and research/run_grid.py

Status: PLAN ONLY, nothing built. Waiting for approval and answers to the
questions in section 6. Brief: journal/handoff/review.md (2026-12-02, timely
opening range breakout). Read: CLAUDE.md, docs/BUILD_GUIDE.md,
journal/backlog.md, strategies/mkt_intraday_mom.py, research/run_mom_grid.py,
and the sessions data (for the early-close question below).

## 1. Strategy: strategies/orb_tr.py

One class `OrbTr`, name "orb_tr", version "1.0.0", constructor
`(P=5, stop_level=1, market="es", stop_ticks=None, early_close_dates=None)`.
Same stop scheme as mkt_intraday_mom: ES 8/12/16/24, NQ 24/40/60/80 ticks;
an explicit stop_ticks wins (for G4 later). params() = {P, market,
stop_level, stop_ticks}; param_grid() = {P: [1, 2, 5, 10, 15],
stop_level: [0, 1, 2, 3]}. The stop table is copied into orb_tr.py (a
four-line constant), so mkt_intraday_mom is not touched.

Per-session state, reset in on_session_start (and idempotent for the same
date, as in mkt_intraday_mom, so a mid-session restart works):
- `have_open`: the 08:30 bar (ct 510) was seen.
- `hi`, `lo`: max high / min low of the window bars present,
  ct 510 .. 510+P-1. Raw prices (ctx.high / ctx.low), all inside one session.
- `done`: a signal was already given this session.

on_bar:
- ct in the window: update hi/lo (only if the 08:30 bar was seen; a window
  bar without the 08:30 bar means no trade that day).
- 510+P <= ct <= 869, not done, have_open, hi > lo, session not an early
  close: close > hi gives "buy", close < lo gives "sell"; a close equal to the
  boundary is not a break. Set done on the FIRST break, so the other side
  later never signals.
- Signal("buy"/"sell", 1, stop_ticks, None). The backtester fills at the next
  open, the 15:00 cutoff is the exit.
- Bars before 08:30 (the overnight part of the session) are ignored.
- If the backtester cancels the entry (a data gap over 15 minutes after the
  signal bar), there is no second signal that day: one signal per session.

No look-ahead: the decision at a bar uses only bars up to that bar's close
of the same session.

## 2. Early-close sessions (rule 7) needs your decision

The strategy cannot see the session's cutoff: BarContext has no cutoff field,
and the brief forbids backtester changes. Unlike mkt_intraday_mom this
matters: on early-close days that end at 10:29, 11:59 or 12:14 CT, a break
can happen before the close, and the backtester would enter and flatten at
the early cutoff, breaking rule 7.

In 2010-06-07..2018-12-31 the sessions data has 228 closed_at_end sessions
per market, but most end at 15:14/15:15 CT (the old 15:15 equity close), whose
cutoff stays at 15:00, so they are normal days for us. The real early closes
(cutoff before 15:00) are about 60-65 per market: last bars at 08:14, 08:29,
10:29, 11:59, 12:00, 12:14, 12:15.

Options:
(a) Recommended. The strategy gets a calendar of early-close dates. Default:
    read data/processed/{market}_sessions.parquet (dev file only, never
    *_holdout) and take sessions with closed_at_end and a cutoff before
    15:00, using the backtester's own rule (last bar + 1 minute minus the
    5-minute early-close buffer < 15:00). Tests pass the dates directly
    (`early_close_dates=`). Not in params(). No look-ahead: exchange holiday
    schedules are published in advance. Live will need the same calendar
    (the existing open item calendar_file in config/live.yaml).
(b) Add the session cutoff to BarContext (a backtester and live change: not
    allowed by the brief without your OK).
(c) Accept that early-close days may trade (breaks rule 7; not recommended).

## 3. Tests: tests/test_orb_tr.py (synthetic bars, hand-checkable)

1. Window and range for P = 1 and P = 5 (hand-built highs/lows).
2. Missing 08:30 bar: no trade. Zero range (hi == lo): no trade. Missing bars
   inside a P = 5 window: range from the bars present.
3. The first close above hi buys, the first below lo sells; a close exactly at
   the boundary is not a break; one signal per session even when price later
   breaks the other side.
4. No signal after the 14:29 close (a break at 14:30+ is ignored); a break
   inside the window is not a signal (it only widens the range).
5. Through run_backtest: entry at the next bar open (+1 tick slippage); stop
   attached at stop_ticks; no target; exit at the 15:00 cutoff.
6. Look-ahead: change every bar after the signal bar (and add sessions); the
   signal is identical.
7. Early-close date skipped (with option (a)); state resets each session (a
   break on day 1 does not block day 2; the range of day 1 does not leak).
8. A repeated on_session_start for the same date is idempotent.
9. params()/param_grid(), the stop_level mapping per market, stop_ticks
   override, rebuild through bt.load_strategy, bad arguments refused.
10. Parity: replay 2018 NQ through live/run_bot with relaxed limits equals
    the backtester (one P, e.g. P = 5, stop_level 1), plus a synthetic replay
    parity test.

## 4. Grid runner: research/run_grid.py (generalised)

`python -m research.run_grid --strategy orb_tr` (and `--strategy
mkt_intraday_mom`). It:
- loads the strategy class through bt.load_strategy's module rule, takes the
  grid from param_grid() and adds `market=` (both strategies take it);
- per market prepares the bars once, runs every grid point at 1 tick and
  again at 2 ticks, logs every run with append_journal (run id
  `<stamp>_<strategy>_<market>_<contract>_<params>_sl<1|2>`);
- refuses an end date after 2018-12-31 (before loading any data) and a start
  before 2010-06-07; public backtester functions only;
- writes results/grid/<strategy>/<run_id>/grid.csv, yearly.csv, summary.txt.

Per combination: trades, net $, gross $ (before fees and slippage),
expectancy R, profit factor, max drawdown, best-day share, net at 2 ticks,
long net, short net (and long/short trade counts), net 2010-2013, net
2014-2018. Best 3 per market by net $: net and trades by year, share of
profit from the best 5% of trades. Flags: fewer than 100 trades; too good
(expectancy > 0.3R or PF > 1.5 at more than half the grid of a market);
one-direction dependence (a positive combination whose long or short side
alone makes more than all of the profit while the other side loses).

run_mom_grid.py becomes a thin wrapper (`run_grid.main(["--strategy",
"mkt_intraday_mom", ...])`). The mom grid stays reproducible: same grid
order, same strategy, same engine. Its new output folder is
results/grid/mkt_intraday_mom/<run_id>/ (the old results/mom_grid/ folder
stays as it is). tests/test_run_mom_grid.py moves to tests/test_run_grid.py
(same tests, generalised, plus the new columns and the direction flag); a
one-line wrapper test stays. I will NOT re-run the 96 mom runs (that would
add rows to the log); reproducibility is checked by a test on one combination
over a short dev span, not logged.

## 5. Development runs

40 combinations (5 P x 4 stop levels x 2 markets), each at 1 and 2 ticks: 80
rows in journal/backtest_runs.csv. Dates 2010-06-07..2018-12-31 only. Stop and
report instead of tuning on any trip of the brief's conditions.

## 6. Questions

1. Early closes (section 2): option (a), the strategy reads an early-close
   calendar from the dev sessions file? Or (b), or something else?
2. Window bars missing for P > 1 (other than 08:30): range from the bars
   present, as the brief says. Confirming that a P = 15 window with only the
   08:30 bar present still trades on that one bar's range.
3. Signal search when the first bar after the window (ct 510+P) is missing:
   the search starts at the next bar present. OK?
4. One-direction flag threshold as described in section 4, or a different
   one?
5. run_mom_grid.py: thin wrapper (my choice) or remove it?
