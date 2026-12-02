"""Tests for research/dev_criteria.py on small hand-made grids."""
import pandas as pd
import pytest

from research import dev_criteria as dc

YEARS = list(range(2010, 2019))


def make(nets, gross=None, net2=None, top5=0.3, trades=300, market="es", yearly=None):
    """One market, one row per net in `nets` (param p = 0, 1, ...)."""
    n = len(nets)
    grid = pd.DataFrame({
        "market": market, "p": range(n), "net": nets,
        "gross": gross if gross is not None else [x + 100 for x in nets],
        "trades": trades, "net_2tick": net2 if net2 is not None else [x - 50 for x in nets],
        "best5pct_trades_share": top5})
    rows = []
    for i, x in enumerate(nets):
        ys = yearly if (yearly is not None and x == max(nets)) else [x / 9] * 9
        rows += [{"market": market, "p": i, "year": y, "trades": trades // 9, "net": v}
                 for y, v in zip(YEARS, ys)]
    return grid, pd.DataFrame(rows)


def test_dev_years_is_8_57():
    assert dc.dev_years() == pytest.approx(8.57, abs=0.01)


def test_everything_passes_on_a_clean_grid():
    g, y = make([900, 300, 200, 100, 50, 40, 30, 20, -10, -20, -30, 10])
    c = dc.market_criteria(g, y, "es")
    assert c["best"] == {"p": 0} and c["net"] == 900
    assert all(c["pass"].values()), c["pass"]
    assert c["c2_share_positive"] == pytest.approx(9 / 12)
    assert c["c6_trades_per_year"] == pytest.approx(300 / dc.dev_years())


def test_each_criterion_can_fail():
    nets = [900] + [-10] * 11
    g, y = make(nets, gross=[-1] + [0] * 11, net2=[-5] * 12, top5=0.8, trades=200,
                yearly=[-100, -100, -100, -100, -100, -100, -100, -100, 1700])
    p = dc.market_criteria(g, y, "es")["pass"]
    assert p == {1: False, 2: False, 3: False, 4: False, 5: False, 6: False}


def test_years_criterion_details():
    # best year 400 of positive years 1200 (33%), net without it 600: pass
    g, y = make([1000, 1], yearly=[100, 100, 100, 100, 100, 100, -100, 200, 400])
    c = dc.market_criteria(g, y, "es")
    assert c["c4_best_year_share"] == pytest.approx(400 / 1200)
    assert c["pass"][4]
    # best year above 50% of the positive years: fail
    g, y = make([1000, 1], yearly=[50, 50, 50, 50, 50, 50, 50, -350, 1050])
    c = dc.market_criteria(g, y, "es")
    assert c["c4_best_year_share"] > 0.5 and not c["pass"][4]


def test_concentration_fails_when_net_is_not_positive():
    g, y = make([-5, -10], top5=None)
    assert not dc.market_criteria(g, y, "es")["pass"][5]


def test_kill_rules():
    es, _ = make([-1] * 10 + [5, 6], gross=[-1] * 12)
    assert dc.kill(es)["es_gross_le0_everywhere"]
    a, _ = make([-1] * 10 + [5, 6], market="es")
    b, _ = make([-1] * 10 + [5, 6], market="nq")
    k = dc.kill(pd.concat([a, b]))
    assert k["neg_on_every_market"] and k["killed"]
    c, _ = make([-1] * 9 + [5, 6, 7], market="nq")      # 9 of 12: not both
    assert not dc.kill(pd.concat([a, c]))["killed"]


def test_report_prints_every_criterion_and_the_verdict():
    g1, y1 = make([900, 300, 200, 100, 50, 40, 30, 20, -10, -20, -30, 10])
    g2, y2 = make([900, 300, 200, 100, 50, 40, 30, 20, -10, -20, -30, 10], market="nq")
    txt = dc.report(pd.concat([g1, g2]), pd.concat([y1, y2]))
    for s in ("[es]", "[nq]", "1 gross", "2 robustness", "3 costs", "4 years",
              "5 concentration", "6 frequency", "Kill test",
              "Passes development on every market: True"):
        assert s in txt
