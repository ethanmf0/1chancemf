"""components/intraday.py and components/triggers.py (menu v1 T1-T7):
hand-checked events and no look-ahead. Synthetic data only."""
import numpy as np
import pandas as pd
import pytest

from components import intraday as I
from components import triggers as T
from components.features import TICK
from research import combo_engine as ce

CT = "America/Chicago"


def walk_world(dates, seed=0, sd=3.0, last="15:59"):
    """Consecutive sessions 17:00 (previous evening) .. `last`, random walk on
    the tick grid, each session opening at the previous close."""
    frames, px = [], 1000.0
    for k, d in enumerate(dates):
        rng = np.random.default_rng(seed + k)
        t = pd.date_range(f"{(d - pd.Timedelta(days=1)):%Y-%m-%d} 17:00", f"{d:%Y-%m-%d} {last}",
                          freq="min", tz=CT)
        n = len(t)
        c = px + np.cumsum(np.round(rng.normal(0, sd, n))) * TICK
        o = np.r_[px, c[:-1]]
        hi = np.maximum(o, c) + TICK * rng.integers(0, 3, n)
        lo = np.minimum(o, c) - TICK * rng.integers(0, 3, n)
        frames.append(pd.DataFrame({"ts_utc": t.tz_convert("UTC"), "ts_chicago": t, "session_date": d,
                                    "open": o, "high": hi, "low": lo, "close": c,
                                    "volume": rng.integers(1, 50, n), "instrument_id": 1,
                                    "is_roll": False, "adj_offset": 0.0, "excluded": False}))
        px = float(c[-1])
    bars = pd.concat(frames, ignore_index=True)
    sess = pd.DataFrame({"session_date": list(dates), "closed_at_end": False, "excluded": False,
                         "last_bar_ct": [pd.Timestamp(f"{d:%Y-%m-%d} {last}", tz=CT) for d in dates]})
    return bars, sess


def sess_from(c, h=None, l=None, start_ct=8 * 60 + 30, levels=(), v=None, c20med=None):
    """A bare Session from close prices (RTH minutes from start_ct)."""
    c = np.asarray(c, float)
    n = len(c)
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) if h is None else np.asarray(h, float)
    l = np.minimum(o, c) if l is None else np.asarray(l, float)
    v = np.ones(n) if v is None else np.asarray(v, float)
    ct = start_ct + np.arange(n)
    ts = 1_000_000 + np.arange(n)
    rth = (ct >= I.RTH_FIRST) & (ct <= I.RTH_LAST)
    vw, sd, nr = I.running_vwap(h, l, c, v, rth)
    c20 = I.c20_before(h, l)
    return I.Session(pd.Timestamp("2012-03-01"), o, h, l, c, v, ts, ct, int(ts[-1]) + 100, True,
                     [I.Level(k, p) for k, p in levels], 100.0, vw, sd, nr, I.atr1_ticks(h, l, c),
                     I.atr5_ticks(ts, h, l, c), c20, I.c20_by_minute(ct, c20),
                     c20med if c20med is not None else np.full(len(I.C20_MINUTES), np.nan))


# ---------------------------------------------------------------- intraday pieces

def test_running_vwap_and_sd_by_hand():
    h, l, c = np.array([10., 11, 12]), np.array([8., 9, 10]), np.array([9., 10, 11])
    v = np.array([1., 3, 0])
    rth = np.array([False, True, True])
    vw, sd, n = I.running_vwap(h, l, c, v, rth)
    assert np.isnan(vw[0]) and list(n) == [0, 1, 2]
    assert vw[1] == pytest.approx(10.0) and vw[2] == pytest.approx(10.0)      # zero volume adds nothing
    vw2, sd2, _ = I.running_vwap(h, l, c, np.array([1., 1, 1]), np.array([True, True, True]))
    assert vw2[2] == pytest.approx(10.0) and sd2[2] == pytest.approx(np.sqrt(2 / 3))


def test_atr5_uses_completed_clock_aligned_bars_only():
    ts = np.arange(100, 200)                       # epoch minutes, 100 = start of a 5-min bar
    h = np.full(100, 10.0) + np.arange(100) * 0.0
    l = np.full(100, 10.0)
    c = np.full(100, 10.0)
    h[37] = 12.0                                   # inside 5-min bar 135..139 (index 7)
    a = I.atr5_ticks(ts, h, l, c, n=2)
    # 5-min bar i completes at minute 100 + 5(i+1); at the close of 1-min bar k (time ts+1)
    k_before = 38                                  # time 139: bar 7 not complete
    k_done = 39                                    # time 140: bar 7 complete -> mean(TR6, TR7) = 1 point
    assert a[k_before] == pytest.approx(0.0)
    assert a[k_done] == pytest.approx(1.0 / TICK)
    assert np.isnan(a[3])                          # fewer than 2 completed 5-min bars


def test_c20_before_and_by_minute():
    h = np.arange(30.0)
    l = h - 1
    c20 = I.c20_before(h, l)
    assert np.isnan(c20[19]) and c20[20] == pytest.approx((19 - (-1)) / TICK)
    ct = np.arange(I.T3_FIRST - 5, I.T3_FIRST + 25)
    bm = I.c20_by_minute(ct, c20)
    assert bm[20] == c20[25] and np.isnan(bm[0]) and np.isnan(bm[30])    # k 5 < 20; minute 09:30 absent


# ---------------------------------------------------------------- triggers by hand

def ev(t, s):
    k, sd, lv = t.events(s)
    return list(zip(k.tolist(), sd.tolist(), lv.tolist()))


def test_t1_break_needs_close_two_ticks_through_from_the_other_side():
    lv = 100.0
    s = sess_from([99.5, 100.0, 100.5, 100.25, 99.5, 99.25], levels=[("PDH", lv)])
    key = I.Level("PDH", lv).key
    # bar 2: prev close 100.0 (at the level), close 100.5 = 2 ticks above -> long
    # bar 4: prev close 100.25 >= level, close 99.5 = 2 ticks below -> short
    assert ev(T.BY_CODE["T1"], s) == [(2, 1, key), (4, -1, key)]
    # bar 1 closes only 1 tick through; bar 2 is 3 ticks through but its previous close is above
    s2 = sess_from([99.5, 100.25, 100.75], levels=[("PDH", lv)])
    assert ev(T.BY_CODE["T1"], s2) == []


def test_t2_rejection_from_below_and_above():
    lv = 100.0
    c = [99.0, 98.75, 98.5]
    h = [99.0, 99.5, 98.75]                      # bar 1 high 2 ticks under the level, close 5 ticks under
    s = sess_from(c, h=h, levels=[("ONH", lv)])
    assert ev(T.BY_CODE["T2"], s) == [(1, -1, I.Level("ONH", lv).key)]
    s_close = sess_from([99.0, 99.25], h=[99.0, 100.0], levels=[("ONH", lv)])   # close only 3 ticks back
    assert ev(T.BY_CODE["T2"], s_close) == []
    s_long = sess_from([101.0, 101.25], l=[101.0, 100.5], levels=[("ONL", lv)])
    assert ev(T.BY_CODE["T2"], s_long) == [(1, 1, I.Level("ONL", lv).key)]


def test_t3_compression_breakout():
    n = 60
    c = np.full(n, 100.0)
    c[40] = 100.5                                     # close above the flat 20-bar high
    h, l = np.maximum(c, np.r_[c[0], c[:-1]]), np.minimum(c, np.r_[c[0], c[:-1]])
    s = sess_from(c, h=h, l=l, start_ct=I.T3_FIRST - 30,
                  c20med=np.full(len(I.C20_MINUTES), 4.0))   # C20 = 0 <= 0.5 x 4 ticks
    assert ev(T.BY_CODE["T3"], s) == [(40, 1, -1)]
    s.c20med = np.full(len(I.C20_MINUTES), np.nan)    # no reference -> never compressed
    assert ev(T.BY_CODE["T3"], s) == []
    s_early = sess_from(c, h=h, l=l, start_ct=I.T3_FIRST - 41, c20med=np.full(len(I.C20_MINUTES), 4.0))
    assert ev(T.BY_CODE["T3"], s_early) == []         # bar 40 starts 08:59: outside T3's window


def test_t5_band_fade_every_bar_beyond_two_sd():
    c = np.r_[np.tile([100.0, 100.5], 15), 103.0, 103.0, 99.0]
    s = sess_from(c)
    k = ev(T.BY_CODE["T5"], s)
    assert (30, -1, -1) in k
    assert all(x[0] >= 19 for x in k)                 # at least 20 RTH bars


def test_t7_failed_break_within_five_bars():
    lv = 100.0
    key = I.Level("PDL", lv).key
    c = [99.5, 100.5, 100.25, 100.0, 99.5, 99.0]      # up-break at 1, back 2 ticks below at 4
    s = sess_from(c, levels=[("PDL", lv)])
    assert ev(T.BY_CODE["T7"], s) == [(4, -1, key)]
    c_late = [99.5, 100.5, 100.5, 100.5, 100.5, 100.5, 100.5, 99.5]   # back only after 6 bars
    assert ev(T.BY_CODE["T7"], sess_from(c_late, levels=[("PDL", lv)])) == []


def test_t4_touch_arms_then_later_bar_fires():
    # rising VWAP: an up-trend, a dip touching VWAP, then a bar closing above the prior high
    c = list(np.linspace(100, 104, 20)) + [102.5, 103.0, 104.5]
    s = sess_from(c)
    fires = ev(T.BY_CODE["T4"], s)
    assert (22, 1, -1) in fires and all(sd == 1 for _, sd, _ in fires)
    prev = -1
    for k0, _, _ in fires:
        assert s.c[k0] > s.vwap[k0] and s.c[k0] > s.h[k0 - 1] and s.vwap[k0] > s.vwap[k0 - 10]
        assert any(s.l[j] <= s.vwap[j] + 2 * TICK for j in range(prev + 1, k0))   # armed by an EARLIER bar
        prev = k0
    assert not any(k == 21 for k, _, _ in fires)      # 21 closes above VWAP but not above the prior high


def test_t6_impulse_pullback_resume():
    base = [100.0] * 60                               # quiet: ATR1 ~ small
    imp = list(np.linspace(100.25, 106.0, 10))        # impulse 106 - 99.75 = 6.25 points > 8 x ATR1 (~0.6)
    pb = [104.5, 103.5]                               # retrace 24%, then 40% = the pullback
    res = [105.0]                                     # closes above the previous high (104.75)
    c = np.array(base + imp + pb + res)
    o = np.r_[c[0], c[:-1]]
    h, l = np.maximum(o, c) + 0.25, np.minimum(o, c) - 0.25
    s = sess_from(c, h=h, l=l, start_ct=I.RTH_FIRST - 40)
    got = ev(T.BY_CODE["T6"], s)
    assert got == [(len(c) - 1, 1, -1)]


# ---------------------------------------------------------------- no look-ahead

@pytest.mark.parametrize("code", [t.code for t in T.TRIGGERS])
def test_trigger_events_do_not_depend_on_later_bars(code):
    dates = pd.bdate_range("2012-02-01", periods=26)
    bars, sess = walk_world(dates, seed=11)
    cfg = ce.load_cfg()
    S = ce.build_market(bars, sess, "es", cfg)
    last = S[-1]
    k0 = int(np.flatnonzero(last.ct == 11 * 60)[0])       # perturb everything after 11:00
    b2 = bars.copy()
    day = b2["session_date"] == dates[-1]
    tsc = b2["ts_chicago"]
    after = day & ((tsc.dt.hour * 60 + tsc.dt.minute) > 11 * 60) & (tsc.dt.date == dates[-1].date())
    rng = np.random.default_rng(99)
    shift = np.cumsum(np.round(rng.normal(0, 6, after.sum()))) * TICK
    for col in ("open", "high", "low", "close"):
        b2.loc[after, col] = b2.loc[after, col] + shift
    b2.loc[after, "high"] = b2.loc[after, ["open", "high", "low", "close"]].max(axis=1)
    b2.loc[after, "low"] = b2.loc[after, ["open", "high", "low", "close"]].min(axis=1)
    b2.loc[after, "volume"] = rng.integers(1, 500, after.sum())
    S2 = ce.build_market(b2, sess, "es", cfg)
    t = T.BY_CODE[code]
    for a, b in zip(S[:-1], S2[:-1]):                     # earlier sessions: identical
        assert ev(t, a) == ev(t, b)
    e1 = [x for x in ev(t, last) if x[0] <= k0]
    e2 = [x for x in ev(t, S2[-1]) if x[0] <= k0]
    assert e1 == e2
