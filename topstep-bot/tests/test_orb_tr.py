"""Tests for strategies/orb_tr.py on hand-checkable synthetic bars.

A default bar is open 100, high 100.25, low 99.75, close 100, so a P-minute
range made of default bars is 99.75..100.25, and a close of 101 (or 99) is a
clear break. Sessions run 08:30..15:05 CT unless a test says otherwise.
"""
import numpy as np
import pandas as pd
import pytest

from live import risk_manager as rm
from live import run_bot as rb
from research import backtester as bt
from strategies.base import BarContext
from strategies.orb_tr import OrbTr, min_window_bars
from tests.livefix import ENG, RISK, SPEC
from tests.test_live_bot import DATA, same_trades

CT = "America/Chicago"
OPEN = 510
DEFAULT = (100.0, 100.25, 99.75, 100.0)


def session_bars(day, bars=None, drop=(), first=OPEN, last=905):
    """bars: {ct_minute: (open, high, low, close)}; others are DEFAULT."""
    bars = bars or {}
    mins = [m for m in range(first, last + 1) if m not in drop]
    rows = np.array([bars.get(m, DEFAULT) for m in mins], dtype=float)
    ts = pd.Timestamp(day, tz=CT) + pd.to_timedelta(mins, unit="min")
    return pd.DataFrame({
        "ts_utc": ts.tz_convert("UTC"), "ts_chicago": ts,
        "session_date": pd.Timestamp(day), "open": rows[:, 0],
        "high": rows[:, 1], "low": rows[:, 2], "close": rows[:, 3],
        "volume": 10, "instrument_id": 1, "is_roll": False,
        "adj_offset": 0.0, "excluded": False})


def up(c=101.0):
    return (100.0, c + 0.25, 99.75, c)


def down(c=99.0):
    return (100.0, 100.25, c - 0.25, c)


def drive(bars, strat, sessions=None, stop_after=None):
    """Feed bars like the backtester (no positions). [(index, ct, date, Signal)]"""
    prep = bt.prepare(bars, sessions, ENG)
    ctx = BarContext(prep.arrays, 0.25)
    out = []
    for s, (a, e, d) in enumerate(zip(prep.starts, prep.ends, prep.dates)):
        strat.on_session_start(d)
        ctx.session_date, ctx.cutoff_ct_minute = d, prep.cutoff_ct[s]
        for k in range(a, e):
            ctx.n, ctx.ct_minute, ctx.ts_min = k + 1, int(prep.ct_min[k]), int(prep.ts_min[k])
            sig = strat.on_bar(ctx)
            if sig is not None:
                out.append((k, ctx.ct_minute, d, sig))
            if stop_after is not None and k >= stop_after:
                return out
    return out


def orb(**kw):
    kw.setdefault("market", "es")
    return OrbTr(**kw)


D1, D2 = "2015-03-02", "2015-03-03"


# ------------------------------------------------------------ window and range

def test_p1_range_is_the_0830_bar_only():
    # 08:30 bar 99..101; a close of 100.9 at 08:31 is inside, 101.5 breaks
    bars = session_bars(D1, {510: (100, 101, 99, 100), 511: up(100.9), 512: up(101.5)})
    s = orb(P=1)
    (k, m, _, sig), = drive(bars, s)
    assert (m, sig.side) == (512, "buy")
    assert (s.hi, s.lo) == (101.0, 99.0) and s.count == 1


def test_p5_range_is_max_high_min_low_of_five_bars_and_breaks_inside_are_not_signals():
    w = {510: (100, 100.5, 99.5, 100), 511: (100, 101, 99.75, 100),
         512: (100, 100.25, 98.5, 100), 513: (100, 102, 99.75, 101.9),   # a close
         514: (100, 100.25, 99.75, 100)}                                  # above 101
    w.update({515: up(101.75), 516: up(102.25)})   # 101.75 inside, 102.25 breaks
    s = orb(P=5)
    (k, m, _, sig), = drive(session_bars(D1, w), s)
    assert (s.hi, s.lo, s.count) == (102.0, 98.5, 5)
    assert (m, sig.side) == (516, "buy")


def test_missing_0830_bar_means_no_trade():
    bars = session_bars(D1, {520: up()}, drop={510})
    for P in (1, 5):
        s = orb(P=P)
        assert drive(bars, s) == []
        assert s.status() == "no_open_bar"


def test_zero_range_means_no_trade():
    bars = session_bars(D1, {510: (100, 100, 100, 100), 511: up()})
    s = orb(P=1)
    assert drive(bars, s) == [] and s.status() == "zero_range"


@pytest.mark.parametrize("P,need", [(1, 1), (2, 1), (5, 3), (10, 5), (15, 8)])
def test_minimum_window_bars_is_half_rounded_up(P, need):
    assert min_window_bars(P) == need
    # exactly `need` bars present (08:30 + need-1 more): trades
    keep = set(range(OPEN, OPEN + need))
    drop = set(range(OPEN, OPEN + P)) - keep
    sig_min = OPEN + P + 2
    ok = drive(session_bars(D1, {sig_min: up()}, drop=drop), orb(P=P))
    assert [m for _, m, _, _ in ok] == [sig_min]
    if need > 1:   # one bar fewer: no trade, reported as a thin window
        s = orb(P=P)
        drop2 = drop | {OPEN + need - 1}
        assert drive(session_bars(D1, {sig_min: up()}, drop=drop2), s) == []
        assert s.status() == "thin_window"


def test_signal_search_starts_at_the_next_bar_present_after_the_window():
    bars = session_bars(D1, {516: up()}, drop={515})      # P=5: 515 is missing
    (_, m, _, _), = drive(bars, orb(P=5))
    assert m == 516


# ------------------------------------------------------------ the break

def test_first_close_beyond_the_range_triggers_and_equal_is_not_a_break():
    bars = session_bars(D1, {511: (100, 100.25, 99.75, 100.25),    # = high: no
                             512: (100, 100.25, 99.75, 99.75),     # = low: no
                             513: down(99.5)})                     # below: sell
    (_, m, _, sig), = drive(bars, orb(P=1))
    assert (m, sig.side) == (513, "sell")


def test_only_one_signal_per_session_even_if_the_other_side_breaks_later():
    bars = session_bars(D1, {520: up(), 600: down(98.0), 700: up(103.0)})
    sigs = drive(bars, orb(P=1))
    assert [(m, x.side) for _, m, _, x in sigs] == [(520, "buy")]


def test_no_signal_after_the_1429_close():
    late = session_bars(D1, {870: up(), 880: down()})
    assert drive(late, orb(P=1)) == []
    at = session_bars(D1, {869: up()})
    (_, m, _, _), = drive(at, orb(P=1))
    assert m == 869


def test_bars_before_0830_are_ignored():
    bars = session_bars(D1, {500: up(), 505: down()}, first=480)
    assert drive(bars, orb(P=1)) == []


# ------------------------------------------------------------ fills, stop, exit

def test_entry_next_open_stop_attached_no_target_exit_at_the_cutoff():
    bars = session_bars(D1, {600: up(101.0), 601: (101.0, 101.25, 100.75, 101.0)},
                        last=905)
    # keep price away from the stop after entry
    for m in range(602, 906):
        bars.loc[bars.ts_chicago.dt.hour * 60 + bars.ts_chicago.dt.minute == m,
                 ["open", "high", "low", "close"]] = (101.0, 101.25, 100.75, 101.0)
    res = bt.run_backtest(bars, None, orb(P=1, stop_level=1), SPEC, ENG)
    t, = res.trades.itertuples()
    assert t.entry_ct.strftime("%H:%M") == "10:01"
    assert t.entry_price == pytest.approx(101.0 + 0.25)
    assert t.stop_price == pytest.approx(t.entry_price - 12 * 0.25)
    assert pd.isna(t.target_price)
    assert t.exit_reason == "cutoff" and t.exit_ct.strftime("%H:%M") == "15:00"


def test_signal_fields():
    bars = session_bars(D1, {520: down()})
    (_, _, _, sig), = drive(bars, orb(P=1, market="nq", stop_level=3))
    assert (sig.side, sig.contracts, sig.stop_ticks, sig.target_ticks) == \
        ("sell", 1, 80, None)


# ------------------------------------------------------------ look-ahead

@pytest.mark.parametrize("P", [1, 5, 15])
def test_changing_bars_after_the_signal_bar_does_not_change_the_signal(P):
    sig_min = OPEN + P + 3
    bars = session_bars(D1, {sig_min: up()})
    cut = bars.index[bars.ts_chicago.dt.hour * 60 + bars.ts_chicago.dt.minute == sig_min][0]
    changed = bars.copy()
    rng = np.random.default_rng(1)
    for col in ("open", "high", "low", "close"):
        changed.loc[cut + 1:, col] = rng.uniform(50, 150, len(changed) - cut - 1)
    changed = pd.concat([changed, session_bars(D2, {520: down()})], ignore_index=True)
    a = drive(bars, orb(P=P), stop_after=cut)
    b = drive(changed, orb(P=P), stop_after=cut)
    assert [(k, m, x.side) for k, m, _, x in a] == [(k, m, x.side) for k, m, _, x in b]
    assert a and a[-1][0] == cut


# ------------------------------------------------------------ sessions

def early_close_world():
    bars = pd.concat([session_bars(D1, {520: up()}),
                      session_bars("2015-11-27", {520: up()}, last=734)],   # 12:14
                     ignore_index=True)
    sess = pd.DataFrame({"session_date": [pd.Timestamp("2015-11-27")],
                         "closed_at_end": [True],
                         "last_bar_ct": [pd.Timestamp("2015-11-27 12:14", tz=CT)]})
    return bars, sess


def test_early_close_session_never_trades():
    bars, sess = early_close_world()
    s = orb(P=1)
    sigs = drive(bars, s, sessions=sess)
    assert [d for _, _, d, _ in sigs] == [pd.Timestamp(D1)]
    assert s.skip_counts() == {"signal": 1, "early_close": 1}
    res = bt.run_backtest(bars, sess, orb(P=1), SPEC, ENG)       # engine sets the field
    assert list(res.trades.session_date) == [pd.Timestamp(D1)]
    # an old 15:15-close day (closed_at_end, cutoff still 15:00) trades
    sess2 = pd.DataFrame({"session_date": [pd.Timestamp(D1)], "closed_at_end": [True],
                          "last_bar_ct": [pd.Timestamp(f"{D1} 15:14", tz=CT)]})
    bars2 = session_bars(D1, {520: up()}, last=914)
    assert len(bt.run_backtest(bars2, sess2, orb(P=1), SPEC, ENG).trades) == 1


def test_unknown_cutoff_means_no_trade():
    bars = session_bars(D1, {520: up()})
    prep = bt.prepare(bars, None, ENG)
    ctx = BarContext(prep.arrays, 0.25)          # cutoff_ct_minute stays None
    s = orb(P=1)
    s.on_session_start(prep.dates[0])
    ctx.session_date = prep.dates[0]
    out = []
    for k in range(len(bars)):
        ctx.n, ctx.ct_minute = k + 1, int(prep.ct_min[k])
        out.append(s.on_bar(ctx))
    assert not any(out)


def test_state_resets_each_session():
    # day 1: wide range 90..110, breaks up; day 2: narrow default range,
    # a close of 101 must break (day 1's range must not leak)
    d1 = session_bars(D1, {510: (100, 110, 90, 100), 520: up(111.0)})
    d2 = session_bars(D2, {530: up(101.0)})
    sigs = drive(pd.concat([d1, d2], ignore_index=True), orb(P=1))
    assert [(d, m, x.side) for _, m, d, x in sigs] == \
        [(pd.Timestamp(D1), 520, "buy"), (pd.Timestamp(D2), 530, "buy")]


def test_a_repeated_session_start_is_idempotent_and_skip_counts():
    bars = pd.concat([session_bars(D1, {520: up()}),
                      session_bars(D2, {}, drop={510})], ignore_index=True)
    s = orb(P=1)
    prep = bt.prepare(bars, None, ENG)
    ctx = BarContext(prep.arrays, 0.25)
    out = []
    for si, (a, e, d) in enumerate(zip(prep.starts, prep.ends, prep.dates)):
        s.on_session_start(d)
        s.on_session_start(d)                   # restart before any bar
        ctx.session_date, ctx.cutoff_ct_minute = d, prep.cutoff_ct[si]
        for k in range(a, e):
            ctx.n, ctx.ct_minute = k + 1, int(prep.ct_min[k])
            if s.on_bar(ctx):
                out.append(k)
    assert len(out) == 1
    assert s.skip_counts() == {"signal": 1, "no_open_bar": 1}


# ------------------------------------------------------------ params

def test_params_grid_and_constructor_rules():
    s = OrbTr(P=10, stop_level=2, market="nq")
    assert s.params() == {"P": 10, "market": "nq", "stop_level": 2, "stop_ticks": 60}
    assert (s.name, s.version) == ("orb_tr", "1.0.0")
    assert OrbTr.param_grid() == {"P": [1, 2, 5, 10, 15], "stop_level": [0, 1, 2, 3]}
    assert [OrbTr(market="es", stop_level=i).stop_ticks for i in range(4)] == [8, 12, 16, 24]
    assert [OrbTr(market="nq", stop_level=i).stop_ticks for i in range(4)] == [24, 40, 60, 80]
    assert OrbTr(stop_ticks=30).stop_ticks == 30
    assert bt.load_strategy("orb_tr", None, s.params()).params() == s.params()
    for bad in ({"P": 3}, {"market": "cl"}, {"stop_level": 5}, {"stop_ticks": 0}):
        with pytest.raises(ValueError):
            OrbTr(**bad)


# ------------------------------------------------------------ parity with replay

def test_replay_of_synthetic_sessions_equals_the_backtester():
    rng = np.random.default_rng(7)
    frames = []
    for d in pd.bdate_range("2015-03-02", periods=12):
        moves = {m: up(100 + rng.uniform(0.5, 2)) if rng.random() < 0.5
                 else down(100 - rng.uniform(0.5, 2))
                 for m in rng.choice(range(520, 860), 3, replace=False).tolist()}
        frames.append(session_bars(d, moves))
    bars = pd.concat(frames, ignore_index=True)
    ref = bt.run_backtest(bars, None, orb(P=5), SPEC, ENG).trades
    broker, bot = rb.build_replay(bars, None, orb(P=5), SPEC, ENG, rm.relaxed(RISK))
    assert rb.run_replay(broker, bot)["status"] == "finished"
    assert len(ref) >= 5
    assert same_trades(ref, broker.round_trips())


def test_parity_2018_nq_replay_equals_the_backtester():
    if not DATA.exists():
        pytest.skip("processed data not available")
    bars, sessions = bt.load_market("nq", "2018-01-01", "2018-12-31", ENG.holdout_start)
    make = lambda: OrbTr(P=5, stop_level=1, market="nq")
    ref = bt.run_backtest(bars, sessions, make(), SPEC, ENG).trades
    broker, bot = rb.build_replay(bars, sessions, make(), SPEC, ENG, rm.relaxed(RISK))
    assert rb.run_replay(broker, bot)["status"] == "finished"
    assert len(ref) > 100
    assert same_trades(ref, broker.round_trips())
    assert bot.alerts.count("rejection") == 0
