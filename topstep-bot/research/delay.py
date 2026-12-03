"""Delay wrapper for the validation exam (gate G7).

DelayedSignals(inner, bars=1) runs any strategy with every signal it sends
(entries and flats) returned `bars` bars later than it asked. The engine
fills orders at the next bar's open, so a signal from bar k now fills at the
open of bar k + 1 + bars. Stop/target ticks are passed through unchanged:
the engine measures them from the actual fill.

The inner strategy sees the real context, including the real position, which
now lags its own requests. That is what a late-executing bot would see.

Signals still queued when a new session starts (sent on the last `bars`
bars of a session) are dropped and counted in `dropped`; nothing is carried
into the next session. Every inner signal is either returned exactly once
or counted as dropped.
"""
from __future__ import annotations

from collections import deque

from strategies.base import Strategy


class DelayedSignals(Strategy):
    def __init__(self, inner: Strategy, bars: int = 1):
        if int(bars) != bars or bars < 1:
            raise ValueError(f"bars must be a positive integer, got {bars!r}")
        self.inner = inner
        self.bars = int(bars)
        self.name = inner.name
        self.version = inner.version
        self._queue: deque = deque([None] * self.bars)
        self.dropped = 0      # signals dropped at a session boundary
        self.sent = 0         # inner signals received (not None)
        self.released = 0     # signals returned to the engine

    def params(self) -> dict:
        return {**self.inner.params(), "delay_bars": self.bars}

    def _pending(self) -> int:
        return sum(1 for s in self._queue if s is not None)

    def on_session_start(self, session_date) -> None:
        self.dropped += self._pending()
        self._queue = deque([None] * self.bars)
        self.inner.on_session_start(session_date)

    def on_bar(self, ctx):
        sig = self.inner.on_bar(ctx)
        if sig is not None:
            self.sent += 1
        self._queue.append(sig)
        out = self._queue.popleft()
        if out is not None:
            self.released += 1
        return out

    def dropped_total(self) -> int:
        """Dropped at session starts plus what is still queued after the
        last session (the engine never calls on_session_start again)."""
        return self.dropped + self._pending()
