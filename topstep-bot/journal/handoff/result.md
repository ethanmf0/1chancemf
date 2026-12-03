# Result: component framework (part 1: setups) + Stage 1 setup scan

Brief and plan review: journal/handoff/review.md. Plan: journal/handoff/plan.md (approved: seal reach (b) through
one shared function; S8 control as proposed; ledger series as proposed; all four horizon bars per decision time).

## Built
- config/research.yaml: `seal: {start: "2016-01-01", end: "2018-12-31", frozen: false}` and the Stage 1 settings.
- research/seal.py: the ONE seal check (SealError, a SystemExit). Refuses any range touching 2016-01-01..2018-12-31
  while frozen is false (also reversed ranges and ranges given with times), refuses a missing start or end,
  re-checks loaded bars, and gives the seal-aware default end (2015-12-31). Called by components/data.py,
  run_grid (check_dates and run_market, so a direct call cannot bypass it), precheck_eu_open and precheck_vm_idx
  (their default end is now 2015-12-31). The validation exam does not call it (G6/G11 walk-forward on dev
  2010-2018 is part of the exam).
- components/: base.py (Setup with id "S3@v1", decision minute, directional, warm-up, state(history, session);
  Trigger and Exit interface stubs with docstrings), data.py (sealed development loader), features.py (one
  per-session table per market; sigma by calling vm_idx's own session_table + add_vol; PRE_DECISION lists the
  fields a setup may read at 08:30 and 10:00), setups.py (S1-S8 exactly as defined, fixed parameters).
- research/stage1_setups.py: the scan, outputs results/stage1/<run_id>/ (tests.csv, yearly.csv, overlap.csv,
  null.csv, sessions_per_year.csv, report.txt), 64 trials in journal/trials.csv (family stage1_setups, variant
  "S3@v1|h120|es", per-session x_t as the daily series), 64 rows in journal/precheck_runs.csv. Exit 1 with
  CONTROL FAILED if S8 does not show E > 0 and t >= 2 at every horizon on both markets (outputs written, nothing
  logged).
- research/export_results.py: "Stage 1 setups" tab (generic over the latest tests.csv, yearly E block), Stage 1
  runs on Run history.

Run: `python -m research.stage1_setups` (run 20261203-150549_stage1, 45 s for both markets including 1,000
permutations per test and the workbook refresh).

## S8 control
S8 control PASSED: E > 0 and t >= 2 at every horizon on ES, NQ (weakest: NQ h60 E +12.94 ticks, t 4.99)

## Verdict tables (gross ticks; years = years whose E has the pooled sign / years with data; null = share of
## 1,000 label permutations passing the full bar)

ES (pass bar |E| >= 6 ticks)

| setup | D | horizon | n | E | t | years | null | result |
|---|---|---|---:|---:|---:|---|---:|---|
| S1@v1 | 08:30 | h30 | 1205 | -0.81 | -1.67 | 5/6 | 0.000 | FAIL |
| S1@v1 | 08:30 | h60 | 1205 | -0.83 | -1.29 | 3/6 | 0.000 | FAIL |
| S1@v1 | 08:30 | h120 | 1205 | -1.38 | -1.70 | 3/6 | 0.000 | FAIL |
| S1@v1 | 08:30 | close | 1205 | -1.87 | -1.41 | 4/6 | 0.000 | FAIL |
| S2@v1 | 08:30 | h30 | 319 | -1.49 | -1.41 | 5/6 | 0.000 | FAIL |
| S2@v1 | 08:30 | h60 | 319 | -1.23 | -0.84 | 5/6 | 0.000 | FAIL |
| S2@v1 | 08:30 | h120 | 319 | +1.18 | 0.65 | 4/6 | 0.000 | FAIL |
| S2@v1 | 08:30 | close | 319 | +0.88 | 0.29 | 3/6 | 0.017 | FAIL |
| S3@v1 | 10:00 | h30 | 625 | +0.25 | 0.58 | 4/6 | 0.000 | FAIL |
| S3@v1 | 10:00 | h60 | 625 | -0.26 | -0.44 | 4/6 | 0.000 | FAIL |
| S3@v1 | 10:00 | h120 | 625 | -0.37 | -0.44 | 4/6 | 0.000 | FAIL |
| S3@v1 | 10:00 | close | 625 | +0.92 | 0.62 | 4/6 | 0.000 | FAIL |
| S4@v1 | 10:00 | h30 | 538 | +0.12 | 0.26 | 3/6 | 0.000 | FAIL |
| S4@v1 | 10:00 | h60 | 538 | +0.23 | 0.37 | 3/6 | 0.000 | FAIL |
| S4@v1 | 10:00 | h120 | 538 | +0.15 | 0.18 | 3/6 | 0.000 | FAIL |
| S4@v1 | 10:00 | close | 538 | +1.27 | 0.80 | 3/6 | 0.001 | FAIL |
| S5@v1 | 10:00 | h30 | 535 | +0.29 | 0.57 | 4/6 | 0.000 | FAIL |
| S5@v1 | 10:00 | h60 | 535 | +1.31 | 1.99 | 4/6 | 0.000 | FAIL |
| S5@v1 | 10:00 | h120 | 535 | +0.82 | 0.91 | 4/6 | 0.000 | FAIL |
| S5@v1 | 10:00 | close | 535 | +0.77 | 0.45 | 4/6 | 0.000 | FAIL |
| S6@v1 | 08:30 | h30 | 1248 | -1.90 | -2.32 | 4/6 | 0.000 | FAIL |
| S6@v1 | 08:30 | h60 | 1248 | -2.45 | -2.50 | 5/6 | 0.000 | FAIL |
| S6@v1 | 08:30 | h120 | 1248 | -3.85 | -3.16 | 5/6 | 0.000 | FAIL |
| S6@v1 | 08:30 | close | 1248 | -8.95 | -4.84 | 5/6 | 0.020 | PASS |
| S7@v1 | 08:30 | h30 | 1239 | +4.20 | 5.57 | 6/6 | 0.000 | FAIL |
| S7@v1 | 08:30 | h60 | 1239 | +5.71 | 5.53 | 6/6 | 0.000 | FAIL |
| S7@v1 | 08:30 | h120 | 1239 | +6.17 | 4.77 | 5/6 | 0.000 | PASS |
| S7@v1 | 08:30 | close | 1239 | +10.85 | 4.76 | 5/6 | 0.005 | PASS |
| S8@v1 | 08:30 | h30 | 1044 | +4.98 | 7.18 | 4/4 | 0.000 | FAIL |
| S8@v1 | 08:30 | h60 | 1044 | +5.54 | 5.93 | 4/4 | 0.000 | FAIL |
| S8@v1 | 08:30 | h120 | 1044 | +6.48 | 5.48 | 4/4 | 0.000 | PASS |
| S8@v1 | 08:30 | close | 1044 | +12.05 | 5.86 | 3/4 | 0.003 | FAIL |

NQ (pass bar |E| >= 8.8 ticks)

| setup | D | horizon | n | E | t | years | null | result |
|---|---|---|---:|---:|---:|---|---:|---|
| S1@v1 | 08:30 | h30 | 1205 | -0.58 | -0.44 | 4/6 | 0.000 | FAIL |
| S1@v1 | 08:30 | h60 | 1205 | -1.34 | -0.78 | 3/6 | 0.000 | FAIL |
| S1@v1 | 08:30 | h120 | 1205 | -1.19 | -0.56 | 4/6 | 0.000 | FAIL |
| S1@v1 | 08:30 | close | 1205 | -4.81 | -1.54 | 3/6 | 0.005 | FAIL |
| S2@v1 | 08:30 | h30 | 321 | -0.40 | -0.15 | 3/6 | 0.000 | FAIL |
| S2@v1 | 08:30 | h60 | 321 | +0.06 | 0.01 | 4/6 | 0.010 | FAIL |
| S2@v1 | 08:30 | h120 | 321 | +4.56 | 1.03 | 5/6 | 0.022 | FAIL |
| S2@v1 | 08:30 | close | 321 | +1.35 | 0.20 | 4/6 | 0.048 | FAIL |
| S3@v1 | 10:00 | h30 | 626 | +0.59 | 0.55 | 3/6 | 0.000 | FAIL |
| S3@v1 | 10:00 | h60 | 626 | -0.51 | -0.35 | 4/6 | 0.000 | FAIL |
| S3@v1 | 10:00 | h120 | 626 | -0.63 | -0.33 | 3/6 | 0.000 | FAIL |
| S3@v1 | 10:00 | close | 626 | +0.54 | 0.16 | 4/6 | 0.007 | FAIL |
| S4@v1 | 10:00 | h30 | 624 | -0.14 | -0.14 | 3/6 | 0.000 | FAIL |
| S4@v1 | 10:00 | h60 | 624 | +0.46 | 0.33 | 4/6 | 0.000 | FAIL |
| S4@v1 | 10:00 | h120 | 624 | +2.10 | 1.14 | 4/6 | 0.000 | FAIL |
| S4@v1 | 10:00 | close | 624 | +3.45 | 1.07 | 3/6 | 0.014 | FAIL |
| S5@v1 | 10:00 | h30 | 602 | +1.27 | 1.11 | 4/6 | 0.000 | FAIL |
| S5@v1 | 10:00 | h60 | 602 | +2.78 | 1.84 | 6/6 | 0.000 | FAIL |
| S5@v1 | 10:00 | h120 | 602 | +1.80 | 0.92 | 5/6 | 0.000 | FAIL |
| S5@v1 | 10:00 | close | 602 | -0.28 | -0.08 | 4/6 | 0.018 | FAIL |
| S6@v1 | 08:30 | h30 | 1248 | -3.53 | -1.64 | 4/6 | 0.001 | FAIL |
| S6@v1 | 08:30 | h60 | 1248 | -4.14 | -1.51 | 5/6 | 0.004 | FAIL |
| S6@v1 | 08:30 | h120 | 1248 | -8.50 | -2.65 | 5/6 | 0.019 | FAIL |
| S6@v1 | 08:30 | close | 1248 | -21.68 | -5.04 | 6/6 | 0.048 | PASS |
| S7@v1 | 08:30 | h30 | 1239 | +11.75 | 5.70 | 6/6 | 0.000 | PASS |
| S7@v1 | 08:30 | h60 | 1239 | +15.17 | 5.47 | 6/6 | 0.001 | PASS |
| S7@v1 | 08:30 | h120 | 1239 | +13.81 | 4.29 | 6/6 | 0.003 | PASS |
| S7@v1 | 08:30 | close | 1239 | +22.21 | 4.49 | 6/6 | 0.034 | PASS |
| S8@v1 | 08:30 | h30 | 1043 | +10.83 | 5.55 | 3/5 | 0.000 | FAIL |
| S8@v1 | 08:30 | h60 | 1043 | +12.94 | 4.99 | 4/5 | 0.000 | PASS |
| S8@v1 | 08:30 | h120 | 1043 | +18.40 | 5.86 | 5/5 | 0.009 | PASS |
| S8@v1 | 08:30 | close | 1043 | +33.40 | 7.10 | 4/5 | 0.043 | PASS |

**64 tests; 12 pass the full bar, 0 directional.** S1-S5 (direction) pass nothing on either market: none
reaches |t| 2 except S6's neighbours, and the largest directional E is 4.56 ticks (NQ S2 h120, t 1.03).
Passes are all range-state: S7 (wide overnight range -> bigger moves), S8 (the control) and S6 with a NEGATIVE E
(NR7 days are followed by SMALLER moves to the close, not breakouts). No test's null share exceeds 5%; the
closest are NQ S6 close (0.048) and NQ S8 close (0.043). No strategy is built from Stage 1 alone.

## Overlap (share of the row setup's active days that are also active days of the column setup)

ES

| | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| S1 | 1.00 | 0.26 | 0.50 | 0.43 | 0.43 | 0.15 | 0.29 | 0.42 |
| S2 | 0.98 | 1.00 | 0.44 | 0.41 | 0.48 | 0.13 | 0.35 | 0.41 |
| S3 | 0.96 | 0.22 | 1.00 | 0.58 | 0.48 | 0.17 | 0.34 | 0.41 |
| S4 | 0.96 | 0.24 | 0.68 | 1.00 | 0.58 | 0.15 | 0.26 | 0.40 |
| S5 | 0.97 | 0.29 | 0.56 | 0.58 | 1.00 | 0.13 | 0.33 | 0.39 |
| S6 | 0.97 | 0.22 | 0.56 | 0.42 | 0.37 | 1.00 | 0.12 | 0.50 |
| S7 | 0.98 | 0.31 | 0.59 | 0.39 | 0.49 | 0.06 | 1.00 | 0.37 |
| S8 | 1.00 | 0.25 | 0.51 | 0.42 | 0.41 | 0.18 | 0.26 | 1.00 |

NQ

| | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| S1 | 1.00 | 0.26 | 0.50 | 0.50 | 0.49 | 0.15 | 0.31 | 0.43 |
| S2 | 0.99 | 1.00 | 0.44 | 0.51 | 0.54 | 0.14 | 0.35 | 0.44 |
| S3 | 0.96 | 0.23 | 1.00 | 0.64 | 0.52 | 0.18 | 0.34 | 0.42 |
| S4 | 0.96 | 0.26 | 0.64 | 1.00 | 0.63 | 0.15 | 0.27 | 0.42 |
| S5 | 0.97 | 0.29 | 0.54 | 0.65 | 1.00 | 0.12 | 0.36 | 0.41 |
| S6 | 0.95 | 0.23 | 0.59 | 0.48 | 0.39 | 1.00 | 0.21 | 0.47 |
| S7 | 0.98 | 0.29 | 0.56 | 0.43 | 0.57 | 0.10 | 1.00 | 0.36 |
| S8 | 1.00 | 0.27 | 0.51 | 0.50 | 0.48 | 0.17 | 0.27 | 1.00 |

S1 is active (+1 or -1) on every day after its warm-up, so the S1 column is near 1 by construction. S3/S4/S5
overlap 0.5-0.7 (all read the 10:00 price against nearby levels). S6 and S7 rarely coincide (0.06-0.21).

## Active sessions per year (state +-1 or present, eligible, after warm-up)

| setup | ES 2010 | 2011 | 2012 | 2013 | 2014 | 2015 | NQ 2010 | 2011 | 2012 | 2013 | 2014 | 2015 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| S1 | 65 | 200 | 202 | 249 | 239 | 250 | 65 | 200 | 202 | 249 | 239 | 250 |
| S2 | 22 | 55 | 41 | 60 | 73 | 68 | 15 | 63 | 39 | 59 | 81 | 64 |
| S3 | 58 | 110 | 104 | 111 | 122 | 120 | 55 | 111 | 101 | 117 | 114 | 128 |
| S4 | 49 | 89 | 79 | 107 | 107 | 107 | 60 | 88 | 95 | 135 | 128 | 118 |
| S5 | 42 | 90 | 87 | 107 | 106 | 103 | 48 | 101 | 97 | 120 | 120 | 116 |
| S6 | 18 | 33 | 26 | 34 | 37 | 38 | 21 | 26 | 32 | 33 | 39 | 41 |
| S7 | 16 | 60 | 45 | 80 | 73 | 87 | 20 | 71 | 50 | 80 | 77 | 89 |
| S8 | 0 | 104 | 47 | 58 | 124 | 179 | 0 | 97 | 54 | 51 | 133 | 182 |

S8 starts mid-2011 (21 + 252 sessions of warm-up from the first data day). On ES, 2011 has only "present" S8
days in the sample (the warm-up ends during the August 2011 volatility), so no 2011 E exists and ES S8 has 4 years
with data; NQ has 5.

## Tests
411 passed (full suite, 120 s). New: tests/test_components.py (17: seal ranges incl. reversed / timed / missing
dates, frozen flag, every research loader refuses before reading, loaded-bar check; feature values and VWAP by
hand; skip rules incl. a 16-minute gap vs 18 three-minute quiet runs, early close, excluded, missing 10:00 and
14:59 bars; S1-S8 by hand incl. every boundary in the brief; component ids; no look-ahead for every setup when
bars at/after D and later sessions change, and sigma_D unchanged), tests/test_stage1.py (8: Stage 1 date refusal,
directional statistics and drift removal by hand, Welch t against scipy, year-sign rule, pass flags, seeded
permutation null, S8 control passes on a synthetic volatility-regime world and logs 32 trials, a flat world fails
the control and logs nothing), and a Stage 1 tab test in tests/test_export_results.py.
Changed existing tests: three used 2018 dates incidentally (holdout-file checks in both pre-check tests, and
run_market's reproduction test); moved to 2015. test_run_grid's "2018-12-31 is allowed" became "2015-12-31 is
allowed, 2018-12-31 is refused by the seal".

## Notes
- Past results that used 2016-2018 predate the seal and stay as history: momentum (A), ORB (B), gap fade (M),
  eu_open (Q) and vm_idx grids/pre-checks, and the trial-ledger rows backfilled from them.
- A gap found while testing: a reversed range (end before start) slipped past the first seal draft; it now covers
  the same days as the ordered range.
- The precheck scripts' report header still prints "development sessions 2010-06-07..2018-12-31" as a fixed line;
  their data now stops at 2015-12-31 by default. Cosmetic, not changed in this round.
