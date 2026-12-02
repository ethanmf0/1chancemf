"""Opening gap fade (gap_fade 1.0.0, family gap_fade).

Hypothesis: large gaps between the prior session's close and the 08:30 CT
open overreact; part of the gap reverses after the first 10 minutes (Grant,
Wolf and Yu 2005, S&P 500 futures 1987-2002).

All times Chicago; bar times are bar OPEN times. Prices are ADJUSTED, read at
decision time from ctx.adj_* through stored bar indices (never stored prices),
so a roll between sessions is not a gap.
  PC  close of the previous session's last bar with ct_minute 895..899
      (none: no trade today)
  GO  open of today's 08:30 bar (ct 510; missing: no trade)
  G   (GO - PC) / PC
  At the close of the 08:39 bar (ct 519; missing: no trade), trade only if
  |G| >= g_thr and the gap is not filled yet: gap up needs every low of bars
  510..519 strictly above PC, gap down every high strictly below PC.
  Fade: gap up sells, gap down buys. Entry at the 08:40 open (engine).
  Stop stop_ticks; target max(1, round_half_up(F x |close_519 - PC| / tick)).
  Time exit: flat at the close of the first bar at or after 12:59 (ct 779),
  filled at the next open. The engine's 15:00 flatten and stop-first rule
  apply. Early-close sessions (ctx.cutoff_ct_minute < 900 or None) never trade.
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Optional

from strategies.base import BarContext, Signal, Strategy

OPEN_MIN = 8 * 60 + 30          # 510
DECIDE_MIN = 8 * 60 + 39        # 519
EXIT_MIN = 12 * 60 + 59         # 779
REF_FIRST, REF_LAST = 895, 899  # 14:55..14:59: the prior close
NORMAL_CUTOFF = 900

STOP_TICKS = {"es": (12, 16, 24), "nq": (40, 60, 80)}


def target_ticks(F: float, dist_points: float, tick: float) -> int:
    """F x distance in ticks, rounded half up, at least 1."""
    return max(1, int(math.floor(F * abs(dist_points) / tick + 0.5)))


class GapFade(Strategy):
    name = "gap_fade"
    version = "1.0.0"
    STATUSES = ("early_close", "no_prior_close", "no_open_bar",
                "below_threshold", "already_filled", "signal")

    def __init__(self, g_thr: float = 0.002, F: float = 0.5, stop_level: int = 1,
                 market: str = "es", stop_ticks: Optional[int] = None):
        if market not in STOP_TICKS:
            raise ValueError(f"market must be 'es' or 'nq', got {market!r}")
        if stop_level not in (0, 1, 2):
            raise ValueError(f"stop_level must be 0..2, got {stop_level!r}")
        if not g_thr > 0 or not F > 0:
            raise ValueError("g_thr and F must be positive")
        self.g_thr, self.F = float(g_thr), float(F)
        self.market, self.stop_level = market, int(stop_level)
        # An explicit stop_ticks wins over stop_level (validation G4 varies it).
        self.stop_ticks = int(stop_ticks) if stop_ticks is not None \
            else STOP_TICKS[market][self.stop_level]
        if self.stop_ticks <= 0:
            raise ValueError("stop_ticks must be positive")
        self._date = None
        self._prev_ref: Optional[int] = None
        self._status: dict = {}
        self.last_eval: Optional[dict] = None        # for tests
        self._new_session()

    def params(self) -> dict:
        return {"g_thr": self.g_thr, "F": self.F, "market": self.market,
                "stop_level": self.stop_level, "stop_ticks": self.stop_ticks}

    @classmethod
    def param_grid(cls) -> Optional[dict]:
        return {"g_thr": [0.002, 0.003], "F": [0.5, 1.0], "stop_level": [0, 1, 2]}

    # ------------------------------------------------------------ state

    def _new_session(self) -> None:
        self.ref: Optional[int] = None       # today's 14:55..14:59 bar
        self.open_i: Optional[int] = None    # today's 08:30 bar
        self.window: list = []               # indices of bars 510..519
        self.day_status: Optional[str] = None
        self.exited = False
        self.cutoff = None

    def _roll(self, date) -> None:
        """Start a session; idempotent for the same date (mid-session restart)."""
        if date == self._date:
            self._new_session()
            return
        if self._date is not None:
            self._status[self._date] = self.status()
            self._prev_ref = self.ref
        self._date = date
        self._new_session()

    def on_session_start(self, session_date) -> None:
        self._roll(session_date)

    def status(self) -> str:
        """The day's status for the counters (also when 08:39 never came)."""
        if self.day_status is not None:
            return self.day_status
        if self.cutoff is not None and self.cutoff < NORMAL_CUTOFF:
            return "early_close"
        if self._prev_ref is None:
            return "no_prior_close"
        return "no_open_bar"

    def skip_counts(self) -> Counter:
        c = Counter(self._status.values())
        if self._date is not None:
            c[self.status()] += 1
        return c

    # ------------------------------------------------------------ decision

    def _decide(self, ctx: BarContext) -> Optional[Signal]:
        if self.cutoff is None or self.cutoff < NORMAL_CUTOFF:
            self.day_status = "early_close"
            return None
        if self._prev_ref is None:
            self.day_status = "no_prior_close"
            return None
        if self.open_i is None:
            self.day_status = "no_open_bar"
            return None
        pc = float(ctx.adj_close[self._prev_ref])
        go = float(ctx.adj_open[self.open_i])
        g = (go - pc) / pc
        c519 = float(ctx.adj_close[ctx.n - 1])
        self.last_eval = {"pc": pc, "go": go, "g": g, "close": c519}
        if abs(g) < self.g_thr or g == 0:
            self.day_status = "below_threshold"
            return None
        if g > 0:
            filled = min(float(ctx.adj_low[i]) for i in self.window) <= pc
        else:
            filled = max(float(ctx.adj_high[i]) for i in self.window) >= pc
        if filled:
            self.day_status = "already_filled"
            return None
        self.day_status = "signal"
        tt = target_ticks(self.F, c519 - pc, ctx.tick_size)
        self.last_eval["target_ticks"] = tt
        return Signal("sell" if g > 0 else "buy", 1, self.stop_ticks, tt)

    def on_bar(self, ctx: BarContext) -> Optional[Signal]:
        if ctx.session_date != self._date:
            self._roll(ctx.session_date)
        self.cutoff = ctx.cutoff_ct_minute
        m, i = ctx.ct_minute, ctx.n - 1
        if REF_FIRST <= m <= REF_LAST:
            self.ref = i                         # the latest one wins
        if OPEN_MIN <= m <= DECIDE_MIN:
            if m == OPEN_MIN:
                self.open_i = i
            self.window.append(i)
            if m == DECIDE_MIN and ctx.pos_side == 0 and self.day_status is None:
                return self._decide(ctx)
            return None
        if (ctx.pos_side != 0 and not self.exited
                and EXIT_MIN <= m < NORMAL_CUTOFF):
            self.exited = True
            return Signal("flat")
        return None
