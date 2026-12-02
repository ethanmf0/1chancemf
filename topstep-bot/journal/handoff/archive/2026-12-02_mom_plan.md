# Plan: strategies/mkt_intraday_mom.py (family mkt_intraday_mom)

Status: PLAN ONLY, nothing built. Waiting for approval and answers to the
questions in section 5. Read before planning: CLAUDE.md, docs/BUILD_GUIDE.md,
journal/backlog.md (no part of it applies to this strategy), strategies/base.py,
the backtester's prepare/run_prepared/load_strategy/append_journal, and
live/run_bot.py (the warm-up and on_bar calls).

## 1. How the strategy will work

One class `MktIntradayMom`, name "mkt_intraday_mom", version "1.0.0",
constructor `(variant="A", T=0.0, stop_ticks=..., market=...)`. No backtester,
simulator, validation or live changes.

The strategy only sees the arrays up to the current bar plus the scalars
ct_minute, ts_min, session_date. There is no time array in BarContext, so the
strategy keeps its own small state, updated in on_bar (it is called for every
bar of every non-excluded session):

- It records bar INDICES (ctx.n - 1), never prices. This matters: the adjusted
  arrays are point-in-time and older bars shift when a roll happens, so a price
  stored three weeks ago would be on the wrong basis. Reading
  `ctx.adj_close[idx]` at decision time always gives every reference price on
  today's basis, so returns across a roll are right.
- Per session it records: the index of the reference bar at 15:00 CT (the
  ct_minute 899 bar, or the last bar before it if that is missing, but only if
  it is within 5 minutes, i.e. ct_minute 895..899), and the index of the 08:30
  bar (ct_minute 510).
- At ct_minute 869 (the 14:29 bar) it decides. Anywhere else it returns None.
  The 14:29 bar must exist exactly, else no trade.

Signal (all adjusted, all simple returns):
- A: adj_close[ref 15:00 of previous session] to adj_close[14:29 today].
- B: adj_open[08:30 bar today] to adj_close[14:29 today].
- Volatility: daily returns adj_close[ref15:00 d] / adj_close[ref15:00 d-1] - 1
  for the previous 20 sessions (today excluded, today's 15:00 is in the
  future). Sample std (ddof=1). The same series for A and B.
- Filter: trade if T == 0, or |signal| >= T x std. Fewer than 20 returns
  available: no trade (also when T = 0, as in the brief).
- Direction by sign of the signal; exactly 0 means no trade.
- Output: `Signal("buy"/"sell", 1, stop_ticks, None)`, so the stop is always
  attached, no target. The backtester fills at the 14:30 open and force-flats
  at the 15:00 cutoff (existing code, not duplicated).
- Early closes: an early-close session ends by about 13:15 CT, so it has no
  14:29 bar and never trades. No special code is needed. A test with a short
  session proves it. The backtester also refuses entries at/after the cutoff
  (entry_allowed).

## 2. Files

New:
- strategies/mkt_intraday_mom.py
- tests/test_mkt_intraday_mom.py
- research/run_mom_grid.py (small runner for the 48 runs, see 4)
- journal/handoff/result.md at the end (overwrites the current one; the Step 8
  result is already in archive/)

Not touched: backtester, topstep_sim, validation, live/*, config/*.

## 3. Tests (synthetic bars, hand-checkable, in tests/test_mkt_intraday_mom.py)

1. Only signal is at ct 869; entry fill is the 14:30 bar open; no signal at any
   other minute.
2. Look-ahead: run the same history twice, changing every bar after 14:29
   (including 14:30 onwards and the next sessions); the 14:29 decision is
   identical.
3. Variant A and B returns from the right bars, on adjusted prices, across a
   roll (the raw close jumps, the adjusted one does not, so no phantom signal).
   Also a test that a price stored before a roll would have been wrong, by
   comparing against the index-based value.
4. Filter T: exact threshold (>=), T = 0 means none, 20-session std checked
   against numpy by hand, fewer than 20 sessions means no trade, a session with
   a missing reference bar.
5. Missing reference bars: no 14:29 bar; no 15:00 reference within 5 minutes
   for A; no 08:30 bar for B; each gives no trade.
6. Early-close session is skipped.
7. Exit at the 15:00 cutoff and stop attached on the order (signal fields).
   Stop-first is not duplicated.
8. Parity: replay 2018 through live/run_bot with relaxed limits equals the
   backtester's trades (as the existing nq 2018 dummy parity test does), for
   both variants. Strategy warm-up on restart is covered here too.
9. params() and param_grid() sanity (grid keys match constructor arguments).

## 4. Development backtests (deliverable c)

research/run_mom_grid.py: builds `prepare()` once per market, then loops
2 variants x 3 T x 4 S x 2 markets = 48 runs, 2010-06-07 to 2018-12-31 only
(never later). Each run goes through the same engine and `append_journal`, so
every run is logged in journal/backtest_runs.csv with its params and the code
commit. Per run it reports: trades, net $, expectancy R (existing r_multiple
mean), profit factor, max drawdown, best-day share of total profit, and net at
2 ticks slippage.

Fewer-than-100-trades check, the too-good check (expectancy > 0.3R or PF >
1.5 across most of the grid), and a per-year table for B with T=0 are
automatic in the runner. If any trips, I stop and report instead of tuning.

The look-ahead guard is the test in section 3, item 2.

## 5. Questions (need your answer before I build)

1. The "net at 2 ticks slippage" needs a second run per grid point (48 more
   runs). Should those also be logged to backtest_runs.csv (my recommendation:
   yes, the slippage_ticks column already tells them apart, and the log stays
   honest about runs made), or run unlogged? Note the log would then hold 96
   rows for this strategy and the "count of variations" is the 48 with
   slippage 1.
2. Market-specific S grid. `param_grid()` is a classmethod with no market
   argument, and the registry stores one grid per strategy id. Options:
   (a) recommended: constructor takes `market` ("es"/"nq") and `stop_ticks`;
   `param_grid()` returns {variant, T, stop_level: [0,1,2,3]} and the strategy
   maps stop_level to ES 8/12/16/24 or NQ 24/40/60/80 by market;
   params() records the resolved stop_ticks. Registration would then be one
   strategy id per market.
   (b) union grid {stop_ticks: [8,12,16,24,40,60,80]}: simple but walk-forward
   (G6) would try ES stops on NQ, which the brief says is not comparable.
   I assume (a). Tell me if you want another way.
3. 08:30 open for variant B: the rule says "the open of today's 08:30 bar" but
   rule 1 says a bar "at or within 5 minutes before the reference time". For
   an OPEN price a bar before 08:30 is not the 08:30 open. I plan: the 08:30
   bar (ct 510) must exist exactly; no tolerance. The 15:00 reference for
   variant A and for the volatility keeps the 5-minute lookback tolerance
   (ct 895..899). OK?
4. Volatility window gaps: "previous 20 sessions' daily returns". If a session
   has no valid 15:00 reference (so its return is missing), I plan to use the
   last 20 VALID returns (so one missing day does not stop trading for 20
   days). Strict alternative: all 20 immediately previous sessions must be
   valid. Excluded sessions never reach the strategy, so they are skipped in
   either case. OK with the lenient one?
5. Contracts: 1 contract (MES/MNQ). Fixed, not a parameter. OK?
6. Runner script: research/run_mom_grid.py is a new file outside the strategy.
   Allowed under "do not change the backtester", or do you prefer the 48 runs
   via the backtester CLI one at a time (48 commands, same logging, but no
   combined table; I would build the table from the CSV)?

## 6. Known limits

- The strategy is stateful (it learns reference bars as bars arrive), so a
  restarted live bot needs at least 21 sessions of replayed history before it
  trades. The existing bot warm-up in run_bot (it calls on_bar with signals
  ignored) provides that if given enough history; the parity test checks it.
- Variant A on a Monday includes the weekend gap by design.
- Results are development-period only (2010-06-07..2018-12-31). No validation
  run, no registration (deliverable d).
