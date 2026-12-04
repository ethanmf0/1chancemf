"""research/procedure.py: P1 / P1b rounds on stored trades (synthetic)."""
import math

import numpy as np
import pandas as pd
import pytest

from research import procedure as pr

CFG = pr.load_config()


def test_config_matches_registered_procedures():
    # values from journal/research/adaptive-procedure-and-menu-versions.md 4.2-4.4
    r = CFG["rounds"]
    assert [(k, r[k]["train_start"], r[k]["train_end"], r[k]["trade_year"], r[k]["use"]) for k in r] == [
        ("R1", "2010-06-07", "2012-12-31", 2013, "design"), ("R2", "2011-01-01", "2013-12-31", 2014, "design"),
        ("R3", "2012-01-01", "2014-12-31", 2015, "design"), ("R4", "2013-01-01", "2015-12-31", 2016, "sealed"),
        ("R5", "2014-01-01", "2016-12-31", 2017, "sealed"), ("R6", "2015-01-01", "2017-12-31", 2018, "sealed")]
    c = CFG["common"]
    assert c["rule1_min_trades"] == {"R1": 65, "R2": 75, "R3": 75, "R4": 75, "R5": 75, "R6": 75}
    assert (c["rule1_min_per_full_year"], c["rule1_min_partial_2010"]) == (15, 8)
    assert (c["rule5_min_positive_years"], c["rule5_max_year_share"], c["rule6_drop_best_share"]) == (2, 0.5, 0.05)
    assert (c["sharpe_periods"], c["top_n"], c["max_corr"]) == (252, 3, 0.7)
    assert CFG["procedures"] == {"P1": {"min_gross_ticks": {"es": 6.0, "nq": 8.8}, "min_t": 3.0},
                                 "P1b": {"min_gross_ticks": {"es": 4.5, "nq": 6.6}, "min_t": 2.0}}
    assert CFG["design_screen"]["persistence_max_p"] == 0.10
    assert CFG["proc_null"]["shuffles"] == 500


DATES = np.arange(np.datetime64("2010-06-07", "D"), np.datetime64("2016-01-01", "D"))
DATES = DATES[np.is_busday(DATES)]


def make(trades: list, combos: list) -> pr.Universe:
    """trades: (combo, date str, entry, exit, gross)."""
    di = {str(d): i for i, d in enumerate(DATES)}
    t = pd.DataFrame(trades, columns=["combo", "date", "entry", "exit", "gross"])
    cdf = pd.DataFrame(combos, columns=["combo_id", "cell", "exit", "market"])
    tv = np.where(cdf["market"] == "es", 1.25, 0.5)
    c1 = np.where(cdf["market"].to_numpy()[t["combo"]] == "es", 3.72, 2.22)
    return pr.Universe(DATES, cdf, tv, t["combo"].to_numpy(), t["date"].map(di).to_numpy(),
                       t["entry"].to_numpy(), t["exit"].to_numpy(), t["gross"].to_numpy(float),
                       c1, c1 + 2.5)


def days_in(year, k, rng=None, offset=0):
    d = DATES[(DATES >= np.datetime64(f"{year}-01-01")) & (DATES <= np.datetime64(f"{year}-12-31"))]
    return [str(x) for x in d[offset:offset + k]]


def stream(combo, years_counts, gross_fn, entry=930, hold=30):
    out = []
    for y, k in years_counts.items():
        for j, d in enumerate(days_in(y, k)):
            out.append((combo, d, entry, entry + hold, gross_fn(y, j)))
    return out


ES1 = [("a", "cellA", "e1", "es")]


def r1_stats(trades, combos=ES1, rname="R1"):
    U = make(trades, combos)
    R = pr.Realised(U, pr.View.identity(U.D))
    rc = CFG["rounds"][rname]
    return pr.round_stats(R, pr._slots(U, rc["train_start"], rc["train_end"]), rname, CFG)


def test_rule1_counts_and_2010_minimum():
    g = lambda y, j: 10.0                                                   # noqa: E731
    st = r1_stats(stream(0, {2010: 8, 2011: 29, 2012: 28}, g))
    assert st["n"][0] == 65 and st["r1"][0]
    assert not r1_stats(stream(0, {2010: 7, 2011: 30, 2012: 28}, g))["r1"][0]       # 2010 < 8
    assert not r1_stats(stream(0, {2010: 20, 2011: 14, 2012: 31}, g))["r1"][0]      # 2011 < 15
    assert not r1_stats(stream(0, {2010: 8, 2011: 28, 2012: 28}, g))["r1"][0]       # 64 total


def test_t_gross_ticks_and_year_rule_by_hand():
    vals = {2010: [30.0, 0.0], 2011: [12.0, 4.0], 2012: [8.0, 6.0]}
    tr = []
    for y, (a, b) in vals.items():
        tr += stream(0, {y: 30}, lambda y_, j, a=a, b=b: a if j % 2 == 0 else b)
    st = r1_stats(tr)
    gross = np.array(sum(([a, b] * 15 for a, b in vals.values()), []))
    net = gross - 3.72
    assert st["gross_ticks"][0] == pytest.approx(gross.mean() / 1.25)
    assert st["t"][0] == pytest.approx(net.mean() / (net.std(ddof=1) / math.sqrt(90)))
    yearly = [15 * (a + b) - 30 * 3.72 for a, b in vals.values()]      # 338.4, 128.4, 98.4
    assert st["net1"][0] == pytest.approx(sum(yearly))
    # 3 positive years, net without the best year 226.8 > 0, but best 338.4 > 50% of 565.2 -> fail
    assert not st["r5"][0]
    tr2 = []
    for y, (a, b) in {2010: [12, 4], 2011: [12, 4], 2012: [8, 6]}.items():
        tr2 += stream(0, {y: 30}, lambda y_, j, a=a, b=b: a if j % 2 == 0 else b)
    assert r1_stats(tr2)["r5"][0]


def test_drop_best_uses_ceil_of_five_percent():
    net = np.array([10.0] + [1.0] * 20)                 # 21 trades -> drop ceil(1.05) = 2
    assert pr.drop_best_net(net, 0.05) == pytest.approx(19.0)


def test_trades_of_duplicates_and_flips_gross_only():
    U = make([(0, str(DATES[0]), 930, 960, 10.0), (0, str(DATES[1]), 930, 960, -4.0)], ES1)
    v = pr.View(np.r_[[0, 0], np.arange(2, U.D)], np.r_[[1.0, -1.0], np.ones(U.D - 2)])
    t = U.trades_of(0, np.array([0, 1]), v)
    assert list(t["gross"]) == [10.0, -10.0]
    assert list(t["net1"]) == pytest.approx([10.0 - 3.72, -10.0 - 3.72])
    assert list(t["slot"]) == [0, 1]


def test_realised_day_matrices_match_trades_under_a_random_view():
    rng = np.random.default_rng(3)
    tr = [(int(rng.integers(0, 3)), str(DATES[int(rng.integers(0, 60))]), 930, 950, float(rng.normal(0, 10)))
          for _ in range(300)]
    U = make(tr, [("a", "A", "e", "es"), ("b", "B", "e", "nq"), ("c", "C", "e", "es")])
    v = pr.View(rng.integers(0, 60, U.D), rng.choice([-1.0, 1.0], U.D))
    R = pr.Realised(U, v)
    slots = np.arange(60)
    for c in range(3):
        t = U.trades_of(c, slots, v)
        assert R.net1[c, slots].sum() == pytest.approx(t["net1"].sum())
        assert R.net2[c, slots].sum() == pytest.approx(t["net2"].sum())
        assert R.ss1[c, slots].sum() == pytest.approx((t["net1"] ** 2).sum())
        assert R.n[c, slots].sum() == len(t["net1"])


def test_trade_year_conflicts_one_position_and_rank_priority():
    d0, d1 = str(DATES[0]), str(DATES[1])
    tr = [(0, d0, 930, 990, 5.0), (1, d0, 960, 1000, 7.0),      # rank-1 signal during rank-0 position: skipped
          (1, d0, 990, 1010, 3.0),                               # entry at the previous exit minute: taken
          (0, d1, 930, 940, 1.0), (1, d1, 930, 940, 2.0)]        # same minute: rank 0 wins
    U = make(tr, [("a", "A", "e", "es"), ("b", "B", "e", "es")])
    R = pr.Realised(U, pr.View.identity(U.D))
    out = pr.trade_year(R, np.array([0, 1]), [{"combo": 0}, {"combo": 1}])
    t = out["trades"]
    assert list(zip(t["combo"], t["entry"])) == [(0, 930), (1, 990), (0, 930)]
    assert out["daily1"] == pytest.approx([5 + 3 - 2 * 3.72, 1 - 3.72])


def test_select_skips_correlated_cells_and_ranks_by_best_exit():
    rng = np.random.default_rng(0)
    days = DATES[:300]
    base = rng.normal(2, 10, 300)
    tr = []
    for i, d in enumerate(days):
        tr.append((0, str(d), 930, 940, base[i] + 3))                          # cell A, best
        tr.append((1, str(d), 930, 940, base[i] + 2.9 + rng.normal(0, 1)))     # cell B ~ A: corr > 0.7
        tr.append((2, str(d), 930, 940, rng.normal(4, 10)))                    # cell C, independent
        tr.append((3, str(d), 930, 940, base[i] - 20))                         # cell A, worse exit
    U = make(tr, [("a1", "A", "e1", "es"), ("b", "B", "e1", "es"), ("c", "C", "e1", "es"),
                  ("a2", "A", "e2", "es")])
    R = pr.Realised(U, pr.View.identity(U.D))
    slots = np.arange(300)
    st = {"sharpe": pr.sharpe_rows(R.net1[:, slots]), "t": np.zeros(4)}
    ch = pr.select(R, slots, st, np.array([True, True, True, True]), CFG)
    assert [c["cell"] for c in ch] == ["A", "C"]
    assert ch[0]["combo"] == 0


def test_sealed_rounds_refused():
    U = make([(0, str(DATES[0]), 930, 940, 1.0)], ES1)
    with pytest.raises(RuntimeError, match="sealed"):
        pr.run_rounds(U, pr.View.identity(U.D), CFG, rounds=("R4",), n_perm=10)


def test_persistence_detects_persistent_ranking_and_not_noise():
    rng = np.random.default_rng(1)
    skill = [rng.normal(0, 1, 200) for _ in range(3)]
    p = pr.persistence([s + rng.normal(0, 0.5, 200) for s in skill],
                       [s + rng.normal(0, 0.5, 200) for s in skill], 1000, 1)
    assert p["rho"] > 0.5 and p["p"] < 0.01
    ps = [pr.persistence([rng.normal(size=100)], [rng.normal(size=100)], 200, k)["p"] for k in range(100)]
    assert 0.02 <= np.mean(np.array(ps) < 0.10) <= 0.2


def test_end_to_end_planted_edge_is_selected_and_passes():
    from research import proc_null as pn
    U = pn.synthetic_universe(seed=5, n_groups=6, cells_per_group=3, n_exits=2,
                              edge_ticks={"es": 9.0, "nq": 14.0}, persistent_cells=(0, 4, 7))
    r = pr.run_rounds(U, pr.View.identity(U.D), CFG, n_perm=500)
    planted = {"g0c0", "g1c1", "g2c1"}                     # cell numbers 0, 4, 7 (3 cells per group)
    for p in ("P1", "P1b"):
        for rd in r["procedures"][p]["rounds"].values():
            assert planted & {c["cell"] for c in rd["selected"]}
        assert r["procedures"][p]["net1"] > 0 and r["procedures"][p]["net2"] > 0
    p1 = {c["cell"] for rd in r["procedures"]["P1"]["rounds"].values() for c in rd["selected"]}
    assert p1 <= planted
