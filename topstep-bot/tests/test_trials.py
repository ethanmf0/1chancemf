"""research/trials.py ledger, research/backfill_trials.py, and the ledger rows
written by run_grid and the pre-check scripts. Synthetic files only."""
import csv
import json
import math

import numpy as np
import pandas as pd
import pytest

from research import backfill_trials as bf
from research import backtester as bt
from research import precheck_eu_open as pe
from research import precheck_vm_idx as pv
from research import run_grid as g
from research import trials
from strategies.base import Signal, Strategy
from tests.test_validation import synth


@pytest.fixture
def ledger(tmp_path):
    return trials.Ledger(tmp_path / "trials.csv", tmp_path / "daily")


def _daily(vals, start="2019-01-02"):
    return pd.DataFrame({"session_date": pd.bdate_range(start, periods=len(vals)),
                         "net_pnl": vals})


def test_series_stats_hand_values_and_zero_variance():
    x = np.array([10.0, -5.0, 0.0, 0.0, 20.0, -10.0])
    s = trials.series_stats(x)
    assert s["n_days"] == 6
    assert s["sharpe"] == pytest.approx(x.mean() / x.std(ddof=1) * math.sqrt(252))
    assert s["kurt"] is not None and s["skew"] is not None
    z = trials.series_stats([0.0] * 50)
    assert z["sharpe"] is None and z["n_days"] == 50
    assert trials.series_stats([1.0])["sharpe"] is None


def test_record_saves_series_and_row_and_partial_rows(ledger):
    d = _daily([1.0, -2.0, 0.0, 3.0, 0.5])
    row = ledger.record(trial_id="run 1/x", script="s", family="fam", variant="v",
                        params={"a": 1}, market="es", daily=d, n_trades=3)
    assert row["trial_id"] == "run-1-x"                        # safe for file names
    rows = ledger.rows()
    assert len(rows) == 1 and rows[0]["family"] == "fam" and rows[0]["exam_look"] == "False"
    assert (rows[0]["period_start"], rows[0]["period_end"], rows[0]["n_days"]) == \
        ("2019-01-02", "2019-01-08", "5")
    assert float(rows[0]["net"]) == pytest.approx(2.5)
    back = ledger.load_daily(rows[0])
    assert back.tolist() == d["net_pnl"].tolist()
    assert json.loads(rows[0]["params"]) == {"a": 1}
    ledger.record(trial_id="p", script="s", family="fam", variant="v", params=None, market="nq",
                  daily=None, n_trades=10, net=-4.0, period=("2010-06-07", "2018-12-31"),
                  exam_look=True)
    p = ledger.rows()[1]
    assert (p["sharpe"], p["daily_file"], p["period_end"], p["exam_look"]) == ("", "", "2018-12-31", "True")
    assert ledger.load_daily(p) is None


def test_counted_family_ancestors_all():
    rows = [{"family": f} for f in ("a", "a", "b", "search", "c")]
    assert len(trials.counted(rows, "a")) == 2
    assert len(trials.counted(rows, "a", ["search"])) == 3
    assert len(trials.counted(rows, "a", ["search"], "all")) == 5
    with pytest.raises(ValueError):
        trials.counted(rows, "a", mode="some")
    assert trials.parse_ancestors(" search, x ,") == ["search", "x"]


# ---------------------------------------------------------------- backfill

def _write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def test_backfill_counts_full_and_partial_and_is_idempotent(tmp_path, ledger):
    root = tmp_path / "repo"
    bdir = root / "results" / "backtests" / "R1_dummy_nq_MNQ_s1"
    _write_csv(bdir / "daily.csv", [{"session_date": f"2019-01-0{i}", "net_pnl": v, "trades": 1}
                                    for i, v in ((2, 5.0), (3, -1.0), (4, 2.0))])
    base = {"run_utc": "2026-12-02T01:00:00+00:00", "strategy_version": "1", "contract": "MNQ",
            "first_session": "2010-06-07", "last_session": "2018-12-31", "code_commit": "abc",
            "code_dirty": "False", "profit_factor": "1", "max_drawdown": "1"}
    _write_csv(root / "journal" / "backtest_runs.csv", [
        {**base, "run_id": "R1_dummy_nq_MNQ_s1", "strategy": "dummy", "market": "nq",
         "params": "{}", "slippage_ticks": "1", "trades": "3", "net_profit": "6"},
        {**base, "run_id": "G_orb_tr_nq_MNQ_P5_sl1", "strategy": "orb_tr", "market": "nq",
         "params": '{"P": 5}', "slippage_ticks": "1", "trades": "100", "net_profit": "-50"},
        {**base, "run_id": "G_orb_tr_nq_MNQ_P5_sl2", "strategy": "orb_tr", "market": "nq",
         "params": '{"P": 5}', "slippage_ticks": "2", "trades": "100", "net_profit": "-90"}])
    eu = root / "results" / "precheck" / "eu_open" / "E1_eu_open"
    _write_csv(eu / "trades.csv", [
        {"market": m, "session_date": f"2012-01-0{i}", "gross": gr, "q1": "True", "q2": q2}
        for m in ("es", "nq") for i, gr, q2 in ((3, 10.0, "True"), (4, -2.0, "False"))])
    vm = root / "results" / "precheck" / "vm_idx" / "V1_vm_idx"
    _write_csv(vm / "sessions.csv", [{"market": "es", "session_date": f"2012-01-0{i}",
                                      "V0_C1_net_base": x, "V1_C1_net_base": -x}
                                     for i, x in ((3, 4.0), (4, 1.0), (5, -2.0))])
    _write_csv(vm / "summary.csv", [{"market": "es", "variant": v, "cap": 1, "cost": c, "held": 3}
                                    for v in ("V0", "V1") for c in ("base", "stress")])
    _write_csv(root / "journal" / "validation_runs.csv", [
        {"validation_id": "dummy-2.0.0_nq_X", "run_utc": "2026-12-02T13:00:00+00:00",
         "strategy_id": "dummy-2.0.0", "family": "dummy", "market": "nq", "contracts": "10",
         "trades": "1300", "net_usd": "-38000", "code_commit": "c", "code_dirty": "False"}])
    c = bf.backfill(root, ledger)
    assert c == {"full": 1 + 4 + 2, "partial": 1 + 1, "skipped": 0}
    rows = {r["trial_id"]: r for r in ledger.rows()}
    grid = rows["G_orb_tr_nq_MNQ_P5"]                       # 1-tick row only; 2-tick is a stress
    assert (grid["backfill"], grid["sharpe"], grid["n_trades"], grid["net"]) == ("partial", "", "100", "-50.0")
    exam = rows["dummy-2.0.0_nq_X"]
    assert exam["exam_look"] == "True" and float(exam["net"]) == pytest.approx(-3800.0)
    q2 = ledger.load_daily(rows["E1_eu_open_Q2_es"])
    fee = pe.fee_ticks("MES")
    assert q2.tolist() == pytest.approx([(10.0 - 2 - fee) * 1.25, 0.0])
    assert ledger.load_daily(rows["V1_vm_idx_V1_C1_es"]).tolist() == [-4.0, -1.0, 2.0]
    assert bf.backfill(root, ledger) == {"full": 0, "partial": 0, "skipped": 9}


# ---------------------------------------------------------------- rows from the scripts

class Fake(Strategy):
    name, version = "fakegrid", "1.0.0"

    def __init__(self, side="buy", market="nq"):
        self.side, self.market = side, market

    def params(self):
        return {"side": self.side, "stop_ticks": 40}

    @classmethod
    def param_grid(cls):
        return {"side": ["buy", "sell"]}

    def on_bar(self, ctx):
        if ctx.pos_side != 0:
            return Signal("flat")
        if ctx.ct_minute == 9 * 60 + 59:
            return Signal(self.side, 1, 40)


def test_run_grid_appends_one_trial_per_combination_with_daily_series(monkeypatch, ledger):
    bars = synth(pd.bdate_range("2012-01-03", periods=60))
    monkeypatch.setattr(g, "strategy_class", lambda name: Fake)
    monkeypatch.setattr(g.bt, "load_market", lambda *a, **k: (bars, None))
    monkeypatch.setattr(g.bt, "load_strategy", lambda name, seed, p: Fake(**p))
    dailies = {}
    rows, _, _ = g.run_market("fakegrid", "nq", "2012-01-01", "2012-12-31", "STAMP",
                              journal=lambda r: None, log=lambda *a: None,
                              ledger=ledger, dailies=dailies)
    lr = ledger.rows()
    assert [r["trial_id"] for r in lr] == ["STAMP_fakegrid_nq_sidebuy", "STAMP_fakegrid_nq_sidesell"]
    assert all(r["daily_file"] and r["family"] == "fakegrid" for r in lr)
    assert int(lr[0]["n_trades"]) == rows[0]["trades"] == 60
    assert float(lr[0]["net"]) == pytest.approx(rows[0]["net"])
    assert len(ledger.load_daily(lr[0])) == 60
    pb = g.grid_pbo(dailies)
    assert pb[0]["market"] == "nq" and pb[0]["n_combos"] == 2 and pb[0]["pbo"] is not None
    assert "PBO" in g.pbo_text(pb)
    assert g.grid_pbo({("es", 1): dailies[("nq", "buy")].iloc[:10],
                       ("es", 2): dailies[("nq", "sell")].iloc[:10]})[0]["pbo"] is None


def test_precheck_trials_rows(ledger):
    t = pd.DataFrame({"session_date": pd.bdate_range("2012-01-03", periods=4),
                      "gross": [8.0, -4.0, np.nan, 2.0], "q1": [True, True, False, True],
                      "q2": [True, False, False, False]})
    cells = {(r, m): {"n": 3} for r in ("Q1", "Q2") for m in ("es", "nq")}
    pe.record_trials(ledger, "E", {"es": t, "nq": t}, cells, "abc")
    rows = ledger.rows()
    assert len(rows) == 4 and {r["family"] for r in rows} == {"eu_open"}
    q1 = ledger.load_daily(rows[0])
    fee = pe.fee_ticks("MES")
    assert q1.tolist() == pytest.approx([(8 - 2 - fee) * 1.25, (-4 - 2 - fee) * 1.25, 0.0,
                                         (2 - 2 - fee) * 1.25])
    sess = pd.DataFrame({"market": ["es"] * 3, "session_date": pd.bdate_range("2012-01-03", periods=3),
                         "V0_C1_net_base": [1.0, 2.0, -1.0]})
    pv.record_trials(ledger, "V", sess, {("es", "V0", 1): {"held": 3}}, "abc")
    last = ledger.rows()[-1]
    assert (last["trial_id"], last["family"], last["n_trades"]) == ("V_V0_C1_es", "vm_idx", "3")
    assert ledger.load_daily(last).tolist() == [1.0, 2.0, -1.0]


def test_repo_ledger_location():
    L = trials.Ledger.at(bt.ROOT)
    assert L.csv == bt.ROOT / "journal" / "trials.csv"
    assert L.daily_dir == bt.ROOT / "results" / "trials"
