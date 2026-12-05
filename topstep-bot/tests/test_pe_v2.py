"""PE v2 (procedure.pe_v2), its null, research/design_run.py pieces. Synthetic only."""
import numpy as np
import pandas as pd
import pytest

from research import combo_engine as ce
from research import design_run as dr
from research import overfit, trials
from research import proc_null as pn
from research import procedure as pr

CFG = pr.load_config()
ID = pr.View.identity


def test_cost_drag_no_longer_creates_persistence():
    U = pn.synthetic_universe(seed=3)                       # pure noise, real costs
    r = pr.run_rounds(U, ID(U.D), CFG, n_perm=200, detail=False)
    assert r["persistence"]["rho"] > 0.25                    # PE v1: cost drag persists
    assert abs(r["pe_v2"]["rho"]) < 0.12                     # PE v2: gross, no cost term


def test_drift_adjustment_removes_long_bias_persistence():
    long_cells = tuple(range(0, 98))                        # half the cells always long
    U = pn.synthetic_universe(seed=4, drift_pts_per_min=0.006, long_cells=long_cells)
    adj = pr.pe_v2(U, ID(U.D), CFG)["rho"]
    raw = pr.pe_v2(pr.Universe(U.dates, U.combos, U.tick_value, U.combo, U.day, U.entry, U.exit,
                               U.gross, U.c1, U.c2, sh=U.sh, side=U.side,
                               moves={k: np.zeros(U.D) for k in U.moves},
                               minutes=U.minutes), ID(U.D), CFG)["rho"]           # mu = 0: no adjustment
    assert raw > 0.3 and abs(adj) < 0.12


def test_planted_persistent_edge_is_detected_against_null_ii():
    U = pn.synthetic_universe(seed=6, n_groups=6, cells_per_group=3, n_exits=4,
                              edge_ticks={"es": 3.0, "nq": 4.4}, persistent_cells=(0, 7, 14))
    rho = pr.pe_v2(U, ID(U.D), CFG)["rho"]
    null = pn.pe_v2_null(U, CFG, 60, seed=1)
    v = pn.pe_v2_verdict(rho, null)
    assert v["pass"] and v["null_draws"] == 60
    assert abs(np.median(null)) < 0.15


def test_flip_view_flips_moves_with_gross():
    U = pn.synthetic_universe(seed=8, n_groups=4, cells_per_group=4, n_exits=1, drift_pts_per_min=0.01,
                              long_cells=(0, 1, 2, 3))
    v = pr.View(np.arange(U.D), -np.ones(U.D))                # flip every day
    a = pr.pe_v2(U, ID(U.D), CFG)
    b = pr.pe_v2(U, v, CFG)
    # all-day flip negates gross and the market move: adjusted scores negate, ranks reverse in both
    # windows (one exit per cell, so the best-exit choice cannot change) -> the same Spearman
    assert b["rho"] == pytest.approx(a["rho"], abs=1e-9)


def test_verdict_is_strict_and_uses_the_quantile():
    null = np.arange(100, dtype=float) / 100              # q90 = 0.891
    assert pn.pe_v2_verdict(0.9, null)["pass"]
    assert not pn.pe_v2_verdict(0.891, null)["pass"]
    assert pn.pe_v2_verdict(0.5, null)["null_share_ge"] == pytest.approx(0.5)
    assert not pn.pe_v2_verdict(float("nan"), null)["pass"]


def test_pe_v2_needs_market_moves_and_refuses_sealed_rounds():
    U = pn.synthetic_universe(seed=2, n_groups=2, cells_per_group=2, n_exits=2)
    U2 = pr.Universe(U.dates, U.combos, U.tick_value, U.combo, U.day, U.entry, U.exit, U.gross, U.c1, U.c2)
    with pytest.raises(ValueError, match="market moves"):
        pr.pe_v2(U2, ID(U2.D), CFG)
    with pytest.raises(RuntimeError, match="sealed"):
        pr.pe_v2(U, ID(U.D), CFG, rounds=("R4",))


def test_market_moves_by_hand():
    t = pd.DataFrame({"session_date": pd.to_datetime(["2012-01-03", "2012-01-04", "2012-01-05"]),
                      "excluded": [False, True, False], "rth_close": [1010.0, 1000.0, np.nan],
                      "open_0830": [1000.0, 990.0, 1000.0]})
    m = ce.market_moves(t)
    assert m["move"].tolist() == [10.0, 0.0, 0.0] and m["minutes"].tolist() == [390, 0, 0]


def test_effective_n_dense_matches_pandas_version():
    rng = np.random.default_rng(1)
    base = rng.normal(size=(300, 4))
    M = np.hstack([base + 0.3 * rng.normal(size=(300, 4)) for _ in range(3)] + [rng.normal(size=(300, 5))])
    dense = overfit.effective_n_dense(M, 0.5)["n_eff"]
    idx = pd.RangeIndex(300)
    ser = {i: pd.Series(M[:, i], index=idx) for i in range(M.shape[1])}
    assert dense == overfit.effective_n(ser, 0.5, 60)["n_eff"]
    assert 6 <= dense <= 12


def test_null_draw_is_reproducible_and_order_free():
    U = pn.synthetic_universe(seed=9, n_groups=4, cells_per_group=2, n_exits=2)
    a = pn.null_draw(U, CFG, "shuffle_flip", 3, 1, 50)
    pn.null_draw(U, CFG, "shuffle_flip", 0, 1, 50)
    b = pn.null_draw(U, CFG, "shuffle_flip", 3, 1, 50)
    assert a == b and "rho_v2" in a and "P1_oos_ok" in a


def test_design_run_end_to_end_small(tmp_path):
    U = pn.synthetic_universe(seed=11, n_groups=4, cells_per_group=3, n_exits=3,
                              edge_ticks={"es": 9.0, "nq": 14.0}, persistent_cells=(0, 5))
    cfg = pr.load_config()
    cfg["design_screen"]["permutations_null"] = 50
    R = dr.run(U, cfg, n_null=12, workers=1, menu=None, n_perm=200, spa_boot=50, pbo_blocks=4,
               log=lambda *a: None)
    assert set(R["c1"]) == {"P1", "P1b"} and len(R["nulls"]) == 24
    for p in ("P1", "P1b"):
        assert set(R["c1"][p]) >= {"pe2_pass", "null_ii_false_pass", "null_ok", "pass"}
        s = R["procedures"][p]["stream"]
        assert s["session_date"].min() >= pd.Timestamp("2013-01-01")
        assert s["session_date"].max() <= pd.Timestamp("2015-12-31")
    txt = dr.report(R, U, "test", cfg)
    assert "CHECKPOINT C1" in txt and "PE v2" in txt
    led = trials.Ledger(tmp_path / "trials.csv", tmp_path / "d")
    rows = dr.log_looks(led, R, "test", cfg)
    got = led.rows()
    assert [r["look_id"] for r in got] == ["D1", "D1"] and [r["procedure"] for r in got] == ["P1", "P1b"]
    assert all(r["partition"] == "design" and r["menu_version"] == "v1" for r in got)
    assert len(rows) == 2


def test_screen_rates_by_hand():
    df = pd.DataFrame({"mode": ["shuffle_flip"] * 10, "rho_v2": np.arange(10.0),
                       "P1_oos_ok": [True] * 10, "P1_pass": [False] * 10, "P1_stand_aside": [3] * 10,
                       "P1b_oos_ok": [False] * 9 + [True], "P1b_pass": [False] * 10, "P1b_stand_aside": [0] * 10})
    r = dr.screen_rates(df)["shuffle_flip"]
    assert r["pe2_threshold"] == pytest.approx(8.1)
    assert r["P1"]["screen_v2"] == pytest.approx(0.1) and r["P1b"]["screen_v2"] == pytest.approx(0.1)
    assert r["P1"]["mean_stand_aside_rounds"] == 3.0


# ---------------------------------------------------------------- crash-safe checkpoints

def test_sanity_resumes_after_a_crash_and_refuses_other_settings(tmp_path):
    kw = dict(noise=2, planted=1, n_null=4, extra=(), workers=1, log=lambda *a: None)
    full = dr.pe2_sanity(out=tmp_path / "a", **kw)["draws"]
    ck = tmp_path / "b"
    dr.pe2_sanity(out=ck, **kw)
    rows = (ck / "rows.csv").read_text(encoding="utf-8").splitlines(keepends=True)
    # simulate a crash: last universe lost, the one before cut mid-line
    (ck / "rows.csv").write_text("".join(rows[:-2]) + rows[-2][:15], encoding="utf-8")
    again = dr.pe2_sanity(out=ck, **kw)["draws"]
    key = ["kind", "draw"]
    pd.testing.assert_frame_equal(full.sort_values(key).reset_index(drop=True),
                                  again.sort_values(key).reset_index(drop=True))
    with pytest.raises(SystemExit, match="other settings"):
        dr.pe2_sanity(out=ck, **{**kw, "n_null": 5})


def test_null_draws_resume_and_match_the_plain_path(tmp_path):
    U = pn.synthetic_universe(seed=12, n_groups=4, cells_per_group=2, n_exits=2)
    cfg = pr.load_config()
    cfg["design_screen"]["permutations_null"] = 30
    plain = dr.nulls(U, cfg, 3, 1, None, log=lambda *a: None)
    logs = []
    a = dr.nulls(U, cfg, 3, 1, None, log=logs.append, out=tmp_path / "n")
    b = dr.nulls(U, cfg, 3, 1, None, log=logs.append, out=tmp_path / "n")
    assert "6 of 6 already done" in logs[-1]
    pd.testing.assert_frame_equal(a, b)
    p = plain.sort_values(["mode", "draw"]).reset_index(drop=True)
    assert np.allclose(a["rho_v2"], p["rho_v2"]) and (a["P1_oos_ok"].to_numpy() == p["P1_oos_ok"].to_numpy()).all()
