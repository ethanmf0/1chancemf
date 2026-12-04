import dataclasses
import math

import numpy as np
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
