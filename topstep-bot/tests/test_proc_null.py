"""research/proc_null.py: procedure-level null on synthetic universes."""
import numpy as np
import pytest

from research import proc_null as pn
from research import procedure as pr

CFG = pr.load_config()


def test_block_view_blocks_and_signs():
    v = pn.block_view(1400, np.random.default_rng(1), 5, flip=True)
    start = np.r_[True, v.mapping[1:] != (v.mapping[:-1] + 1) % 1400]
    bid = np.cumsum(start) - 1
    for b in range(bid.max() + 1):
        assert len(set(v.sign[bid == b])) == 1                    # one sign per block
    assert 0.3 < (v.sign > 0).mean() < 0.7
    assert (pn.block_view(1400, np.random.default_rng(1), 5, flip=False).sign == 1).all()


def test_view_keeps_same_day_trades_together():
    U = pn.synthetic_universe(seed=2, n_groups=2, cells_per_group=2, n_exits=2)
    v = pn.block_view(U.D, np.random.default_rng(3), 5, flip=True)
    slots = np.arange(U.D)
    t0, t1 = U.trades_of(0, slots, v), U.trades_of(1, slots, v)       # same group: shared days
    src0 = {(s, v.mapping[s]) for s in t0["slot"]}
    src1 = {(s, v.mapping[s]) for s in t1["slot"]}
    shared = {x[1] for x in src0} & {x[1] for x in src1}
    assert shared
    for s, d in src0:
        if d in shared:
            assert (s, d) in src1                                         # land in the same slot


def test_flip_removes_mean_edge_and_shuffle_keeps_it():
    U = pn.synthetic_universe(seed=4, n_groups=2, cells_per_group=2, n_exits=1,
                              edge_ticks={"es": 10.0, "nq": 10.0}, persistent_cells=(0, 1, 2, 3))
    rng = np.random.default_rng(5)
    g_shuf = [pr.Realised(U, pn.block_view(U.D, rng, 5, False)).gross.sum() for _ in range(40)]
    g_flip = [pr.Realised(U, pn.block_view(U.D, rng, 5, True)).gross.sum() for _ in range(40)]
    real = pr.Realised(U, pr.View.identity(U.D)).gross.sum()
    assert np.mean(g_shuf) == pytest.approx(real, rel=0.15)
    assert abs(np.mean(g_flip)) < 0.15 * real


def test_run_null_planted_edge_real_passes_null_flip_rarely():
    U = pn.synthetic_universe(seed=6, n_groups=6, cells_per_group=3, n_exits=2,
                              edge_ticks={"es": 9.0, "nq": 14.0}, persistent_cells=(0, 4, 7))
    real = pr.run_rounds(U, pr.View.identity(U.D), CFG, n_perm=300, detail=False)
    assert real["procedures"]["P1"]["oos_ok"]
    df = pn.run_null(U, CFG, "shuffle_flip", n=20, n_perm=200)
    assert len(df) == 20 and {"P1_pass", "P1b_pass", "rho", "p"} <= set(df.columns)
    assert pn.rates(df)["P1"] <= 0.15
    assert ((df["P1_net1"] > 0) & (df["P1_net2"] > 0)).mean() <= 0.5


def test_noise_false_pass_small_sample():
    rows = pn.sanity(draws=12, seed=9, cfg=CFG, n_perm=200, log=lambda *a: None)
    assert len(rows) == 12
    assert all(v <= 0.25 for v in pn.rates(rows).values())
