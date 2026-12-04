# Plan: verification round (Tasks 1-5)

Brief: journal/handoff/review.md (2026-12-04). Both spec files are present in journal/research/.
Waiting for owner approval before any code. Checkpoint after each task (report, wait for "continue").

## What I found (reuse, do not rebuild)
- research/topstep_sim.py: `simulate_combine`, `simulate_xfa`, `run_attempt`, `run_bootstrap`, `make_paths`
  (block 5). The consistency rule is `profit >= max(target, best / rules.consistency)`; the trailing floor is in
  `combine_floor_after_eod` / `xfa_floor_after_eod`. Resets are not modelled (a reset = $49 = a new attempt).
- G5 (validation.py): exp net/attempt > 0 AND > null p95 AND pass % > null p95; null = 100 matched-random seeds,
  1,000 bootstrap paths, block 5, timeout 60, horizon 120 (config/validation.yaml).
- research/overfit.py: effective_n, deflated_sharpe, pbo (CSCV, 16 blocks). research/trials.py: ledger; header
  is checked strictly, so new columns need a header migration (validation.py already has `_migrate_header`).
- research/seal.py: check_range / check_bars / default_end. components/data.load refuses sealed dates.
- components/features.py has per-session fields (PDH/PDL/PDC, ONH/ONL, ADR20, VWAP 08:30-09:59, sigma).
  No intraday ATR5, running VWAP, sigma_V or 1-min ATR yet: Task 4 adds them.
- backtester.py: fills via `entry_fill`, `bar_exit` (stop first, target needs 1 tick through), `cutoff_exit`,
  `round_trip`, `entry_allowed` (no fill across a gap > 15 min); Signal supports fixed stop/target ticks + "flat".
- Databento: the `databento` package is NOT installed and not in requirements.txt. .env has DATABENTO_API_KEY.

## Task 1: break-even edge map (no data)
New research/breakeven_map.py, tests/test_breakeven_map.py. Small change to research/topstep_sim.py: optional
`trailing: bool = True` argument on simulate_combine / simulate_xfa / run_attempt / run_bootstrap (False = static
floor at start - MLL; XFA static at -2,000, the first payout still sets it to 0). Default behaviour unchanged;
existing tests must pass unchanged. Consistency off = `dataclasses.replace(rules, consistency=math.inf)` (no code
change). No config file changed.
- Synthetic trades (labelled synthetic everywhere): per day N in {1, 3, 6} trades, each trade's NET P&L in ticks
  drawn from a two-point (plus tail) shape scaled to a per-trade spread s, then shifted to the target net
  expectancy E (ticks):
  - symmetric: win rate 50%, win = loss
  - skewed rare big winner: win rate 25%, win = 4 x loss
  - high win rate fat tail: win rate 80%, win = 0.25 x loss, plus a 3% tail loss of 3 x loss
  Intraday low of the day = the minimum of the running closed-trade P&L, with each trade first counted at its full
  loss size (conservative: every trade is assumed to go to its stop before resolving).
- Scale s (ticks per trade, before shifting): MES {6, 12, 24}, MNQ {20, 40, 80} (24 / 80 = the disaster stops).
  QUESTION 1.
- 10 micros (placeholder). $ per tick MES 1.25, MNQ 0.50. Costs: $49 per started 30-day block, $149 activation on
  pass (both as in topstep_sim); API fee $14.50 per 30 calendar days prorated over each attempt's full length
  (Combine + XFA days), reported with and without. A failed attempt is followed by a new attempt (= the reset).
- E grid: -2 to +8 ticks in 0.25 steps, then bisection to 0.05 tick for the break-even. Stream length 1,500
  sessions per seed, 1,000 bootstrap paths (block 5, timeout 60, horizon 120), as G5.
- Null (G5 definition adapted to synthetic data): same shape, s and N, with gross expectancy 0, i.e. E = minus the
  round-trip cost (MES 3, MNQ 4.4 ticks); 100 seeds; p95 of exp net/attempt and of pass %. Break-even 2 = the
  smallest E where exp net > 0 AND exp net > null p95 AND pass % > null p95.
- Outputs per (market, shape, N, s): min E (ticks) and the daily Sharpe at that E (annualised and per day), for:
  base rules; consistency off; trailing off; with/without API fee. Plot-free markdown tables in
  journal/results/breakeven_edge_map.md, the full grid in results/breakeven/<run_id>/grid.csv. One summary line
  ("every candidate must clear X ticks net / Sharpe Y") added to the workbook Definitions sheet.
- Speed: the attempt loop is pure Python; I vectorise across paths in numpy inside breakeven_map.py, with a
  parity test against ts.run_attempt on 200 random paths. Estimated runtime under 30 minutes.
- Not a trial (synthetic, no market data): nothing added to trials.csv or journal/topstep_sim_runs.csv; run
  settings in results/breakeven/<run_id>/meta.json only. QUESTION 2.
- Tests: trailing off keeps the floor static; consistency off passes at target with a big single day; synthetic
  shapes hit their win rate and E within tolerance; parity vectorised vs run_attempt; API fee proration.

## Task 2: data-cost quotes only
New research/cost_quotes.py (stdlib urllib, no new dependency), journal/results/data_cost_quotes.md.
- Calls: only `metadata.get_cost` and `metadata.get_billable_size` (REST GET hist.databento.com/v0/...), dataset
  GLBX.MDP3, schema ohlcv-1m, symbols RTY.FUT, YM.FUT, 6E.FUT, ZN.FUT, CL.FUT, GC.FUT with stype_in=parent (the
  same form as our ES/NQ download; I will check data/raw/*/metadata.json for the exact form used), windows
  2010-06-06..2018-12-31 and 2010-06-06..latest; ES mbp-1 for one sample month (2018-06). Nothing else: no
  timeseries.get_range, no batch.submit_job. API key from .env only, never printed or logged.
- Doc check (rule 3). Databento's metered-pricing page
  (databento.com/docs/api-historical/basics/metered-pricing) says: "Access to metadata, symbology, and account
  management is free." and "You will only be billed for usage of time series data." The get_cost reference page
  says it returns "The cost in US dollars" for a request and "The amount billed will be based on the actual amount
  of bytes sent". No page names get_cost / get_billable_size as free in so many words, and my fetch returned
  these lines through a summariser, not verbatim page text. I am therefore NOT sure enough. QUESTION 3.
- Table: instrument, window, cost $, billable size, fits in the remaining ~$66 credit (expiring ~late May 2027).
- Economic release times: list free official sources (BLS release calendar, Federal Reserve FOMC calendar, BEA
  release schedule) and a proposed config/events.yaml layout (date, time ET, event, source URL). Plan only; no
  file created and nothing downloaded in this task.

## Task 3: multiple-testing toolkit (missing parts)
Extend research/overfit.py; new research/proc_null.py; tests/test_overfit.py, tests/test_proc_null.py.
- (a)-(c): reuse effective_n, deflated_sharpe, pbo; document the method in the docstring. Cheap cross-check:
  eigenvalue effective N (Li and Ji 2005: sum over eigenvalues of the correlation matrix of I(l>=1) + (l - floor
  l)). Reported next to the clustering N, never used in place of it.
- (d) Hansen SPA, with White's Reality Check p-value reported from the same bootstrap. Stationary bootstrap
  (Politis-Romano), mean block 5 days, 2,000 resamples, benchmark = flat (0 P&L). Why SPA: our universe has many
  poor or irrelevant combos (1,960 rest on setups with no Stage 1 edge); White's RC p-value is inflated by them,
  SPA's studentised, recentred statistic is not. Why stationary: daily P&L is mildly dependent and the stationary
  bootstrap keeps the resample stationary. Tests: all-noise matrix -> p roughly uniform (rejection <= 5% +
  tolerance over 200 synthetic draws); one planted strong column -> p < 0.01; SPA <= RC on a matrix padded with
  bad columns.
- (e) Procedure-level null, working on stored per-combo trades (no re-backtesting): per shuffle, resample whole
  trading days as stationary blocks (mean 5) over the design partition; every combo's trades on a day move with
  that day, so cross-combo correlation stays and calendar structure is destroyed. Then rerun R1-R3 of P1 and P1b
  (eligibility, ranking, top-3 with the 0.7 correlation skip, conflict resolution, OOS stream) on the shuffled
  dates and record whether the design-phase screen passes. 200 shuffles minimum (I propose 500). Implementation:
  per-trade arrays (combo, day index, gross, net1, net2) in numpy; window statistics with bincount, so one shuffle
  costs seconds. The SAME round code is used for the real run in Task 5 (one function, two inputs).
  QUESTION 4 (what counts as a "pass" and whether the null must also remove the mean edge).
- Sanity: on pure-noise combo matrices (synthetic trades, gross mean 0, 2,744 combos with realistic correlation
  clusters), the false-pass rate over >= 200 draws must be <= 5%; if not, I report it and stop.

## Task 4: combo engine with sealed storage
New components/triggers.py (T1-T7), components/exits.py (E1-E6, 14 exit variants), components/intraday.py
(running RTH VWAP and sigma_V, ATR5 from 5-min bars, ATR1 over 60 bars, C20 and its 20-session same-clock
median, the level set L), research/combo_engine.py, config/combos_v1.yaml (the universe as config; a subset is
a smaller config). Tests: tests/test_triggers.py, tests/test_exits.py, tests/test_combo_engine.py.
- Design for speed (2,744 combos): per market, (1) setup states per session (existing setups.py); (2) every
  trigger event per session with its direction and level id (independent of the setup); (3) for every event x
  exit variant, the trade it would make, simulated once with the backtester's own primitives (entry_fill,
  bar_exit, cutoff_exit, round_trip, entry_allowed); (4) per combo, filter events by setup state, direction
  reading and active window, then walk them in time keeping one position at a time and at most one trade per level
  per session. Estimate: minutes, not the 3 hours in the procedures doc.
- Parity: for a sample of combos, replay the chosen entries through bt.run_prepared with a replay Strategy
  (E1, E2, E4, E5, E6 are expressible as fixed stop/target ticks + flat signals) and require identical trades.
  E3 (trailing stop moved each bar) cannot be expressed in the backtester's Signal; it gets hand-built bar tests
  using the same bar_exit primitive.
- Look-ahead tests for every setup (exists) and trigger: changing any bar at or after the signal bar's successor,
  or any later session, leaves earlier events unchanged; triggers read only closed bars; entry = next bar open.
- Sealed storage: one pass over 2010-06-07..2018-12-31 (warm-up reads earlier data only). Trades go to
  results/combos/v1/design/trades_<market>.parquet (session_date <= 2015-12-31) and
  results/combos/v1/sealed/trades_<market>.parquet. seal.py gains `open_sealed(path)` (raises SealError unless
  frozen) and `SealedWriter` (accepts rows, writes the sealed file, returns nothing: no counts, no stats, no log
  line). The engine's own loader is a new `components/data.load_dev_for_sealed_write(market)` which calls the seal
  module, asserts the caller is the combo engine's writer path, and never returns sealed bars to any other code.
  Tests: open_sealed raises while frozen is false and works when frozen (temp config); engine output, logs,
  trials rows and the returned frames contain no date >= 2016-01-01; the sealed file exists after a run.
  QUESTION 5.
- Also stored, design only: daily net matrix (sessions x combos) at 1 and 2 ticks per side, for Tasks 3 and 5.
- Ledger: trials.csv gets columns menu_version, procedure, look_id, partition (header migration, old rows blank).
  2,744 rows (menu_version v1, family combo_v1), stats from the design partition only.
- Report: runtime, trades per combo, trades per year 2010-2015 (design only; nothing about 2016-2018).
- Ambiguities I resolve as below unless told otherwise (QUESTION 6):
  a. E1 horizon per combo = the SHORTEST Stage 1 horizon that passed for that setup x market; if none passed
     (S1-S5, no setup) the horizon is the 14:59 close. S6 passed with negative E; same rule.
  b. "One trade per level per session": a level is used up only by a TRADED event, not by an event skipped
     because a position was open.
  c. Active window: from the setup's decision time (08:30 for S1/S2, 10:00 for S3-S5) to 13:00; from 09:00 for
     no setup and the 08:30 gates; T3 always 09:00-13:00. Entries after 13:00 never; exits run to 15:00.
  d. ATR5 = 14 completed clock-aligned 5-minute bars (built from 1-minute bars, may reach into the overnight
     session). Round levels on raw prices of the current contract.
  e. T7 follows any T1-type break (traded or not).

## Task 5: design-phase run (R1-R3 only)
New research/procedure.py (P1, P1b as registered; parameters in config/procedures.yaml, read-only once written,
with a test that the file matches the registered values), research/design_run.py.
- R1 select 2010-06-07..2012-12-31 trade 2013; R2 2011-2013 / 2014; R3 2012-2014 / 2015. Design partition only.
- Report: eligible cells per round, stand-aside rounds, selected cells, combined trade count, effective N (both
  methods), deflated Sharpe (N = effective N, Sharpe variance across combos over 2010-2015), PBO (CSCV, 16 blocks,
  2010-2015), SPA/RC p, persistence screen (pooled Spearman of training Sharpe vs next-year Sharpe across all cells
  meeting rule 1, each cell at its best training exit; permutation p by shuffling next-year Sharpe within each
  round, 10,000 permutations), Task 3e false-pass rate.
- Log: look D1 for P1 and D1 for P1b in trials.csv (look_id D1, procedure P1/P1b).
- CHECKPOINT C1 as written: Spearman > 0 with p < 0.10 AND false-pass rate <= 5%. Either way STOP. Sealed
  partition not opened; R4-R6 never run without the owner's freeze decision.

## Questions for the owner
1. Task 1 scale: per-trade spread MES {6, 12, 24} / MNQ {20, 40, 80} ticks and the three shapes above. OK, or
   other values?
2. Task 1 logging: synthetic, so not a trial. Keep it out of trials.csv and topstep_sim_runs.csv (meta.json only)?
3. Task 2: the docs say metadata access is free but do not name get_cost explicitly, and my quotes came through a
   summariser. Options: (a) you confirm on the live page / portal and I call; (b) I make ONE get_cost call on a
   one-day ES ohlcv-1m range and you check the portal usage page shows no charge before I do the rest; (c) skip
   the calls, write the table empty. I recommend (b). Also: OK to call the REST API with stdlib urllib rather than
   adding the databento package?
4. Task 3e, the brief's null shuffles whole days. That destroys calendar structure (so persistence) but KEEPS each
   combo's mean edge: a combo with real edge still looks eligible in shuffled data. Proposal: (i) "pass" in the
   design-phase screen = OOS R1-R3 stream net > 0 at 1 and 2 ticks AND persistence Spearman > 0 with p < 0.10;
   (ii) report two nulls: day-shuffle only (as the brief), and day-shuffle with a random sign flip of every
   combo's gross P&L per block (costs kept), which removes mean edge but keeps cross-combo correlation and tails.
   C1 uses (ii)'s false-pass rate, (i)'s reported beside it. Or tell me which.
5. Seal mechanics in Task 4: the engine must read 2016-2018 bars to write the sealed partition. I add one
   sanctioned loader used only by the sealed writer (above). OK?
6. Task 4 ambiguities a-e above: OK as stated?
7. 500 shuffles in Task 3e rather than the 200 minimum (cheap)?

## Order and model
Opus plans; Sonnet builds. Task 1, checkpoint; Task 2, checkpoint; 3; 4; 5. /clear between tasks, commit after
each, result.md one section per task, workbook refreshed after any run that writes results.
