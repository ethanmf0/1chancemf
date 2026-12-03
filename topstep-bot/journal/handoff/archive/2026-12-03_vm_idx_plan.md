# Plan: vm_idx gross/net pre-check (volatility-managed long index, session-long holds)

Brief: journal/handoff/review.md (2026-12-03). Dev data only, 2010-06-07..2018-12-31.

## Files
- NEW research/precheck_vm_idx.py: event study, same layout as research/precheck_eu_open.py
  (check_dates guard before any read, loader = bt.load_market which never opens *_holdout,
  excluded sessions skipped, results/precheck/vm_idx/<run_id>/, rows in journal/precheck_runs.csv).
- NEW tests/test_precheck_vm_idx.py: synthetic, hand-checkable tests (list below).
- No changes to existing modules or config. topstep_sim.py and backtester.py are imported, not edited.

## Per session (one row per session_date, per market)
- Cutoff: reuse bt.prepare(bars, sessions, bt.default_engine_config()).cutoffs, so
  15:00 CT normally and (early close - 5 min buffer) on early-close days, exactly as
  the backtester. No new cutoff logic.
- Entry: open of the first bar with Chicago calendar day < D and 17:00 <= CT < 17:05
  (Sunday evening for Monday, from the pipeline's session_date). None: status missing_entry.
- Exit: close of the last bar whose open time is < cutoff (14:59 on a normal day).
  None after entry: status missing_exit.
- Gap: largest run of missing minutes between the entry bar and the exit bar; > 15 -> status gap.
  No total-missing-bars rule. Roll sessions are NOT skipped; I assert adj_offset is constant
  inside each session (as eu_open does), so raw = adjusted.
- Excluded sessions: status excluded, no row in any calculation.
- Low: min bar low from entry bar to exit bar (needed for the Topstep floor, see below).
- RV_k: sum of squared log returns of consecutive bar closes from the first bar of the session
  to the exit bar (bars before the cutoff only).

## Volatility
- "Valid" session = status valid (has entry, exit, no >15-min gap).
- sigma_D = sqrt(mean RV over the last 21 valid sessions before D), NaN if fewer than 21.
  Computed with shift(1), so session D and later never affect sigma_D (tested).
- HIGH_D = sigma_D > median(sigma over the previous 252 non-excluded sessions that have a
  sigma), strict; NaN if fewer than 252.
- Common sample = valid sessions with HIGH_D defined. Its first date is printed.

## Variants, k and caps
- k = 1 / mean(1/sigma_D) over the common dev sample (so mean k/sigma = 1.0), one k per market,
  frozen, reported.
- V0 = C every session; V1 = min(C, max(0, round(k/sigma_D))); V2 = V1 but 0 if HIGH_D = 1.
  Python round() is banker's rounding: I use floor(x + 0.5) so 0.5 -> 1, 1.5 -> 2 (tested).
- Caps C in {1, 2, 4}; ES sized in MES, NQ sized in MNQ. 18 cells.

## P&L and costs
- gross $ = (exit - entry) x point_value x exposure (raw prices of that day).
- cost $ = exposure x (2 x slip_ticks x tick_value + 2 x fee_per_side), all from
  config/contracts.yaml via bt.load_contract. Base slip 1 tick/side, stress 2.
  Check: MES base 3.72 / stress 6.22, MNQ 2.22 / 3.22 (tested).
- Exposure 0: gross 0, cost 0, not a trade.
- min_intraday $ = (low - entry) x point_value x exposure - cost (worst unrealised point of the
  day, costs charged up front). Conservative: the low may be before or after the entry bar's open
  within the entry bar.

## Outputs per cell, base and stress
- sessions held; annualised Sharpe = mean/SD of daily net $ x sqrt(252) over every common-sample
  session (exposure 0 = $0); mean and SD of daily net $.
- net $ by year 2010-2018; year rule: (total net - best year net) > 0 AND best year net <=
  0.5 x sum of net over positive years.
- cost drag %/yr per year = annual cost $ / average notional of held sessions,
  notional = exposure x entry price x point_value.
- average ES and NQ entry price per year (common sample).
- Topstep (see next section): expected net per attempt, Combine pass %.
- Files: summary.csv, yearly.csv, sessions.csv (per session: sigma_D, HIGH_D, median, exposures
  and gross/net $ per variant x cap x cost), topstep.csv, report.txt.

## Topstep simulator: QUESTION for you
The brief says "rolling starts (same settings as the validation exam's G5)". G5 does NOT use
rolling starts: validation.py calls ts.run_bootstrap on ts.make_paths block-bootstrap paths
(1000 paths, block 5, seed 1, timeout 60, horizon 120, DLL off, contracts 10).
My plan: follow the brief's words.
- Call ts.run_rolling(series, contracts=1, rules=ts.load_rules(), dll=False, timeout=60,
  horizon=120, policy="asap"): one attempt from every start leaving 180 sessions.
- Series: ts.Series(net=daily net $ at the cell's exposure, mn=min_intraday $,
  trd=1 if exposure > 0 else 0, dates=session ordinal days). The exposure is already inside
  the $ series, so contracts=1 (the sim multiplies by contracts). Max size is 4 micros, below the
  50-micro Combine cap and the XFA scaling plan's lowest tier (2 lots = 20 micros), so neither
  cap binds.
- Zero-exposure days are in the series as $0 and not trading days (they count toward the
  60-session timeout and the 30-day fee blocks, as real idle days would).
- Also write the bootstrap numbers (G5's method) to topstep.csv for reference; the verdict uses
  the rolling numbers as the brief says. Tell me if you want the verdict on the bootstrap instead.

## Verdict (fixed now, base costs, per market)
- PASS if on ES or NQ at some cap C: Sharpe(V1) >= Sharpe(V0) + 0.1 AND Sharpe(V2) >=
  Sharpe(V1) + 0.1 AND V2 exp net/attempt > V0's AND > 0 AND V2 passes the year rule.
- KILL if (Sharpe(V1) < Sharpe(V0) + 0.1 or Sharpe(V2) < Sharpe(V1) + 0.1) at every cap on both
  markets, OR V2 exp net/attempt <= 0 at every cap on both markets.
- Else INCONCLUSIVE. Printed with the deciding numbers. No new variations.

## Journal (journal/precheck_runs.csv, existing columns unchanged)
18 rows, family vm_idx, variation e.g. "V2_C4", base costs: n = sessions held,
mean_gross_ticks = mean daily gross $ / tick value of the micro (ticks per day at the cell's size),
t = mean/SD x sqrt(n) of daily net $, positive_years = years with net > 0, verdict.

## Tests (tests/test_precheck_vm_idx.py)
1. Entry at 17:00; later bar up to 17:04 used; 17:05 too late -> missing_entry.
2. Exit at 14:59 close; early-close session exits at its cutoff; Sunday 17:00 entry for Monday.
3. 16 missing minutes in a row -> gap; 15 -> valid; many short quiet runs -> valid.
4. RV_k by hand; sigma_D by hand; changing session D or later leaves sigma_D unchanged;
   sigma NaN with 20 priors.
5. HIGH_D: strict (equal -> 0), NaN with 251 priors.
6. Common sample: V0, V1, V2 have the same session set.
7. k: mean(k/sigma) = 1.0; rounding 0.49 -> 0, 0.5 -> 1, 1.5 -> 2; caps; exposure 0 -> cost 0.
8. Costs from config (3.72 / 6.22 / 2.22 / 3.22); cost drag formula by hand.
9. Year rule and verdict: one PASS, one KILL, one INCONCLUSIVE case.
10. Date guard refuses 2019 and pre-2010 before any read; loader never opens a holdout file.
11. Topstep series built with the right net/mn/trd.
12. Full suite (pytest) still passes.

## Run
python -m research.precheck_vm_idx, then journal/handoff/result.md (numbers, verdict, known
limits from the brief: long-only beta, high daily cost 2010-2014, evidence from monthly stock
factors), commit.
