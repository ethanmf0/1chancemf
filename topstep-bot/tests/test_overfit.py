"""research/overfit.py: deflated Sharpe, effective N, PBO (CSCV)."""
import math
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest

from research import overfit as o

Z = NormalDist()


def test_dsr_reproduces_the_papers_numerical_example():
    # Bailey and Lopez de Prado (2014): annualised SR 2.5 over 1,250 days (250 a
    # year), skew -3, kurtosis 10, 100 trials with Sharpe variance 0.5 -> DSR 0.9004
    d = o.deflated_sharpe_detail(2.5, 1250, -3, 10, 100, 0.5, periods_per_year=250)
    assert d["prob"] == pytest.approx(0.9004, abs=1e-4)
    assert d["sr0"] == pytest.approx(1.7894, abs=1e-3)       # expected max Sharpe, annualised


def test_dsr_hand_worked_single_trial_and_expected_max():
    # N = 1: SR0 = 0, plain probabilistic Sharpe. SR 1.0 a year over 253 days,
    # normal returns: z = (1/sqrt(252)) sqrt(252) / sqrt(1 + 0.5/252) = 0.999009
    p = o.deflated_sharpe(1.0, 253, 0.0, 3.0, 1, 0.0)
    assert p == pytest.approx(Z.cdf(1 / math.sqrt(1 + 0.5 / 252)), abs=1e-12)
    assert p == pytest.approx(0.8411, abs=1e-4)              # Phi(0.99901)
    # E[max] of 10 trials with variance 1: 0.42278 x 1.28155 + 0.57722 x Z^-1(1 - 1/(10e))
    e = o.expected_max_sharpe(10, 1.0)
    hand = (1 - 0.5772156649) * 1.2815516 + 0.5772156649 * Z.inv_cdf(1 - 1 / (10 * math.e))
    assert e == pytest.approx(hand, abs=1e-6) and e == pytest.approx(1.5745, abs=1e-3)
    assert o.expected_max_sharpe(1, 5.0) == 0.0


def test_more_trials_lower_the_probability():
    probs = [o.deflated_sharpe(1.5, 1000, -0.5, 5.0, n, 0.4) for n in (1, 2, 10, 100, 1000)]
    assert all(a > b for a, b in zip(probs, probs[1:]))
    # more variance across trials also lowers it
    assert o.deflated_sharpe(1.5, 1000, 0, 3, 50, 1.0) < o.deflated_sharpe(1.5, 1000, 0, 3, 50, 0.2)


def _s(x, start="2020-01-01"):
    return pd.Series(x, index=pd.bdate_range(start, periods=len(x)))


def test_effective_n_identical_series_count_once():
    rng = np.random.default_rng(1)
    a, b, c = (rng.normal(size=300) for _ in range(3))
    out = o.effective_n({"a": _s(a), "a_copy": _s(a), "a_scaled": _s(3 * a + 0.01),
                         "b": _s(b), "c": _s(c), "no_series": None})
    assert out["n_raw"] == 6 and out["n_with_series"] == 5
    assert out["n_eff"] == 4                     # {a, a_copy, a_scaled}, b, c, no_series
    lab = out["labels"]
    assert lab["a"] == lab["a_copy"] == lab["a_scaled"] != lab["b"] != lab["c"]


def test_effective_n_threshold_negative_and_no_overlap():
    rng = np.random.default_rng(2)
    a = rng.normal(size=300)
    noise = rng.normal(size=300)
    near = a + 0.3 * noise                       # rho ~ 0.96
    far = a + 3.0 * noise                        # rho ~ 0.32
    out = o.effective_n({"a": _s(a), "near": _s(near), "far": _s(far), "neg": _s(-a)}, rho=0.5)
    lab = out["labels"]
    assert lab["a"] == lab["near"] and lab["far"] != lab["a"] and lab["neg"] != lab["a"]
    # same values, no common dates -> uncorrelated -> two clusters
    out2 = o.effective_n({"x": _s(a, "2010-01-01"), "y": _s(a, "2015-01-01")})
    assert out2["n_eff"] == 2
    assert o.effective_n({"only": _s(a)})["n_eff"] == 1
    assert o.effective_n({"x": None, "y": None})["n_eff"] == 2


def test_pbo_dominant_column_is_near_zero():
    rng = np.random.default_rng(3)
    M = rng.normal(0, 1, size=(1600, 10))
    M[:, 0] += 0.4                               # a real edge in one column
    r = o.pbo(M, 16)
    assert r["pbo"] < 0.02
    assert r["n_combos"] == 12870 and r["n_variants"] == 10 and r["n_obs"] == 1600
    assert len(r["logits"]) == 12870


def test_pbo_pure_noise_is_near_one_half():
    vals = [o.pbo(np.random.default_rng(s).normal(size=(1600, 20)), 16)["pbo"] for s in range(5)]
    assert 0.35 < float(np.mean(vals)) < 0.65
    # selection on noise: better in-sample, no better out-of-sample
    r = o.pbo(np.random.default_rng(9).normal(size=(1600, 20)), 16)
    assert r["slope"] < 0.2


def test_pbo_input_checks():
    with pytest.raises(ValueError):
        o.pbo(np.zeros((100, 1)))
    with pytest.raises(ValueError):
        o.pbo(np.zeros((31, 3)), 16)
    with pytest.raises(ValueError):
        o.pbo(np.zeros((100, 3)), 5)
    # T not a multiple of S: the tail rows are dropped
    assert o.pbo(np.random.default_rng(0).normal(size=(70, 3)), 4)["n_obs"] == 68
