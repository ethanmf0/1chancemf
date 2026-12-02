"""Per-session counters the risk manager needs, rebuilt from broker fills.

Counters reset at each CME session (17:00 CT -> 16:00 CT, keyed by
session_date like the data). After a restart they are rebuilt from the
broker's own fills, never assumed.
"""
from __future__ import annotations


class DayState:
    def __init__(self):
        self.date = None
        self.trades = 0
        self.consecutive_losses = 0
        self.locked = None          # reason of a forced exit this session
        self._entry_fee = 0.0

    def new_session(self, date) -> None:
        self.date = date
        self.trades = 0
        self.consecutive_losses = 0
        self.locked = None
        self._entry_fee = 0.0

    def on_fill(self, fill) -> None:
        """Entries count as trades; a closed trade's net P&L feeds the
        consecutive-loss counter."""
        if fill.is_entry:
            self.trades += 1
            self._entry_fee = fill.fee
        else:
            net = fill.gross_pnl - (self._entry_fee + fill.fee)
            self.consecutive_losses = self.consecutive_losses + 1 if net < 0 else 0

    def rebuild(self, fills, date, locked: str | None = None) -> None:
        """Rebuild from the broker's fills for one session (after a restart)."""
        self.new_session(date)
        for f in fills:
            if f.session_date == date:
                self.on_fill(f)
        self.locked = locked
