"""Tests for research/run_grid.py (and the run_mom_grid wrapper)."""
import pandas as pd
import pytest

from research import backtester as bt
from research import run_grid as g
from research import run_mom_grid
from strategies.mkt_intraday_mom import MktIntradayMom
from strategies.orb_tr import OrbTr
from tests.test_live_bot import DATA


def test_grid_points_follow_param_grid():
    mom = g.grid_points(MktIntradayMom.param_grid())
    assert len(mom) == 24 and len(mom) * len(g.MARKETS) == 48
    # same order as the original mom grid: variant, then T, then stop_level
    assert mom[0] == {"variant": "A", "T": 0.0, "stop_level": 0}
    assert mom[1] == {"variant": "A", "T": 0.0, "stop_level": 1}
    assert mom[-1] == {"variant": "B", "T": 1.0, "stop_level": 3}
    orb = g.grid_points(OrbTr.param_grid())
    assert len(orb) * len(g.MARKETS) == 40
    assert g.strategy_class("orb_tr") is OrbTr
    assert g.tag({"P": 5, "stop_level": 1}) == "P5_stop_level1"


def test_dates_outside_the_development_period_are_refused():
    g.check_dates("2010-06-07", "2015-12-31")
    with pytest.raises(SystemExit, match="SEALED"):          # 2016-2018 sealed (config/research.yaml)
        g.check_dates("2010-06-07", "2018-12-31")
    for end in ("2019-01-02", "2022-12-30", "2023-06-01"):
        with pytest.raises(SystemExit):
            g.check_dates("2010-06-07", end)
    with pytest.raises(SystemExit):
        g.check_dates("2009-01-01", "2018-12-31")


def test_main_and_the_wrapper_refuse_before_loading_any_data(monkeypatch):
    monkeypatch.setattr(g, "run_market",
                        lambda *a, **k: pytest.fail("data must not be touched"))
    with pytest.raises(SystemExit):
        g.main(["--strategy", "orb_tr", "--end", "2019-12-31"])
    with pytest.raises(SystemExit):
        run_mom_grid.main(["--end", "2019-01-02"])


def test_best_share_and_best_day_share():
    net = pd.Series([100.0] + [1.0] * 19)           # 20 trades: best 5% = 1 trade
    assert g.best_share(net) == pytest.approx(100 / 119)
    assert g.best_share(pd.Series([-1.0, -2.0])) is None
    assert g.best_share(pd.Series([], dtype=float)) is None
    d = pd.DataFrame({"net_pnl": [50.0, 30.0, -10.0, 30.0]})
    assert g.best_day_share(d) == pytest.approx(50 / 100)
    assert g.best_day_share(pd.DataFrame({"net_pnl": [-5.0]})) is None


def test_yearly_and_split_stats():
    t = pd.DataFrame({"session_date": pd.to_datetime(["2010-07-01", "2013-08-01",
                                                      "2014-01-03", "2018-05-05"]),
                      "side": ["long", "short", "long", "short"],
                      "net_pnl": [10.0, -4.0, 7.0, 2.0]})
    y = g.yearly(t).set_index("year")
    assert y.loc[2010, "trades"] == 1 and y.loc[2013, "net"] == -4.0
    s = g.split_stats(t)
    assert (s["long_trades"], s["long_net"], s["short_trades"], s["short_net"]) == (2, 17.0, 2, -2.0)
    assert (s["net_2010_2013"], s["net_2014_2018"]) == (6.0, 9.0)
    assert g.split_stats(t.iloc[:0])["long_trades"] == 0


def _row(**kw):
    r = {"market": "es", "P": 1, "trades": 500, "trades_2tick": 500,
         "expectancy_r": 0.0, "profit_factor": 1.0, "net": -1.0,
         "long_net": 0.0, "short_net": -1.0}
    r.update(kw)
    return r


def test_flags_few_trades_too_good_and_one_direction():
    rows = [_row(P=i, trades=50 if i == 0 else 500, expectancy_r=0.4, profit_factor=2.0)
            for i in range(4)]
    f = g.flags(pd.DataFrame(rows), ["P"])
    assert any("FEWER THAN" in x and "P=0" in x for x in f)
    assert sum("TOO GOOD" in x for x in f) == 2
    one = g.flags(pd.DataFrame([_row(net=100.0, long_net=300.0, short_net=-200.0),
                                _row(net=100.0, long_net=60.0, short_net=40.0),
                                _row(net=-50.0, long_net=100.0, short_net=-150.0)]), ["P"])
    assert [x for x in one if "ONE DIRECTION" in x] == \
        ["ONE DIRECTION: es P=1: all profit from LONG (long $300, short $-200)"]


def test_run_market_reproduces_a_direct_backtest_and_logs_both_slippages():
    if not DATA.exists():
        pytest.skip("processed data not available")
    logged = []
    rows, yrs, keep = g.run_market(
        "mkt_intraday_mom", "nq", "2015-01-01", "2015-06-30", "TEST",
        grid={"variant": ["B"], "T": [0.0], "stop_level": [2]},
        journal=logged.append, log=lambda *_: None)
    cfg = bt.default_engine_config()
    bars, sess = bt.load_market("nq", "2015-01-01", "2015-06-30", cfg.holdout_start)
    ref = bt.run_backtest(bars, sess, MktIntradayMom("B", 0.0, 2, "nq"),
                          bt.load_contract("MNQ"), cfg).summary
    r, = rows
    assert r["trades"] == ref["trades"] and r["net"] == pytest.approx(ref["net_profit"])
    assert r["stop_ticks"] == 60
    assert [x["slippage_ticks"] for x in logged] == [1, 2]
    assert logged[0]["run_id"] == "TEST_mkt_intraday_mom_nq_MNQ_variantB_T0.0_stop_level2_sl1"


def test_day_counters_are_zero_filled_and_other_columns_untouched():
    df = pd.DataFrame({"market": ["es", "nq"], "net": [1.5, -2.0],
                       "days_signal": [10, None], "days_early_close": [None, 3]})
    out = g.fill_day_counters(df)
    assert out.days_signal.tolist() == [10, 0] and out.days_early_close.tolist() == [0, 3]
    assert out.net.tolist() == [1.5, -2.0]
    assert g.fill_day_counters(df[["market", "net"]]).equals(df[["market", "net"]])
