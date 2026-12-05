"""research/combo_engine.py: universe config, parity with the backtester,
the design / sealed partitions and the trial ledger. Synthetic data only."""
import copy
import csv
import json
import logging

import numpy as np
import pandas as pd
import pytest

from components import data
from research import backtester as bt
from research import combo_engine as ce
from research import seal, trials
from strategies.base import Signal, Strategy
from tests.test_triggers import walk_world

CFG = ce.load_cfg()


def small_cfg(exits=("E1", "E2_m1_r2", "E3_m2", "E4", "E5", "E6_30"), setups=("S1+", "S7", "none")):
    c = copy.deepcopy(CFG)
    c["markets"] = ["es"]
    c["setup_variants"] = [v for v in c["setup_variants"] if v["name"] in setups]
    c["exits"] = list(exits)
    return c


# ---------------------------------------------------------------- config

def test_universe_is_2744_combos_of_menu_v1():
    cdf = ce.combos(CFG)
    assert len(cdf) == 2744 and cdf["combo_id"].is_unique
    assert cdf["cell"].nunique() == 196 and len(CFG["setup_variants"]) == 14
    assert len(CFG["exits"]) == 14 and CFG["triggers"] == [f"T{i}" for i in range(1, 8)]
    assert CFG["disaster_stop_ticks"] == {"es": 24, "nq": 80}
    assert CFG["design_end"] == "2015-12-31"


def test_e1_horizons_are_the_shortest_stage1_pass():
    p = ce.ROOT / "results" / "stage1" / CFG["stage1_run"] / "tests.csv"
    if not p.exists():
        pytest.skip("Stage 1 output not present")
    t = pd.read_csv(p)
    order = {"h30": 30, "h60": 60, "h120": 120, "close": None}
    for m in ("es", "nq"):
        for s in ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "none"):
            hs = [order[h] for h in t[(t["market"] == m) & (t["setup"] == f"{s}@v1") & t["pass"]]["horizon"]]
            want = None if not hs or all(h is None for h in hs) else min(h for h in hs if h is not None)
            assert ce.horizon(CFG, m, s) == want, (m, s)


# ---------------------------------------------------------------- parity with the backtester

class Replay(Strategy):
    name, version = "replay", "test"

    def __init__(self, trades):
        self.entries = {int(r.sig_utc_min): r for r in trades.itertuples()}
        self.flats = {int(r.flat_sig_utc_min) for r in trades.itertuples() if r.flat_sig_utc_min >= 0}

    def on_bar(self, ctx):
        t = ctx.ts_min
        if t in self.flats and ctx.pos_side != 0:
            return Signal("flat")
        if t in self.entries and ctx.pos_side == 0:
            r = self.entries[t]
            return Signal("buy" if r.side > 0 else "sell", 1, int(r.stop_ticks),
                          None if r.target_ticks < 0 else int(r.target_ticks))
        return None


@pytest.fixture(scope="module")
def synth():
    dates = pd.bdate_range("2012-01-02", periods=45)
    bars, sess = walk_world(dates, seed=21, sd=3.0)
    cfg = small_cfg(exits=("E1", "E2_m1_r2", "E2_m2_r1.5", "E4", "E5", "E6_30", "E6_60"))
    S = ce.build_market(bars, sess, "es", cfg)
    cdf = ce.combos(cfg)
    tr = ce.market_trades(S, "es", cfg, {c: i for i, c in enumerate(cdf["combo_id"])})
    return bars, sess, cfg, cdf, tr


def test_parity_with_backtester(synth):
    bars, sess, cfg, cdf, tr = synth
    ecfg = bt.default_engine_config()
    prep = bt.prepare(bars, sess, ecfg)
    spec = bt.load_contract("MES")
    checked = 0
    for i in tr["combo"].unique():
        t = tr[tr["combo"] == i].sort_values("entry_utc_min").reset_index(drop=True)
        res = bt.run_prepared(prep, Replay(t), spec, ecfg)
        b = res.trades
        assert len(b) == len(t), cdf.loc[i, "combo_id"]
        epoch = pd.Timestamp(0, tz="UTC")
        ent = (b["entry_utc"] - epoch) // pd.Timedelta(minutes=1)
        ext = (b["exit_utc"] - epoch) // pd.Timedelta(minutes=1)
        assert (ent.to_numpy() == t["entry_utc_min"].to_numpy()).all()
        assert (ext.to_numpy() == t["exit_utc_min"].to_numpy()).all()
        assert np.allclose(b["entry_price"], t["fill"]) and np.allclose(b["exit_price"], t["exit_px"])
        assert np.allclose(b["net_pnl"], t["net1"])
        assert list(b["exit_reason"]) == list(t["exit_reason"])
        assert res.counters["ignored_signals"] == 0
        checked += len(t)
    assert checked > 300
    assert {"stop", "target", "signal", "cutoff"} <= set(tr["exit_reason"])


def test_one_position_at_a_time_and_one_trade_per_level(synth):
    _, _, cfg, cdf, tr = synth
    for (c, d), g in tr.groupby(["combo", "session_date"]):
        g = g.sort_values("entry_utc_min")
        assert (g["sig_utc_min"].to_numpy()[1:] >= g["exit_utc_min"].to_numpy()[:-1]).all()
        assert (g["entry_utc_min"].to_numpy()[1:] > g["exit_utc_min"].to_numpy()[:-1]).all()
        lv = g["level"][g["level"] >= 0]
        assert lv.is_unique
    # windows: S1 from 08:30, gates and no setup from 09:00, nothing signalled after 12:59
    sv = cdf.loc[tr["combo"], "setup_variant"].to_numpy()
    assert (tr["sig_ct"][sv != "S1+"] >= 540).all() and (tr["sig_ct"] < 780).all()
    assert (tr["sig_ct"] >= 510).all()


def test_costs_columns_consistent(synth):
    tr = synth[4]
    assert np.allclose(tr["gross"] - tr["c1"], tr["net1"])
    tgt = tr["exit_reason"] == "target"
    assert np.allclose(tr.loc[tgt, "c1"], 1.22 + 1.25) and np.allclose(tr.loc[~tgt, "c1"], 1.22 + 2.5)
    assert np.allclose(tr["c2"] - tr["c1"], np.where(tgt, 1.25, 2.5))


def test_directional_setup_trades_only_its_reading(synth):
    bars, sess, cfg, cdf, tr = synth
    c2 = copy.deepcopy(cfg)
    c2["setup_variants"] = [{"name": "S1+", "setup": "S1", "reading": 1},
                            {"name": "S1-", "setup": "S1", "reading": -1}]
    S = ce.build_market(bars, sess, "es", c2)
    for Ss in S:                                  # force a known state
        Ss.states["S1"] = 1 if Ss.date.day % 2 else -1
    cd = ce.combos(c2)
    t = ce.market_trades(S, "es", c2, {c: i for i, c in enumerate(cd["combo_id"])})
    sign = np.where(pd.to_datetime(t["session_date"]).dt.day % 2 == 1, 1, -1)
    reading = np.where(cd.loc[t["combo"], "setup_variant"].to_numpy() == "S1+", 1, -1)
    assert len(t) and (t["side"].to_numpy() == sign * reading).all()


# ---------------------------------------------------------------- seal and partitions

SEAL_DATES = pd.bdate_range("2015-10-01", "2016-02-12")


def seal_loader(dates):
    bars, sess = walk_world(dates, seed=5, sd=3.0)

    def load(market, start, end):
        return bars.copy(), sess.copy()
    return load


def test_sanctioned_loader_refuses_other_callers():
    with pytest.raises(seal.SealError, match="only"):
        data.load_dev_for_sealed_write("es", loader=seal_loader(SEAL_DATES[:3]))


def test_open_sealed_raises_until_frozen(tmp_path):
    f = tmp_path / "x.parquet"
    pd.DataFrame({"session_date": pd.to_datetime(["2016-01-04"]), "v": [1.0]}).to_parquet(f)
    with pytest.raises(seal.SealError, match="sealed trade partition"):
        seal.open_sealed(f)
    cfg = tmp_path / "research.yaml"
    cfg.write_text('seal: {start: "2016-01-01", end: "2018-12-31", frozen: true}\n', encoding="utf-8")
    assert len(seal.open_sealed(f, cfg)) == 1
    with pytest.raises(ValueError):
        seal.SealedWriter(tmp_path / "s.parquet").write(
            pd.DataFrame({"session_date": pd.to_datetime(["2015-12-31"])}))
    assert seal.SealedWriter(tmp_path / "s.parquet").write(
        pd.DataFrame({"session_date": pd.to_datetime(["2016-01-04"])})) is None
    with pytest.raises(seal.SealError):
        seal.check_design_rows(pd.DataFrame({"session_date": pd.to_datetime(["2016-01-04"])}))


def _grep_tree(root, needle):
    hits = []
    for p in root.rglob("*"):
        if p.is_file() and "sealed" not in p.parts:
            if p.suffix == ".parquet":
                d = pd.read_parquet(p)
                for col in d.columns:
                    if "date" in col and len(d) and (pd.to_datetime(d[col]) >= "2016-01-01").any():
                        hits.append(str(p))
            elif needle in p.read_text(encoding="utf-8", errors="ignore"):
                hits.append(str(p))
    return hits


@pytest.fixture(scope="module")
def sealed_run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("combos")
    cfg = small_cfg()
    logs = []
    led = trials.Ledger(tmp / "journal" / "trials.csv", tmp / "results" / "trials")
    r = ce.run(cfg, out_root=tmp / "out", loader=seal_loader(SEAL_DATES), ledger=led,
               log=logs.append)
    return tmp, cfg, r, logs, led


def test_sealed_trades_never_reach_other_code_paths(sealed_run):
    tmp, cfg, r, logs, led = sealed_run
    root = r["out"]
    sealed_file = root / "sealed" / "trades_es.parquet"
    assert sealed_file.exists()
    with pytest.raises(seal.SealError):
        seal.open_sealed(sealed_file)
    d = pd.read_parquet(root / "design" / "trades_es.parquet")
    assert len(d) and (pd.to_datetime(d["session_date"]) <= "2015-12-31").all()
    # returned objects, logs, summary, ledger rows and daily files: nothing from 2016
    assert "2016" not in json.dumps(r["summary"]) and not any("2016" in x for x in logs)
    assert all(y <= 2015 for y in r["per_year"].columns[1:])
    assert r["stats"]["n_trades"].sum() == len(d)
    assert _grep_tree(root, "2016") == [] and _grep_tree(tmp / "journal", "2016-") == []
    assert _grep_tree(tmp / "results" / "trials", "2016") == []
    rows = led.rows()
    assert len(rows) == len(ce.combos(cfg))
    assert all(x["period_end"] <= "2015-12-31" for x in rows if x["period_end"])
    assert {x["menu_version"] for x in rows} == {"v1"} and {x["partition"] for x in rows} == {"design"}


def test_sealed_partition_does_not_change_design_trades(sealed_run, tmp_path):
    tmp, cfg, r, logs, led = sealed_run
    design_only = ce.run(cfg, out_root=tmp_path / "out", loader=seal_loader(SEAL_DATES[SEAL_DATES <= "2015-12-31"]),
                         ledger=None, log=lambda *a: None)
    a = pd.read_parquet(r["out"] / "design" / "trades_es.parquet")
    b = pd.read_parquet(design_only["out"] / "design" / "trades_es.parquet")
    pd.testing.assert_frame_equal(a, b)


def test_ledger_skips_combos_already_logged(sealed_run):
    tmp, cfg, r, logs, led = sealed_run
    n = len(led.rows())
    assert ce.log_trials(led, ce.combos(cfg), pd.read_parquet(r["out"] / "design" / "trades_es.parquet"),
                         {"es": []}, cfg, "again") == 0
    assert len(led.rows()) == n


def test_design_universe_loads_for_the_procedure(sealed_run):
    tmp, cfg, r, logs, led = sealed_run
    U = ce.load_design_universe(out_root=tmp / "out")
    d = pd.read_parquet(r["out"] / "design" / "trades_es.parquet")
    assert U.C == len(ce.combos(cfg)) and len(U.gross) == len(d)
    assert U.dates.max() <= np.datetime64("2015-12-31")
    assert np.allclose(np.sort(U.gross - U.c1), np.sort(d["net1"].to_numpy()))


# ---------------------------------------------------------------- ledger migration

def test_ledger_header_migrates_old_rows(tmp_path):
    p = tmp_path / "trials.csv"
    old = trials.FIELDS[:19]
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(old)
        w.writerow(["a"] + [""] * 18)
    led = trials.Ledger(p, tmp_path / "d")
    led.record(trial_id="b", script="s", family="f", variant="v", params=None, market="es", daily=None,
               n_trades=None, menu_version="v1", partition="design")
    rows = led.rows()
    assert list(rows[0]) == trials.FIELDS and rows[0]["menu_version"] == ""
    assert rows[1]["menu_version"] == "v1" and rows[1]["partition"] == "design"
    with pytest.raises(TypeError):
        led.record(trial_id="c", script="s", family="f", variant="v", params=None, market="es",
                   daily=None, n_trades=None, colour="red")
