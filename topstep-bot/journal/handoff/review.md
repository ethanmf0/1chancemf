# Review: orb_tr plan (journal/handoff/plan.md)

Reviewed 2026-12-02 by Claude (Build chat), approved by Ethan. Plan
approved with the answers below. Build it. The brief is in
journal/handoff/archive/2026-12-02_orb_brief.md and still applies.

Good catch on early closes: this one would have broken rule 7 silently.

## Answers

1. Early closes: option (b), not (a). Approved infrastructure change:
   add the session's effective cutoff to BarContext, e.g.
   `ctx.cutoff_ct_minute` (Chicago minute of day at which the
   backtester/bot stops entries and flattens for this session: 15:00
   normally, close minus the early-close buffer on early-close days),
   set by BOTH the backtester and live/run_bot (FakeBroker replay) from
   the same code path, so parity holds.
   Why not (a): strategies should not read data files. In validation,
   make_strategy builds the strategy from registered params only, so a
   file-path or dates argument would be lost there, and live would need
   a second mechanism. One field set by the engine works everywhere.
   Live: when the real client exists it sets the field from the
   calendar_file in config/live.yaml (already an open item).
   Strategy rule 7 becomes: no signal if ctx.cutoff_ct_minute < 900.
   Requirements for this change:
   - Regression: the seed-1 dummy runs (nq, es, 2010-2022) and one
     mkt_intraday_mom grid point stay byte-identical (trades.csv,
     daily.csv). Run these as checks, not logged to the journal.
   - Tests: cutoff field correct on a normal day, an old 15:15-close day
     (still 900) and an early-close day, in the backtester and in replay.
   - Keep the change minimal; nothing else in the engine changes.
2. Missing window bars: require at least half of the window's bars,
   rounded up (P=1: 1, P=2: 1, P=5: 3, P=10: 5, P=15: 8), including the
   08:30 bar; otherwise no trade that day. A fixed rule, not a parameter.
   Report how many days each P skips for this reason (thin pre-2013 NQ
   data will show up here).
3. Signal search starts at the next bar present after the window: yes.
4. One-direction flag as described: yes.
5. run_mom_grid.py as a thin wrapper: yes. Not re-running the 96 mom
   runs: correct.

## Reminders

Development dates only, no registration or validation, stop and report
instead of tuning, commit after each task, do not push. In the result,
report the early-close skips and the missing-window-bar skips per P.
