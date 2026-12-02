# Plan: Step 8 live system without TopstepX access

Written 2026-12-02 by Claude Code for journal/handoff/review.md (Step 8 brief).
No code written yet.

## The one hard part: parity by construction

The backtester's fill rules sit inline in `run_prepared`'s loop. The brief
says the fake broker must import them, not copy them. So the first change is
a refactor of research/backtester.py, then the regression check from Step 7
again (dummy seed 1, nq and es, 2010-2022: trades.csv and daily.csv
byte-identical to the journal runs).

Pure functions extracted into research/backtester.py (the engine loop then
calls them):

| function | rule |
|---|---|
| `entry_fill(open, side, slip)` | market entry at the bar open, slippage against you |
| `bracket_prices(fill, side, stop_ticks, target_ticks, tick)` | stop, target and target trigger (1 tick through) from the FILL price |
| `bar_exit(pos, o, h, l, slip)` | stop first, gap-through stop at the open, target only when traded through, no slippage on targets |
| `market_exit(open, side, slip)` | flat-signal exit at the next open |
| `cutoff_exit(t, cutoff, open, prev_close, side, slip, max_gap)` | forced flat at the open of the first bar at/after the cutoff, or the previous close after a gap > 15 min |
| `entry_allowed(t, prev_t, cutoff, max_gap)` | entry cancelled at/after the cutoff or across a gap > 15 min |
| `worst_point(...)` | min_intraday_pnl bookkeeping (stop fill used when stopped) |
| `update_adjusted(prep, a, e, basis)` | point-in-time back-adjustment per session |

research/topstep_sim.py gets one small helper `combine_floor(...)` / `xfa_floor(...)`
used by both its simulators and the fake broker.

## Files

| File | Content |
|---|---|
| `live/broker.py` | `BrokerClient` ABC + dataclasses `Order`, `Fill`, `Position`, `AccountState`, `Bar` |
| `live/fake_broker.py` | `FakeBroker`: replays prepared bars (dev period only), uses the backtester functions above, fees from contracts.yaml, balance + floor via topstep_sim helpers, fault injection |
| `live/api_client.py` | `ProjectXClient(BrokerClient)`: every method raises `NotImplementedError("Needs TopstepX API access. Build from the official ProjectX API documentation, not from memory.")`; reads credential NAMES only from `.env` (python-dotenv), never logs them |
| `live/risk_manager.py` | pure `check(request, state, cfg) -> Approved | Rejected(reason)` |
| `live/executor.py` | approved request -> bracket; deterministic client_order_id; stop-confirm watchdog |
| `live/reconciler.py` | local vs broker positions/orders; mismatch -> halt flag + alert |
| `live/alerts.py` | console + log always; Discord only if enabled (see Q7) |
| `live/flatten_all.py` | kill-switch CLI; same `flatten_everything(broker)` the loop uses |
| `live/run_bot.py` | main loop, modes replay / dry-run / live, decisions journal, STOP file |
| `live/state.py` | rebuild day counters from the broker after a restart |
| `config/risk.yaml` | the values in the brief, exactly |
| `config/live.yaml` | `live_enabled: false`, `account_mode: combine`, alerts settings |
| `.env.example` | add `PROJECTX_ACCOUNT_ID=` (names only) |
| `tests/conftest.py` | autouse fixture: `socket.socket.connect` raises, so any network call fails a test |
| `tests/test_live_*.py` | tests below |

## Broker interface

`place_bracket(side, contracts, stop_ticks, target_ticks, client_order_id)`
(see Q1: ticks from the fill, not prices), `close_position(client_order_id)`,
`cancel(order_id)`, `flatten_all()`, `account()`, `positions()`,
`working_orders()`, `fills(since)`, `last_bar()`, `now()`.

## Event order per bar (replay), identical to the engine

1. Clock reaches the bar's open time -> bot checks the cutoff (clock-driven,
   not bar-close-driven, see Q3): at/after the cutoff it calls
   `flatten_all()`; the fake broker fills it with `cutoff_exit`.
2. Broker fills working market orders at the open (`entry_allowed`,
   `entry_fill`, `market_exit`).
3. Broker checks brackets inside the bar (`bar_exit`).
4. Bar close -> strategy `on_bar(ctx)` (same `BarContext`, same PIT adjusted
   arrays) -> risk manager -> executor -> broker.

Excluded sessions are skipped in replay, as in the backtester.

## Risk manager rules (one test each)

no stop; daily P&L (realised + open) <= -500; (balance + open) - floor < 600;
at/after flatten time (15:00 CT, early close - 5 min from sessions data);
contracts > 10, and in XFA mode > scaling-plan lots x 10 from the previous
EOD balance; trades per day >= 10; 3 consecutive losses; last bar older than
120 s; reconciler mismatch flagged; already in a position. Every rejection
is logged and written to the decisions file.

## Executor

`client_order_id = <strategy_id>-<account>-<bar_utc>-<n>` (deterministic, so
a retry of the same decision reuses it; the fake broker refuses a second
order with the same id and returns the first). After an entry fill, if the
broker has not confirmed the stop within 5 s (replay clock), flatten at once
and alert. Only accepts `Approved` objects (type-checked).

## Reconciler

At start-up and every 30 s: compare local view (positions, working orders)
with the broker. Mismatch -> halt flag set, entries refused, alert, loop
stops; a human must restart (the new start reconciles again).

## Run modes

- `replay` (default): FakeBroker over a dev-period date range (refuses any
  date outside 2010-06-07..2018-12-31), fast.
- `dry-run`: needs real data -> exits with a clear "needs TopstepX API" message.
- `live`: refused unless `config/live.yaml` has `live_enabled: true` AND
  `--i-understand-real-orders` is passed; even then exits (no real client).

Decisions: `journal/live/decisions_<date>.csv`, one row per bar close
(signal or none, risk result and reason, order ids). Replay writes to
`results/replay/<run_id>/` instead, so replays never mix with real decisions
(see Q9).

## Restart

On start: reconcile first; take position, working orders and today's fills
from the broker; rebuild trades-today, today's P&L and consecutive losses
from those fills; re-create the strategy and warm it on the session's
earlier bars with orders suppressed (see Q10). Never assume flat.

## Tests (all with sockets blocked)

- parity: dummy seed 1, nq, 2018: `run_bot` replay with relaxed limits ==
  backtester trades (times, prices, fees, P&L), row for row; then with the
  real risk.yaml, every missing/extra trade maps to a logged rejection
- one test per risk rule (fault injection where needed: stale feed,
  rejected order, mismatch)
- executor: retry -> no duplicate; unconfirmed stop -> flatten + alert;
  unapproved request refused
- reconciler: silent broker-side position change -> halt; restart needed
- kill switch: STOP file and flatten_all -> no position, no working order
- restart mid-session with a position: state rebuilt, no duplicate entry,
  bracket still there
- duplicate fill report from the broker counted once
- live mode refused without both flags; dry-run exits cleanly
- ProjectXClient methods raise NotImplementedError
- fake broker refuses dates outside the dev period and any 2023+ date
- regression: refactored backtester identical on the seed-1 dummy runs

## Questions

1. **Bracket in ticks, not prices.** The brief says
   `place_bracket(side, contracts, stop_price, target_price, ...)`. The fill
   price is not known when the order is sent, and the backtester (and the
   strategy's `Signal`) define stop/target as ticks from the FILL. Prices
   would break parity. I propose ticks; the real client converts if the API
   needs prices (or places the stop right after the fill, which the
   stop-confirm watchdog covers). OK?
2. **Refactor the backtester** into the shared functions above (regression
   check must be byte-identical again). OK?
3. **Clock-driven cutoff.** The bot flattens when the clock reaches 15:00
   CT, not at a bar close. In replay this fills at the first bar opening
   at/after 15:00, exactly like the backtester. The fake broker also applies
   the backtester's two gap rules (entry cancelled across a > 15 min gap;
   cutoff flatten at the previous close after a long gap) for parity. OK?
4. **account_mode** (`combine` / `xfa`, for the scaling-plan cap) goes in
   config/live.yaml, not risk.yaml, so risk.yaml stays exactly as approved. OK?
5. **Counters reset per session**: trades per day, consecutive losses and
   daily P&L reset at each new trading session. OK?
6. **Daily loss limit**: the brief says refuse new entries. Should the bot
   also flatten an open position when today's P&L (realised + open) reaches
   -500? I recommend yes; without it the limit can be exceeded by a lot.
7. **Discord**: write the webhook sender now but keep it off
   (`alerts.discord_enabled: false` in live.yaml) and never reachable in
   replay or tests; or leave a stub until live testing? I recommend the
   stub now (no network code at all in this step).
8. **Early closes in live**: sessions data covers history only. Live needs
   a calendar of future early closes (CME holidays). Out of scope now;
   live/dry-run will refuse to start without one. Replay uses sessions data.
9. **Replay decisions** go to results/replay/ (gitignored), not
   journal/live/, so only real sessions are journaled. OK?
10. **Restart warm-up**: strategies are rebuilt by replaying the session's
    earlier bars with orders suppressed. Strategies must tolerate this
    (the dummy's random draws will differ from an uninterrupted run, so
    the restart test checks safety, not identical trades). OK?
