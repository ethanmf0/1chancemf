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
- Eigenvalue effective number of tests (Li and Ji 2005): M = sum over the
  eigenvalues l of the correlation matrix of I(l >= 1) + (l - floor(l)). A
  CROSS-CHECK only, reported next to the clustering count, never in its place.
- Hansen's Superior Predictive Ability test (Hansen 2005) with White's Reality
  Check (White 2000) from the same bootstrap. Benchmark = flat (0 P&L), so the
  loss differentials are the combos' own daily net P&L. Stationary bootstrap
  (Politis and Romano 1994), mean block 5 days: daily P&L is mildly dependent
  and the stationary bootstrap keeps the resample stationary. SPA is the main
  number because the universe holds many poor or irrelevant combos, which
  inflate White's p-value but not SPA's (studentised, and poor models are
  recentred out). Studentisation: omega_k = bootstrap std of sqrt(n) mean.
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


def effective_n_dense(matrix, rho: float = 0.5) -> dict:
    """effective_n for a T x N matrix of daily series on ONE common calendar
    (no missing values; 0 on no-trade days): the same correlation distance,
    average linkage and cut, with numpy's correlation instead of pandas'
    pairwise-complete one (equal when nothing is missing). Constant columns
    are treated as uncorrelated (their own cluster), as in effective_n."""
    M = np.asarray(matrix, dtype=float)
    N = M.shape[1]
    if N == 1:
        return {"n_raw": 1, "n_eff": 1, "labels": np.array([1])}
    sd = M.std(axis=0)
    keep = sd > 0
    c = np.zeros((N, N))
    if keep.sum() >= 2:
        c[np.ix_(keep, keep)] = np.corrcoef(M[:, keep], rowvar=False)
    np.fill_diagonal(c, 1.0)
    dist = np.clip(1.0 - c, 0.0, 2.0)
    dist = (dist + dist.T) / 2
    np.fill_diagonal(dist, 0.0)
    z = linkage(squareform(dist, checks=False), method="average")
    lab = fcluster(z, t=1.0 - rho, criterion="distance")
    return {"n_raw": N, "n_eff": int(len(set(lab.tolist()))), "labels": lab}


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


# ---------------------------------------------------------------- eigenvalue effective N

def effective_n_eigen(matrix, min_std: float = 0.0) -> dict:
    """Li and Ji (2005) effective number of tests from a T x N matrix of daily
    series (columns = trials). Constant columns are dropped (counted as
    their own test)."""
    M = np.nan_to_num(np.asarray(matrix, dtype=float))
    sd = M.std(axis=0)
    keep = sd > min_std
    n_const = int((~keep).sum())
    if keep.sum() == 0:
        return {"n_eff": float(n_const), "n_raw": M.shape[1], "n_constant": n_const}
    if keep.sum() == 1:
        return {"n_eff": 1.0 + n_const, "n_raw": M.shape[1], "n_constant": n_const}
    c = np.corrcoef(M[:, keep], rowvar=False)
    m = li_ji(np.linalg.eigvalsh(c))
    return {"n_eff": m + n_const, "n_raw": M.shape[1], "n_constant": n_const}


def li_ji(eigenvalues) -> float:
    """sum I(l >= 1) + (l - floor l). Note the formula's known jump: an
    eigenvalue just below an integer k adds about 1 more than one at k."""
    lam = np.round(np.abs(np.asarray(eigenvalues, dtype=float)), 9)    # 19.9999999 -> 20
    return float(np.sum((lam >= 1).astype(float) + (lam - np.floor(lam))))


# ---------------------------------------------------------------- SPA / Reality Check

def stationary_bootstrap_indices(n: int, n_boot: int, mean_block: float, rng) -> np.ndarray:
    """(n_boot, n) row indices of the Politis-Romano stationary bootstrap
    (circular): each step starts a new block with probability 1/mean_block."""
    p = 1.0 / mean_block
    idx = np.empty((n_boot, n), dtype=np.int64)
    idx[:, 0] = rng.integers(0, n, n_boot)
    new = rng.random((n_boot, n)) < p
    starts = rng.integers(0, n, (n_boot, n))
    for t in range(1, n):
        idx[:, t] = np.where(new[:, t], starts[:, t], (idx[:, t - 1] + 1) % n)
    return idx


def spa_test(matrix, n_boot: int = 2000, mean_block: float = 5.0, seed: int = 1) -> dict:
    """Hansen SPA (consistent, lower and upper p) and White RC p for H0: no
    column has a positive mean daily P&L. matrix: T x N daily net P&L
    (benchmark 0). Bootstrap means computed from resample weights."""
    X = np.nan_to_num(np.asarray(matrix, dtype=float))
    n, N = X.shape
    rng = np.random.default_rng(seed)
    d = X.mean(axis=0)
    idx = stationary_bootstrap_indices(n, n_boot, mean_block, rng)
    W = np.zeros((n_boot, n))
    np.add.at(W, (np.arange(n_boot)[:, None], idx), 1.0)
    boot = W @ X / n                                    # (n_boot, N) resample means
    sq = math.sqrt(n)
    omega = (boot * sq).std(axis=0, ddof=1)
    ok = omega > 0
    if not ok.any():
        return {"spa_p": 1.0, "spa_p_lower": 1.0, "spa_p_upper": 1.0, "rc_p": 1.0,
                "n_models": N, "n_boot": n_boot, "mean_block": mean_block, "best": None}
    t_obs = np.where(ok, sq * d / np.where(ok, omega, 1.0), -np.inf)
    T = max(float(t_obs.max()), 0.0)
    thr = -math.sqrt(2 * math.log(math.log(n)))
    # Hansen (2005): bootstrap statistic = resample mean - g(d); g_l = max(d, 0),
    # g_c = d where t >= -sqrt(2 log log n) else 0 (poor models stay out),
    # g_u = d (every model recentred, as White's RC). p_l <= p_c <= p_u.
    mu_c = np.where(t_obs >= thr, d, 0.0)
    mu_l = np.maximum(d, 0.0)
    out = {}
    for name, mu in (("spa_p", mu_c), ("spa_p_lower", mu_l), ("spa_p_upper", d)):
        z = np.where(ok, sq * (boot - mu) / np.where(ok, omega, 1.0), -np.inf)
        tb = np.maximum(z.max(axis=1), 0.0)
        out[name] = float((1 + np.sum(tb >= T)) / (1 + n_boot))
    rc_obs = float((sq * d).max())
    rc_boot = (sq * (boot - d)).max(axis=1)
    out["rc_p"] = float((1 + np.sum(rc_boot >= rc_obs)) / (1 + n_boot))
    out.update(n_models=N, n_boot=n_boot, mean_block=mean_block, best=int(np.argmax(t_obs)),
               t_max=T)
    return out
