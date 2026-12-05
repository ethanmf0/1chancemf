"""Limit round, Task 5: the menu v2 run subset, the D2 / D3 design universes and
the look report pieces. Synthetic data only."""
import copy

import numpy as np
import pandas as pd
import pytest

from research import combo_engine as ce
from research import design_run as dr
from research import procedure as pr
from research import proc_null as pn
from research import trials

V1 = ce.load_cfg()
V2 = ce.load_cfg(ce.ROOT / "config" / "combos_v2.yaml")


def test_v2_run_backtests_only_the_new_combos():
    c = ce.new_combos(V2)
    n = c.groupby("market").size().to_dict()
    assert n == {"es": 392, "nq": 392, "zn": 1764}
    assert set(c.loc[c["market"] != "zn", "trigger"]) == {"T2L", "T5L"}
    assert c.index.tolist() == list(range(len(c)))
    assert not set(c["combo_id"]) & set(ce.combos(V1)["combo_id"])
    assert len(ce.new_combos(V1)) == 2744                      # v1: everything


def _write(root, menu, ids, dates, net):
    """A design partition with one trade per combo per date; gross = net[combo]."""
    d = root / menu / "design"
    d.mkdir(parents=True)
    rows = [{"combo_id": i, "cell": i.rsplit("|", 1)[0], "exit": i.split("|")[3],
             "market": i.split("|")[0], "trigger": i.split("|")[2]} for i in ids]
    pd.DataFrame(rows).to_csv(root / menu / "combos.csv", index=False)
    mk = sorted({r["market"] for r in rows})
    for m in mk:
        t = [{"combo": k, "session_date": day, "entry_utc_min": 0, "entry": 1.0, "exit": 2.0, "side": 1,
              "gross": net[k], "c1": 1.0, "c2": 2.0}
             for k, r in enumerate(rows) if r["market"] == m for day in dates]
        f = pd.DataFrame(t)
        f["entry"], f["exit"] = 900, 960                       # minutes since the session open
        f.to_parquet(d / f"trades_{m}.parquet", index=False)
    pd.DataFrame([{"market": m, "session_date": day} for m in mk for day in dates]).to_parquet(
        d / "sessions.parquet", index=False)
    pd.DataFrame([{"market": m, "session_date": day, "move": 1.0, "minutes": 390}
                  for m in mk for day in dates]).to_parquet(d / "market_moves.parquet", index=False)


def test_look_universes_stack_menus_and_pick_markets(tmp_path):
    dates = pd.bdate_range("2012-01-02", periods=4)
    _write(tmp_path, "v1", ["es|none|T2|E1", "nq|none|T2|E1"], dates, [10.0, 20.0])
    _write(tmp_path, "v2", ["es|none|T2L|E1", "nq|none|T5L|E1", "zn|none|T5L|E1"], dates, [30.0, 40.0, 50.0])
    U = ce.load_design_universe("D2", out_root=tmp_path)
    assert U.combos["combo_id"].tolist() == ["es|none|T2|E1", "nq|none|T2|E1", "es|none|T2L|E1",
                                             "nq|none|T5L|E1"]
    assert [U.gross[U.combo == k].sum() for k in range(4)] == [40.0, 80.0, 120.0, 160.0]
    assert U.D == 4 and U.moves["es"].tolist() == [1.0] * 4 and "zn" not in U.moves
    Z = ce.load_design_universe("D3", out_root=tmp_path)
    assert Z.combos["combo_id"].tolist() == ["zn|none|T5L|E1"] and Z.gross.sum() == 200.0
    assert Z.tick_value.tolist() == [15.625] and list(Z.moves) == ["zn"]


def test_trigger_table_by_hand(tmp_path):
    dates = pd.bdate_range("2012-01-02", periods=4)
    _write(tmp_path, "v2", ["zn|none|T5L|E1", "zn|none|T5L|E4"], dates, [31.25, -15.625])
    t = dr.trigger_table(ce.load_design_universe("D3", out_root=tmp_path)).iloc[0]
    assert (t.combos, t.trades) == (2, 8)
    assert t.gross_ticks == pytest.approx(0.5) and t.cost1_ticks == pytest.approx(1 / 15.625)
    assert t.net1_ticks == pytest.approx(0.5 - 1 / 15.625) and t.positive1 == 1


def test_look_report_gate_and_ledger(tmp_path):
    U = pn.synthetic_universe(seed=11, n_groups=4, cells_per_group=3, n_exits=3,
                              edge_ticks={"es": 9.0, "nq": 14.0}, persistent_cells=(0, 5))
    U.combos["trigger"] = np.where(np.arange(U.C) < U.C // 2, "T5L", "T2")
    cfg = pr.load_config()
    cfg["design_screen"]["permutations_null"] = 50
    R = dr.run(U, cfg, n_null=6, workers=1, menu=None, n_perm=100, spa_boot=50, pbo_blocks=4,
               log=lambda *a: None)
    R["rules"], R["triggers"] = dr.rule_table(U, cfg), dr.trigger_table(U)
    R["fade_days"], R["gate"], R["markets"] = dr.fade_worst_days(U, cfg, R), dr.gate(R), ["es", "nq"]
    for p in pr.PROCEDURES:
        rounds = R["procedures"][p]["rounds"]
        assert R["gate"][p]["gate"] == any(not r["stand_aside"] for r in rounds.values())
        fades = sum(U.combos.loc[c["combo"], "trigger"] == "T5L"
                    for r in rounds.values() for c in r["selected"])
        assert sum(x["procedure"] == p for x in R["fade_days"]) == fades
        for rd, r in zip(R["rules"], rounds.values()):          # rule 6 only removes combos
            assert r["n_eligible_combos"] <= rd[f"{p}_rules1to5"]
    assert R["fade_days"] and all(x["trade_worst"] <= 0 for x in R["fade_days"])
    txt = dr.report(R, U, "test", cfg, "D2")
    assert "POST-LOOK" in txt and "Practical gate" in txt and "36 combos" in txt
    led = trials.Ledger(tmp_path / "t.csv", tmp_path / "d")
    dr.log_looks(led, R, "test", cfg, "D2")
    got = led.rows()
    assert {(r["look_id"], r["menu_version"], r["market"]) for r in got} == {("D2", "v2", "es,nq")}
    assert all("POST-LOOK" in r["variant"] for r in got)


