"""Setups S1-S8, menu v1 (fixed parameters, not tuned).

`history` = feature rows of every earlier session (components/features.py),
`session` = the current session's pre-decision fields. "Prior" sessions are
FULL sessions (not excluded, not early close, 14:59 bar present). Prices from
earlier sessions are adjusted to the current contract.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from components.base import Setup
from components.features import TICK, adjusted


def _full(history: pd.DataFrame) -> pd.DataFrame:
    return history[history["full"]]


def _sign(x: float) -> int:
    return 1 if x > 0 else (-1 if x < 0 else 0)


def _ok(*xs) -> bool:
    return all(x is not None and not (isinstance(x, float) and math.isnan(x)) for x in xs)


class S1DailyTrend(Setup):
    """+1 if the prior full session's 14:59 close is above the mean of the last
    50 full sessions' closes (through D-1), else -1."""
    code, name, decision_ct_minute, directional, warmup_sessions = "S1", "daily trend", 510, True, 50

    def state(self, history, session):
        f = _full(history).tail(50)
        if len(f) < 50:
            return None
        cl = adjusted(f["rth_close"], f["offset"], session["offset"])
        return 1 if cl[-1] > cl.mean() else -1


class S2VolumeMove(Setup):
    """Prior-session move conditioned on its RTH volume: big move on high
    volume -> fade, big move on low volume -> follow."""
    code, name, decision_ct_minute, directional, warmup_sessions = "S2", "volume-conditioned move", 510, True, 22
    BIG, HI, LO, N = 0.75, 1.2, 0.8, 20

    def state(self, history, session):
        f = _full(history).tail(self.N + 2)          # C_{D-22} .. C_{D-1}
        if len(f) < self.N + 2:
            return None
        cl = adjusted(f["rth_close"], f["offset"], session["offset"])
        rets = np.diff(np.log(cl))                   # ret of D-21 .. D-1
        ret, prior = rets[-1], rets[:-1]             # prior: the 20 sessions before D-1
        a = float(np.mean(np.abs(prior)))
        vol = f["rth_volume"].to_numpy(float)
        vr = vol[-1] / float(np.mean(vol[-1 - self.N:-1]))    # D-1 vs D-21..D-2
        if abs(ret) >= self.BIG * a and vr >= self.HI:
            return -_sign(ret)
        if abs(ret) >= self.BIG * a and vr <= self.LO:
            return _sign(ret)
        return 0


class S3PriorRange(Setup):
    """10:00 open above the prior full session's RTH high: +1; below its low: -1."""
    code, name, decision_ct_minute, directional, warmup_sessions = "S3", "position vs prior-day range", 600, True, 1

    def state(self, history, session):
        f = _full(history).tail(1)
        p = session["open_1000"]
        if len(f) < 1 or not _ok(p):
            return None
        hi = adjusted(f["rth_high"], f["offset"], session["offset"])[0]
        lo = adjusted(f["rth_low"], f["offset"], session["offset"])[0]
        return 1 if p > hi else (-1 if p < lo else 0)


class S4OvernightRange(Setup):
    """10:00 open above the overnight high: +1; below the overnight low: -1."""
    code, name, decision_ct_minute, directional, warmup_sessions = "S4", "position vs overnight range", 600, True, 0

    def state(self, history, session):
        p, hi, lo = session["open_1000"], session["on_high"], session["on_low"]
        if not _ok(p, hi, lo):
            return None
        return 1 if p > hi else (-1 if p < lo else 0)


class S5Vwap(Setup):
    """Distance of the 10:00 open from the 08:30-09:59 VWAP, in ADR20 units."""
    code, name, decision_ct_minute, directional, warmup_sessions = "S5", "position vs session VWAP", 600, True, 20
    THRESHOLD, N = 0.15, 20

    def state(self, history, session):
        f = _full(history).tail(self.N)
        p = session["open_1000"]
        if len(f) < self.N or not _ok(p) or not session["vwap_v"] > 0:
            return None
        adr = float(f["rth_range_ticks"].mean())
        if not adr > 0:
            return None
        vwap = session["vwap_pv"] / session["vwap_v"]
        d = (p - vwap) / TICK / adr
        return _sign(d) if abs(d) >= self.THRESHOLD else 0


class S6NR7(Setup):
    """Prior full session's RTH range strictly the smallest of the last 7."""
    code, name, decision_ct_minute, directional, warmup_sessions = "S6", "NR7", 510, False, 7

    def state(self, history, session):
        r = _full(history).tail(7)["rth_range_ticks"].to_numpy(float)
        if len(r) < 7:
            return None
        return bool(r[-1] < r[:-1].min())


class S7WideOvernight(Setup):
    """Overnight range at least 1.25 x the median of the previous 20 sessions' ONR."""
    code, name, decision_ct_minute, directional, warmup_sessions = "S7", "wide overnight range", 510, False, 20
    MULT, N = 1.25, 20

    def state(self, history, session):
        onr = session["on_range_ticks"]
        prev = history[~history["excluded"]]["on_range_ticks"].dropna().tail(self.N)
        if len(prev) < self.N or not _ok(onr):
            return None
        return bool(onr >= self.MULT * float(prev.median()))


class S8HighVol(Setup):
    """POSITIVE CONTROL. sigma_D (vm_idx's definition) strictly above the median
    of the previous 252 sessions' sigma values."""
    code, name, decision_ct_minute, directional, warmup_sessions = "S8", "high-volatility regime", 510, False, 252
    N = 252

    def state(self, history, session):
        s = session["sigma"]
        prev = history["sigma"].dropna().tail(self.N)
        if len(prev) < self.N or not _ok(s):
            return None
        return bool(s > float(prev.median()))


SETUPS = [S1DailyTrend(), S2VolumeMove(), S3PriorRange(), S4OvernightRange(), S5Vwap(),
          S6NR7(), S7WideOvernight(), S8HighVol()]


def states(table: pd.DataFrame, setup: Setup) -> list:
    """The setup's state for every session of the table (None where it has none)."""
    from components.features import pre_decision
    out = []
    for i in range(len(table)):
        row = table.iloc[i]
        if row["excluded"]:
            out.append(None)
            continue
        out.append(setup.state(table.iloc[:i], pre_decision(row, setup.decision_ct_minute)))
    return out
