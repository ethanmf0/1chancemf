"""Tests for research/delay.py (validation gate G7). Synthetic, hand-checkable."""
import numpy as np
import pandas as pd
import pytest

from research import backtester as bt
from research.delay import DelayedSignals
from strategies.base import Signal, Strategy

CT = "America/Chicago"
SPEC = bt.ContractSpec("T", "NQ", 0.25, 20.0, 2.5)
ENG = bt.default_engine_config()        # 1 tick slippage per side


def bars(dates, n=10, start="09:00"):
    """n one-minute bars per date. Opens rise 1 point per bar (100, 101, ...),
    close = open + 0.5, high/low +-0.75: no 40-tick stop is ever touched."""
    frames = []
    for d in dates:
        t = pd.date_range(f"{d} {start}", periods=n, freq="min", tz=CT)
        o = 100.0 + np.arange(n)
        frames.append(pd.DataFrame({
            "ts_utc": t.tz_convert("UTC"), "ts_chicago": t,
            "session_date": pd.Timestamp(d), "open": o, "high": o + 0.75,
            "low": o - 0.75, "close": o + 0.5, "volume": 1, "instrument_id": 1,
            "is_roll": False, "adj_offset": 0.0, "excluded": False}))
    return pd.concat(frames, ignore_index=True)


class Script(Strategy):
    """Sends fixed signals at fixed Chicago minutes."""
    name, version = "script", "1.0.0"

    def __init__(self, plan):
        self.plan = plan            # {ct_minute: Signal}
        self.sessions = 0

    def on_session_start(self, session_date):
        self.sessions += 1

    def on_bar(self, ctx):
        return self.plan.get(ctx.ct_minute)


def m(hh, mm):
    return hh * 60 + mm


def run(strategy, b):
    return bt.run_backtest(b, None, strategy, SPEC, ENG).trades


def test_entry_and_flat_fill_one_bar_later_with_the_same_stop_and_target():
    plan = {m(9, 2): Signal("buy", 1, 40, 80), m(9, 5): Signal("flat")}
    b = bars(["2019-01-02"])
    base = run(Script(plan), b)
    late = run(DelayedSignals(Script(plan), 1), b)
    assert len(base) == len(late) == 1
    t0, t1 = base.iloc[0], late.iloc[0]
    # signal at bar 2: base fills at the open of bar 3, delayed at bar 4
    assert (t0.entry_bar, t1.entry_bar) == (3, 4)
    assert t0.entry_price == 103.25 and t1.entry_price == 104.25    # open + 1 tick
    # flat at bar 5: base exits at the open of bar 6, delayed at bar 7
    assert (t0.exit_bar, t1.exit_bar) == (6, 7)
    assert t0.exit_price == 105.75 and t1.exit_price == 106.75      # open - 1 tick
    assert t0.exit_reason == t1.exit_reason == "signal"
    # stop / target are the same tick distances from the (different) fill
    for t in (t0, t1):
        assert t.entry_price - t.stop_price == pytest.approx(40 * 0.25)
        assert t.target_price - t.entry_price == pytest.approx(80 * 0.25)


def test_two_bar_delay_fills_two_bars_later():
    plan = {m(9, 2): Signal("buy", 1, 40), m(9, 5): Signal("flat")}
    t = run(DelayedSignals(Script(plan), 2), bars(["2019-01-02"])).iloc[0]
    assert (t.entry_bar, t.exit_bar) == (5, 8)


def test_signal_on_the_last_bar_is_dropped_counted_and_not_carried():
    # 10 bars per session: 09:09 is the last bar. Its delayed release would
    # land in the next session; the wrapper must drop it at session start.
    plan = {m(9, 9): Signal("buy", 1, 40)}
    inner = Script(plan)
    w = DelayedSignals(inner, 1)
    t = run(w, bars(["2019-01-02", "2019-01-03", "2019-01-04"]))
    assert len(t) == 0
    assert inner.sessions == 3                  # session starts are forwarded
    assert w.sent == 3 and w.released == 0
    assert w.dropped == 2                       # dropped at the 2nd and 3rd session start
    assert w.dropped_total() == 3               # plus the one left after the last session
    assert w.sent == w.released + w.dropped_total()


def test_every_signal_is_returned_once_in_order_or_dropped():
    sigs = [Signal("buy", 1, 4), None, Signal("flat"), Signal("sell", 1, 4),
            None, Signal("buy", 1, 9)]

    class Seq(Strategy):
        name, version = "seq", "1.0.0"

        def __init__(self):
            self.i = 0

        def on_bar(self, ctx):
            s = sigs[self.i]
            self.i += 1
            return s

    w = DelayedSignals(Seq(), 1)
    w.on_session_start(pd.Timestamp("2019-01-02"))
    out = [w.on_bar(None) for _ in sigs]
    assert out[0] is None
    assert all(a is b for a, b in zip(out[1:], sigs[:-1]))     # same objects, shifted
    assert w.dropped_total() == 1                              # the last buy is still queued
    w.on_session_start(pd.Timestamp("2019-01-03"))
    assert w.dropped == 1 and w.dropped_total() == 1
    assert w.sent == 4 and w.released == 3          # 4 real signals: 3 out, 1 dropped
    assert w.sent == w.released + w.dropped_total()


def test_params_name_and_bad_bars():
    w = DelayedSignals(Script({}), 1)
    assert (w.name, w.version) == ("script", "1.0.0")
    assert w.params() == {"delay_bars": 1}
    for bad in (0, -1, 1.5):
        with pytest.raises(ValueError):
            DelayedSignals(Script({}), bad)
