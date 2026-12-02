"""In-memory broker that replays historical 1-minute bars (Step 8).

No network and no real orders: this is the only broker that works today. It
replays prepared bars of the DEVELOPMENT period only (2010-06-07..2018-12-31,
config/validation.yaml). Anything later is refused.

Fills follow the backtester exactly because they ARE the backtester's rules:
the pure functions in research/backtester.py (entry_fill, bracket_prices,
bar_exit, cutoff_exit, entry_allowed, market_exit, round_trip,
update_adjusted) are imported, not copied. Fees come from config/contracts.yaml
and the Topstep floor from research/topstep_sim.py.

Driver API (replay only; a real client is event-driven instead). Per session:
    info = broker.start_session(s)
    for k in range(info.n_bars):
        broker.begin_bar(k)        # clock = bar open
        ...bot flattens at the cutoff here (broker.flatten_all("cutoff"))...
        broker.fill_open_orders()  # market orders sent at the last bar close
        broker.process_bar()       # stops and targets inside the bar
        bar = broker.end_bar()     # clock = bar close; bar published
        ...bot decides at the bar close...
    broker.end_session()
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from live.broker import (AccountState, Bar, BrokerClient, BrokerDisconnected,
                         Event, Fill, Order, OrderRejected, Position)
from research import backtester as bt
from research import topstep_sim as ts


class ReplayRangeError(RuntimeError):
    """Replay data outside the development period."""


@dataclass
class Faults:
    """Fault-injection switches for tests."""
    reject_orders: bool = False            # new orders are rejected
    stop_not_confirmed: bool = False       # entries get no working stop
    stale_feed_minutes: int = 0            # clock runs ahead of the last bar
    duplicate_fill_reports: bool = False   # every fill is reported twice
    disconnected: bool = False             # every call raises
    drop_ack_once: bool = False            # next order is accepted, but the
                                           # caller gets a disconnect error


@dataclass
class SessionInfo:
    index: int
    date: object
    cutoff_min: int           # forced-flat time, UTC epoch minutes
    n_bars: int
    first_bar: int            # index of the session's first bar in the arrays
    cutoff_ct_minute: Optional[int] = None   # cutoff as Chicago minute of day


class _Pos:
    __slots__ = ("side", "qty", "entry", "stop", "target", "trigger",
                 "stop_ticks", "entry_min", "client_id", "stop_ok")


def dev_period() -> tuple:
    p = bt.load_yaml("validation.yaml")["periods"]["development"]
    return pd.Timestamp(p["start"]), pd.Timestamp(p["end"])


class FakeBroker(BrokerClient):
    def __init__(self, prep: bt.Prepared, spec: bt.ContractSpec,
                 eng: bt.EngineConfig, rules: ts.Rules | None = None,
                 mode: str = "combine", faults: Faults | None = None,
                 halt_on_liquidation: bool = True):
        first, last = prep.dates[0], prep.dates[-1]
        if last >= pd.Timestamp(eng.holdout_start):
            raise bt.HoldoutError(f"replay reaches {last.date()}: holdout refused")
        d0, d1 = dev_period()
        if first < d0 or last > d1:
            raise ReplayRangeError(
                f"replay {first.date()}..{last.date()} is outside the "
                f"development period {d0.date()}..{d1.date()}")
        if mode not in ("combine", "xfa"):
            raise ValueError(f"mode must be combine or xfa, got {mode!r}")
        self.prep, self.spec, self.eng = prep, spec, eng
        self.rules = rules or ts.load_rules()
        self.mode = mode
        self.faults = faults or Faults()
        self.slip = eng.slippage_ticks * spec.tick_size
        self.max_gap = eng.max_fill_gap_min
        if mode == "combine":
            self.balance = self.rules.start_balance
            self.floor = self.balance - self.rules.mll
        else:
            self.balance = self.rules.x_start
            self.floor = self.balance - self.rules.x_mll
        self.peak = self.balance
        self.prev_eod = self.balance
        self.liquidated = False
        # A real Topstep account that touches its floor is closed and takes no
        # more orders. Parity runs over many years switch this off so the
        # dummy keeps trading as it does in the backtester.
        self.halt_on_liquidation = halt_on_liquidation
        self.realised_today = 0.0
        self.pos: Optional[_Pos] = None
        self.pending: Optional[Order] = None
        self._by_client: dict = {}
        self._events: list = []
        self._fills: list = []
        self._fill_seq = 0
        self._order_seq = 0
        self._clock = 0.0
        self._last_bar: Optional[Bar] = None
        self._open_worst: Optional[float] = None
        self._basis = None
        self.s = -1
        self.k = -1
        self.phase = "idle"
        self.sdate = None

    # ------------------------------------------------------------ replay driver

    @property
    def n_sessions(self) -> int:
        return len(self.prep.starts)

    def start_session(self, s: int) -> SessionInfo:
        if self.pos is not None:
            raise RuntimeError("position carried across a session boundary")
        prep = self.prep
        a, e = prep.starts[s], prep.ends[s]
        self._basis = bt.update_adjusted(prep, a, e, self._basis)
        A = prep.arrays
        self.s, self.a, self.e, self.k = s, a, e, -1
        self._o = A["open"][a:e].tolist()
        self._h = A["high"][a:e].tolist()
        self._l = A["low"][a:e].tolist()
        self._c = A["close"][a:e].tolist()
        self._v = A["volume"][a:e].tolist()
        self._tm = prep.ts_min[a:e].tolist()
        self._ct = prep.ct_min[a:e].tolist()
        self.cutoff = prep.cutoffs[s]
        self.sdate = prep.dates[s]
        self.realised_today = 0.0
        self.pending = None
        self.phase = "idle"
        self._clock = self._tm[0] * 60.0
        return SessionInfo(s, self.sdate, self.cutoff, e - a, a,
                           prep.cutoff_ct[s])

    def begin_bar(self, k: int) -> None:
        self.k = k
        self.phase = "open"
        self._clock = self._tm[k] * 60.0

    def fill_open_orders(self) -> None:
        """Execute the market order sent at the previous bar close."""
        o, self.pending = self.pending, None
        if o is None:
            return
        k, t, op = self.k, self._tm[self.k], self._o[self.k]
        if o.kind == "entry":
            if (self.pos is None
                    and not (self.liquidated and self.halt_on_liquidation)
                    and bt.entry_allowed(t, self._tm[k - 1], self.cutoff, self.max_gap)):
                self._open(o, op, t)
            else:
                self._status(o, "cancelled")
        elif self.pos is not None:
            px = bt.market_exit(op, self.pos.side, self.slip)
            self._close(px, o.reason or "signal", k, o)
        else:
            self._status(o, "cancelled")

    def process_bar(self) -> None:
        """Stops and targets inside this bar, exactly like the backtester."""
        self._open_worst = None
        p = self.pos
        if p is None:
            return
        k = self.k
        op, hi, lo = self._o[k], self._h[k], self._l[k]
        if p.stop_ok:
            px, why, worst = bt.bar_exit(p.side, p.stop, p.target, p.trigger,
                                         op, hi, lo, self.slip)
        else:       # no stop at the broker: only the target can fill
            px = why = None
            worst = lo if p.side > 0 else hi
            if p.trigger is not None and (hi >= p.trigger if p.side > 0 else lo <= p.trigger):
                px, why = p.target, "target"
        worst_pnl = (worst - p.entry) * p.side * p.qty * self.spec.point_value
        if self.balance + worst_pnl <= self.floor:
            self.liquidated = True               # Topstep would fail the account
        if px is not None:
            self._close(px, why, k, None)
        else:
            self._open_worst = worst_pnl

    def end_bar(self) -> Bar:
        k = self.k
        self.phase = "closed"
        self._clock = (self._tm[k] + 1) * 60.0
        self._last_bar = Bar(self.a + k, self._tm[k], self._ct[k], self._o[k],
                             self._h[k], self._l[k], self._c[k], self._v[k],
                             self.sdate)
        return self._last_bar

    def end_session(self) -> None:
        """Close anything left at the last close (as the backtester does), then
        roll the end-of-day balance and floor."""
        m = self.e - self.a
        if self.pending is not None:
            self._status(self.pending, "cancelled")
            self.pending = None
        if self.pos is not None:
            px = bt.market_exit(self._c[m - 1], self.pos.side, self.slip)
            self._close(px, "cutoff_lastclose", m - 1, None)
        upd = (ts.combine_floor_after_eod if self.mode == "combine"
               else ts.xfa_floor_after_eod)
        self.floor, self.peak = upd(self.floor, self.peak, self.balance, self.rules)
        self.prev_eod = self.balance
        self.phase = "idle"

    # ------------------------------------------------------------ internals

    def _new_id(self) -> str:
        self._order_seq += 1
        return f"F{self._order_seq}"

    def _emit(self, fill: Fill | None = None, order: Order | None = None) -> None:
        self._events.append((fill, order))
        if fill is not None and self.faults.duplicate_fill_reports:
            self._events.append((fill, None))

    def _status(self, order: Order, status: str) -> None:
        order.status = status
        self._emit(order=Order(**{**order.__dict__}))

    def _open(self, o: Order, op: float, t: int) -> None:
        px = bt.entry_fill(op, o.side, self.slip)
        p = _Pos()
        p.side, p.qty, p.entry = o.side, o.contracts, px
        p.stop, p.target, p.trigger = bt.bracket_prices(
            px, o.side, o.stop_ticks, o.target_ticks, self.spec.tick_size)
        p.stop_ticks, p.entry_min, p.client_id = o.stop_ticks, t, o.client_order_id
        p.stop_ok = not self.faults.stop_not_confirmed
        self.pos = p
        fee = self.spec.fee_per_side * o.contracts
        self.balance -= fee
        self.realised_today -= fee
        self._fill_seq += 1
        fill = Fill(self._fill_seq, o.order_id, o.client_order_id, t, self.sdate,
                    o.side, o.contracts, px, fee, "entry", True)
        self._fills.append(fill)
        self._status(o, "filled")
        self._emit(fill=fill)

    def _close(self, px: float, reason: str, kk: int, order: Order | None) -> None:
        p = self.pos
        gross, _, _ = bt.round_trip(p.entry, px, p.side, p.qty,
                                    self.spec.point_value, self.spec.fee_per_side)
        fee = self.spec.fee_per_side * p.qty
        self.balance += gross - fee
        self.realised_today += gross - fee
        self._fill_seq += 1
        oid = order.order_id if order else self._new_id()
        cid = order.client_order_id if order else p.client_id + "-exit"
        fill = Fill(self._fill_seq, oid, cid, self._tm[kk], self.sdate, -p.side,
                    p.qty, px, fee, reason, False, gross)
        self._fills.append(fill)
        self.pos = None
        if order is not None:
            self._status(order, "filled")
        self._emit(fill=fill)

    def _check(self) -> None:
        if self.faults.disconnected:
            raise BrokerDisconnected("fake broker: disconnected")

    # ------------------------------------------------------------ BrokerClient

    def account(self) -> AccountState:
        open_pnl = 0.0
        if self.pos is not None and self._last_bar is not None:
            open_pnl = ((self._last_bar.close - self.pos.entry) * self.pos.side
                        * self.pos.qty * self.spec.point_value)
        return AccountState(self.balance, self.realised_today, open_pnl,
                            self._open_worst, self.floor, self.mode, self.sdate,
                            self.prev_eod, self.liquidated)

    def positions(self) -> list:
        self._check()
        p = self.pos
        if p is None:
            return []
        return [Position(p.side, p.qty, p.entry, p.stop if p.stop_ok else None,
                         p.target, p.client_id, p.entry_min)]

    def working_orders(self) -> list:
        self._check()
        out = [self.pending] if self.pending is not None else []
        p = self.pos
        if p is not None and p.stop_ok:
            out.append(Order(f"{p.client_id}-stop", p.client_id, "stop",
                             -p.side, p.qty, price=p.stop))
            if p.target is not None:
                out.append(Order(f"{p.client_id}-target", p.client_id, "target",
                                 -p.side, p.qty, price=p.target))
        return out

    def _accept(self, order: Order) -> Order:
        self.pending = order
        self._by_client[order.client_order_id] = order
        self._emit(order=Order(**{**order.__dict__}))      # reported as working
        if self.faults.drop_ack_once:
            self.faults.drop_ack_once = False
            raise BrokerDisconnected("fake broker: acknowledgement lost")
        return order

    def place_bracket(self, side, contracts, stop_ticks, target_ticks,
                      client_order_id) -> Order:
        self._check()
        if client_order_id in self._by_client:
            return self._by_client[client_order_id]
        if self.faults.reject_orders:
            raise OrderRejected("fake broker: order rejected")
        if not stop_ticks or stop_ticks <= 0:
            raise OrderRejected("fake broker: a bracket needs a stop")
        if self.pending is not None:
            raise OrderRejected("fake broker: an order is already working")
        o = Order(self._new_id(), client_order_id, "entry", side, contracts,
                  stop_ticks, target_ticks)
        return self._accept(o)

    def close_position(self, client_order_id, reason="signal") -> Order:
        self._check()
        if client_order_id in self._by_client:
            return self._by_client[client_order_id]
        if self.faults.reject_orders:
            raise OrderRejected("fake broker: order rejected")
        if self.pos is None:
            raise OrderRejected("fake broker: no position to close")
        if self.pending is not None:
            raise OrderRejected("fake broker: an order is already working")
        o = Order(self._new_id(), client_order_id, "exit", -self.pos.side,
                  self.pos.qty, reason=reason)
        return self._accept(o)

    def cancel(self, order_id: str) -> None:
        self._check()
        if self.pending is not None and self.pending.order_id == order_id:
            o, self.pending = self.pending, None
            self._status(o, "cancelled")

    def flatten_all(self, reason: str = "flatten") -> list:
        """Cancel every working order and close the position NOW: at the
        current bar's open (inside begin_bar..fill_open_orders), else at the
        last close. reason 'cutoff' uses the backtester's cutoff rule."""
        self._check()
        before = len(self._fills)
        if self.pending is not None:
            o, self.pending = self.pending, None
            self._status(o, "cancelled")
        if self.pos is not None:
            side, k = self.pos.side, self.k
            if self.phase == "open" and reason == "cutoff":
                px, why, prev = bt.cutoff_exit(
                    self._tm[k], self.cutoff, self._o[k], self._c[k - 1], side,
                    self.slip, self.max_gap)
                self._close(px, why, k - 1 if prev else k, None)
            else:
                ref = self._o[k] if self.phase == "open" else self._c[k]
                self._close(bt.market_exit(ref, side, self.slip), reason, k, None)
        return self._fills[before:]

    def events(self, since: int = 0) -> list:
        return [Event(i, f, o) for i, (f, o) in
                enumerate(self._events[since:], start=since)]

    def last_bar(self) -> Optional[Bar]:
        return self._last_bar

    def bar_arrays(self) -> dict:
        return self.prep.arrays

    def now(self) -> float:
        return self._clock + self.faults.stale_feed_minutes * 60.0

    def sleep(self, seconds: float) -> None:
        self._clock += seconds

    # ------------------------------------------------------------ test helpers

    def fills(self) -> list:
        return list(self._fills)

    def inject_position(self, side: int, contracts: int, entry_price: float = 100.0,
                        stop_ticks: int = 40) -> None:
        """Change the position at the broker WITHOUT any event (a silent
        change, as if done in the TopstepX web page)."""
        p = _Pos()
        p.side, p.qty, p.entry = side, contracts, entry_price
        p.stop, p.target, p.trigger = bt.bracket_prices(
            entry_price, side, stop_ticks, None, self.spec.tick_size)
        p.stop_ticks, p.entry_min, p.client_id, p.stop_ok = stop_ticks, 0, "injected", True
        self.pos = p

    def inject_clear_position(self) -> None:
        self.pos = None

    def round_trips(self) -> pd.DataFrame:
        """Closed trades paired from the fills (for parity checks)."""
        rows, entry = [], None
        for f in self._fills:
            if f.is_entry:
                entry = f
            else:
                rows.append({
                    "session_date": f.session_date, "entry_min": entry.ts_min,
                    "exit_min": f.ts_min, "side": entry.side,
                    "contracts": entry.contracts, "entry_price": entry.price,
                    "exit_price": f.price, "exit_reason": f.reason,
                    "gross_pnl": f.gross_pnl, "fees": entry.fee + f.fee,
                    "net_pnl": f.gross_pnl - (entry.fee + f.fee)})
        return pd.DataFrame(rows)
