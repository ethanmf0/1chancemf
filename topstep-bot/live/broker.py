"""The broker interface (Step 8): everything the bot needs from a broker.

The bot only ever talks to a BrokerClient. Two implementations exist:
  live/fake_broker.py  in-memory replay of historical bars (the only one that
                       works today; no network, no real orders)
  live/api_client.py   TopstepX / ProjectX (not built: needs API access)

Conventions: times are UTC epoch minutes (bars) or epoch seconds (clock);
side is +1 (long / buy) and -1 (short / sell); stops and targets are tick
distances from the FILL price, as in the backtester and in Signal.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


class BrokerError(RuntimeError):
    pass


class BrokerDisconnected(BrokerError):
    pass


class OrderRejected(BrokerError):
    pass


@dataclass(frozen=True)
class Bar:
    """A closed 1-minute bar. ts_min / ct_minute are the bar's OPEN time."""
    index: int                # position in the bar history arrays
    ts_min: int               # UTC epoch minutes
    ct_minute: int            # Chicago minute of day
    open: float
    high: float
    low: float
    close: float
    volume: int
    session_date: object

    @property
    def end_seconds(self) -> float:
        return (self.ts_min + 1) * 60.0


@dataclass
class Order:
    order_id: str
    client_order_id: str
    kind: str                 # entry | exit | stop | target
    side: int                 # side of the order itself
    contracts: int
    stop_ticks: Optional[int] = None
    target_ticks: Optional[int] = None
    reason: str = ""          # why an exit was sent: signal | forced | ...
    status: str = "working"   # working | filled | cancelled | rejected
    price: Optional[float] = None   # stop / target orders only


@dataclass(frozen=True)
class Fill:
    fill_id: int
    order_id: str
    client_order_id: str
    ts_min: int
    session_date: object
    side: int                 # side of the fill (+1 buy, -1 sell)
    contracts: int
    price: float
    fee: float
    reason: str               # entry | signal | forced | stop | stop_gap |
                              # target | cutoff | cutoff_lastclose | flatten ...
    is_entry: bool
    gross_pnl: Optional[float] = None   # exit fills only (before fees)


@dataclass
class Position:
    side: int
    contracts: int
    entry_price: float
    stop_price: Optional[float]
    target_price: Optional[float]
    client_order_id: str
    opened_min: int


@dataclass
class AccountState:
    balance: float
    realised_today: float          # net of fees
    open_pnl: float                # at the last price
    open_pnl_worst: Optional[float]   # worst point of the last bar, if known
    floor: Optional[float]         # Topstep MLL floor, if known
    mode: str                      # combine | xfa
    session_date: object
    prev_eod_balance: float
    liquidated: bool = False


@dataclass
class Event:
    """Something that happened at the broker: a fill or an order status."""
    seq: int
    fill: Optional[Fill] = None
    order: Optional[Order] = None


class BrokerClient(ABC):
    """Everything the bot may ask of a broker."""

    @abstractmethod
    def account(self) -> AccountState: ...

    @abstractmethod
    def positions(self) -> list: ...

    @abstractmethod
    def working_orders(self) -> list: ...

    @abstractmethod
    def place_bracket(self, side: int, contracts: int, stop_ticks: int,
                      target_ticks: Optional[int],
                      client_order_id: str) -> Order:
        """Market entry with a stop (and target) attached. Idempotent: a
        second call with the same client_order_id returns the first order."""

    @abstractmethod
    def close_position(self, client_order_id: str, reason: str = "signal") -> Order:
        """Market exit of the open position. Idempotent like place_bracket."""

    @abstractmethod
    def cancel(self, order_id: str) -> None: ...

    @abstractmethod
    def flatten_all(self, reason: str = "flatten") -> list:
        """Cancel every working order and close every position now."""

    @abstractmethod
    def events(self, since: int = 0) -> list:
        """Events with seq >= since, oldest first."""

    @abstractmethod
    def last_bar(self) -> Optional[Bar]: ...

    @abstractmethod
    def bar_arrays(self) -> dict:
        """Bar history arrays for BarContext (open, high, low, close, volume,
        adj_open, adj_high, adj_low, adj_close). BarContext slices them."""

    @abstractmethod
    def now(self) -> float:
        """Wall-clock time, epoch seconds."""

    @abstractmethod
    def sleep(self, seconds: float) -> None: ...
