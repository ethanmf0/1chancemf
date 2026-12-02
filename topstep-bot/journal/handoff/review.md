# Brief: gap_fade 1.0.0 (family gap_rev), development grid

From: Build chat, 2026-12-02. Spec from the Strategy Research chat (idea M), checked and corrected here.
Follow the usual round: write the plan to journal/handoff/plan.md and wait for approval, build, test, run the grid, write journal/handoff/result.md, commit.

## Hypothesis
Large gaps between the prior session's close and the 08:30 CT open overreact. Part of the gap reverses after the first 10 minutes. Gap chasers and overnight holders selling into the open are on the other side. Evidence: Grant, Wolf and Yu (2005), S&P 500 futures 1987-2002 (no overlap with our data). The paper reports the reversal "sharply reduced" after bid-ask costs, so this may fail on costs. The mechanism is unverified.

## Data and periods
- ES and NQ 1-minute bars, traded as MES and MNQ, 1 contract.
- Development period ONLY: 2010-06-07 to 2018-12-31 (run_grid.py defaults). Do not touch 2019+ data.

## Rules (Chicago time; bar times are bar OPEN times)
1. Prior close (PC): the close of the last bar with ct_minute 895..899 in the PREVIOUS session, read from the ADJUSTED arrays on today's basis. Store the bar index, never the price (same pattern as mkt_intraday_mom), and read ctx.adj_close at decision time. If the previous session has no bar in 895..899 (early close or missing data), no trade today.
2. Gap open (GO): the adjusted open of today's 08:30 bar (ct_minute 510). The bar must exist, else no trade today.
3. Gap G = (GO - PC) / PC.
4. Signal: at the close of the 08:39 bar (ct_minute 519). The 08:39 bar must exist, else no trade today. Trade only if |G| >= g_thr AND the gap is not yet filled:
   - gap up (G > 0): the lowest adjusted low of bars 510..519 is still above PC;
   - gap down (G < 0): the highest adjusted high of bars 510..519 is still below PC.
5. Direction: fade. Gap up = sell. Gap down = buy.
6. Entry: the backtester fills at the 08:40 open. No later entries: one signal per session, decided only at ct_minute 519.
7. Stop: S ticks (stop_ticks).
8. Target: target_ticks = round(F x |close_519 - PC| / tick_size), using the adjusted close of the 08:39 bar as the entry proxy. Minimum 1 tick. The engine measures it from the actual fill.
9. Time exit: if still in a position at the close of the 12:59 bar (ct_minute 779), emit Signal("flat"). It fills at the 13:00 open.
10. Same-bar stop and target: stop first (engine rule). Engine flattens at 15:00 CT anyway.
11. Early-close sessions: no trade if ctx.cutoff_ct_minute is None or < 900.
12. Rolls: the adjusted arrays make PC and GO comparable across a roll, so no roll-day skip is needed. If you see a reason the engine needs one, say so in the plan.

## Parameters and grid (24 combinations)
- g_thr in {0.002, 0.003} (0.2% and 0.3%; the paper's filter sizes).
- F in {0.5, 1.0}.
- Stop S by market via stop_level 0..2: ES (12, 16, 24) ticks; NQ (40, 60, 80) ticks. Never one shared grid. stop_ticks overrides stop_level when given (as in orb_tr, for gate G4).
- 2 x 2 x 3 = 12 per market, 24 total.

## Outputs (use research/run_grid.py, same as orb_tr)
grid.csv, yearly.csv and summary.txt with the same columns as orb_tr: trades, net, gross, expectancy_r, profit_factor, max_drawdown, best_day_share, best5pct_trades_share, net_2tick, long/short trades and net, net_2010_2013, net_2014_2018. Add day counters: days with no prior close, days with no 08:30 or 08:39 bar, days |G| >= g_thr but already filled, early-close days.

## Tests (minimum)
- Gap up above g_thr and not filled: sell at the 08:40 open with the right stop and target ticks.
- Gap up but filled before 08:39 (low touched PC): no trade.
- Gap below g_thr: no trade.
- Gap down mirror case: buy.
- Time exit: flat signal at ct_minute 779, filled at the 13:00 open.
- Previous session early close (no 895..899 bar) and missing 08:30 bar: no trade.
- Roll between sessions: gap computed from adjusted prices, not the raw jump.
- No look-ahead: the decision uses only bars up to 519 (the existing look-ahead test must pass).
- Target rounding: never 0 ticks.

## Development pass criteria (fixed BEFORE running; report each one in result.md)
1. Gross: gross expectancy > 0 on both ES and NQ in the best region, or a stated reason one market fails.
2. Robustness: net > 0 at 1 tick on >= 60% of the 12 combinations per market (one lucky cell does not count).
3. Costs: net > 0 at 2 ticks in the best region.
4. Years: net excluding the single best year > 0, and no single year above 50% of total positive net.
5. Concentration: best 5% of trades <= 50% of net.
6. Frequency: >= 25 trades per year on average.
Kill: ES gross <= 0 in all 12 combinations, or net at 1 tick negative in >= 10 of 12 on both markets.

## Not looks
Development runs are not validation looks. Do NOT register the strategy or run the validation exam. Registration only happens if the Build chat review says it passes development.

## Known risks (for result.md discussion)
- Costs, as the paper warns; G3 (2-tick slippage) and G2 (random null) most at risk.
- Decay since 1987-2002.
- Percent gaps mean the tick size of a qualifying gap grows with the price level (ES about 1,000 to 2,800 over 2010-2018).
- FOMC statements come at 13:00 CT; the 13:00 open exit sits right before. Do not add an FOMC filter (it would be a new idea).

---

# Plan review (Build chat, 2026-12-02): APPROVED, build it

Plan is sound. Answers:

1. Pass criteria reading: yes to all three. Best region = the single best cell by net at 1 tick, per market (criterion 2 covers lucky cells). "Total positive net" = sum of the positive years' nets. 2010 counts as 0.57 of a year (>= 215 trades).
2. Missing 12:59 bar: flat at the first bar at or after ct 779, as planned.
3. Target rounding half up: OK.
4. Gap fill strict (a low equal to PC counts as filled): OK.

Other points:
- Family: use "gap_fade" (the same as the strategy name), not "gap_rev". No registry change needed.
- research/dev_criteria.py: approved. Keep it generic. Run it on this grid and paste its full output into result.md.
- run_grid.py zero-filled status columns: OK, as long as existing columns and their meaning are unchanged and all existing tests pass.
- Do not touch journal/strategy_results.xlsx. The Build chat updates it after the review.
- In result.md include: the grid table per market (net, gross, trades, PF, net at 2 ticks), the day counters, the long/short split, the yearly net of the best cell per market, the dev_criteria output, the kill test, and the full test count.
