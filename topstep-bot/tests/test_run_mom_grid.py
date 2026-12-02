"""Tests for research/run_mom_grid.py: the guards and the helpers."""
import pandas as pd
import pytest

from research import run_mom_grid as g
from strategies.mkt_intraday_mom import MktIntradayMom


def test_the_grid_is_48_combinations_over_two_markets():
    pts = g.grid_points()
    assert len(pts) == 24 and len(set(pts)) == 24
    assert len(pts) * len(g.MARKETS) == 48
    grid = MktIntradayMom.param_grid()
    assert set(v for v, _, _ in pts) == set(grid["variant"])
    assert set(t for _, t, _ in pts) == set(grid["T"])
    assert set(l for _, _, l in pts) == set(grid["stop_level"])


def test_dates_after_the_development_period_are_refused():
    g.check_dates("2010-06-07", "2018-12-31")
    for end in ("2019-01-02", "2022-12-30", "2023-06-01"):
        with pytest.raises(SystemExit):
            g.check_dates("2010-06-07", end)
    with pytest.raises(SystemExit):
        g.check_dates("2009-01-01", "2018-12-31")


def test_main_refuses_before_loading_any_data(monkeypatch):
    monkeypatch.setattr(g, "run_market",
                        lambda *a, **k: pytest.fail("data must not be touched"))
    with pytest.raises(SystemExit):
        g.main(["--end", "2019-12-31"])


def test_best_share_and_best_day_share():
    net = pd.Series([100.0] + [1.0] * 19)           # 20 trades: best 5% = 1 trade
    assert g.best_share(net) == pytest.approx(100 / 119)
    assert g.best_share(pd.Series([-1.0, -2.0])) is None
    assert g.best_share(pd.Series([], dtype=float)) is None
    d = pd.DataFrame({"net_pnl": [50.0, 30.0, -10.0, 30.0]})
    assert g.best_day_share(d) == pytest.approx(50 / 100)
    assert g.best_day_share(pd.DataFrame({"net_pnl": [-5.0]})) is None


def test_yearly_sums_by_session_year():
    t = pd.DataFrame({"session_date": pd.to_datetime(["2010-07-01", "2010-08-01", "2011-01-03"]),
                      "net_pnl": [10.0, -4.0, 7.0]})
    y = g.yearly(t).set_index("year")
    assert y.loc[2010, "trades"] == 2 and y.loc[2010, "net"] == 6.0
    assert y.loc[2011, "net"] == 7.0


def test_flags_catch_few_trades_and_too_good_results():
    rows = [{"market": "es", "variant": "A", "T": 0.0, "stop_level": i, "trades": 50 if i == 0 else 500,
             "trades_2tick": 500, "expectancy_r": 0.4, "profit_factor": 2.0} for i in range(4)]
    f = g.flags(pd.DataFrame(rows), pd.DataFrame())
    assert any("FEWER THAN" in x for x in f)
    assert sum("TOO GOOD" in x for x in f) == 2
