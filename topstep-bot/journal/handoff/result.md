# Result: verification round (Tasks 1-5)

Brief and approved plan review: journal/handoff/review.md; plan: journal/handoff/plan.md.

## Task 1: break-even edge map (synthetic, 2026-12-04)

Run 20261204-180319_breakeven (875 s). Report: journal/results/breakeven_edge_map.md. Data:
results/breakeven/20261204-180319_breakeven/ (grid.csv = expected net per attempt vs E for every cell,
null.csv, breakeven.csv, meta.json). Not a trial: nothing in trials.csv or topstep_sim_runs.csv.

Settings as approved: 10 micros, DLL off, 1,000 bootstrap paths (block 5, timeout 60, XFA horizon 120), stream
1,500 sessions, null 100 seeds (gross edge 0), E grid -2..+8 ticks (0.25, bisected to 0.05), API fee $14.50 per 30
days prorated per attempt. 2 markets x 3 shapes x 3 trades/day x 3 spreads x 3 rule variants = 162 cells.

Headline (base rules, with API fee, beats the zero-edge null p95 as G5; hardest of the 9 shape x spread cells per
frequency):

| market | 1 trade/day | 3 trades/day | 6 trades/day |
|---|---|---|---|
| MES | 6.97 ticks (1 of 9 cells not reachable within 8 ticks) | 1.31 ticks | 0.41 ticks |
| MNQ | 7.47 ticks (4 of 9 not reachable) | 2.28 ticks | 0.72 ticks |

Findings:
- No single number exists: the break-even moves with trade frequency and per-trade spread far more than with
  payoff shape.
- 1 trade a day at 10 micros is often too little P&L per day: the XFA $150 winning-day rule (MES fat_tail scale 6
  passes 100% of Combines at E = 8 ticks, 0% of XFAs pay) and, on MNQ, the 60-session Combine timeout ($40 a day at
  8 ticks needs ~75 sessions).
- High variance is a lottery: in 5 MNQ scale-80 cells even the zero-edge null's p95 expected net per attempt is
  above $0, and break-evens go negative (down to below -2 ticks). Expected net per attempt > 0 is not evidence of
  edge on its own; the null comparison is.
- The 55% consistency rule changes the break-even in only 2 cells (under 0.6 tick). Trailing vs static floor: under
  0.4 tick in most cells, 0.6-1.2 ticks in high-variance MNQ scale-80 cells.

Files changed:
- research/topstep_sim.py: optional `trailing=True` on simulate_combine, simulate_xfa, run_attempt, run_bootstrap
  (False = static floor, what-if only). Default unchanged; existing tests unchanged and passing.
- research/breakeven_map.py (new): synthetic streams, attempt simulator vectorised across paths, grid + bisection,
  report; `--report-only <run_dir>` rebuilds the markdown from a finished run.
- tests/test_breakeven_map.py (new, 12 tests): vectorised vs ts.run_attempt parity on 200 paths x 3 variants x 1 and
  10 micros (outcome, days, fees, payout, payouts, breach); trailing off; consistency off; shapes; conservative low;
  API proration; bisection; small end-to-end run.
- research/export_results.py + tests/test_export_results.py: Definitions sheet shows the latest break-even headline
  per market (1 new test).
- .gitignore: `!journal/results/` (the `results/` rule also hid journal/results/, the deliverable folder).
- journal/strategy_results.xlsx refreshed.

Tests: full suite 424 passed.

What it means: a candidate trading about 3 times a day needs roughly 1.3 (MES) to 2.3 (MNQ) ticks net per trade
to beat a zero-edge stream through a Topstep attempt; one trading once a day needs about 7 ticks or cannot get
there at 10 micros at all. Positive expected net per attempt alone proves nothing for high-variance streams.

Unsure about / limits:
- Every session trades exactly N times; real strategies skip days, so real requirements are higher.
- Intraday low assumes every trade first goes to its full loss (conservative); unpaid XFA balance at the horizon
  counts as $0 (as topstep_sim).
- E is centred exactly in strategy streams (no sampling luck in the mean); the null is not centred, as the
  matched-random null.
- The headline takes the hardest reachable cell per frequency; the full per-cell table is in the report.

## Task 2: data-cost quotes (2026-12-04)

Report: journal/results/data_cost_quotes.md. Raw answers: results/cost_quotes/ (probe, first run, final run).
Nothing bought or downloaded. Only metadata.get_cost / get_billable_size were called (allow-list in code); the
owner confirmed on the portal that the one-day probe caused no charge before the rest ran.

Quotes (ohlcv-1m, parent symbology): dev window 2010-06-06..2018-12-31 / to 2026-11-28:
RTY $1.72 / $13.45 (CME RTY only from mid-2017), YM $11.81 / $24.00, 6E $14.00 / $28.61, ZN $12.35 / $24.91,
CL $130.79 / $329.79, GC $26.48 / $58.53; ES mbp-1 for June 2018 $9.67. Against ~$66 credit: RTY+YM+6E+ZN dev
window $39.88; RTY+YM+ZN to latest $62.36; CL fits in no window.

Files changed: research/cost_quotes.py (new), tests/test_cost_quotes.py (new, 7 tests: endpoint allow-list, key
never in URL/output/file, probe = one call, full run refused without the owner flag, no open-ended window).

What it means: the four cheaper second markets (RTY, YM, 6E, ZN) fit the remaining credit for the development
window together, or two to three of them for the full history; CL does not fit as quoted. RTY has little
pre-2017 history on CME, so it cannot replicate the 2010-2018 development design.

Unsure about:
- A first run left `end` empty for "latest", which Databento treats as a short window (tiny quotes, RTY 422). Fixed
  with an explicit end (2026-11-28) and rerun; both runs are kept. All calls were free metadata quotes.
- Parent `.FUT` includes spreads; continuous symbols (e.g. CL.c.0) were not quoted and may be much cheaper.
- Economic-calendar sources are listed from general knowledge, not fetched; config/events.yaml is a plan only.
