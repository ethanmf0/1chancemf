"""Per-session intraday arrays for the menu-v1 triggers and exits.

Everything at bar k uses only bars 0..k of the session (bars are stamped by
their start; bar k is complete at its close, ts[k] + 1). Values from earlier
sessions come from the feature table (components/features.py), adjusted to the
current contract.

Session fields
  o h l c v ts (UTC epoch minute) ct (Chicago minute of day), local index 0..n-1
  cutoff         UTC epoch minute of the forced flat (backtester prepare())
  tradeable      not an early close and no run of missing RTH minutes > 15
  levels         the level set L: PDH, PDL, PDC (prior FULL session, adjusted),
                 ONH, ONL (this session's 17:00-08:29 bars), and round levels
                 (multiples of 50 points ES / 100 points NQ on raw prices)
  adr20          mean RTH range (ticks) of the previous 20 full sessions
  vwap, sd_v     running RTH VWAP of typical price (H+L+C)/3 and its volume-
                 weighted standard deviation, bars 08:30..k (NaN before 08:30)
  n_rth          number of RTH bars so far (k included)
  atr1           mean 1-minute true range of the last 60 bars (ticks)
  atr5           mean true range of the last 14 COMPLETED clock-aligned 5-minute
                 bars at the close of bar k (ticks); may reach into the
                 overnight part of the session
  c20pre         high - low of the 20 bars before bar k (ticks)
  c20med         per clock minute 09:00..12:59: median c20pre at that minute over
                 the previous 20 sessions (filled by the engine)
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from components.features import TICK, adjusted

RTH_FIRST, RTH_LAST = 8 * 60 + 30, 14 * 60 + 59
T3_FIRST, TRIGGER_END = 9 * 60, 13 * 60           # 09:00, 13:00 CT
C20_MINUTES = np.arange(T3_FIRST, TRIGGER_END)     # clock minutes with a C20 reference
LEVEL_KINDS = ("PDH", "PDL", "PDC", "ONH", "ONL", "R")


@dataclass
class Level:
    kind: str
    price: float

    @property
    def key(self) -> int:
        """Stable id: kind code and price in ticks (the same level in another
        computation gets the same key)."""
        return LEVEL_KINDS.index(self.kind) * 10_000_000 + int(round(self.price / TICK))


@dataclass
class Session:
    date: pd.Timestamp
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    v: np.ndarray
    ts: np.ndarray
    ct: np.ndarray
    cutoff: int
    tradeable: bool
    levels: list
    adr20: float
    vwap: np.ndarray
    sd_v: np.ndarray
    n_rth: np.ndarray
    atr1: np.ndarray
    atr5: np.ndarray
    c20pre: np.ndarray
    c20pre_by_min: np.ndarray                         # c20pre at clock minutes 09:00..12:59
    c20med: np.ndarray = field(default=None)
    states: dict = field(default_factory=dict)      # setup code -> state (None/0/+-1/bool)

    @property
    def n(self) -> int:
        return len(self.o)


# ---------------------------------------------------------------- pieces (pure, tested)

def running_vwap(h, l, c, v, rth):
    """(vwap, sd_v, n_rth): running over the RTH bars up to and including k."""
    tp = (h + l + c) / 3.0
    w = np.where(rth, v.astype(float), 0.0)
    cv = np.cumsum(w)
    cpv = np.cumsum(w * tp)
    cp2 = np.cumsum(w * tp * tp)
    n_rth = np.cumsum(rth.astype(int))
    with np.errstate(invalid="ignore", divide="ignore"):
        vwap = np.where(cv > 0, cpv / cv, np.nan)
        var = np.where(cv > 0, cp2 / cv - vwap * vwap, np.nan)
    sd = np.sqrt(np.clip(var, 0.0, None))
    started = n_rth > 0
    return np.where(started, vwap, np.nan), np.where(started, sd, np.nan), n_rth


def true_range(h, l, c):
    pc = np.r_[np.nan, c[:-1]]
    tr = np.maximum(h, pc) - np.minimum(l, pc)
    tr[0] = h[0] - l[0]
    return tr


def rolling_mean(x, n):
    """Mean of the last n values ending at each index (NaN until n exist)."""
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.r_[0.0, np.cumsum(x)]
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def atr1_ticks(h, l, c, n=60):
    return rolling_mean(true_range(h, l, c), n) / TICK


def atr5_ticks(ts, h, l, c, n=14):
    """ATR of completed clock-aligned 5-minute bars, as known at the close of
    each 1-minute bar (time ts + 1)."""
    b = ts // 5
    cuts = np.flatnonzero(np.diff(b) != 0) + 1
    st, en = np.r_[0, cuts], np.r_[cuts, len(b)]
    bh = np.maximum.reduceat(h, st)
    bl = np.minimum.reduceat(l, st)
    bc = c[en - 1]
    tr5 = true_range(bh, bl, bc)
    atr = rolling_mean(tr5, n)                       # value of 5-min bar i (needs n bars)
    # 5-min bar i is complete once time reaches (b_i + 1) * 5
    done = np.searchsorted((b[st] + 1) * 5, ts + 1, side="right") - 1   # last complete 5-min bar
    out = np.full(len(ts), np.nan)
    ok = done >= 0
    out[ok] = atr[done[ok]]
    return out / TICK


def c20_before(h, l, n=20):
    """High - low of the n bars before each bar (ticks); NaN for k < n."""
    out = np.full(len(h), np.nan)
    if len(h) > n:
        from numpy.lib.stride_tricks import sliding_window_view
        mx = sliding_window_view(h, n).max(1)        # window starting at i covers i..i+n-1
        mn = sliding_window_view(l, n).min(1)
        out[n:] = (mx - mn)[: len(h) - n] / TICK
    return out


def c20_by_minute(ct, c20pre) -> np.ndarray:
    """c20pre at each clock minute 09:00..12:59 (NaN if the bar is missing)."""
    out = np.full(len(C20_MINUTES), np.nan)
    m = (ct >= T3_FIRST) & (ct < TRIGGER_END)
    out[ct[m] - T3_FIRST] = c20pre[m]
    return out


def round_levels(lo: float, hi: float, step: float) -> list:
    a, b = int(np.floor(lo / step)) - 1, int(np.ceil(hi / step)) + 1
    return [Level("R", k * step) for k in range(a, b + 1)]


# ---------------------------------------------------------------- per-session build

def prior_full(table: pd.DataFrame, i: int):
    """Rows of FULL sessions before table row i (oldest first)."""
    t = table.iloc[:i]
    return t[t["full"]]


def build_session(prep, s: int, table: pd.DataFrame, i_tab: int, round_step: float,
                  max_rth_gap: int) -> Session:
    a, e = prep.starts[s], prep.ends[s]
    A = prep.arrays
    o, h, l, c = (A[k][a:e] for k in ("open", "high", "low", "close"))
    v = np.asarray(A["volume"][a:e], dtype=float)
    ts = prep.ts_min[a:e].astype(np.int64)
    ct = prep.ct_min[a:e].astype(int)
    row = table.iloc[i_tab]
    full = prior_full(table, i_tab)
    levels = []
    if len(full):
        p = full.iloc[-1]
        for kind, col in (("PDH", "rth_high"), ("PDL", "rth_low"), ("PDC", "rth_close")):
            if np.isfinite(p[col]):
                levels.append(Level(kind, float(adjusted([p[col]], [p["offset"]], row["offset"])[0])))
    for kind, col in (("ONH", "on_high"), ("ONL", "on_low")):
        if np.isfinite(row[col]):
            levels.append(Level(kind, float(row[col])))
    levels += round_levels(float(l.min()), float(h.max()), round_step)
    adr = float(full["rth_range_ticks"].tail(20).mean()) if len(full) >= 20 else np.nan
    rth = (ct >= RTH_FIRST) & (ct <= RTH_LAST)
    vwap, sd_v, n_rth = running_vwap(h, l, c, v, rth)
    tradeable = (not bool(row["early"])) and float(row["max_rth_gap"]) <= max_rth_gap
    c20 = c20_before(h, l)
    return Session(pd.Timestamp(prep.dates[s]), o, h, l, c, v, ts, ct, int(prep.cutoffs[s]),
                   tradeable, levels, adr, vwap, sd_v, n_rth, atr1_ticks(h, l, c),
                   atr5_ticks(ts, h, l, c), c20, c20_by_minute(ct, c20))


def fill_c20_medians(sessions: list, n: int = 20, min_valid: int = 15) -> None:
    """c20med for each session = median over the previous n sessions at the
    same clock minute (NaN unless at least min_valid of them have the bar)."""
    M = np.vstack([s_.c20pre_by_min for s_ in sessions]) if sessions else np.zeros((0, len(C20_MINUTES)))
    for i, s_ in enumerate(sessions):
        win = M[max(0, i - n):i]
        med = np.full(M.shape[1], np.nan)
        if len(win) == n:
            cnt = np.isfinite(win).sum(0)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)     # all-NaN columns
                m = np.nanmedian(win, axis=0)
            med = np.where(cnt >= min_valid, m, np.nan)
        s_.c20med = med
