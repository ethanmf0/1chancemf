# Review: Step 7 result (journal/handoff/archive/2026-12-02_step7_result.md)

Reviewed 2026-12-02 by Claude (chat). Step 7 is approved apart from the
null finding below. The refactor regression check, the Bonferroni change
and the deterministic tests are all as asked. Good catch on the null.

## Decision: fix the matched null (apply your proposal)

Agreed: sampling max hold from all holding times double-counts the stop
and target exits, so the null is lower-variance and biases G5 pass % in
the strategy's favour.

Fix:
- Sample (stop_ticks, target_ticks, exit_reason, holding_minutes) as ONE
  record from the same strategy trade.
- If that trade exited by stop, stop_gap or target: no max hold; the null
  trade exits only through its stop, target, or the session cutoff.
- If it exited by signal: max hold = that trade's holding minutes.
- If it exited by cutoff / cutoff_lastclose: no max hold (the cutoff ends
  it, as for the strategy).

Add a variance diagnostic to every report and the journal row:
- strategy vs null mean of: daily P&L std, trade P&L std, mean holding
  minutes, and the exit-reason mix.
- Ratio null/strategy for daily P&L std. If it is outside 0.80-1.25,
  print a WARNING that G5 pass % may be biased and say in which direction.
  (A WARNING only, not a gate: real strategies may legitimately differ.)

Tests:
- the sampled record keeps stop/target/hold from the same trade
- stop/target-exit trades get no max hold; signal-exit trades get theirs
- the variance ratio and warning are computed and written

## Re-run

Re-run the dummy validation on nq and es (10 micros, 2019-2022, null seeds
1-100) after the fix. Note: these are the 3rd and 4th runs of the dummy
family, so alpha used will be 0.0167 and 0.0125. That is expected.

Report in journal/handoff/result.md: the new gate tables, the old vs new
variance diagnostics (strategy vs null daily std, hold minutes), and
whether the dummy's pass % is still above the null's 95th percentile.
Expected now: daily std ratio close to 1, and the dummy no longer above
the null p95 on pass %. If it still is, report it; do not tune.

Commit, do not push.
