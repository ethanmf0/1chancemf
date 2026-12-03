# Plan: validation round 2 (trial ledger, deflated Sharpe, PBO, shuffled data, price noise)

Brief: journal/handoff/review.md (2026-12-03). Waiting for approval before any code.

## What I found
- The backtester's daily frame has one row per session, $0 on no-trade days, so a daily net series exists for every
  run; run_grid currently throws it away (keeps trades only).
- validate() already backtests every dev grid point for G6 (walk-forward), so the dev T x N matrix for G11 can be
  built there without new data loading.
- load_period() discards the raw bars after prepare(); G12/G13 need them (bars are transformed, then prepared again).
- scipy is not installed. Normal cdf / inverse cdf can come from Python's statistics.NormalDist; hierarchical
  clustering cannot (see question 1).
- On disk for the backfill:
  - results/backtests/* (6 dummy runs, 2010-2022): daily.csv -> full rows.
  - precheck vm_idx: sessions.csv has the daily net (base costs) of all 18 cells -> full rows.
  - precheck eu_open: trades.csv has gross ticks per session -> daily net = (gross - 2 ticks - fee ticks) x tick value,
    the same definition as its summary net_2 -> full rows (4).
  - grids (momentum 48, ORB 40, gap fade 24 combos; backtest_runs.csv rows): no daily series -> partial rows (112):
    trades, net, period known; Sharpe/skew/kurt/n_days blank.
  - validation_runs.csv (6 dummy exam looks): no daily series -> partial rows, flagged exam looks.
  Expected: 28 full, 118 partial.

## Definitions I will use (say if you disagree)
- Trial = one variant (strategy/rule + params + market) at standard costs (1 tick per side). The 2-tick reruns and
  the vm_idx stress rows are cost stresses of the same variant, not new trials. Inside the exam, the null, G3/G4/G7
  variations, and walk-forward points are not trials; the exam look itself is (exam_look = True).
- Sharpe in the ledger: annualised, mean/std x sqrt(252) of daily net, zero-trade days = 0. Kurtosis is Pearson
  (normal = 3), as the DSR formula needs.
- DSR (Bailey and Lopez de Prado 2014): SR0 = sqrt(V) x ((1-g) Z(1-1/N) + g Z(1-1/(N e))), g = Euler-Mascheroni;
  DSR = Phi((SR - SR0) sqrt(T-1) / sqrt(1 - skew SR + (kurt-1)/4 SR^2)), all in per-day units (function converts
  from annualised inputs). N = 1 -> SR0 = 0 (plain probabilistic Sharpe). Fewer than 2 counted trials with a Sharpe
  -> V unknown -> G10 FAIL ("cannot deflate"), conservative.
- Effective N: correlation of daily net over overlapping sessions (pairs with < `min_overlap_days` overlap count as
  uncorrelated), distance 1 - rho, average linkage, cut at rho = `cluster_corr` (config, 0.5). Trials without a
  daily series are their own cluster. Report raw N and effective N.
- Trials counted for an exam: default `family` = all trials of the strategy's family plus families listed in a new
  optional registry column `ancestors` (e.g. a search family). Option `all` counts every trial in the ledger.
  Recommendation: gate on `family` (Sharpes of unrelated ideas inflate V and N without being the same search), but
  always print the `all` result in the report beside it, so the cost of counting everything is visible.
- PBO (CSCV, Bailey et al. 2017): S = 16 blocks of the T x N daily matrix, every C(16,8) = 12,870 IS/OOS split,
  metric = Sharpe; omega = OOS rank of the IS-best column / (N+1), logit = ln(omega/(1-omega)); PBO = share of
  logits <= 0; degradation slope = OLS slope of OOS Sharpe on IS Sharpe of the IS-best column. Needs N >= 2.

## Files
New
- research/trials.py: ledger (journal/trials.csv append, header migration), daily series save/load
  (results/trials/<trial_id>.parquet), stats (Sharpe/skew/kurt), counting rule (family + ancestors / all).
- research/overfit.py: expected_max_sharpe, deflated_sharpe, effective_n (clustering), pbo.
- research/synthetic.py: shuffle_within_sessions(bars, seed), price_noise(bars, seed, ticks=1, tick_size).
  - Shuffle: per session, the first bar is fixed (keeps the open); bars 2..n are permuted as whole units
    (gap from the previous close, body, upper wick, lower wick in log terms, plus volume), then prices are rebuilt
    from the open, rounded to the tick, and H >= max(O,C), L <= min(O,C) re-imposed. Session close and the
    multiset of bar returns are preserved (up to tick rounding); timestamps, excluded flags, instrument and
    adj_offset stay in place. Warm-up sessions are shuffled too.
  - Noise: independent uniform {-1, 0, +1} ticks on O, H, L, C of every bar, then H/L re-imposed. The strategy and
    the fills both read these bars. Backtester fill logic unchanged.
- research/backfill_trials.py: one-off backfill from disk (idempotent: skips trial ids already in the ledger).
- tests/test_overfit.py, tests/test_synthetic.py, tests/test_trials.py; gate tests added to tests/test_validation.py.
Changed
- research/run_grid.py: keep r1.daily per combo; append one trial per combo and save its daily parquet; compute PBO
  per market on the combos' daily matrix -> pbo.csv in the run folder + a section in summary.txt.
- research/precheck_eu_open.py, precheck_vm_idx.py: append trials (4 / 18) with daily series.
- research/validation.py (1.2.0): load_period keeps raw bars; walk-forward keeps each point's dev daily series ->
  G11; G10 from the ledger + the validation daily series; G12 shuffle (20 seeds), G13 noise (20 seeds); report
  sections; exam look appended to the ledger (not with --no-write). Verdict PASS needs G10-G13 PASS or N/A
  (only G11 can be N/A: single-rule strategy, no param_grid).
- research/validation.py register: optional `--ancestors fam1,fam2`; registry gets an `ancestors` column (old rows blank).
- config/validation.yaml: g10 {min_prob 0.95, count family, cluster_corr 0.5, min_overlap_days 60},
  g11 {max_pbo 0.20, blocks 16}, g12 {seeds 20, seed_start 1, percentile 95},
  g13 {seeds 20, seed_start 1, ticks 1, min_share_of_real 0.5}, with comments.
- validation_runs.csv: columns appended at the end: G10, G11, G12, G13, dsr_prob, dsr_sr, dsr_sr0, trials_raw,
  trials_eff, trials_all_raw, trials_all_eff, dsr_prob_all, pbo, pbo_slope, shuffle_net_p95, noise_net_median.
  Old rows unchanged (blank).
- research/export_results.py: Validation exam tab shows the new gates (already generic) and the key numbers; grid
  tabs show pbo.csv under the table; Summary gains "Dev PBO (worst market)" for grids.

## Runtime
Each G12/G13 seed = transform the bars + prepare + one backtest of the validation period (+ 60-day warm-up).
I will time it; my guess is 2-4 s per seed, so +1.5 to 3 minutes per exam (40 seeds) on top of ~1 minute now.
Seed counts are in config.

## Questions
1. Clustering needs average-linkage hierarchical clustering. Options: (a) add scipy to requirements (tested,
   fast enough for the ~2,744-trial search); (b) write it myself in numpy (O(N^2) memory, slower, more code to test).
   I recommend (a).
2. OK with the trial definition (2-tick reruns and stress rows are not trials) and with gating G10 on
   family + ancestors while reporting `all`?
3. OK that G10 FAILs when fewer than 2 counted trials have a Sharpe (cannot estimate the variance)?

## Tests
As in the brief: DSR against a hand-worked example and the paper's example (SR 2.5 annualised, T 1250, skew -3,
kurt 10, N 100, V 0.5 -> about 0.90) if it reproduces; more trials lower DSR; effective N on a constructed matrix
(identical series once, independent series each); PBO dominant column ~0, noise ~0.5; shuffle keeps per-session
open/close and the return multiset, changes timing, OHLC valid, a planted time-of-day edge disappears; noise moves
each price by at most one tick, OHLC valid, seeds reproducible; ledger rows from run_grid / both pre-checks /
validation, backfill counts, parquet saved; each of G10-G13 failing alone fails the verdict; G11 N/A. Full suite.

## Then
Backfill the ledger, one --no-write exam of dummy-2.0.0 on nq (new report sections and runtime pasted into
result.md), refresh the workbook, result.md, commit.
