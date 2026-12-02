# Brief: Step 8 live system, built and tested WITHOUT TopstepX access

Written 2026-12-02 by Claude (chat). Read CLAUDE.md and Step 8 of
docs/BUILD_GUIDE.md first. Write the plan to journal/handoff/plan.md and
wait for approval.

We do not have TopstepX API access yet. Build everything except the real
API connection, behind a broker interface, and test it all against a
simulated broker that replays our historical data. When access arrives,
only one file (the real client) is left to write.

## Hard limits for this step

- No network calls anywhere: no TopstepX, no Discord, nothing. Tests must
  pass with the network off.
- No real orders are possible: the only broker that works is the fake one.
- Replay only uses development-period data (2010-2018). Never 2023+.

## Components (live/)

1. broker.py - abstract BrokerClient: account state (balance, realised
   and open P&L, Topstep floor if known), positions, working orders,
   place_bracket(side, contracts, stop_price, target_price,
   client_order_id), cancel(order_id), flatten_all(), and a bar/quote
   feed. Plain dataclasses for Order, Fill, Position, AccountState.

2. fake_broker.py - in-memory broker that replays processed 1-minute bars
   (a chosen date range, dev period only):
   - fills market orders at the next bar open + slippage, stops and
     targets exactly like the backtester. Reuse the backtester's fill
     logic (import it, do not copy it) so the two cannot drift apart.
   - charges fees from config/contracts.yaml.
   - tracks balance and the Topstep floor with the same rules as
     research/topstep_sim.py (reuse its functions where possible).
   - fault injection switches for tests: order rejected, stop not
     confirmed, feed stale (no bars for N minutes), duplicate fill
     report, position silently changed on the broker side, disconnect.

3. api_client.py - ProjectXClient(BrokerClient). Every method raises
   NotImplementedError("Needs TopstepX API access. Build from the
   official ProjectX API documentation, not from memory."). Reads
   credentials from .env only (names in .env.example). Do not guess
   endpoints.

4. risk_manager.py - the final say on every order. A pure function
   check(order_request, state, config) -> Approved | Rejected(reason).
   Rules from config/risk.yaml and config/topstep_50k.yaml:
   - refuse any order without a stop
   - refuse new entries once today's P&L (realised + open) <= -max_daily_loss
   - refuse new entries when (balance + open P&L) - floor < mll_buffer
   - refuse entries at or after flatten time; flatten at 15:00 CT
     (early-close sessions: close minus 5 min, from sessions data)
   - cap contracts per trade; in XFA mode also cap by the scaling plan
     from the previous end-of-day balance
   - max trades per day; stop after N consecutive losing trades
   - refuse if the last bar is older than max_data_age_seconds
   - refuse if the reconciler has flagged a mismatch
   - one position at a time per account
   Every rejection is logged with its reason.

5. executor.py - turns an approved request into a bracket order. Unique
   client_order_id per request so a retry can never duplicate. If the
   stop is not confirmed within stop_confirm_seconds, flatten at once and
   alert. Never sends an order the risk manager has not approved.

6. reconciler.py - on start-up and every reconcile_seconds, compare local
   positions and orders with the broker. Any mismatch: halt new entries,
   alert, and require a human restart.

7. kill switch - live/flatten_all.py CLI (cancel all orders, close all
   positions, stop the bot) plus a STOP file in the project root that the
   main loop checks every cycle.

8. alerts.py - Discord webhook from ALERT_WEBHOOK_URL in .env. If missing,
   or in tests, print to console and log instead. Never log secrets.
   Events: entry, exit, rejection, halt, error, end-of-day summary.

9. run_bot.py - main loop: bar closes -> the SAME strategy code as the
   backtester (strategies/, BarContext) -> risk manager -> executor.
   Modes:
   - replay (default): FakeBroker over a date range, as fast as possible.
   - dry-run: live data, no orders. Needs the real client, so for now it
     exits with a clear message.
   - live: refused unless config/live.yaml has live_enabled: true AND the
     CLI flag --i-understand-real-orders is given. live.yaml is created
     with live_enabled: false. Even then it needs the real client, so it
     cannot run yet.
   Every decision (trade and no-trade, with reasons) goes to
   journal/live/decisions_<date>.csv. Bot state survives a restart
   (reconcile first, never assume).

## config/risk.yaml values (approved by the user by sending this brief)

Starting values for a $50K Combine at micro size; to be revisited once a
strategy passes validation:

```yaml
max_daily_loss: 500            # half of Topstep's optional $1,000 DLL
mll_buffer: 600                # stop entries within $600 of the MLL floor
max_contracts: 10              # micros per trade (Combine cap is 50)
max_trades_per_day: 10
stop_trading_after_consecutive_losses: 3
flatten_time_ct: "15:00"
max_data_age_seconds: 120
stop_confirm_seconds: 5
reconcile_seconds: 30
```

## Tests (no network)

- Parity, the most important: replay the dummy seed 1 over 2018 on nq
  through run_bot + FakeBroker with risk limits relaxed to match the
  backtester. Trades must be identical to research/backtester.py on the
  same bars (times, prices, P&L). Then with the real risk.yaml limits,
  every difference must be explained by a logged rejection.
- One test per risk rule, using fault injection where needed.
- Executor: no duplicate on retry; unconfirmed stop -> flatten + alert.
- Reconciler: injected mismatch -> halt; needs restart.
- Kill switch: STOP file and flatten_all both leave no position and no
  working order.
- Restart mid-session: state rebuilt from the broker, no duplicate entry.
- Live mode refused without both the config flag and the CLI flag.
- ProjectXClient methods raise NotImplementedError.
- No test opens a network connection (patch socket to fail if it does).

## When done

Commit, do not push. Write journal/handoff/result.md: what was built,
parity result, test names, anything that still needs the real API, and
files changed.
