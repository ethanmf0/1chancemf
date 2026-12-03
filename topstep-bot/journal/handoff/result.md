# Result: validation round 2 (trial ledger, deflated Sharpe, PBO, shuffled data, price noise)

Brief and plan review: journal/handoff/review.md. Plan: journal/handoff/plan.md (approved with: scipy; trial
definition as proposed; small-N rule; G12 shuffle modes; timed runtimes). Validator 1.2.0.

## Built
- research/trials.py: ledger journal/trials.csv (trial_id, run_utc, script, family, variant, params, market,
  period, n_days, n_trades, net, sharpe, skew, kurt, exam_look, backfill, daily_file, code_commit); daily net per
  trial in results/trials/<trial_id>.parquet. Sharpe annualised (sqrt 252, ddof 1, $0 on no-trade days); kurtosis
  Pearson (normal = 3); a constant series (std 0 up to float noise) gets blank Sharpe/skew/kurt.
- research/overfit.py: expected_max_sharpe, deflated_sharpe (+ detail), effective_n (scipy average linkage on
  1 - rho, cut at rho 0.5; < 60 common sessions or a constant series = uncorrelated; no series = own cluster),
  pbo (CSCV, all C(S, S/2) splits, Sharpe metric, logits, degradation slope).
- research/synthetic.py: shuffle_intraday, shuffle_sessions, price_noise (see "Design notes").
- research/backfill_trials.py: one-off, idempotent.
- Ledger rows from: run_grid (one per combination at 1 tick, with daily series), precheck_eu_open (4), precheck_vm_idx
  (18, base costs), validation (the exam look, exam_look = True, when the run is written; not with --no-write).
- run_grid also writes pbo.csv (per market, report only) and a PBO section in summary.txt.
- validation.py 1.2.0: G10-G13, report sections, new validation_runs.csv columns at the end (old rows unchanged),
  registry columns `ancestors` and `shuffle_mode` (register --ancestors, --shuffle-mode intraday|sessions|both;
  old rows blank = intraday), raw bars kept in PeriodData, walk-forward keeps each grid point's dev daily series
  for G11.
- config/validation.yaml: g10 {min_prob 0.95, count family, cluster_corr 0.5, min_overlap_days 60},
  g11 {max_pbo 0.20, blocks 16}, g12 {seeds 20, seed_start 1, percentile 95},
  g13 {seeds 20, seed_start 1, ticks 1, min_share_of_real 0.5}, each commented.
- export_results: Validation exam tab shows G10-G13 and the new numbers; grid tabs show pbo.csv under the table;
  Summary has a new last column "Dev PBO (worst market)" (n/a until a grid is rerun: old runs have no pbo.csv).
- requirements.txt: scipy 1.18.1.

## Gates
- G10: DSR of the validation daily series vs the counted trials (+1 for this exam). Counted N = 1: plain PSR
  (SR0 = 0). N >= 2 with >= 2 Sharpes: V from those Sharpes, formula N = effective N (raw reported). N >= 2 with
  < 2 Sharpes: FAIL "cannot deflate". Undefined Sharpe (zero variance): FAIL. Gate on family + ancestors; the `all`
  count is always shown beside it.
- G11: PBO <= 0.20 on the registered grid's development daily series; N/A without a grid or with one point.
- G12: real net > p95 of the shuffled nets, for every shuffle kind the registry asks for.
- G13: median net over noise seeds > 0 and >= 50% of the real net.
- Verdict PASS needs G10-G13 PASS (G11 may be N/A).

## Backfill (real ledger)
`python -m research.backfill_trials`: **28 full, 118 partial** (as planned).
- full: 6 single backtests (results/backtests/*/daily.csv), 4 eu_open cells (daily net = gross - 2 ticks - fee,
  the summary's net_2), 18 vm_idx cells (sessions.csv net_base).
- partial: 112 grid combinations (backtest_runs.csv 1-tick rows; the 2-tick rows are not trials), 6 dummy exam
  looks (validation_runs.csv; net per 1 contract). Sharpe/skew/kurt blank.
journal/trials.csv is committed; results/trials/ is under results/ and so gitignored, like every other result file.

## Real-data check: dummy-2.0.0 on nq (no journal write)
Same as `python -m research.validation run --id dummy-2.0.0 --market nq --no-write`, run from a script that also
saved the full report. Gate lines:

    G10 FAIL DSR 0.000 (need >= 0.95); Sharpe -1.97 vs SR0 0.71; trials (family) raw 13, effective 9
    G11 N/A  n/a: single-rule strategy (no parameter grid)
    G12 FAIL net $-38,142 vs shuffled (intraday) intraday: p95 $-17,529
    G13 FAIL median net $-39,787 over 20 seeds of +-1 tick noise (need > 0 and >= 50% of real $-38,142)

G0-G9 unchanged from earlier looks (verdict FAIL). New report sections:

    ## G10 deflated Sharpe ratio (Bailey and Lopez de Prado 2014)
    Validation daily net: 1017 sessions, Sharpe -1.97 (annualised), skew 0.29, kurtosis 3.88. This exam counts as one more trial.
    | trials counted | raw N | effective N | with daily series | with Sharpe | V(Sharpe) | SR0 | DSR |
    | family (gate) | 13 | 9 | 7 | 7 | 0.220 | 0.71 | 0.000 |
    | all (shown only) | 147 | 124 | 29 | 29 | 0.812 | 2.35 | 0.000 |

    ## G11 probability of backtest overfitting (CSCV, development grid)
    n/a: single-rule strategy (no parameter grid to select from).

    ## G12 shuffled data (mode intraday)
    | shuffle | seeds | mean net $ | p95 net $ | real net $ | s per seed |
    | intraday | 20 | -32,145 | -17,529 | -38,142 | 6.2 |

    ## G13 price noise (+-1 tick on every O, H, L, C)
    - 20 seeds: median net $-39,787, min $-45,972, max $-37,592; real net $-38,142
    - 2.5 s per seed

## Runtime (nq, 2019-2022 + 60-day warm-up, 1,461,980 bars)
- G12 intraday shuffle: **6.2 s per seed** (124 s for 20).
- G12 sessions shuffle: **2.2 s per seed** (timed separately on the same data, 3 seeds; 44 s for 20).
- G13 noise: **2.5 s per seed** (50 s for 20).
- Total exam: **307 s** (was about 60 s at validator 1.1.0); G12 + G13 about 174 s of it. A `both` strategy adds
  about 44 s more. G10 (ledger read + clustering) takes a few seconds. Seed counts are in config.
- Test suite: 385 passed in 95 s (was 41 s); the synthetic exams now run 40 extra backtests each.

## Tests
New: tests/test_overfit.py (paper's example reproduced: DSR 0.9004, SR0 1.789; hand-worked PSR and E[max];
more trials or more variance lower DSR; effective N with identical, scaled, near, far, negative and
non-overlapping series; PBO dominant ~0, noise ~0.5; input checks), tests/test_synthetic.py (intraday: open,
first bar, session close and bar-move multiset kept, timing changed, volume travels, OHLC valid, tick grid,
reproducible, planted 10th-bar edge disappears, session-long hold P&L identical; sessions: each day intact in
points, continuous, early-close row travels, prepare() accepts it, planted day-to-day momentum disappears; noise:
<= 1 tick, OHLC valid, reproducible), tests/test_trials.py (stats, record/load, counting, backfill counts and
idempotence, run_grid and both pre-checks write rows with series, grid PBO). tests/test_validation.py: each of
G10-G13 failing alone fails the verdict, G11 N/A, DSR small-N rules and family/ancestors/all counting, G12 on a
planted intraday edge (intraday shuffle kills it, sessions shuffle keeps it), G13 seeds, walk-forward PBO,
registry columns and migration, end-to-end report/journal/exam-look row.
Changed existing tests (new features, not weaker checks): the `_R()` fixture gets passing G10-G13 inputs; the
gate set is G0-G13; validator version 1.2.0 in the row check; the 1.1.0 migration test checks its 9 columns as a
prefix since more columns follow; run_validate uses a temporary ledger.

## Design notes and deviations
- Session shuffle re-bases additively (points), not multiplicatively: a multiplicative re-base rescaled a 5-tick
  move into 4 or 6 ticks after rounding and wrongly lowered the shuffled nets of a planted per-day edge. Additive
  keeps every bar's tick move exact and prices on the tick grid. The first slot opens at the original first open,
  so the period's total move differs from the original only by the overnight gap of the session placed first. A
  shift to price <= 0 raises (not possible at index futures levels over 4 years in practice).
- Session shuffle keeps wall-clock times; bars whose moved time does not exist or is ambiguous on the new date
  (DST switch nights, overnight only) are dropped. adj_offset becomes 0 (the rebuilt series is continuous).
- Shuffles include the 60-day warm-up sessions (session mode can move warm-up days into the validation period
  and back); the backtest is still sliced to the validation dates.
- "Session-long hold identical under intraday shuffle" is tested in price terms (session open to session close).
  A backtested hold fills at the next bar's open, and bar 2's open moves under the shuffle, so a backtester
  P&L is close but not identical; that is the case the sessions mode exists for.
- G10 compares a validation-period Sharpe with the variance of mostly development-period trial Sharpes (that is
  what the ledger holds); the effective-N clustering uses only overlapping sessions.
- The Edge synthetic strategy earns exactly $10 a day, so its Sharpe is undefined and G10 FAILs ("Sharpe
  undefined"); tests of the DSR maths use noisy series.
