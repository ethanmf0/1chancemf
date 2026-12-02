"""Seeded random-entry strategy. It has no edge: it only exercises the
backtester plumbing (entries, stops, targets, flat signals, cutoffs)."""
from typing import Optional

import numpy as np

from strategies.base import BarContext, Signal, Strategy


class DummyStrategy(Strategy):
    name = "dummy"
    version = "2.0.0"

    def __init__(
        self,
        seed: int = 1,
        entry_prob: float = 0.004,   # per bar, when flat and inside the window
        flat_prob: float = 0.01,     # per bar, when in a position
        stop_ticks: int = 40,
        target_ticks: int = 80,
        window_start_ct: int = 8 * 60 + 30,   # Chicago minute of day
        window_end_ct: int = 14 * 60 + 30,
    ):
        self.seed = seed
        self.entry_prob = entry_prob
        self.flat_prob = flat_prob
        self.stop_ticks = stop_ticks
        self.target_ticks = target_ticks
        self.window_start_ct = window_start_ct
        self.window_end_ct = window_end_ct
        self._rng = np.random.default_rng(seed)

    def params(self) -> dict:
        return {
            "seed": self.seed, "entry_prob": self.entry_prob,
            "flat_prob": self.flat_prob, "stop_ticks": self.stop_ticks,
            "target_ticks": self.target_ticks,
            "window_start_ct": self.window_start_ct,
            "window_end_ct": self.window_end_ct,
        }

    def on_bar(self, ctx: BarContext) -> Optional[Signal]:
        r = self._rng.random()  # one draw per bar keeps runs reproducible
        if ctx.pos_side != 0:
            return Signal("flat") if r < self.flat_prob else None
        if (self.window_start_ct <= ctx.ct_minute < self.window_end_ct
                and r < self.entry_prob):
            side = "buy" if self._rng.random() < 0.5 else "sell"
            return Signal(side, 1, self.stop_ticks, self.target_ticks)
        return None
