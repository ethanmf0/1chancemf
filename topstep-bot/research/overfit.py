"""Overfitting measures for multiple testing.

- Deflated Sharpe ratio (Bailey and Lopez de Prado 2014, "The Deflated Sharpe
  Ratio: Correcting for Selection Bias, Backtest Overfitting and
  Non-Normality"):
      SR0 = sqrt(V) x ((1 - g) Z^-1(1 - 1/N) + g Z^-1(1 - 1/(N e)))
      DSR = Z((SR - SR0) sqrt(T - 1) / sqrt(1 - skew SR + (kurt - 1)/4 SR^2))
  g = Euler-Mascheroni constant, Z = standard normal cdf, V = variance of the
  trials' Sharpe ratios, N = number of (independent) trials, T = observations,
  kurt = Pearson kurtosis (normal = 3). All Sharpe figures per observation
  (daily); deflated_sharpe takes annualised inputs and converts.
- Effective number of trials: average-linkage hierarchical clustering of the
  trials' daily net series on distance 1 - correlation, cut at a correlation
  threshold; trials without a series count as their own cluster.
- Probability of backtest overfitting by combinatorially symmetric cross-
  validation (Bailey, Borwein, Lopez de Prado and Zhu 2017).
"""
from __future__ import annotations

import itertools
import math
from statistics import NormalDist

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

EULER_GAMMA = 0.5772156649015329
_Z = NormalDist()


# ---------------------------------------------------------------- deflated Sharpe

def expected_max_sharpe(n_trials: float, var_sr: float) -> float:
    """Expected maximum Sharpe of N independent trials with Sharpe variance V
    (same units as V). N <= 1 -> 0."""
    if n_trials <= 1:
        return 0.0
    a = _Z.inv_cdf(1 - 1 / n_trials)
    b = _Z.inv_cdf(1 - 1 / (n_trials * math.e))
    return math.sqrt(max(var_sr, 0.0)) * ((1 - EULER_GAMMA) * a + EULER_GAMMA * b)


def probabilistic_sharpe(sr: float, sr0: float, n_obs: int, skew: float, kurt: float) -> float:
    """P(true Sharpe > sr0) given an observed per-observation Sharpe."""
    den = 1 - skew * sr + (kurt - 1) / 4 * sr * sr
    if n_obs < 2 or den <= 0:
        return float("nan")
    return _Z.cdf((sr - sr0) * math.sqrt(n_obs - 1) / math.sqrt(den))


def deflated_sharpe(sr: float, n_days: int, skew: float, kurt: float, n_trials: float,
                    var_trial_sr: float, periods_per_year: int = 252) -> float:
    """Deflated Sharpe probability. `sr` and `var_trial_sr` annualised
    (Sharpe and its variance across trials); skew and Pearson kurtosis of the
    daily series; n_trials may be an effective (clustered) count."""
    return deflated_sharpe_detail(sr, n_days, skew, kurt, n_trials, var_trial_sr,
                                  periods_per_year)["prob"]


def deflated_sharpe_detail(sr, n_days, skew, kurt, n_trials, var_trial_sr,
                           periods_per_year: int = 252) -> dict:
    k = math.sqrt(periods_per_year)
    sr_d = sr / k
    sr0_d = expected_max_sharpe(n_trials, var_trial_sr / periods_per_year)
    return {"prob": probabilistic_sharpe(sr_d, sr0_d, n_days, skew, kurt),
            "sr": sr, "sr0": sr0_d * k, "n_trials": n_trials, "var": var_trial_sr}


# ---------------------------------------------------------------- effective N

def effective_n(series: dict, rho: float = 0.5, min_overlap: int = 60) -> dict:
    """series: {trial_id: pd.Series indexed by session date, or None}.
    Correlation over overlapping sessions (fewer than `min_overlap` common
    sessions, or a constant series -> treated as uncorrelated), distance
    1 - rho, average linkage, clusters cut at distance 1 - `rho`."""
    have = {k: s for k, s in series.items() if s is not None and len(s)}
    missing = [k for k in series if k not in have]
    labels = {}
    if len(have) == 1:
        labels[next(iter(have))] = 1
    elif have:
        df = pd.concat(have.values(), axis=1, keys=list(have.keys()))
        c = df.corr(min_periods=min_overlap).to_numpy()
        c = np.nan_to_num(c, nan=0.0)
        np.fill_diagonal(c, 1.0)
        dist = np.clip(1.0 - c, 0.0, 2.0)
        dist = (dist + dist.T) / 2
        np.fill_diagonal(dist, 0.0)
        z = linkage(squareform(dist, checks=False), method="average")
        lab = fcluster(z, t=1.0 - rho, criterion="distance")
        labels = dict(zip(have.keys(), lab.tolist()))
    n_clusters = len(set(labels.values()))
    nxt = (max(labels.values()) if labels else 0) + 1
    for k in missing:
        labels[k] = nxt
        nxt += 1
    return {"n_raw": len(series), "n_eff": n_clusters + len(missing),
            "n_with_series": len(have), "labels": labels}


# ---------------------------------------------------------------- PBO (CSCV)

def pbo(matrix, blocks: int = 16) -> dict:
    """matrix: T x N daily net returns (N strategy variants). Splits the rows
    into `blocks` equal blocks (the last T mod S rows are dropped), and for
    every choice of S/2 blocks as in-sample (IS) takes the IS-best column by
    Sharpe and its relative rank among the out-of-sample (OOS) Sharpes:
    omega = rank / (N + 1), logit = ln(omega / (1 - omega)).
    PBO = share of logits <= 0. Degradation: OLS of the IS-best column's OOS
    Sharpe on its IS Sharpe (slope < 0: better IS, worse OOS)."""
    M = np.asarray(matrix, dtype=float)
    if M.ndim != 2 or M.shape[1] < 2:
        raise ValueError("PBO needs a T x N matrix with N >= 2")
    if blocks < 2 or blocks % 2:
        raise ValueError("blocks must be even and >= 2")
    T, N = M.shape
    size = T // blocks
    if size < 2:
        raise ValueError(f"PBO needs at least {2 * blocks} rows, got {T}")
    M = np.nan_to_num(M[:size * blocks])
    B = M.reshape(blocks, size, N)
    s1, s2 = B.sum(axis=1), (B * B).sum(axis=1)               # S x N
    combos = np.array([c for c in itertools.combinations(range(blocks), blocks // 2)])
    mask = np.zeros((len(combos), blocks))
    mask[np.arange(len(combos))[:, None], combos] = 1.0
    n_half = size * blocks // 2

    def sharpe(w):
        m1, m2 = w @ s1 / n_half, w @ s2 / n_half
        var = np.maximum(m2 - m1 * m1, 0.0) * n_half / (n_half - 1)
        sd = np.sqrt(var)
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(sd > 0, m1 / sd, 0.0)

    is_sr, oos_sr = sharpe(mask), sharpe(1.0 - mask)          # C x N
    best = np.argmax(is_sr, axis=1)
    rows = np.arange(len(combos))
    oos_best = oos_sr[rows, best]
    rank = (oos_sr <= oos_best[:, None]).sum(axis=1)           # 1..N (ties count up)
    omega = rank / (N + 1)
    logits = np.log(omega / (1 - omega))
    x, y = is_sr[rows, best], oos_best
    if np.ptp(x) > 0:
        slope, intercept = np.polyfit(x, y, 1)
    else:
        slope, intercept = float("nan"), float(np.mean(y))
    return {"pbo": float(np.mean(logits <= 0)), "logits": logits, "slope": float(slope),
            "intercept": float(intercept), "n_combos": len(combos), "blocks": blocks,
            "n_variants": N, "n_obs": size * blocks,
            "logit_median": float(np.median(logits)),
            "is_best_sr": x, "oos_best_sr": y}
