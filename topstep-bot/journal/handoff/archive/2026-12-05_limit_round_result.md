# Result: limit-order entries + new markets (brief in review.md, plan in plan.md)

## Task 1: limit-order fill model (done 2026-12-05)

### Changed files
- strategies/base.py: Signal gains `order_type` ("market" default | "limit"), `limit_price`,
  `expiry_bars`, `expiry_ct`; new side "cancel".
- research/backtester.py: `limit_fill`, `expiry_epoch_min`, signal checks, resting orders in the bar loop.
- components/exits.py: `limit_entry_bar`; `simulate(..., limit=, until=)` on the same fill function;
  `Trade.limit`; `costs()` charges entry slippage only for market entries.
- live/run_bot.py: a signal with `order_type` other than "market" is rejected (BAD_SIGNAL). Without this the
  new field would have been ignored and a limit signal sent as a market order.
- tests/test_limit_orders.py (new), tests/test_live_bot.py (one test for the rejection).

### Rules as built
- Fill: a later bar trades 1 tick through the limit; fill = limit; no entry slippage; fees unchanged.
- Cancelled: expiry, cutoff, data gap > max_fill_gap_minutes, session end, "cancel". A new entry signal
  replaces the resting order (not counted as cancelled). A "flat" signal while flat leaves it resting.
- `expiry_bars` = N: may fill in the next N bars. `expiry_ct` = M: no fill in a bar starting at or after M;
  M >= 17:00 means the evening that opens the session.
- Fill bar: only the stop is checked (owner answer 1), filled at the stop price - slippage, also when the bar
  opened beyond it.
- Limit prices off the tick grid raise an error.

### One reading not covered by the plan (components/exits, E6)
For a limit entry, the E6 "best excursion" counts only the fill bar's CLOSE, not its high (low for shorts),
because that extreme may have traded before the fill. Same reasoning as owner answer 1. Affects E6 limit
trades only.

### Checks
- Tests: 506 passed before; 541 passed after. No existing test changed.
- Parity, limit trades: backtester = combo engine on synthetic data for E1, E2 (two variants), E4, E5, E6_30.
  E3 cannot be expressed as a backtester Signal; its fill-bar rule has a direct test.
- Market orders unchanged: trades, daily and counters digests identical before and after on synthetic data
  and on ES design data 2010-06-07..2015-12-31 (dummy strategy, seeds 1 and 2).
- Stored menu v1 combos: parity_check, 20 per market on design data, all identical to the stored trades and
  to the backtester.
- These runs are engine checks: no trial rows, no result files, workbook not refreshed.

### Note for Task 5
Stored combo trades have no entry-type column; c1/c2 already carry the right costs. Any code that rebuilds
costs from the exit reason alone must be checked before T2L/T5L results are used.

## Task 2: data quotes and purchase proposal (done 2026-12-05, nothing bought)

Changed: research/cost_quotes.py (mode `markets`; `stype_in` allow-list parent | continuous; the endpoint
allow-list is unchanged), tests/test_cost_quotes.py (3 tests added; file: 10 passed),
journal/results/data_purchase_proposal.md (new).

Calls: 24 free metadata quotes (results/cost_quotes/20261205-164150_markets.json). No data endpoint called.
Result: v.0 + v.1 is cheaper than parent for all four markets. ZN $22.80, 6E $24.60, GC $30.04, CL $38.28.
Proposal: ZN + 6E v.0 + v.1, full window, $47.40 (credit about $66, owner's figure, not checked). No three
markets fit.
Not verified: that v.0 + v.1 holds both contracts at every roll; raw-symbol mapping for continuous downloads.
Both are Task 3 checks.
No strategy results written: workbook not refreshed.

STOP: waiting for the owner's written approval of an exact list and total.

## Task 3: download and pipeline for ZN and 6E (2026-12-05) - one part waiting for a decision

Owner approval: ZN.FUT + 6E.FUT parent, ohlcv-1m, quoted $53.52, stop above $56. Re-quote $53.5201.
Billed (Databento job details): ZN $24.909, 6E $28.611, total $53.52. Ledger: journal/data_purchases.json.
Inspection report: journal/2026-12-05_raw_data_inspection_zn_6e.md.

### Done
- research/data_download.py (new; tests/test_data_download.py): only the approved list, re-quote with the $56
  cap, one batch job per market, never retried, hashes checked, billed cost recorded.
- research/data_pipeline.py + config/sessions.yaml `markets:`: per-market roll rule, expiry rule, no 15:15 halt,
  own closure calendar. 2023+ in *_holdout.parquet.
- ES/NQ: all 12 processed parquet files and the report rebuilt byte-identical (rebuilt into a scratch folder;
  no automated test for this, only for the unchanged ES/NQ settings).
- Forced-roll backstops: ZN 11 weekdays, 6E 0. My first values (17 and 2) fired before volume moved (64 of 67
  and 66 of 66 rolls forced). New values set from volume crossover timing in 2010-2015 (volumes only).
- research/inspect_raw.py: new markets list no price examples from 2016 on.
- config/contracts.yaml: ZN, 6E, M6E; `new_market_contract` (separate key, so the existing test on
  `default_contract` stays as it is); correlation-group note. GC and CL not bought, not added.
- research/backtester.py load_market, components/data.py: accept configured markets; seal and holdout tests for
  zn and 6e (tests/test_new_markets.py).
- Tests: 567 passed. parity_check on stored menu v1 combos (10 per market, seed 2): all ok.

### Not done: waiting for the owner (new design decisions, Opus rule in the plan review)
A. Research tick for new markets. The plan says: thread tick size through features, intraday, setups, triggers,
   exits, procedure, combo_engine, stage1, proc_null. 6E/M6E prices are decimals: comparisons such as
   close >= level + 2 ticks then fail on float error unless tolerances are added in many places, including the
   shared fill functions. Proposed instead: convert new-market prices once, at load, to research units
   (price / tradable tick x 0.25). All grids become exact, the engine and fill rules stay untouched, ES/NQ
   cannot change, and $ P&L is the same (point value = tick value / 0.25). Cost: stored new-market prices and
   limit prices are in research units, not quoted prices.
B. 6E roll gap (see the inspection report, point 1). Proposed: for ZN and 6E use the median of new minus old
   over the last 60 common minutes of the decision session; ES/NQ unchanged. Changes adj_offset only.

Until A is decided the combo engine does not run on zn or 6e (no round-level setting for them in
config/combos_v1.yaml).


## Check C: one-minute moves in the processed front month (2026-12-05) - STOP, Task 4 not started

Design period only (2010-06-07..2015-12-31, loaded through components/data.load). No data changed, no file
written except this one, no strategy run, workbook not refreshed.

### Counts (close to close, consecutive bars of the same contract)

| | bars | over 0.5% | over 1% | over 0.5% / 1%, bars at most 5 min apart |
|---|---|---|---|---|
| 6E | 1,883,747 | 4,044 | 884 | 3,995 / 874 |
| ZN | 1,717,704 | 24 | 2 | 20 / 1 |

6E also has 20,087 bars whose high or low is more than 0.5% beyond both neighbouring closes (4,894 over 1%).
ZN has 1 (0 over 1%).

### 10 largest 6E moves (bar start, Chicago time)

| Date | Time | Move |
|---|---|---|
| 2015-08-24 | 15:57 | +2.307% |
| 2015-06-02 | 12:20 | +2.250% |
| 2015-08-24 | 15:56 | -2.238% |
| 2015-06-02 | 12:19 | -2.218% |
| 2011-10-31 | 15:42 | +2.211% |
| 2011-10-27 | 12:15 | -2.156% |
| 2011-10-31 | 15:43 | -2.149% |
| 2011-10-27 | 12:16 | +2.145% |
| 2011-10-27 | 15:02 | +2.095% |
| 2011-10-27 | 15:01 | -2.059% |

All ten are jumps to a far price and straight back (or the return leg of one).

### Verdict: 6E front month is NOT clean; ZN is
- 6E: thousands of off-market prints in the front month itself. Of 18,991 bars more than 0.5% outside the
  surrounding price level (and with a prior-session reference), 17,644 (93%) have the off price within 0.05% of
  the previous session's 13:59 CT close. In sessions with 10 or more such bars, the median session has all of
  them at one single price. Inference, not verified: trades booked at or near the prior settlement (for example
  calendar-spread legs). They cluster around the quarterly rolls: of bars flagged at 0.2% (below), 68% fall on
  the 5th-20th of Mar/Jun/Sep/Dec, which hold 18% of all bars.
- ZN: the large moves seen are mostly at 07:30 CT release times or the Sunday open. No filter proposed.

### Proposed filter F6E (6E only; NOT applied; needs owner approval)
1. Reference levels, per bar, within the same session and contract: P = median of all O, H, L, C values of the
   up to 15 bars before; Q = the same for the up to 15 bars after; the bar itself excluded (if one side is
   empty, use the other).
2. Band = [min(P, Q) x 0.998, max(P, Q) x 1.002]. A real jump stays inside it because it spans both levels.
3. Open or close outside the band: drop the bar (a missing minute; no price is made up).
4. Otherwise a high outside the band becomes max(open, close); a low outside it becomes min(open, close).
5. A session with more than 10% of its bars touched by 3 or 4 is marked excluded.
6. Same rule, same constants, for 2016 onwards; report counts only.

Effect on 6E design data (computed in memory):
- 9,333 bars dropped (0.50%), 18,015 highs and 19,257 lows trimmed; 1,196 of 1,454 sessions touched.
- Moves over 0.5% (bars at most 5 min apart): 3,995 -> 151 before rule 5, 23 after it. Over 1%: 874 -> 13 -> 0.
- Rule 5 excludes 92 sessions (6.3% of design sessions).

### Limits of the filter
- Off prints closer than 0.2% (about 22 M6E ticks) to the market are NOT removed. How many remain is unknown.
  At a 0.1% band 0.96% of bars are dropped against 0.50% at 0.2%, but that band also catches more real movement.
  A false wick fills a resting limit order that could not have filled, then "reverts": this flatters exactly the
  T2L/T5L fade triggers of Task 4.
- The filter uses later bars. It is data cleaning, not a signal, but a live feed cannot be cleaned this way.
- Trimming can remove a real extreme, which would hide a stop.
- X = 0.2%, 15 bars and 10% were picked from the counts above (no P&L or strategy result was looked at).
- The 6E ADR20 used for the Task 4 disaster stop is computed from highs and lows, so 6E constants must wait.

### Decision needed (owner)
- (a) Approve F6E as written, or
- (b) park 6E and run Task 4 and D3 on ZN only (builder's recommendation: the remaining false fills in 6E cannot
  be measured from one-minute bars), or
- (c) another rule.


## Check C decision and ES/NQ check (2026-12-05)

Owner: option (b). **6E is parked** (bought, processed, prior-settlement prints in the front month around rolls);
F6E not applied, not counted as a trial. Task 4 and D3 use ZN only.

ES/NQ, design period 2010-06-07..2015-12-31, front month, same contract. Counts only; nothing written.

| | ES | NQ |
|---|---|---|
| bars | 1,928,619 | 1,770,585 |
| close-to-close over 0.5% / 1% | 112 / 19 | 106 / 15 |
| bars with high or low > 0.5% beyond both neighbour closes | 16 | 18 |
| of those, with a previous-session 13:59 reference | 15 | 15 |
| of those, off price within 0.05% of it | 0 | 0 |
| in-session moves > 0.5% reverting within 5 bars | 20 | 18 |
| of those, far end within 0.05% of the 13:59 close | 1 | 2 |

Also tried the 14:59 and 15:14 closes (equity settlement times): of the spike bars, 1 ES bar (15:14), no NQ bar.
Method check on 6E: 4,044 / 884 moves (as check C), 20,077 spike bars (check C: 20,087; here both neighbours must
be the same contract), 16,995 of 18,386 at the 13:59 close. **Verdict: ES and NQ clean; continued.**

## Task 4: menu v2 components and ZN constants (done 2026-12-05) - CHECKPOINT, Task 5 not started

No menu v2 combo and no ZN combo was run on real data.

### Changed files
- components/triggers.py: T2L, T5L (candidate fills of resting orders).
- research/combo_engine.py: limit triggers; tick values from contracts.yaml; parity replay sends limit orders.
- research/backtester.py, components/data.py: research units (decision A); `research_contract`.
- research/data_pipeline.py, config/sessions.yaml: ZN/6E roll gap = median of 60 common minutes (decision B).
- research/market_constants.py, config/combos_v2.yaml (new); research/procedure.py: cost bar of an added market.
- research/stage1_setups.py (`--markets`), config/research.yaml (zn cost), research/export_results.py (tab
  "Stage 1 ZN"; the ES/NQ tab stays).
- tests/test_menu_v2.py (new, 24 tests). contracts.yaml and the inspection report: 6E parked, corrections.

### Constants (config/combos_v2.yaml)
ZN: round level 1.0 point (16.0 research units); round trip 2.2 ticks; cost bar P1 4.4, P1b 3.3; disaster stop
13 ticks (24 x 29.55 / 55.2 = 12.85); E1 = 14:59 close for every setup. Universe: ZN 1,764 combos; ES/NQ 784 new.

### Stage 1 on ZN (run 20261205-181639_stage1_zn)
32 tests (brief says "64 per market"; the v1 design has 32 per market, 64 for ES+NQ, and was run unchanged).
**0 pass.** S8 control passed (E > 0, t >= 2 at every horizon; weakest h120 +1.86 ticks, t 3.56). No S8 test
reaches the 4.4-tick bar. 32 rows added to journal/trials.csv (menu_version v2) and precheck_runs.csv; workbook
refreshed.

### Open point for the owner: S8 on ZN starts late
ZN's evening session opened 30 minutes after 17:00 CT in 2010 and for most of 2011 (first-bar median in the data).
sigma_D is "exactly as vm_idx", which needs a bar in 17:00-17:05, so ZN has no valid volatility session in 2010 and
60 of 258 in 2011. With the 252-session warm-up, S8 has a state from late 2012 (49 sessions, none "high") and first
turns on in 2013. Effects: no ZN S8 combo can be eligible in R1; Stage 1 S8 has only 3 years with data, so it could
not pass the 4-year rule. NOT changed. Choices: (a) keep the literal rule (builder's recommendation: Stage 1 on ZN
has now been seen, and S8 cleared no cost bar), or (b) start ZN's sigma at the session's first bar and re-run ZN
Stage 1 as a second, counted run.

### Readings fixed before any run (config/combos_v2.yaml `readings`; overrule before Task 5 if wanted)
- Several orders trading through in one bar: the one reached first from the bar's open fills.
- T5L places its order even when the close is already beyond the band (filled at the limit).
- A level between two ticks (half-tick roll offset) rests its limit rounded away from price.
- The T2L "close 2 ticks beyond cancels" rule never acts first: such a bar has already traded through the limit.
- Signal bar of a limit trade = the bar before the fill (ATR5, stop and target distances).

### Corrections to earlier statements
- 6E has half-tick prices in 2010-2015 (1,616 bars); the inspection report and decision A said none. Decision A's
  rounding rule is built for 6E; ZN raises on any off-grid price.
- Bar counts in the inspection report's processed table did not match the files (see its addendum).

### Checks
- Tests: 591 passed.
- Research units: ZN design sample (dummy strategy, first half of 2012) gives identical $ P&L in quoted and
  research units; converting back reproduces the quoted prices.
- T2L/T5L on synthetic data: engine = an independent bar-by-bar replay of the resting orders; engine = backtester
  for E1, E2, E4, E5, E6_30.
- Stored menu v1 combos: parity_check, 20 per market (seed 3), all ok.

### Still to build in Task 5
combo_engine.run for the v2 market subsets and output folder; proc_null synthetic specs for ZN; check that nothing
rebuilds costs from the exit reason alone (Task 1 note); run time of T2L/T5L on full data is not measured.

## Task 5: design looks D2 and D3, R1-R3 only (done 2026-12-05) - STOP

Sealed partitions not opened, R4-R6 not run. Reports: journal/results/design_look_D2.md, design_look_D3.md.

### Cost check first (Task 1 note)
The combo path never rebuilds costs from the exit reason: c1 / c2 are written by components/exits.costs from the
entry type and the slipped flag, and the universe, procedures and nulls use those columns. research/validation.py
(matched null of the validation exam) still assumes market entries; it was not used here and needs a check before
any limit strategy goes to an exam.

### Runs
- Engine, menu v2: run 20261205-191659_combos_v2, 2,548 new combos (ES 392, NQ 392, ZN 1,764), 1,710,506 design
  trades, 108 s (time sample first, so no 2-hour report was needed). 2,548 ledger rows (menu_version v2).
- Parity, results/combos/v2/design/parity.json: 20 combos per market, all equal to the stored trades; all non-E3
  ones identical in research/backtester.py (ES, NQ: all T2L / T5L; ZN: 10 of 20 are T2L / T5L).
- D2: run 20261205-192022_design_D2. D3: run 20261205-192441_design_D3. 500 + 500 null draws each, resumable.
  4 ledger rows (looks D2, D3). Workbook refreshed.

### Results
| | D2 ES/NQ, 3,528 combos, POST-LOOK | D3 ZN, 1,764 combos, clean |
|---|---|---|
| eligible combos R1 / R2 / R3 (P1 and P1b) | 0 / 0 / 0 | 0 / 0 / 0 |
| OOS trades, net at 1 and 2 ticks | 0, $0, $0 | 0, $0, $0 |
| deflated Sharpe | n/a (no stream) | n/a (no stream) |
| PE v2 Spearman vs null (ii) q90 | 0.095 vs 0.100: FAIL | 0.200 vs 0.094: PASS |
| null (ii) false pass P1 / P1b | 0.4% / 1.8% | 0.0% / 0.0% |
| null (i) false pass P1 / P1b | 1.4% / 4.6% | 0.0% / 0.6% |
| effective N, clustering / eigen | 333 / 812 | 194 / 489 |
| PBO | 0.092 | 0.065 |
| Hansen SPA p | 0.9965 | 1.0000 |
| CHECKPOINT C1 | FAIL, FAIL | PASS, PASS |
| practical gate (a round with a selection) | no | no |
| C1 and gate | FAIL | FAIL |

No T5 / T5L cell was selected, so there is no worst-day figure for a selection.

Limit entries (design, all combos, ticks per trade, market entry -> limit entry):

| | gross | net at 1 tick |
|---|---|---|
| ES T2 -> T2L | -0.619 -> -0.876 | -3.433 -> -2.679 |
| ES T5 -> T5L | +0.183 -> -0.921 | -2.646 -> -2.726 |
| NQ T2 -> T2L | -0.442 -> -1.158 | -4.704 -> -4.423 |
| NQ T5 -> T5L | +0.118 -> -2.062 | -4.180 -> -5.339 |
| ZN T2 -> T2L | -0.464 -> -0.922 | -2.512 -> -1.954 |
| ZN T5 -> T5L | -0.419 -> -1.178 | -2.481 -> -2.206 |

Limit entries save about 1 tick of cost per trade and lose gross on all six pairs (the pairs also take different
trades). Net stays negative everywhere; T5L is worse than T5 net on ES and NQ. Likely cause, not tested: a fill
that needs a trade-through selects the moves that keep going.

D3's PE v2 pass is carried by persistently bad cells: without T2L / T5L the Spearman is 0.044 (no verdict, null
not recomputed), and the top training quintile is negative the next year. It is not evidence of a tradable edge.

### Changed files
research/combo_engine.py (new_combos, look universes D1-D3, parity sample with limit triggers, market moves
written by the CLI), research/design_run.py (--look D2 | D3, practical gate, rule / trigger / worst-day tables,
refuses a look already in the ledger), research/procedure.py (cost bar looked up once per market),
config/combos_v2.yaml (stored_in_v1), tests/test_looks.py (new).

### Checks and limits
- Tests: 595 passed (full suite, before the runs; no code changed afterwards).
- Synthetic ZN specs for research/proc_null (listed as still to build after Task 4) were not built: no step of
  this task uses synthetic ZN data, so PE v2 has no ZN-specific noise sanity run.
- The PE v2 splits in both reports were computed after the runs with a one-off script that is not in the repo.
- As recorded before: no ZN S8 combo can be eligible in R1.
