"""BarContext.cutoff_ct_minute: set by the backtester and by the replay bot
from the same Prepared.cutoff_ct, so both see the same value."""
import numpy as np
import pandas as pd

from live import risk_manager as rm
from live import run_bot as rb
from research import backtester as bt
from strategies.base import Strategy
from tests.livefix import ENG, RISK, SPEC

CT = "America/Chicago"


def day(date, start, end):
    ts = pd.date_range(f"{date} {start}", f"{date} {end}", freq="min", tz=CT)
    c = np.full(len(ts), 100.0)
    return pd.DataFrame({
        "ts_utc": ts.tz_convert("UTC"), "ts_chicago": ts,
        "session_date": pd.Timestamp(date), "open": c, "high": c + 0.25,
        "low": c - 0.25, "close": c, "volume": 10, "instrument_id": 1,
        "is_roll": False, "adj_offset": 0.0, "excluded": False})


class Recorder(Strategy):
    name, version = "recorder", "1.0.0"

    def __init__(self):
        self.seen = {}

    def on_bar(self, ctx):
        self.seen.setdefault(ctx.session_date, set()).add(ctx.cutoff_ct_minute)


def world():
    bars = pd.concat([
        day("2015-03-02", "08:30", "15:14"),     # normal day, winter
        day("2015-07-06", "08:30", "15:14"),     # normal day, summer (DST)
        day("2015-07-07", "08:30", "15:14"),     # old 15:15 close: still 15:00
        day("2015-11-27", "08:30", "12:14"),     # early close 12:15: 12:10
    ], ignore_index=True)
    sess = pd.DataFrame({
        "session_date": pd.to_datetime(["2015-07-07", "2015-11-27"]),
        "closed_at_end": [True, True],
        "last_bar_ct": [pd.Timestamp("2015-07-07 15:14", tz=CT),
                        pd.Timestamp("2015-11-27 12:14", tz=CT)]})
    return bars, sess


EXPECT = {pd.Timestamp("2015-03-02"): {900}, pd.Timestamp("2015-07-06"): {900},
          pd.Timestamp("2015-07-07"): {900}, pd.Timestamp("2015-11-27"): {730}}


def test_cutoff_ct_minutes_converts_utc_epoch_minutes_to_chicago():
    bars, sess = world()
    prep = bt.prepare(bars, sess, ENG)
    assert prep.cutoff_ct == [900, 900, 900, 730]
    assert prep.cutoff_kinds == ["flat_time", "flat_time", "flat_time", "early_close"]
    assert bt.cutoff_ct_minutes([]) == []


def test_backtester_sets_the_cutoff_field_each_session():
    bars, sess = world()
    s = Recorder()
    bt.run_backtest(bars, sess, s, SPEC, ENG)
    assert s.seen == EXPECT


def test_replay_bot_sets_the_same_cutoff_field():
    bars, sess = world()
    s = Recorder()
    broker, bot = rb.build_replay(bars, sess, s, SPEC, ENG, rm.relaxed(RISK))
    assert rb.run_replay(broker, bot)["status"] == "finished"
    assert s.seen == EXPECT


def test_the_field_defaults_to_none_outside_an_engine():
    from strategies.base import BarContext
    assert BarContext({}, 0.25).cutoff_ct_minute is None
