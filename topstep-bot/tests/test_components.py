"""components/: the seal, the feature table, setups S1-S8 (hand-checkable),
no look-ahead, skip rules. Synthetic data only."""
import numpy as np
import pandas as pd
import pytest

from components import data, features, setups
from components.base import Exit, Setup, Trigger
from research import precheck_eu_open as pe
from research import precheck_vm_idx as pv
from research import run_grid as g
from research import seal

CT = "America/Chicago"
TICK = 0.25


# ---------------------------------------------------------------- synthetic sessions

def session_bars(d, seed=0, base=100.0, sd_ticks=1.0, drop=(), offset=0.0, instrument=1):
    """One session for date d: ON bars 17:00 (previous evening) .. 08:29 and RTH
    08:30 .. 14:59, a random walk on the tick grid. `drop`: CT minutes of the
    day (RTH) whose bars are removed."""
    rng = np.random.default_rng(seed)
    eve = pd.date_range(f"{(d - pd.Timedelta(days=1)):%Y-%m-%d} 17:00", f"{d:%Y-%m-%d} 14:59",
                        freq="min", tz=CT)
    mins = eve.hour * 60 + eve.minute
    keep = ~((eve.normalize().tz_localize(None) == d) & np.isin(mins, list(drop)))
    t = eve[keep]
    n = len(t)
    steps = np.round(rng.normal(0, sd_ticks, n)) * TICK
    c = base + np.cumsum(steps)
    o = np.r_[base, c[:-1]]
    hi = np.maximum(o, c) + TICK * rng.integers(0, 2, n)
    lo = np.minimum(o, c) - TICK * rng.integers(0, 2, n)
    return pd.DataFrame({"ts_utc": t.tz_convert("UTC"), "ts_chicago": t,
                         "session_date": pd.Timestamp(d), "open": o, "high": hi, "low": lo,
                         "close": c, "volume": rng.integers(1, 50, n), "instrument_id": instrument,
                         "is_roll": False, "adj_offset": offset, "excluded": False})


def world(dates, seed=0, sd=None):
    """Consecutive sessions; each opens at the previous close."""
    frames, px = [], 1000.0
    for k, d in enumerate(dates):
        b = session_bars(d, seed + k, px, sd_ticks=1.0 if sd is None else sd[k])
        px = float(b["close"].iloc[-1])
        frames.append(b)
    bars = pd.concat(frames, ignore_index=True)
    sess = pd.DataFrame({"session_date": list(dates), "closed_at_end": False, "excluded": False,
                         "last_bar_ct": [pd.Timestamp(f"{d:%Y-%m-%d} 14:59", tz=CT) for d in dates]})
    return bars, sess


# ---------------------------------------------------------------- seal

def test_seal_refuses_any_range_touching_2016_2018():
    for a, b in (("2015-12-31", "2016-01-01"), ("2016-06-01", "2016-06-30"), ("2010-06-07", "2018-12-31"),
                 ("2018-12-31", "2018-12-31"), ("2015-12-31T23:59", "2016-01-01T00:00"),
                 ("2016-01-01", "2015-01-01")):
        with pytest.raises(seal.SealError, match="SEALED|explicit"):
            seal.check_range(a, b)
    seal.check_range("2010-06-07", "2015-12-31")
    seal.check_range("2019-01-01", "2022-12-31")            # not development: not the seal's business
    for a, b in ((None, "2015-12-31"), ("2010-06-07", None), (None, None)):
        with pytest.raises(seal.SealError, match="explicit"):
            seal.check_range(a, b)
    assert seal.default_end("2018-12-31") == "2015-12-31"
    assert issubclass(seal.SealError, SystemExit)


def test_seal_bars_check_and_frozen_flag(tmp_path):
    bars = pd.DataFrame({"session_date": pd.to_datetime(["2015-12-30", "2016-01-04"])})
    with pytest.raises(seal.SealError):
        seal.check_bars(bars)
    seal.check_bars(bars.iloc[:1])
    cfg = tmp_path / "research.yaml"
    cfg.write_text('seal: {start: "2016-01-01", end: "2018-12-31", frozen: true}\n', encoding="utf-8")
    seal.check_range("2010-06-07", "2018-12-31", cfg)
    seal.check_bars(bars, cfg)
    assert seal.default_end("2018-12-31", cfg) == "2018-12-31"


def test_every_research_loader_refuses_the_seal_before_reading(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no data may be read")
    monkeypatch.setattr(pd, "read_parquet", boom)
    for call in (lambda: data.load("es", "2015-06-01", "2016-02-01", loader=boom),
                 lambda: data.load("es", "2017-01-01", "2017-12-31", loader=boom),
                 lambda: data.load("es", "2010-06-07", None, loader=boom),
                 lambda: pe.load("es", "2016-01-04", "2016-03-31"),
                 lambda: pv.load("es", "2010-06-07", "2018-12-31"),
                 lambda: g.check_dates("2010-06-07", "2016-01-01"),
                 lambda: g.run_market("orb_tr", "es", "2017-01-01", "2017-06-30", "X",
                                      journal=lambda r: None, log=lambda *a: None)):
        with pytest.raises(seal.SealError):
            call()
    with pytest.raises(SystemExit):
        data.load("es", "2009-01-01", "2015-12-31", loader=boom)         # before development


def test_data_load_filters_and_checks_loaded_bars():
    bars, sess = world(pd.bdate_range("2015-12-28", periods=3))      # 28, 29, 30 Dec
    leak = session_bars(pd.Timestamp("2016-01-04"), 9)
    got, s = data.load("es", "2015-12-28", "2015-12-29",
                       loader=lambda m, a, b: (pd.concat([bars, leak]), sess))
    assert set(got["session_date"].dt.date.astype(str)) == {"2015-12-28", "2015-12-29"}
    assert len(s) == 2


# ---------------------------------------------------------------- feature table

def test_feature_table_values_by_hand():
    d = pd.Timestamp("2012-03-06")
    b = session_bars(d, 1)
    day = b["ts_chicago"].dt.tz_localize(None).dt.normalize() == d
    m = b["ts_chicago"].dt.hour * 60 + b["ts_chicago"].dt.minute
    rth = day & (m >= 510) & (m <= 899)
    on = ~rth & ~(day & (m > 899))
    t = features.build(b, None, with_sigma=False).iloc[0]
    assert t["rth_high"] == b.loc[rth, "high"].max() and t["rth_low"] == b.loc[rth, "low"].min()
    assert t["on_high"] == b.loc[on, "high"].max() and t["on_low"] == b.loc[on, "low"].min()
    assert t["rth_close"] == b.loc[rth & (m == 899), "close"].iloc[0]
    assert t["open_1000"] == b.loc[day & (m == 600), "open"].iloc[0]
    assert t["rth_range_ticks"] == (t["rth_high"] - t["rth_low"]) / TICK
    w = rth & (m <= 599)
    tp = (b.loc[w, "high"] + b.loc[w, "low"] + b.loc[w, "close"]) / 3
    assert t["vwap_pv"] == pytest.approx((tp * b.loc[w, "volume"]).sum())
    assert t["vwap_v"] == b.loc[w, "volume"].sum()
    assert (t["max_rth_gap"], t["full"], t["early"], t["excluded"]) == (0, True, False, False)


def test_vwap_by_hand_on_three_bars():
    d = pd.Timestamp("2012-03-06")
    b = session_bars(d, 2)
    m = b["ts_chicago"].dt.hour * 60 + b["ts_chicago"].dt.minute
    day = b["ts_chicago"].dt.tz_localize(None).dt.normalize() == d
    w = day & (m >= 510) & (m <= 599)
    b.loc[w, ["high", "low", "close", "volume"]] = [101.0, 99.0, 100.0, 0]
    idx = b.index[w][:3]
    b.loc[idx, ["high", "low", "close"]] = [[103, 100, 102], [104, 101, 101], [99, 96, 99]]
    b.loc[idx, "volume"] = [10, 30, 60]
    t = features.build(b, None, with_sigma=False).iloc[0]
    # tp = 101.6667, 102, 98 -> (1016.667 + 3060 + 5880) / 100
    assert t["vwap_pv"] / t["vwap_v"] == pytest.approx((1016.6666667 + 3060 + 5880) / 100)


def test_early_close_means_flat_before_15_00():
    # owner decision 2026-12-05: a 15:15 CT close (2010-2012 Fridays) is a full session
    sess = pd.DataFrame({"session_date": pd.to_datetime(["2012-03-02", "2012-11-23", "2012-03-05", "2012-12-25"]),
                         "closed_at_end": [True, True, False, True],
                         "last_bar_ct": [pd.Timestamp("2012-03-02 15:14", tz=CT),
                                         pd.Timestamp("2012-11-23 12:14", tz=CT),
                                         pd.Timestamp("2012-03-05 16:14", tz=CT), pd.NaT]})
    assert features.early_close(sess).tolist() == [False, True, False, True]
    sess.loc[0, "last_bar_ct"] = pd.Timestamp("2012-03-02 15:03", tz=CT)      # flat 14:59 < 15:00
    assert bool(features.early_close(sess)[0])
    sess.loc[0, "last_bar_ct"] = pd.Timestamp("2012-03-02 15:04", tz=CT)      # flat exactly 15:00
    assert not bool(features.early_close(sess)[0])


def test_gap_rule_early_close_excluded_and_missing_bars():
    dates = pd.bdate_range("2012-03-05", periods=5)
    frames = [session_bars(dates[0], 0),
              session_bars(dates[1], 1, drop=range(700, 716)),                 # 16 missing minutes
              # 18 quiet runs of 3 minutes (none touches 08:30, 09:00, ... 12:00 or 14:59)
              session_bars(dates[2], 2, drop=[m for s in range(521, 880, 20) for m in range(s, s + 3)]),
              session_bars(dates[3], 3, drop=[600, 899]),                     # decision bar, 14:59
              session_bars(dates[4], 4)]
    b = pd.concat(frames, ignore_index=True)
    b.loc[b["session_date"] == dates[4], "excluded"] = True
    sess = pd.DataFrame({"session_date": dates, "closed_at_end": [True, False, False, False, False],
                         "excluded": False})
    t = features.build(b, sess, with_sigma=False)
    assert t["early"].tolist() == [True, False, False, False, False]
    assert t["max_rth_gap"].tolist()[1:4] == [16, 3, 1]
    assert t["excluded"].tolist() == [False] * 4 + [True]
    from research import stage1_setups as s1
    cfg = s1.load_cfg()
    e600 = s1.eligible(t, 600, cfg)
    assert e600.tolist() == [False, False, True, False, False]   # early, 16-min gap, ok, no 10:00 bar, excluded
    assert t["full"].tolist() == [False, True, True, False, False]
    assert s1.eligible(t, 510, cfg).tolist() == [False, False, True, False, False]


# ---------------------------------------------------------------- setups by hand

def hist(n, **cols):
    h = pd.DataFrame({"session_date": pd.bdate_range("2011-01-03", periods=n), "full": True,
                      "excluded": False, "offset": 0.0, "rth_close": 100.0, "rth_high": 101.0,
                      "rth_low": 99.0, "rth_volume": 1000.0, "rth_range_ticks": 40.0,
                      "on_range_ticks": 40.0, "sigma": 0.01})
    for k, v in cols.items():
        h[k] = v
    return h


SESS = {"offset": 0.0, "open_0830": 100.0, "open_1000": 100.0, "on_high": 101.0, "on_low": 99.0,
        "on_range_ticks": 40.0, "sigma": 0.01, "vwap_pv": 100.0 * 500, "vwap_v": 500.0}


def test_s1_sma50_boundary_offsets_and_warmup():
    s1 = setups.S1DailyTrend()
    c = np.full(50, 100.0)
    assert s1.state(hist(50, rth_close=c), SESS) == -1           # C == SMA -> not above
    c2 = c.copy(); c2[-1] = 100.25
    assert s1.state(hist(50, rth_close=c2), SESS) == 1
    assert s1.state(hist(49), SESS) is None
    h = hist(51, rth_close=np.r_[c2, 50.0], full=[True] * 50 + [False])   # a non-full last row is skipped
    assert s1.state(h, SESS) == 1
    # an older contract: closes 10 points lower raw, offset +10 -> same adjusted prices
    h = hist(50, rth_close=c2 - 10, offset=10.0)
    assert s1.state(h, SESS) == 1


def _s2_hist(ret, vol_last):
    lr = np.r_[np.tile([0.01, -0.01], 10), ret]             # 20 prior returns (A = 0.01), then ret
    c = 100 * np.exp(np.r_[0, np.cumsum(lr)])
    return hist(22, rth_close=c, rth_volume=np.r_[np.full(21, 1000.0), vol_last])


def test_s2_all_four_branches():
    s2 = setups.S2VolumeMove()
    assert s2.state(_s2_hist(0.0076, 1200.0), SESS) == -1     # big up move on high volume: fade
    assert s2.state(_s2_hist(0.0076, 800.0), SESS) == 1       # big up move on low volume: follow
    assert s2.state(_s2_hist(-0.0076, 1200.0), SESS) == 1
    assert s2.state(_s2_hist(-0.0076, 800.0), SESS) == -1
    assert s2.state(_s2_hist(0.0076, 1000.0), SESS) == 0      # normal volume
    assert s2.state(_s2_hist(0.0074, 1200.0), SESS) == 0      # move below 0.75 A
    assert s2.state(_s2_hist(0.0076, 1199.0), SESS) == 0
    assert s2.state(hist(21), SESS) is None


def test_s3_s4_above_below_inside_and_adjustment():
    s3, s4 = setups.S3PriorRange(), setups.S4OvernightRange()
    h = hist(3, rth_high=110.0, rth_low=100.0)
    for p, want in ((110.25, 1), (99.75, -1), (110.0, 0), (100.0, 0), (105.0, 0)):
        assert s3.state(h, {**SESS, "open_1000": p}) == want
        assert s4.state(h, {**SESS, "open_1000": p, "on_high": 110.0, "on_low": 100.0}) == want
    # prior session on an older contract 5 points lower: adjusted high = 115
    old = hist(3, rth_high=110.0, rth_low=100.0, offset=5.0)
    assert s3.state(old, {**SESS, "open_1000": 112.0}) == 0
    assert s3.state(hist(0), SESS) is None
    assert s4.state(hist(0), {**SESS, "on_high": np.nan}) is None


def test_s5_vwap_threshold():
    s5 = setups.S5Vwap()
    h = hist(20, rth_range_ticks=40.0)                 # ADR20 = 40 ticks; VWAP = 100
    # d = (P - 100) / 0.25 / 40: 1.5 points = 0.15 exactly
    assert s5.state(h, {**SESS, "open_1000": 101.5}) == 1
    assert s5.state(h, {**SESS, "open_1000": 101.25}) == 0
    assert s5.state(h, {**SESS, "open_1000": 98.5}) == -1
    assert s5.state(hist(19), SESS) is None
    assert s5.state(h, {**SESS, "vwap_v": 0.0}) is None


def test_s6_strictly_smallest_and_ties():
    s6 = setups.S6NR7()
    assert s6.state(hist(7, rth_range_ticks=[10, 9, 8, 7, 6, 5, 4]), SESS) is True
    assert s6.state(hist(7, rth_range_ticks=[10, 9, 8, 4, 6, 5, 4]), SESS) is False   # tie
    assert s6.state(hist(7, rth_range_ticks=[3, 9, 8, 7, 6, 5, 4]), SESS) is False
    assert s6.state(hist(6), SESS) is None


def test_s7_one_and_a_quarter_boundary():
    s7 = setups.S7WideOvernight()
    h = hist(20, on_range_ticks=40.0)
    assert s7.state(h, {**SESS, "on_range_ticks": 50.0}) is True
    assert s7.state(h, {**SESS, "on_range_ticks": 49.0}) is False
    ex = hist(21, on_range_ticks=np.r_[1000.0, np.full(20, 40.0)], excluded=[True] + [False] * 20)
    assert s7.state(ex, {**SESS, "on_range_ticks": 50.0}) is True        # excluded rows ignored
    assert s7.state(hist(19), SESS) is None


def test_s8_strict_median_and_252_warmup():
    s8 = setups.S8HighVol()
    sig = np.r_[np.full(126, 0.01), np.full(126, 0.02)]              # median 0.015
    h = hist(252, sigma=sig)
    assert s8.state(h, {**SESS, "sigma": 0.015}) is False             # equal: not above
    assert s8.state(h, {**SESS, "sigma": 0.0151}) is True
    assert s8.state(hist(251), SESS) is None
    assert s8.state(hist(300, sigma=np.r_[np.full(48, np.nan), sig]), {**SESS, "sigma": 0.02}) is True


def test_component_ids_unique_and_interfaces():
    ids = [s.id for s in setups.SETUPS]
    assert ids == [f"S{i}@v1" for i in range(1, 9)] and len(set(ids)) == 8
    assert all(isinstance(s, Setup) for s in setups.SETUPS)
    assert [s.directional for s in setups.SETUPS] == [True] * 5 + [False] * 3
    assert {s.decision_ct_minute for s in setups.SETUPS} == {510, 600}
    assert Trigger.__doc__ and Exit.__doc__


# ---------------------------------------------------------------- no look-ahead

def test_no_look_ahead_changing_bars_at_or_after_d_and_later_sessions():
    dates = pd.bdate_range("2011-01-03", periods=60)
    bars, sess = world(dates, seed=5)
    base = features.build(bars, sess)
    k = 55
    st0 = {s.id: setups.states(base, s)[k] for s in setups.SETUPS}
    for s in setups.SETUPS:
        D = s.decision_ct_minute
        b = bars.copy()
        day = b["ts_chicago"].dt.tz_localize(None).dt.normalize()
        m = b["ts_chicago"].dt.hour * 60 + b["ts_chicago"].dt.minute
        later = (b["session_date"] > dates[k]) | (
            (b["session_date"] == dates[k]) & (day == dates[k]) & (m > D))
        at_d = (b["session_date"] == dates[k]) & (day == dates[k]) & (m == D)
        rng = np.random.default_rng(1)
        b.loc[later, ["open", "high", "low", "close"]] *= rng.uniform(0.5, 1.5, (int(later.sum()), 1))
        b.loc[later, "volume"] = 1
        # the bar AT D: its open is P0 (known at D); everything else about it is the future
        b.loc[at_d, ["high", "low", "close"]] = [5000.0, 1.0, 1.0]
        b.loc[at_d, "volume"] = 99999
        t = features.build(b, sess)
        assert setups.states(t, s)[k] == st0[s.id], s.id
    assert base["sigma"].iloc[k] == features.build(bars.assign(
        close=np.where(bars["session_date"] >= dates[k], bars["close"] * 1.3, bars["close"])),
        sess)["sigma"].iloc[k]


def test_pre_decision_fields_exclude_the_future():
    assert "open_1000" not in features.PRE_DECISION[510] and "vwap_pv" not in features.PRE_DECISION[510]
    for D, cols in features.PRE_DECISION.items():
        assert not any(c.startswith("rth_") for c in cols)
        assert all(not c.startswith("open_") or int(c[5:7]) * 60 + int(c[7:]) <= D for c in cols)
