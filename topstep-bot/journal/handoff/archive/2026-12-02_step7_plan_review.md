# Review: Step 7 validation plan (journal/handoff/plan.md)

Reviewed 2026-12-02 by Claude (chat). Plan approved with the answers and
three changes below. Build it. The brief is now in
journal/handoff/archive/2026-12-02_step7_brief.md and still applies.

## Answers

1. p-value (1 + k) / (1 + N), ties against the strategy: yes.
2. G4 FAIL when base net <= 0: yes.
3. Market in the report name: yes.
4. Backtester refactor (prepare once, run many): yes, with change (a).
5. Missed null slots carry to the next flat bar in the session, else
   dropped, realised count reported: yes. Also put the realised/target
   ratio in the report; warn if below 90%.
6. Walk-forward selects by train net $: yes.
7. Understood. With two markets the dummy has about a 10% chance that one
   of them passes G2 by luck. If that happens, rerun that market with
   null seeds 101-200 and report both before concluding anything.

## Changes

a. Refactor regression check. After splitting run_backtest into prepare +
   run_prepared, rerun the dummy seed 1 on nq and es and confirm trades,
   net, fees and max drawdown are identical to the journal rows
   20261202-015553_dummy_nq_MNQ_s1 and 20261202-015559_dummy_es_MES_s1.
   Add a test that run_backtest and prepare + run_prepared give identical
   trades on synthetic data. Do not append these check runs to the journal.

b. Multiple looks. Each extra validation run of the same family makes a
   lucky pass more likely, so tighten G2 as the family is re-tested:
   alpha used = g2_alpha / family_validation_runs (Bonferroni), where the
   count includes this run. Put `g2_alpha_adjust: bonferroni` in
   config/validation.yaml (option `none` keeps 0.05). Show both the raw
   alpha and the alpha used in the report. Test it.

c. Deterministic tests. The planted-edge test uses N = 40 null runs, so
   with random seeds the dummy would pass G2 about 1 time in 20 and the
   test would be flaky. Fix every seed in tests (bars, dummy and null) so
   the test is deterministic, and assert the actual p-values, not only
   pass/fail.

## When done

As in the brief: run the dummy on nq and es at 10 micros, 2019-2022,
null seeds 100. Commit, do not push. Write journal/handoff/result.md with
the gate tables, regression check result, test names, runtime and files
changed.
