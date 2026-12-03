"""Component interfaces.

Conventions (menu v1): Chicago clock; bars are stamped by their start time.
A decision at minute D uses only bars that started before D; P0 is the open of
the bar starting at D (known at D). RTH = bars 08:30-14:59 CT; ON = bars from
17:00 the previous evening to 08:29. The "prior session" is the previous FULL
session (not excluded, not an early close, has its 14:59 bar). Cross-session
prices are back-adjusted to the current session's contract; within a session
raw = adjusted.

Every component has a unique id "<code>@v<version>" (e.g. "S3@v1") so the trial
ledger records which menu version produced a test.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional, Union

import pandas as pd

State = Optional[Union[int, bool]]


class Component(ABC):
    code: str = ""          # e.g. "S3"
    version: int = 1
    name: str = ""

    @property
    def id(self) -> str:
        return f"{self.code}@v{self.version}"


class Setup(Component):
    """Context at a fixed decision time.

    directional setups return +1 / -1, or 0 for no state;
    range-state setups return True (present) / False (absent);
    both return None while the warm-up history is not available or a needed
    value is missing (the session is then dropped from tests).

    state(history, session):
      history  the feature rows (components/features.py) of every earlier
               session, oldest first; all their values are known at D.
      session  the current session's fields known at D only
               (features.pre_decision(row, D)).
    """
    decision_ct_minute: int = 8 * 60 + 30
    directional: bool = True
    warmup_sessions: int = 0

    @abstractmethod
    def state(self, history: pd.DataFrame, session: dict) -> State:
        ...


class Trigger(Component):
    """Entry event inside a session (round 4: T1-T7).

    Will receive the bars of the current session up to and including the
    latest completed bar, plus the active setup state, and return an entry
    signal (side, and a reference price for the exit) or None. A trigger only
    ever reads bars that have closed; the fill is at the next bar's open, as in
    the backtester. No implementation yet."""


class Exit(Component):
    """Trade management after an entry (round 4: E1-E6).

    Will receive the open position (side, entry price and time, reference
    levels from the trigger) and each new completed bar, and return a stop and
    target to place, a flat signal, or nothing. The session cutoff always
    applies on top (flat by the configured time). No implementation yet."""
