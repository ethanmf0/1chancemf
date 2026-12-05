"""Step 4: clean Databento OHLCV-1m bars into a continuous front-month series.

Reads   data/interim/<mkt>/*.ohlcv-1m.csv (+ condition.json), config/sessions.yaml
Writes  data/processed/<mkt>_1m_front.parquet          sessions before holdout
        data/processed/<mkt>_1m_front_holdout.parquet  sessions from holdout on
        data/processed/<mkt>_rolls[_holdout].parquet
        data/processed/<mkt>_sessions[_holdout].parquet
        data/processed/<mkt>_meta.json

Rules (see config/sessions.yaml):
- Contracts are identified by instrument_id; symbols repeat every decade.
- Calendar spreads are dropped. Only the current front and the next-expiring
  quarterly contract can ever be front, so far-future contracts never are.
- Volume-crossover roll, effective next session, never rolls back.
- Raw prices are kept. adj_offset is an additive back-adjustment:
  raw + adj_offset = back-adjusted price. Use it for indicators only
  (differences, not levels or % returns). P&L uses raw prices, and no trade
  may be held across a bar with is_roll = True.
- No prices are invented: missing minutes stay missing. gap_before counts the
  scheduled-open minutes missing before each bar, ignoring expected closures
  (weekends, the daily break, the pre-mid-2021 15:15 halt, and holidays /
  early closes inferred from the data).
- Sessions overlapping a degraded day or a manual exclusion get excluded=True.

Usage:  python -m research.data_pipeline es nq
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.csv as pacsv
import yaml

from research.inspect_raw import MONTH_CODES, classify_symbol

PIPELINE_VERSION = "1.0.0"
ROOT = Path(__file__).resolve().parents[1]
INTERIM = ROOT / "data" / "interim"
PROCESSED = ROOT / "data" / "processed"
CONFIG = ROOT / "config" / "sessions.yaml"
TZ = "America/Chicago"


# ---------------------------------------------------------------- config

@dataclass(frozen=True)
class Config:
    halt_start: int          # HHMM
    halt_end: int            # HHMM, exclusive
    halt_last_session: pd.Timestamp
    roll_months: str
    force_bdays: int
    min_closure_minutes: int
    manual_exclusions: tuple  # ((start_utc, end_utc, reason), ...)
    holdout_start: pd.Timestamp
    expiry_rule: str = "third_friday"
    gap_common_minutes: int = 0    # 0: last common minute; N: median over the last N

    @staticmethod
    def load(path: Path = CONFIG, market: str | None = None) -> "Config":
        """The ES/NQ settings, with the overrides of `markets.<market>`."""
        c = yaml.safe_load(path.read_text())
        hhmm = lambda s: int(s.replace(":", ""))
        own = (c.get("markets") or {}).get(market) or {}
        roll = {**c["roll"], **own.get("roll", {})}
        halt_last = (c["maintenance_halt"]["last_session"] if own.get("equity_halt", True)
                     else "1900-01-01")
        return Config(
            halt_start=hhmm(c["maintenance_halt"]["start"]),
            halt_end=hhmm(c["maintenance_halt"]["end"]),
            halt_last_session=pd.Timestamp(halt_last),
            roll_months="".join(roll["months"]),
            force_bdays=int(roll["force_business_days_before_expiry"]),
            expiry_rule=roll.get("expiry_rule", "third_friday"),
            gap_common_minutes=int(roll.get("gap_common_minutes", 0)),
            min_closure_minutes=int(c["closures"]["min_minutes"]),
            manual_exclusions=tuple(
                (pd.Timestamp(e["start"]), pd.Timestamp(e["end"]), e["reason"])
                for e in c["exclusions"]["manual"]),
            holdout_start=pd.Timestamp(c["holdout_start"]),
        )


# ---------------------------------------------------------------- loading

def load_raw(csv_path: Path) -> pd.DataFrame:
    """Read a Databento OHLCV CSV. Returns ts_utc, instrument_id, symbol, OHLCV."""
    t = pacsv.read_csv(csv_path, convert_options=pacsv.ConvertOptions(
        include_columns=["ts_event", "instrument_id", "symbol",
                         "open", "high", "low", "close", "volume"]))
    df = t.to_pandas()
    df = df.rename(columns={"ts_event": "ts_utc"})
    df["ts_utc"] = df["ts_utc"].dt.tz_convert("UTC").astype("datetime64[ns, UTC]")
    df["instrument_id"] = df["instrument_id"].astype("int64")
    df["volume"] = df["volume"].astype("int64")
    return df


def session_dates(ts_utc: pd.Series | pd.DatetimeIndex) -> pd.Series:
    """CME session date: 17:00 CT previous day -> 16:00 CT, dated by its close.
    A bar that would be dated Saturday or Sunday (e.g. an opening print stamped
    Sunday 16:59 CT) belongs to the following Monday's session."""
    ct = pd.DatetimeIndex(ts_utc).tz_convert(TZ)
    d = (ct + pd.Timedelta(hours=7)).tz_localize(None).normalize()
    wd = d.day_of_week
    d = d + pd.to_timedelta(np.where(wd >= 5, 7 - wd, 0), unit="D")
    return pd.Series(d, index=getattr(ts_utc, "index", None))


def add_time_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["ts_chicago"] = df["ts_utc"].dt.tz_convert(TZ)
    df["session_date"] = session_dates(df["ts_utc"]).values
    return df


# ---------------------------------------------------------------- contracts

def third_friday(year: int, month: int) -> pd.Timestamp:
    first = pd.Timestamp(year=year, month=month, day=1)
    return first + pd.Timedelta(days=(4 - first.weekday()) % 7 + 14)


def nominal_expiry(year: int, month: int, rule: str = "third_friday") -> pd.Timestamp:
    """Last trading day by weekday count (holidays are handled afterwards by the
    observed last bar, build_contracts).
      third_friday  equity index
      ust_note      7th weekday before the last weekday of the contract month
      fx            2nd weekday before the 3rd Wednesday"""
    if rule == "third_friday":
        return third_friday(year, month)
    if rule == "ust_note":
        last = pd.Timestamp(year=year, month=month, day=1) + pd.offsets.BMonthEnd(0)
        return last - pd.offsets.BDay(7)
    if rule == "fx":
        return third_wednesday(year, month) - pd.offsets.BDay(2)
    raise ValueError(f"unknown expiry rule {rule!r}")


def third_wednesday(year: int, month: int) -> pd.Timestamp:
    first = pd.Timestamp(year=year, month=month, day=1)
    return first + pd.Timedelta(days=(2 - first.weekday()) % 7 + 14)


def decode_expiry(symbol: str, root: str, first_seen: pd.Timestamp,
                  rule: str = "third_friday") -> pd.Timestamp:
    """ESU0 first seen 2019 -> 2020-09-18. One-digit years resolve to the first
    matching year on or after the contract's first bar."""
    m = re.fullmatch(rf"{root}([{MONTH_CODES}])(\d{{1,2}})", symbol)
    if not m:
        raise ValueError(f"not an outright: {symbol}")
    month = MONTH_CODES.index(m.group(1)) + 1
    digits = m.group(2)
    y0 = first_seen.year
    if len(digits) == 1:
        year = y0 + (int(digits) - y0 % 10) % 10
    else:
        year = 2000 + int(digits)
    exp = nominal_expiry(year, month, rule)
    seen = first_seen.tz_convert(None) if first_seen.tzinfo else first_seen
    if exp < seen.normalize():          # listed in its own year, after expiry month
        exp = nominal_expiry(year + 10, month, rule)
    return exp


def build_contracts(out: pd.DataFrame, root: str, months: str,
                    data_end: pd.Timestamp, rule: str = "third_friday") -> pd.DataFrame:
    """One row per outright instrument_id: symbol, expiry, first/last bar."""
    g = out.groupby("instrument_id")
    c = pd.DataFrame({
        "symbol": g["symbol"].first(),
        "n_symbols": g["symbol"].nunique(),
        "first_ts": g["ts_utc"].min(),
        "last_ts": g["ts_utc"].max(),
        "rows": g.size(),
        "volume": g["volume"].sum(),
    })
    c["month_code"] = c["symbol"].str[len(root)]
    # "third_friday" = the nominal last trading day under the market's expiry rule
    c["third_friday"] = [decode_expiry(s, root, f, rule) for s, f in zip(c["symbol"], c["first_ts"])]
    end_day = data_end.tz_convert(None).normalize()
    last_day = c["last_ts"].dt.tz_convert(None).dt.normalize()
    expired = c["third_friday"] < end_day
    # Holiday-shifted expiries (e.g. Juneteenth 2026 -> Thursday): use the
    # observed last trading day when it falls in the week before the Friday.
    shifted = expired & (last_day < c["third_friday"]) & \
        (last_day >= c["third_friday"] - pd.Timedelta(days=7))
    c["expiry"] = c["third_friday"].where(~shifted, last_day)
    c["expiry_shifted"] = shifted
    c["expiry_matches_last_bar"] = np.where(expired, last_day == c["expiry"], pd.NA)
    c["eligible"] = c["month_code"].isin(list(months))
    return c.sort_values("expiry")


def instrument_integrity(raw: pd.DataFrame, root: str,
                         max_gap_days: float = 30) -> pd.DataFrame:
    """Report instrument_ids with !=1 symbol, a same-symbol instrument_id that
    overlaps in time, or (outrights) a gap of > max_gap_days between bars."""
    issues = []
    g = raw.groupby("instrument_id")
    nsym = g["symbol"].nunique()
    for iid in nsym[nsym != 1].index:
        issues.append((iid, ",".join(sorted(g.get_group(iid)["symbol"].unique())),
                       "maps to more than one symbol", ""))
    span = g.agg(symbol=("symbol", "first"), first=("ts_utc", "min"), last=("ts_utc", "max"))
    for sym, grp in span.groupby("symbol"):
        grp = grp.sort_values("first")
        for (i1, r1), (i2, r2) in zip(grp.iterrows(), list(grp.iterrows())[1:]):
            if r2["first"] <= r1["last"]:
                issues.append((i2, sym, "overlaps another instrument_id with same symbol", str(i1)))
    outr = raw[raw["symbol"].map(lambda s: classify_symbol(s, root)) == "outright"]
    o = outr.sort_values(["instrument_id", "ts_utc"])
    gaps = o.groupby("instrument_id")["ts_utc"].diff()
    worst = gaps.groupby(o["instrument_id"]).max()
    for iid, gap in worst[worst > pd.Timedelta(days=max_gap_days)].items():
        issues.append((iid, span.loc[iid, "symbol"],
                       f"largest gap between bars {gap.days} days",
                       f"{span.loc[iid, 'first']:%Y-%m-%d} -> {span.loc[iid, 'last']:%Y-%m-%d}"))
    return pd.DataFrame(issues, columns=["instrument_id", "symbol", "issue", "detail"])


# ---------------------------------------------------------------- roll

def choose_front(contracts: pd.DataFrame, vols: pd.Series,
                 sessions: list[pd.Timestamp], force_bdays: int):
    """Return (front: Series session_date -> instrument_id, rolls DataFrame).

    vols: Series indexed by (session_date, instrument_id).
    """
    elig = contracts[contracts["eligible"]].sort_values("expiry")
    order = list(elig.index)
    expiry = elig["expiry"].to_dict()
    pos = {iid: i for i, iid in enumerate(order)}
    v = vols.to_dict()

    first = sessions[0]
    cur = next(i for i in order if expiry[i] >= first)
    front, rolls = {}, []
    for k, s in enumerate(sessions):
        while expiry[cur] < s:                      # safety: never trade expired
            nxt = order[pos[cur] + 1]
            rolls.append(dict(decision_session=sessions[k - 1] if k else s,
                              effective_session=s, old_id=cur, new_id=nxt,
                              old_volume=np.nan, new_volume=np.nan, reason="expired"))
            cur = nxt
        front[s] = cur
        if pos[cur] + 1 >= len(order) or k + 1 >= len(sessions):
            continue
        nxt = order[pos[cur] + 1]
        nxt_s = sessions[k + 1]
        vc, vn = v.get((s, cur), 0), v.get((s, nxt), 0)
        bdays_left = np.busday_count(nxt_s.date(), expiry[cur].date())
        reason = None
        if vn > vc:
            reason = "volume"
        elif bdays_left <= force_bdays:
            reason = "forced"
        if reason:
            rolls.append(dict(decision_session=s, effective_session=nxt_s,
                              old_id=cur, new_id=nxt, old_volume=vc,
                              new_volume=vn, reason=reason))
            cur = nxt
    front = pd.Series(front, name="instrument_id")
    front.index.name = "session_date"
    cols = ["decision_session", "effective_session", "old_id", "new_id",
            "old_volume", "new_volume", "reason"]
    return front, pd.DataFrame(rolls, columns=cols)


def roll_gaps(out: pd.DataFrame, rolls: pd.DataFrame, contracts: pd.DataFrame,
              common_minutes: int = 0) -> pd.DataFrame:
    """Price gap (new - old) at each roll, from the last minute in the decision
    session where both contracts traded. common_minutes = N > 0 (ZN, 6E): the
    median of (new - old) over the last N such minutes (fewer if there are
    fewer)."""
    rolls = rolls.copy()
    gaps, methods, at = [], [], []
    wanted = set(zip(rolls["decision_session"], rolls["old_id"])) | \
        set(zip(rolls["decision_session"], rolls["new_id"]))
    keys = pd.MultiIndex.from_arrays([out["session_date"], out["instrument_id"]])
    sub = out[keys.isin(list(wanted))]
    groups = {k: g.sort_values("ts_utc").set_index("ts_utc")["close"]
              for k, g in sub.groupby(["session_date", "instrument_id"])}
    for r in rolls.itertuples():
        a = groups.get((r.decision_session, r.old_id))
        b = groups.get((r.decision_session, r.new_id))
        if a is None or b is None:
            gaps.append(np.nan); methods.append("no_bars"); at.append(pd.NaT)
            continue
        common = a.index.intersection(b.index)
        if len(common) and common_minutes:
            last = common.sort_values()[-common_minutes:]
            gaps.append(float((b[last] - a[last]).median()))
            methods.append(f"median_common_{common_minutes}"); at.append(last[-1])
        elif len(common):
            t = common.max()
            gaps.append(float(b[t] - a[t])); methods.append("last_common_minute"); at.append(t)
        else:
            gaps.append(float(b.iloc[-1] - a.iloc[-1])); methods.append("last_close_each")
            at.append(max(a.index[-1], b.index[-1]))
    rolls["gap"] = gaps
    rolls["gap_method"] = methods
    rolls["gap_measured_at"] = pd.to_datetime(at, utc=True)
    for col in ("decision_session", "effective_session"):
        rolls[col] = pd.to_datetime(rolls[col]).astype("datetime64[ns]")
    rolls["old_symbol"] = rolls["old_id"].map(contracts["symbol"]).astype(object)
    rolls["new_symbol"] = rolls["new_id"].map(contracts["symbol"]).astype(object)
    rolls["old_expiry"] = pd.to_datetime(rolls["old_id"].map(contracts["expiry"])).astype("datetime64[ns]")
    rolls["days_before_expiry"] = (rolls["old_expiry"] - rolls["effective_session"]).dt.days
    return rolls


def back_adjust_offsets(session: pd.Series, rolls: pd.DataFrame) -> np.ndarray:
    """Additive offset per bar: sum of gaps of rolls effective after its session.
    The last contract in `rolls`' range has offset 0."""
    r = rolls.sort_values("effective_session")
    eff = r["effective_session"].values.astype("datetime64[ns]")
    gaps = r["gap"].to_numpy(dtype=float)
    tail = np.concatenate([np.cumsum(gaps[::-1])[::-1], [0.0]])
    idx = np.searchsorted(eff, session.values.astype("datetime64[ns]"), side="right")
    return tail[idx]


# ---------------------------------------------------------------- calendar

@dataclass
class Calendar:
    m0: int                    # first epoch minute
    scheduled: np.ndarray      # bool per minute: regular Globex schedule open
    halt: np.ndarray           # bool: 15:15-15:30 halt (sessions <= cutoff)
    closure: np.ndarray        # bool: inferred holiday / early-close minutes
    session: np.ndarray        # datetime64[ns] session date per minute

    @property
    def expected_open(self) -> np.ndarray:
        return self.scheduled & ~self.halt & ~self.closure

    def idx(self, ts_utc: pd.Series) -> np.ndarray:
        return to_minutes(ts_utc) - self.m0


def to_minutes(ts_utc) -> np.ndarray:
    return pd.DatetimeIndex(ts_utc).as_unit("ns").asi8 // 60_000_000_000


def scheduled_open(minutes: np.ndarray) -> np.ndarray:
    ct = pd.DatetimeIndex(minutes * 60_000_000_000, tz="UTC").tz_convert(TZ)
    wd, h = ct.day_of_week.to_numpy(), ct.hour.to_numpy()
    closed = (wd == 5) | ((wd == 6) & (h < 17)) | (h == 16) | ((wd == 4) & (h >= 16))
    return ~closed


def build_calendar(bar_minutes: list[np.ndarray], cfg: Config) -> Calendar:
    """bar_minutes: epoch minutes of every bar (any instrument) per market."""
    allm = np.concatenate(bar_minutes)
    m0, m1 = int(allm.min()), int(allm.max())
    minutes = np.arange(m0, m1 + 1, dtype=np.int64)
    sched = scheduled_open(minutes)
    ct = pd.DatetimeIndex(minutes * 60_000_000_000, tz="UTC").tz_convert(TZ)
    hm = ct.hour.to_numpy() * 100 + ct.minute.to_numpy()
    sess = (ct + pd.Timedelta(hours=7)).tz_localize(None).normalize().to_numpy()
    halt = sched & (hm >= cfg.halt_start) & (hm < cfg.halt_end) & \
        (sess <= np.datetime64(cfg.halt_last_session))
    any_bar = np.zeros(len(minutes), bool)
    any_bar[allm - m0] = True
    cand = sched & ~halt & ~any_bar
    closure = runs_at_least(cand, cfg.min_closure_minutes)
    return Calendar(m0, sched, halt, closure, sess)


def runs_at_least(mask: np.ndarray, n: int) -> np.ndarray:
    """Keep only runs of True of length >= n."""
    if not mask.any():
        return mask.copy()
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    out = np.zeros_like(mask)
    for s, e in zip(starts, ends):
        if e - s >= n:
            out[s:e] = True
    return out


def classify_sessions(cal: Calendar) -> pd.DataFrame:
    """Per session: scheduled minutes, closure minutes, and status."""
    keep = cal.scheduled & ~cal.halt
    df = pd.DataFrame({"session_date": cal.session[keep],
                       "closed": cal.closure[keep]})
    g = df.groupby("session_date")["closed"]
    s = pd.DataFrame({"scheduled_minutes": g.size(), "closure_minutes": g.sum(),
                      "closed_at_start": g.first(), "closed_at_end": g.last()})
    status = np.select(
        [s["closure_minutes"] == 0,
         s["closure_minutes"] == s["scheduled_minutes"],
         s["closed_at_end"] & s["closed_at_start"],
         s["closed_at_end"],
         s["closed_at_start"]],
        ["normal", "closed", "late_open+early_close", "early_close", "late_open"],
        default="midday_closure")
    s["status"] = status
    return s


def excluded_sessions(sessions: pd.Index, degraded_dates: list[str],
                      manual: tuple) -> pd.Series:
    """Session [prev day 17:00 CT, 16:15 CT) overlapping any excluded UTC range."""
    ranges = [(pd.Timestamp(d, tz="UTC"), pd.Timestamp(d, tz="UTC") + pd.Timedelta(days=1),
               "degraded in condition.json") for d in degraded_dates]
    ranges += [(s.tz_convert("UTC") if s.tzinfo else s.tz_localize("UTC"),
                e.tz_convert("UTC") if e.tzinfo else e.tz_localize("UTC"), why)
               for s, e, why in manual]
    starts = (pd.DatetimeIndex(sessions) - pd.Timedelta(hours=7)).tz_localize(TZ).tz_convert("UTC")
    ends = (pd.DatetimeIndex(sessions) + pd.Timedelta(hours=16, minutes=15)).tz_localize(TZ).tz_convert("UTC")
    reason = pd.Series("", index=sessions, dtype=object)
    for a, b, why in ranges:
        hit = (starts < b) & (ends > a)
        reason[hit] = np.where(reason[hit] == "", why, reason[hit])
    return reason


# ---------------------------------------------------------------- pipeline

@dataclass
class MarketResult:
    front: pd.DataFrame
    rolls: pd.DataFrame
    sessions: pd.DataFrame
    contracts: pd.DataFrame
    integrity: pd.DataFrame


def process_market(raw: pd.DataFrame, root: str, cal: Calendar, cfg: Config,
                   degraded_dates: list[str]) -> MarketResult:
    raw = add_time_columns(raw)
    kind = raw["symbol"].map({s: classify_symbol(s, root) for s in raw["symbol"].unique()})
    integrity = instrument_integrity(raw, root)
    out = raw[kind == "outright"].copy()
    contracts = build_contracts(out, root, cfg.roll_months, raw["ts_utc"].max(), cfg.expiry_rule)
    multi = contracts[contracts["n_symbols"] > 1]
    if len(multi):   # ids are reused by CME; never across two outrights so far
        raise RuntimeError(f"instrument_id used by several outrights: {list(multi.index)}")
    out = out[out["instrument_id"].isin(contracts.index[contracts["eligible"]])]

    vols = out.groupby(["session_date", "instrument_id"])["volume"].sum()
    sess_list = sorted(out["session_date"].unique())
    sess_list = [pd.Timestamp(s) for s in sess_list]
    front_map, rolls = choose_front(contracts, vols, sess_list, cfg.force_bdays)
    rolls = roll_gaps(out, rolls, contracts, cfg.gap_common_minutes)

    f = out[out["instrument_id"].to_numpy() == out["session_date"].map(front_map).to_numpy()]
    f = f.sort_values("ts_utc").reset_index(drop=True)
    f["symbol"] = f["symbol"].astype(str)
    f["expiry"] = f["instrument_id"].map(contracts["expiry"])

    eff = set(rolls["effective_session"])
    first_of_session = ~f["session_date"].duplicated()
    f["is_roll"] = first_of_session & f["session_date"].isin(eff)

    i = cal.idx(f["ts_utc"])
    cs = np.cumsum(cal.expected_open)
    gap = np.zeros(len(f), dtype=np.int64)
    gap[1:] = cs[i[1:] - 1] - cs[i[:-1]]
    f["gap_before"] = gap

    sessions = classify_sessions(cal)
    sessions["excluded_reason"] = excluded_sessions(sessions.index, degraded_dates,
                                                    cfg.manual_exclusions)
    sessions["excluded"] = sessions["excluded_reason"] != ""
    sessions["front_id"] = front_map.reindex(sessions.index)
    sessions["front_symbol"] = sessions["front_id"].map(contracts["symbol"])
    bars = f.groupby("session_date").agg(bars=("ts_utc", "size"),
                                         first_bar_ct=("ts_chicago", "min"),
                                         last_bar_ct=("ts_chicago", "max"))
    sessions = sessions.join(bars)
    sessions["bars"] = sessions["bars"].fillna(0).astype("int64")
    sessions = sessions.reset_index()
    f["excluded"] = f["session_date"].map(
        sessions.set_index("session_date")["excluded"]).fillna(True).astype(bool)

    cols = ["ts_utc", "ts_chicago", "session_date", "open", "high", "low", "close",
            "volume", "instrument_id", "symbol", "expiry", "is_roll", "adj_offset",
            "gap_before", "excluded"]
    f["adj_offset"] = 0.0
    return MarketResult(f[cols], rolls, sessions, contracts, integrity)


def split_holdout(res: MarketResult, start: pd.Timestamp):
    """Split into (main, holdout). adj_offset is computed inside each part
    separately so the main file carries no information from the holdout."""
    parts = []
    for main in (True, False):
        fm = (res.front["session_date"] < start) == main
        rm = (res.rolls["effective_session"] < start) == main
        sm = (res.sessions["session_date"] < start) == main
        front = res.front[fm].copy()
        rolls = res.rolls[rm].reset_index(drop=True)
        front["adj_offset"] = back_adjust_offsets(front["session_date"], rolls)
        parts.append((front.reset_index(drop=True), rolls,
                      res.sessions[sm].reset_index(drop=True)))
    return parts


# ---------------------------------------------------------------- checks

def validate(front: pd.DataFrame, rolls: pd.DataFrame, sessions: pd.DataFrame,
             holdout_start: pd.Timestamp | None = None) -> list[str]:
    """Return a list of problems (empty = all good)."""
    p = []
    o, h, l, c = (front[k] for k in ("open", "high", "low", "close"))
    if not (h >= np.maximum(o, c)).all() or not (l <= np.minimum(o, c)).all():
        p.append("bar with open/close outside high-low")
    if (front["volume"] < 0).any():
        p.append("negative volume")
    if not front["ts_utc"].is_monotonic_increasing or front["ts_utc"].duplicated().any():
        p.append("timestamps not strictly increasing")
    if (front.groupby("session_date")["instrument_id"].nunique() > 1).any():
        p.append("more than one contract in a session")
    changed = front["instrument_id"].ne(front["instrument_id"].shift()) & front.index.to_series().gt(0)
    if (changed & ~front["is_roll"]).any():
        p.append("contract changes on a bar not marked is_roll")
    if (front.groupby("instrument_id")["adj_offset"].nunique() > 1).any():
        p.append("adj_offset not constant within a contract")
    exp = rolls.sort_values("effective_session")["old_expiry"]
    if not exp.is_monotonic_increasing:
        p.append("roll went backwards")
    if rolls["gap"].isna().any():
        p.append("roll without a price gap")
    ex = sessions.set_index("session_date")["excluded"]
    if (front["excluded"] != front["session_date"].map(ex)).any():
        p.append("bar excluded flag disagrees with sessions table")
    if holdout_start is not None:
        if (front["session_date"] >= holdout_start).any() or \
                (front["ts_utc"] >= holdout_start.tz_localize("UTC")).any():
            p.append("main file contains holdout data")
    return p


# ---------------------------------------------------------------- run

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def write_outputs(mkt: str, parts, res: MarketResult, cfg: Config, src: Path) -> dict:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    meta = {"pipeline_version": PIPELINE_VERSION, "market": mkt,
            "source_file": src.name, "source_sha256": sha256(src),
            "config": yaml.safe_load(CONFIG.read_text()), "files": {}}
    for (front, rolls, sess), suffix in zip(parts, ("", "_holdout")):
        for name, df in ((f"{mkt}_1m_front{suffix}", front),
                         (f"{mkt}_rolls{suffix}", rolls),
                         (f"{mkt}_sessions{suffix}", sess)):
            path = PROCESSED / f"{name}.parquet"
            df.to_parquet(path, index=False)
            meta["files"][path.name] = {"rows": len(df)}
    (PROCESSED / f"{mkt}_meta.json").write_text(json.dumps(meta, indent=2, default=str))
    return meta


EQUITY = ("es", "nq")       # share one inferred closure calendar


def run(markets: list[str]) -> dict[str, tuple]:
    raws = {}
    for mkt in markets:
        src = next((INTERIM / mkt).glob("*.ohlcv-1m.csv"))
        raws[mkt] = (load_raw(src), src)
    eq = [m for m in markets if m in EQUITY]
    cals = {}
    if eq:
        cal = build_calendar([to_minutes(raws[m][0]["ts_utc"]) for m in eq], Config.load())
        cals = {m: cal for m in eq}
    for m in markets:
        if m not in cals:
            cals[m] = build_calendar([to_minutes(raws[m][0]["ts_utc"])], Config.load(market=m))
    results = {}
    for mkt, (raw, src) in raws.items():
        cfg, cal = Config.load(market=mkt), cals[mkt]
        cond = json.loads((INTERIM / mkt / "condition.json").read_text())
        degraded = [d["date"] for d in cond if d["condition"] != "available"]
        res = process_market(raw, mkt.upper(), cal, cfg, degraded)
        parts = split_holdout(res, cfg.holdout_start)
        problems = validate(*parts[0], holdout_start=cfg.holdout_start) + \
            [f"holdout: {x}" for x in validate(*parts[1])]
        if problems:
            raise RuntimeError(f"{mkt}: validation failed: {problems}")
        write_outputs(mkt, parts, res, cfg, src)
        results[mkt] = (res, parts)
    return results


def report(results: dict, cfg: Config, roll_year: int = 2019, price_end: str | None = None,
           check_days: tuple = ("2012-06-29", "2015-08-24", "2018-02-05", "2020-03-16", "2022-06-30"),
           calendar_name: str = "shared ES/NQ calendar") -> str:
    """price_end: no price, return or roll gap of a session after it is printed
    (new markets: nothing from the sealed range or later)."""
    out = []
    w = out.append
    hs = cfg.holdout_start
    for mkt, (res, ((front, rolls, sess), (hfront, hrolls, hsess))) in results.items():
        M = mkt.upper()
        w(f"\n================ {M} ================")
        w(f"Main:    {len(front):>10,} bars  {front.ts_utc.min():%Y-%m-%d %H:%M} -> "
          f"{front.ts_utc.max():%Y-%m-%d %H:%M} UTC  ({front.session_date.nunique():,} sessions)")
        w(f"Holdout: {len(hfront):>10,} bars  {hfront.ts_utc.min():%Y-%m-%d %H:%M} -> "
          f"{hfront.ts_utc.max():%Y-%m-%d %H:%M} UTC  ({hfront.session_date.nunique():,} sessions)")
        w(f"Last main bar before holdout start {hs:%Y-%m-%d}: {front.ts_utc.max()}")
        c = res.contracts
        w(f"Outright contracts: {len(c)}, eligible quarterly: {int(c.eligible.sum())}, "
          f"ever front: {front.instrument_id.nunique() + hfront.instrument_id.nunique()}")
        never = c[~c.index.isin(set(front.instrument_id) | set(hfront.instrument_id))]
        w(f"Never front: {', '.join(f'{s} (exp {e:%Y-%m})' for s, e in zip(never.symbol, never.expiry))}")
        for iid, r in c[c.expiry_shifted].iterrows():
            w(f"Expiry moved to last trading day: {r.symbol} id {iid}: "
              f"{r.third_friday:%Y-%m-%d} -> {r.expiry:%Y-%m-%d}")
        mism = c[c.expiry_matches_last_bar.eq(False)]
        w(f"Expired contracts whose last bar is not on expiry day: {len(mism)}")
        for iid, r in mism.iterrows():
            w(f"    {r.symbol} id {iid}: expiry {r.expiry:%Y-%m-%d}, last bar {r.last_ts:%Y-%m-%d %H:%M}")

        w(f"\n-- instrument_id integrity ({len(res.integrity)} issues) --")
        for r in res.integrity.itertuples():
            w(f"    {r.instrument_id:>10} {r.symbol:<12} {r.issue} {r.detail}")

        allr = pd.concat([rolls, hrolls])
        w(f"\n-- Rolls: {len(rolls)} main, {len(hrolls)} holdout; reasons {allr.reason.value_counts().to_dict()}")
        d = allr.days_before_expiry
        w(f"Calendar days from roll to old expiry: min {d.min()}, median {d.median():.0f}, max {d.max()}")
        w(f"Gap method: {allr.gap_method.value_counts().to_dict()}")
        yr = rolls[rolls.effective_session.dt.year == roll_year]
        w(f"\nRolls in {roll_year}:")
        w(f"  {'decided':<11} {'effective':<11} {'old':<6} {'new':<6} {'old vol':>9} "
          f"{'new vol':>9} {'gap':>7}  {'days to exp':>11}  reason")
        for r in yr.itertuples():
            gap = f"{r.gap:>9.6g}" if price_end else f"{r.gap:>7.2f}"
            w(f"  {r.decision_session:%Y-%m-%d}  {r.effective_session:%Y-%m-%d}  {r.old_symbol:<6} "
              f"{r.new_symbol:<6} {r.old_volume:>9,.0f} {r.new_volume:>9,.0f} {gap}  "
              f"{r.days_before_expiry:>11}  {r.reason}")

        # roll jump check (main only): a roll bar is the first bar of a
        # session, so compare it with first bars of non-roll sessions.
        adj = front.close + front.adj_offset
        raw_move = front.close.pct_change() * 100
        adj_move = (adj.pct_change() * 100).abs()
        first = ~front.session_date.duplicated() & (front.index > 0)
        at = front.is_roll & (front.index > 0)
        # Most rolls start on a Sunday open (after the weekend), so compare
        # each with non-roll session opens on the same Chicago weekday.
        wd = front.ts_chicago.dt.day_of_week
        ref = {d: adj_move[first & ~at & (wd == d)] for d in wd[at].unique()}
        pct = pd.Series({i: (ref[wd[i]] < adj_move[i]).mean() * 100 for i in front.index[at]})
        w(f"\n-- Jumps at roll bars (main, {int(at.sum())} rolls) vs non-roll session "
          f"opens on the same weekday --")
        if not price_end:
            w(f"Back-adjusted |move| at roll bars: max {adj_move[at].max():.2f}%")
        w(f"Percentile among same-weekday non-roll opens: median {pct.median():.0f}, "
          f"max {pct.max():.1f}")
        big = pct[pct > 99]
        if price_end:
            big = big[front.session_date[big.index] <= pd.Timestamp(price_end)]
        w(f"Roll bars above the 99th percentile: {len(big)}")
        for i in big.index:
            r = front.loc[i]
            w(f"    {r.ts_chicago:%Y-%m-%d %a %H:%M} CT {r.symbol}: raw {raw_move[i]:+.2f}%, "
              f"adjusted {adj_move[i]:.2f}%")

        g = front[~front.excluded]
        w(f"\n-- Unexpected missing minutes (main, non-excluded): {int((g.gap_before > 0).sum()):,} bars "
          f"follow a gap, {int(g.gap_before.sum()):,} minutes total")
        top = g.nlargest(8, "gap_before")
        for r in top.itertuples():
            w(f"    {r.gap_before:>5} min before {r.ts_chicago:%Y-%m-%d %a %H:%M} CT  {r.symbol}")

        w(f"\n-- Daily close check (main): front close of the bar ending 15:00 CT --")
        for day in check_days:
            row = front[(front.ts_chicago.dt.strftime("%Y-%m-%d %H:%M") == f"{day} 14:59")]
            if len(row):
                r = row.iloc[0]
                w(f"    {day} {r.symbol}: " + (f"{r.close:.6g}" if price_end else f"{r.close:.2f}"))
            else:
                w(f"    {day}: no 14:59 CT bar")

    res, ((_, _, sess), (_, _, hsess)) = next(iter(results.values()))
    allsess = pd.concat([sess, hsess])
    w(f"\n================ SESSIONS ({calendar_name}) ================")
    w(f"Status counts: {allsess.status.value_counts().to_dict()}")
    ex = allsess[allsess.excluded]
    w(f"Excluded sessions: {len(ex)}")
    for r in ex.itertuples():
        w(f"    {r.session_date:%Y-%m-%d %a}  {r.excluded_reason}")
    w("\nHolidays and early closes (non-excluded, status != normal):")
    w(f"  {'session':<15} {'status':<22} {'closed min':>10}  first/last front bar (CT)")
    odd = allsess[(~allsess.excluded) & (allsess.status != "normal")]
    for r in odd.itertuples():
        fb = f"{r.first_bar_ct:%H:%M} / {r.last_bar_ct:%H:%M}" if r.bars else "no bars"
        w(f"  {r.session_date:%Y-%m-%d %a}  {r.status:<22} {r.closure_minutes:>10}  {fb}")
    return "\n".join(out)


def main(markets: list[str]) -> None:
    results = run(markets)
    eq = {m: r for m, r in results.items() if m in EQUITY}
    if eq:
        text = report(eq, Config.load())
        (PROCESSED / "pipeline_report.txt").write_text(text, encoding="utf-8")
        print(text)
    for m, r in results.items():
        if m in EQUITY:
            continue
        text = report({m: r}, Config.load(market=m), roll_year=2012, price_end="2015-12-31",
                      check_days=("2010-12-31", "2012-06-29", "2013-06-20", "2015-01-15", "2015-08-24"),
                      calendar_name=f"{m.upper()} own calendar")
        (PROCESSED / f"pipeline_report_{m}.txt").write_text(text, encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main(sys.argv[1:] or ["es", "nq"])
