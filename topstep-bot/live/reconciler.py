"""Compares the bot's local view with the broker (Step 8).

LocalBook is built ONLY from broker events (fills, order status changes), so
a mismatch means the broker changed something it did not tell us about (a
silent position change, a missing stop, a cancelled order). Any mismatch:
halt new entries, alert, and stay halted until a human restarts the bot. A
restart rebuilds the book from the broker (never assumes).
"""
from __future__ import annotations

from live.alerts import Alerts
from live.broker import BrokerClient


class LocalBook:
    def __init__(self):
        self.position = None            # (side, contracts) or None
        self.working: dict = {}         # order_id -> kind (entry/exit only)
        self.fill_ids: set = set()
        self.last_seq = 0
        self.fills: list = []           # every distinct fill seen, in order

    def apply(self, events) -> list:
        """Apply broker events; return the NEW distinct fills."""
        new = []
        for ev in events:
            self.last_seq = ev.seq + 1
            if ev.order is not None:
                o = ev.order
                if o.kind in ("entry", "exit"):
                    if o.status == "working":
                        self.working[o.order_id] = o.kind
                    else:
                        self.working.pop(o.order_id, None)
            f = ev.fill
            if f is not None and f.fill_id not in self.fill_ids:   # duplicate reports ignored
                self.fill_ids.add(f.fill_id)
                self.fills.append(f)
                new.append(f)
                if f.is_entry:
                    self.position = (f.side, f.contracts)
                else:
                    self.position = None
        return new

    @classmethod
    def from_broker(cls, broker: BrokerClient) -> "LocalBook":
        """Rebuild from the broker after a (re)start."""
        book = cls()
        book.apply(broker.events(0))
        pos = broker.positions()
        book.position = (pos[0].side, pos[0].contracts) if pos else None
        book.working = {o.order_id: o.kind for o in broker.working_orders()
                        if o.kind in ("entry", "exit")}
        return book


class Reconciler:
    def __init__(self, broker: BrokerClient, book: LocalBook, alerts: Alerts,
                 reconcile_seconds: float):
        self.broker, self.book, self.alerts = broker, book, alerts
        self.every = reconcile_seconds
        self.last = None
        self.halted = False
        self.problems: list = []

    def due(self, now: float) -> bool:
        return self.last is None or now - self.last >= self.every

    def reconcile(self, now: float) -> list:
        """Compare now; returns the mismatches found (empty = fine)."""
        self.last = now
        probs = []
        pos = self.broker.positions()
        broker_pos = (pos[0].side, pos[0].contracts) if pos else None
        if broker_pos != self.book.position:
            probs.append(f"position: broker {broker_pos} vs local {self.book.position}")
        orders = self.broker.working_orders()
        broker_orders = {o.order_id: o.kind for o in orders if o.kind in ("entry", "exit")}
        if broker_orders != self.book.working:
            probs.append(f"working orders: broker {broker_orders} vs local {self.book.working}")
        if pos and not any(o.kind == "stop" for o in orders):
            probs.append("open position has no working stop")
        if probs and not self.halted:
            self.halted = True
            self.problems = probs
            self.alerts.send("halt", "reconciler mismatch, new entries halted, "
                             "restart required: " + "; ".join(probs))
        return probs
