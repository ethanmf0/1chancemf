"""research/overfit.py: Hansen SPA / White RC, stationary bootstrap, eigenvalue effective N."""
import numpy as np
import pytest

from research import overfit as o


def test_stationary_bootstrap_block_lengths():
    idx = o.stationary_bootstrap_indices(1000, 50, 5.0, np.random.default_rng(1))
    assert idx.shape == (50, 1000) and idx.min() >= 0 and idx.max() < 1000
    breaks = (idx[:, 1:] != (idx[:, :-1] + 1) % 1000).mean()
    assert breaks == pytest.approx(1 / 5.0, abs=0.02)            # mean block about 5


def test_spa_size_on_noise():
    rng = np.random.default_rng(2)
    rej_spa = rej_rc = 0
    draws = 150
    for k in range(draws):
        X = rng.normal(0, 1, (400, 30))
        r = o.spa_test(X, n_boot=300, mean_block=5, seed=k)
        rej_spa += r["spa_p"] < 0.05
        rej_rc += r["rc_p"] < 0.05
    assert rej_spa / draws <= 0.09 and rej_rc / draws <= 0.09


def test_spa_finds_a_strong_column():
    rng = np.random.default_rng(3)
    X = rng.normal(0, 1, (800, 40))
    X[:, 7] += 0.25                                               # t about 7
    r = o.spa_test(X, n_boot=500, seed=1)
    assert r["spa_p"] < 0.01 and r["rc_p"] < 0.01 and r["best"] == 7


def test_spa_is_not_hurt_by_poor_models_but_rc_is():
    rng = np.random.default_rng(4)
    good = rng.normal(0.08, 1, (600, 1))
    poor = rng.normal(-1.5, 6, (600, 200))                        # clearly bad (t ~ -6) and noisy
    r = o.spa_test(np.hstack([good, poor]), n_boot=1000, seed=2)
    assert r["spa_p"] <= r["rc_p"]
    assert r["spa_p"] < 0.10 < r["rc_p"]


def test_spa_all_constant():
    assert o.spa_test(np.zeros((50, 3)), n_boot=20)["spa_p"] == 1.0


def test_eigen_effective_n():
    rng = np.random.default_rng(5)
    base = rng.normal(size=(500, 1))
    same = np.hstack([base + 1e-6 * rng.normal(size=(500, 1)) for _ in range(20)])
    assert o.effective_n_eigen(same)["n_eff"] == pytest.approx(1.0, abs=0.2)
    ind = rng.normal(size=(2000, 20))
    assert 16 <= o.effective_n_eigen(ind)["n_eff"] <= 20
    # hand-worked: 5 tests with pairwise rho 0.8 -> eigenvalues 4.2, 0.2 x 4 -> 1.2 + 0.8 = 2.0
    assert o.li_ji([4.2, 0.2, 0.2, 0.2, 0.2]) == pytest.approx(2.0)
    assert o.li_ji([20.0] + [0.0] * 19) == pytest.approx(1.0)
    assert o.li_ji([1.0] * 7) == pytest.approx(7.0)
    const = np.hstack([ind[:, :3], np.zeros((2000, 2))])
    assert o.effective_n_eigen(const)["n_constant"] == 2


def test_spa_p_values_are_ordered_lower_consistent_upper():
    rng = np.random.default_rng(7)
    X = np.hstack([rng.normal(0.02, 1, (500, 5)), rng.normal(-0.3, 1, (500, 40)),
                   rng.normal(-0.08, 1, (500, 10))])
    r = o.spa_test(X, n_boot=500, seed=3)
    assert r["spa_p_lower"] <= r["spa_p"] <= r["spa_p_upper"]
    assert r["spa_p_lower"] < r["spa_p_upper"]                    # the bad columns make a difference
