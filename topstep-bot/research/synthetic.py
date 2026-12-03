"""Synthetic copies of 1-minute bars for the exam's G12 (shuffled data) and
G13 (price noise) gates. They transform the bars before bt.prepare(); the
backtester's fill logic is unchanged.

shuffle_intraday(bars, seed, tick)
    Within each session the first bar stays where it is (keeps the session's
    open); bars 2..n are permuted as whole units: (gap from the previous
    close, body, upper wick, lower wick) in log terms, plus volume. Prices
    are rebuilt from the session open, so the session close and the multiset
    of bar moves are preserved (up to rounding to the tick); timing inside
    the session is destroyed. Timestamps, session dates, instrument,
    adj_offset and excluded flags stay in place.

shuffle_sessions(bars, sessions, seed, tick)
    Whole sessions keep their bars but are permuted in ORDER. Session k's
    date slot receives session pi(k)'s bars, shifted by a constant number of
    points so the series stays continuous: its open = the previous slot's
    close + the session's own overnight gap in points (back-adjusted prices).
    An additive shift keeps every bar's move in ticks exact and the prices on
    the tick grid (a multiplicative re-base would rescale tick moves). The
    first slot opens at the original first open, so the total move over the
    period differs from the original only by the overnight gap of the session
    placed first. A shift that would take a price
    to zero or below raises ValueError. Wall-
    clock times are kept (moved by whole days), so a session's own early
    close travels with it (the sessions table row moves too) and excluded
    flags travel with their bars. adj_offset becomes 0 (the rebuilt series is
    already continuous). Bars whose moved wall-clock time does not exist or
    is ambiguous on the new date (daylight-saving switches, overnight only)
    are dropped. Destroys day-to-day structure (trends, volatility
    clustering, day-of-week effects) while keeping each day intact.

price_noise(bars, seed, tick, ticks=1)
    Independent uniform {-ticks..+ticks} ticks added to every bar's O, H, L, C,
    then H >= max(O, C) and L <= min(O, C) re-imposed.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

CHICAGO = "America/Chicago"
PRICE = ["open", "high", "low", "close"]


def _session_bounds(sd: np.ndarray):
    first = np.r_[True, sd[1:] != sd[:-1]]
    starts = np.flatnonzero(first)
    ends = np.r_[starts[1:], len(sd)]
    return first, starts, ends


def _round_and_fix(o, h, l, c, tick):
    if tick:
        o, h, l, c = (np.round(x / tick) * tick for x in (o, h, l, c))
    h = np.maximum.reduce([h, o, c])
    l = np.minimum.reduce([l, o, c])
    return o, h, l, c


def shuffle_intraday(bars: pd.DataFrame, seed: int, tick: float | None) -> pd.DataFrame:
    b = bars.reset_index(drop=True).copy()
    o, h, l, c = (b[k].to_numpy(float) for k in PRICE)
    sd = b["session_date"].to_numpy().astype("datetime64[D]").astype(np.int64)
    first, starts, ends = _session_bounds(sd)
    sid = np.cumsum(first) - 1
    prev_c = np.r_[np.nan, c[:-1]]
    gap = np.where(first, 0.0, np.log(o / np.where(first, 1.0, prev_c)))
    body = np.log(c / o)
    up = np.log(h / np.maximum(o, c))
    dn = np.log(np.minimum(o, c) / l)
    rng = np.random.default_rng(seed)
    key = rng.random(len(b))
    key[first] = -1.0                       # the first bar keeps its place
    order = np.lexsort((key, sid))
    g, bo, u, d = gap[order], body[order], up[order], dn[order]
    inc = g + bo
    cum = np.cumsum(inc)
    lengths = ends - starts
    before = np.repeat((cum - inc)[starts], lengths)
    logc = np.repeat(np.log(o[starts]), lengths) + (cum - before)
    logo = logc - bo
    no, nc = np.exp(logo), np.exp(logc)
    nh = np.maximum(no, nc) * np.exp(u)
    nl = np.minimum(no, nc) * np.exp(-d)
    no, nh, nl, nc = _round_and_fix(no, nh, nl, nc, tick)
    b["open"], b["high"], b["low"], b["close"] = no, nh, nl, nc
    b["volume"] = b["volume"].to_numpy()[order]
    return b


def _move_wall(ts_chicago: pd.Series, days: np.ndarray) -> pd.Series:
    wall = ts_chicago.dt.tz_localize(None) + pd.to_timedelta(days, unit="D")
    return wall.dt.tz_localize(CHICAGO, ambiguous="NaT", nonexistent="NaT")


def shuffle_sessions(bars: pd.DataFrame, sessions: pd.DataFrame | None, seed: int,
                     tick: float | None):
    b = bars.sort_values("ts_utc", kind="stable").reset_index(drop=True)
    o, h, l, c = (b[k].to_numpy(float) for k in PRICE)
    off = b["adj_offset"].to_numpy(float) if "adj_offset" in b else np.zeros(len(b))
    sd = b["session_date"].to_numpy().astype("datetime64[D]")
    first, starts, ends = _session_bounds(sd.astype(np.int64))
    n = len(starts)
    dates = sd[starts]
    # each session's own overnight gap in points on back-adjusted prices (0 for the first)
    ao, ac = o + off, c + off
    gap = np.zeros(n)
    gap[1:] = ao[starts[1:]] - ac[ends[:-1] - 1]
    rng = np.random.default_rng(seed)
    perm = rng.permutation(n)
    shifts = np.empty(n)
    prev_close = None
    for k, s in enumerate(perm):
        target = o[starts[0]] if k == 0 else prev_close + gap[s]
        shifts[k] = target - o[starts[s]]
        prev_close = c[ends[s] - 1] + shifts[k]
    lengths = ends[perm] - starts[perm]
    idx = np.concatenate([np.arange(starts[s], ends[s]) for s in perm])
    out = b.iloc[idx].reset_index(drop=True)
    sh = np.repeat(shifts, lengths)
    for k in PRICE:
        out[k] = out[k].to_numpy(float) + sh
    if (out["low"].to_numpy(float) <= 0).any():
        raise ValueError("session shuffle took a price to zero or below")
    shift = np.repeat((dates - dates[perm]).astype(np.int64), lengths)
    new_ct = _move_wall(out["ts_chicago"], shift)
    out["ts_chicago"] = new_ct
    out["ts_utc"] = new_ct.dt.tz_convert("UTC")
    out["session_date"] = pd.to_datetime(np.repeat(dates, lengths))
    out["adj_offset"] = 0.0
    out = out[new_ct.notna().to_numpy()]
    out = out.drop_duplicates("ts_utc", keep="first").sort_values("ts_utc", kind="stable")
    out = out.reset_index(drop=True)
    no, nh, nl, nc = _round_and_fix(*(out[k].to_numpy(float) for k in PRICE), tick)
    out["open"], out["high"], out["low"], out["close"] = no, nh, nl, nc

    new_sessions = None
    if sessions is not None:
        s = sessions.copy()
        s["session_date"] = pd.to_datetime(s["session_date"])
        src = {pd.Timestamp(dates[p]): pd.Timestamp(dates[k]) for k, p in enumerate(perm)}
        moved = s[s["session_date"].isin(src.keys())].copy()
        keep = s[~s["session_date"].isin(src.keys())]
        days = np.array([(src[d] - d).days for d in moved["session_date"]], dtype=np.int64)
        moved["session_date"] = [src[d] for d in moved["session_date"]]
        for col in ("first_bar_ct", "last_bar_ct"):
            if col in moved and len(moved):
                v = moved[col]
                ok = v.notna().to_numpy()
                nv = pd.Series(pd.NaT, index=v.index, dtype=v.dtype)
                if ok.any():
                    nv[ok] = _move_wall(v[ok], days[ok]).to_numpy()
                moved[col] = nv
        new_sessions = (pd.concat([keep, moved]).sort_values("session_date")
                        .reset_index(drop=True))
    return out, new_sessions


def price_noise(bars: pd.DataFrame, seed: int, tick: float, ticks: int = 1) -> pd.DataFrame:
    b = bars.reset_index(drop=True).copy()
    rng = np.random.default_rng(seed)
    e = rng.integers(-ticks, ticks + 1, size=(len(b), 4)) * tick
    o, h, l, c = (b[k].to_numpy(float) + e[:, i] for i, k in enumerate(PRICE))
    h = np.maximum.reduce([h, o, c])
    l = np.minimum.reduce([l, o, c])
    b["open"], b["high"], b["low"], b["close"] = o, h, l, c
    return b
