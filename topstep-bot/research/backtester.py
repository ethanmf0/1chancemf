"""Bar-by-bar backtester (Step 5). Built so it cannot flatter a strategy.

Rules (each has a test in tests/test_backtester.py):
  * The strategy sees bars up to and including the current one only. Orders
    fill at the NEXT bar's open, never the signal bar's close.
  * Slippage (default 1 tick per side, against you) on market and stop fills.
    Target (limit) fills have no slippage but need price to trade THROUGH the
    target by 1 tick; they fill at the target price.
  * Fees per contract per side from config/contracts.yaml.
  * Limit entries (Signal order_type "limit") fill only when a later bar
    trades THROUGH the limit by 1 tick, at the limit price exactly, with no
    entry slippage. On the fill bar only the stop is checked (a target cannot
    fill there). A resting order is cancelled at expiry, at the cutoff, at a
    data gap > max_fill_gap_minutes and at the session end.
  * Stop and target in the same bar: the stop counts first.
  * Stop gapped through: fills at the bar open (worse than the stop), plus
    slippage.
  * Forced flat at flat_time_ct (default 15:00 CT), and 5 minutes before the
    close on early-close sessions. No entries from that time on.
  * No position, and no pending order, survives a session end, so nothing is
    held across a contract roll. A contract change inside a session raises.
  * Excluded sessions are dropped before the run: no calls, no trades.
  * Only data/processed/<market>_1m_front.parquet for a configured market.
    Holdout (2023+) is refused.
  * P&L uses raw prices. Indicators get point-in-time back-adjusted prices.

Usage:
    python -m research.backtester --market nq --strategy example_dummy --seed 1
"""
from __future__ import annotations

import argparse
import ast
import csv
import importlib
import inspect
import json
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from strategies.base import BarContext, Signal, Strategy  # noqa: E402

CHICAGO = ZoneInfo("America/Chicago")
PROCESSED = ROOT / "data" / "processed"
RESULTS = ROOT / "results" / "backtests"
JOURNAL_CSV = ROOT / "journal" / "backtest_runs.csv"
VERSION = "1.0.0"

_ENTRY, _EXIT = 0, 1


class HoldoutError(RuntimeError):
    """Raised when anything touches the final holdout data."""


# ---------------------------------------------------------------- config

@dataclass
class ContractSpec:
    name: str
    root: str
    tick_size: float
    point_value: float
    fee_per_side: float

    @property
    def tick_value(self) -> float:
        return self.tick_size * self.point_value


@dataclass
class EngineConfig:
    slippage_ticks: int = 1
    flat_time_ct: str = "15:00"
    early_close_buffer_min: int = 5
    max_fill_gap_min: int = 15
    holdout_start: str = "2023-01-01"
    fees_verified: str | None = None  # date fees were checked; None = placeholder


def load_yaml(name: str) -> dict:
    with open(ROOT / "config" / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_contract(name: str) -> ContractSpec:
    c = load_yaml("contracts.yaml")["contracts"]
    if name not in c:
        raise ValueError(f"unknown contract {name!r}; have {sorted(c)}")
    s = c[name]
    return ContractSpec(name, s["root"], float(s["tick_size"]),
                        float(s["point_value"]), float(s["fee_per_side"]))


def default_engine_config() -> EngineConfig:
    b = load_yaml("contracts.yaml")["backtest"]
    return EngineConfig(
        slippage_ticks=int(b["slippage_ticks_per_side"]),
        flat_time_ct=str(b["flat_time_ct"]),
        early_close_buffer_min=int(b["early_close_buffer_minutes"]),
        max_fill_gap_min=int(b["max_fill_gap_minutes"]),
        holdout_start=str(load_yaml("sessions.yaml")["holdout_start"]),
        fees_verified=(None if b.get("fees_verified") is None
                       else str(b["fees_verified"])),
    )


# ---------------------------------------------------------------- data

BAR_COLUMNS = ["ts_utc", "ts_chicago", "session_date", "open", "high", "low",
               "close", "volume", "instrument_id", "is_roll", "adj_offset",
               "excluded"]


def tradable_contracts() -> dict:
    """market -> TopstepX contract name, for every configured market."""
    c = load_yaml("contracts.yaml")
    return {**c["default_contract"], **(c.get("new_market_contract") or {})}


def markets() -> tuple:
    return tuple(tradable_contracts())


# Research units (owner decision A, Task 3 review 2026-12-05). Markets of
# `new_market_contract` are converted once, at load, to
#     research price = quoted price / tradable tick x 0.25
# so every grid is exact and ES/NQ, the engine and the fill rules are
# untouched. $ P&L is unchanged: point value = tick value / 0.25.
RESEARCH_TICK = 0.25
PRICE_COLUMNS = ("open", "high", "low", "close")
# 6E trades in half M6E ticks (0.00005). Decision A: open and close to the
# nearest grid price (an exact half: to the even tick), high up, low down, so
# the bar stays valid and stops are conservative. Any other market raises.
HALF_TICK_ROUNDING = {"6e": {"open": np.round, "close": np.round, "high": np.ceil, "low": np.floor}}


def _quoted_tick(market: str) -> float | None:
    """Tradable tick in quoted units for a converted market, else None."""
    name = (load_yaml("contracts.yaml").get("new_market_contract") or {}).get(market)
    return None if name is None else load_contract(name).tick_size


def to_research(bars: pd.DataFrame, market: str) -> pd.DataFrame:
    """Bars in research units (ES/NQ: returned as they are). A price off the
    tradable grid raises, except 6E (HALF_TICK_ROUNDING). adj_offset (a
    difference, possibly between grid points) is scaled, not rounded."""
    tick = _quoted_tick(market)
    if tick is None:
        return bars
    out = bars.copy()
    for k in PRICE_COLUMNS:
        n = np.round(out[k].to_numpy(float) / tick, 6)      # removes float noise only
        if market in HALF_TICK_ROUNDING:
            n = HALF_TICK_ROUNDING[market][k](n)
        elif len(n) and (n != np.round(n)).any():
            raise ValueError(f"{market}: {k} price off the tradable grid {tick:g}")
        out[k] = n * RESEARCH_TICK
    if "adj_offset" in out:
        out["adj_offset"] = np.round(out["adj_offset"].to_numpy(float) / tick, 6) * RESEARCH_TICK
    return out


def to_quoted(price, market: str):
    """Research price(s) back to quoted units (reports print quoted prices)."""
    tick = _quoted_tick(market)
    return price if tick is None else np.asarray(price, float) / RESEARCH_TICK * tick


def research_contract(name: str) -> ContractSpec:
    """The spec to use WITH LOADED RESEARCH BARS. ES/NQ contracts as
    configured; a converted market's tradable contract gets tick 0.25 and
    point value tick value / 0.25 (same tick value and fee)."""
    spec = load_contract(name)
    market = spec.root.lower()
    traded = (load_yaml("contracts.yaml").get("new_market_contract") or {})
    if market not in traded:
        return spec
    if traded[market] != name:
        raise ValueError(f"{market} research bars are in {traded[market]} ticks; "
                         f"{name} cannot be used with them")
    return ContractSpec(name, spec.root, RESEARCH_TICK, spec.tick_value / RESEARCH_TICK,
                        spec.fee_per_side)


def market_tick_value(market: str) -> float:
    """$ per tick of the market's tradable contract."""
    return load_contract(tradable_contracts()[market]).tick_value


def check_market(market: str) -> None:
    if market not in markets():
        raise ValueError(f"market must be one of {markets()}, got {market!r}")


def load_market(market: str, start: str | None = None, end: str | None = None,
                holdout_start: str = "2023-01-01"):
    """Load ONLY {market}_1m_front.parquet (never *_holdout)."""
    check_market(market)
    bars_path = PROCESSED / f"{market}_1m_front.parquet"
    sess_path = PROCESSED / f"{market}_sessions.parquet"
    for p in (bars_path, sess_path):
        if "holdout" in p.name:
            raise HoldoutError(f"refusing to load {p.name}")
    if end is not None and pd.Timestamp(end) >= pd.Timestamp(holdout_start):
        raise HoldoutError(f"end {end} is inside the holdout (>= {holdout_start})")
    bars = pd.read_parquet(bars_path, columns=BAR_COLUMNS)
    sessions = pd.read_parquet(sess_path)
    if start is not None:
        bars = bars[bars["session_date"] >= pd.Timestamp(start)]
    if end is not None:
        bars = bars[bars["session_date"] <= pd.Timestamp(end)]
    return to_research(bars.reset_index(drop=True), market), sessions


def _epoch_min(col: pd.Series) -> np.ndarray:
    naive = col.dt.tz_convert("UTC").dt.tz_localize(None)
    return naive.to_numpy().astype("datetime64[m]").astype(np.int64)


def _local_minute_to_epoch(day: pd.Timestamp, minute_of_day: int) -> int:
    d = day.to_pydatetime().replace(
        hour=minute_of_day // 60, minute=minute_of_day % 60, tzinfo=CHICAGO)
    return int(d.timestamp() // 60)


@dataclass
class Prepared:
    arrays: dict
    ts_min: np.ndarray
    ct_min: np.ndarray
    offset: np.ndarray
    instrument: np.ndarray
    starts: list
    ends: list
    dates: list
    cutoffs: list
    excluded_sessions: int
    cutoff_kinds: list = field(default_factory=list)
    cutoff_ct: list = field(default_factory=list)   # cutoffs as Chicago minute of day


def prepare(bars: pd.DataFrame, sessions: pd.DataFrame | None,
            cfg: EngineConfig) -> Prepared:
    if bars.empty:
        raise ValueError("no bars")
    if bars["session_date"].max() >= pd.Timestamp(cfg.holdout_start):
        raise HoldoutError(
            f"bars reach {bars['session_date'].max().date()}, inside the "
            f"holdout (>= {cfg.holdout_start}). Backtests must not use it.")
    excl_sessions = int(bars.loc[bars["excluded"], "session_date"].nunique())
    b = bars.loc[~bars["excluded"]].reset_index(drop=True)
    if b.empty:
        raise ValueError("all sessions excluded")

    sd = b["session_date"].to_numpy().astype("datetime64[D]").astype(np.int64)
    cuts = np.flatnonzero(np.diff(sd) != 0) + 1
    starts = [0] + cuts.tolist()
    ends = cuts.tolist() + [len(b)]
    dates = [b["session_date"].iloc[s] for s in starts]

    ts_min = _epoch_min(b["ts_utc"])
    if (np.diff(ts_min) <= 0).any():
        raise ValueError("bar timestamps must be strictly increasing")
    ct_min = (b["ts_chicago"].dt.hour * 60 + b["ts_chicago"].dt.minute
              ).to_numpy().astype(np.int16)
    inst = b["instrument_id"].to_numpy()

    # A contract change is only allowed on a session's first bar (a roll).
    change = np.flatnonzero(inst[1:] != inst[:-1]) + 1
    bad = set(change.tolist()) - set(starts)
    if bad:
        raise ValueError(
            f"instrument_id changes inside a session at bar {min(bad)}: "
            "a position could straddle a roll")

    # Forced-flat time per session (UTC epoch minute).
    h, m = cfg.flat_time_ct.split(":")
    flat_min = int(h) * 60 + int(m)
    early = {}
    if sessions is not None and len(sessions):
        e = sessions[sessions["closed_at_end"]]
        for d, last in zip(e["session_date"], e["last_bar_ct"]):
            if pd.isna(last):  # closed session with no bars
                continue
            early[pd.Timestamp(d)] = int(pd.Timestamp(last).timestamp() // 60) + 1
    cutoffs, kinds = [], []
    for d in dates:
        c = _local_minute_to_epoch(pd.Timestamp(d), flat_min)
        kind = "flat_time"
        if pd.Timestamp(d) in early:
            ec = early[pd.Timestamp(d)] - cfg.early_close_buffer_min
            if ec < c:
                c, kind = ec, "early_close"
        cutoffs.append(c)
        kinds.append(kind)

    o = b["open"].to_numpy(dtype=np.float64)
    arrays = {
        "open": o,
        "high": b["high"].to_numpy(dtype=np.float64),
        "low": b["low"].to_numpy(dtype=np.float64),
        "close": b["close"].to_numpy(dtype=np.float64),
        "volume": b["volume"].to_numpy(),
        "adj_open": np.empty_like(o), "adj_high": np.empty_like(o),
        "adj_low": np.empty_like(o), "adj_close": np.empty_like(o),
    }
    return Prepared(arrays, ts_min, ct_min,
                    b["adj_offset"].to_numpy(dtype=np.float64), inst,
                    starts, ends, dates, cutoffs, excl_sessions, kinds,
                    cutoff_ct_minutes(cutoffs))


def cutoff_ct_minutes(cutoffs) -> list:
    """UTC epoch minutes -> Chicago minute of day (BarContext.cutoff_ct_minute).
    The one conversion used by the backtester and the replay broker."""
    if len(cutoffs) == 0:
        return []
    t = pd.to_datetime(np.asarray(cutoffs, dtype=np.int64) * 60, unit="s",
                       utc=True).tz_convert(CHICAGO)
    return (t.hour * 60 + t.minute).astype(int).tolist()


# ---------------------------------------------------------------- engine

class _Pos:
    __slots__ = ("side", "qty", "entry", "stop", "target", "tgt_trig",
                 "stop_ticks", "entry_min", "entry_j", "sig_min",
                 "slip_cost")


# ---------------------------------------------------------------- fill rules
# Pure functions shared by the engine below and by live/fake_broker.py, so the
# backtester and the replay broker cannot drift apart. Prices are floats, times
# are UTC epoch minutes, side is +1 (long) / -1 (short), slip is in price units.

def entry_fill(op: float, side: int, slip: float) -> float:
    """Market entry at the bar open, slippage against you."""
    return op + side * slip


def market_exit(op: float, side: int, slip: float) -> float:
    """Market exit (flat signal, session end), slippage against you."""
    return op - side * slip


def limit_fill(side: int, limit: float, hi: float, lo: float,
               tick: float) -> bool:
    """A resting limit entry fills in this bar only if price trades through
    it by one tick (a touch is not enough). The fill is the limit price."""
    if side > 0:
        return lo <= limit - tick + tick * 1e-6
    return hi >= limit + tick - tick * 1e-6


def expiry_epoch_min(session_date, ct_minute: int) -> int:
    """UTC epoch minute of a Chicago minute of day within a session: minutes
    from 17:00 on belong to the evening before session_date."""
    d = pd.Timestamp(session_date)
    if ct_minute >= 17 * 60:
        d -= pd.Timedelta(days=1)
    return _local_minute_to_epoch(d, int(ct_minute))


def bracket_prices(fill: float, side: int, stop_ticks: int,
                   target_ticks: int | None, tick: float):
    """(stop, target, target_trigger) measured from the FILL price. A target
    only fills when price trades through it by one tick (the trigger)."""
    stop = fill - side * stop_ticks * tick
    if target_ticks is None:
        return stop, None, None
    target = fill + side * target_ticks * tick
    return stop, target, target + side * tick


def entry_allowed(t: int, prev_t: int, cutoff: int, max_gap: int) -> bool:
    """An entry order fills only before the cutoff and not across a data gap."""
    return t < cutoff and t - prev_t <= max_gap


def cutoff_exit(t: int, cutoff: int, op: float, prev_close: float, side: int,
                slip: float, max_gap: int):
    """Forced flat at/after the cutoff: (price, reason, uses_previous_bar).
    Fills at the open of the first bar at/after the cutoff, or at the previous
    close when that bar comes after a gap longer than max_gap."""
    if t - cutoff <= max_gap:
        return op - side * slip, "cutoff", False
    return prev_close - side * slip, "cutoff_lastclose", True


def bar_exit(side: int, stop: float, target: float | None,
             trigger: float | None, op: float, hi: float, lo: float,
             slip: float):
    """Stop/target inside one bar: (exit_price | None, reason | None, worst).
    Stop first when both are hit; a stop that gaps through fills at the open;
    targets fill at the target price with no slippage. `worst` is the worst
    price the position saw in the bar (the stop fill when it is stopped)."""
    if side > 0:
        if lo <= stop:
            gap = op < stop
            px = (op if gap else stop) - slip
            return px, ("stop_gap" if gap else "stop"), px
        if trigger is not None and hi >= trigger:
            return target, "target", lo
        return None, None, lo
    if hi >= stop:
        gap = op > stop
        px = (op if gap else stop) + slip
        return px, ("stop_gap" if gap else "stop"), px
    if trigger is not None and lo <= trigger:
        return target, "target", hi
    return None, None, hi


def round_trip(entry: float, exit_px: float, side: int, qty: int, pv: float,
               fee_per_side: float):
    """(gross, fees, net) of a closed trade."""
    gross = (exit_px - entry) * side * qty * pv
    fees = fee_per_side * qty * 2
    return gross, fees, gross - fees


def update_adjusted(prep: "Prepared", a: int, e: int, basis):
    """Point-in-time back-adjustment for the session [a, e): current contract
    == raw price. Returns the new basis."""
    off_now = prep.offset[a]
    if basis is None or off_now != basis:
        lo_i = 0 if basis is not None else a
        basis = off_now
    else:
        lo_i = a
    sh = prep.offset[lo_i:e] - basis
    A = prep.arrays
    for k_raw, k_adj in (("open", "adj_open"), ("high", "adj_high"),
                         ("low", "adj_low"), ("close", "adj_close")):
        A[k_adj][lo_i:e] = A[k_raw][lo_i:e] + sh
    return basis


@dataclass
class Result:
    trades: pd.DataFrame
    daily: pd.DataFrame
    summary: dict
    counters: dict
    prep: Prepared


TRADE_COLS = ["session_date", "signal_bar_utc", "entry_utc", "exit_utc",
              "entry_ct", "exit_ct", "side", "contracts", "entry_price",
              "exit_price", "stop_price", "target_price", "exit_reason",
              "gross_pnl", "fees", "slippage_cost", "net_pnl", "risk_usd",
              "r_multiple", "entry_bar", "exit_bar"]


def run_backtest(bars: pd.DataFrame, sessions: pd.DataFrame | None,
                 strategy: Strategy, spec: ContractSpec,
                 cfg: EngineConfig | None = None) -> Result:
    cfg = cfg or default_engine_config()
    return run_prepared(prepare(bars, sessions, cfg), strategy, spec, cfg)


def run_prepared(prep: Prepared, strategy: Strategy, spec: ContractSpec,
                 cfg: EngineConfig) -> Result:
    """Run one strategy on data already passed through prepare().

    prepare() depends on flat time, early-close buffer and holdout only, not
    on slippage, fees or the strategy, so one Prepared can serve many runs
    (validation reuses it for the null runs, stress and sensitivity).
    """
    A = prep.arrays
    tick, pv, fee = spec.tick_size, spec.point_value, spec.fee_per_side
    slip = cfg.slippage_ticks * tick
    slip_usd = cfg.slippage_ticks * tick * pv
    max_gap = cfg.max_fill_gap_min

    ctx = BarContext(A, tick)
    on_bar = strategy.on_bar
    trades: list[tuple] = []
    daily: list[tuple] = []
    ignored = cancelled = 0
    basis = None
    pos: _Pos | None = None

    for s, (a, e, sdate, cutoff) in enumerate(
            zip(prep.starts, prep.ends, prep.dates, prep.cutoffs)):
        if pos is not None:  # cannot happen: positions are closed below
            raise RuntimeError("position carried across a session boundary")

        basis = update_adjusted(prep, a, e, basis)   # point-in-time adjusted prices

        strategy.on_session_start(sdate)
        ctx.session_date = sdate
        ctx.cutoff_ct_minute = prep.cutoff_ct[s]
        ctx.pos_side, ctx.pos_contracts, ctx.pos_entry = 0, 0, 0.0

        o = A["open"][a:e].tolist()
        h = A["high"][a:e].tolist()
        lw = A["low"][a:e].tolist()
        c = A["close"][a:e].tolist()
        tm = prep.ts_min[a:e].tolist()
        ct = prep.ct_min[a:e].tolist()
        m = e - a

        pending = None
        day_real = day_min = day_fees = 0.0
        day_trades = 0

        def close_pos(px, reason, kk, slipped):
            """Close `pos` at price px; return nothing, update day totals."""
            nonlocal pos, day_real, day_min, day_fees, day_trades
            p = pos
            gross, fees, net = round_trip(p.entry, px, p.side, p.qty, pv, fee)
            slc = p.slip_cost + (slip_usd * p.qty if slipped else 0.0)
            risk = p.stop_ticks * tick * pv * p.qty
            trades.append((sdate, p.sig_min, p.entry_min, tm[kk], p.side,
                           p.qty, p.entry, px, p.stop, p.target, reason,
                           gross, fees, slc, net, risk, net / risk,
                           p.entry_j, a + kk))
            day_real += gross - fee * p.qty  # entry fee was taken at entry
            day_fees += fees
            day_trades += 1
            if day_real < day_min:
                day_min = day_real
            pos = None
            ctx.pos_side, ctx.pos_contracts, ctx.pos_entry = 0, 0, 0.0

        for k in range(m):
            t = tm[k]
            op = o[k]
            # 1. forced flat
            if pos is not None and t >= cutoff:
                px_c, why_c, prev_c = cutoff_exit(t, cutoff, op, c[k - 1],
                                                  pos.side, slip, max_gap)
                close_pos(px_c, why_c, k - 1 if prev_c else k, True)
                if pending is not None:
                    cancelled += 1
                    pending = None
            # 2. execute the order sent at an earlier bar's close
            limit_bar = False
            if pending is not None:
                if pending[0] == _ENTRY:
                    _, side, qty, st, tg, sigm, lim, last_k, until = pending
                    px = None
                    if (not entry_allowed(t, tm[k - 1], cutoff, max_gap)
                            or k > last_k or t >= until):
                        cancelled += 1
                        pending = None
                    elif lim is None:
                        px = entry_fill(op, side, slip)
                    elif limit_fill(side, lim, h[k], lw[k], tick):
                        px, limit_bar = lim, True
                    if px is not None:
                        p = _Pos()
                        p.side, p.qty, p.entry = side, qty, px
                        p.stop, p.target, p.tgt_trig = bracket_prices(
                            px, side, st, tg, tick)
                        p.stop_ticks = st
                        p.entry_min, p.entry_j, p.sig_min = t, a + k, sigm
                        p.slip_cost = 0.0 if limit_bar else slip_usd * qty
                        pos = p
                        day_real -= fee * qty
                        ctx.pos_side, ctx.pos_contracts = side, qty
                        ctx.pos_entry = px
                        pending = None
                else:  # flat signal
                    if pos is not None:
                        close_pos(market_exit(op, pos.side, slip), "signal", k, True)
                    pending = None
            # 3. stop / target inside this bar (stop first)
            if pos is not None:
                hi, lo = h[k], lw[k]
                side = pos.side
                if limit_bar:
                    # The open came before the fill: no gap fill at the open,
                    # and no target (the bar's high/low order is unknown).
                    px_x, why_x, worst = bar_exit(side, pos.stop, None, None,
                                                  pos.entry, hi, lo, slip)
                else:
                    px_x, why_x, worst = bar_exit(side, pos.stop, pos.target,
                                                  pos.tgt_trig, op, hi, lo, slip)
                cand = day_real + (worst - pos.entry) * side * pos.qty * pv
                if cand < day_min:
                    day_min = cand
                if px_x is not None:
                    close_pos(px_x, why_x, k, why_x != "target")
            # 4. strategy decision at this bar's close
            ctx.n = a + k + 1
            ctx.ct_minute = ct[k]
            ctx.ts_min = t
            sig = on_bar(ctx)
            if sig is not None:
                sd_ = sig.side
                if sd_ == "flat":
                    if pos is not None:
                        pending = (_EXIT,)
                    else:
                        ignored += 1
                elif sd_ == "cancel":
                    if pending is not None and pending[0] == _ENTRY:
                        cancelled += 1
                        pending = None
                    else:
                        ignored += 1
                elif sd_ == "buy" or sd_ == "sell":
                    if (sig.stop_ticks is None or sig.stop_ticks <= 0
                            or int(sig.stop_ticks) != sig.stop_ticks):
                        raise ValueError(
                            "entry signal needs a positive integer "
                            f"stop_ticks, got {sig.stop_ticks!r}")
                    if sig.contracts < 1 or int(sig.contracts) != sig.contracts:
                        raise ValueError(f"bad contracts {sig.contracts!r}")
                    if (sig.target_ticks is not None
                            and (sig.target_ticks <= 0
                                 or int(sig.target_ticks) != sig.target_ticks)):
                        raise ValueError(f"bad target_ticks {sig.target_ticks!r}")
                    lim, last_k, until = _entry_terms(sig, k, sdate, tick)
                    if pos is not None:
                        ignored += 1
                    else:   # replaces any resting entry order
                        pending = (_ENTRY, 1 if sd_ == "buy" else -1,
                                   int(sig.contracts), int(sig.stop_ticks),
                                   None if sig.target_ticks is None
                                   else int(sig.target_ticks), t,
                                   lim, last_k, until)
                else:
                    raise ValueError(f"unknown signal side {sd_!r}")
        # end of session: nothing may be carried (roll safety)
        if pending is not None:
            cancelled += 1
        if pos is not None:
            close_pos(market_exit(c[m - 1], pos.side, slip), "cutoff_lastclose",
                      m - 1, True)
        daily.append((sdate, day_real, day_trades, day_fees, day_min))

    return _build_result(trades, daily, prep, spec, cfg, strategy,
                         {"ignored_signals": ignored, "cancelled_orders": cancelled})


def _entry_terms(sig: Signal, k: int, sdate, tick: float):
    """(limit price or None, last local bar that may fill, epoch minute at
    which the order has expired) for an entry signal sent at local bar k."""
    if sig.order_type == "market":
        if (sig.limit_price is not None or sig.expiry_bars is not None
                or sig.expiry_ct is not None):
            raise ValueError("limit_price / expiry need order_type 'limit'")
        return None, k + 1, np.inf
    if sig.order_type != "limit":
        raise ValueError(f"unknown order_type {sig.order_type!r}")
    lp = sig.limit_price
    if lp is None or not np.isfinite(lp) or abs(lp / tick - round(lp / tick)) > 1e-6:
        raise ValueError(f"limit_price must be on the tick grid, got {lp!r}")
    n = sig.expiry_bars
    if n is not None and (n < 1 or int(n) != n):
        raise ValueError(f"bad expiry_bars {n!r}")
    m = sig.expiry_ct
    if m is not None and (not 0 <= m < 1440 or int(m) != m):
        raise ValueError(f"bad expiry_ct {m!r}")
    return (float(lp), np.inf if n is None else k + int(n),
            np.inf if m is None else expiry_epoch_min(sdate, m))


def _build_result(trades, daily, prep, spec, cfg, strategy, counters) -> Result:
    cols = ["session_date", "signal_min", "entry_min", "exit_min", "side",
            "contracts", "entry_price", "exit_price", "stop_price",
            "target_price", "exit_reason", "gross_pnl", "fees",
            "slippage_cost", "net_pnl", "risk_usd", "r_multiple",
            "entry_bar", "exit_bar"]
    t = pd.DataFrame(trades, columns=cols)

    def utc(col):
        return pd.to_datetime(t[col].to_numpy().astype("int64") * 60,
                              unit="s", utc=True)
    out = pd.DataFrame({"session_date": t["session_date"]})
    out["signal_bar_utc"] = utc("signal_min")
    out["entry_utc"] = utc("entry_min")
    out["exit_utc"] = utc("exit_min")
    out["entry_ct"] = out["entry_utc"].dt.tz_convert(CHICAGO)
    out["exit_ct"] = out["exit_utc"].dt.tz_convert(CHICAGO)
    for col in cols[4:]:
        out[col] = t[col]
    out["side"] = out["side"].map({1: "long", -1: "short"})
    out = out[TRADE_COLS]
    d = pd.DataFrame(daily, columns=["session_date", "net_pnl", "trades",
                                     "fees", "min_intraday_pnl"])
    summary = summarize(out, d, spec, cfg, strategy, prep)
    return Result(out, d, summary, counters, prep)


def summarize(trades: pd.DataFrame, daily: pd.DataFrame, spec: ContractSpec,
              cfg: EngineConfig, strategy: Strategy, prep: Prepared) -> dict:
    n = len(trades)
    net = trades["net_pnl"]
    wins, losses = net[net > 0], net[net < 0]
    eq = daily["net_pnl"].cumsum()
    dd = float((eq.cummax().clip(lower=0) - eq).max()) if len(eq) else 0.0
    gl = -losses.sum()
    return {
        "backtester_version": VERSION,
        "strategy": strategy.name, "strategy_version": strategy.version,
        "strategy_params": strategy.params(),
        "contract": spec.name, "tick_size": spec.tick_size,
        "point_value": spec.point_value, "fee_per_side": spec.fee_per_side,
        "fees_unverified": cfg.fees_verified is None,
        "fees_verified": cfg.fees_verified,
        "slippage_ticks_per_side": cfg.slippage_ticks,
        "flat_time_ct": cfg.flat_time_ct,
        "first_session": str(prep.dates[0].date()),
        "last_session": str(prep.dates[-1].date()),
        "sessions_run": len(daily), "sessions_excluded": prep.excluded_sessions,
        "trades": n,
        "net_profit": float(net.sum()),
        "gross_profit": float(trades["gross_pnl"].sum()),
        "fees": float(trades["fees"].sum()),
        "slippage_cost": float(trades["slippage_cost"].sum()),
        "win_rate": float((net > 0).mean()) if n else None,
        "avg_win": float(wins.mean()) if len(wins) else None,
        "avg_loss": float(losses.mean()) if len(losses) else None,
        "profit_factor": float(wins.sum() / gl) if gl > 0 else None,
        "expectancy_usd": float(net.mean()) if n else None,
        "expectancy_r": float(trades["r_multiple"].mean()) if n else None,
        "max_drawdown": dd,
        "worst_day": float(daily["net_pnl"].min()) if len(daily) else None,
        "worst_intraday": float(daily["min_intraday_pnl"].min()) if len(daily) else None,
    }


# ---------------------------------------------------------------- output

def git_state() -> tuple[str, bool]:
    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                              cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
        dirty = bool(subprocess.run(
            ["git", "status", "--porcelain", "--", "research", "strategies",
             "config"], cwd=ROOT, capture_output=True, text=True,
            check=True).stdout.strip())
        return head, dirty
    except (OSError, subprocess.CalledProcessError):
        return "unknown", True


JOURNAL_FIELDS = ["run_id", "run_utc", "strategy", "strategy_version",
                  "backtester_version", "market", "contract", "first_session",
                  "last_session", "seed", "params", "slippage_ticks",
                  "fee_per_side", "fees_unverified", "flat_time_ct",
                  "code_commit", "code_dirty", "trades", "net_profit",
                  "profit_factor", "max_drawdown", "runtime_s"]


def append_journal(row: dict, path: Path = JOURNAL_CSV) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists() or path.stat().st_size == 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=JOURNAL_FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in JOURNAL_FIELDS})


def write_inspect(res: Result, path: Path, n: int, seed: int = 0,
                  context: int = 10) -> None:
    """Print n random trades with the surrounding raw bars."""
    A, p = res.prep.arrays, res.prep
    tr = res.trades
    lines = []
    if len(tr) == 0:
        path.write_text("no trades\n", encoding="utf-8")
        return
    pick = np.random.default_rng(seed).choice(len(tr), size=min(n, len(tr)),
                                              replace=False)
    for i in sorted(pick):
        t = tr.iloc[i]
        lo = max(0, int(t.entry_bar) - context)
        hi = min(len(A["open"]), int(t.exit_bar) + context + 1)
        lines.append(
            f"=== trade {i}: {t.side} x{t.contracts} entry {t.entry_price} "
            f"({t.entry_ct}) -> exit {t.exit_price} ({t.exit_ct}) "
            f"{t.exit_reason} stop {t.stop_price} target {t.target_price} "
            f"net {t.net_pnl:.2f}")
        for j in range(lo, hi):
            mark = ""
            if j == int(t.entry_bar):
                mark += " <-- ENTRY bar"
            if j == int(t.exit_bar):
                mark += " <-- EXIT bar"
            ts = pd.Timestamp(int(p.ts_min[j]) * 60, unit="s", tz="UTC"
                              ).tz_convert(CHICAGO)
            lines.append(f"{ts:%Y-%m-%d %H:%M}  O {A['open'][j]:.2f}  "
                         f"H {A['high'][j]:.2f}  L {A['low'][j]:.2f}  "
                         f"C {A['close'][j]:.2f}{mark}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def fmt_summary(run_id: str, s: dict, res: Result, runtime: float) -> str:
    fee_note = ("WARNING fees are VERIFY placeholders" if s["fees_unverified"]
                else f"fees verified {s['fees_verified']}")
    f = lambda v, p="{:,.2f}": "n/a" if v is None else p.format(v)
    return "\n".join([
        f"{run_id} | {s['first_session']}..{s['last_session']} | "
        f"{s['sessions_run']} sessions ({s['sessions_excluded']} excluded)",
        f"trades {s['trades']} | win rate {f(s['win_rate'] and s['win_rate'] * 100, '{:.1f}%')}"
        f" | profit factor {f(s['profit_factor'])}",
        f"net ${f(s['net_profit'])} | gross ${f(s['gross_profit'])} | "
        f"fees ${f(s['fees'])} | slippage ${f(s['slippage_cost'])}",
        f"expectancy ${f(s['expectancy_usd'])} / {f(s['expectancy_r'])}R | "
        f"avg win ${f(s['avg_win'])} | avg loss ${f(s['avg_loss'])}",
        f"max drawdown ${f(s['max_drawdown'])} | worst day ${f(s['worst_day'])}"
        f" | worst intraday ${f(s['worst_intraday'])}",
        f"{fee_note} (${s['fee_per_side']}/side "
        f"{s['contract']}) | ignored signals {res.counters['ignored_signals']}"
        f" | cancelled orders {res.counters['cancelled_orders']}"
        f" | runtime {runtime:.1f}s",
    ])


def load_strategy(name: str, seed: int | None, params: dict) -> Strategy:
    mod = importlib.import_module(f"strategies.{name}")
    classes = [c for _, c in inspect.getmembers(mod, inspect.isclass)
               if issubclass(c, Strategy) and c is not Strategy
               and c.__module__ == mod.__name__]
    if len(classes) != 1:
        raise ValueError(f"strategies/{name}.py must define exactly one Strategy")
    cls = classes[0]
    kw = dict(params)
    if seed is not None and "seed" in inspect.signature(cls.__init__).parameters:
        kw["seed"] = seed
    return cls(**kw)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--market", required=True, choices=list(markets()))
    ap.add_argument("--contract", help="default: MES for es, MNQ for nq")
    ap.add_argument("--strategy", required=True)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--param", action="append", default=[],
                    help="strategy parameter key=value (repeatable)")
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--slippage-ticks", type=int)
    ap.add_argument("--flat-time")
    ap.add_argument("--inspect", type=int, default=0,
                    help="write N random trades with surrounding bars")
    a = ap.parse_args(argv)

    cfg = default_engine_config()
    if a.slippage_ticks is not None:
        cfg.slippage_ticks = a.slippage_ticks
    if a.flat_time:
        cfg.flat_time_ct = a.flat_time
    cname = a.contract or tradable_contracts()[a.market]
    spec = research_contract(cname)
    if spec.root.lower() != a.market:
        raise SystemExit(f"{cname} does not trade on market {a.market}")
    params = {}
    for kv in a.param:
        k, v = kv.split("=", 1)
        params[k] = ast.literal_eval(v)
    strategy = load_strategy(a.strategy, a.seed, params)

    t0 = time.perf_counter()
    bars, sessions = load_market(a.market, a.start, a.end, cfg.holdout_start)
    res = run_backtest(bars, sessions, strategy, spec, cfg)
    runtime = time.perf_counter() - t0

    now = datetime.now(timezone.utc)
    run_id = (f"{now:%Y%m%d-%H%M%S}_{strategy.name}_{a.market}_{spec.name}"
              f"_s{a.seed if a.seed is not None else 'na'}")
    out = RESULTS / run_id
    out.mkdir(parents=True, exist_ok=True)
    res.trades.to_csv(out / "trades.csv", index=False)
    res.daily.to_csv(out / "daily.csv", index=False)
    summary = dict(res.summary, run_id=run_id, market=a.market, seed=a.seed,
                   counters=res.counters, runtime_s=round(runtime, 2))
    (out / "summary.json").write_text(json.dumps(summary, indent=2),
                                      encoding="utf-8")
    if a.inspect:
        write_inspect(res, out / "inspect.txt", a.inspect)

    commit, dirty = git_state()
    append_journal({
        "run_id": run_id, "run_utc": now.isoformat(timespec="seconds"),
        "strategy": strategy.name, "strategy_version": strategy.version,
        "backtester_version": VERSION, "market": a.market,
        "contract": spec.name, "first_session": summary["first_session"],
        "last_session": summary["last_session"], "seed": a.seed,
        "params": json.dumps(strategy.params(), sort_keys=True),
        "slippage_ticks": cfg.slippage_ticks, "fee_per_side": spec.fee_per_side,
        "fees_unverified": summary["fees_unverified"],
        "flat_time_ct": cfg.flat_time_ct,
        "code_commit": commit, "code_dirty": dirty,
        "trades": summary["trades"], "net_profit": round(summary["net_profit"], 2),
        "profit_factor": "" if summary["profit_factor"] is None
        else round(summary["profit_factor"], 4),
        "max_drawdown": round(summary["max_drawdown"], 2),
        "runtime_s": round(runtime, 2),
    })
    print(fmt_summary(run_id, summary, res, runtime))
    print(f"files: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
