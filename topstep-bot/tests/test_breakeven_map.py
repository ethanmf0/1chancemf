import dataclasses
import math

import numpy as np
import pandas as pd
import pytest

from research import breakeven_map as bm
from research import topstep_sim as ts


@pytest.fixture(scope="module")
def rules():
    return ts.load_rules()


def _scalar(net, low, contracts, rules, trailing=True):
    s = ts.Series(list(net), list(low), [1] * len(net), None)
    return ts.run_attempt(s, 0, contracts, rules, False, 60, 120, "asap", trailing)


@pytest.mark.parametrize("variant", ["base", "no_consistency", "no_trailing"])
def test_vectorised_matches_run_attempt(rules, variant):
    rng = np.random.default_rng(7)
    r_, trailing = bm.rules_for(variant, rules)
    P, L = 200, 180
    # mixed regimes so passes, fails, timeouts, payouts and breaches all occur
    drift = rng.choice([-20.0, 0.0, 15.0, 40.0], size=(P, 1))
    net = rng.normal(drift, 60.0, size=(P, L))
    low = np.minimum(net - np.abs(rng.normal(0, 40, size=(P, L))), 0)
    for c in (1, 10):
        v = bm.sim_attempts(net, low, np.ones_like(net), c, r_, trailing=trailing)
        outs = {-1: "fail", 0: "timeout", 1: "pass"}
        seen = set()
        for p in range(P):
            a = _scalar(net[p], low[p], c, r_, trailing)
            assert outs[int(v["outcome"][p])] == a.outcome
            assert v["cdays"][p] == a.days
            assert v["fees"][p] == pytest.approx(a.fees)
            assert v["paid"][p] == pytest.approx(a.paid)
            assert v["n_payouts"][p] == a.n_payouts
            assert bool(v["breached"][p]) == a.breached
            seen.add(a.outcome)
            if a.n_payouts:
                seen.add("payout")
            if a.breached:
                seen.add("breach")
        if c == 10:
            assert {"pass", "fail", "payout", "breach"} <= seen


def test_trailing_off_keeps_floor_static(rules):
    # up 1,500 then down 3,000 over two days: trailing floor (49,500) is hit,
    # a static floor (48,000) is not
    net = [1500.0, -1400.0, -1400.0] + [0.0] * 57
    low = [0.0, -1400.0, -1400.0] + [0.0] * 57
    s = ts.Series(net, low, [1] * 60, None)
    assert ts.simulate_combine(s, 0, 1, rules).outcome == "fail"
    assert ts.simulate_combine(s, 0, 1, rules, trailing=False).outcome == "timeout"


def test_consistency_off_passes_on_one_big_day(rules):
    net = [10.0, 3500.0] + [0.0] * 58
    s = ts.Series(net, [0.0] * 60, [1] * 60, None)
    assert ts.simulate_combine(s, 0, 1, rules).outcome == "timeout"     # best/0.55 > profit
    r = dataclasses.replace(rules, consistency=math.inf)
    assert ts.simulate_combine(s, 0, 1, r).outcome == "pass"


@pytest.mark.parametrize("name,win_rate", [("symmetric", 0.5), ("skewed", 0.25), ("fat_tail", 0.8)])
def test_shapes(name, win_rate):
    v, p, _ = bm.shape(name)
    m = v @ p
    assert math.sqrt(((v - m) ** 2) @ p) == pytest.approx(1.0)
    assert p[v > 0].sum() == pytest.approx(win_rate)
    u = bm.draw_units(name, 4000, 3, np.random.default_rng(1))
    net, low = bm.daily_frame(u, name, 12.0, 1.5, 1.25, centre=True)
    assert net.mean() / 3 / 1.25 == pytest.approx(1.5)                 # exact E per trade
    assert (low <= 0).all() and (low <= np.minimum(net, 0) + 1e-9).all()
    net2, _ = bm.daily_frame(u, name, 12.0, -3.0, 1.25, centre=False)
    assert net2.mean() / 3 / 1.25 == pytest.approx(-3.0, abs=0.25)     # expectation, not exact


def test_low_counts_full_loss_first():
    # one trade, symmetric, scale 10: a winner still dips by the full loss first
    u = np.array([[1.0], [-1.0]])
    net, low = bm.daily_frame(u, "symmetric", 10.0, 0.0, 1.0, centre=True)
    assert list(net) == [10.0, -10.0]
    assert list(low) == [-10.0, -10.0]


def test_api_fee_proration():
    r = {"outcome": np.array([1, -1]), "cdays": np.array([10, 20]), "xdays": np.array([50, 0]),
         "fees": np.array([198.0, 49.0]), "paid": np.array([900.0, 0.0]),
         "n_payouts": np.array([1, 0])}
    s = bm.summarise(r, 14.50)
    api = 14.50 * np.array([60, 20]) * 365 / 252 / 30
    assert s["exp_net"] == pytest.approx(np.mean([702.0, -49.0]))
    assert s["exp_net_api"] == pytest.approx(np.mean([702.0, -49.0] - api))


def test_find_breakeven_bisects():
    grid = np.arange(-1.0, 2.01, 0.25)
    f = lambda e: {"x": e - 0.63}                                       # noqa: E731
    assert bm.find_breakeven(grid, f, lambda s: s["x"] > 0, 0.05) == pytest.approx(0.63, abs=0.05)
    assert bm.find_breakeven(grid, f, lambda s: False, 0.05) is None


def test_small_run_end_to_end(tmp_path):
    rep = tmp_path / "r.md"
    rc = bm.main(["--markets", "MES", "--paths", "40", "--null-seeds", "3", "--stream", "400",
                  "--e-min", "0", "--e-max", "2", "--e-step", "1", "--out", str(tmp_path),
                  "--report", str(rep)])
    assert rc == 0
    txt = rep.read_text(encoding="utf-8")
    assert "SYNTHETIC" in txt and "MES" in txt


# ---------------------------------------------------------------- one mini beside ten micros

def test_costs_come_from_the_contract_file():
    got = {m: bm.MARKETS[m]["cost_rt_ticks"] for m in ("MES", "MNQ", "ES", "NQ")}
    assert got == {"MES": 3.0, "MNQ": 4.4, "ES": 2.3, "NQ": 2.8}
    for mini, micro in (("ES", "MES"), ("NQ", "MNQ")):
        a, b = bm.MARKETS[mini], bm.MARKETS[micro]
        # simulated in micro-equivalents: same $ per tick and spreads as ten micros
        assert (a["tick_value"], a["scales"]) == (b["tick_value"], b["scales"])


def test_mini_run_shares_the_strategy_draws_and_reports_the_difference(tmp_path):
    rep = tmp_path / "r.md"
    rc = bm.main(["--markets", "MES", "ES", "--paths", "40", "--null-seeds", "3", "--stream", "400",
                  "--e-min", "0", "--e-max", "2", "--e-step", "1", "--out", str(tmp_path),
                  "--report", str(rep)])
    assert rc == 0
    run = next(tmp_path.glob("*_breakeven"))
    g = pd.read_csv(run / "grid.csv")
    on_grid = g[g.E.isin([0.0, 1.0, 2.0])].set_index(["shape", "n_per_day", "scale", "variant", "E"])
    pd.testing.assert_frame_equal(on_grid[on_grid.market == "MES"].drop(columns="market").sort_index(),
                                  on_grid[on_grid.market == "ES"].drop(columns="market").sort_index())
    # the zero-edge null is where the fee acts. Its money per attempt can move either way:
    # a stream that loses less survives longer and pays more monthly fees
    null = pd.read_csv(run / "null.csv").set_index(["market", "shape", "n_per_day", "scale", "variant"]).sort_index()
    assert not np.allclose(null.loc["ES", "null_mean_exp_net"], null.loc["MES", "null_mean_exp_net"])
    txt = rep.read_text(encoding="utf-8")
    assert "## One mini against ten micros" in txt and "index points" in txt and "10-micro steps" in txt


def test_mini_needs_ten_micro_equivalents(tmp_path):
    with pytest.raises(SystemExit):
        bm.main(["--markets", "ES", "--contracts", "3", "--out", str(tmp_path)])


def test_mini_table_by_hand():
    base = {"shape": "symmetric", "n_per_day": 3, "scale": 6.0, "variant": "base"}
    be = pd.DataFrame([{**base, "market": "MES", "be_positive_api": 0.75, "be_beats_null_api": 0.75},
                       {**base, "market": "ES", "be_positive_api": 0.75, "be_beats_null_api": 1.00}])
    r = bm.mini_table(be, bm.MARKETS, -2.0).iloc[0]
    assert (r.market, r.micro) == ("ES", "MES")
    assert (r.net_ticks, r.net_points, r.diff_net_ticks) == ("1.00", "0.250", "+0.25")
    assert r.diff_gross_ticks == "-0.45"                       # (1.00 + 2.3) - (0.75 + 3.0)
    be.loc[1, "be_beats_null_api"] = np.nan                    # not reached: no difference
    r = bm.mini_table(be, bm.MARKETS, -2.0).iloc[0]
    assert (r.net_ticks, r.net_points, r.diff_net_ticks, r.diff_gross_ticks) == ("> max", "n/a", "n/a", "n/a")
