"""Turns an APPROVED request into a broker order (Step 8).

* Never sends an order the risk manager has not approved: submit() only
  accepts an Approved object and raises TypeError for anything else.
* Every request gets a deterministic client_order_id, so a retry after a lost
  acknowledgement reuses the same id and can never create a second order.
* After an entry fills, verify_stop() waits up to stop_confirm_seconds for the
  broker to show a working stop; if it does not, everything is flattened at
  once and an alert is sent.
"""
from __future__ import annotations

from live.alerts import Alerts
from live.broker import BrokerClient, BrokerDisconnected, Order
from live.risk_manager import Approved


class ExecutorError(RuntimeError):
    pass


class Executor:
    def __init__(self, broker: BrokerClient, alerts: Alerts,
                 stop_confirm_seconds: float, strategy_id: str,
                 account: str = "acct", max_attempts: int = 3):
        self.broker = broker
        self.alerts = alerts
        self.stop_confirm_seconds = stop_confirm_seconds
        self.strategy_id = strategy_id
        self.account = account
        self.max_attempts = max_attempts
        self._seq: dict = {}

    def client_order_id(self, req) -> str:
        """strategy-account-bar-n. Same request on the same bar => same id."""
        key = (req.kind, req.bar_ts_min)
        n = self._seq.setdefault(key, 0)
        return f"{self.strategy_id}-{self.account}-{req.kind}-{req.bar_ts_min}-{n}"

    def submit(self, approved: Approved, retry_key: str | None = None) -> Order:
        if not isinstance(approved, Approved):
            raise TypeError("the executor only sends orders the risk manager approved")
        req = approved.request
        cid = retry_key or self.client_order_id(req)
        last = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                if req.kind == "entry":
                    return self.broker.place_bracket(
                        req.side, req.contracts, req.stop_ticks,
                        req.target_ticks, cid)
                return self.broker.close_position(cid, req.reason)
            except BrokerDisconnected as exc:   # same id on every retry
                last = exc
                self.alerts.send("error", f"order {cid}: attempt {attempt} failed: {exc}")
                self.broker.sleep(1)
        raise ExecutorError(f"order {cid} not sent after {self.max_attempts} attempts: {last}")

    def verify_stop(self) -> bool:
        """After an entry fill: a working stop must appear within
        stop_confirm_seconds, else flatten everything now and alert."""
        waited = 0.0
        while True:
            if any(o.kind == "stop" for o in self.broker.working_orders()):
                return True
            if waited >= self.stop_confirm_seconds:
                break
            self.broker.sleep(1.0)
            waited += 1.0
        self.alerts.send("stop_unconfirmed",
                         f"no working stop after {waited:.0f}s: flattening everything")
        self.broker.flatten_all("stop_unconfirmed")
        return False
