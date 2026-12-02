# Review: topstep_sim plan (journal/handoff/plan.md)

Reviewed 2026-12-02 by Claude (chat). Plan approved with the answers and
changes below. Build it. The original brief is now in
journal/handoff/archive/2026-12-02_step6_brief.md (still applies).

## Answers to your questions

1. Floor after a payout - real rule found. Topstep's payout policy FAQ
   (help.topstep.com/en/articles/8284233): "Your MLL is set to $0 after
   your first Payout." "If it's already at $0, it stays there." "The
   remaining balance becomes your effective loss floor."
   So: on the FIRST payout, set the floor to 0 even if it was below 0
   (this can raise it). After that it stays at 0. I added
   `xfa.mll_after_payout: 0` to config/topstep_50k.yaml - read it from
   there. Add a test: floor at -1,500, balance 1,600, payout 800,
   balance 800, floor becomes 0, so a -800 intraday dip breaches.
2. Trading days: yes. 2-day minimum counts days with >= 1 trade; the
   60-day timeout counts all sessions.
3. Rolling starts: yes, skip starts with < 180 sessions left and report
   the count. Say in the summary that rolling starts overlap.
4. Calendar blocks for bootstrap: 1.45 calendar days per session
   (365/252) instead of 1.4.
5. Leaving out resets, Live Funded Account and the DLL 4,000 cap: fine.

## Changes

a. Order inside a day: check the floor breach BEFORE the pass check. A
   day that touches the floor intraday fails even if it closes above
   the target. Test it.
b. Date range: add `--start` / `--end` (session dates) so the same run
   can be simulated on 2010-2018 and on 2019-2022 separately. Put the
   range in the summary and the journal row.
c. Combine contracts: cap at 50 micros from config and warn if a grid
   value exceeds it.
d. Winning days after a payout: the day the payout is requested does not
   count toward the next 5 (payout policy). Test it.
e. Bootstrap needs at least 180 sessions in the selected range; refuse
   otherwise.

## When done

Run the dummy (latest seed-1 runs, real fees) on nq and es, contracts
1, 3, 10, DLL off and on, for 2010-2018 and 2019-2022. Commit, do not
push. Write journal/handoff/result.md with the results table, test names
and files changed.
