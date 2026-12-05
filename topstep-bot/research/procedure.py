"""Adaptive selection procedures P1 and P1b (pre-registered 2026-12-03),
run on stored per-combo trades. Settings: config/procedures.yaml.

One code path for the real design run (Task 5) and for every procedure-level
null shuffle (Task 3e): a run takes a VIEW of the stored trades = which source
session fills each calendar slot (identity for the real run) and a sign per
slot (+1 for the real run; -1 flips every combo's GROSS P&L that day, costs
kept). Calendar slots keep their dates, so windows and years are by slot.

Per round (select on the training window, trade the next calendar year):
  eligibility (all six rules, section 4.3), cells ranked by their best eligible
  exit's annualised daily Sharpe (ties: t), greedy top 3 skipping a cell whose
  training daily P&L correlates > 0.7 with one already chosen, then the chosen
  cells traded in the trade year at 1 micro, one position at a time
  (conflict rule in config/procedures.yaml), at 1 and 2 ticks per side.
Persistence as first registered (PE v1, reported only): across all cells
meeting rule 1, pooled over the rounds, Spearman of training vs next-year NET
Sharpe (each cell at its best rule-1 exit), one-sided permutation p. It
measures cost drag (Task 3 result). PE v2 (pe_v2 below) replaces it for
CHECKPOINT C1 (owner decision 2026-12-04). P1/P1b SELECTION is unchanged.

Money is $ at 1 micro. gross = P&L before costs; c1 / c2 = the trade's total
costs at 1 / 2 ticks slippage per side plus fees, so net = gross - c.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "procedures.yaml"
PROCEDURES = ("P1", "P1b")
TICK = 0.25


def load_config(path: Path | None = None) -> dict:
    with open(path or CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------- data

@dataclass
class Universe:
    """Stored trades of every combo. combos: one row per combo (index = combo
    number) with columns combo_id, cell, exit, market ('es'/'nq').
    Trade arrays are re-sorted by (combo, day, entry) on construction."""
    dates: np.ndarray                 # (D,) datetime64[D], sorted calendar slots
    combos: pd.DataFrame
    tick_value: np.ndarray            # (C,) $ per tick at 1 micro
    combo: np.ndarray                 # (n,) int
    day: np.ndarray                   # (n,) int index into dates
    entry: np.ndarray                 # (n,) minutes since the 17:00 CT session open
    exit: np.ndarray                  # (n,)
    gross: np.ndarray                 # (n,) $
    c1: np.ndarray                    # (n,) $
    c2: np.ndarray                    # (n,) $
    sh: np.ndarray | None = None      # (n,) side x holding minutes (PE v2 drift term)
    side: np.ndarray | None = None    # (n,) +1 long / -1 short (reporting)
    moves: dict | None = None         # market -> (D,) RTH move in points per calendar slot
    minutes: dict | None = None       # market -> (D,) RTH minutes behind that move (0: no session)
    _agg: dict = field(default=None, repr=False)

    def __post_init__(self):
        self.dates = np.asarray(self.dates, dtype="datetime64[D]")
        if np.any(np.diff(self.dates.astype(np.int64)) <= 0):
            raise ValueError("dates must be strictly increasing")
        self.combos = self.combos.reset_index(drop=True)
        self.tick_value = np.asarray(self.tick_value, dtype=float)
        if self.sh is None:
            self.sh = np.zeros(len(self.combo))
        if self.side is None:
            self.side = np.zeros(len(self.combo))
        o = np.lexsort((self.entry, self.day, self.combo))
        for k in ("combo", "day", "entry", "exit", "gross", "c1", "c2", "sh", "side"):
            setattr(self, k, np.asarray(getattr(self, k))[o])
        self.combo = self.combo.astype(np.int64)
        self.day = self.day.astype(np.int64)
        if len(self.day) and (self.day.min() < 0 or self.day.max() >= len(self.dates)):
            raise ValueError("trade day index outside the calendar")
        self.key = self.combo * len(self.dates) + self.day
        self.years = self.dates.astype("datetime64[Y]").astype(int) + 1970

    @property
    def C(self) -> int:
        return len(self.combos)

    @property
    def D(self) -> int:
        return len(self.dates)

    def agg(self) -> dict:
        """Per (combo, source day) sums, (C, D) arrays."""
        if self._agg is None:
            C, D = self.C, self.D
            flat = self.key
            def s(w=None):
                return np.bincount(flat, weights=w, minlength=C * D).reshape(C, D)
            self._agg = {"n": s(), "g": s(self.gross), "c1": s(self.c1), "c2": s(self.c2),
                         "g2": s(self.gross ** 2), "gc1": s(self.gross * self.c1),
                         "c1sq": s(self.c1 ** 2)}
            pv = (self.tick_value / TICK)[self.combo]           # $ per point at 1 micro
            self._agg["shpv"] = s(self.sh * pv)
        return self._agg

    def trades_of(self, c: int, slots: np.ndarray, view: "View") -> dict:
        """Trades of combo c placed in `slots` under the view (duplicated if a
        source day fills several slots)."""
        src = view.mapping[slots]
        k = c * self.D + src
        lo = np.searchsorted(self.key, k, "left")
        hi = np.searchsorted(self.key, k, "right")
        cnt = hi - lo
        if cnt.sum() == 0:
            z = np.zeros(0)
            return {"slot": z.astype(int), "entry": z, "exit": z, "net1": z, "net2": z, "gross": z, "side": z}
        rep = np.repeat(np.arange(len(slots)), cnt)
        idx = np.repeat(lo - np.cumsum(np.r_[0, cnt[:-1]]), cnt) + np.arange(cnt.sum())
        sg = view.sign[slots][rep]
        g = self.gross[idx] * sg
        return {"slot": slots[rep], "entry": self.entry[idx], "exit": self.exit[idx],
                "gross": g, "net1": g - self.c1[idx], "net2": g - self.c2[idx], "side": self.side[idx]}


@dataclass
class View:
    mapping: np.ndarray               # (D,) source day for each slot
    sign: np.ndarray                  # (D,) +1 / -1 per slot

    @classmethod
    def identity(cls, D: int) -> "View":
        return cls(np.arange(D), np.ones(D))


class Realised:
    """Day matrices of a universe under a view."""

    def __init__(self, U: Universe, view: View):
        a = U.agg()
        m, s = view.mapping, view.sign
        self.U, self.view = U, view
        self.n = a["n"][:, m]
        g = a["g"][:, m] * s
        self.gross = g
        self.net1 = g - a["c1"][:, m]
        self.net2 = g - a["c2"][:, m]
        self.ss1 = a["g2"][:, m] - 2 * s * a["gc1"][:, m] + a["c1sq"][:, m]   # sum of squared trade net1


# ---------------------------------------------------------------- statistics

def sharpe_rows(X: np.ndarray, periods: int = 252) -> np.ndarray:
    """Annualised Sharpe of each row (ddof 1); 0 where the std is 0."""
    if X.shape[1] < 2:
        return np.zeros(X.shape[0])
    m = X.mean(axis=1)
    sd = X.std(axis=1, ddof=1)
    tol = 1e-9 * np.maximum(1.0, np.abs(X).max(axis=1))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(sd > tol, m / sd * math.sqrt(periods), 0.0)


def _spearman_ranks(x: np.ndarray) -> np.ndarray:
    return pd.Series(x).rank(method="average").to_numpy()


def persistence(train: list, nxt: list, n_perm: int, seed: int) -> dict:
    """Pooled Spearman of training vs next-year Sharpe over rounds; one-sided
    permutation p (next-year values shuffled within each round)."""
    tr = np.concatenate(train) if train else np.zeros(0)
    nx = np.concatenate(nxt) if nxt else np.zeros(0)
    n = len(tr)
    if n < 3 or np.ptp(tr) == 0 or np.ptp(nx) == 0:
        return {"rho": float("nan"), "p": 1.0, "n": n}
    rt, rn = _spearman_ranks(tr), _spearman_ranks(nx)
    rt = (rt - rt.mean()) / rt.std()
    def rho(rn_):
        z = (rn_ - rn_.mean()) / rn_.std()
        return float((rt * z).mean())
    obs = rho(rn)
    rng = np.random.default_rng(seed)
    bounds = np.cumsum([0] + [len(x) for x in train])
    hits = 0
    for _ in range(n_perm):
        p = np.empty(n, dtype=int)
        for a, b in zip(bounds[:-1], bounds[1:]):
            p[a:b] = a + rng.permutation(b - a)
        hits += rho(rn[p]) >= obs
    return {"rho": obs, "p": (1 + hits) / (1 + n_perm), "n": n}


# ---------------------------------------------------------------- one round

def _slots(U: Universe, start, end) -> np.ndarray:
    return np.flatnonzero((U.dates >= np.datetime64(start)) & (U.dates <= np.datetime64(end)))


def round_stats(R: Realised, slots: np.ndarray, rname: str, cfg: dict) -> dict:
    """Per-combo training statistics and rule flags 1-5 (rule 6 later)."""
    U, cm = R.U, cfg["common"]
    yrs = U.years[slots]
    uy = np.unique(yrs)
    Y = (yrs[:, None] == uy[None, :]).astype(float)          # (W, Ny)
    n = R.n[:, slots].sum(axis=1)
    n_y = R.n[:, slots] @ Y
    net1 = R.net1[:, slots]
    s_net1, s_net2 = net1.sum(axis=1), R.net2[:, slots].sum(axis=1)
    s_gross = R.gross[:, slots].sum(axis=1)
    y_net = net1 @ Y
    with np.errstate(divide="ignore", invalid="ignore"):
        mean = np.where(n > 0, s_net1 / n, 0.0)
        var = np.where(n > 1, (R.ss1[:, slots].sum(axis=1) - n * mean ** 2) / (n - 1), 0.0)
        t = np.where((n > 1) & (var > 0), mean / np.sqrt(np.maximum(var, 1e-300) / n), 0.0)
        gross_ticks = np.where(n > 0, s_gross / n / U.tick_value, 0.0)
    r1 = rule1(n, n_y, uy, rname, cfg)
    # rule 5
    pos_years = (y_net > 0).sum(axis=1)
    best = y_net.max(axis=1)
    r5 = ((pos_years >= cm["rule5_min_positive_years"]) & (s_net1 - best > 0)
          & (best <= cm["rule5_max_year_share"] * s_net1))
    return {"n": n, "t": t, "gross_ticks": gross_ticks, "net1": s_net1, "net2": s_net2,
            "r1": r1, "r3": (s_net1 > 0) & (s_net2 > 0), "r5": r5,
            "sharpe": sharpe_rows(net1, cm["sharpe_periods"])}


def rule1(n: np.ndarray, n_y: np.ndarray, uy: np.ndarray, rname: str, cfg: dict) -> np.ndarray:
    """Eligibility rule 1: total trades and trades in each (full / 2010) year."""
    cm = cfg["common"]
    need_y = np.array([cm["rule1_min_partial_2010"] if y == 2010 else cm["rule1_min_per_full_year"]
                       for y in uy])
    return (n >= cm["rule1_min_trades"][rname]) & (n_y >= need_y[None, :]).all(axis=1)


def min_gross_ticks(procedure: str, market: str, cfg: dict) -> float:
    """Eligibility rule 2 bar. ES/NQ: the registered values of
    config/procedures.yaml. Markets added later: the same multiple of the
    market's own round trip (config/combos_v2.yaml), a mechanical extension of
    the registered text, not a new procedure."""
    reg = cfg["procedures"][procedure]["min_gross_ticks"]
    if market in reg:
        return reg[market]
    from research import market_constants as mc
    return mc.new_market_bar(procedure, market)


# ---------------------------------------------------------------- PE v2

def pe_v2(U: Universe, view: View, cfg: dict, rounds=("R1", "R2", "R3"), n_perm: int = 0,
          seed: int = 1) -> dict:
    """PE v2 (owner decision 2026-12-04, Task 3 review): persistence of skill,
    not of cost drag or market drift.
    Score per cell and window = annualised Sharpe of the cell's daily sums of
    DRIFT-ADJUSTED GROSS P&L: per trade gross - side x mu x holding minutes x $
    per point, mu = the market's mean RTH move per minute over that window
    (training window or trade year, all sessions in it). Costs are not in the
    score. Pool: cells meeting eligibility rule 1 in the training window, each
    at its exit with the highest training score (ties: lower combo number).
    Statistic: pooled Spearman of training vs next-year score; the plain
    within-round permutation p is reported (n_perm > 0). Significance against
    null (ii) is judged by the caller (90th percentile of null rho).
    Under a view the market moves follow the same mapping and signs as the
    gross P&L, so the drift term stays consistent with the flipped P&L."""
    if U.moves is None or U.minutes is None:
        raise ValueError("PE v2 needs market moves (Universe.moves / minutes)")
    a = U.agg()
    m, sg = view.mapping, view.sign
    mk = U.combos["market"].to_numpy()
    G = a["g"][:, m] * sg                       # viewed once; windows are contiguous slices
    SH = a["shpv"][:, m]
    NN = a["n"][:, m]
    mv = {k: sg * U.moves[k][m] for k in np.unique(mk)}
    mn = {k: U.minutes[k][m] for k in np.unique(mk)}
    tr_all, nx_all, sizes = [], [], []

    def score(slots):
        sl = slice(slots[0], slots[-1] + 1) if len(slots) and slots[-1] - slots[0] + 1 == len(slots) else slots
        mu = np.zeros(U.C)
        for k in mv:
            mins = mn[k][sl].sum()
            mu[mk == k] = mv[k][sl].sum() / mins if mins > 0 else 0.0
        adj = G[:, sl] - mu[:, None] * SH[:, sl]
        return sharpe_rows(adj, cfg["common"]["sharpe_periods"])

    for rn in rounds:
        rc = cfg["rounds"][rn]
        if rc.get("use") != "design" and not cfg.get("_allow_sealed_rounds"):
            raise RuntimeError(f"{rn} trades a sealed year; only design rounds may run")
        tr = _slots(U, rc["train_start"], rc["train_end"])
        ty = _slots(U, f"{rc['trade_year']}-01-01", f"{rc['trade_year']}-12-31")
        yrs = U.years[tr]
        uy = np.unique(yrs)
        Y = (yrs[:, None] == uy[None, :]).astype(float)
        nn = NN[:, tr]
        r1 = rule1(nn.sum(axis=1), nn @ Y, uy, rn, cfg)
        s_tr = score(tr)
        best = _best_per_cell(U.combos, r1, s_tr, -np.arange(U.C, dtype=float))
        if len(best):
            c = best["combo"].to_numpy()
            tr_all.append(best["sharpe"].to_numpy())
            nx_all.append(score(ty)[c])
            sizes.append(len(c))
    if n_perm > 0:
        res = persistence(tr_all, nx_all, n_perm, seed)
    else:
        res = persistence(tr_all, nx_all, 0, seed)
        res["p"] = float("nan")
    res["pool_sizes"] = sizes
    return res


def drop_best_net(net: np.ndarray, share: float) -> float:
    k = math.ceil(round(share * len(net), 9)) if len(net) else 0
    return float(net.sum() - np.sort(net)[::-1][:k].sum())


def _best_per_cell(combos: pd.DataFrame, mask, sharpe, t) -> pd.DataFrame:
    """For each cell, the combo with the highest Sharpe (ties: t) among mask."""
    idx = np.flatnonzero(mask)
    if not len(idx):
        return pd.DataFrame(columns=["combo", "cell", "sharpe", "t"])
    d = pd.DataFrame({"combo": idx, "cell": combos["cell"].to_numpy()[idx],
                      "sharpe": sharpe[idx], "t": t[idx]})
    d = d.sort_values(["sharpe", "t", "combo"], ascending=[False, False, True])
    return d.drop_duplicates("cell").reset_index(drop=True)


def select(R: Realised, slots, st: dict, eligible: np.ndarray, cfg: dict) -> list:
    """Greedy top-N cells by best eligible exit, skipping correlated cells."""
    cm = cfg["common"]
    ranked = _best_per_cell(R.U.combos, eligible, st["sharpe"], st["t"])
    chosen = []
    for r in ranked.itertuples():
        x = R.net1[r.combo, slots]
        ok = True
        for c in chosen:
            y = R.net1[c["combo"], slots]
            if x.std() > 0 and y.std() > 0 and np.corrcoef(x, y)[0, 1] > cm["max_corr"]:
                ok = False
                break
        if ok:
            chosen.append({"combo": int(r.combo), "cell": r.cell, "sharpe": float(r.sharpe),
                           "t": float(r.t)})
        if len(chosen) == cm["top_n"]:
            break
    return chosen


def trade_year(R: Realised, slots: np.ndarray, chosen: list) -> dict:
    """Trade the chosen cells (rank order) over `slots`, one position at a time."""
    U, view = R.U, R.view
    parts = []
    for rank, c in enumerate(chosen):
        tr = U.trades_of(c["combo"], slots, view)
        parts.append(pd.DataFrame({**tr, "rank": rank, "combo": c["combo"]}))
    daily1 = np.zeros(len(slots))
    daily2 = np.zeros(len(slots))
    if not parts or sum(len(p) for p in parts) == 0:
        return {"trades": pd.DataFrame(), "daily1": daily1, "daily2": daily2, "n": 0, "long_short": None}
    t = pd.concat(parts, ignore_index=True).sort_values(["slot", "entry", "rank"]).reset_index(drop=True)
    keep = np.zeros(len(t), dtype=bool)
    cur_slot, cur_exit = -1, -1
    for i, (sl, en, ex) in enumerate(zip(t["slot"].to_numpy(), t["entry"].to_numpy(), t["exit"].to_numpy())):
        if sl != cur_slot or en >= cur_exit:
            keep[i] = True
            cur_slot, cur_exit = sl, ex
    t = t[keep].reset_index(drop=True)
    pos = {s: i for i, s in enumerate(slots)}
    ii = np.array([pos[s] for s in t["slot"]])
    np.add.at(daily1, ii, t["net1"].to_numpy())
    np.add.at(daily2, ii, t["net2"].to_numpy())
    return {"trades": t, "daily1": daily1, "daily2": daily2, "n": len(t)}


def run_rounds(U: Universe, view: View, cfg: dict, rounds=("R1", "R2", "R3"),
               procedures=PROCEDURES, n_perm: int | None = None, seed: int | None = None,
               detail: bool = True, pe2_perm: int | None = None) -> dict:
    """Run the procedures over the rounds on one view. Returns per procedure the
    rounds' selections and the concatenated out-of-sample stream, the shared
    persistence result, and the design-screen verdict per procedure."""
    ds = cfg["design_screen"]
    n_perm = ds["permutations"] if n_perm is None else n_perm
    seed = ds["seed"] if seed is None else seed
    R = Realised(U, view)
    out = {p: {"rounds": {}, "daily1": [], "daily2": [], "n_trades": 0} for p in procedures}
    pers_tr, pers_nx = [], []
    markets = U.combos["market"].to_numpy()
    for rn in rounds:
        rc = cfg["rounds"][rn]
        if rc.get("use") != "design" and not cfg.get("_allow_sealed_rounds"):
            raise RuntimeError(f"{rn} trades a sealed year; only design rounds may run")
        tr_slots = _slots(U, rc["train_start"], rc["train_end"])
        ty_slots = _slots(U, f"{rc['trade_year']}-01-01", f"{rc['trade_year']}-12-31")
        st = round_stats(R, tr_slots, rn, cfg)
        # persistence pool: cells meeting rule 1, best rule-1 exit by training Sharpe
        best = _best_per_cell(U.combos, st["r1"], st["sharpe"], st["t"])
        if len(best):
            nxt = sharpe_rows(R.net1[best["combo"].to_numpy()][:, ty_slots],
                              cfg["common"]["sharpe_periods"])
            pers_tr.append(best["sharpe"].to_numpy())
            pers_nx.append(nxt)
        base = st["r1"] & st["r3"] & st["r5"]
        for p in procedures:
            pc = cfg["procedures"][p]
            bar = {m: min_gross_ticks(p, m, cfg) for m in np.unique(markets)}   # once per market
            thr = np.array([bar[m] for m in markets])
            cand = base & (st["gross_ticks"] >= thr) & (st["t"] >= pc["min_t"])
            elig = cand.copy()
            for c in np.flatnonzero(cand):                      # rule 6 on trades
                net = U.trades_of(int(c), tr_slots, view)["net1"]
                elig[c] = drop_best_net(net, cfg["common"]["rule6_drop_best_share"]) > 0
            chosen = select(R, tr_slots, st, elig, cfg)
            ty = trade_year(R, ty_slots, chosen)
            o = out[p]
            o["daily1"].append(ty["daily1"])
            o["daily2"].append(ty["daily2"])
            o["n_trades"] += ty["n"]
            rd = {"n_eligible_combos": int(elig.sum()),
                  "n_eligible_cells": int(pd.Series(U.combos["cell"].to_numpy()[elig]).nunique()),
                  "selected": chosen, "stand_aside": not chosen, "n_trades": ty["n"],
                  "net1": float(ty["daily1"].sum()), "net2": float(ty["daily2"].sum())}
            if detail:
                rd["trades"] = ty["trades"]
            o["rounds"][rn] = rd
    pers = persistence(pers_tr, pers_nx, n_perm, seed)
    pe2 = (pe_v2(U, view, cfg, rounds, n_perm if pe2_perm is None else pe2_perm, seed)
           if U.moves is not None else None)
    for p in procedures:
        o = out[p]
        d1 = np.concatenate(o["daily1"]) if o["daily1"] else np.zeros(0)
        d2 = np.concatenate(o["daily2"]) if o["daily2"] else np.zeros(0)
        o["daily1"], o["daily2"] = d1, d2
        o["net1"], o["net2"] = float(d1.sum()), float(d2.sum())
        o["oos_ok"] = o["net1"] > 0 and o["net2"] > 0
        o["pass"] = bool(o["oos_ok"] and pers["rho"] > ds["persistence_min_spearman"]
                         and pers["p"] < ds["persistence_max_p"])
    return {"procedures": out, "persistence": pers, "pe_v2": pe2,
            "persistence_pool": {"train": pers_tr, "next": pers_nx}}
