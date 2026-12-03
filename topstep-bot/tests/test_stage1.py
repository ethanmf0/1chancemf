"""research/stage1_setups.py: statistics, permutation null, the S8 control,
outputs. Synthetic data only."""
import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from research import stage1_setups as s1
from research import trials
from tests.test_components import world

CFG = s1.load_cfg()


def test_stage1_refuses_dates_after_2015_and_the_seal():
    for end in ("2016-01-01", "2018-12-31", "2019-06-01"):
        with pytest.raises(SystemExit):
            s1.check_dates("2010-06-07", end, CFG)
    with pytest.raises(SystemExit):
        s1.check_dates("2009-01-01", "2015-12-31", CFG)
    s1.check_dates("2010-06-07", "2015-12-31", CFG)
    with pytest.raises(SystemExit):
        s1.main(["--end", "2016-03-31", "--no-export"])


def test_directional_stats_hand_values_and_drift_removal():
    lab = np.array([1, -1, 0, 1])
    r = np.array([2.0, -1.0, 7.0, 4.0])
    years = np.array([2010, 2010, 2011, 2011])
    d = s1.directional_stats(lab, r, 1.0, years)
    # x = 1 x (2 - 1), -1 x (-1 - 1), 1 x (4 - 1) = 1, 2, 3
    assert (d["n"], d["n_long"], d["n_short"]) == (3, 2, 1)
    assert d["E"] == pytest.approx(2.0) and d["t"] == pytest.approx(2.0 / (1.0 / np.sqrt(3)))
    assert d["yearly"][2010]["E"] == pytest.approx(1.5) and d["yearly"][2011]["E"] == pytest.approx(3.0)
    # a pure drift: every day +5, longs and shorts -> E = 0 after removing rbar
    flat = s1.directional_stats(np.array([1, -1, 1, -1]), np.full(4, 5.0), 5.0, years)
    assert flat["E"] == 0.0


def test_range_stats_welch_matches_scipy():
    rng = np.random.default_rng(0)
    r = rng.normal(0, 10, 300)
    lab = rng.random(300) < 0.3
    years = np.repeat([2011, 2012, 2013], 100)
    d = s1.range_stats(lab, r, years)
    a = np.abs(r)
    ref = sps.ttest_ind(a[lab], a[~lab], equal_var=False)
    assert d["t"] == pytest.approx(ref.statistic) and d["E"] == pytest.approx(a[lab].mean() - a[~lab].mean())
    assert (d["n_present"], d["n_absent"]) == (int(lab.sum()), int((~lab).sum()))


def test_year_sign_rule_and_pass_flags():
    yearly = {2010: {"E": 1.0}, 2011: {"E": -2.0}, 2012: {"E": 3.0}, 2013: {"E": float("nan")},
              2014: {"E": 0.5}, 2015: {"E": 0.0}}
    assert s1.year_rule(2.0, yearly) == (3, 5)          # nan has no data; 0 is not the pooled sign
    assert s1.year_rule(-2.0, yearly) == (1, 5)
    f = s1.passes(6.0, 2.0, 4, 6.0, CFG)
    assert f == {"pass_cost": True, "pass_t": True, "pass_years": True, "pass": True}
    assert not s1.passes(5.99, 3.0, 6, 6.0, CFG)["pass"]
    assert not s1.passes(-9.0, -1.99, 6, 6.0, CFG)["pass"]
    assert not s1.passes(9.0, 3.0, 3, 6.0, CFG)["pass"]
    assert s1.passes(-9.0, -3.0, 4, 6.0, CFG)["pass"]


def test_permutation_null_is_seeded_and_separates_a_planted_effect():
    rng = np.random.default_rng(3)
    n = 600
    years = np.repeat(np.arange(2010, 2016), n // 6)
    lab = rng.choice([1, -1, 0], n)
    r = rng.normal(0, 20, n) + 15 * lab                  # a big planted directional effect
    a = s1.null_share(True, lab, r, 0.0, years, 6.0, CFG, seed=7)
    b = s1.null_share(True, lab, r, 0.0, years, 6.0, CFG, seed=7)
    assert a == b and a["perms"] == 1000
    real = s1.directional_stats(lab, r, 0.0, years)
    assert real["E"] > 6 and a["share"] < 0.01           # labels shuffled: no effect left
    pure = rng.normal(0, 20, n)
    nl = s1.null_share(False, lab != 0, pure, 0.0, years, 0.0, {**CFG, "cost_multiple": 0}, seed=1)
    assert 0.0 <= nl["share"] <= 1.0 and nl["E_p5"] < 0 < nl["E_p95"]


@pytest.fixture(scope="module")
def vol_world():
    """~420 sessions with volatility regimes in blocks of 40 sessions (1 or 4
    ticks per bar), so yesterday's sigma predicts today's moves."""
    dates = pd.bdate_range("2010-06-07", periods=420)
    sd = [4.0 if (k // 40) % 2 else 1.0 for k in range(len(dates))]
    return world(dates, seed=11, sd=sd)


@pytest.fixture(scope="module")
def flat_world():
    return world(pd.bdate_range("2010-06-07", periods=420), seed=12)


def test_s8_control_passes_where_high_vol_days_move_more_and_logs_trials(vol_world, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("s1")
    led = trials.Ledger(tmp / "trials.csv", tmp / "trials")
    bars, sess = vol_world
    r = s1.run("2010-06-07", "2015-12-31", out_root=tmp / "out", ledger=led, journal=tmp / "pre.csv",
               loader=lambda m, a, b: (bars, sess), markets=("es",))
    assert r["control_ok"], r["control"]
    s8 = [t for t in r["tests"] if t["setup"] == "S8@v1"]
    assert len(s8) == 4 and all(t["E"] > 0 and t["t"] >= 2 for t in s8)
    assert len(r["tests"]) == 32                                 # 8 setups x 4 horizons x 1 market
    for f in ("tests.csv", "yearly.csv", "overlap.csv", "null.csv", "report.txt", "sessions_per_year.csv"):
        assert (r["out"] / f).exists()
    rows = led.rows()
    assert len(rows) == 32 and {x["family"] for x in rows} == {"stage1_setups"}
    assert rows[0]["variant"] == "S1@v1|h30|es" and rows[0]["daily_file"]
    pre = pd.read_csv(tmp / "pre.csv")
    assert len(pre) == 32 and set(pre["verdict"]) <= {"PASS", "FAIL"}
    assert "S8 control PASSED" in r["report"] and "ES verdict table" in r["report"]
    tests = pd.read_csv(r["out"] / "tests.csv")
    assert set(tests["horizon"]) == {"h30", "h60", "h120", "close"}
    ov = pd.read_csv(r["out"] / "overlap.csv")
    assert len(ov) == 64 and (ov.loc[ov["setup"] == ov["with"], "share"].dropna() == 1.0).all()


def test_control_failure_writes_outputs_but_logs_nothing(flat_world, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("s1f")
    led = trials.Ledger(tmp / "trials.csv", tmp / "trials")
    bars, sess = flat_world
    r = s1.run("2010-06-07", "2015-12-31", out_root=tmp / "out", ledger=led, journal=tmp / "pre.csv",
               loader=lambda m, a, b: (bars, sess), markets=("es",))
    assert not r["control_ok"] and "CONTROL FAILED" in r["report"]
    assert (r["out"] / "tests.csv").exists()
    assert led.rows() == [] and not (tmp / "pre.csv").exists()


def test_control_rule():
    t = lambda E, tt, m="es", h="h30": {"setup": "S8@v1", "market": m, "horizon": h, "E": E, "t": tt}  # noqa: E731
    assert s1.control([t(1.0, 2.0), t(5.0, 9.0, "nq")])[0]
    assert not s1.control([t(1.0, 2.0), t(5.0, 1.99, "nq")])[0]
    assert not s1.control([t(-1.0, 3.0)])[0]
    assert not s1.control([])[0]
