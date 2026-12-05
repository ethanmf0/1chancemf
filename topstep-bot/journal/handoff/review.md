# Brief: limit-order entries (menu v2) + new markets, design looks D2 and D3

From: Build chat for the owner, 2026-12-05. Owner decision after design look D1 (P1 and P1b stood aside in R1-R3; Hansen SPA p 0.977; the one persistent gross effect, ES T5 VWAP band fade, is smaller than costs): do BOTH (1) model limit-order entries to cut costs on fade-type triggers, and (2) test new markets with the same engine.
Read CLAUDE.md, journal/research/*.md and journal/handoff/archive/2026-12-05_verification_result.md first. Opus writes the plan to journal/handoff/plan.md, then STOP for approval. Sonnet builds. /clear between tasks. Commit after each task. Results appended to journal/handoff/result.md. Checkpoint after EACH task (report, wait for "continue"). Long runs: crash-safe and resumable (append results as they finish), as in Task 5.

## Hard rules (unchanged)
- Seal: 2016-01-01..2018-12-31 sealed for EVERY market (research/seal.py; new markets included). Sealed trade partitions write-only. Never opened without the owner's freeze.
- Validation 2019-2022 and holdout 2023+ untouched (new markets get *_holdout.parquet like ES/NQ).
- Everything logged and counted in journal/trials.csv (menu_version, procedure, look_id, partition).
- P1 and P1b are frozen text: run them unchanged (their fixed tick thresholds stay as written, even where limit entries make the real cost lower; that is conservative). Any change = P2 and needs owner approval.
- Honest reporting, no tuning against results.
- Money: Task 2 spends Databento credit ONLY after the owner approves the exact quote in writing.

## HONESTY LABEL
Limit entries for fade triggers came from looking at D1 (ES T5). Menu v2 on ES/NQ is therefore POST-LOOK and labelled so everywhere (design look D2 is weaker evidence). The new markets have never been looked at: their look (D3) is clean. Report D2 and D3 separately; never pool them into one headline.

## Task 1: limit-order fill model (engine upgrade, default unchanged)
- research/backtester.py: Signal gains an optional limit entry: order_type "limit", limit_price, and expiry (bars, or until a given CT minute). Default stays a market order filled at the next bar open with slippage; ALL existing behaviour and tests unchanged.
- Fill rule (conservative): a buy limit fills only when a later bar's LOW trades at least 1 tick BELOW the limit (sell: HIGH at least 1 tick above); fill price = the limit price exactly (no price improvement even if the bar opens through it); no entry slippage; fees as now. An order not filled by expiry is cancelled. Not filled across a data gap > max_fill_gap_minutes. Never fills at or after the session cutoff. Same-bar rule: if the fill bar also hits the stop or target measured from the fill, apply the existing stop-first convention and say so in a test.
- Stops stay market orders with slippage. Targets keep the existing rule (1 tick through, filled at the target price). Time exits stay market.
- The combo engine's trade simulator (components/exits.py) uses the same fill primitive (parity test, as in Task 4).
- Tests: trade-through required (touch at the limit does not fill), fill price = limit, expiry, gap, cutoff, stop/target from the fill price, parity backtester vs combo engine, a market-order run identical before and after the change.

## Task 2: data quotes and purchase proposal (STOP for owner approval before buying)
- Free get_cost / get_billable_size quotes (research/cost_quotes.py allow-list) for ohlcv-1m, 2010-06-06..2026-11-28, for ZN, 6E, GC, CL in BOTH forms: parent (<ROOT>.FUT, as quoted on 2026-12-04) and continuous front month by volume if Databento offers it for GLBX (e.g. <ROOT>.v.0 or .c.0; check the symbology docs and say which matches our ES/NQ volume-roll pipeline). Continuous may be far cheaper (parent includes spreads).
- Propose a basket that fits the remaining credit (owner figure about $66; quote total must not exceed it), preferring markets that are (a) tradable on TopstepX with a micro or a small contract, (b) NOT in the ES/NQ correlated group. Default proposal if it fits: ZN + 6E full window; add GC or CL if the continuous quote leaves room.
- The full window (to 2026-11-28) is needed: the exam (2019-2022) and holdout (2023+) must exist for any market we develop on.
- Write journal/results/data_purchase_proposal.md, then STOP. The owner approves an exact list and total before any download.

## Task 3: download and pipeline for the approved markets
- Download exactly the approved list (record the actual billed amount). Run them through research/data_pipeline.py: continuous front month by volume roll (or the continuous symbology chosen in Task 2 if it matches), adj_offset, excluded/holiday/early-close sessions, 2023+ to *_holdout.parquet, inspection report like journal/2026-11-29_raw_data_inspection.md.
- config/contracts.yaml: add each market and its Topstep tradable contract. TopstepX round-turn fees verified by the Build chat on 2026-12-05 from https://help.topstep.com/en/articles/8284213: ZN $2.62, ZF $2.32, ZB $2.76, 6E $4.22, M6E $1.00, GC $4.32, MGC $1.92, CL $4.02, MCL $1.72 (ES/NQ $3.78, MES/MNQ $1.22 unchanged). Tick sizes and values from the CME contract specs (cite the URL): e.g. ZN tick 1/64 of a point = $15.625 (no micro: trade 1 ZN); 6E tick 0.00005 = $6.25, M6E tick 0.0001 = $1.25 (the micro tick is twice the 6E tick: research uses 6E prices, costs and slippage are counted in M6E ticks); GC tick 0.10 = $10, MGC tick 0.10 = $1; CL tick 0.01 = $10, MCL tick 0.01 = $1. Fee config is not a protected file, but put the source URL and date beside every value.
- Topstep: flat by 15:10 CT applies to every product; our flat time stays 15:00 CT for all markets.
- Correlation group: each new market is its own group for the cross-account hedge rule unless Topstep says otherwise (note for the later multi-account work).

## Task 4: menu v2 components and per-market constants (fixed BEFORE any new-market result is seen)
- New triggers (menu v2; T1-T7 unchanged):
  - T2L level fade with a resting limit: for each level lambda in L, when the previous bar closed below lambda and within 4 ticks of it, rest a SELL limit at lambda (mirror: BUY limit at lambda from above); fills by the Task 1 rule (trade-through by 1 tick); direction away from the level; one per level per session; the order is cancelled when a bar closes beyond lambda by 2 ticks (the T1 break) or at 13:00 CT.
  - T5L VWAP band fade with a resting limit: from 20 minutes of RTH data, rest a SELL limit at VWAP + 2 sigma_V and a BUY limit at VWAP - 2 sigma_V, re-priced at each bar close; fills by the Task 1 rule; after a fill, no new order on that side for the rest of the session (one fade per side per session; unlike T5, no re-entry after stop-outs).
- Universe v2 = 14 setup variants x 9 triggers (T1-T7, T2L, T5L) x 14 exits per market. ES/NQ: only the 2 x 14 x 14 x 2 = 784 new T2L/T5L combos are new (the 2,744 v1 combos are already stored and counted). New markets: 1,764 combos each.
- Per-market constants for the new markets, by rule (not chosen from results):
  - Session clock, RTH, decision times, 13:00 trigger cut-off and the 14:59 close are the same CT clock as ES/NQ.
  - Round levels: 6E 0.0050, ZN 1.0 point, GC 10.0, CL 1.00 (conventional handles).
  - Disaster stop (E1) = round(24 ES ticks x (median ADR20 of the market in its ticks / median ADR20 of ES in ES ticks)), medians over 2010-06-07..2012-12-31 only (inside R1's training window). Same scaling for the stop grids that the menu states in ES ticks, if any.
  - Cost bar = 2 x the market's round-trip cost in its tradable-contract ticks at 1 tick per side + fees; P1/P1b eligibility rule 2 for a new market uses that market's own 2x (P1) / 1.5x (P1b) bar, computed the same way the registered text does for MES/MNQ (the registered text names only MES and MNQ; extending the same formula is a mechanical extension, recorded as such, not a P2).
- Stage 1 on each new market (64 tests per market, 2010-06-07..2015-12-31, same design and pass bar formula with the market's own cost), logged and counted; E1 horizons from it as for ES/NQ. S8 control must pass on each market or the run fails.
- Write these constants to config (config/combos_v2.yaml) with the date, before running Task 5.

## Task 5: design looks D2 and D3 (R1-R3 only), then STOP
- Combo engine one pass per market over dev data with design/sealed partitions (as Task 4 of the verification round). Parity checks for a sample incl. T2L/T5L.
- D2 = P1 and P1b on the ES/NQ menu v2 universe (2,744 v1 + 784 new), labelled POST-LOOK. D3 = P1 and P1b on the new markets' universe (clean). Run separately.
- Per look: eligible combos/cells per round, stand-asides, selected cells, OOS trades and net at 1 and 2 ticks, effective N, deflated Sharpe if a stream exists, PBO, Hansen SPA, PE v2 with its null (ii) 90th percentile, null (i)/(ii) design-screen false-pass rates (500 each), worst single day for any T5/T5L selection, per-trigger gross vs net with limit entries vs the market-entry T2/T5.
- CHECKPOINT C1 per look as defined (PE v2 AND null (ii) false-pass <= 5%) PLUS a practical gate: at least one round with a non-zero selection. Either way STOP. Sealed partitions are not opened; R4-R6 never run without the owner's freeze decision.

## Not in scope
Tick or order-book data, scalping, 2019+ data, other prop firms, live trading.

---

# Plan review (Build chat for the owner, 2026-12-05): APPROVED, start with Task 1

The plan is journal/handoff/plan.md (read it; a fresh session has no memory of writing it).
Answers:
1. Target on the limit-fill bar: CANNOT fill there; only the stop is checked on the fill bar (stop-first). Stricter is right.
2. Pending limit and a data gap > 15 minutes: cancel the order.
3. Tradable tick: yes. Every tick-denominated rule uses the tradable contract's tick (M6E 0.0001, ZN 1/64, MGC 0.10, MCL 0.01); 6E levels and limit prices rounded to it.
4. T2L/T5L readings: approved (used up only by a filled trade; a cancelled order can re-arm; orders rest only while flat; T5L prices rounded away from VWAP).
5. D3: one universe across all new markets.
6. Data: yes, quote parent, v.0 and v.1, and propose v.0 + v.1 if cheaper. Still NO purchase until the owner approves the exact list and total.
Model: Sonnet builds from this approved plan (owner's usage limit). Opus only if a task needs a new design decision; then stop and ask.

---

# Task 3 review (Build chat for the owner, 2026-12-05): purchase OK; decisions A and B

Purchase: $53.52 billed, within the $56 cap, hashes checked. Owner to confirm the remaining credit on the portal.

A. Research units: APPROVED, convert new-market prices once at load to research units = price / tradable tick x 0.25 (ZN tick 1/64; 6E -> M6E tick 0.0001), so engine, fill rules and ES/NQ stay untouched. Conditions:
   - 6E has 0.00005 half-tick prices after 2015 (none in design). Round to the M6E grid at load: open and close to nearest, HIGH up (ceil), LOW down (floor) (keeps OHLC valid and is conservative for stops). Report how many bars were rounded per year, counts only (no prices) for 2016+.
   - Log returns, VWAP, ADR and all ratios are scale-invariant; add a test that a sample of design trades gives identical $ P&L in quoted units and in research units, and a test that converting back reproduces the quoted prices on the grid.
   - Round levels in research units: 6E 0.0050 -> 12.5, ZN 1.0 point -> 16.0 (64 x 0.25). Write them into config/combos_v2.yaml with the conversion shown.
   - Reports show prices in quoted units (convert back) where a price is printed.
B. Roll gap for ZN and 6E: APPROVED, median of (new - old) over the last 60 common minutes of the decision session; ES/NQ unchanged.

C. NEW, check before Task 4: the raw 6E file has 3,937 one-minute moves over 1% (ZN: 1). Report the count of one-minute moves over 0.5% and 1% in the PROCESSED 6E front month for the design period only (2010-06-07..2015-12-31), with the 10 largest (date, time, size; design dates only). If more than a handful are off-market prints in the front month, STOP and propose ONE pre-stated bad-print filter (e.g. a bar whose high or low is more than X from both neighbouring closes is clipped) for owner approval. Do not change data before that approval. If the front month is clean (spikes are only in back months/spreads), say so and continue.

Then continue with Task 4 as planned (Sonnet).

---

# Check C review (Build chat for the owner, 2026-12-05): option (b), park 6E

Decision: (b). 6E is PARKED; Task 4 and design look D3 run on ZN only. Reason: the T2L/T5L limit triggers are exactly what false wicks fake (a bad print fills a resting order and "reverts"), and prints closer than 0.2% cannot be measured from 1-minute bars. A filter chosen after counting would also be a data decision we cannot validate. Record in the docs: 6E bought, processed, parked for dirty prints (prior-settlement prints in the front month around rolls); revisit only with trade-level data that carries condition flags. F6E is NOT applied and not counted as a trial.

Also, before Task 4 (counts only, design period 2010-06-07..2015-12-31, front month as used by the engine): run the same check on ES and NQ: close-to-close moves over 0.5% and 1% between consecutive bars of the same contract, and bars whose high or low is more than 0.5% beyond both neighbouring closes, plus the share of those within 0.05% of the previous session's 13:59 CT close. If ES or NQ show the same prior-settlement pattern in more than a handful of bars, STOP and report (D1 and Stage 1 used that data). If clean, say so and continue.

Then Task 4 on ZN only (constants, Stage 1 on ZN with the S8 control, T2L/T5L), then Task 5: D2 (ES/NQ v2, POST-LOOK) and D3 (ZN, clean). D3 is a one-market universe.

---

# Task 4 review (Build chat for the owner, 2026-12-05): APPROVED, go to Task 5

- ES/NQ bad-print check: clean (0 prior-settlement spikes). D1 and Stage 1 stand.
- ZN S8 late start: (a) keep the literal rule. ZN Stage 1 has been seen, so changing sigma's start now would be a post-look change for no gain (S8 cleared no cost bar). Record the consequence (no ZN S8 combo eligible in R1).
- Readings in config/combos_v2.yaml: approved as fixed. Note: T5L filling at the band when the close is already beyond it is conservative (a real limit below the market would fill at a better price), so keep it.
- "32 tests per market" for Stage 1: correct, my brief's "64" was the ES+NQ total.
- Task 5 as planned: D2 (ES/NQ v2 = 2,744 v1 + 784 new, POST-LOOK) and D3 (ZN, 1,764, clean), separate. Do the Task 1 cost check first (nothing rebuilds costs from the exit reason alone). Long runs crash-safe and resumable; measure T2L/T5L run time on a small sample first and report the estimate before the full run if it exceeds 2 hours. CHECKPOINT C1 per look (PE v2 AND null (ii) <= 5% AND at least one round with a selection). STOP after both looks; sealed partitions not opened.
