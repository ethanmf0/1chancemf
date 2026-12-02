# Review: mkt_intraday_mom plan (journal/handoff/plan.md)

Reviewed 2026-12-02 by Claude (Build chat). Plan approved. Build it.
The brief is now in journal/handoff/archive/2026-12-02_mom_brief.md and
still applies.

Good call on storing bar indices rather than prices (point-in-time
adjusted arrays shift at rolls). Keep the test that proves it.

## Answers

1. Log the 2-tick slippage runs to backtest_runs.csv too: yes. In the
   result, state clearly that 48 parameter combinations were tried and
   the other 48 rows are the same combinations at 2-tick slippage.
2. Market-specific stops: option (a). Constructor takes market and
   stop_level; param_grid() = {variant, T, stop_level: [0, 1, 2, 3]};
   ES 8/12/16/24, NQ 24/40/60/80; params() records market, stop_level
   and the resolved stop_ticks. One strategy id per market when we
   register later (same family, so Bonferroni still counts both).
   Sensitivity (G4) later will vary stop_ticks around the chosen value,
   not stop_level; put stop_ticks min/max in the plan for the registry
   when we get there (ES 4-40, NQ 12-120).
3. 08:30 bar must exist exactly for variant B; 5-minute tolerance only
   for the 15:00 references: yes.
4. Lenient volatility window (last 20 VALID returns): yes, but those 20
   must come from within the last 30 sessions; otherwise no trade. Test
   both cases.
5. 1 contract, fixed: yes.
6. research/run_mom_grid.py as a separate research script: yes. It must
   only call the backtester's public functions, refuse any date after
   2018-12-31, and write its combined table to
   results/mom_grid/<run_id>/grid.csv plus the summary in result.md.

## Additions

- Live warm-up need: add one line to live/api_client.py's notes and to
  journal/backlog.md: "the real client must replay at least 30 prior
  sessions of bars before trading, for stateful strategies such as
  mkt_intraday_mom". No other live changes.
- In the result, include for the best 3 grid points per market: trades
  per year, the share of profit from the best 5% of trades, and net by
  year (2010-2018). This shows whether the result depends on one year or
  a few trades.

## Reminders from the brief

Stop and report, do not tune, if: fewer than 100 dev trades anywhere,
too-good results (expectancy > 0.3R or PF > 1.5 across most of the grid),
or anything ambiguous. No 2019+ data. No registration or validation in
this round. Commit after each task, do not push.
