## Plan: `research/topstep_sim.py`

**Inputs and scaling**
- It reads `daily.csv` from one run folder, using `net_pnl`, `min_intraday_pnl` and `trades`.
- Both P&L columns scale linearly by `contracts` (in micros). Fees are linear too, so the scaling is exact.
- Rules come only from `config/topstep_50k.yaml`.
- The simulator models micros only. Mini fees differ per contract, so I won't model them.

**Functions** (pure, so each is hand-checkable)
- `simulate_combine(net, min_intra, contracts, dll, timeout)`
  - The floor is the highest end-of-day balance minus 2,000, never falling and capped at 50,000.
  - A day fails if start-of-day balance plus `min_intraday_pnl` is at or below the floor.
  - A day passes when profit is at least `max(3000, best_day / 0.55)`, with at least 2 trading days. The best day includes the passing day, so the "extra profit must come on a later day" rule follows from the formula and needs no separate code.
  - DLL on: if `min_intraday_pnl <= -1000`, that day's P&L becomes -1,000 and the floor check uses -1,000.
  - Cost is $49 per started 30-calendar-day block, plus $149 on pass.
- `simulate_xfa(...)`
  - It starts the day after the pass, with balance 0, a floor trailing at -2,000 and a lock at 0.
  - Contracts used are the smaller of the requested count and the scaling-plan lots (set from the previous end-of-day balance) times 10 micros.
  - A winning day is net P&L of at least 150. After 5 of them (and a positive balance change since the last payout, after the first payout), it requests `min(50% of balance, 2000)` if that is at least 125.
  - The balance drops by the request and the trader gets 90%. The winning-day count then restarts.
  - Payout policy is a parameter. `asap` is the default. `full_cap` waits until the request reaches 2,000.
  - The horizon is 120 trading days.
- `run_rolling` starts one Combine on every trading day. `run_bootstrap` draws seeded block bootstraps of about 5 days, keeping each day's two P&L numbers together. It uses 5,000 paths of 60 + 120 days.
- The CLI takes `--run <folder> --contracts 1 2 3 5 10 --dll off on --paths 5000 --seed 1`.

**Outputs**
- `results/topstep_sim/<id>/summary.json` and a 10-line chat summary.
- One row in a new `journal/topstep_sim_runs.csv`.
- Combine: pass, fail and timeout percentages, and median days to pass.
- XFA: percent reaching a payout, mean payouts, mean paid to the trader, and percent breached.
- Per Combine attempt: expected fees, expected trader payout and expected net.
- Benchmarks (Topstep 2025: 16.8% Combine pass, 33.3% of funded traders paid) are shown beside the results, with a note that the definitions differ.
- A grid over contracts and DLL off/on.

**Tests** cover everything in your list, one named test each: trailing floor and lock, intraday touch, target rising, 2-day minimum, DLL cap, XFA floor and scaling, payout rules, fees accounting, linear scaling and bootstrap seeding. Each uses a synthetic daily series with a hand-checkable answer.

**Questions and assumptions**
1. **Floor after a payout.** The config says nothing about it. I'll follow it literally: payouts don't move the floor, which stays locked at 0 once reached. A post-payout balance of 500 therefore breaches at a 500 intraday loss. This may be harsher than Topstep's real rule. Do you know the real rule?
2. **Trading days.** "At least 2 trading days" counts days with at least one trade. The 60-day timeout counts all sessions. Is that right?
3. **Rolling starts.** I'll skip starts with fewer than 180 sessions left, so no XFA is cut short, and I'll report how many were dropped. Starts overlap heavily, so the rolling results are not independent samples. Is that OK?
4. **Monte Carlo cost blocks.** Bootstrap paths have no dates, so I'll use sessions × 1.4 calendar days for the 30-day cost blocks. Rolling starts use the real dates.
5. **What's left out.** Resets and re-buying a Combine after a fail, the Live Funded Account transition, and the 4,000 payout cap with the DLL checkout offer. Each attempt is one Combine plus its XFA, and unpaid XFA balance at the horizon counts as $0.

Which of these do you want changed before I build?
