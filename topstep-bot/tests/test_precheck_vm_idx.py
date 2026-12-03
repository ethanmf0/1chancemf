"""Tests for research/precheck_vm_idx.py on hand-made sessions."""
import math

import numpy as np
import pandas as pd
import pytest

from research import precheck_vm_idx as pv
from research import topstep_sim as ts

CT = "America/Chicago"


def session(day, prev_day, price=lambda i: 1000.0, drop=(), excluded=False,
            end="15:59", low_at=None):
    """Bars every minute from prev_day 17:00 to day `end` CT. price(i) gives
    the bar's open and close for minute i (0 = 17:00). low_at: {i: low}."""
    rng = pd.date_range(f"{prev_day} 17:00", f"{day} {end}", freq="min", tz=CT)
    keep = [i for i in range(len(rng)) if rng[i].strftime("%H:%M") not in drop
            and i not in drop]
    rng = rng[keep]
    px = np.array([price(i) for i in keep], dtype=float)
    lo = px - 0.25
    for j, i in enumerate(keep):
        if low_at and i in low_at:
            lo[j] = low_at[i]
    return pd.DataFrame({
        "ts_utc": rng.tz_convert("UTC"), "ts_chicago": rng,
        "session_date": pd.Timestamp(day), "open": px, "high": px + 0.25,
        "low": lo, "close": px, "volume": 1, "instrument_id": 1,
        "is_roll": False, "adj_offset": 0.0, "excluded": excluded})


def early_sessions(day, last_ct):
    return pd.DataFrame({"session_date": [pd.Timestamp(day)], "closed_at_end": [True],
                         "last_bar_ct": [pd.Timestamp(f"{day} {last_ct}", tz=CT)]})


def idx_of(hhmm):
    h, m = map(int, hhmm.split(":"))
    return (h * 60 + m - 17 * 60) % (24 * 60)


def ramp(i):
    """0.25 per minute: bar i opens and closes at 1000 + i / 4."""
    return 1000.0 + i * 0.25


# ------------------------------------------------------------ entry and exit

def test_entry_1700_open_and_exit_1459_close():
    r = pv.session_table(session("2015-03-04", "2015-03-03", ramp), None).iloc[0]
    assert r.status == "valid"
    assert (r.entry_ct, r.exit_ct) == (17 * 60, 14 * 60 + 59)
    assert r.entry == 1000.0
    assert r.exit == 1000.0 + idx_of("14:59") * 0.25


def test_later_entry_bar_up_to_1704_and_1705_is_too_late():
    r = pv.session_table(session("2015-03-04", "2015-03-03", ramp,
                                 drop={"17:00", "17:01", "17:02", "17:03"}), None).iloc[0]
    assert r.status == "valid" and r.entry_ct == 17 * 60 + 4 and r.entry == 1001.0
    gone = {f"17:0{m}" for m in range(5)}
    r2 = pv.session_table(session("2015-03-04", "2015-03-03", ramp, drop=gone), None).iloc[0]
    assert r2.status == "missing_entry"


def test_early_close_exits_at_its_cutoff():
    # market closes 12:15 CT (last bar 12:14): cutoff = 12:15 - 5 = 12:10, exit 12:09 close
    bars = session("2015-11-27", "2015-11-26", ramp, end="12:14")
    r = pv.session_table(bars, early_sessions("2015-11-27", "12:14")).iloc[0]
    assert r.status == "valid" and r.exit_ct == 12 * 60 + 9
    assert r.exit == 1000.0 + idx_of("12:09") * 0.25


def test_sunday_1700_entry_for_monday():
    r = pv.session_table(session("2015-03-02", "2015-03-01", ramp), None).iloc[0]
    assert r.status == "valid" and r.entry == 1000.0
    assert r.session_date == pd.Timestamp("2015-03-02")


def test_gap_rule_runs_not_totals():
    fifteen = {f"02:{m:02d}" for m in range(10, 25)}
    sixteen = fifteen | {"02:25"}
    many = {f"{h:02d}:{m:02d}" for h in (20, 1, 9) for m in range(0, 60, 2)}
    st = lambda d: pv.session_table(session("2015-03-04", "2015-03-03", ramp, drop=d),
                                    None).iloc[0]
    assert st(fifteen).status == "valid"
    r = st(sixteen)
    assert r.status == "gap" and r.max_gap == 16
    assert st(many).status == "valid"


def test_excluded_session_skipped():
    bars = pd.concat([session("2015-03-04", "2015-03-03", excluded=True),
                      session("2015-03-05", "2015-03-04")], ignore_index=True)
    t = pv.session_table(bars, None)
    assert list(t.status) == ["excluded", "valid"]


def test_rv_by_hand_and_low():
    prices = {0: 100.0, 1: 101.0, 2: 100.0}
    px = lambda i: prices.get(i, 100.0)
    r = pv.session_table(session("2015-03-04", "2015-03-03", px,
                                 low_at={idx_of("09:00"): 90.0}), None).iloc[0]
    assert r.rv == pytest.approx(math.log(101 / 100) ** 2 + math.log(100 / 101) ** 2)
    assert r.low == 90.0


def test_rv_stops_at_the_exit_bar():
    px = lambda i: 100.0 if i <= idx_of("14:59") else 200.0     # jump at 15:00: ignored
    r = pv.session_table(session("2015-03-04", "2015-03-03", px), None).iloc[0]
    assert r.rv == 0.0


# ------------------------------------------------------------ sigma and HIGH

def vol_table(rvs, status=None):
    n = len(rvs)
    return pd.DataFrame({"session_date": pd.bdate_range("2011-01-03", periods=n),
                         "status": status or ["valid"] * n, "rv": rvs})


def test_sigma_by_hand_and_only_prior_sessions():
    rvs = [float(i + 1) for i in range(30)]
    t = pv.add_vol(vol_table(rvs), n_rv=21, n_med=5)
    assert t.sigma.iloc[:21].isna().all()                 # 20 priors or fewer: none
    assert t.sigma.iloc[21] == pytest.approx(math.sqrt(np.mean(rvs[0:21])))
    assert t.sigma.iloc[25] == pytest.approx(math.sqrt(np.mean(rvs[4:25])))
    # changing session 25 or later leaves sigma_25 unchanged
    rvs2 = rvs[:25] + [1e6] * 5
    assert pv.add_vol(vol_table(rvs2), 21, 5).sigma.iloc[25] == t.sigma.iloc[25]


def test_sigma_skips_invalid_sessions():
    rvs = [1.0] * 21 + [999.0] + [4.0]
    st = ["valid"] * 21 + ["gap"] + ["valid"]
    t = pv.add_vol(vol_table(rvs, st), 21, 5)
    assert t.sigma.iloc[22] == pytest.approx(1.0)          # gap session's RV not used
    assert t.sigma.iloc[21] == pytest.approx(1.0)          # gap session still has a sigma
    assert not t.common.iloc[21]


def test_high_strict_and_needs_full_history():
    # sigma values come out as sqrt(mean of 1 RV) with n_rv=1: sigma_i = sqrt(rv_{i-1})
    rvs = [float(v) ** 2 for v in [1, 2, 3, 4, 5, 3, 3.5, 9]]
    t = pv.add_vol(vol_table(rvs), n_rv=1, n_med=5)
    # sigma: [nan, 1, 2, 3, 4, 5, 3, 3.5]
    assert t.sigma_median.iloc[:6].isna().all()           # 4 priors at row 5: none
    assert t.sigma_median.iloc[6] == 3.0                   # median(1..5)
    assert t.high.iloc[6] == 0.0                           # 3 == 3: not high
    assert t.sigma_median.iloc[7] == 3.0                   # median(2,3,4,5,3)
    assert t.high.iloc[7] == 1.0
    assert list(t.common) == [False] * 6 + [True, True]


# ------------------------------------------------------------ sizing and costs

def test_k_calibration_and_rounding():
    s = np.array([0.5, 1.0, 2.0, 4.0])
    k = pv.calibrate_k(s)
    assert np.mean(k / s) == pytest.approx(1.0)
    assert list(pv.round_half_up([0.49, 0.5, 1.5, 2.5])) == [0, 1, 2, 3]
    sig = np.array([1 / 0.49, 1 / 0.5, 1 / 1.5, 1 / 3.0, 1 / 9.0])
    assert list(pv.exposure("V1", 2, sig, [0] * 5, 1.0)) == [0, 1, 2, 2, 2]
    assert list(pv.exposure("V1", 4, sig, [0] * 5, 1.0)) == [0, 1, 2, 3, 4]
    assert list(pv.exposure("V2", 4, sig, [0, 1, 0, 1, 0], 1.0)) == [0, 0, 2, 0, 4]
    assert list(pv.exposure("V0", 2, sig, [1] * 5, 1.0)) == [2] * 5


def test_costs_from_config():
    assert pv.cost_per_contract("MES", 1) == pytest.approx(3.72)
    assert pv.cost_per_contract("MES", 2) == pytest.approx(6.22)
    assert pv.cost_per_contract("MNQ", 1) == pytest.approx(2.22)
    assert pv.cost_per_contract("MNQ", 2) == pytest.approx(3.22)


def test_pnl_zero_exposure_has_no_cost_and_min_intraday():
    c = pd.DataFrame({"entry": [2000.0, 2000.0], "exit": [2010.0, 1990.0],
                      "low": [1995.0, 1980.0]})
    p = pv.pnl(c, [2, 0], "MES", 1)
    assert list(p["gross"]) == [100.0, 0.0]
    assert list(p["cost"]) == pytest.approx([7.44, 0.0])
    assert list(p["net"]) == pytest.approx([92.56, 0.0])
    assert p["mn"][0] == pytest.approx(-50.0 - 7.44) and p["mn"][1] == 0.0
    assert list(p["notional"]) == [20000.0, 0.0]


def test_cost_drag_by_hand():
    yrs = np.array([2012, 2012, 2013])
    cost = np.array([3.72, 3.72, 0.0])
    notional = np.array([7000.0, 9000.0, 0.0])
    held = np.array([True, True, False])
    d = pv.cost_drag(yrs, cost, notional, held)
    assert d[2012] == pytest.approx(100 * 7.44 / 8000)
    assert math.isnan(d[2013]) and math.isnan(d[2010])


# ------------------------------------------------------------ year rule, verdict

def test_year_rule():
    nan = float("nan")
    ok = pv.year_rule({2011: 100.0, 2012: 100.0, 2013: -50.0, 2014: nan})
    assert ok[0] and ok[1] == 50.0 and ok[2] == 100.0 and ok[3] == 200.0
    one_big = pv.year_rule({2011: 300.0, 2012: 100.0, 2013: 50.0})
    assert not one_big[0]                                 # 300 > 0.5 x 450
    wo = pv.year_rule({2011: 100.0, 2012: 100.0, 2013: -150.0})
    assert not wo[0]                                      # net without best = -50


def cell(sharpe, net, yr=True):
    return {"sharpe": sharpe, "roll_exp_net": net, "year_rule": yr}


def grid(es, nq):
    """es/nq: {cap: (V0, V1, V2)} cells; missing caps get a dull default."""
    dull = (cell(0.5, 10), cell(0.5, 10), cell(0.5, 10))
    out = {}
    for m, g in (("es", es), ("nq", nq)):
        for c in pv.CAPS:
            for v, x in zip(pv.VARIANTS, g.get(c, dull)):
                out[(m, v, c)] = x
    return out


def test_verdict_pass_kill_inconclusive():
    p = pv.verdict(grid({2: (cell(0.3, -50), cell(0.45, 0), cell(0.6, 20))}, {}))
    assert p[0] == "PASS" and "ES cap 2" in p[1]
    # same, but V2 fails the year rule: no pass; one step is there so not kill -> INCONCLUSIVE
    i = pv.verdict(grid({2: (cell(0.3, -50), cell(0.45, 0), cell(0.6, 20, yr=False))}, {}))
    assert i[0] == "INCONCLUSIVE"
    # 0.39 is short of 0.3 + 0.1 everywhere else too: kill on Sharpe steps
    k1 = pv.verdict(grid({2: (cell(0.3, -50), cell(0.39, 0), cell(0.6, 20))}, {}))
    assert k1[0] == "KILL" and "Sharpe" in k1[1]
    # Sharpe steps fine on NQ cap 1 but V2 exp net <= 0 everywhere
    bad = (cell(0.5, -1), cell(0.5, -1), cell(0.5, 0))
    k2 = pv.verdict(grid({c: bad for c in pv.CAPS},
                         {1: (cell(0.1, 5), cell(0.3, 1), cell(0.5, 0))}
                         | {c: bad for c in (2, 4)}))
    assert k2[0] == "KILL" and "expected net" in k2[1]


def test_verdict_nan_sharpe_counts_as_no_step():
    nan = float("nan")
    k = pv.verdict(grid({c: (cell(0.5, 5), cell(nan, 5), cell(nan, 5)) for c in pv.CAPS},
                        {c: (cell(0.5, 5), cell(nan, 5), cell(nan, 5)) for c in pv.CAPS}))
    assert k[0] == "KILL"


# ------------------------------------------------------------ common sample, Topstep

def test_common_sample_same_sessions_for_all_variants():
    rng = np.random.default_rng(3)
    n = 40
    t = pd.DataFrame({"session_date": pd.bdate_range("2011-01-03", periods=n),
                      "status": ["valid"] * n, "rv": rng.uniform(1e-5, 4e-5, n),
                      "entry": 1300.0, "exit": 1301.0 + rng.normal(0, 5, n),
                      "low": 1290.0})
    t.loc[30, "status"] = "gap"
    t = pv.add_vol(t, n_rv=3, n_med=5)
    r = pv.analyse(t, "es", rules=None)
    assert r["n"] == int(t.common.sum()) and r["n"] > 0
    s = r["sessions"]
    assert len(s) == r["n"] and not (s.session_date == t.session_date[30]).any()
    for v in pv.VARIANTS:
        for c in pv.CAPS:
            assert len(s[f"{v}_C{c}_net_base"]) == r["n"]
            st = r["cells"][("es", v, c, "base")]
            assert st["held"] == int((s[f"{v}_C{c}_expo"] > 0).sum())
    assert np.mean(r["k"] / s.sigma) == pytest.approx(1.0)


def test_topstep_series():
    s = pv.topstep_series(["2012-01-03", "2012-01-04"], [10.0, 0.0], [-5.0, 0.0], [2, 0])
    assert s.net == [10.0, 0.0] and s.mn == [-5.0, 0.0] and s.trd == [1, 0]
    assert s.dates[1] - s.dates[0] == 1
    rules = ts.load_rules()
    long_s = pv.topstep_series(pd.bdate_range("2012-01-02", periods=200),
                               [100.0] * 200, [0.0] * 200, [1] * 200)
    idx = ts.make_paths(200, 5, 180, 5, 1)
    r = pv.topstep(long_s, rules, idx)
    assert r["roll_pass_pct"] == 100.0 and r["boot_pass_pct"] == 100.0
    assert r["roll_starts"] == 21


# ------------------------------------------------------------ guards

def test_date_guard_refuses_2019_and_pre_2010(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no file may be read")
    monkeypatch.setattr(pd, "read_parquet", boom)
    for start, end in (("2010-06-07", "2019-01-02"), ("2009-01-01", "2018-12-31")):
        with pytest.raises(SystemExit):
            pv.main(["--start", start, "--end", end])
        with pytest.raises(SystemExit):
            pv.load("es", start, end)


def test_the_loader_never_opens_holdout_files(monkeypatch):
    opened = []
    real = pd.read_parquet

    def spy(path, *a, **k):
        opened.append(str(path))
        return real(path, *a, **k)
    monkeypatch.setattr(pd, "read_parquet", spy)
    try:
        pv.load("es", "2015-12-01", "2015-12-31")   # 2016-2018 is sealed
    except FileNotFoundError:
        pass
    assert opened and not any("holdout" in p for p in opened)
