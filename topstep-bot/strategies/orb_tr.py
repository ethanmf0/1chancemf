"""Timely opening range breakout (family orb_tr).

Hypothesis: price action in the first minutes after the 08:30 CT cash open
carries information; the first break of that early range tends to continue
for the rest of the day session (Tsai et al., IEEE Access 7, 2019).

All times Chicago; bar times are bar OPEN times.
  Window: bars with ct_minute 510 .. 510+P-1. The 08:30 bar must exist and at
    least half of the window's bars (rounded up) must be present, else no
    trade that day. Range = max high / min low of the window bars present.
    A zero range (high == low) means no trade.
  Signal: from the first bar after the window up to the 14:29 bar (ct 869),
    the FIRST close above the range high buys, below the range low sells. A
    close equal to the boundary is not a break. One signal per session.
  Entry at the next bar open (backtester), S ticks stop, no target, exit at
    the engine's 15:00 forced flat.
  Early-close sessions (ctx.cutoff_ct_minute < 900, or unknown) never trade.

Raw prices: everything happens inside one session, and rolls only take effect
at a session start.
"""
from __future__ import annotations

from collections import Counter
from math import ceil
from typing import Optional

from strategies.base import BarContext, Signal, Strategy

OPEN_MIN = 8 * 60 + 30               # 510: first window bar (must exist)
LAST_SIGNAL_MIN = 14 * 60 + 29       # 869: last bar whose close may signal
NORMAL_CUTOFF = 15 * 60              # 900: a session ending earlier never trades

# Stop distance in ticks for stop_level 0..3 (same scheme as mkt_intraday_mom).
STOP_TICKS = {"es": (8, 12, 16, 24), "nq": (24, 40, 60, 80)}
P_VALUES = (1, 2, 5, 10, 15)


def min_window_bars(P: int) -> int:
    """At least half of the window's bars, rounded up."""
    return ceil(P / 2)


class OrbTr(Strategy):
    name = "orb_tr"
    version = "1.0.0"

    def __init__(self, P: int = 5, stop_level: int = 1, market: str = "es",
                 stop_ticks: Optional[int] = None):
        if P not in P_VALUES:
            raise ValueError(f"P must be one of {P_VALUES}, got {P!r}")
        if market not in STOP_TICKS:
            raise ValueError(f"market must be 'es' or 'nq', got {market!r}")
        if stop_level not in (0, 1, 2, 3):
            raise ValueError(f"stop_level must be 0..3, got {stop_level!r}")
        self.P, self.market, self.stop_level = int(P), market, int(stop_level)
        # An explicit stop_ticks wins over stop_level (validation G4 varies it).
        self.stop_ticks = int(stop_ticks) if stop_ticks is not None \
            else STOP_TICKS[market][self.stop_level]
        if self.stop_ticks <= 0:
            raise ValueError("stop_ticks must be positive")
        self.need = min_window_bars(self.P)
        self.window_end = OPEN_MIN + self.P - 1        # last window minute
        self._date = None
        self._status: dict = {}                        # session date -> status
        self._new_session()

    def params(self) -> dict:
        return {"P": self.P, "market": self.market,
                "stop_level": self.stop_level, "stop_ticks": self.stop_ticks}

    @classmethod
    def param_grid(cls) -> Optional[dict]:
        return {"P": list(P_VALUES), "stop_level": [0, 1, 2, 3]}

    # ------------------------------------------------------------ state

    def _new_session(self) -> None:
        self.have_open = False
        self.count = 0
        self.hi = self.lo = None
        self.done = False
        self.signalled = None
        self.cutoff = None

    def _roll(self, date) -> None:
        """Start a session; idempotent for the same date (mid-session restart)."""
        if date != self._date and self._date is not None:
            self._status[self._date] = self.status()
        self._date = date
        self._new_session()

    def on_session_start(self, session_date) -> None:
        self._roll(session_date)

    def status(self) -> str:
        """Why the current session can or cannot trade (for the skip report)."""
        if self.cutoff is not None and self.cutoff < NORMAL_CUTOFF:
            return "early_close"
        if not self.have_open:
            return "no_open_bar"
        if self.count < self.need:
            return "thin_window"
        if self.hi == self.lo:
            return "zero_range"
        return "signal" if self.signalled else "no_break"

    def skip_counts(self) -> Counter:
        """Sessions per status, including the current one."""
        c = Counter(self._status.values())
        if self._date is not None:
            c[self.status()] += 1
        return c

    # ------------------------------------------------------------ decision

    def on_bar(self, ctx: BarContext) -> Optional[Signal]:
        if ctx.session_date != self._date:
            self._roll(ctx.session_date)
        self.cutoff = ctx.cutoff_ct_minute
        m = ctx.ct_minute
        if OPEN_MIN <= m <= self.window_end:
            if m == OPEN_MIN:
                self.have_open = True
            if self.have_open:
                i = ctx.n - 1
                h, l = float(ctx.high[i]), float(ctx.low[i])
                self.hi = h if self.hi is None else max(self.hi, h)
                self.lo = l if self.lo is None else min(self.lo, l)
                self.count += 1
            return None
        if self.done or m <= self.window_end or m > LAST_SIGNAL_MIN:
            return None
        if self.cutoff is None or self.cutoff < NORMAL_CUTOFF:
            return None
        if not self.have_open or self.count < self.need or self.hi == self.lo:
            return None
        if ctx.pos_side != 0:
            return None
        c = float(ctx.close[ctx.n - 1])
        if c > self.hi:
            side = "buy"
        elif c < self.lo:
            side = "sell"
        else:
            return None
        self.done, self.signalled = True, side
        return Signal(side, 1, self.stop_ticks, None)
