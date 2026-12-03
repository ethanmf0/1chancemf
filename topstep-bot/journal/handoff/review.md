# Brief: validation round 2 (trial ledger, deflated Sharpe, PBO, shuffled data, price noise)

From: Build chat, 2026-12-03. Usual round: /clear first; plan to journal/handoff/plan.md and wait for approval, build, test, write journal/handoff/result.md, commit.

## Why now
The next research track (setup/trigger/exit components, then an automatic search over ~2,744 combinations with walk-forward procedures P1/P1b) will try thousands of variants. With that many tries, the best one looks good by luck. These tools measure and penalise that before anything reaches the exam. Only dummy-2.0.0 has been examined so far, so the exam can still be changed without moving goalposts.

## 1. Trial ledger: journal/trials.csv (new)
One row per tested variant, from every research script: trial_id, run_utc, script, family, variant label/params, market, period start/end, n_days, n_trades, daily net Sharpe (annualised, sqrt(252), zero-trade days count as 0), skew and kurtosis of daily net, code_commit.
- Append from run_grid.py, every precheck_*.py and validation.py (validation rows flagged as exam looks).
- Backfill from what is on disk (results/ grid, mom_grid and precheck folders, backtest_runs.csv, precheck_runs.csv). Where a daily series is not on disk, record what is known and leave Sharpe blank; say how many were backfilled fully vs partly.
- Daily net P&L per trial saved to results/trials/<trial_id>.parquet (needed for PBO and correlation-based effective N). New runs always save it.

## 2. Deflated Sharpe ratio (Bailey and Lopez de Prado 2014)
research/overfit.py: deflated_sharpe(sr, n_days, skew, kurt, n_trials, var_trial_sr) -> probability. Expected max Sharpe of N independent trials from the standard formula.
- Effective number of trials: from the ledger's daily series, cluster trials by return correlation (e.g. hierarchical clustering, cut at a threshold set in config) and count clusters; report raw N and effective N. Trials without a daily series count as their own cluster (conservative).
- Which trials count for an exam: all trials of the strategy's family plus any trial listed as its ancestor (config option to count ALL trials instead). Say what you recommend.
- New gate G10: deflated Sharpe probability >= 0.95 on the validation period (threshold in config).

## 3. Probability of backtest overfitting (Bailey, Borwein, Lopez de Prado, Zhu 2017), CSCV
pbo(matrix T x N of daily net returns, S=16 blocks) -> PBO, plus the logit distribution and the performance-degradation slope. Used:
- in development, by run_grid and later the search engine, on the dev daily series of all combos of a grid (report only, written to the grid output and the workbook);
- in the exam: new gate G11 for strategies that came out of a grid or search: PBO <= 0.20 computed on the DEV grid that produced them (N/A for single-rule strategies). Threshold in config.

## 4. Shuffled-data test (gate G12)
Build synthetic sessions by shuffling the 1-minute log returns WITHIN each session (keeps each day's open, distribution and volatility; destroys timing), rebuilding OHLC consistently (high/low at least the open/close of each bar). Run the strategy on 20 shuffled copies of the validation period (seeds from config). Pass: real net > 95th percentile of the shuffled nets. Purpose: an edge that also appears on shuffled data is not about timing (or the code leaks). Keep it in research/; do not change the backtester's fill logic.

## 5. +-1 tick price noise test (gate G13)
Add independent uniform noise of -1, 0 or +1 tick to every bar's O, H, L, C (then re-impose H >= max(O,C), L <= min(O,C)), for both what the strategy sees and the fills. 20 seeds. Pass: median net over seeds > 0 AND >= 50% of the real net. Purpose: a result that depends on exact price levels is fragile.

## Config, records, report
- Thresholds and seeds in config/validation.yaml (comments say what each gate means). Validator 1.2.0.
- validation_runs.csv: new columns appended at the end (G10-G13 plus key numbers), old rows unchanged.
- Report sections for G10-G13; export_results picks the new columns up (check the Validation exam tab).
- Runtime: shuffle + noise add 40 backtests per exam; say the expected time and make seed counts configurable.

## Tests
- Deflated Sharpe against a hand-worked example (and the paper's numerical example if you can reproduce it); more trials lower the probability; effective N from a constructed correlation matrix (identical series count once).
- PBO: a matrix where one column truly dominates gives PBO near 0; pure-noise columns give PBO near 0.5.
- Shuffle: per-session open, close... per-session return multiset preserved, timing changed; OHLC valid; a planted time-of-day edge disappears on shuffled data.
- Noise: values move by at most 1 tick, OHLC valid; seeds reproducible.
- Ledger: rows from each script; backfill count; daily series saved.
- Gates: each of G10-G13 failing alone fails the verdict; N/A handling for G11.
- Real-data check: one --no-write exam of dummy-2.0.0 on nq; paste the new sections and runtime.
- All existing tests pass.

## Not now
Effective-N methods beyond clustering, combinatorial purged CV for the search engine (round with item 4 of the backlog), live decay alarm.
