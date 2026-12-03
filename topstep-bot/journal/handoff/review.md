# Brief: eu_open pre-check (gross event study, NOT a strategy or backtest)

From: Build chat, 2026-12-03. Spec from the Strategy Research chat (idea Q), checked and corrected here.
Usual round: plan to journal/handoff/plan.md and wait for approval, build, test, run, write journal/handoff/result.md, commit.

## Purpose
All three strategy families so far lost money BEFORE costs. This pre-check measures, cheaply and with no parameter search, whether a gross effect exists at all before we build a strategy and grid.
Idea Q: Muravyev and Bondarenko (JFQA 2022, E-mini data 2004-2018) report that the hours around the European open (23:30-03:30 ET) earn the whole average market return, more so after high Asian-session volatility. Their data overlaps our dev period, so dev only confirms the paper; 2019-2022 stays the fresh test.

## What to build
research/precheck_eu_open.py: a standalone script reading the processed 1-minute data (the same non-holdout files the backtester uses). It is NOT a Strategy and does not use run_grid.
- Development dates only: session dates 2010-06-07 to 2018-12-31. Refuse anything later. Never open *_holdout.parquet.
- Excluded sessions (holidays etc., as labelled by the pipeline) are skipped.
- Prices: adjusted arrays.

## Rules (Chicago time, fixed clock)
- Session D = Globex session date (17:00 CT on the previous calendar day to 16:00 CT on D; Sunday 17:00 belongs to Monday's session).
- Entry: open of the 22:30 CT bar on calendar day D-1. Exit: open of the 02:30 CT bar on calendar day D. Long only, one per session.
- If the 22:30 or 02:30 bar is missing, or more than 5 one-minute bars are missing between them: skip the session (count it).
- Gross ticks = (exit - entry) / 0.25.
- Rule 1 (Q1, unfiltered): every valid session.
- Rule 2 (Q2, one filter): V_D = sqrt(sum of squared 1-minute log returns of adjusted closes between consecutive bars from 17:00 to 22:29 CT, calendar day D-1). Trade only if V_D > the median of V over the previous 60 valid sessions (strictly greater). Fewer than 60 prior valid V values: no trade (count it). The filter is our version of the paper's claim, not its exact definition. Say so in the report.

## Costs (reported, not part of the rules). CORRECTED: we trade MICROS
- MES: tick $1.25, fee $1.22 round trip = 0.976 ticks. MNQ: tick $0.50, fee $1.22 round trip = 2.44 ticks.
- Reference slippage for overnight trading: 2 ticks per side (4 ticks round trip). Also show 1 tick per side (2 round trip) for comparison.
- Net ticks = gross - slippage round trip - fee in ticks, per market.

## Outputs, per rule (Q1, Q2) and market (ES, NQ)
count; mean and median gross ticks; sd; t-stat (mean / (sd / sqrt(n))); hit rate (gross > 0); mean gross per year 2010-2018 (9 values; 2010 is partial) and number of positive years; mean net at 2-tick and 4-tick round-trip slippage incl. fees; mean gross in $ per micro contract.
Session counters: total, excluded, missing entry/exit bar, too many missing bars, no 60-session history (Q2), filter off (Q2), traded.
Files: results/precheck/eu_open/<run_id>/summary.csv, yearly.csv, trades.csv, report.txt. Append one row per rule and market to a new journal/precheck_runs.csv (run id, family, variation, market, n, mean gross, t, positive years, verdict).

## Pass and kill (fixed BEFORE running). CORRECTED pass bar
- Pass to build a strategy grid: Rule 2 on at least one market has mean gross >= 2 x the reference round-trip cost in ticks (ES >= 10 ticks, NQ >= 13 ticks), t >= 2, and a positive mean in >= 6 of 9 years.
  (The draft's 8 ticks was below 2x costs once micro fees and overnight slippage are counted.)
- Kill: all four cells (rule x market) have mean gross <= 4 ticks, or Rule 2 has t < 1 on both markets.
- Otherwise: inconclusive. Report it as such; no new variations.
- The script prints PASS / KILL / INCONCLUSIVE with the numbers.

## Not looks
Dev pre-checks are NOT validation looks. Log Q1 and Q2 as 2 variations in family eu_open. Nothing is registered.

## Tests (synthetic, hand-checkable)
- Window crosses midnight correctly: entry 22:30 on D-1, exit 02:30 on D; Monday's session uses Sunday 22:30.
- Gross ticks on a hand-made session.
- Missing 22:30 or 02:30 bar, and more than 5 missing bars: skipped and counted.
- V_D on a hand-made series; trailing median uses only the previous 60 sessions (no look-ahead: V_D itself not included); strict >; fewer than 60: no trade.
- Excluded sessions skipped.
- Date guard: a 2019 session date is refused; holdout files never opened.
- Cost conversion: MES 0.976 ticks, MNQ 2.44 ticks fee; net at 2 and 4 ticks round trip.
- Verdict logic: a PASS, KILL and INCONCLUSIVE case.

## Engine note (for later, no change now)
research/backtester.py allows entries at any time before the session cutoff (entry_allowed: t < cutoff and no data gap over max_fill_gap_minutes), so a later eu_open strategy can enter at 22:30 CT through the normal engine. Report in the plan if you see anything that would block that (overnight data gaps over 15 minutes, for example).

## Known limits (write them in result.md)
- Fixed CT clock: for about 3 weeks a year US and EU daylight saving differ and the window is one hour off the EU open. A DST-aligned window would be a third variation (not approved).
- Rule 1 is expected to be small (2-3 ticks).
- In result.md include: the summary table per rule and market, the yearly table, the session counters, the verdict line, and the full test count.

---

# Plan review (Build chat, 2026-12-03): APPROVED, build it

Good data check first; it caught a real problem. Answers:

1. Missing bars: option (a). Skip a session only if a run of missing minutes inside the window is longer than 15. "More than 5 in total" would mostly keep busy nights on NQ, overlapping the Q2 filter. Drop that rule.
2. Missing exact 22:30 / 02:30 bar: use the open of the first bar at or after 22:30 and before 22:35 (entry), and at or after 02:30 and before 02:35 (exit). Skip only if there is none in those 5 minutes. Skipping 12% of NQ entries would bias toward busy nights. Report how many sessions used a later bar.
3. Q2 history: yes, every session with a V_D value counts toward the 60-session median.
4. run_utc and code_commit columns: yes.

Also add `~$*` to .gitignore (Excel lock files) in the same commit as the script.
Then run it and write result.md as the brief says.
