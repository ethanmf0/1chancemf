"""Per-session feature table, built once per market, shared by every setup.

One row per session date (oldest first). Raw prices within the session;
`offset` is the session's back-adjustment offset, so a prior session's price
p_j seen from session i is p_j + offset_j - offset_i (adjusted()).

Columns
  session_date, excluded, early (closes before the 15:00 CT flat time, or
  closed; see early_close()), offset
  rth_n, max_rth_gap (longest run of missing minutes inside 08:30-14:59, edges
  included), full (not excluded, not early, has its 14:59 bar)
  rth_high, rth_low, rth_close (close of the 14:59 bar), rth_volume, rth_range_ticks
  on_high, on_low (bars 17:00 the evening before .. 08:29), on_range_ticks
  open_HHMM for every minute in OPEN_MINUTES (NaN when the bar is missing)
  vwap_pv, vwap_v: sum((H+L+C)/3 x volume) and sum(volume) over RTH 08:30-09:59
  sigma: sigma_D exactly as research/precheck_vm_idx.py (sqrt of the mean RV of
  the 21 valid sessions before D), known before the session starts
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TICK = 0.25
RTH_FIRST, RTH_LAST = 8 * 60 + 30, 14 * 60 + 59
VWAP_LAST = 9 * 60 + 59
OPEN_MINUTES = (510, 540, 570, 600, 630, 660, 720)        # 08:30 .. 12:00


def ct(minute: int) -> str:
    return f"{minute // 60:02d}{minute % 60:02d}"


# fields of the current session a setup may read at each decision minute
PRE_DECISION = {
    510: ["session_date", "offset", "open_0830", "on_high", "on_low", "on_range_ticks", "sigma"],
    600: ["session_date", "offset", "open_0830", "open_1000", "on_high", "on_low",
          "on_range_ticks", "sigma", "vwap_pv", "vwap_v"],
}


def pre_decision(row: pd.Series | dict, decision_ct_minute: int) -> dict:
    return {k: row[k] for k in PRE_DECISION[decision_ct_minute]}


def adjusted(values, offsets, current_offset: float) -> np.ndarray:
    """Prior-session prices expressed in the current session's contract."""
    return np.asarray(values, float) + np.asarray(offsets, float) - float(current_offset)


def early_close(sessions: pd.DataFrame) -> np.ndarray:
    """Early close = the session closes early (closed_at_end) AND the
    backtester's forced flat moves before the normal flat time (15:00 CT):
    last bar + 1 minute - early_close_buffer < flat time. Owner decision
    2026-12-05: the 2010-2012 Friday sessions that close at 15:15 CT are full
    sessions, not early closes. Without last_bar_ct, closed_at_end alone."""
    flag = sessions["closed_at_end"].astype(bool).to_numpy()
    if "last_bar_ct" not in sessions:
        return flag
    from research import backtester as bt
    cfg = bt.default_engine_config()
    h, m = cfg.flat_time_ct.split(":")
    flat = int(h) * 60 + int(m)
    lb = pd.to_datetime(sessions["last_bar_ct"])
    if lb.dt.tz is not None:
        lb = lb.dt.tz_convert("America/Chicago")
    mins = (lb.dt.hour * 60 + lb.dt.minute).to_numpy(float)
    before = ~np.isfinite(mins) | (mins + 1 - cfg.early_close_buffer_min < flat)   # no bars: closed
    return flag & before


def build(bars: pd.DataFrame, sessions: pd.DataFrame | None, with_sigma: bool = True) -> pd.DataFrame:
    b = bars.sort_values("ts_utc", kind="stable").reset_index(drop=True)
    sd = b["session_date"].to_numpy().astype("datetime64[D]")
    cal = b["ts_chicago"].dt.tz_localize(None).to_numpy().astype("datetime64[D]")
    m = (b["ts_chicago"].dt.hour * 60 + b["ts_chicago"].dt.minute).to_numpy()
    o, h, l, c = (b[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    v = b["volume"].to_numpy(float)
    excl = b["excluded"].to_numpy(bool)
    off = b["adj_offset"].to_numpy(float) if "adj_offset" in b else np.zeros(len(b))
    cuts = np.flatnonzero(sd[1:] != sd[:-1]) + 1
    starts, ends = np.r_[0, cuts], np.r_[cuts, len(b)]

    early_dates, excl_dates = set(), set()
    if sessions is not None and len(sessions):
        s = sessions.copy()
        s["session_date"] = pd.to_datetime(s["session_date"])
        early_dates = set(s.loc[early_close(s), "session_date"])
        if "excluded" in s:
            excl_dates = set(s.loc[s["excluded"].astype(bool), "session_date"])

    rows = []
    for a, e in zip(starts, ends):
        d = pd.Timestamp(sd[a])
        same = cal[a:e] == sd[a]
        mm = m[a:e]
        rth = same & (mm >= RTH_FIRST) & (mm <= RTH_LAST)
        on = ~same | (mm < RTH_FIRST)
        r = {"session_date": d, "excluded": bool(excl[a:e].any()) or d in excl_dates,
             "early": d in early_dates, "offset": float(off[a])}
        ri = np.flatnonzero(rth) + a
        r["rth_n"] = len(ri)
        if len(ri):
            mins = m[ri]
            gaps = np.r_[mins[0] - RTH_FIRST, np.diff(mins) - 1, RTH_LAST - mins[-1]]
            r["max_rth_gap"] = int(gaps.max())
            r["rth_high"], r["rth_low"] = float(h[ri].max()), float(l[ri].min())
            last = ri[mins == RTH_LAST]
            r["rth_close"] = float(c[last[0]]) if len(last) else np.nan
            r["rth_volume"] = float(v[ri].sum())
            r["rth_range_ticks"] = (r["rth_high"] - r["rth_low"]) / TICK
            w = ri[mins <= VWAP_LAST]
            tp = (h[w] + l[w] + c[w]) / 3.0
            r["vwap_pv"], r["vwap_v"] = float((tp * v[w]).sum()), float(v[w].sum())
            at = dict(zip(mins.tolist(), ri.tolist()))
            for x in OPEN_MINUTES:
                r[f"open_{ct(x)}"] = float(o[at[x]]) if x in at else np.nan
        else:
            r.update(max_rth_gap=RTH_LAST - RTH_FIRST + 1, rth_high=np.nan, rth_low=np.nan,
                     rth_close=np.nan, rth_volume=np.nan, rth_range_ticks=np.nan,
                     vwap_pv=0.0, vwap_v=0.0, **{f"open_{ct(x)}": np.nan for x in OPEN_MINUTES})
        oi = np.flatnonzero(on) + a
        if len(oi):
            r["on_high"], r["on_low"] = float(h[oi].max()), float(l[oi].min())
            r["on_range_ticks"] = (r["on_high"] - r["on_low"]) / TICK
        else:
            r["on_high"] = r["on_low"] = r["on_range_ticks"] = np.nan
        r["full"] = (not r["excluded"]) and (not r["early"]) and not np.isnan(r["rth_close"])
        rows.append(r)
    t = pd.DataFrame(rows)
    t["sigma"] = np.nan
    if with_sigma:
        from research import precheck_vm_idx as pv
        vt = pv.add_vol(pv.session_table(bars, sessions))
        t = t.drop(columns="sigma").merge(vt[["session_date", "sigma"]], on="session_date", how="left")
    return t
