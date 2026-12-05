# Plan: limit-order entries (menu v2) + new markets, design looks D2 and D3

Brief: journal/handoff/review.md (2026-12-05). Read: CLAUDE.md, journal/research/*.md,
journal/handoff/archive/2026-12-05_verification_result.md. Waiting for owner approval before any code.
Checkpoint after each task. Long runs crash-safe and resumable (research/design_run.Checkpoint, as in Task 5).
Honesty label everywhere: D2 (ES/NQ menu v2) is POST-LOOK; D3 (new markets) is clean; never pooled.

## What I found (reuse, do not rebuild)
- research/backtester.py: one pending order, executed at the next bar's open only (`pending`, `entry_fill`,
  `entry_allowed`, `bar_exit`, `bracket_prices`). Signal = side, contracts, stop_ticks, target_ticks.
- components/exits.simulate mirrors the backtester bar order; exits.costs assumes the entry paid slippage.
- The engine assumes ES/NQ in many places: `TICK = 0.25` in components/features, intraday, triggers, exits and
  research/procedure (pe_v2 $/point); `load_market` accepts only es/nq; contracts are looked up as MES/MNQ;
  proc_null/procedure/combo_engine compute tick value as `1.25 if es else 0.5`. About 50 places in 20 files.
- research/data_pipeline.py + config/sessions.yaml are equity-index specific: roll months H M U Z, the
  pre-2021 15:15-15:30 equity halt, closures inferred from ES/NQ. The roll is OUR volume crossover on the
  parent (.FUT) download, with adj_offset computed from both contracts at the roll.
- research/cost_quotes.py hard-codes stype_in=parent. Quotes of 2026-12-04 (parent, 2010-06-06..2026-11-28):
  ZN $24.91, 6E $28.61, GC $58.53, CL $329.79. ZN + 6E = $53.52 <= $66.
- Databento continuous symbology (docs read 2026-12-05,
  https://databento.com/docs/standards-and-conventions/symbology): "This symbology is used by setting the
  `stype_in=continuous` parameter"; format `[ROOT].[ROLL_RULE].[RANK]`; `v` "Will rank the expirations by the
  previous day's trading volume" (e.g. "`ZN.v.0` refers to the ZN future with the most volume"); "The
  continuous contract prices returned are the original, unadjusted prices"; each date range maps to an
  instrument_id, so rolls are visible. The docs do not say continuous excludes spreads (only "For futures
  outrights") and do not say when a volume roll takes effect. get_cost/get_billable_size list `continuous` as a
  valid stype_in (doc summary). Free-call evidence: the 2026-12-04 probe was confirmed free by the owner in
  the portal; same endpoints, same allow-list.

## Task 1: limit-order fill model (default unchanged)
- backtester: Signal gains `order_type` ("market" default | "limit"), `limit_price`, `expiry_bars` and
  `expiry_ct` (Chicago minute; either or both). New side "cancel" removes a pending entry order. A new entry
  Signal replaces any pending entry order (how T5L re-prices). Entry signals while a position is open stay
  ignored, as now.
- Fill (step 2 of the bar order, before stop/target): buy limit fills in a bar whose LOW <= limit - 1 tick
  (sell: HIGH >= limit + 1 tick), at exactly the limit, no entry slippage, fees as now; never in a bar at/after
  the cutoff, never in a bar that follows a data gap > max_fill_gap_minutes (order stays pending through the
  gap? -> I cancel it, Q2); cancelled at expiry. Stops: market with slippage from the fill price; targets: as now.
- Same-bar rule on the fill bar: stop checked with the stop-first convention (stop fill at the stop price -
  slippage; no "stop_gap" at the bar open, since the open was before the fill). Target on the fill bar: Q1.
- components/exits: simulate gets an entry spec (market | limit price + the bar it rests from) and uses the
  same pure fill function (`limit_fill` in backtester); costs() charges entry slippage only for market entries.
- Tests: touch at the limit does not fill; 1 tick through fills at the limit; expiry; gap; cutoff; stop/target
  from the fill; stop on the fill bar; replace/cancel; parity backtester vs engine for limit trades; a
  market-order run byte-identical before/after (existing suite unchanged).

## Task 2: quotes and purchase proposal (STOP before buying)
- cost_quotes: allow `stype_in` parent | continuous (allow-list of endpoints unchanged). Quotes, ohlcv-1m,
  2010-06-06..2026-11-28, ZN 6E GC CL: parent (re-quote), `<ROOT>.v.0`, and `<ROOT>.v.1`.
- Why v.1 too: our adj_offset needs the old and the new contract's prices at the roll. v.0 alone is front-only,
  so a back-adjustment would have to be guessed across the roll gap. v.0 + v.1 covers the two highest-volume
  contracts each day, which is what our volume-crossover rule uses. Parent = everything incl. spreads (dearest).
- Match with our ES/NQ rule: ours switches the session AFTER the first session in which the next contract's
  volume is higher (effective next open); v.0 switches on the previous day's volume rank (timing not
  documented). Close but not identical; with v.0 + v.1 I keep OUR roll rule on Databento's two series, so the
  pipeline logic stays identical to ES/NQ.
- Proposal rule: total <= the owner's remaining credit (~$66, I will re-quote and show the figure, not assume
  it); prefer TopstepX-tradable micro/small contracts outside the ES/NQ group; default ZN + 6E full window, add
  GC or CL if v.0+v.1 leaves room. Output journal/results/data_purchase_proposal.md, then STOP.

## Task 3: download and pipeline (only the approved list)
- Download exactly the approved list (record the billed amount from the job/portal). Key from .env only.
- data_pipeline generalised per market (config/sessions.yaml gains a `markets:` block; ES/NQ values unchanged so
  their processed files are byte-identical, with a test): roll months per product (ZN, 6E: H M U Z; GC: G J M Q V Z;
  CL: all 12), forced-roll days before expiry per product (CME expiry rules cited per product), the 15:15 halt
  only for equity index, closures inferred per market. 2023+ to *_holdout.parquet. Inspection report per market
  (like journal/2026-11-29_raw_data_inspection.md).
- config/contracts.yaml: ZN, 6E/M6E, GC/MGC, CL/MCL (as bought) with tick size/value from the CME contract-spec
  pages (URL + date beside each) and the TopstepX round-turn fees the Build chat verified on 2026-12-05 (URL +
  date). `load_market`, `components/data.load` and the seal accept every configured market (seal is by date:
  2016-2018 sealed for every market; a test per new market).
- Research tick per market = the TRADABLE contract's tick (ZN 1/64, M6E 0.0001, MGC 0.10, MCL 0.01) for every
  rule stated in ticks (trigger thresholds, slippage, stops, targets, round-level and limit-price grid). Q3.
- Remove the TICK = 0.25 / es-nq assumptions: tick, tick value, point value and fee per market from
  contracts.yaml, threaded through Session, triggers, exits, procedure (pe_v2), combo_engine, stage1, proc_null.
  ES/NQ outputs must stay identical (re-run of the stored v1 combos on a sample: identical trades).
- Correlation group: each new market its own group (noted in config for the later multi-account work).

## Task 4: menu v2 components and per-market constants (fixed before any new-market result)
- T2L: for each level, after a bar closes below lambda within 4 ticks (mirror above), rest a SELL limit at
  lambda from the next bar; fills by Task 1; cancelled when a bar closes >= 2 ticks beyond lambda or at 13:00.
  Readings (Q4): one TRADED fill per level per session (a cancelled order can re-arm later); orders only while
  flat (an order resting when the combo is in a position is cancelled); window starts at the setup's window.
- T5L: from >= 20 RTH bars, SELL limit at VWAP + 2 sd_V and BUY limit at VWAP - 2 sd_V, re-priced at each bar
  close; after a fill, that side is done for the session; limit prices rounded AWAY from VWAP to the tick grid
  (conservative); only while flat; cancelled at 13:00.
- Universe v2: 14 setup variants x 9 triggers x 14 exits per market. ES/NQ: 784 new combos (T2L, T5L); the
  2,744 v1 combos are reused as stored and not recounted. New markets: 1,764 combos each.
- Per-market constants by rule, written to config/combos_v2.yaml with the date before Task 5:
  - same CT clock, decision times, 13:00 cut-off, 14:59 close for every market;
  - round levels: 6E 0.0050, ZN 1.0, GC 10.0, CL 1.00;
  - disaster stop = round(24 x median ADR20_market (market ticks) / median ADR20_ES (ES ticks)) over
    2010-06-07..2012-12-31 (no other menu stop is stated in ES ticks: E2/E3/E6 use ATR multiples);
  - cost bar: round trip RT = round(2 + round-turn fee / tick value, 1) tradable ticks. This formula gives the
    registered MES 3.0 and MNQ 4.4 exactly (2 + 1.22/1.25 = 2.98; 2 + 1.22/0.50 = 4.44). P1 bar 2 x RT,
    P1b 1.5 x RT, recorded as a mechanical extension, not P2. With the verified fees: ZN 2.2 -> 4.4 / 3.3;
    M6E 2.8 -> 5.6 / 4.2; MGC 3.9 -> 7.8 / 5.85; MCL 3.7 -> 7.4 / 5.55 (tradable ticks). config/procedures.yaml
    stays untouched; procedure.py reads ES/NQ thresholds from it and new markets' from combos_v2.yaml (test:
    the formula reproduces 6.0 / 8.8 and 4.5 / 6.6).
- Stage 1 per new market: 64 tests each, 2010-06-07..2015-12-31, same design, pass bar from the market's own
  RT; S8 control must pass per market or that market's run fails; logged and counted; E1 horizons from it.

## Task 5: design looks D2 and D3 (R1-R3 only), then STOP
- Combo engine one pass per market (design / sealed partitions, sealed write-only) for: the 784 new ES/NQ
  combos, and the 1,764 combos of each new market. Parity sample incl. T2L/T5L. Ledger: one row per combo
  (menu_version v2, partition design).
- D2: P1, P1b on ES/NQ (2,744 v1 + 784 v2), labelled POST-LOOK. D3: P1, P1b on the new markets together
  (clean; selection across new markets as one universe; Q5). Separate runs, separate reports, separate ledger
  looks (D2, D3).
- Per look: eligible combos/cells per round, stand-asides, selected cells, OOS trades and net (1, 2 ticks),
  effective N (clustering, eigen), deflated Sharpe if a stream exists, PBO, Hansen SPA, PE v2 (+ null (ii) q90),
  null (i)/(ii) design-screen false-pass rates (500 each, resumable), worst single day of any T5/T5L selection,
  per-trigger gross vs net: T2L vs T2 and T5L vs T5 (design data).
- CHECKPOINT C1 per look (PE v2 AND null (ii) <= 5%) PLUS a selection in at least one round. STOP either way.

## Questions for the owner
1. Target on the limit-fill bar: the bar's high/low order is unknown. I propose a target may NOT fill on the
   fill bar (only the stop is checked there, stop-first). The brief's "stop-first" reading would instead let a
   target fill on the fill bar when the stop is not hit. Which?
2. A pending limit and a data gap > 15 minutes: cancel the order at the gap (my proposal) or keep it resting
   (fills only in bars not following a gap)?
3. 6E: all tick-denominated rules in M6E ticks (0.0001, the tradable grid; 6E levels and limits rounded to it),
   as proposed above? Same "tradable tick" rule for ZN, GC, CL (grids equal their full contracts).
4. T2L/T5L readings above (one TRADED fill per level / per side; re-arm after a cancel; orders only while flat;
   prices rounded away from VWAP). OK?
5. D3: one universe across all new markets (P1 picks the best 3 cells across them), or one D3 per market?
   I propose one universe, as ES and NQ share one in D1/D2.
6. Data: OK to quote v.0 and v.1 besides parent, and to buy v.0 + v.1 if cheaper (keeping our own roll rule)?

## Order and model
Opus plans; the build so far was done inline by Opus rather than handed to Sonnet. Tell me if you want the
Sonnet hand-off this round. Task 1, checkpoint; Task 2 (quotes only), STOP for the purchase decision; 3; 4; 5.
Commit after each, result.md one section per task, workbook refreshed after runs that write results.
