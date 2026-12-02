"""Shared synthetic data and strategies for the live-system tests."""
import numpy as np
import pandas as pd

from live import risk_manager as rm
from live import run_bot as rb
from research import backtester as bt
from strategies.base import Signal, Strategy

CT = "America/Chicago"
SPEC = bt.load_contract("MNQ")
ENG = bt.default_engine_config()
RISK = rm.load_risk_config()
FIRST_BARS = 120


def frame(ts, o, h, l, c, session):
    return pd.DataFrame({
        "ts_utc": ts.tz_convert("UTC"), "ts_chicago": ts,
        "session_date": pd.Timestamp(session), "open": o, "high": h, "low": l,
        "close": c, "volume": 10, "instrument_id": 1, "is_roll": False,
        "adj_offset": 0.0, "excluded": False})


def bars_from_prices(prices, session="2015-03-02", start="2015-03-02 09:00",
                     wiggle=0.25, start_price=None):
    """One bar per price: open = previous close, close = price."""
    ts = pd.date_range(start, periods=len(prices), freq="min", tz=CT)
    c = np.array(prices, dtype=float)
    o = np.concatenate([[c[0] if start_price is None else start_price], c[:-1]])
    return frame(ts, o, np.maximum(o, c) + wiggle, np.minimum(o, c) - wiggle, c, session)


def synth(dates, n_bars=121, seed=42, edge=True):
    """Bars 09:00-11:00 CT per date. A random walk; with edge=True the 10:00
    bar always rises exactly 5 ticks."""
    rng = np.random.default_rng(seed)
    out, px = [], 100.0
    for d in dates:
        ts = pd.date_range(f"{d:%Y-%m-%d} 09:00", periods=n_bars, freq="min", tz=CT)
        o, c = np.empty(n_bars), np.empty(n_bars)
        for i in range(n_bars):
            o[i] = px
            step = (1.25 if edge and ts[i].hour == 10 and ts[i].minute == 0
                    else round(float(rng.normal(0, 0.25)) * 4) / 4)
            c[i] = o[i] + step
            px = c[i]
        hi = np.maximum(o, c) + np.round(rng.uniform(0, 0.5, n_bars) * 4) / 4
        lo = np.minimum(o, c) - np.round(rng.uniform(0, 0.5, n_bars) * 4) / 4
        out.append(frame(ts, o, hi, lo, c, d.date()))
    return pd.concat(out, ignore_index=True)


class Edge(Strategy):
    """Buys at the 09:59 CT close, exits one bar later."""
    name, version = "edge", "1.0.0"

    def params(self):
        return {}

    def on_bar(self, ctx):
        if ctx.pos_side != 0:
            return Signal("flat")
        if ctx.ct_minute == 9 * 60 + 59:
            return Signal("buy", 1, 40)


class AlwaysBuy(Strategy):
    """Signals a buy on EVERY bar, in a position or not (stress for the risk
    manager's one-position rule)."""
    name, version = "alwaysbuy", "1.0.0"

    def __init__(self, stop_ticks=4000, target_ticks=None):
        self.stop_ticks, self.target_ticks = stop_ticks, target_ticks

    def on_bar(self, ctx):
        return Signal("buy", 1, self.stop_ticks, self.target_ticks)


class BuyOnce(Strategy):
    """One buy at the given global bar index, with a very wide stop."""
    name, version = "buyonce", "1.0.0"

    def __init__(self, at=5, stop_ticks=4000, target_ticks=None):
        self.at, self.stop_ticks, self.target_ticks = at, stop_ticks, target_ticks

    def on_bar(self, ctx):
        if ctx.n - 1 == self.at and ctx.pos_side == 0:
            return Signal("buy", 1, self.stop_ticks, self.target_ticks)


def world(bars, strategy, cfg=None, faults=None, mode="combine", out_dir=None,
          stop_file=None, sessions=None, **kw):
    """FakeBroker + Bot over synthetic bars."""
    return rb.build_replay(bars, sessions, strategy, SPEC, ENG, cfg or RISK,
                           out_dir=out_dir, mode=mode, faults=faults,
                           stop_file=stop_file, **kw)


def step(broker, bot, info, k):
    """One bar of the replay loop (what run_replay does)."""
    broker.begin_bar(k)
    bot.pre_open(info, broker._tm[k])
    if bot.stopped:
        return None
    broker.fill_open_orders()
    broker.process_bar()
    bar = broker.end_bar()
    bot.on_bar_close(bar, info)
    return bar
