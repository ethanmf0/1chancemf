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


# The ONE sanctioned path that reads sealed bars (approved 2026-12-04, plan Q5):
# the combo engine's partition writer backtests each combo once over all of
# development data and sends sealed-session trades straight to
# research.seal.SealedWriter. No other module may call it.
SEALED_WRITE_CALLERS = ("research.combo_engine",)


def load_dev_for_sealed_write(market: str, loader=None):
    """(bars, sessions) for 2010-06-07..2018-12-31, INCLUDING sealed sessions.
    Callable only from research.combo_engine (checked); 2019+ is never read."""
    import sys
    caller = sys._getframe(1).f_globals.get("__name__", "")
    if caller not in SEALED_WRITE_CALLERS:
        raise seal.SealError(f"refused: load_dev_for_sealed_write called from {caller!r}; only "
                             f"{SEALED_WRITE_CALLERS} may read sealed bars (to write the sealed partition)")
    if loader is not None:
        bars, sessions = loader(market, DEV_START, DEV_END)
    else:
        if market not in ("es", "nq"):
            raise ValueError(market)
        end = pd.Timestamp(DEV_END)
        bars = pd.read_parquet(bt.PROCESSED / f"{market}_1m_front.parquet", columns=bt.BAR_COLUMNS,
                               filters=[("session_date", ">=", pd.Timestamp(DEV_START)),
                                        ("session_date", "<=", end)])
        sessions = pd.read_parquet(bt.PROCESSED / f"{market}_sessions.parquet")
    bars = bars[(bars["session_date"] >= pd.Timestamp(DEV_START))
                & (bars["session_date"] <= pd.Timestamp(DEV_END))].reset_index(drop=True)
    if sessions is not None:
        sd = pd.to_datetime(sessions["session_date"])
        sessions = sessions[(sd >= pd.Timestamp(DEV_START)) & (sd <= pd.Timestamp(DEV_END))].reset_index(drop=True)
    return bars, sessions
