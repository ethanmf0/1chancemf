# Backlog (planned work)

## Build order (Build chat, 2026-12-03). One handoff round at a time.
1. DONE 2026-12-03: results workbook exporter (research/export_results.py).
2. DONE 2026-12-03: validation round 2: trial ledger, deflated Sharpe, probability of backtest overfitting (PBO, CSCV), shuffled-data test, +-1 tick price noise test.
3. DONE 2026-12-03: Component framework (setups / triggers / exits as combinable classes) + stage-1 setup scan (2010-06-07..2015-12-31 only).
4. DONE 2026-12-05 (design look D1: P1 and P1b stand aside in R1-R3, 0 eligible combos; sealed partition NOT opened; owner decision pending) (verification round, Tasks 1-5 in journal/handoff/review.md): Search engine + walk-forward tester for procedures P1 / P1b (specs: claude/adaptive-procedure-and-menu-versions.md in the claude.ai Project). 2016-2018 SEALED in code until a freeze flag is set; one backtest per combo, sliced per year/window.
5. Multi-account skeleton (below).
Then: live decay alarm, more markets (micro gold/crude, RTY, YM), live warm-up, real TopstepX client.


## Status after the limit round (2026-12-05)
- D2 (ES/NQ menu v2 incl. limit entries T2L/T5L, post-look) and D3 (ZN, clean): P1 and P1b stand aside in every round; Hansen SPA p 0.9965 / 1.000. Limit entries save about 1 tick of cost but lose more gross (fills that need a trade-through pick the moves that keep going): net negative on all six market x trigger pairs.
- 6E bought and processed, PARKED (prior-settlement prints in the front month). ZN clean, no edge found.
- Sealed partitions never opened. Databento credit about $12 left (owner to confirm).
- Open before any limit strategy reaches an exam: research/validation.py's matched null assumes market entries.
- 2026-12-05 evening: new-candidate search (Strategy Research chat) found no credible candidate. Muravyev-Bondarenko appendix read: EU-open 2nd part (1:30-3:30 ET = 00:30-02:30 CT) carries 5.9% of the 7.6% yearly return and is the only part predicted by pre-EU-open volatility; sample 2004-2018; reported flat in 2021-2025. Too small for the break-even line and fading. Owner direction: PAUSE the strategy search; infrastructure kept. Small task queued: mini-fee column in the break-even map.

## Multi-account skeleton (agreed 2026-12-02)

Build after Steps 1-8 are verified; the user wants the infrastructure in
place before a second strategy exists. Ask Claude (chat) for the brief.

Build now (no TopstepX unknowns):
- Portfolio: owns the ONE broker connection, the shared data feed and the
  TradingBot instances; has the final say on every order.
- TradingBot: account + strategy + its own risk limits, counters and
  journal. Strategy set at creation, never swapped while running; one
  strategy object per bot. Bots only PROPOSE orders.
- config/portfolio.yaml lists the bots (account, strategy id, risk file).
- Cross-account hedge guard: ES/NQ/MES/MNQ are one correlated group; all
  open positions in a group must point the same way across all accounts
  (Topstep bans cross-account hedging, help.topstep.com article 13747047).
  Groups configurable.
- FakeBroker extended to several accounts.
- Failure isolation: one bot erroring halts only that bot and alerts.
- Refuse any strategy id without a PASS verdict in journal/validation_runs.csv.
- Key test: a one-bot portfolio gives exactly the backtester's trades
  (existing parity must still hold). Test that conflicting long/short
  across accounts is always refused.

Later (needs real API / more strategies):
- Real multi-account handling in api_client.py (login, account ids, limits).
- Correlation groups for other asset classes (gold, crude, Treasuries).
- Combined portfolio Topstep simulation (how often accounts fail together,
  daily P&L correlation between strategies).

## Extra validation tests (proposed 2026-12-02, not yet briefed)

Step 7 exam: delay test (enter 1 bar late), fake/shuffled-data test,
profit-concentration test (drop best 5% trades / best year), regime
breakdown, bootstrap confidence interval (lower bound > 0), count all
ideas tried (deflated Sharpe), probability of backtest overfitting for
grids, +-1 tick price noise test. Live system: decay alarm vs backtest
range. More markets (RTY, YM) from remaining Databento credit.

## Live warm-up for stateful strategies (added 2026-12-02)

The real client must replay at least 30 prior sessions of bars before
trading, for stateful strategies such as mkt_intraday_mom. (Recorded in
live/api_client.py notes too. The bot's current mid-session resume only
replays the current session's earlier bars.)
