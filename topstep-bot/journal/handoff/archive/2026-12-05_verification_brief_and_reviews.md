# Brief: verification round before any further strategy building (Tasks 1-5)

From: owner (Ethan), Strategy Research chat and outside deep research, checked and adjusted by the Build chat, 2026-12-04.
Read CLAUDE.md first. Opus writes the plan to journal/handoff/plan.md, then STOP for owner approval before building. Sonnet builds. /clear between tasks. Commit after each task. Results to journal/handoff/result.md (one section per task, appended as you go). Checkpoint after EACH task: report and wait for "continue" before starting the next.

## Spec files (in the repo)
- journal/research/setup-trigger-exit-menu.md (menu v1: setups S1-S8, triggers T1-T7, exits E1-E6, Stage 1 result)
- journal/research/adaptive-procedure-and-menu-versions.md (procedures P1 and P1b, rounds R1-R6, the seal, pass criteria PA-PF, counting)
If either is missing, stop and say so.

## ALREADY BUILT (reuse and extend; do NOT rebuild; read these before planning)
- Seal: config/research.yaml (seal.frozen: false) and research/seal.py (the ONE seal check; components/data.py, run_grid and the pre-checks call it; tests exist). Extend it to the sealed trade partition (Task 4). Do not create a second flag.
- Test budget: journal/trials.csv (trial ledger, research/trials.py) with daily series in results/trials/<trial_id>.parquet. This IS the test budget file; log every combo, test and look there (add columns if needed, e.g. menu_version, procedure, look_id).
- research/overfit.py already has effective_n (average-linkage clustering on 1 - rho), deflated_sharpe (paper example reproduced) and pbo (CSCV), all tested. Task 3 (a)-(c) = reuse these (document the method; add an eigenvalue-based effective N only as a cross-check if cheap).
- components/: base.py (Setup, Trigger/Exit stubs), features.py (per-session features), setups.py (S1-S8, tested, no look-ahead), data.py (sealed loader). Triggers T1-T7 and exits E1-E6 go here.
- research/backtester.py (fills, costs, stop-first, flat 15:00 CT, no trades across rolls), research/topstep_sim.py (Combine + XFA), research/validation.py (exam, gates G0-G13), research/export_results.py (workbook; refresh after runs).

## HARD RULES
1. 2016-01-01 to 2018-12-31 is SEALED. No script may read, summarise, plot or print anything from it until the owner sets seal.frozen: true in config/research.yaml. Enforced through research/seal.py; loading the sealed trade partition raises unless frozen. Add a test proving it.
2. 2019+ data is not touched in this round.
3. Do not buy or download any Databento data. Only free cost-quote calls (metadata.get_cost / get_billable_size). Before calling, check the Databento docs that the call does not bill and quote the doc line in the plan; if unsure, ask.
4. Every combination, test and look is logged and counted in journal/trials.csv. Do not edit P1 or P1b; any change is a new procedure (P2...) and needs owner approval.
5. Honest reporting: failures and stand-aside results stated as they are. No tuning against results.
6. CLAUDE.md rules still apply (config/topstep_50k.yaml and config/risk.yaml are not changed without asking).

## Corrections the Build chat made to the original task text
- Missing-bar rule: the menu doc's "more than 5 missing bars" is NOT used. Use the implemented rule (skip only if a run of missing minutes > 15 inside RTH), as Stage 1 does. A note in the menu doc says so.
- "Gate G1" in Task 5 is renamed CHECKPOINT C1 (G1 is a validation exam gate).
- API fee: research/topstep_sim.py includes the $49 monthly blocks and the $149 activation, but NOT the TopstepX API subscription (about $14.50/month with code "topstep"). It is one subscription per trader, not per account. In Task 1 model it as a separate monthly cost parameter in the analysis (default $14.50, shown with and without), not by editing config/topstep_50k.yaml.

## ORDER OF WORK
Tasks 1 and 2 are small and independent; then 3, 4, 5. Checkpoint after each.

### Task 1: break-even edge map (no new data)
Using research/topstep_sim.py, build synthetic net-P&L streams parameterised by trades per day (1, 3, 6), net expectancy per trade (ticks), win rate and payoff shape (include a skewed rare-big-winner shape and a high-win-rate fat-tail shape), at 10 micros as placeholder sizing, for MES and MNQ. Costs: $49 per 30-day block per attempt, $149 activation on passing, resets, plus the API fee as above. Output: expected net $ per Topstep attempt vs net expectancy per trade; the minimum net expectancy per trade (MES and MNQ, in ticks) and the daily Sharpe at which expected net per attempt > 0, and where it also beats the matched-random null p95 (G5 definition). Show the effect of the 55% consistency rule and of the trailing drawdown separately (switch each off in turn). Deliverable: journal/results/breakeven_edge_map.md (plus the data behind it in results/). Purpose: one concrete number every candidate must clear. Add it to the workbook's Definitions or Summary if simple.

### Task 2: data-cost quotes only (parallel, small)
Free cost quotes for ohlcv-1m: RTY and YM (and 6E, ZN, CL, GC if cheap to quote) for 2010-06-06 to 2018-12-31 and for 2010-06-06 to latest; plus an MBP-1 quote for ES for one sample month. Table with the remaining credit (about $66, expiring about late May 2027). Buy nothing. Also list free official sources for economic release times (BLS, Fed) with a plan to store them in config. API key from .env only. Deliverable: journal/results/data_cost_quotes.md.

### Task 3: multiple-testing toolkit (only the missing parts)
(a)-(c) reuse research/overfit.py (see above). Build:
(d) White Reality Check and/or Hansen SPA via stationary or moving-block bootstrap on a combo return matrix (state which and why).
(e) Procedure-level null: shuffle whole trading days (all combos' P&L for a day move together, block bootstrap, so cross-combo correlation stays and time structure is destroyed), re-run the rounds on each shuffled dataset, and record how often P1 and P1b pass their design-phase screens. At least 200 shuffles; it works on stored per-combo daily P&L, so no re-backtesting (propose a cheaper implementation in the plan if needed).
Sanity test: on pure-noise combo matrices the false-pass rate must be at most 5%; if it is not, report it and stop.
Unit tests on synthetic data for (d) and (e).

### Task 4: combo engine with sealed storage
Implement triggers T1-T7 and exits E1-E6 (incl. the 13 Stage 3 exit variants) in components/, and all 2,744 combos from menu v1 exactly as written (setup variant x trigger x exit x market, section 4.1 of the procedures doc). One backtest per combo over all dev data, trades stored in two partitions: design (up to 2015-12-31) and sealed (2016-01-01 onward), sealed partition guarded by research/seal.py. Parity with research/backtester.py (fills, costs, stop-first, flat 15:00 CT, no trades across rolls). Look-ahead tests for every setup and trigger. Every combo logged in journal/trials.csv (menu_version v1). The procedure runner takes the universe as a config so a subset can run later without rebuilding. Report runtime, trade counts per combo and per year (design partition ONLY; nothing about 2016-2018, not even counts).

### Task 5: design-phase run (R1-R3 only)
Select on 2010-2012 trade 2013; 2011-2013 trade 2014; 2012-2014 trade 2015. Run P1 and P1b exactly as registered on the design partition. Report: eligible cells per round, stand-aside rounds, selected cells, combined trade count, effective independent trials, deflated Sharpe, PBO, and the persistence screen (pooled Spearman between training-window Sharpe and next-year Sharpe across all cells meeting eligibility rule 1, with permutation p-value). Log the run as design look D1 for each procedure.
CHECKPOINT C1 (owner's thresholds; the owner may change them before the run): continue only if the persistence screen has Spearman > 0 with permutation p < 0.10 AND the procedure-level null false-pass rate (Task 3e) is at most 5%. If C1 fails: stop, write the report, do not open the sealed partition, wait for the owner. If C1 passes: still stop and wait for the owner's explicit decision to freeze. Never run the inner exam (R4-R6) without that decision.

## NOT IN SCOPE
Tick or order-book data, scalping, replication of any strategy with a sample from 2019 or later, any 2019+ or 2023+ data, other prop firms, personal brokerage accounts.

## For each task
Tests passing, files changed, what the result means in two sentences, and anything you were unsure about. Ask the owner before any decision not covered here.

---

# Plan review (Build chat for the owner, 2026-12-04): APPROVED, start with Task 1

Answers:
1. Task 1 scale and shapes: approved as proposed (MES 6/12/24, MNQ 20/40/80; symmetric, skewed rare-big-winner, high-win-rate fat-tail).
2. Task 1 is synthetic: not a trial. meta.json only; nothing in trials.csv or topstep_sim_runs.csv.
3. Task 2: option (b). Make ONE get_cost call (one day of ES ohlcv-1m), then STOP and ask the owner to check the Databento portal usage/billing page shows no charge. Only after the owner confirms, make the remaining get_cost / get_billable_size calls. stdlib urllib is fine (no new dependency). Never print or log the key.
4. Task 3e: approved as proposed. Design-phase "pass" = (i) OOS R1-R3 stream net > 0 at 1 and 2 ticks AND persistence Spearman > 0 with p < 0.10. Report both nulls; CHECKPOINT C1 uses null (ii) (day-shuffle + random sign flip of each combo's gross P&L per block, costs kept), because a false pass means passing when there is no edge. Null (i)'s rate is reported beside it.
5. Sealed writer loader: approved, with tests that sealed bars and sealed trades never reach any other code path (frames returned, logs, ledger, workbook, result.md).
6. Ambiguities a-e: approved as stated. For (a), record in the report which Stage 1 horizon each setup x market uses (it follows the menu's wording "the horizon that passed in Stage 1").
7. 500 shuffles: yes.

Also approved: the optional trailing=False argument in research/topstep_sim.py (default unchanged, existing tests unchanged), config/procedures.yaml with a test that it matches the registered P1/P1b values, the eigenvalue effective N as a cross-check only, Hansen SPA with RC reported.

---

# Task 3 review (Build chat for the owner, 2026-12-04): APPROVED; persistence screen amended before any real-data run

Excellent catch. Decision (owner approved through the Build chat; made BEFORE any real combo data exists, so it is not post-look):

P1 and P1b SELECTION is unchanged (eligibility, net-Sharpe ranking, top 3, 0.7 correlation skip, conflict rule). Only the EVALUATION criterion PE and the persistence half of CHECKPOINT C1 are amended, recorded as "PE v2" in journal/research/adaptive-procedure-and-menu-versions.md (add a dated change-log row; keep the original text, struck through or marked superseded):

PE v2 (persistence of skill, not of cost drag or market drift):
1. Score per cell and window = DRIFT-ADJUSTED GROSS Sharpe: per trade, gross P&L minus direction x (the market's mean move per minute over that training window or trade year, computed from all sessions in that window) x holding minutes; then the annualised Sharpe of the cell's daily sums as now. Costs are not in the score, so cost drag cannot create persistence; the drift term removes "long in a rising market".
2. Statistic: pooled Spearman between training-window score and next-year score across all cells meeting eligibility rule 1 (as now).
3. Significance against null (ii), not a plain permutation: the real Spearman must exceed the 90th percentile of the Spearman distribution from the 500 null (ii) draws (day-shuffle + sign flip), computed with the SAME PE v2 score. The plain within-round permutation p is still reported beside it.
4. Sanity, required before Task 5's real run: on the 200 synthetic noise universes from Task 3 (with costs ON), PE v2 must pass in <= 10% of draws. Also add a synthetic universe with a planted persistent edge in a few cells (e.g. 3 cells with a real per-trade gross edge of 1 round-trip cost in every year) and show PE v2 detects it in most draws. Report both rates. If the noise rate is above 10%, report and stop.

CHECKPOINT C1 becomes: PE v2 passes (point 3) AND the null (ii) design-screen false-pass rate <= 5%. Everything else in C1 unchanged: either way STOP after Task 5, sealed partition not opened.

Order: do Task 4 next (it does not depend on this). Build PE v2 and its sanity runs (point 4) at the start of Task 5, before the real design run, and report them at the Task 5 checkpoint.
