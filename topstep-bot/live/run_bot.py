"""The bot: bar closes -> strategy -> risk manager -> executor (Step 8).

The strategy is the SAME code the backtester runs (strategies/, BarContext).
It only suggests trades; every entry passes risk_manager.check() and only an
Approved result reaches the executor.

Modes
  replay   (default) FakeBroker over development-period bars, as fast as it
           can. No network, no real orders.
  dry-run  live data, no orders. Needs the real client: exits with a message.
  live     refused unless config/live.yaml has live_enabled: true AND the CLI
           flag --i-understand-real-orders is given. Even then it needs the
           real client, so it cannot run yet.

    python -m live.run_bot --market nq --strategy example_dummy --seed 1 \
        --start 2018-01-01 --end 2018-12-31 [--relaxed]
"""
from __future__ import annotations

import argparse
import ast
import csv
import dataclasses
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from live import risk_manager as rm  # noqa: E402
from live.alerts import Alerts  # noqa: E402
from live.broker import Bar, BrokerClient  # noqa: E402
from live.executor import Executor, ExecutorError  # noqa: E402
from live.fake_broker import FakeBroker, Faults, SessionInfo  # noqa: E402
from live.flatten_all import STOP_FILE, flatten_everything  # noqa: E402
from live.reconciler import LocalBook, Reconciler  # noqa: E402
from live.state import DayState  # noqa: E402
from research import backtester as bt  # noqa: E402
from research import topstep_sim as ts  # noqa: E402
from strategies.base import BarContext, Strategy  # noqa: E402

DECISION_FIELDS = ["ts_utc", "session_date", "bar_ts_min", "kind", "side",
                   "contracts", "stop_ticks", "target_ticks", "price", "rule",
                   "reason", "order_id"]
JOURNAL_LIVE = ROOT / "journal" / "live"
REPLAY_OUT = ROOT / "results" / "replay"


def load_live_config(path: Path | None = None) -> dict:
    with open(path or ROOT / "config" / "live.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


class DecisionLog:
    """Every decision, trade and no-trade, with its reason. Idle bars (no
    signal) are logged only when log_idle is on (live); replay counts them."""

    def __init__(self, path: Path | None, log_idle: bool = False):
        self.path = Path(path) if path else None
        self.log_idle = log_idle
        self.rows: list = []
        self.idle_bars = 0
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, kind: str, bar_ts_min: int, session_date, **fields) -> None:
        if kind == "idle":
            self.idle_bars += 1
            if not self.log_idle:
                return
        ts_ = datetime.fromtimestamp((bar_ts_min + 1) * 60, timezone.utc).isoformat()
        self.rows.append({"ts_utc": ts_, "session_date": str(session_date)[:10],
                          "bar_ts_min": bar_ts_min, "kind": kind, **fields})

    def flush(self) -> None:
        if not self.path:
            return
        new = not self.path.exists() or self.path.stat().st_size == 0
        with open(self.path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=DECISION_FIELDS)
            if new:
                w.writeheader()
            for r in self.rows:
                w.writerow({k: r.get(k, "") for k in DECISION_FIELDS})
        self.rows = []


class Bot:
    def __init__(self, broker: BrokerClient, strategy: Strategy,
                 risk_cfg: rm.RiskConfig, rules: ts.Rules, alerts: Alerts,
                 decisions: DecisionLog, *, strategy_id: str,
                 account_mode: str = "combine", account: str = "acct",
                 stop_file: Path | None = STOP_FILE, tick_size: float = 0.25):
        self.broker, self.strategy = broker, strategy
        self.cfg, self.rules = risk_cfg, rules
        self.alerts, self.decisions = alerts, decisions
        self.strategy_id, self.account_mode = strategy_id, account_mode
        self.stop_file = Path(stop_file) if stop_file else None
        self.executor = Executor(broker, alerts, risk_cfg.stop_confirm_seconds,
                                 strategy_id, account)
        self.day = DayState()
        self.ctx = BarContext(broker.bar_arrays(), tick_size)
        self.halted = False       # reconciler mismatch: needs a human restart
        self.stopped = False      # STOP file / kill switch
        self.book = LocalBook()
        self.recon = Reconciler(broker, self.book, alerts, risk_cfg.reconcile_seconds)
        self.entry_price = 0.0
        self.session_date = None

    # ---------------------------------------------------------------- start

    def start(self) -> None:
        """Reconcile first, never assume: the local view is rebuilt from the
        broker (position, working orders, fills)."""
        self.book = LocalBook.from_broker(self.broker)
        self.recon = Reconciler(self.broker, self.book, self.alerts,
                                self.cfg.reconcile_seconds)
        pos = self.broker.positions()
        self.entry_price = pos[0].entry_price if pos else 0.0
        self._set_ctx_position()

    def _set_ctx_position(self) -> None:
        pos = self.book.position
        self.ctx.pos_side = pos[0] if pos else 0
        self.ctx.pos_contracts = pos[1] if pos else 0
        self.ctx.pos_entry = self.entry_price if pos else 0.0

    # ---------------------------------------------------------------- session

    def on_session_start(self, info: SessionInfo) -> None:
        self.session_date = info.date
        self.day.new_session(info.date)
        self.strategy.on_session_start(info.date)
        self.ctx.session_date = info.date
        self.ctx.cutoff_ct_minute = info.cutoff_ct_minute
        self._set_ctx_position()

    def resume_session(self, info: SessionInfo, bars_done: int) -> None:
        """Restart in the middle of a session: counters come from the
        broker's fills, and the strategy is warmed up on the session's earlier
        bars with its orders suppressed."""
        self.session_date = info.date
        self.day.rebuild(self.book.fills, info.date)
        self.strategy.on_session_start(info.date)
        self.ctx.session_date = info.date
        self.ctx.cutoff_ct_minute = info.cutoff_ct_minute
        self._set_ctx_position()
        prep = getattr(self.broker, "prep", None)
        for j in range(info.first_bar, info.first_bar + bars_done):
            self.ctx.n = j + 1
            self.ctx.ct_minute = int(prep.ct_min[j])
            self.ctx.ts_min = int(prep.ts_min[j])
            self.strategy.on_bar(self.ctx)          # signal ignored

    def on_session_end(self, info: SessionInfo) -> None:
        self._sync()
        acct = self.broker.account()
        msg = (f"{str(info.date)[:10]}: trades {self.day.trades}, realised "
               f"{acct.realised_today:+.2f}, balance {acct.balance:.2f}, floor "
               f"{acct.floor}")
        self.alerts.send("summary", msg)
        self.decisions.log("summary", self._last_min(), info.date, reason=msg)
        self.decisions.flush()

    def _last_min(self) -> int:
        b = self.broker.last_bar()
        return b.ts_min if b else 0

    # ---------------------------------------------------------------- bar loop

    def pre_open(self, info: SessionInfo, bar_open_min: int) -> None:
        """Clock-driven checks before a bar's orders fill: STOP file, cutoff."""
        if self.stop_file is not None and self.stop_file.exists():
            flatten_everything(self.broker, self.alerts, "stop_file")
            self.stopped = True
            self.decisions.log("halt", bar_open_min - 1, info.date, rule="STOP_FILE",
                               reason="STOP file found: flattened and stopped")
            self._sync()
            return
        if self.book.position and bar_open_min >= info.cutoff_min:
            self.broker.flatten_all("cutoff")
            self._sync()

    def _sync(self) -> list:
        """Apply new broker events to the local book and the day counters."""
        new = self.book.apply(self.broker.events(self.book.last_seq))
        for f in new:
            self.day.on_fill(f)
            if f.is_entry:
                self.entry_price = f.price
                self.alerts.send("entry", f"{self.strategy_id} {f.side:+d}x{f.contracts} @ {f.price}")
            else:
                self.alerts.send("exit", f"{f.reason} @ {f.price} gross {f.gross_pnl:+.2f}")
            self.decisions.log("entry_fill" if f.is_entry else "exit_fill", f.ts_min,
                               f.session_date, side=f.side, contracts=f.contracts,
                               price=f.price, reason=f.reason, order_id=f.order_id)
        self._set_ctx_position()
        return new

    def _risk_state(self, info: SessionInfo, use_worst: bool = False) -> rm.RiskState:
        acct = self.broker.account()
        bar = self.broker.last_bar()
        open_pnl = acct.open_pnl
        if use_worst and acct.open_pnl_worst is not None:
            open_pnl = min(open_pnl, acct.open_pnl_worst)     # conservative
        cap = None
        if self.account_mode == "xfa":
            cap = ts.lots_allowed(acct.prev_eod_balance, self.rules) * 10
        pos = self.book.position
        return rm.RiskState(
            now=self.broker.now(),
            last_bar_end=bar.end_seconds if bar else None,
            flatten_at=info.cutoff_min * 60.0,
            balance=acct.balance, floor=acct.floor, open_pnl=open_pnl,
            realised_today=acct.realised_today,
            open_contracts=pos[1] if pos else 0,
            pending_entry=any(k == "entry" for k in self.book.working.values()),
            trades_today=self.day.trades,
            consecutive_losses=self.day.consecutive_losses,
            halted=self.halted or self.recon.halted,
            locked=self.day.locked, account_mode=self.account_mode,
            scaling_cap=cap)

    def on_bar_close(self, bar: Bar, info: SessionInfo) -> None:
        # 1. what happened at the broker during this bar
        new = self._sync()
        # (an entry that was already stopped out inside its own bar has no
        # position left to protect)
        if any(f.is_entry for f in new) and self.book.position:
            if not self.executor.verify_stop():
                self._sync()
                self.day.locked = "stop not confirmed"
        # 2. reconcile
        if self.recon.due(self.broker.now()):
            probs = self.recon.reconcile(self.broker.now())
            if probs:
                self.halted = True
                self.decisions.log("halt", bar.ts_min, bar.session_date,
                                   rule="RECONCILER", reason="; ".join(probs))
                return
        # 3. forced exit of an open position (daily loss, floor distance)
        if self.book.position and not any(k == "exit" for k in self.book.working.values()):
            why = rm.forced_exit_reason(self._risk_state(info, use_worst=True), self.cfg)
            if why:
                self._forced_exit(bar, why)
        # 4. the strategy decides (same call as the backtester)
        ctx = self.ctx
        ctx.n = bar.index + 1
        ctx.ct_minute = bar.ct_minute
        ctx.ts_min = bar.ts_min
        sig = self.strategy.on_bar(ctx)
        if sig is None:
            self.decisions.log("idle", bar.ts_min, bar.session_date)
            return
        self._handle_signal(sig, bar, info)

    def _forced_exit(self, bar: Bar, why: str) -> None:
        self.day.locked = why
        req = rm.OrderRequest("exit", -self.book.position[0], self.book.position[1],
                              reason="forced", strategy_id=self.strategy_id,
                              bar_ts_min=bar.ts_min)
        self.decisions.log("forced_exit", bar.ts_min, bar.session_date, rule="FORCED_EXIT",
                           reason=why)
        self.alerts.send("forced_exit", why)
        self._send(rm.check(req, self._risk_state_stub(), self.cfg), bar)

    def _risk_state_stub(self) -> rm.RiskState:      # exits are always approved
        return rm.RiskState(0, None, None, 0, None, 0, 0, 0, False, 0, 0)

    def _handle_signal(self, sig, bar: Bar, info: SessionInfo) -> None:
        d = dict(side=sig.side, contracts=sig.contracts,
                 stop_ticks=sig.stop_ticks, target_ticks=sig.target_ticks)
        if sig.side == "flat":
            pos = self.book.position
            if not pos or any(k == "exit" for k in self.book.working.values()):
                self.decisions.log("signal_ignored", bar.ts_min, bar.session_date,
                                   reason="flat signal without a position to close", **d)
                return
            req = rm.OrderRequest("exit", -pos[0], pos[1], reason="signal",
                                  strategy_id=self.strategy_id, bar_ts_min=bar.ts_min)
        elif sig.side in ("buy", "sell") and sig.order_type != "market":
            # never send a resting-limit signal as a market order
            self.decisions.log("rejection", bar.ts_min, bar.session_date, rule="BAD_SIGNAL",
                               reason=f"unsupported order_type {sig.order_type!r}", **d)
            return
        elif sig.side in ("buy", "sell"):
            req = rm.OrderRequest("entry", 1 if sig.side == "buy" else -1,
                                  int(sig.contracts), sig.stop_ticks,
                                  sig.target_ticks, strategy_id=self.strategy_id,
                                  bar_ts_min=bar.ts_min)
        else:
            self.decisions.log("rejection", bar.ts_min, bar.session_date,
                               rule="BAD_SIGNAL", reason=f"unknown side {sig.side!r}", **d)
            return
        res = rm.check(req, self._risk_state(info), self.cfg)
        if isinstance(res, rm.Rejected):
            self.alerts.send("rejection", f"{res.rule}: {res.reason}")
            self.decisions.log("rejection", bar.ts_min, bar.session_date, rule=res.rule,
                               reason=res.reason, **d)
            return
        self.decisions.log("signal", bar.ts_min, bar.session_date, reason="approved", **d)
        self._send(res, bar)

    def _send(self, approved, bar: Bar) -> None:
        try:
            order = self.executor.submit(approved)
        except ExecutorError as exc:
            self.alerts.send("error", str(exc))
            self.decisions.log("error", bar.ts_min, bar.session_date, reason=str(exc))
            return
        self._sync()
        self.decisions.log("order", bar.ts_min, bar.session_date, order_id=order.order_id,
                           side=approved.request.side,
                           contracts=approved.request.contracts,
                           reason=approved.request.kind)


# ---------------------------------------------------------------- replay

def run_replay(broker: FakeBroker, bot: Bot, first: int = 0,
               last: int | None = None) -> dict:
    """Drive the bot through the replayed sessions. Returns a status dict."""
    bot.start()
    last = broker.n_sessions if last is None else last
    status = "finished"
    for s in range(first, last):
        info = broker.start_session(s)
        bot.on_session_start(info)
        for k in range(info.n_bars):
            broker.begin_bar(k)
            bot.pre_open(info, broker._tm[k])
            if bot.stopped:
                status = "stopped"
                break
            broker.fill_open_orders()
            broker.process_bar()
            bar = broker.end_bar()
            bot.on_bar_close(bar, info)
            if bot.halted:
                status = "halted"
                break
        if status != "finished":
            break
        broker.end_session()
        bot.on_session_end(info)
    bot.decisions.flush()
    return {"status": status, "sessions": last - first}


def build_replay(bars, sessions, strategy: Strategy, spec: bt.ContractSpec,
                 eng: bt.EngineConfig, risk_cfg: rm.RiskConfig, *,
                 out_dir: Path | None = None, strategy_id: str | None = None,
                 mode: str = "combine", faults: Faults | None = None,
                 rules: ts.Rules | None = None, stop_file: Path | None = None,
                 log_idle: bool = False, quiet: bool = True,
                 halt_on_liquidation: bool = True):
    """FakeBroker + Bot over prepared bars. The engine's flatten time is the
    risk config's, so the bot and the broker agree on the cutoff."""
    eng = dataclasses.replace(eng, flat_time_ct=risk_cfg.flatten_time_ct)
    prep = bt.prepare(bars, sessions, eng)
    rules = rules or ts.load_rules()
    broker = FakeBroker(prep, spec, eng, rules, mode, faults, halt_on_liquidation)
    out = Path(out_dir) if out_dir else None
    alerts = Alerts(out / "alerts.log" if out else None, quiet=quiet)
    decisions = DecisionLog(out / "decisions.csv" if out else None, log_idle)
    sid = strategy_id or f"{strategy.name}-{strategy.version}"
    bot = Bot(broker, strategy, risk_cfg, rules, alerts, decisions,
              strategy_id=sid, account_mode=mode, stop_file=stop_file,
              tick_size=spec.tick_size)
    return broker, bot


# ---------------------------------------------------------------- cli

def refuse_live(live_cfg: dict, flag: bool) -> str | None:
    """None if live mode may proceed, else the reason it is refused."""
    if not live_cfg.get("live_enabled", False):
        return "config/live.yaml has live_enabled: false"
    if not flag:
        return "the flag --i-understand-real-orders was not given"
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--mode", choices=["replay", "dry-run", "live"], default="replay")
    ap.add_argument("--i-understand-real-orders", action="store_true")
    ap.add_argument("--market", choices=["es", "nq"])
    ap.add_argument("--strategy", default="example_dummy")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--param", action="append", default=[])
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--relaxed", action="store_true",
                    help="switch every risk limit off (parity checks)")
    ap.add_argument("--risk-config")
    ap.add_argument("--out")
    a = ap.parse_args(argv)

    live_cfg = load_live_config()
    if a.mode == "live":
        why = refuse_live(live_cfg, a.i_understand_real_orders)
        if why:
            print(f"live mode refused: {why}.")
            return 3
        print("live mode: needs the real TopstepX client (live/api_client.py), "
              "which is not built yet. Nothing was sent.")
        return 2
    if a.mode == "dry-run":
        print("dry-run needs live data from TopstepX (live/api_client.py), which "
              "is not built yet. Use --mode replay. Nothing was sent.")
        return 2

    if not (a.market and a.start and a.end):
        ap.error("replay needs --market, --start and --end")
    risk_cfg = rm.load_risk_config(Path(a.risk_config) if a.risk_config else None)
    if a.relaxed:
        risk_cfg = rm.relaxed(risk_cfg)
    eng = bt.default_engine_config()
    spec = bt.load_contract(bt.load_yaml("contracts.yaml")["default_contract"][a.market])
    params = {k: ast.literal_eval(v) for k, v in (p.split("=", 1) for p in a.param)}
    strategy = bt.load_strategy(a.strategy, a.seed, params)
    bars, sessions = bt.load_market(a.market, a.start, a.end, eng.holdout_start)
    run_id = (f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}_{strategy.name}_"
              f"{a.market}{'_relaxed' if a.relaxed else ''}")
    out = Path(a.out) if a.out else REPLAY_OUT / run_id
    broker, bot = build_replay(bars, sessions, strategy, spec, eng, risk_cfg,
                               out_dir=out, mode=live_cfg["account_mode"],
                               stop_file=None)
    t0 = time.perf_counter()
    status = run_replay(broker, bot)
    trips = broker.round_trips()
    trips.to_csv(out / "trades.csv", index=False)
    summary = {"run_id": run_id, **status, "trades": len(trips),
               "net_pnl": float(trips["net_pnl"].sum()) if len(trips) else 0.0,
               "balance": broker.balance, "floor": broker.floor,
               "rejections": bot.alerts.count("rejection"),
               "forced_exits": bot.alerts.count("forced_exit"),
               "runtime_s": round(time.perf_counter() - t0, 1)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary))
    print(f"files: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
