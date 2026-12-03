"""Research loader for the component track. Development data only, and never
the sealed range (research/seal.py) while the seal is in force."""
from __future__ import annotations

import pandas as pd

from research import backtester as bt
from research import seal

DEV_START, DEV_END = "2010-06-07", "2018-12-31"


def load(market: str, start: str, end: str, loader=None):
    """(bars, sessions) for development sessions start..end. Refuses a missing
    date, anything outside development, and any range touching the seal; the
    loaded bars are checked again."""
    seal.check_range(start, end)
    if pd.Timestamp(start) < pd.Timestamp(DEV_START) or pd.Timestamp(end) > pd.Timestamp(DEV_END):
        raise SystemExit(f"refused: {start}..{end} is outside development {DEV_START}..{DEV_END}")
    if pd.Timestamp(start) > pd.Timestamp(end):
        raise SystemExit(f"refused: start {start} is after end {end}")
    bars, sessions = (loader or bt.load_market)(market, start, end)
    bars = bars[(bars["session_date"] >= pd.Timestamp(start))
                & (bars["session_date"] <= pd.Timestamp(end))].reset_index(drop=True)
    seal.check_bars(bars)
    if sessions is not None:
        sd = pd.to_datetime(sessions["session_date"])
        sessions = sessions[(sd >= pd.Timestamp(start)) & (sd <= pd.Timestamp(end))].reset_index(drop=True)
    return bars, sessions
