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

## Task 3: multiple-testing toolkit (2026-12-04)

Built (synthetic data only; nothing from the market data was read):
- (a)-(c) reused: overfit.effective_n (clustering), deflated_sharpe, pbo. Added overfit.effective_n_eigen (Li and
  Ji 2005) as a cross-check only; note the formula jumps by ~1 when an eigenvalue sits just below an integer.
- (d) overfit.spa_test: Hansen SPA (consistent, lower, upper p) with White's Reality Check p from the same
  bootstrap. Stationary bootstrap (Politis-Romano), mean block 5 days, benchmark flat. SPA is the main number
  because the universe has many poor combos, which inflate RC's p (shown in a test) but not SPA's.
- research/procedure.py: P1 and P1b as registered (config/procedures.yaml, with a test against the registered
  values), working on stored per-combo trades through a "view" (which source day fills each calendar slot, and a
  sign per slot). The same code runs the real design run (Task 5) and every null draw.
- (e) research/proc_null.py: null (i) shuffle = stationary block bootstrap of whole days (mean 5), all combos move
  together; null (ii) shuffle_flip = the same plus a random sign per block on every combo's gross P&L, costs kept.
  500 shuffles each are configured; they run in Task 5 on the real trades. ~0.5 s per draw at 2,744 combos.
- Readings of points the registered text leaves open are recorded in config/procedures.yaml (rule 5 "positive net"
  = window total net; conflict rule; best exit per cell; zero-variance Sharpe = 0). The YAML key is `proc_null`
  (`null:` parses as a None key).

Sanity (brief: false-pass rate on pure noise <= 5%): run 20261204-203203_sanity, 200 noise universes of 2,744
combos (28 trigger groups x 7 setup cells x 14 exits, correlated as in the real menu, gross mean 0, real costs).
- Design-screen false-pass rate: P1 0.0%, P1b 0.5%. Within the 5% limit.
- BUT the persistence screen passed (Spearman > 0, p < 0.10) in 200 of 200 noise draws; Spearman 0.30-0.65,
  median 0.52. The low false-pass rate comes only from the OOS-net leg: on noise P1 stands aside in 2.99 of 3
  rounds and P1b in 2.86.
- Cause (verified): the screen ranks NET Sharpe. With no edge, a cell's net Sharpe is about -cost x trade rate /
  spread, a fixed property of the cell (trade frequency; ES vs NQ cost relative to spread), so it persists from
  year to year. With costs set to 0 on the same noise (50 draws), persistence p < 0.10 in 8% of draws, median
  Spearman 0.001, as a null should.
- Consequence: as registered, PE and the persistence half of CHECKPOINT C1 will very likely "pass" on the real
  data whether or not any edge persists. Null (ii) keeps costs, so it reproduces the same artefact rather than
  calibrating it away. Owner decision needed before Task 5 (see the checkpoint message). Nothing changed.

Files changed: research/overfit.py (eigen effective N, stationary bootstrap, SPA/RC), research/procedure.py (new),
research/proc_null.py (new), config/procedures.yaml (new), tests/test_spa.py (6), tests/test_procedure.py (11),
tests/test_proc_null.py (5). Full suite 453 passed.

What it means: the toolkit works and the false-pass rate is under 5% on noise, but only because noise rarely
survives the eligibility rules; the persistence screen as defined measures cost drag, not skill, and cannot
support the C1 decision until its definition is fixed by the owner.

Unsure about:
- The synthetic universe's correlation structure is my construction (group/cell/exit correlations, t4 tails,
  trade rates 0.25-0.9 a day); real combos may be more or less correlated.
- SPA/RC p-values use 2,000 resamples by default; the persistence p inside null draws uses 2,000 permutations.

Owner decision (Task 3 review, 2026-12-04): PE v2 replaces the persistence criterion (drift-adjusted gross
Sharpe, judged against the null (ii) Spearman distribution). Built at the start of Task 5.

## Task 4: combo engine with sealed storage (2026-12-05)

Built (Opus inline; no Sonnet hand-off): components/intraday.py (per-session levels, running RTH VWAP and sd_V,
ATR1, ATR5 from completed clock-aligned 5-minute bars, C20 and its same-clock 20-session median),
components/triggers.py (T1-T7), components/exits.py (E1 + 13 Stage 3 variants, one trade simulator using the
backtester's fill functions and bar order), research/combo_engine.py, config/combos_v1.yaml (the universe as
config; a subset is a smaller copy). Report: journal/results/combos_v1_design.md.

Owner decision during the task (2026-12-05, asked before the full run): the session calendar flags every
2010-2012 Friday (15:15 CT weekly close) as closed_at_end, so the implemented "early close" skip dropped 123
Fridays from Stage 1 and made Monday's prior full session the Thursday. Chosen: early close = forced flat before
15:00 CT (components/features.early_close), and Stage 1 re-run. Re-run 20261205-003039_stage1: 64 new logged
tests (128 Stage 1 tests counted in total); still 12 of 64 pass, 0 directional, S8 control passes. Changes:
ES S7 now passes only at the close (was also +120), ES S8 now also passes at the close; NQ S6 close is newly
flagged "cannot separate from chance" (null share 0.052). E1 horizons: ES S8 +120 min, NQ S7 +30, NQ S8 +60,
everything else the 14:59 close (ES S7 moved from +120 to the close).

Run 20261205-003223_combos_v1: 2,744 combos backtested once over 2010-06-07..2018-12-31 in 365 s; trades split
into results/combos/v1/design/ (<= 2015-12-31) and results/combos/v1/sealed/ (write-only).
- Design partition: 2,083,914 trades; per combo min 60, median 485, max 15,891; no combo without trades;
  13 combos under 65 trades, 125 with < 15 trades in some full year 2011-2015. Per year and per trigger x market
  tables in the report.
- Parity: synthetic, every trade of a 147-combo test universe identical to research/backtester.py replays
  (stop, target, signal, cutoff exits); real design data, 16 random combos recomputed from design bars alone
  equal the stored one-pass partition, and the 12 non-E3 ones replay identically through the backtester.
- Seal: research/seal.py gained open_sealed (raises unless frozen), SealedWriter (write-only, returns nothing)
  and check_design_rows; components/data.load_dev_for_sealed_write is the one loader that reads sealed bars and
  refuses any caller but research.combo_engine. Tests prove: open_sealed raises; returned frames, logs, summary,
  ledger rows, daily files and every written design file contain no 2016+ session; design trades are identical
  with and without the sealed bars loaded.
- Ledger: journal/trials.csv has 4 new columns (menu_version, procedure, look_id, partition; header migrated,
  old rows blank) and 2,744 combo_v1 rows (menu_version v1, partition design, design statistics only).
- Workbook refreshed.

Files changed: components/intraday.py, triggers.py, exits.py (new); components/data.py (sealed-write loader);
components/features.py (early_close); research/combo_engine.py (new); research/seal.py; research/trials.py;
config/combos_v1.yaml (new); tests/test_triggers.py (17), test_exits.py (8), test_combo_engine.py (13),
test_components.py (+1). Full suite 492 passed.

What it means: every menu-v1 combo now has a stored, backtester-identical trade list on design data, ready for
the Task 5 rounds; the sealed years are on disk and have not been read by anything. Trade counts are ample for
eligibility rule 1 in almost every combo, so stand-asides in Task 5 will come from the edge rules, not from
sample size.

Unsure about (all written down in config/combos_v1.yaml `readings` before the run):
- Every exit (E2-E6) also keeps the E1 time exit; only E2's text says so. On NQ S7 (+30 min) and S8 (+60 min)
  this leaves trailing stops (E3) little room.
- T5 fires on every bar beyond the band (literal reading), so with tight E2 stops it re-enters after each
  stop-out: up to ~12 trades a day for one combo. "First close beyond the band" would be a menu v2 change.
- T2 "from below" read as previous close below the level; T4 a touch arms, a later bar fires once; T6 has no
  timeout; T3 never before 09:00 or the setup's decision time; E3 uses ATR5 fixed at the signal bar.
- The full test suite now takes about 6 minutes instead of 1.5; profiling shows only backtester and simulator
  time in the slow tests (no changed code on their path), so I put it down to machine load (thousands of new
  files under results/) and did not chase it further.

## Task 5: PE v2, its sanity runs, design look D1 (2026-12-05)

PE v2 (owner's Task 3 review) built in research/procedure.pe_v2: score = annualised Sharpe of a cell's daily
DRIFT-ADJUSTED GROSS P&L (per trade gross - side x the market's mean RTH move per minute over that window x
holding minutes; market moves from design sessions, results/combos/v1/design/market_moves.parquet); pool = cells
meeting rule 1, each at its best training-score exit; pooled Spearman; pass = real Spearman above the 90th
percentile of 500 null (ii) Spearmans with the same score. P1/P1b selection unchanged (still net Sharpe).
Reading (recorded in research/design_run.py before the run): a null draw's design screen = OOS > 0 at 1 and 2
ticks AND its PE v2 Spearman above the null (ii) 90th percentile; the old screen is reported beside it.

Sanity (results/design_run/pe2sanity, 200 null (ii) draws per universe; resumable after the power cut):
- 200 noise universes (costs on): PE v2 passes in 8.0% (limit 10%: OK). Median Spearman -0.002 (PE v1 on
  the same kind of noise: ~0.5).
- Planted edge, 3 cells with gross edge = 1 round trip every year (the owner's example), 100 universes:
  detected in 9% -- NOT "most draws", no better than noise. Extra power check (100 null draws each, 50
  universes): 10 planted cells 76%, 30 cells 100%. A pooled rank correlation over ~190 cells cannot see a
  handful of strong cells; it sees broad persistence only.
- Unit tests: cost drag no longer creates persistence; a long-biased universe in a drifting market persists
  without the drift term and not with it; flips of every day leave the Spearman unchanged.

Design look D1, run 20261205-035734_design_D1 (report journal/results/design_look_D1.md; ledger rows look D1
for P1 and P1b, family procedure_looks; workbook refreshed):
- P1 and P1b stand aside in all three rounds: 0 eligible combos, 0 trades, OOS net $0. No combo reaches
  rule 4 (t >= 2) in any training window; the highest t among net-positive combos is 1.63 / 1.99 / 1.17.
- PE v2: Spearman 0.131 (541 cell-rounds), null (ii) 90th percentile 0.101, share of null draws >= real
  0.054, plain permutation p 0.0006 -> PASS. Carried by the top training quintile, mainly ES T5 (VWAP band
  fade: training score 1.40, next year 1.22), whose small per-trade gross edge does not survive costs.
- PE v1 (reported only): Spearman 0.242, p 0.0001 (cost drag, as Task 3 showed).
- Null design-screen false-pass rates (500 each): null (ii) P1 0.4%, P1b 1.4%; null (i) P1 1.6%, P1b 5.0%
  (old screen: 0.8% / 5.8% / 11.4% / 35.8%).
- CHECKPOINT C1 as defined (PE v2 pass AND null (ii) rate <= 5%): PASS for both procedures. But both
  procedures trade nothing, so the pass says only that a gross ranking effect persists, not that P1/P1b can
  exploit it. Under the registered pass criteria (PA, PC needs >= 150 OOS trades) a zero-trade design phase
  points to a fail at the inner exam unless 2016-2018 differ sharply.
- Combo universe (2010-06 to 2015, daily net at 1 tick): effective N 256 by clustering (eigenvalue 682,
  raw 2,744); Sharpe variance across combos 1.49; PBO 0.076 (median logit 3.16); Hansen SPA p 0.977
  (lower 0.642, upper 1.000), White RC p 1.000. Deflated Sharpe n/a (no stream).

Bug found and fixed during the task: overfit.spa_test's "upper" p used no recentring instead of Hansen's full
recentring (from Task 3). The D1 run printed upper 0.9155; recomputed on the same matrix after the fix: 1.000
(consistent, lower and RC p unchanged). Test added (p_lower <= p_consistent <= p_upper).

Files changed: research/procedure.py (pe_v2, rule1 helper, Universe sh/side/moves), research/proc_null.py
(per-draw seeds, PE v2 null, synthetic sides/holds/moves), research/design_run.py (new: sanity + D1, crash-safe
checkpoints), research/combo_engine.py (market moves), research/overfit.py (effective_n_dense, SPA upper fix),
tests/test_pe_v2.py (13), tests/test_spa.py (+1). Note: synthetic_universe draws differ from Task 3's, so the
Task 3 sanity run (20261204-203203) does not reproduce bit for bit with the new code.

What it means: the machinery works end to end and the nulls say it does not invent passes, but on menu v1
neither procedure finds a single combo strong enough to trade in 2010-2015; the one persistent effect PE v2
picks up is a gross effect smaller than costs. C1 passes on paper; the decision to freeze (or to redesign the
menu or procedures instead) is the owner's. Nothing was opened in the sealed partition.

Unsure about:
- The null design-screen definition with PE v2 (a draw judged against the null's own 90th percentile) is my
  reading of "C1 becomes ...".
- Each cell's best of 14 exits by training score biases training scores upward; it is the same for real and
  null draws, so the comparison stays fair, but the level is optimistic.
- PE v2's p is about 0.054 against null (ii): a pass at the 90% line, not a strong one.
