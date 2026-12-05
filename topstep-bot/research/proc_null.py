"""Procedure-level null for P1 and P1b (verification round, Task 3e).

Works on stored per-combo trades (research/procedure.Universe); nothing is
re-backtested. Each null draw is a VIEW of the design calendar:
  shuffle       whole trading days resampled with a stationary block bootstrap
                (mean block 5 days, circular). Every combo's trades of a source
                day move together into the slot, so cross-combo correlation and
                each day's intraday order stay; calendar structure (which year,
                persistence) is destroyed. Each combo's mean edge is KEPT.
  shuffle_flip  the same, plus a random sign per block applied to every
                combo's GROSS P&L in that block (costs kept): removes mean edge
                too, keeps cross-combo correlation and the tails. A false pass
                here = passing with no edge (CHECKPOINT C1 uses this one).
Then rounds R1-R3 of both procedures run unchanged (procedure.run_rounds) and
the design screen is recorded: pass = R1-R3 stream net > 0 at 1 and 2 ticks
AND persistence Spearman > 0 with permutation p < 0.10.

Sanity (synthetic_universe): pure-noise combos (gross mean 0) with realistic
correlation clusters; the false-pass rate of the real-run path must be <= 5%.

Usage:
  python -m research.proc_null sanity --draws 200
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research import overfit  # noqa: E402
from research import procedure as pr  # noqa: E402

MODES = ("shuffle", "shuffle_flip")
RESULTS = ROOT / "results" / "proc_null"
MARKET_SPEC = {  # $ per tick at 1 micro; costs per trade at 1 / 2 ticks per side + fees
    "es": {"tick_value": 1.25, "c1": 2 * 1.25 + 1.22, "c2": 4 * 1.25 + 1.22},
    "nq": {"tick_value": 0.50, "c1": 2 * 0.50 + 1.22, "c2": 4 * 0.50 + 1.22},
}


# ---------------------------------------------------------------- views

def block_view(D: int, rng, mean_block: float, flip: bool) -> pr.View:
    m = overfit.stationary_bootstrap_indices(D, 1, mean_block, rng)[0]
    start = np.r_[True, m[1:] != (m[:-1] + 1) % D]
    block_id = np.cumsum(start) - 1
    sign = np.ones(D)
    if flip:
        s = rng.choice([-1.0, 1.0], size=int(block_id.max()) + 1)
        sign = s[block_id]
    return pr.View(m, sign)


def run_null(U: pr.Universe, cfg: dict, mode: str, n: int | None = None, seed: int | None = None,
             n_perm: int | None = None, log=None) -> pd.DataFrame:
    if mode not in MODES:
        raise ValueError(mode)
    nc = cfg["proc_null"]
    n = nc["shuffles"] if n is None else n
    seed = nc["seed"] if seed is None else seed
    n_perm = cfg["design_screen"]["permutations_null"] if n_perm is None else n_perm
    rows = []
    for k in range(n):
        rows.append(null_draw(U, cfg, mode, k, seed, n_perm))
        if log and (k + 1) % 25 == 0:
            log(f"{mode}: {k + 1}/{n}")
    return pd.DataFrame(rows)


def null_draw(U: pr.Universe, cfg: dict, mode: str, k: int, seed: int, n_perm: int) -> dict:
    """One null draw; its view depends only on (seed, mode, k), so draws can
    run in any order or in parallel. PE v2's Spearman is recorded (no
    permutations inside a draw: it is judged against the draws themselves)."""
    rng = np.random.default_rng([seed, MODES.index(mode), k])
    v = block_view(U.D, rng, cfg["proc_null"]["mean_block_days"], flip=(mode == "shuffle_flip"))
    r = pr.run_rounds(U, v, cfg, n_perm=n_perm, seed=seed + k, detail=False, pe2_perm=0)
    row = {"mode": mode, "draw": k, "rho": r["persistence"]["rho"], "p": r["persistence"]["p"],
           "rho_v2": r["pe_v2"]["rho"] if r.get("pe_v2") else float("nan")}
    for p, o in r["procedures"].items():
        row.update({f"{p}_pass": o["pass"], f"{p}_oos_ok": o["oos_ok"], f"{p}_net1": o["net1"],
                    f"{p}_net2": o["net2"], f"{p}_trades": o["n_trades"],
                    f"{p}_stand_aside": sum(rd["stand_aside"] for rd in o["rounds"].values())})
    return row


def rates(df: pd.DataFrame) -> dict:
    return {p: float(df[f"{p}_pass"].mean()) for p in pr.PROCEDURES if f"{p}_pass" in df}


# ---------------------------------------------------------------- synthetic universe

def pe_v2_null(U: pr.Universe, cfg: dict, n: int, seed: int, mode: str = "shuffle_flip") -> np.ndarray:
    """PE v2 Spearman under n null views (no procedure run, no permutations)."""
    mb = cfg["proc_null"]["mean_block_days"]
    out = []
    for k in range(n):
        rng = np.random.default_rng([seed, MODES.index(mode), k])
        out.append(pr.pe_v2(U, block_view(U.D, rng, mb, flip=(mode == "shuffle_flip")), cfg)["rho"])
    return np.array(out)


def pe_v2_verdict(rho: float, null_rho: np.ndarray, q: float = 90.0) -> dict:
    """PE v2 passes when the real Spearman exceeds the q-th percentile of the
    null (ii) Spearman distribution (strictly)."""
    nr = null_rho[np.isfinite(null_rho)]
    thr = float(np.percentile(nr, q)) if len(nr) else float("nan")
    share = float(np.mean(nr >= rho)) if len(nr) and np.isfinite(rho) else float("nan")
    return {"rho": float(rho), "threshold": thr, "q": q, "null_draws": int(len(nr)),
            "null_share_ge": share, "pass": bool(np.isfinite(rho) and np.isfinite(thr) and rho > thr)}


def synthetic_universe(seed: int, n_groups: int = 28, cells_per_group: int = 7, n_exits: int = 14,
                       start: str = "2010-06-07", end: str = "2015-12-31", rate=(0.25, 0.9),
                       group_rho: float = 0.6, exit_rho=(0.6, 0.95), edge_ticks: dict | None = None,
                       persistent_cells=(), drift_pts_per_min: float = 0.0,
                       long_cells=()) -> pr.Universe:
    """Noise combos with realistic correlation: a group (trigger) has event
    days and base outcomes; its cells (setup variants) take ~70% of the
    group's events with outcomes correlated `group_rho`; each cell's exits
    share the cell's outcome with correlation in `exit_rho`. Gross mean 0
    unless a cell is in `persistent_cells` (then mean edge_ticks[market] in
    every year). Half the groups are ES, half NQ. Defaults: 28 x 7 x 14 = 2,744.
    Each trade has a side (the group event's direction; always long for cells in
    `long_cells`) and a holding time; each market has a daily RTH move (390
    minutes, noise with sd 15 / 40 points ES / NQ plus drift_pts_per_min x 390).
    With a drift, every trade's gross also gets side x drift x holding minutes
    (in $): market drift masquerading as edge."""
    rng = np.random.default_rng(seed)
    dates = np.arange(np.datetime64(start, "D"), np.datetime64(end, "D") + np.timedelta64(1, "D"))
    dates = dates[np.is_busday(dates)]
    D = len(dates)
    rows, tr = [], {k: [] for k in ("combo", "day", "entry", "exit", "gross", "c1", "c2", "sh", "side")}
    mrng = np.random.default_rng([seed, 99])
    moves = {mk: mrng.normal(0, sd, D) + drift_pts_per_min * 390 for mk, sd in (("es", 15.0), ("nq", 40.0))}
    minutes = {mk: np.full(D, 390.0) for mk in moves}
    cell_no = 0
    for g in range(n_groups):
        mk = "es" if g % 2 == 0 else "nq"
        spec = MARKET_SPEC[mk]
        sigma = (12 if mk == "es" else 40) * spec["tick_value"]           # $ per trade
        r = rng.uniform(*rate)
        gdays = np.flatnonzero(rng.random(D) < r)
        gout = rng.standard_t(4, len(gdays)) / np.sqrt(2.0)               # t4 scaled to sd 1
        gentry = rng.integers(930, 1200, len(gdays))
        gside = rng.choice([-1.0, 1.0], len(gdays))
        for c in range(cells_per_group):
            take = rng.random(len(gdays)) < 0.7
            days, base = gdays[take], gout[take]
            cout = group_rho * base + np.sqrt(1 - group_rho ** 2) * rng.standard_t(4, len(days)) / np.sqrt(2.0)
            ent = gentry[take]
            side = np.ones(len(days)) if cell_no in long_cells else gside[take]
            mu = 0.0
            if cell_no in persistent_cells:
                mu = (edge_ticks or {}).get(mk, 0.0) * spec["tick_value"]
            for e in range(n_exits):
                rho = rng.uniform(*exit_rho)
                x = rho * cout + np.sqrt(1 - rho ** 2) * rng.standard_normal(len(days))
                k = len(rows)
                rows.append({"combo_id": f"g{g}c{c}e{e}", "cell": f"g{g}c{c}", "exit": f"e{e}",
                             "market": mk})
                hold = rng.integers(5, 120, len(days))
                tr["combo"].append(np.full(len(days), k))
                tr["day"].append(days)
                tr["entry"].append(ent)
                tr["exit"].append(ent + hold)
                tr["gross"].append(x * sigma + mu + side * drift_pts_per_min * hold * spec["tick_value"] / 0.25)
                tr["sh"].append(side * hold)
                tr["side"].append(side)
                tr["c1"].append(np.full(len(days), spec["c1"]))
                tr["c2"].append(np.full(len(days), spec["c2"]))
            cell_no += 1
    combos = pd.DataFrame(rows)
    tv = np.array([MARKET_SPEC[m]["tick_value"] for m in combos["market"]])
    return pr.Universe(dates, combos, tv, **{k: np.concatenate(v) for k, v in tr.items()},
                       moves=moves, minutes=minutes)


# ---------------------------------------------------------------- sanity CLI

def sanity(draws: int, seed: int, cfg: dict, n_perm: int, log=print) -> pd.DataFrame:
    rows = []
    t0 = time.time()
    for k in range(draws):
        U = synthetic_universe(seed=seed * 100003 + k)
        r = pr.run_rounds(U, pr.View.identity(U.D), cfg, n_perm=n_perm, seed=k, detail=False)
        row = {"draw": k, "rho": r["persistence"]["rho"], "p": r["persistence"]["p"]}
        for p, o in r["procedures"].items():
            row.update({f"{p}_pass": o["pass"], f"{p}_net1": o["net1"], f"{p}_net2": o["net2"],
                        f"{p}_trades": o["n_trades"],
                        f"{p}_stand_aside": sum(rd["stand_aside"] for rd in o["rounds"].values())})
        rows.append(row)
        if (k + 1) % 20 == 0:
            df = pd.DataFrame(rows)
            log(f"{k + 1}/{draws} draws, false-pass so far {rates(df)} ({time.time() - t0:.0f}s)")
    return pd.DataFrame(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sanity")
    s.add_argument("--draws", type=int, default=200)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--perm", type=int, default=None)
    a = ap.parse_args(argv)
    cfg = pr.load_config()
    if a.cmd == "sanity":
        if a.draws < 200:
            print("WARNING: fewer than the 200 draws the brief requires")
        n_perm = a.perm or cfg["design_screen"]["permutations_null"]
        df = sanity(a.draws, a.seed, cfg, n_perm)
        run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "_sanity"
        out = RESULTS / run_id
        out.mkdir(parents=True, exist_ok=True)
        df.to_csv(out / "draws.csv", index=False)
        res = {"run_id": run_id, "draws": a.draws, "seed": a.seed, "permutations": n_perm,
               "false_pass_rate": rates(df), "persistence_p_below_0.10": float((df["p"] < 0.10).mean()),
               "limit": 0.05,
               "ok": all(v <= 0.05 for v in rates(df).values())}
        for p in pr.PROCEDURES:
            res[f"{p}_oos_net_positive_both"] = float(((df[f"{p}_net1"] > 0) & (df[f"{p}_net2"] > 0)).mean())
            res[f"{p}_mean_stand_aside_rounds"] = float(df[f"{p}_stand_aside"].mean())
        (out / "summary.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
