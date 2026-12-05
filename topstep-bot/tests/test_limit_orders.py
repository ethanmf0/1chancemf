"""Limit entries (menu v2, Task 1): the fill rule in research/backtester.py and
the same rule in components/exits.simulate. Synthetic data only.

Synthetic spec: tick 0.25, $20/point, fee $2.50/side, 1 tick slip."""
import numpy as np
import pandas as pd
import pytest

from components import exits as X
from components import intraday as I
from components.features import TICK
from research import backtester as bt
from research import combo_engine as ce
from strategies.base import Signal, Strategy
from tests.test_backtester import CFG, SPEC, flat, make_bars, run
from tests.test_combo_engine import small_cfg
from tests.test_triggers import sess_from, walk_world

R = X.BY_VARIANT


def lbuy(price, stop=40, target=None, **kw):
    return Signal("buy", 1, stop, target, "limit", price, **kw)


def lsell(price, stop=40, target=None, **kw):
    return Signal("sell", 1, stop, target, "limit", price, **kw)


def rows_with(**bars):
    """12 flat bars at 100 (low 99.5, high 100.5); bar<k>=(o, h, l, c)."""
    r = flat(12)
    for k, v in bars.items():
        r[int(k[3:])] = v
    return r


# ------------------------------------------------------------ the fill rule

def test_touch_does_not_fill_one_tick_through_does():
    for side, sig, touch, through in ((1, lbuy(99.0), (100, 100, 99.0, 100), (100, 100, 98.75, 100)),
                                      (-1, lsell(101.0), (100, 101.0, 100, 100), (100, 101.25, 100, 100))):
        res, _ = run(make_bars(rows_with(bar5=touch)), {2: sig})
        assert len(res.trades) == 0 and res.counters["cancelled_orders"] == 1   # session end
        res, _ = run(make_bars(rows_with(bar5=through)), {2: sig})
        t = res.trades.iloc[0]
        assert t.entry_bar == 5 and t.entry_price == sig.limit_price


def test_fill_is_the_limit_even_when_the_bar_opens_through_it_and_pays_no_entry_slippage():
    res, _ = run(make_bars(rows_with(bar5=(98, 98.5, 97.5, 98))), {2: lbuy(99.0), 8: Signal("flat")})
    t = res.trades.iloc[0]
    assert t.entry_price == 99.0
    assert t.slippage_cost == pytest.approx(0.25 * 20)          # the market exit only
    assert t.fees == 5.0 and t.signal_bar_utc < t.entry_utc


def test_signal_bar_itself_never_fills():
    res, _ = run(make_bars(rows_with(bar2=(100, 100, 98, 100))), {2: lbuy(99.0)})
    assert len(res.trades) == 0


def test_expiry_bars():
    rows = rows_with(bar5=(100, 100, 98.75, 100))
    assert len(run(make_bars(rows), {2: lbuy(99.0, expiry_bars=3)})[0].trades) == 1   # bars 3..5
    res, _ = run(make_bars(rows), {2: lbuy(99.0, expiry_bars=2)})
    assert len(res.trades) == 0 and res.counters["cancelled_orders"] == 1


def test_expiry_chicago_minute():
    rows = rows_with(bar5=(100, 100, 98.75, 100))               # bar 5 starts 08:35 = 515
    assert len(run(make_bars(rows), {2: lbuy(99.0, expiry_ct=516)})[0].trades) == 1
    assert len(run(make_bars(rows), {2: lbuy(99.0, expiry_ct=515)})[0].trades) == 0


def test_expiry_chicago_minute_in_an_overnight_session():
    bars = make_bars(rows_with(bar5=(100, 100, 98.75, 100)), start="2020-03-02 23:55")
    assert len(run(bars, {2: lbuy(99.0, expiry_ct=13 * 60)})[0].trades) == 1   # 13:00 on the session date
    assert len(run(bars, {2: lbuy(99.0, expiry_ct=23 * 60)})[0].trades) == 0   # previous evening


def test_a_data_gap_cancels_the_order():
    a = make_bars(flat(4))
    b = make_bars([(100, 100, 98, 100)] + flat(3), start="2020-03-03 08:50")
    res, _ = run(pd.concat([a, b], ignore_index=True), {2: lbuy(99.0)})
    assert len(res.trades) == 0 and res.counters["cancelled_orders"] == 1
    later = b.copy()                                             # cancelled, not only skipped
    later.loc[0, "low"] = 99.5
    later.loc[2, "low"] = 98.0
    assert len(run(pd.concat([a, later], ignore_index=True), {2: lbuy(99.0)})[0].trades) == 0


def test_never_fills_at_or_after_the_cutoff():
    rows = flat(8)
    rows[3] = (100, 100, 98, 100)                                # the 15:00 bar
    res, _ = run(make_bars(rows, start="2020-03-03 14:57"), {1: lbuy(99.0)})
    assert len(res.trades) == 0 and res.counters["cancelled_orders"] == 1
    res, _ = run(make_bars(rows, start="2020-03-03 14:56"), {1: lbuy(99.0)})
    assert len(res.trades) == 1                                  # 14:59 still fills


def test_stop_and_target_are_measured_from_the_fill():
    rows = rows_with(bar5=(100, 100, 98.75, 99), bar7=(99, 101.25, 99, 101))
    res, _ = run(make_bars(rows), {2: lbuy(99.0, stop=8, target=8)})
    t = res.trades.iloc[0]
    assert t.stop_price == 97.0 and t.target_price == 101.0
    assert t.exit_reason == "target" and t.exit_price == 101.0 and t.exit_bar == 7
    assert t.slippage_cost == 0.0


def test_the_stop_can_fill_on_the_fill_bar_stop_first():
    # buy limit 99, stop 97, target 100: the fill bar spans both -> stop
    rows = rows_with(bar5=(100, 102, 96, 100))
    res, _ = run(make_bars(rows), {2: lbuy(99.0, stop=8, target=4)})
    t = res.trades.iloc[0]
    assert t.exit_bar == 5 and t.exit_reason == "stop" and t.exit_price == 97.0 - 0.25
    assert res.daily.min_intraday_pnl.iloc[0] == pytest.approx(t.net_pnl)      # both fees in


def test_fill_bar_that_opens_beyond_the_stop_is_a_stop_at_the_stop_price():
    rows = rows_with(bar5=(96, 96.5, 95.5, 96))
    res, _ = run(make_bars(rows), {2: lbuy(99.0, stop=8)})
    t = res.trades.iloc[0]
    assert t.exit_reason == "stop" and t.exit_price == 97.0 - 0.25   # no gap fill at the earlier open


def test_the_target_cannot_fill_on_the_fill_bar():
    rows = rows_with(bar5=(100, 102, 98.75, 100), bar6=(100, 100.25, 99.5, 100))
    res, _ = run(make_bars(rows), {2: lbuy(99.0, stop=8, target=4)})
    t = res.trades.iloc[0]
    assert t.exit_bar == 6 and t.exit_reason == "target"             # 100.25 = target 100 + 1 tick


def test_short_fill_bar_rules_mirror():
    rows = rows_with(bar5=(100, 104, 98, 100))
    res, _ = run(make_bars(rows), {2: lsell(101.0, stop=8, target=4)})
    t = res.trades.iloc[0]
    assert t.exit_bar == 5 and t.exit_reason == "stop" and t.exit_price == 103.0 + 0.25


def test_a_new_entry_signal_replaces_the_resting_order():
    rows = rows_with(bar5=(100, 100, 98.75, 100), bar8=(100, 100, 97.75, 100))
    res, _ = run(make_bars(rows), {2: lbuy(99.0), 3: lbuy(98.0)})
    t = res.trades.iloc[0]
    assert len(res.trades) == 1 and t.entry_bar == 8 and t.entry_price == 98.0
    assert t.signal_bar_utc == res.prep.ts_min[3] * pd.Timedelta(minutes=1) + pd.Timestamp(0, tz="UTC")
    assert res.counters["cancelled_orders"] == 0
    res, _ = run(make_bars(rows), {2: lbuy(98.0), 3: Signal("buy", 1, 40)})   # market replaces limit
    assert res.trades.iloc[0].entry_bar == 4


def test_cancel_removes_the_resting_order_and_flat_leaves_it():
    rows = rows_with(bar5=(100, 100, 98.75, 100))
    res, _ = run(make_bars(rows), {2: lbuy(99.0), 4: Signal("cancel")})
    assert len(res.trades) == 0 and res.counters == {"ignored_signals": 0, "cancelled_orders": 1}
    res, _ = run(make_bars(rows), {2: lbuy(99.0), 4: Signal("flat")})
    assert len(res.trades) == 1 and res.counters["ignored_signals"] == 1
    assert run(make_bars(rows), {4: Signal("cancel")})[0].counters["ignored_signals"] == 1


def test_no_order_survives_the_session():
    a = make_bars(flat(6))
    b = make_bars([(100, 100, 98, 100)] * 3, start="2020-03-04 08:30", session="2020-03-04")
    res, _ = run(pd.concat([a, b], ignore_index=True), {2: lbuy(99.0)})
    assert len(res.trades) == 0 and res.counters["cancelled_orders"] == 1


@pytest.mark.parametrize("sig", [
    Signal("buy", 1, 8, order_type="limit"),
    lbuy(99.1), lbuy(float("nan")), lbuy(99.0, expiry_bars=0), lbuy(99.0, expiry_ct=1440),
    Signal("buy", 1, 8, limit_price=99.0), Signal("buy", 1, 8, expiry_bars=3),
    Signal("buy", 1, 8, order_type="stop"),
])
def test_bad_limit_signals_are_rejected(sig):
    with pytest.raises(ValueError):
        run(make_bars(flat(6)), {2: sig})


# ------------------------------------------------------------ the combo engine primitive

def _sess(n=40, **bars):
    c = np.full(n, 100.0)
    h, l = c + 0.25, c - 0.25
    for k, (hi, lo) in bars.items():
        h[int(k[3:])], l[int(k[3:])] = hi, lo
    return sess_from(c, h, l)


def test_simulate_limit_fill_expiry_cutoff_gap_and_costs():
    s = _sess(bar6=(100.25, 98.75))
    t = X.simulate(s, 2, 1, R["E1"], 5, 24, 50.0, limit=99.0)
    assert t.entry == 6 and t.fill == 99.0 and t.limit
    gross, c1, c2, net1 = X.costs(t, 1.25, 0.61)
    assert c1 == pytest.approx(1.22 + 1.25) and c2 == pytest.approx(1.22 + 2.5)   # exit leg only
    assert X.simulate(s, 2, 1, R["E1"], 5, 24, 50.0, limit=99.0, until=5) is None
    assert X.simulate(s, 2, 1, R["E1"], 5, 24, 50.0, limit=98.75) is None          # touch
    s.cutoff = int(s.ts[6])
    assert X.simulate(s, 2, 1, R["E1"], 5, 24, 50.0, limit=99.0) is None
    s.cutoff = int(s.ts[-1]) + 100
    s.ts = s.ts.copy()
    s.ts[4:] += 30
    assert X.simulate(s, 2, 1, R["E1"], 5, 24, 50.0, limit=99.0) is None


def test_simulate_fill_bar_stop_only():
    s = _sess(bar6=(102.0, 96.0))
    s.atr5[:] = 8.0                                   # stop 8 ticks (97), target 12 ticks (102)
    t = X.simulate(s, 2, 1, R["E2_m1_r1.5"], None, 8, 50.0, limit=99.0)
    assert t.exit_bar == 6 and t.reason == "stop"
    s = _sess(bar6=(105.0, 98.75), bar8=(105.0, 100.0))
    s.atr5[:] = 4.0                                   # stop 4 ticks (98), target 6 ticks (100.5)
    t = X.simulate(s, 2, 1, R["E2_m1_r1.5"], None, 24, 50.0, limit=99.0)
    assert t.exit_bar == 8 and t.reason == "target" and not t.slipped
    assert X.costs(t, 1.25, 0.61)[1] == pytest.approx(1.22)                      # no slippage at all
    s = _sess(bar6=(100.25, 90.0))                    # E3: the trailing stop uses the same fill bar rule
    s.atr5[:] = 4.0
    s.o[6] = 95.0
    t = X.simulate(s, 2, 1, R["E3_m2"], None, 24, 50.0, limit=99.0)
    assert t.exit_bar == 6 and t.reason == "stop" and t.exit_px == pytest.approx(97.0 - TICK)


def test_simulate_e6_ignores_the_fill_bar_high():
    s = _sess(n=60, bar6=(110.0, 98.75))              # that high may precede the fill
    s.atr5[:] = 40.0                                  # needs 5 points above 99
    s.c = np.full(60, 100.0)
    t = X.simulate(s, 2, 1, R["E6_30"], None, 80, 50.0, limit=99.0)
    assert t.reason == "signal" and t.flat_sig == 6 + 29


class LimitReplay(Strategy):
    """Sends planned limit orders (signal minute -> order) and the flat signals."""
    name, version = "limit_replay", "test"

    def __init__(self, orders, flats):
        self.orders, self.flats = orders, flats

    def on_bar(self, ctx):
        if ctx.ts_min in self.flats and ctx.pos_side != 0:
            return Signal("flat")
        return self.orders.get(ctx.ts_min) if ctx.pos_side == 0 else None


@pytest.mark.parametrize("variant", ["E1", "E2_m1_r2", "E2_m2_r1.5", "E4", "E5", "E6_30"])
def test_parity_limit_trades_backtester_vs_combo_engine(variant):
    bars, sess = walk_world(pd.bdate_range("2012-01-02", periods=45), seed=21, sd=3.0)
    S = ce.build_market(bars, sess, "es", small_cfg())
    rng = np.random.default_rng(7)
    orders, flats, expect, unfilled = {}, set(), [], 0
    for s in S:
        rth = np.flatnonzero((s.ct >= I.RTH_FIRST) & (s.ct <= I.RTH_LAST))
        k = int(rth[20])
        while k < rth[-1]:
            side = int(rng.choice((-1, 1)))
            limit = float(s.c[k]) - side * TICK * int(rng.integers(0, 8))
            life = int(rng.integers(1, 15))
            t = X.simulate(s, k, side, R[variant], 20, 24, 50.0, limit=limit, until=k + life)
            if variant in ("E2_m1_r2", "E2_m2_r1.5", "E6_30") and not s.atr5[k] > 0:
                k += 1
                continue
            stop = t.stop_ticks if t else None
            if t is None:                              # stop/target do not matter: it never fills
                orders[int(s.ts[k])] = Signal("buy" if side > 0 else "sell", 1, 24, None,
                                              "limit", limit, life)
                unfilled += 1
                k += life + int(rng.integers(1, 20))
                continue
            orders[int(s.ts[k])] = Signal("buy" if side > 0 else "sell", 1, stop, t.target_ticks,
                                          "limit", limit, life)
            if t.flat_sig >= 0:
                flats.add(int(s.ts[t.flat_sig]))
            expect.append((int(s.ts[t.entry]), int(s.ts[t.exit_bar]), t.fill, t.exit_px, t.reason,
                           X.costs(t, 1.25, 0.61)[3]))
            k = t.exec_bar + int(rng.integers(1, 20))
    res = bt.run_backtest(bars, sess, LimitReplay(orders, flats), bt.load_contract("MES"),
                          bt.default_engine_config())
    got = res.trades
    epoch = pd.Timestamp(0, tz="UTC")
    mins = lambda c: ((got[c] - epoch) // pd.Timedelta(minutes=1)).to_numpy()
    e = list(zip(*expect))
    assert len(got) == len(expect) > 40 and unfilled > 10
    assert (mins("entry_utc") == e[0]).all() and (mins("exit_utc") == e[1]).all()
    assert np.allclose(got.entry_price, e[2]) and np.allclose(got.exit_price, e[3])
    assert list(got.exit_reason) == list(e[4]) and np.allclose(got.net_pnl, e[5])
    assert res.counters["ignored_signals"] == 0


# ------------------------------------------------------------ market orders unchanged

def test_market_run_is_identical_to_the_pre_limit_engine():
    """Digest recorded with the engine of commit 2847453, before limit orders."""
    import hashlib

    from strategies.example_dummy import DummyStrategy
    bars, sess = walk_world(pd.bdate_range("2012-01-02", periods=30), seed=5)
    spec = bt.ContractSpec("T", "ES", 0.25, 5.0, 0.61)
    r = bt.run_backtest(bars, sess, DummyStrategy(seed=3, entry_prob=0.02, stop_ticks=12,
                                                  target_ticks=16), spec, CFG)
    s = r.trades.to_csv(index=False) + r.daily.to_csv(index=False) + str(sorted(r.counters.items()))
    assert len(r.trades) == 155
    assert hashlib.sha256(s.replace("\r\n", "\n").encode()).hexdigest() == \
        "443abb62060ef0d7fa54592bf4bd5d4e23e9cf1bd91c8bde88425b700e45c11d"
