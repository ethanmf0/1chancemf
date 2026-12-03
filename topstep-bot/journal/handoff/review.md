# Brief: vm_idx gross pre-check (volatility-managed long index, session-long holds)

From: Build chat, 2026-12-03. Spec from the Strategy Research chat (candidate C1), checked and corrected here.
Usual round: /clear first; plan to journal/handoff/plan.md and wait for approval, build, test, run, write journal/handoff/result.md, commit.

## Context
- Owner decision 2026-12-03: positions may be held for a whole CME session, entry from 17:00 CT, flat by 15:00 CT (Topstep only requires flat by 15:10 CT; trading reopens 17:00). Never across the 15:00-17:00 break.
- Why: every intraday idea so far (minutes to hours) had 1-4 ticks gross per trade, about the size of costs. Over a whole session ES moves far more.
- Idea C1: Moreira and Muir (Journal of Finance 2017), volatility-managed portfolios: scale exposure down when recent volatility is high. Their evidence is monthly US stock factors, not ES daily, so this is a fresh test.
- This is a gross/net EVENT STUDY like research/precheck_eu_open.py, not a Strategy or grid. Reuse that script's structure (date guard, never open *_holdout, excluded sessions skipped, outputs, journal/precheck_runs.csv rows).

## Data and timing (dev only: session dates 2010-06-07 to 2018-12-31)
- Session D runs 17:00 CT (calendar day D-1) to the session cutoff (15:00 CT, or the early-close cutoff).
- Entry: open of the first bar at or after 17:00 CT and before 17:05 CT. Exit: close of the last bar that opens before the cutoff (14:59 on normal days). No such entry bar: skip and count.
- Skip a session only if a run of missing minutes inside it is longer than 15 (quiet minutes have no bar; do NOT use a total-missing-bars rule). Do NOT skip roll sessions: a roll takes effect at the session open, so within a session adjusted = raw.
- Excluded sessions (holidays) skipped. Early-close sessions: held to their cutoff.
- Prices: within-session adjusted (= raw). P&L in $ uses the ACTUAL price of that day (cost drag depends on the price level).

## Volatility (known before entry)
- RV_k = sum of squared 1-min log returns between consecutive bars inside session k.
- sigma_D = sqrt(mean RV_k over the last 21 valid sessions D-21..D-1). Needs 21 valid prior sessions.
- HIGH_D = 1 if sigma_D > median of sigma over the previous 252 sessions with a sigma value (strict). Needs 252 priors.
- COMMON SAMPLE: V0, V1 and V2 are all evaluated ONLY on sessions where HIGH_D is defined (about mid-2011 onward), so the comparison is fair. Report the sample start date.

## Variants (per market: ES sized in MES, NQ sized in MNQ)
- V0: 1 contract every session.
- V1: exposure = max(0, round(k / sigma_D)), with k calibrated once on the common dev sample so that the mean of k / sigma_D (unrounded, uncapped) = 1.0, then frozen. Report k.
- V2: as V1, but 0 when HIGH_D = 1.
- Caps C in {1, 2, 4}: exposure = min(C, exposure). V0 at cap C = C contracts every session (constant), so V0 is the plain long baseline at the same maximum size.
- 18 cells (3 variants x 3 caps x 2 markets). These are dev variations, NOT validation looks. Log them in journal/precheck_runs.csv under family vm_idx.

## Costs (per held session, one round trip per contract)
- Base: 1 tick/side + $1.22 fee per round trip: MES $3.72, MNQ $2.22 per contract.
- Stress: 2 ticks/side: MES $6.22, MNQ $3.22.
- Take tick values and fees from config/contracts.yaml, not hard-coded.
- One trade per held session whatever the size.

## Outputs per cell, base and stress
sessions held; annualised Sharpe of daily net $ (sqrt(252), zero-exposure days count as $0); mean and SD of daily net $; net $ by year 2010-2018 and the year rule (net without the best year > 0, best year <= 50% of positive years' net); cost drag %/yr by year (annual cost $ / average notional, notional = exposure x price x multiplier); average ES and NQ price per year.
Topstep: run each cell's daily net $ series through research/topstep_sim.py with rolling starts (same settings as the validation exam's G5): expected net per attempt and Combine pass rate. Use the existing simulator API; say in the plan which function you call and how the daily series is passed.
Files: results/precheck/vm_idx/<run_id>/summary.csv, yearly.csv, sessions.csv (per session: sigma_D, HIGH_D, exposures, gross and net $ per variant and cap), topstep.csv, report.txt.

## Verdict (fixed before running, base costs, per market)
- PASS to build: on ES or NQ, at the same cap: V1 Sharpe >= V0 Sharpe + 0.1, AND V2 Sharpe >= V1 Sharpe + 0.1, AND V2 expected net per attempt > V0's AND > 0, AND V2 passes the year rule.
- KILL: (V1 < V0 + 0.1 or V2 < V1 + 0.1) at every cap on both markets, OR V2 expected net per attempt <= 0 at every cap on both markets.
- Otherwise INCONCLUSIVE. No new variations.
- The script prints the verdict with the numbers that decided it.

## Tests (synthetic, hand-checkable)
- Entry/exit bars: 17:00 entry (and the later-bar rule up to 17:05), 14:59 exit, early-close exit at the cutoff, Sunday 17:00 for Monday's session.
- Missing-minute run > 15 skips; quiet minutes do not.
- RV_k and sigma_D by hand; sigma_D uses only sessions before D (changing session D or later leaves it unchanged); HIGH_D strict and needs 252 priors.
- Common sample: all variants use the same sessions.
- k calibration gives mean k / sigma = 1.0; caps and rounding; exposure 0 has no cost.
- Costs from config; base and stress; cost drag formula.
- Year rule and verdict: a PASS, KILL and INCONCLUSIVE case.
- Date guard and no holdout file opened.
- All existing tests still pass.

## Known limits (write in result.md)
- Long-only: much of any result is market beta; V0 is there to separate timing from beta.
- Daily round trip cost is large in 2010-2014 (ES ~1,150-2,000); smaller later.
- Evidence is monthly stock factors; daily ES may differ.

---

# Plan review (Build chat, 2026-12-03): APPROVED, build it

Good plan, and you are right: my brief was wrong. G5 uses the block bootstrap, not rolling starts.
Decision: keep the VERDICT on rolling starts as planned. Real history in order matters here: vol timing is judged on whether it cuts exposure before real drawdowns (2011, 2015-16, 2018), and a 5-day block bootstrap breaks that clustering. Write the bootstrap numbers (G5 method) to topstep.csv beside them, as you proposed, and show both in result.md.

Everything else approved as written: reuse bt.prepare cutoffs (early close minus buffer), constant adj_offset assertion, k = 1 / mean(1/sigma), floor(x + 0.5) rounding, contracts=1 with exposure inside the $ series, min_intraday from the low with costs up front, zero-exposure days as idle days.
In result.md: summary table per market x variant x cap (Sharpe base/stress, mean and SD daily net $, sessions held, rolling and bootstrap exp net per attempt and pass %), the yearly table for each market's best V2 cell, cost drag by year, k per market, common-sample start date, the verdict with its deciding numbers, and the test count.
