# Plan: component framework (part 1: setups) + Stage 1 setup scan

Brief: journal/handoff/review.md (2026-12-03). Waiting for approval before any code.

## What I found
- Sessions table flags: status normal / early_close / closed / late_open / midday_closure; closed_at_end is True
  exactly for early_close and closed; excluded (29 + 2 sessions on ES). 2010-06-07..2015-12-31 = 1,454 sessions.
- vm_idx's sigma: RV_k = sum of squared 1-min log returns of closes from the 17:00 bar to the last bar before the
  cutoff, on sessions vm_idx calls valid (17:00 entry bar present, no gap > 15 min); sigma_D = sqrt(mean RV of the
  21 valid sessions before D); HIGH = sigma_D > median of the previous 252 sigma values. Data starts 2010-06-07,
  so S8 first has a state in mid-2011 (21 + 252 sessions): S8 years with data = 2011-2015 (5).

## Files
New
- config/research.yaml: `seal: {start: "2016-01-01", end: "2018-12-31", frozen: false}` and the Stage 1 settings
  (period end 2015-12-31, horizons, cost round trip ticks ES 3.0 / NQ 4.4, cost multiple 2, |t| 2, years 4 of 6,
  1,000 permutations, seed, max RTH gap 15).
- components/__init__.py, components/base.py: Setup (id "S3@v1", name, version, decision_ct_minute, directional,
  warmup_sessions, state(history, session)), Trigger and Exit interface stubs (docstrings only).
- components/data.py: research loader for this track. `load(market, start, end)` refuses (raises SealError with
  the seal dates and how to unfreeze) any range touching 2016-01-01..2018-12-31 while frozen is false, any range
  outside development, and None/omitted dates; after loading it checks the bars again (no sealed session_date
  can come back). Also refuses validation/holdout as now.
- components/features.py: per-session feature table, built once per market: status and skip flags, prior full
  session pointers, RTH high/low/close(14:59)/volume, ON high/low, RTH range, ADR20 (ticks), sigma and HIGH (by
  calling vm_idx's session_table + add_vol, so the definition is literally the same), VWAP inputs 08:30-09:59,
  P0 at 08:30 and 10:00, forward prices (+30/+60/+120 opens, 14:59 close). Cross-session prices are adjusted to
  the current session's contract (point-in-time, as the backtester does); within-session raw.
- components/setups.py: S1-S8 exactly as in the brief, fixed parameters. state() takes the prior sessions'
  feature rows (history) and the current session's pre-decision fields only.
- research/stage1_setups.py: the scan, outputs results/stage1/<run_id>/ (tests.csv, yearly.csv, overlap.csv,
  null.csv, report.txt), 64 trials in journal/trials.csv, 64 rows in journal/precheck_runs.csv
  (family stage1_setups, variation "S3@v1|h120", n, E as mean ticks, t, years with the pooled sign, PASS/FAIL).
- tests/test_components.py, tests/test_stage1.py.
Changed
- research/export_results.py: a "Stage 1 setups" tab, generic over the latest tests.csv (+ yearly block).

## Rules as I will implement them
- Eligible session for a decision time: not excluded, not early close (closed_at_end), has the decision bar and
  ALL four horizon bars (one sample per decision time, so the four horizons compare the same days), and no run of
  missing minutes > 15 inside RTH 08:30-14:59. Prior-session values come from the previous FULL session (not
  excluded, not early close). Warm-up: a setup has no state until its warm-up history exists.
- r_t = (forward price - P0) / 0.25, gross ticks. rbar per (market, decision time, horizon) over all eligible
  sessions.
- Directional: x_t = s_t (r_t - rbar) on state days; E = mean, t = E / (sd / sqrt n).
- Range-state: E = mean |r| present - mean |r| absent; Welch t.
- Pass = |E| >= 2 x round trip (ES 6, NQ 8.8 ticks), |t| >= 2, yearly E with the pooled sign in >= 4 of 6 years
  (S8: years with data).
- Null: 1,000 permutations of the state labels across that test's eligible sessions (seeded), same statistics
  and bar; share passing; flag "cannot separate from chance" if > 5%.
- Overlap matrix per market: share of setup i's state days (any state for S1-S5, present for S6-S8) that are
  also state days of setup j, on each setup's own decision-time sample.

## Questions
1. Seal reach. The brief seals the loader of this track. The older scripts (run_grid, precheck_*) also load
   2010-2018 by default. Options: (a) seal only this track's loader; (b) also make run_grid and the pre-checks
   refuse sealed dates (their default end would become 2015-12-31). The validation exam's walk-forward (G6/G11,
   dev 2010-2018) stays unsealed either way, since it is the exam. I recommend (b): otherwise the seal is one
   script away from being bypassed.
2. S8 control (run fails if missing): I propose "S8 E > 0 and t >= 2 at every horizon on both markets"; the cost
   and year bars are not needed to prove the code sees volatility. Otherwise the run exits non-zero with
   CONTROL FAILED in the report (outputs still written for diagnosis, no trials logged).
3. Ledger series: directional tests log x_t per eligible session (0 on no-state days). Range-state tests log
   |r_t| - mean|r| (all eligible) on present days, 0 otherwise. OK?
4. OK to require all four horizon bars for a session to count at a decision time (rather than per horizon)?

## Tests
As in the brief: seal (dates in, overlapping, None, after-load check, frozen true allows); Stage 1 refuses
end > 2015-12-31; each setup on hand-made sessions (S1 boundary, S2 four branches, S3/S4 above/below/inside, S5
VWAP by hand and 0.15, S6 ties not present, S7 1.25x boundary, S8 strict median and warm-up); no look-ahead
(changing any bar at/after D or later sessions leaves states unchanged); skip rules (early close, excluded,
missing decision/horizon bar, 16-minute gap skips, many 3-minute quiet runs do not); drift removal, Welch t,
year-sign rule, seeded permutation null; S8 control passes on synthetic data with bigger moves on high-vol days;
component ids unique. Full suite.

## Then
Run Stage 1 on ES and NQ, refresh the workbook, result.md with the verdict table, commit.
