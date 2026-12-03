# Brief: component framework (part 1: setups) + Stage 1 setup scan

From: Build chat, 2026-12-03. Usual round: /clear first; plan to journal/handoff/plan.md and wait for approval, build, test, run, write journal/handoff/result.md, commit.

## Context
Owner direction: an ADAPTIVE system built from reusable components (setups = context, triggers = entry events, exits = trade management) rather than single hand-made strategies. Research spec "menu v1" (Strategy Research chat, approved 2026-12-03). Later rounds: triggers T1-T7 and exits E1-E6, then a search engine and walk-forward procedures P1/P1b. THIS round: the framework skeleton, the 8 setups, and Stage 1 (do setups shift forward returns at all?).

## SEAL (hard rule, enforced in code)
Inside development data, 2016-01-01 to 2018-12-31 is SEALED until the owner sets a freeze flag. Add config/research.yaml with `seal: {start: "2016-01-01", end: "2018-12-31", frozen: false}`. Any research loader used by this track must refuse dates in the sealed range while frozen is false (raise, with a clear message). Stage 1 uses 2010-06-07 to 2015-12-31 ONLY. Validation (2019-2022) and holdout (2023+) rules unchanged. Test that the seal cannot be bypassed by a date argument.

## Framework (new package components/)
- components/base.py: abstract Setup (name, decision_ct_minute, directional: bool, warmup_sessions, state(history, session) -> +1 / -1 / 0 for directional or True/False for range-state; uses only bars that started before the decision time), and interface stubs for Trigger and Exit (docstrings describing what round 4 will fill in; no implementations yet).
- A shared per-session feature table built once per market (prior-session RTH high/low/close, RTH volume, overnight high/low, ADR20, RTH range, sigma_D from vm_idx's definition, VWAP and its inputs at 10:00), so setups are cheap and consistent. Cross-session values use adjusted prices; within-session values raw (= adjusted).
- components/setups.py: S1-S8 below, exactly as defined. Parameters are fixed (not tuned).
- Every component has a unique id and version (e.g. "S3@v1") so the trial ledger can record which menu version produced a test.

## Conventions
- CT clock; bars stamped by start time. Decision at time D uses only bars that started before D. P0 = open of the bar starting at D.
- RTH = bars 08:30-14:59 CT. ON = 17:00 previous day to 08:29. "Prior session" = previous session with a full RTH session (skip early-close and excluded sessions as priors).
- Skip a session if: excluded (holiday), early close, missing the decision bar or a horizon bar, or a run of missing minutes longer than 15 inside RTH. (Do NOT use "more than 5 missing bars": quiet minutes have no bar; same lesson as eu_open and vm_idx.)
- Tick 0.25. ADR20 = mean RTH (high - low) of the previous 20 sessions, in ticks.

## Setups (menu v1, fixed definitions)
Directional (state +1 / -1 / none):
- S1 daily trend, D = 08:30: C_k = close of the 14:59 bar of session k. SMA50 = mean of C over the last 50 sessions through D-1. s = +1 if C_{D-1} > SMA50 else -1. Warm-up 50.
- S2 prior-session volume-conditioned move, D = 08:30: ret = ln(C_{D-1}/C_{D-2}). A = mean |ret| over the 20 sessions before D-1. VR = RTH volume of D-1 / mean RTH volume of D-21..D-2. If |ret| >= 0.75 A and VR >= 1.2: s = -sign(ret). If |ret| >= 0.75 A and VR <= 0.8: s = +sign(ret). Else none.
- S3 position vs prior-day range, D = 10:00: PDH/PDL = RTH high/low of the prior session. P = open of the 10:00 bar. s = +1 if P > PDH, -1 if P < PDL, else none.
- S4 position vs overnight range, D = 10:00: ONH/ONL = high/low of the ON bars. s = +1 if P > ONH, -1 if P < ONL, else none.
- S5 position vs session VWAP, D = 10:00: VWAP = sum((H+L+C)/3 x volume) / sum(volume) over RTH bars 08:30-09:59. d = (P - VWAP) in ticks / ADR20. s = sign(d) if |d| >= 0.15 else none.
Range-state (present / absent; used later as gates):
- S6 NR7, D = 08:30: R_k = RTH high - low. Present if R_{D-1} is the smallest of R_{D-7}..R_{D-1}.
- S7 wide overnight range, D = 08:30: ONR = ONH - ONL. Present if ONR >= 1.25 x median ONR of the previous 20 sessions.
- S8 high-volatility regime, D = 08:30 (POSITIVE CONTROL): sigma_D as in research/precheck_vm_idx.py (RV_k = sum of squared 1-min log returns in session k, sigma_D = sqrt(mean RV over the 21 valid sessions before D)). Present if sigma_D > median sigma over the previous 252 sessions (strict). Warm-up 252. If S8 does not show a lift in absolute forward move, the test code is broken: treat as a failure of the run.

## Stage 1 scan: research/stage1_setups.py
- ES and NQ, 2010-06-07 to 2015-12-31. Horizons: +30, +60, +120 minutes (forward price = open of the bar starting at D+h) and the 14:59 bar close. Returns in ticks, gross. Warm-up sessions dropped.
- Directional S1-S5: x_t = s_t x (r_t - rbar), rbar = mean forward return over ALL eligible sessions at that decision time and horizon (drift removed). E = mean x_t over sessions with a state; t-stat. Sign read from the data (two-sided).
- Range-state S6-S8: E = mean |r| with setup present minus mean |r| when absent; Welch t.
- Pass (all three): |E| >= 2x round-trip cost in ticks (ES 6, NQ 8.8), |t| >= 2, yearly E has the same sign as pooled E in >= 4 of the 6 years 2010-2015 (2010 partial; S8 counts only years with data).
- Null calibration per test (computation only, not extra looks): 1,000 permutations of the state labels across sessions (same label frequencies); report the share of permutations passing the full triple bar; if > 5%, flag "cannot separate from chance".
- Report per test: n, E, t, per-year E and n, sessions per year, pass flags, null share, and an overlap matrix (share of each setup's days that overlap each other setup), per market.
- 64 tests (8 setups x 4 horizons x 2 markets). Log each in journal/trials.csv (family stage1_setups, variant e.g. "S3@v1|h120|es", with its per-session x_t series saved as the daily series so effective N works). Also rows in journal/precheck_runs.csv-style output: results/stage1/<run_id>/ (tests.csv, yearly.csv, overlap.csv, null.csv, report.txt). Make the workbook exporter show a Stage 1 tab (generic over tests.csv is fine).
- Print a verdict table; no strategy is built from Stage 1 alone. Zero directional passes is a valid result.

## Tests (synthetic, hand-checkable)
- Seal: loader refuses any 2016-2018 date unless frozen; Stage 1 refuses an end after 2015-12-31.
- Each setup on hand-made sessions: S1 SMA50 boundary; S2 all four branches; S3/S4 above, below, inside; S5 VWAP by hand and the 0.15 threshold; S6 strictly smallest (ties: not present); S7 1.25x boundary; S8 strict median and 252 warm-up.
- No look-ahead: changing any bar at or after D (and later sessions) leaves the state unchanged.
- Skip rules: early close, excluded, missing decision/horizon bar, a 16-minute gap skips while many short quiet runs do not.
- Statistics: drift removal, Welch t, year-sign rule, permutation null reproducible with a seed.
- S8 control on synthetic data where high-vol days really have larger moves: passes.
- All existing tests pass.

---

# Plan review (Build chat, 2026-12-03): APPROVED, build it

Answers:
1. Seal reach: (b). Also seal run_grid and every precheck_* script: default end becomes 2015-12-31 and they refuse sealed dates while frozen is false, with the same SealError message. Put the check in ONE shared function (e.g. components/data.py or a small research/seal.py) that all of them call, so there is a single place to unfreeze. The validation exam stays unsealed (G6/G11 walk-forward on dev 2010-2018 is part of the exam). Past results that already used 2016-2018 (families A, B, M, Q, vm_idx) stay as history; note in result.md that they predate the seal.
2. S8 control: approved as you propose (E > 0 and t >= 2 at every horizon on both markets; otherwise exit non-zero, CONTROL FAILED, outputs written for diagnosis, no trials logged).
3. Ledger series: approved.
4. All four horizon bars required per decision time: approved (same days across horizons).

In result.md: the verdict table per market (setup x horizon: n, E, t, years with the pooled sign, null share, PASS/FAIL), the S8 control line, the overlap matrices, sessions per year per setup, and the test count.
