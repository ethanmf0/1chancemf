"""The interface every strategy follows.

A strategy is called once per closed bar with a BarContext. The context only
exposes data up to and including the current bar. The backtester fills any
order the strategy requests at the NEXT bar's open.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal, Optional


@dataclass
class Signal:
    """An order request, sent at the close of a bar.

    buy / sell : open a position. stop_ticks is required.
    flat       : close the open position (ignored when flat).
    cancel     : remove a resting limit entry order (ignored when none).
    Entry signals while a position is open are ignored. A new entry signal
    replaces any resting entry order.
    stop_ticks / target_ticks are distances from the actual fill price.

    order_type "market" (default) fills at the next bar's open. "limit" rests
    at limit_price (on the tick grid) from the next bar until it fills, is
    replaced or cancelled, or expires:
      expiry_bars : may fill only in the next N bars.
      expiry_ct   : Chicago minute of day; no fill in a bar starting at or
                    after that time (minutes >= 1020 mean the evening that
                    opens the session). Either or both may be given.
    """
    side: Literal["buy", "sell", "flat", "cancel"]
    contracts: int = 1
    stop_ticks: Optional[int] = None
    target_ticks: Optional[int] = None
    order_type: Literal["market", "limit"] = "market"
    limit_price: Optional[float] = None
    expiry_bars: Optional[int] = None
    expiry_ct: Optional[int] = None


class BarContext:
    """Read-only view of the market up to and including the current bar.

    The array properties return slices that end at the current bar. They are
    the only way to read market data, so a strategy cannot see the future.

    Raw arrays      : open high low close volume (real contract prices).
    Adjusted arrays : adj_open adj_high adj_low adj_close. Point-in-time
        back-adjusted: the current contract equals its raw price and older
        bars are shifted by roll gaps up to NOW only. Use these for
        indicators, never for fills or P&L.
    Scalars         : ct_minute (Chicago minute of day, current bar open),
        ts_min (UTC epoch minute, current bar open), session_date,
        pos_side (+1 long, -1 short, 0 flat), pos_contracts, pos_entry
        (average fill price, 0.0 when flat), tick_size,
        cutoff_ct_minute (Chicago minute of day at which the engine stops
        entries and flattens for this session: 900 = 15:00 normally, the
        close minus the early-close buffer on early-close days; None when
        unknown). Set by the engine at each session start.
    """
    __slots__ = (
        "_a", "n", "ct_minute", "ts_min", "session_date",
        "pos_side", "pos_contracts", "pos_entry", "tick_size",
        "cutoff_ct_minute",
    )

    def __init__(self, arrays: dict, tick_size: float):
        self._a = arrays
        self.n = 0
        self.ct_minute = 0
        self.ts_min = 0
        self.session_date = None
        self.pos_side = 0
        self.pos_contracts = 0
        self.pos_entry = 0.0
        self.tick_size = tick_size
        self.cutoff_ct_minute = None

    @property
    def open(self):
        return self._a["open"][: self.n]

    @property
    def high(self):
        return self._a["high"][: self.n]

    @property
    def low(self):
        return self._a["low"][: self.n]

    @property
    def close(self):
        return self._a["close"][: self.n]

    @property
    def volume(self):
        return self._a["volume"][: self.n]

    @property
    def adj_open(self):
        return self._a["adj_open"][: self.n]

    @property
    def adj_high(self):
        return self._a["adj_high"][: self.n]

    @property
    def adj_low(self):
        return self._a["adj_low"][: self.n]

    @property
    def adj_close(self):
        return self._a["adj_close"][: self.n]


class Strategy(ABC):
    name: str = "base"
    version: str = "0.0.0"

    def params(self) -> dict:
        """Parameters written to the run journal. Override."""
        return {}

    @classmethod
    def param_grid(cls) -> Optional[dict]:
        """Parameter -> list of values to tune over in walk-forward testing.
        None (default) means no grid: walk-forward is skipped."""
        return None

    def on_session_start(self, session_date) -> None:
        """Called before the first bar of each non-excluded session."""

    @abstractmethod
    def on_bar(self, ctx: BarContext) -> Optional[Signal]:
        """Called once per closed bar, also while in a position."""
