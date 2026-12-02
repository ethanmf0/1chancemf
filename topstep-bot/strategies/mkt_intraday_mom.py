"""Market intraday momentum (family mkt_intraday_mom).

Hypothesis: when the market has moved in one direction during the day, the
last half hour before the 15:00 CT close tends to continue that move.

All times Chicago. The only decision is at the close of the 14:29 bar
(ct_minute 869); the order fills at the 14:30 open (backtester rule) and the
backtester's 15:00 forced flat is the exit. One stop (stop_ticks), no target.

Signal return (simple, on the ADJUSTED arrays so a roll is never a move):
  A: last 15:00 reference close of the previous session -> 14:29 close today
  B: open of today's 08:30 bar -> 14:29 close today
Filter: |signal| >= T x sample std of the last 20 valid daily returns
(adjusted 15:00 close to 15:00 close). The 20 returns must come from the 30
sessions before today, else no trade. T = 0 switches the size filter off, but
the 20-return history is still required.

The strategy stores bar INDICES, never prices: the adjusted arrays are
point-in-time and older bars shift when a roll happens, so every price is read
from ctx.adj_* at decision time, on today's basis.

State is learned from the bars as they arrive, so a restart needs the prior
sessions replayed first (at least 30; see journal/backlog.md).
"""
from __future__ import annotations

from collections import deque
from typing import Optional

import numpy as np

from strategies.base import BarContext, Signal, Strategy

DECISION_MIN = 14 * 60 + 29          # 869: close of this bar is the signal
OPEN_MIN = 8 * 60 + 30               # 510: variant B reference (exact bar)
REF_LAST_MIN = 15 * 60 - 1           # 899: last bar before 15:00
REF_FIRST_MIN = 895                  # 15:00 reference: ct_minute 895..899
VOL_N = 20                           # daily returns in the volatility window
VOL_SPAN = 30                        # ... taken from this many past sessions

# Stop distance in ticks for stop_level 0..3. NQ moves about 3-4x more points
# than ES, so the grids differ by market.
STOP_TICKS = {"es": (8, 12, 16, 24), "nq": (24, 40, 60, 80)}


class MktIntradayMom(Strategy):
    name = "mkt_intraday_mom"
    version = "1.0.0"

    def __init__(self, variant: str = "A", T: float = 0.0, stop_level: int = 1,
                 market: str = "es", stop_ticks: Optional[int] = None):
        if variant not in ("A", "B"):
            raise ValueError(f"variant must be 'A' or 'B', got {variant!r}")
        if market not in STOP_TICKS:
            raise ValueError(f"market must be 'es' or 'nq', got {market!r}")
        if stop_level not in (0, 1, 2, 3):
            raise ValueError(f"stop_level must be 0..3, got {stop_level!r}")
        if T < 0:
            raise ValueError("T must be >= 0")
        self.variant, self.T = variant, float(T)
        self.market, self.stop_level = market, int(stop_level)
        # An explicit stop_ticks wins over stop_level (validation G4 varies
        # stop_ticks; the per-market walk-forward grid is passed with --grid).
        self.stop_ticks = int(stop_ticks) if stop_ticks is not None \
            else STOP_TICKS[market][self.stop_level]
        if self.stop_ticks <= 0:
            raise ValueError("stop_ticks must be positive")
        self._reset()

    def _reset(self) -> None:
        self._date = None
        self._ref: Optional[int] = None        # today's 15:00 reference bar
        self._open: Optional[int] = None       # today's 08:30 bar
        self._past: deque = deque(maxlen=VOL_SPAN + 1)   # finished sessions' refs
        self.last_eval: Optional[tuple] = None   # (signal return, vol), for tests

    def params(self) -> dict:
        return {"variant": self.variant, "T": self.T, "market": self.market,
                "stop_level": self.stop_level, "stop_ticks": self.stop_ticks}

    @classmethod
    def param_grid(cls) -> Optional[dict]:
        return {"variant": ["A", "B"], "T": [0.0, 0.5, 1.0],
                "stop_level": [0, 1, 2, 3]}

    # ------------------------------------------------------------ state

    def _roll(self, date) -> None:
        """Start a session. Idempotent for the same date (a mid-session
        restart calls it again before replaying the session's bars)."""
        if date == self._date:
            self._ref = self._open = None
            return
        if self._date is not None:
            self._past.append(self._ref)       # None = no valid reference
        self._date, self._ref, self._open = date, None, None

    def on_session_start(self, session_date) -> None:
        self._roll(session_date)

    # ------------------------------------------------------------ decision

    def _vol(self, adj_close) -> Optional[float]:
        """Sample std of the last 20 valid daily returns among the last 30
        finished sessions; None if there are fewer than 20."""
        refs = list(self._past)[-(VOL_SPAN + 1):]      # 31 refs -> 30 returns
        rets = []
        for i in range(len(refs) - 1, 0, -1):
            a, b = refs[i - 1], refs[i]
            if a is None or b is None:
                continue
            rets.append(adj_close[b] / adj_close[a] - 1.0)
            if len(rets) == VOL_N:
                return float(np.std(rets, ddof=1))
        return None

    def on_bar(self, ctx: BarContext) -> Optional[Signal]:
        if ctx.session_date != self._date:
            self._roll(ctx.session_date)
        m, i = ctx.ct_minute, ctx.n - 1
        if m == OPEN_MIN:
            self._open = i
        if REF_FIRST_MIN <= m <= REF_LAST_MIN:
            self._ref = i                       # the latest one wins
        if m != DECISION_MIN or ctx.pos_side != 0:
            return None

        adj_c = ctx.adj_close
        if self.variant == "A":
            if not self._past or self._past[-1] is None:
                return None
            base = adj_c[self._past[-1]]
        else:
            if self._open is None:
                return None
            base = ctx.adj_open[self._open]
        sig = adj_c[i] / base - 1.0
        if not np.isfinite(sig) or sig == 0.0:
            return None
        vol = self._vol(adj_c)
        self.last_eval = (float(sig), vol)
        if vol is None:
            return None
        if self.T > 0 and abs(sig) < self.T * vol:
            return None
        return Signal("buy" if sig > 0 else "sell", 1, self.stop_ticks, None)
