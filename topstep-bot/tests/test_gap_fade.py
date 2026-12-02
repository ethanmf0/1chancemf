"""Tests for strategies/gap_fade.py on hand-checkable synthetic bars.

Each session is a flat line at a `level` (open = close = level, high/low
+-0.25) from 08:30 to 15:05 CT, with single bars overridden. The previous
session's 14:59 close is the prior close PC.
Default world: day 1 at 1000 (PC = 1000), day 2 gaps up to 1005 (+0.5%).
"""
import numpy as np
import pandas as pd
import pytest

from live import risk_manager as rm
from live import run_bot as rb
from research import backtester as bt
from strategies.base import BarContext
from strategies.gap_fade import GapFade, target_ticks
from tests.livefix import ENG, RISK, SPEC
from tests.test_live_bot import DATA, same_trades

CT = "America/Chicago"
D1, D2, D3 = "2015-03-02", "2015-03-03", "2015-03-04"


def session_bars(day, level, bars=None, drop=(), first=510, last=905,
                 inst=1, offset=0.0):
    bars = bars or {}
    mins = [m for m in range(first, last + 1) if m not in drop]
    d = (level, level + 0.25, level - 0.25, level)
    rows = np.array([bars.get(m, d) for m in mins], dtype=float)
    ts = pd.Timestamp(day, tz=CT) + pd.to_timedelta(mins, unit="min")
    return pd.DataFrame({
        "ts_utc": ts.tz_convert("UTC"), "ts_chicago": ts,
        "session_date": pd.Timestamp(day), "open": rows[:, 0],
        "high": rows[:, 1], "low": rows[:, 2], "close": rows[:, 3],
        "volume": 10, "instrument_id": inst, "is_roll": False,
        "adj_offset": offset, "excluded": False})


def two_days(today_level=1005.0, today_bars=None, prev_kw=None, today_kw=None):
    a = session_bars(D1, 1000.0, **(prev_kw or {}))
    b = session_bars(D2, today_level, today_bars, **(today_kw or {}))
    return pd.concat([a, b], ignore_index=True)


def gap_up_bars():
    # 08:39 bar closes at 1004 (1 point into the gap): target F x 4 points
    return {519: (1005.0, 1005.25, 1003.75, 1004.0)}


def drive(bars, strat, sessions=None, stop_after=None):
    prep = bt.prepare(bars, sessions, ENG)
    ctx = BarContext(prep.arrays, 0.25)
    out, basis = [], None
    for s, (a, e, d) in enumerate(zip(prep.starts, prep.ends, prep.dates)):
        basis = bt.update_adjusted(prep, a, e, basis)
        strat.on_session_start(d)
        ctx.session_date, ctx.cutoff_ct_minute = d, prep.cutoff_ct[s]
        for k in range(a, e):
            ctx.n, ctx.ct_minute = k + 1, int(prep.ct_min[k])
            sig = strat.on_bar(ctx)
            if sig is not None:
                out.append((k, ctx.ct_minute, d, sig))
            if stop_after is not None and k >= stop_after:
                return out
    return out


def gf(**kw):
    kw.setdefault("market", "es")
    return GapFade(**kw)


def entries(sigs):
    return [(m, x.side) for _, m, _, x in sigs if x.side != "flat"]


# ------------------------------------------------------------ the trade

def test_gap_up_not_filled_sells_at_the_0840_open_with_stop_and_target():
    bars = two_days(today_bars=gap_up_bars())
    s = gf(g_thr=0.002, F=0.5, stop_level=1)          # es stop 16 ticks
    sigs = drive(bars, s)
    assert entries(sigs) == [(519, "sell")]
    sig = sigs[0][3]
    assert (sig.stop_ticks, sig.target_ticks) == (16, 8)   # 0.5 x 16 ticks
    assert s.last_eval["g"] == pytest.approx(0.005)
    res = bt.run_backtest(bars, None, gf(g_thr=0.002, F=0.5, stop_level=1), SPEC, ENG)
    t, = res.trades.itertuples()
    assert t.side == "short" and t.entry_ct.strftime("%H:%M") == "08:40"
    assert t.entry_price == pytest.approx(1005.0 - 0.25)
    assert t.stop_price == pytest.approx(t.entry_price + 16 * 0.25)
    assert t.target_price == pytest.approx(t.entry_price - 8 * 0.25)


def test_time_exit_flat_at_the_1259_close_fills_at_the_1300_open():
    bars = two_days(today_bars=gap_up_bars())
    # drive() keeps no position, so the flat signal shows only in the engine
    res = bt.run_backtest(bars, None, gf(), SPEC, ENG)
    t, = res.trades.itertuples()
    assert t.exit_reason == "signal" and t.exit_ct.strftime("%H:%M") == "13:00"
    assert t.exit_price == pytest.approx(1005.0 + 0.25)


def test_time_exit_when_the_1259_bar_is_missing_uses_the_next_bar():
    bars = two_days(today_bars=gap_up_bars(), today_kw={"drop": {779}})
    t, = bt.run_backtest(bars, None, gf(), SPEC, ENG).trades.itertuples()
    assert t.exit_reason == "signal" and t.exit_ct.strftime("%H:%M") == "13:01"


def test_target_hit_before_the_time_exit():
    tb = gap_up_bars()
    tb[600] = (1005.0, 1005.25, 1002.0, 1002.5)      # low reaches the target
    t, = bt.run_backtest(two_days(today_bars=tb), None, gf(), SPEC, ENG).trades.itertuples()
    assert t.exit_reason == "target"


def test_gap_up_filled_before_0839_is_no_trade_equal_counts_as_filled():
    for low in (1000.0, 999.0):
        tb = gap_up_bars()
        tb[514] = (1005.0, 1005.25, low, 1005.0)
        s = gf()
        assert entries(drive(two_days(today_bars=tb), s)) == []
        assert s.status() == "already_filled"
    tb = gap_up_bars()
    tb[514] = (1005.0, 1005.25, 1000.25, 1005.0)     # one tick above: not filled
    assert entries(drive(two_days(today_bars=tb), gf())) == [(519, "sell")]


def test_gap_below_threshold_is_no_trade_and_equal_threshold_trades():
    s = gf(g_thr=0.002)
    assert entries(drive(two_days(today_level=1001.0), s)) == []     # 0.1%
    assert s.status() == "below_threshold"
    assert entries(drive(two_days(today_level=1002.0), gf(g_thr=0.002))) == [(519, "sell")]
    assert entries(drive(two_days(today_level=1002.0), gf(g_thr=0.003))) == []


def test_gap_down_mirror_buys_with_target_above():
    tb = {519: (995.0, 996.25, 994.75, 996.0)}       # 4 points into the gap
    bars = two_days(today_level=995.0, today_bars=tb)
    sigs = drive(bars, gf(F=1.0, stop_level=0))
    assert entries(sigs) == [(519, "buy")]
    assert (sigs[0][3].stop_ticks, sigs[0][3].target_ticks) == (12, 16)
    t, = bt.run_backtest(bars, None, gf(F=1.0, stop_level=0), SPEC, ENG).trades.itertuples()
    assert t.side == "long" and t.target_price == pytest.approx(t.entry_price + 4.0)
    tb[516] = (995.0, 1000.0, 994.75, 995.0)          # high touches PC: filled
    assert entries(drive(two_days(today_level=995.0, today_bars=tb), gf())) == []


# ------------------------------------------------------------ missing data

def test_previous_session_without_a_1455_1459_bar_means_no_trade():
    for kw in ({"last": 780}, {"drop": set(range(895, 900))}):   # early close / data
        s = gf()
        assert entries(drive(two_days(today_bars=gap_up_bars(), prev_kw=kw), s)) == []
        assert s.status() == "no_prior_close"
    # 14:59 missing, 14:55 present: 14:55 is the prior close
    a = session_bars(D1, 1000.0, {895: (1000.0, 1000.25, 999.75, 1001.0)},
                     drop={896, 897, 898, 899})
    bars = pd.concat([a, session_bars(D2, 1005.0, gap_up_bars())], ignore_index=True)
    s = gf()
    drive(bars, s)
    assert s.last_eval["pc"] == 1001.0


def test_missing_0830_or_0839_bar_means_no_trade():
    for drop in ({510}, {519}):
        s = gf()
        assert entries(drive(two_days(today_bars=gap_up_bars(),
                                      today_kw={"drop": drop}), s)) == []
        assert s.status() == "no_open_bar"


def test_early_close_today_or_unknown_cutoff_means_no_trade():
    bars = two_days(today_bars=gap_up_bars(), today_kw={"last": 734})   # 12:14
    sess = pd.DataFrame({"session_date": [pd.Timestamp(D2)], "closed_at_end": [True],
                         "last_bar_ct": [pd.Timestamp(f"{D2} 12:14", tz=CT)]})
    s = gf()
    assert entries(drive(bars, s, sessions=sess)) == []
    assert s.status() == "early_close"
    assert len(bt.run_backtest(bars, sess, gf(), SPEC, ENG).trades) == 0
    # cutoff None (no engine sets it)
    prep = bt.prepare(two_days(today_bars=gap_up_bars()), None, ENG)
    ctx = BarContext(prep.arrays, 0.25)
    s, out, basis = gf(), [], None
    for a, e, d in zip(prep.starts, prep.ends, prep.dates):
        basis = bt.update_adjusted(prep, a, e, basis)
        s.on_session_start(d)
        ctx.session_date = d
        for k in range(a, e):
            ctx.n, ctx.ct_minute = k + 1, int(prep.ct_min[k])
            out.append(s.on_bar(ctx))
    assert not any(out)


# ------------------------------------------------------------ rolls, look-ahead

def test_roll_between_sessions_uses_the_adjusted_gap_not_the_raw_jump():
    # old contract raw 1000, new contract trades 50 higher (offset 50 on old bars)
    def roll_world(today_raw):
        a = session_bars(D1, 1000.0, inst=1, offset=50.0)
        b = session_bars(D2, today_raw, {519: (today_raw, today_raw + 0.25,
                                              today_raw - 1.25, today_raw - 1.0)},
                         inst=2, offset=0.0)
        return pd.concat([a, b], ignore_index=True)
    s = gf()
    assert entries(drive(roll_world(1051.0), s)) == []      # raw gap 5.1%,
    assert s.last_eval["pc"] == 1050.0                      # adjusted 0.095%
    assert s.status() == "below_threshold"
    s = gf()
    assert entries(drive(roll_world(1055.0), s)) == [(519, "sell")]
    assert s.last_eval["g"] == pytest.approx(5.0 / 1050.0)


def test_changing_bars_after_the_0839_bar_does_not_change_the_decision():
    bars = pd.concat([two_days(today_bars=gap_up_bars())], ignore_index=True)
    cut = bars.index[(bars.session_date == pd.Timestamp(D2))
                     & (bars.ts_chicago.dt.hour * 60 + bars.ts_chicago.dt.minute == 519)][0]
    changed = bars.copy()
    rng = np.random.default_rng(2)
    for col in ("open", "high", "low", "close"):
        changed.loc[cut + 1:, col] = rng.uniform(900, 1100, len(changed) - cut - 1)
    changed = pd.concat([changed, session_bars(D3, 990.0)], ignore_index=True)
    a = drive(bars, gf(), stop_after=cut)
    b = drive(changed, gf(), stop_after=cut)
    assert [(k, x.side, x.target_ticks) for k, _, _, x in a] == \
           [(k, x.side, x.target_ticks) for k, _, _, x in b]
    assert a and a[-1][0] == cut


# ------------------------------------------------------------ target, state, params

def test_target_rounding_half_up_and_never_zero():
    assert target_ticks(0.5, 0.1, 0.25) == 1          # 0.2 ticks -> 0 -> min 1
    assert target_ticks(0.5, 0.25, 0.25) == 1         # 0.5 -> 1 (half up)
    assert target_ticks(0.5, 6.25, 0.25) == 13        # 12.5 -> 13
    assert target_ticks(1.0, -4.0, 0.25) == 16        # distance is absolute
    assert target_ticks(0.5, 0.0, 0.25) == 1
    # through the strategy: the 08:39 close 1 tick from PC still gives 1 tick
    tb = {519: (1005.0, 1005.25, 1000.25, 1000.25)}   # 1 tick from PC
    (_, _, _, sig), = drive(two_days(today_bars=tb), gf(F=0.5))
    assert sig.target_ticks == 1


def test_one_signal_per_session_state_resets_and_restart_is_idempotent():
    bars = pd.concat([session_bars(D1, 1000.0), session_bars(D2, 1005.0, gap_up_bars()),
                      session_bars(D3, 1010.0, {519: (1010.0, 1010.25, 1008.75, 1009.0)})],
                     ignore_index=True)
    s = gf()
    sigs = drive(bars, s)
    assert [(d, x.side) for _, _, d, x in sigs] == \
        [(pd.Timestamp(D2), "sell"), (pd.Timestamp(D3), "sell")]
    assert s.skip_counts() == {"no_prior_close": 1, "signal": 2}
    # PC for day 3 is day 2's 14:59 close (1005), not day 1's
    assert s.last_eval["pc"] == 1005.0
    # restart: on_session_start twice for the same date changes nothing
    s2 = gf()
    prep = bt.prepare(bars, None, ENG)
    ctx = BarContext(prep.arrays, 0.25)
    out, basis = [], None
    for si, (a, e, d) in enumerate(zip(prep.starts, prep.ends, prep.dates)):
        basis = bt.update_adjusted(prep, a, e, basis)
        s2.on_session_start(d)
        s2.on_session_start(d)
        ctx.session_date, ctx.cutoff_ct_minute = d, prep.cutoff_ct[si]
        for k in range(a, e):
            ctx.n, ctx.ct_minute = k + 1, int(prep.ct_min[k])
            if s2.on_bar(ctx):
                out.append(k)
    assert out == [k for k, _, _, _ in sigs]


def test_params_grid_and_constructor_rules():
    s = GapFade(g_thr=0.003, F=1.0, stop_level=2, market="nq")
    assert s.params() == {"g_thr": 0.003, "F": 1.0, "market": "nq",
                          "stop_level": 2, "stop_ticks": 80}
    assert (s.name, s.version) == ("gap_fade", "1.0.0")
    assert GapFade.param_grid() == {"g_thr": [0.002, 0.003], "F": [0.5, 1.0],
                                    "stop_level": [0, 1, 2]}
    assert [GapFade(market="es", stop_level=i).stop_ticks for i in range(3)] == [12, 16, 24]
    assert [GapFade(market="nq", stop_level=i).stop_ticks for i in range(3)] == [40, 60, 80]
    assert GapFade(stop_ticks=30).stop_ticks == 30
    assert bt.load_strategy("gap_fade", None, s.params()).params() == s.params()
    for bad in ({"market": "cl"}, {"stop_level": 3}, {"g_thr": 0}, {"F": -1},
                {"stop_ticks": 0}):
        with pytest.raises(ValueError):
            GapFade(**bad)


# ------------------------------------------------------------ parity with replay

def test_replay_of_synthetic_sessions_equals_the_backtester():
    rng = np.random.default_rng(11)
    frames, level = [], 1000.0
    for d in pd.bdate_range("2015-03-02", periods=15):
        gap = rng.choice([-1, 1]) * rng.uniform(0.0, 0.01) * level
        lvl = round((level + gap) * 4) / 4
        c519 = lvl - np.sign(gap) * 0.5
        bars = {519: (lvl, max(lvl, c519) + 0.25, min(lvl, c519) - 0.25, c519)}
        # some days reach the target, others run to the time exit
        if rng.random() < 0.5:
            m = int(rng.integers(560, 760))
            bars[m] = (lvl, lvl + 3.0, lvl - 3.0, lvl)
        frames.append(session_bars(d, lvl, bars))
        level = lvl
    bars = pd.concat(frames, ignore_index=True)
    ref = bt.run_backtest(bars, None, gf(F=0.5), SPEC, ENG).trades
    broker, bot = rb.build_replay(bars, None, gf(F=0.5), SPEC, ENG, rm.relaxed(RISK))
    assert rb.run_replay(broker, bot)["status"] == "finished"
    assert len(ref) >= 5 and set(ref.exit_reason) >= {"signal"}
    assert same_trades(ref, broker.round_trips())


def test_parity_2018_nq_replay_equals_the_backtester():
    if not DATA.exists():
        pytest.skip("processed data not available")
    bars, sessions = bt.load_market("nq", "2018-01-01", "2018-12-31", ENG.holdout_start)
    make = lambda: GapFade(g_thr=0.002, F=0.5, stop_level=1, market="nq")
    ref = bt.run_backtest(bars, sessions, make(), SPEC, ENG).trades
    broker, bot = rb.build_replay(bars, sessions, make(), SPEC, ENG, rm.relaxed(RISK))
    assert rb.run_replay(broker, bot)["status"] == "finished"
    assert len(ref) > 20
    assert same_trades(ref, broker.round_trips())
    assert bot.alerts.count("rejection") == 0
