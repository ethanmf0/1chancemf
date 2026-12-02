"""Tests for strategies/mkt_intraday_mom.py on hand-checkable synthetic bars.

A session here is 08:30..15:05 CT, one bar per minute. Its path is set by:
  O  open of the 08:30 bar (variant B reference)
  C  close of the 14:29 bar (the signal close); later bars stay at C
  R  close of the 14:59 bar (the 15:00 reference); other bars before 14:29
     sit at O, so every number is easy to check by hand.
"""
import copy

import numpy as np
import pandas as pd
import pytest

from live import risk_manager as rm
from live import run_bot as rb
from research import backtester as bt
from strategies import mkt_intraday_mom as mim
from strategies.base import BarContext
from strategies.mkt_intraday_mom import MktIntradayMom
from tests.livefix import ENG, RISK, SPEC
from tests.test_live_bot import DATA, same_trades

CT = "America/Chicago"
OPEN, DECIDE, REF = 510, 869, 899


# ------------------------------------------------------------ helpers

def session_bars(day, O, C, R, drop=(), closes=None, last_min=905, inst=1,
                 offset=0.0, start_min=510):
    closes = closes or {}
    mins = [m for m in range(start_min, last_min + 1) if m not in drop]
    cl = []
    for m in mins:
        if m in closes:
            cl.append(closes[m])
        elif m == REF:
            cl.append(R)
        elif m <= DECIDE:
            cl.append(O if m < DECIDE else C)
        else:
            cl.append(C)
    cl = np.array(cl, dtype=float)
    op = np.concatenate([[O], cl[:-1]])
    ts = (pd.Timestamp(day, tz=CT) + pd.to_timedelta(mins, unit="min"))
    return pd.DataFrame({
        "ts_utc": ts.tz_convert("UTC"), "ts_chicago": ts,
        "session_date": pd.Timestamp(day), "open": op,
        "high": np.maximum(op, cl) + 0.25, "low": np.minimum(op, cl) - 0.25,
        "close": cl, "volume": 10, "instrument_id": inst, "is_roll": False,
        "adj_offset": offset, "excluded": False})


def days(n, start="2015-03-02"):
    return list(pd.bdate_range(start, periods=n))


def refs_path(n, r0=100.0, step=0.01):
    """Alternating +1% / -1% daily changes of the 15:00 reference."""
    r = [r0]
    for i in range(1, n):
        r.append(r[-1] * (1 + step * (-1) ** i))
    return r


def history(n, last_O=None, last_C=None, last_kw=None, mid=None, step=0.01):
    """n sessions. Session i has R_i from refs_path; O = previous R (a flat
    day), C = R. The last session is customised (O, C; R = C)."""
    R = refs_path(n, step=step)
    D = days(n)
    frames, mid = [], (mid or {})
    for i in range(n):
        kw = dict(mid.get(i, {}))
        if i == n - 1:
            O = last_O if last_O is not None else R[i - 1]
            C = last_C if last_C is not None else R[i]
            kw.update(last_kw or {})
            frames.append(session_bars(D[i], O, C, C, **kw))
        else:
            O = R[i - 1] if i else R[0]
            frames.append(session_bars(D[i], O, R[i], R[i], **kw))
    return pd.concat(frames, ignore_index=True), R


def drive(bars, strat, stop_after=None):
    """Feed bars to the strategy like the backtester does (no positions).
    Returns [(bar_index, ct_minute, session_date, Signal)]."""
    prep = bt.prepare(bars, None, ENG)
    ctx = BarContext(prep.arrays, 0.25)
    out, basis = [], None
    for a, e, d in zip(prep.starts, prep.ends, prep.dates):
        basis = bt.update_adjusted(prep, a, e, basis)
        strat.on_session_start(d)
        ctx.session_date = d
        for k in range(a, e):
            ctx.n, ctx.ct_minute, ctx.ts_min = k + 1, int(prep.ct_min[k]), int(prep.ts_min[k])
            sig = strat.on_bar(ctx)
            if sig is not None:
                out.append((k, ctx.ct_minute, d, sig))
            if stop_after is not None and k >= stop_after:
                return out
    return out


def mom(**kw):
    kw.setdefault("market", "es")
    return MktIntradayMom(**kw)


def last_signal(bars, strat):
    sigs = drive(bars, strat)
    last = bars["session_date"].max()
    return [s for s in sigs if s[2] == last]


def vol_of(rets):
    return float(np.std(rets, ddof=1))


def rets_of(R):
    return [R[i] / R[i - 1] - 1 for i in range(1, len(R))]


# ------------------------------------------------------------ decision time and fill

def test_the_only_signal_is_at_the_1429_close_and_it_fills_at_the_1430_open():
    bars, R = history(22, last_O=R_before(22), last_C=R_before(22) * 1.01)
    sigs = drive(bars, mom(variant="A"))
    assert len(sigs) == 1 and sigs[0][1] == DECIDE and sigs[0][3].side == "buy"
    res = bt.run_backtest(bars, None, mom(variant="A"), SPEC, ENG)
    t = res.trades.iloc[0]
    assert len(res.trades) == 1
    # fill at the 14:30 open (= the 14:29 close C) plus one tick of slippage
    C = R_before(22) * 1.01
    assert t.entry_ct.strftime("%H:%M") == "14:30"
    assert t.signal_bar_utc == t.entry_utc - pd.Timedelta(minutes=1)
    assert t.entry_price == pytest.approx(C + 0.25)
    # stop always attached (es stop_level 1 = 12 ticks = 3 points), no target
    assert t.stop_price == pytest.approx(t.entry_price - 3.0)
    assert pd.isna(t.target_price)
    # forced flat by the backtester's own 15:00 cutoff
    assert t.exit_reason == "cutoff" and t.exit_ct.strftime("%H:%M") == "15:00"


def R_before(n):
    """The 15:00 reference of the session before the last of n."""
    return refs_path(n)[n - 2]


def test_signal_carries_the_stop_and_no_target_and_one_contract():
    bars, _ = history(22, last_O=R_before(22), last_C=R_before(22) * 0.99)
    (_, _, _, sig), = last_signal(bars, mom(variant="A", market="nq", stop_level=3))
    assert (sig.side, sig.contracts, sig.stop_ticks, sig.target_ticks) == \
        ("sell", 1, 80, None)


# ------------------------------------------------------------ no look-ahead

@pytest.mark.parametrize("variant", ["A", "B"])
def test_the_decision_uses_no_bar_after_1429(variant):
    bars, R = history(23, last_O=R_before(23), last_C=R_before(23) * 1.02)
    last_day = bars["session_date"].max()
    cut = bars.index[(bars.session_date == last_day)
                     & (bars.ts_chicago.dt.hour * 60 + bars.ts_chicago.dt.minute == DECIDE)][0]
    # change EVERYTHING after the 14:29 bar, and add more sessions after it
    changed = bars.copy()
    rng = np.random.default_rng(0)
    for col in ("open", "high", "low", "close"):
        changed.loc[cut + 1:, col] = changed.loc[cut + 1:, col] * rng.uniform(0.5, 1.5)
    more = session_bars(last_day + pd.offsets.BDay(1), 999.0, 1.0, 1.0)
    changed = pd.concat([changed, more], ignore_index=True)
    s1 = drive(bars, mom(variant=variant), stop_after=cut)
    s2 = drive(changed, mom(variant=variant), stop_after=cut)
    assert [(k, m, x.side, x.stop_ticks) for k, m, _, x in s1] == \
           [(k, m, x.side, x.stop_ticks) for k, m, _, x in s2]
    assert s1 and s1[-1][0] == cut


# ------------------------------------------------------------ A and B returns

def test_variant_a_uses_the_previous_15_00_reference_variant_b_uses_the_0830_open():
    O, C = 105.0, 107.0
    bars, R = history(22, last_O=O, last_C=C)
    a, b = mom(variant="A"), mom(variant="B")
    drive(bars, a)
    drive(bars, b)
    assert a.last_eval[0] == pytest.approx(C / R[20] - 1)
    assert b.last_eval[0] == pytest.approx(C / O - 1)
    assert a.last_eval[0] != pytest.approx(b.last_eval[0])


def test_returns_use_adjusted_prices_across_a_roll():
    """Session 20 is the first on the new contract (raw +10 above the old
    one). The previous reference, 100, is 110 on today's basis, so the signal is
    111/110-1, not 111/100-1. A price stored when it was seen would be wrong."""
    n = 22
    frames = []
    R = refs_path(n)
    D = days(n)
    for i in range(n):
        old = i < 21
        off = 10.0 if old else 0.0
        inst = 1 if old else 2
        add = 0.0 if old else 10.0              # raw price of the new contract
        if i == n - 1:
            O, C = R[i - 1] + add, R[i - 1] + add + 1.0
            frames.append(session_bars(D[i], O, C, C, inst=inst, offset=off))
        else:
            frames.append(session_bars(D[i], R[i - 1] + add if i else R[0], R[i] + add,
                                       R[i] + add, inst=inst, offset=off))
    bars = pd.concat(frames, ignore_index=True)
    s = mom(variant="A")
    drive(bars, s)
    # old bars: raw R, offset 10 -> adjusted to the new basis (0) = R + 10;
    # the last session sits on the new contract: its raw close = R[20] + 10 + 1
    expected = (R[n - 2] + 10.0 + 1.0) / (R[n - 2] + 10.0) - 1.0
    # the previous session (index 20) is on the OLD contract: adjusted R[20]+10
    # and today's close is raw R[20] + 10 + 1 (new contract, no shift)
    assert s.last_eval[0] == pytest.approx(expected)
    stale = (R[n - 2] + 10.0 + 1.0) / R[n - 2] - 1.0     # stored raw price
    assert abs(s.last_eval[0] - stale) > 0.05


def test_the_volatility_window_is_on_adjusted_prices_across_a_roll():
    n = 24
    R = refs_path(n)
    D = days(n)
    frames = []
    for i in range(n):
        old = i < 12
        add = 0.0 if old else 25.0                 # new contract trades 25 higher
        frames.append(session_bars(D[i], R[i - 1] + add if i else R[0], R[i] + add,
                                   R[i] + add, inst=1 if old else 2,
                                   offset=25.0 if old else 0.0))
    bars = pd.concat(frames, ignore_index=True)
    s = mom(variant="A")
    drive(bars, s)
    # on the final basis every old close is R+25, new ones R+25: one series
    adj = [r + 25.0 for r in R]
    expect = vol_of(rets_of(adj[n - 22:n - 1]))     # last 20 returns before today
    assert s.last_eval[1] == pytest.approx(expect)
    raw = vol_of(rets_of(R[:n - 1][-22:]))
    assert abs(s.last_eval[1] - raw) > 1e-4         # the roll gap would show up


# ------------------------------------------------------------ the filter

def test_filter_threshold_and_t_zero():
    n = 25
    R = refs_path(n)
    vol = vol_of(rets_of(R[n - 22:n - 1]))
    prev = R[n - 2]
    for mult, expect_trade in ((1.05, True), (0.95, False)):
        C = prev * (1 + mult * vol)
        bars, _ = history(n, last_O=prev, last_C=C)
        assert bool(last_signal(bars, mom(variant="A", T=1.0))) is expect_trade
        # T = 0 trades either way, T = 0.5 trades both at 0.95 and 1.05
        assert last_signal(bars, mom(variant="A", T=0.0))
        assert last_signal(bars, mom(variant="A", T=0.5))
    s = mom(variant="A", T=1.0)
    drive(bars, s)
    assert s.last_eval[1] == pytest.approx(vol)


def test_filter_is_on_the_absolute_return_and_short_side():
    n = 25
    R = refs_path(n)
    vol = vol_of(rets_of(R[n - 22:n - 1]))
    prev = R[n - 2]
    bars, _ = history(n, last_O=prev, last_C=prev * (1 - 1.5 * vol))
    (_, _, _, sig), = last_signal(bars, mom(variant="A", T=1.0))
    assert sig.side == "sell"


def test_zero_signal_is_no_trade():
    n = 25
    prev = refs_path(n)[n - 2]
    bars, _ = history(n, last_O=prev, last_C=prev)
    assert last_signal(bars, mom(variant="A", T=0.0)) == []


def test_fewer_than_20_prior_returns_means_no_trade_even_with_t_zero():
    for n, trade in ((21, False), (22, True)):    # 21 sessions: 19 returns; 22: 20
        prev = refs_path(n)[n - 2]
        bars, _ = history(n, last_O=prev, last_C=prev * 1.01)
        assert bool(last_signal(bars, mom(variant="A", T=0.0))) is trade, n


def test_missing_references_inside_the_window_lenient_but_capped_at_30_sessions():
    # 3 sessions with no 15:00 reference (non-adjacent) among the last 30 take
    # 6 returns away: 24 are left, the std uses the latest 20 of them
    n = 45
    gone = {38, 30, 22}
    drop = set(range(895, 900))
    mid = {i: {"drop": drop} for i in gone}
    prev = refs_path(n)[n - 2]
    bars, R = history(n, last_O=prev, last_C=prev * 1.01, mid=mid)
    s = mom(variant="A")
    assert last_signal(bars, s)
    valid = []
    for i in range(n - 1, 0, -1):
        if i in gone or (i - 1) in gone or i == n - 1:
            continue
        if i >= n - 1 - 30:
            valid.append(R[i] / R[i - 1] - 1)
    assert len(valid) >= 20
    assert s.last_eval[1] == pytest.approx(vol_of(valid[:20]))
    # 7 missing references spread over the last 30 sessions leave only 16
    # returns inside the window: no trade, although older ones are valid
    gone2 = {43, 41, 39, 37, 35, 33, 31}
    mid2 = {i: {"drop": drop} for i in gone2}
    bars2, _ = history(n, last_O=prev, last_C=prev * 1.01, mid=mid2)
    s2 = mom(variant="A")
    assert last_signal(bars2, s2) == []
    assert s2.last_eval[1] is None


# ------------------------------------------------------------ missing bars

def test_missing_1429_bar_means_no_trade():
    n = 22
    prev = refs_path(n)[n - 2]
    bars, _ = history(n, last_O=prev, last_C=prev * 1.01, last_kw={"drop": {DECIDE}})
    for v in "AB":
        assert last_signal(bars, mom(variant=v)) == []


def test_variant_b_needs_the_exact_0830_bar():
    n = 22
    prev = refs_path(n)[n - 2]
    ok, _ = history(n, last_O=prev, last_C=prev * 1.01)
    gone, _ = history(n, last_O=prev, last_C=prev * 1.01, last_kw={"drop": {OPEN}})
    assert last_signal(ok, mom(variant="B"))
    assert last_signal(gone, mom(variant="B")) == []
    assert last_signal(gone, mom(variant="A"))      # A does not use the open


def test_the_15_00_reference_may_be_up_to_5_minutes_back_not_more():
    n = 22
    R = refs_path(n)
    prev = R[n - 2]
    # previous session (index 20): the 14:59 bar is missing, 14:58 holds 111
    mid = {n - 2: {"drop": {REF}, "closes": {898: 111.0}}}
    bars, _ = history(n, last_O=prev, last_C=120.0, mid=mid)
    s = mom(variant="A")
    drive(bars, s)
    assert s.last_eval[0] == pytest.approx(120.0 / 111.0 - 1)      # the 14:58 bar
    # nothing in 14:55..14:59: the reference is missing, no trade
    mid2 = {n - 2: {"drop": set(range(895, 900))}}
    bars2, _ = history(n, last_O=prev, last_C=120.0, mid=mid2)
    assert last_signal(bars2, mom(variant="A")) == []


def test_early_close_session_never_trades():
    n = 22
    prev = refs_path(n)[n - 2]
    bars, _ = history(n, last_O=prev, last_C=prev * 1.01, last_kw={"last_min": 780})
    for v in "AB":
        assert last_signal(bars, mom(variant=v)) == []
    # and the engine would not enter after its early cutoff anyway
    res = bt.run_backtest(bars, None, mom(variant="A"), SPEC, ENG)
    assert len(res.trades) == 0


# ------------------------------------------------------------ state, restarts, params

def test_a_repeated_session_start_is_idempotent():
    n = 22
    prev = refs_path(n)[n - 2]
    bars, _ = history(n, last_O=prev, last_C=prev * 1.01)
    ref = drive(bars, mom(variant="A"))
    s = mom(variant="A")
    prep = bt.prepare(bars, None, ENG)
    ctx = BarContext(prep.arrays, 0.25)
    out, basis = [], None
    for si, (a, e, d) in enumerate(zip(prep.starts, prep.ends, prep.dates)):
        basis = bt.update_adjusted(prep, a, e, basis)
        s.on_session_start(d)
        if si == n - 1:
            s.on_session_start(d)           # a restart inside the session
        ctx.session_date = d
        for k in range(a, e):
            ctx.n, ctx.ct_minute, ctx.ts_min = k + 1, int(prep.ct_min[k]), int(prep.ts_min[k])
            sig = s.on_bar(ctx)
            if sig:
                out.append((k, sig.side))
    assert out == [(k, x.side) for k, _, _, x in ref]


def test_without_prior_sessions_there_is_no_trade():
    n = 22
    prev = refs_path(n)[n - 2]
    bars, _ = history(n, last_O=prev, last_C=prev * 1.01)
    last = bars[bars.session_date == bars.session_date.max()]
    assert drive(last.reset_index(drop=True), mom(variant="A")) == []


def test_params_grid_and_constructor_rules():
    s = MktIntradayMom(variant="B", T=0.5, stop_level=2, market="nq")
    assert s.params() == {"variant": "B", "T": 0.5, "market": "nq",
                          "stop_level": 2, "stop_ticks": 60}
    assert s.name == "mkt_intraday_mom" and s.version == "1.0.0"
    assert MktIntradayMom.param_grid() == {
        "variant": ["A", "B"], "T": [0.0, 0.5, 1.0], "stop_level": [0, 1, 2, 3]}
    assert [MktIntradayMom(market="es", stop_level=i).stop_ticks for i in range(4)] \
        == [8, 12, 16, 24]
    assert [MktIntradayMom(market="nq", stop_level=i).stop_ticks for i in range(4)] \
        == [24, 40, 60, 80]
    assert MktIntradayMom(market="es", stop_level=0, stop_ticks=33).stop_ticks == 33
    # the strategy can be rebuilt from its own params (registry / validation)
    again = bt.load_strategy("mkt_intraday_mom", None, s.params())
    assert again.params() == s.params()
    for bad in ({"variant": "C"}, {"market": "gc"}, {"stop_level": 4}, {"T": -1}):
        with pytest.raises(ValueError):
            MktIntradayMom(**bad)
    # every grid key is a constructor argument
    MktIntradayMom(**{k: v[0] for k, v in MktIntradayMom.param_grid().items()})


# ------------------------------------------------------------ parity with the live replay

def test_replay_of_synthetic_sessions_equals_the_backtester():
    n = 26
    R = refs_path(n)
    D = days(n)
    rng = np.random.default_rng(3)
    frames = []
    for i in range(n):
        O = R[i - 1] if i else R[0]
        C = O * (1 + rng.normal(0, 0.004))
        frames.append(session_bars(D[i], O, C, C))
    bars = pd.concat(frames, ignore_index=True)
    for v in "AB":
        ref = bt.run_backtest(bars, None, mom(variant=v), SPEC, ENG).trades
        broker, bot = rb.build_replay(bars, None, mom(variant=v), SPEC, ENG,
                                      rm.relaxed(RISK))
        assert rb.run_replay(broker, bot)["status"] == "finished"
        assert len(ref) >= 1
        assert same_trades(ref, broker.round_trips())


@pytest.mark.parametrize("variant", ["A", "B"])
def test_parity_2018_nq_replay_equals_the_backtester(variant):
    if not DATA.exists():
        pytest.skip("processed data not available")
    # both runs start on the same first session; the first 21 sessions have no
    # 20-return history, so they cannot trade (in either run)
    bars, sessions = bt.load_market("nq", "2018-01-01", "2018-12-31", ENG.holdout_start)
    make = lambda: MktIntradayMom(variant=variant, T=0.5, stop_level=1, market="nq")
    ref = bt.run_backtest(bars, sessions, make(), SPEC, ENG).trades
    broker, bot = rb.build_replay(bars, sessions, make(), SPEC, ENG, rm.relaxed(RISK))
    assert rb.run_replay(broker, bot)["status"] == "finished"
    assert len(ref) > 50
    assert same_trades(ref, broker.round_trips())
    assert bot.alerts.count("rejection") == 0
