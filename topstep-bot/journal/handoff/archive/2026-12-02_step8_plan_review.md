# Review: Step 8 plan (journal/handoff/plan.md)

Reviewed 2026-12-02 by Claude (chat). Plan approved. Strong plan: parity by
construction (shared fill functions) is exactly right. Answers below, plus
one addition. The brief is now in
journal/handoff/archive/2026-12-02_step8_brief.md and still applies.

## Answers

1. Bracket in ticks from the fill: yes. Note in api_client.py that the real
   client converts ticks to prices or attaches the stop after the fill,
   whichever the official ProjectX API supports.
2. Backtester refactor into shared functions: yes, with the byte-identical
   regression check on the seed-1 dummy runs (nq and es).
3. Clock-driven cutoff with the backtester's gap rules in the fake broker:
   yes.
4. account_mode in config/live.yaml: yes.
5. Counters reset per CME session (17:00 CT to 16:00 CT, keyed by
   session_date, same as the data): yes.
6. Flatten at the daily loss limit: yes. When today's P&L (realised +
   open) <= -max_daily_loss, close the open position and refuse entries for
   the rest of the session. Log it as a forced exit.
7. Discord: stub now, no network code in this step: yes.
8. Live/dry-run refuse to start without a future early-close calendar:
   yes. Put a `calendar_file:` key (empty) in config/live.yaml with a
   comment.
9. Replay decisions to results/replay/: yes.
10. Restart warm-up with orders suppressed, restart test checks safety not
    identical trades: yes.

## Addition: flatten near the Topstep floor (approved by the user)

mll_buffer stops NEW entries within $600 of the floor, but an open trade
can still run into the floor and Topstep would liquidate and fail the
account. Add to config/risk.yaml:

```yaml
mll_flatten_distance: 300     # close any open position when
                              # (balance + open P&L) - floor < 300
```

Same treatment as the daily-loss flatten: close at once, refuse entries for
the rest of the session, log as a forced exit, alert. One test.

## Notes

- In replay, the daily-loss and floor-distance flattens are checked once per
  bar using that bar's worst price for the open position (conservative),
  and filled at the next bar open like other market exits. Document this;
  the real client will check on every price update.
- Parity test with the real risk.yaml: every difference from the
  backtester must map to a logged rejection OR a logged forced exit.

## When done

As in the brief. Commit, do not push. Write journal/handoff/result.md.
