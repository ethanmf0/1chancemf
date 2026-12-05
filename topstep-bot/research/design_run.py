"""Design-phase run of P1 and P1b: look D1 (menu v1, verification round) and
looks D2 / D3 (limit round, Task 5; universes in combo_engine.LOOKS).
D2 = ES/NQ menu v1 + v2, POST-LOOK (the limit fade triggers came from looking
at D1). D3 = ZN, menu v2, a market never looked at. Never pooled.

Rounds R1-R3 only (select 2010-2012 trade 2013; 2011-2013 / 2014; 2012-2014 /
2015) on the DESIGN partition (results/combos/v1/design). The sealed partition
is never opened; R4-R6 refuse to run (procedure.run_rounds).

Two commands:
  pe2-sanity  PE v2 sanity required before the real run (Task 3 review, point 4):
              200 synthetic noise universes (costs on): PE v2 must pass in <= 10%
              (else report and stop, exit code 2); universes with a planted
              persistent edge (3 cells, gross edge = 1 round-trip cost every
              year) must be detected in most draws. PE v2 on each universe is
              judged against its own null (ii) draws.
  run         one real design look (--look D2 | D3) for P1 and P1b:
              rounds, selections, stand-asides, OOS stream (1 and 2 ticks),
              PE v1 (reported only) and PE v2 (C1), both procedure-level nulls
              (500 shuffles each), effective N (clustering and eigenvalue),
              deflated Sharpe, PBO (CSCV, 16 blocks), Hansen SPA / White RC,
              CHECKPOINT C1 (plus the practical gate: a round with a non-zero
              selection), ledger rows, report journal/results/design_look_<look>.md.

Reading (recorded before the real run): a null (ii) draw's DESIGN SCREEN
passes when its OOS stream is > 0 at 1 and 2 ticks AND its PE v2 Spearman
exceeds the 90th percentile of the null (ii) PE v2 distribution (the PE v2
rule applied to the draw). The old screen (OOS and PE v1 p < 0.10) is reported
beside it.

    python -m research.design_run pe2-sanity     # rerun the same command to resume
    python -m research.design_run run --look D2  # null draws resume from results/design_run/D2_nulls
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import csv
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research import overfit, trials  # noqa: E402
from research import proc_null as pn  # noqa: E402
from research import procedure as pr  # noqa: E402

RESULTS = ROOT / "results" / "design_run"
REPORT = ROOT / "journal" / "results"
SCRIPT = "research/design_run.py"
FAMILY = "procedure_looks"
WORKERS = max(1, min(8, (os.cpu_count() or 2) - 2))
PE2_Q = 90.0
SANITY_MAX = 0.10
C1_MAX_FALSE_PASS = 0.05


# ---------------------------------------------------------------- checkpoints

class Checkpoint:
    """Append-only CSV of finished jobs, so a crash loses only jobs in flight.
    meta.json in the same folder holds the settings; a restart with other
    settings is refused. Each row is written as one line and flushed to disk;
    a line cut by a crash (no newline) is dropped on the next start."""

    def __init__(self, folder: Path, fields: list, key: tuple, meta: dict):
        self.folder, self.fields, self.key = Path(folder), list(fields), key
        self.file = self.folder / "rows.csv"
        self.folder.mkdir(parents=True, exist_ok=True)
        mp = self.folder / "meta.json"
        if mp.exists():
            old = json.loads(mp.read_text(encoding="utf-8"))
            if old != json.loads(json.dumps(meta, default=str)):
                raise SystemExit(f"refused: {self.folder} holds a run with other settings {old}; "
                                 f"use another --out folder or delete it")
        else:
            mp.write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")
        self._repair()

    def _repair(self) -> None:
        if not self.file.exists():
            return
        raw = self.file.read_bytes()
        if raw and not raw.endswith(b"\n"):
            cut = raw.rfind(b"\n") + 1
            self.file.write_bytes(raw[:cut])

    def rows(self) -> list:
        if not self.file.exists() or self.file.stat().st_size == 0:
            return []
        with open(self.file, newline="", encoding="utf-8") as f:
            r = list(csv.reader(f))
        if not r or r[0] != self.fields:
            raise SystemExit(f"refused: {self.file} header does not match the code")
        return [dict(zip(self.fields, x)) for x in r[1:] if len(x) == len(self.fields)]

    def done(self) -> set:
        return {tuple(str(row[k]) for k in self.key) for row in self.rows()}

    def add(self, row: dict) -> None:
        new = not self.file.exists() or self.file.stat().st_size == 0
        with open(self.file, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(self.fields)
            w.writerow(["" if row.get(k) is None else row.get(k, "") for k in self.fields])
            f.flush()
            os.fsync(f.fileno())

    def frame(self) -> pd.DataFrame:
        if not self.file.exists():
            return pd.DataFrame(columns=self.fields)
        with open(self.file, newline="", encoding="utf-8") as f:
            lines = f.read()
        from io import StringIO
        df = pd.read_csv(StringIO(lines))
        for c in df.columns:
            if df[c].dtype == object and set(df[c].dropna().unique()) <= {"True", "False"}:
                df[c] = df[c] == "True"
        return df


def _run_jobs(fn, jobs: list, ck: Checkpoint, key_of, workers: int, log, label: str,
              initializer=None, initargs=()) -> None:
    """Run the jobs not yet in the checkpoint; append each result as it finishes."""
    done = ck.done()
    todo = [j for j in jobs if key_of(j) not in done]
    log(f"{label}: {len(jobs) - len(todo)} of {len(jobs)} already done, {len(todo)} to run")
    if not todo:
        return
    t0 = time.time()
    for var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ.setdefault(var, "1")      # workers inherit it: one BLAS thread each (12 x 20 ran out of memory)
    if workers <= 1:
        for i, j in enumerate(todo):
            if initializer:
                initializer(*initargs)
                initializer = None
            ck.add(fn(j))
            if (i + 1) % 25 == 0:
                log(f"{label}: {i + 1}/{len(todo)} ({time.time() - t0:.0f}s)")
        return
    with ProcessPoolExecutor(workers, initializer=initializer, initargs=initargs) as ex:
        futs = [ex.submit(fn, j) for j in todo]
        for i, f in enumerate(as_completed(futs)):
            ck.add(f.result())
            if (i + 1) % 25 == 0:
                log(f"{label}: {i + 1}/{len(todo)} ({time.time() - t0:.0f}s)")


# ---------------------------------------------------------------- PE v2 sanity

def _sanity_one(args) -> dict:
    kind, k, uni_seed, n_null, planted = args
    cfg = pr.load_config()
    kw = {}
    if planted:
        rng = np.random.default_rng([uni_seed, 5])
        kw = {"edge_ticks": {"es": 3.0, "nq": 4.4},
              "persistent_cells": tuple(int(x) for x in rng.choice(196, size=planted, replace=False))}
    U = pn.synthetic_universe(seed=uni_seed, **kw)
    rho = pr.pe_v2(U, pr.View.identity(U.D), cfg)["rho"]
    null = pn.pe_v2_null(U, cfg, n_null, seed=uni_seed)
    v = pn.pe_v2_verdict(rho, null, PE2_Q)
    return {"kind": kind, "draw": k, "universe_seed": uni_seed, "planted_cells": planted,
            "rho_v2": rho, "null_q90": v["threshold"], "null_share_ge": v["null_share_ge"],
            "pass": v["pass"], "cells": str(kw["persistent_cells"]) if planted else ""}


SANITY_FIELDS = ["kind", "draw", "universe_seed", "planted_cells", "rho_v2", "null_q90", "null_share_ge",
                 "pass", "cells"]


def pe2_sanity(noise: int = 200, planted: int = 100, n_null: int = 200, seed: int = 1,
               extra=((10, 50), (30, 50)), extra_null: int = 100, workers: int = WORKERS,
               log=print, out: Path | None = None) -> dict:
    """Resumable: every finished universe is appended to <out>/rows.csv; a
    restart with the same settings skips the finished ones."""
    jobs = [("noise", k, seed * 100003 + k, n_null, 0) for k in range(noise)]
    jobs += [("planted3", k, seed * 100003 + 50_000 + k, n_null, 3) for k in range(planted)]
    for cells, n in extra:
        jobs += [(f"planted{cells}", k, seed * 100003 + 90_000 + 1000 * cells + k, extra_null, cells)
                 for k in range(n)]
    out = Path(out or RESULTS / "pe2sanity")
    meta = {"noise": noise, "planted": planted, "n_null": n_null, "seed": seed,
            "extra": [list(e) for e in extra], "extra_null": extra_null, "quantile": PE2_Q}
    ck = Checkpoint(out, SANITY_FIELDS, ("kind", "draw"), meta)
    t0 = time.time()
    _run_jobs(_sanity_one, jobs, ck, lambda j: (j[0], str(j[1])), workers, log, "universes")
    df = ck.frame()
    if len(df) < len(jobs):
        raise SystemExit(f"only {len(df)} of {len(jobs)} universes finished")
    rates = df.groupby("kind")["pass"].mean().to_dict()
    summ = {"noise_universes": noise, "planted3_universes": planted, "null_draws": n_null,
            "extra_null_draws": extra_null, "quantile": PE2_Q, "seed": seed,
            "pass_rate": {k: float(v) for k, v in rates.items()},
            "noise_limit": SANITY_MAX, "noise_ok": bool(rates.get("noise", 1.0) <= SANITY_MAX),
            "noise_rho_median": float(df.loc[df["kind"] == "noise", "rho_v2"].median()),
            "runtime_s_this_session": round(time.time() - t0, 1), "folder": str(out)}
    (out / "summary.json").write_text(json.dumps(summ, indent=2), encoding="utf-8")
    return {"draws": df, "summary": summ}


# ---------------------------------------------------------------- real run pieces

_U = None


def _init_worker(menu):
    global _U
    from research import combo_engine as ce
    _U = ce.load_design_universe(menu)


def _null_job(args):
    mode, k, seed, n_perm = args
    return pn.null_draw(_U, pr.load_config(), mode, k, seed, n_perm)


NULL_FIELDS = ["mode", "draw", "rho", "p", "rho_v2"] + [f"{p}_{k}" for p in pr.PROCEDURES for k in
                                                         ("pass", "oos_ok", "net1", "net2", "trades",
                                                          "stand_aside")]


def universe_fingerprint(U) -> dict:
    return {"C": int(U.C), "D": int(U.D), "trades": int(len(U.gross)),
            "gross_sum": round(float(U.gross.sum()), 2), "first": str(U.dates[0]), "last": str(U.dates[-1])}


def nulls(U, cfg: dict, n: int, workers: int, menu: str | None, log=print,
          out: Path | None = None) -> pd.DataFrame:
    """Both procedure-level nulls, n draws each, resumable (each finished draw
    appended to <out>/rows.csv). With `menu` the workers load the design
    universe themselves; otherwise the draws run in this process."""
    seed, n_perm = cfg["proc_null"]["seed"], cfg["design_screen"]["permutations_null"]
    jobs = [(mode, k, seed, n_perm) for mode in pn.MODES for k in range(n)]
    if out is None:
        return pd.DataFrame([pn.null_draw(U, cfg, *j) for j in jobs])
    meta = {"n": n, "seed": seed, "n_perm": n_perm, "mean_block": cfg["proc_null"]["mean_block_days"],
            "universe": universe_fingerprint(U)}
    ck = Checkpoint(out, NULL_FIELDS, ("mode", "draw"), meta)
    key = lambda j: (j[0], str(j[1]))  # noqa: E731
    if menu is not None and workers > 1:
        _run_jobs(_null_job, jobs, ck, key, workers, log, "null draws", _init_worker, (menu,))
    else:
        global _U
        _U = U
        _run_jobs(_null_job, jobs, ck, key, 1, log, "null draws")
    df = ck.frame()
    if len(df) < len(jobs):
        raise SystemExit(f"only {len(df)} of {len(jobs)} null draws finished")
    return df.sort_values(["mode", "draw"]).reset_index(drop=True)


def screen_rates(df: pd.DataFrame, q: float = PE2_Q) -> dict:
    """Design-screen false-pass rates per null and procedure: new screen (OOS
    and PE v2 above the null's own q-th percentile) and the old one."""
    out = {}
    for mode, g in df.groupby("mode"):
        thr = float(np.nanpercentile(g["rho_v2"], q))
        o = {"pe2_threshold": thr, "pe2_pass_share": float((g["rho_v2"] > thr).mean())}
        for p in pr.PROCEDURES:
            oos = g[f"{p}_oos_ok"].astype(bool)
            o[p] = {"screen_v2": float((oos & (g["rho_v2"] > thr)).mean()),
                    "screen_v1": float(g[f"{p}_pass"].astype(bool).mean()),
                    "oos_ok": float(oos.mean()),
                    "mean_stand_aside_rounds": float(g[f"{p}_stand_aside"].mean())}
        out[mode] = o
    return out


def combo_matrix(U, cost: str = "c1") -> np.ndarray:
    """D x C daily net matrix (design calendar, 0 on no-trade days)."""
    a = U.agg()
    return (a["g"] - a[cost]).T


def stream_frame(U, cfg: dict, o: dict, rounds=("R1", "R2", "R3")) -> pd.DataFrame:
    slots = np.concatenate([pr._slots(U, f"{cfg['rounds'][r]['trade_year']}-01-01",
                                      f"{cfg['rounds'][r]['trade_year']}-12-31") for r in rounds])
    return pd.DataFrame({"session_date": pd.to_datetime(U.dates[slots]), "net_pnl": o["daily1"],
                         "net2": o["daily2"]})


def run(U, cfg: dict, *, n_null: int | None = None, workers: int = WORKERS, menu: str | None = "v1",
        n_perm: int | None = None, spa_boot: int = 2000, pbo_blocks: int = 16, log=print,
        null_out: Path | None = None) -> dict:
    t0 = time.time()
    n_null = cfg["proc_null"]["shuffles"] if n_null is None else n_null
    real = pr.run_rounds(U, pr.View.identity(U.D), cfg, n_perm=n_perm, detail=True)
    log(f"real rounds done ({time.time() - t0:.0f}s)")
    nd = nulls(U, cfg, n_null, workers, menu, log, out=null_out)
    log(f"nulls done ({time.time() - t0:.0f}s)")
    rates = screen_rates(nd)
    pe2 = pn.pe_v2_verdict(real["pe_v2"]["rho"], nd.loc[nd["mode"] == "shuffle_flip", "rho_v2"].to_numpy(),
                           PE2_Q)
    pe2["p_perm"] = real["pe_v2"]["p"]
    pe2["pool_sizes"] = real["pe_v2"]["pool_sizes"]
    M = combo_matrix(U)
    en = overfit.effective_n_dense(M, 0.5)
    eig = overfit.effective_n_eigen(M)
    sr_all = pr.sharpe_rows(M.T)
    var_sr = float(np.var(sr_all, ddof=1))
    pbo = overfit.pbo(M, pbo_blocks)
    spa = overfit.spa_test(M, n_boot=spa_boot, seed=1)
    log(f"overfitting statistics done ({time.time() - t0:.0f}s)")
    procs = {}
    for p in pr.PROCEDURES:
        o = real["procedures"][p]
        sf = stream_frame(U, cfg, o)
        s = trials.series_stats(sf["net_pnl"])
        dsr = None
        if s["sharpe"] is not None:
            dsr = overfit.deflated_sharpe_detail(s["sharpe"], s["n_days"], s["skew"] or 0.0,
                                                 s["kurt"] or 3.0, en["n_eff"], var_sr)
        trades = pd.concat([rd["trades"].assign(round=rn) for rn, rd in o["rounds"].items()
                            if len(rd["trades"])], ignore_index=True) if any(
            len(rd["trades"]) for rd in o["rounds"].values()) else pd.DataFrame()
        yearly = sf.groupby(sf["session_date"].dt.year)[["net_pnl", "net2"]].sum()
        procs[p] = {"rounds": {rn: {k: v for k, v in rd.items() if k != "trades"}
                               for rn, rd in o["rounds"].items()},
                    "n_trades": o["n_trades"], "net1": o["net1"], "net2": o["net2"],
                    "oos_ok": o["oos_ok"], "sharpe": s["sharpe"], "n_days": s["n_days"],
                    "deflated": dsr, "yearly": {int(y): {"net1": float(r.net_pnl), "net2": float(r.net2)}
                                                for y, r in yearly.iterrows()},
                    "stream": sf, "trades": trades,
                    "null_ii_screen_v2": rates.get("shuffle_flip", {}).get(p, {}).get("screen_v2")}
    c1 = {p: {"pe2_pass": pe2["pass"],
              "null_ii_false_pass": procs[p]["null_ii_screen_v2"],
              "null_ok": procs[p]["null_ii_screen_v2"] is not None
              and procs[p]["null_ii_screen_v2"] <= C1_MAX_FALSE_PASS} for p in pr.PROCEDURES}
    for p in c1:
        c1[p]["pass"] = bool(c1[p]["pe2_pass"] and c1[p]["null_ok"])
    return {"real": real, "nulls": nd, "rates": rates, "pe2": pe2, "pe1": real["persistence"],
            "effective_n": {"clustering": en["n_eff"], "eigen": eig["n_eff"], "n_raw": U.C,
                            "eigen_constant": eig.get("n_constant")},
            "var_sr": var_sr, "pbo": {k: pbo[k] for k in ("pbo", "slope", "logit_median", "n_combos",
                                                          "blocks", "n_obs")},
            "spa": {k: spa[k] for k in ("spa_p", "spa_p_lower", "spa_p_upper", "rc_p", "best", "t_max")},
            "procedures": procs, "c1": c1, "runtime_s": round(time.time() - t0, 1)}


# ---------------------------------------------------------------- look diagnostics (design data only)

LOOK_TITLES = {
    "D1": "Design look D1: P1 and P1b on menu v1, rounds R1-R3 (verification round, Task 5)",
    "D2": "Design look D2 (POST-LOOK): P1 and P1b on ES/NQ menu v1 + v2, rounds R1-R3",
    "D3": "Design look D3 (clean): P1 and P1b on ZN menu v2, rounds R1-R3",
}
LOOK_NOTES = {
    "D2": "**POST-LOOK.** The limit fade triggers T2L / T5L came from looking at design look D1 (ES T5), on the "
          "same ES/NQ design data. This is weaker evidence than a first look and is not pooled with D3. "
          "Universe: the 2,744 stored menu v1 combos plus the 784 new T2L / T5L combos.",
    "D3": "ZN had not been looked at before this run (its Stage 1 setup scan, design data, set the E1 horizons). "
          "6E is parked (check C). Not pooled with D2. Universe: 1,764 ZN combos.",
}
FADE_TRIGGERS = ("T5", "T5L")


def trigger_table(U) -> pd.DataFrame:
    """Per market x trigger over the whole design period: gross and net per trade
    in the market's ticks, and the combos with positive total net."""
    a = U.agg()
    d = U.combos[["market", "trigger"]].copy()
    for k in ("n", "g", "c1", "c2"):
        d[k] = a[k].sum(axis=1)
    d["tv"] = U.tick_value
    d["pos1"] = (d["g"] - d["c1"]) > 0
    d["pos2"] = (d["g"] - d["c2"]) > 0
    rows = []
    for (m, t), g in d.groupby(["market", "trigger"], sort=False):
        n, tv = float(g["n"].sum()), float(g["tv"].iloc[0])
        per = lambda x: float(x) / n / tv if n else float("nan")  # noqa: E731
        rows.append({"market": m, "trigger": t, "combos": len(g), "trades": int(n),
                     "gross_ticks": per(g["g"].sum()), "cost1_ticks": per(g["c1"].sum()),
                     "net1_ticks": per(g["g"].sum() - g["c1"].sum()),
                     "net2_ticks": per(g["g"].sum() - g["c2"].sum()),
                     "net1": float(g["g"].sum() - g["c1"].sum()),
                     "positive1": int(g["pos1"].sum()), "positive2": int(g["pos2"].sum())})
    return pd.DataFrame(rows)


def rule_table(U, cfg: dict, rounds=("R1", "R2", "R3")) -> list:
    """Per round: combos passing each eligibility rule (rule 6 not included)."""
    R = pr.Realised(U, pr.View.identity(U.D))
    markets = U.combos["market"].to_numpy()
    rows = []
    for rn in rounds:
        rc = cfg["rounds"][rn]
        st = pr.round_stats(R, pr._slots(U, rc["train_start"], rc["train_end"]), rn, cfg)
        row = {"round": rn, "rule1": int(st["r1"].sum()), "rule3": int(st["r3"].sum()),
               "rule5": int(st["r5"].sum())}
        both = st["r1"] & st["r3"]
        row["max_t"] = float(st["t"][both].max()) if both.any() else float("nan")
        for p in pr.PROCEDURES:
            pc = cfg["procedures"][p]
            bar = {m: pr.min_gross_ticks(p, m, cfg) for m in np.unique(markets)}
            r2 = st["gross_ticks"] >= np.array([bar[m] for m in markets])
            r4 = st["t"] >= pc["min_t"]
            row.update({f"{p}_rule2": int(r2.sum()), f"{p}_rule4": int(r4.sum()),
                        f"{p}_rules1to3": int((both & r2).sum()),
                        f"{p}_rules1to5": int((both & r2 & r4 & st["r5"]).sum())})
        rows.append(row)
    return rows


def fade_worst_days(U, cfg: dict, R: dict) -> list:
    """Worst single day (net at 1 tick) of every selected T5 / T5L combo, in its
    training window and in its trade year."""
    a = U.agg()
    rows = []
    for p in pr.PROCEDURES:
        for rn, rd in R["procedures"][p]["rounds"].items():
            rc = cfg["rounds"][rn]
            for c in rd["selected"]:
                i = c["combo"]
                if U.combos.loc[i, "trigger"] not in FADE_TRIGGERS:
                    continue
                net = a["g"][i] - a["c1"][i]
                row = {"procedure": p, "round": rn, "combo_id": U.combos.loc[i, "combo_id"]}
                for key, (s, e) in (("train", (rc["train_start"], rc["train_end"])),
                                    ("trade", (f"{rc['trade_year']}-01-01", f"{rc['trade_year']}-12-31"))):
                    sl = pr._slots(U, s, e)
                    j = sl[int(np.argmin(net[sl]))]
                    row.update({f"{key}_worst": float(net[j]), f"{key}_date": str(U.dates[j])})
                rows.append(row)
    return rows


def gate(R: dict) -> dict:
    """Practical gate of the limit round: at least one round with a selection."""
    out = {}
    for p in pr.PROCEDURES:
        n = sum(not rd["stand_aside"] for rd in R["procedures"][p]["rounds"].values())
        out[p] = {"rounds_with_selection": int(n), "gate": n > 0,
                  "checkpoint": bool(R["c1"][p]["pass"] and n > 0)}
    return out


def diagnostics_md(R: dict, U, cfg: dict) -> list:
    L = ["", "## Eligibility rules, combos passing (training windows)", "",
         "| round | rule 1 | rule 2 P1 / P1b | rule 3 | rule 4 P1 / P1b | rule 5 | rules 1-3 P1 / P1b | "
         "rules 1-5 P1 / P1b | highest t among rules 1 and 3 |", "|---|---|---|---|---|---|---|---|---|"]
    for r in R["rules"]:
        L.append(f"| {r['round']} | {r['rule1']:,} | {r['P1_rule2']} / {r['P1b_rule2']} | {r['rule3']} | "
                 f"{r['P1_rule4']} / {r['P1b_rule4']} | {r['rule5']} | {r['P1_rules1to3']} / {r['P1b_rules1to3']} | "
                 f"{r['P1_rules1to5']} / {r['P1b_rules1to5']} | {_f(r['max_t'])} |")
    L += ["", "## Per trigger: gross against net (all combos, design 2010-06-07 to 2015-12-31)", "",
          "T2L / T5L are resting limit orders, T2 / T5 market entries. The pairs also differ in which trades "
          "they take, so the difference is not the entry cost alone. Ticks per trade in the market's tradable "
          "ticks.", "",
          "| market | trigger | combos | trades | gross ticks | cost ticks (1 tick slip) | net ticks (1) | "
          "net ticks (2) | net $ (1) | combos net > 0 (1 / 2) |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in R["triggers"].itertuples():
        L.append(f"| {r.market} | {r.trigger} | {r.combos} | {r.trades:,} | {_f(r.gross_ticks, 3)} | "
                 f"{_f(r.cost1_ticks, 2)} | {_f(r.net1_ticks, 3)} | {_f(r.net2_ticks, 3)} | ${_f(r.net1, 0)} | "
                 f"{r.positive1} / {r.positive2} |")
    L += ["", "## Worst single day of selected T5 / T5L combos (net at 1 tick, 1 contract)", ""]
    if not R["fade_days"]:
        L.append("No T5 or T5L cell was selected by either procedure in any round.")
    else:
        L += ["| procedure | round | combo | worst training day | worst trade-year day |", "|---|---|---|---|---|"]
        for r in R["fade_days"]:
            L.append(f"| {r['procedure']} | {r['round']} | {r['combo_id']} | ${_f(r['train_worst'])} "
                     f"({r['train_date']}) | ${_f(r['trade_worst'])} ({r['trade_date']}) |")
    return L


# ---------------------------------------------------------------- report

def _f(x, nd=2):
    return "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:,.{nd}f}"


def report(R: dict, U, run_id: str, cfg: dict, look: str = "D1") -> str:
    C = U.combos
    L = [f"# {LOOK_TITLES[look]}", ""]
    if look in LOOK_NOTES:
        L += [LOOK_NOTES[look], ""]
    L += [f"Run `{run_id}` (research/design_run.py). Design partition only (2010-06-07 to 2015-12-31); the "
          "sealed partition was not opened and R4-R6 were not run. P1 and P1b exactly as registered "
          "(config/procedures.yaml); PE v2 per the owner's Task 3 review."
          + (" The cost bar of rule 2 for ZN is the same multiple of ZN's own round trip (P1 4.4, P1b 3.3 "
             "ticks; config/combos_v2.yaml)." if look == "D3" else ""), ""]
    c1 = R["c1"]
    L += ["## CHECKPOINT C1", "",
          "| procedure | PE v2 passes | null (ii) design-screen false-pass rate | <= 5% | C1 |", "|---|---|---|---|---|"]
    for p in pr.PROCEDURES:
        L.append(f"| {p} | {'yes' if c1[p]['pe2_pass'] else 'no'} | {_f(100 * c1[p]['null_ii_false_pass'], 1)}% | "
                 f"{'yes' if c1[p]['null_ok'] else 'no'} | {'PASS' if c1[p]['pass'] else 'FAIL'} |")
    if "gate" in R:
        L += ["", "Practical gate (limit round): at least one round with a non-zero selection.", "",
              "| procedure | C1 | rounds with a selection | gate | C1 and gate |", "|---|---|---|---|---|"]
        for p in pr.PROCEDURES:
            g = R["gate"][p]
            L.append(f"| {p} | {'PASS' if c1[p]['pass'] else 'FAIL'} | {g['rounds_with_selection']} of 3 | "
                     f"{'yes' if g['gate'] else 'no'} | {'PASS' if g['checkpoint'] else 'FAIL'} |")
    L += ["", "Either way the work stops here: the sealed partition stays closed until the owner's freeze "
          "decision.", ""]
    pe2, pe1 = R["pe2"], R["pe1"]
    L += ["## Persistence", "",
          f"- PE v2 (drift-adjusted gross Sharpe, cells meeting rule 1, best training exit): Spearman "
          f"{_f(pe2['rho'], 3)} over {sum(pe2['pool_sizes'])} cell-rounds ({', '.join(map(str, pe2['pool_sizes']))} "
          f"per round). Null (ii) 90th percentile {_f(pe2['threshold'], 3)} ({pe2['null_draws']} draws); share of "
          f"null draws at or above the real value {_f(pe2['null_share_ge'], 3)}. Plain within-round permutation "
          f"p {_f(pe2['p_perm'], 4)}. Verdict: {'PASS' if pe2['pass'] else 'FAIL'}.",
          f"- PE v1 as first registered (net Sharpe; reported only, it measures cost drag): Spearman "
          f"{_f(pe1['rho'], 3)}, permutation p {_f(pe1['p'], 4)} (n {pe1['n']}).", ""]
    L += ["## Rounds", ""]
    for p in pr.PROCEDURES:
        o = R["procedures"][p]
        L += [f"### {p}", "", "| round | eligible combos | eligible cells | stand aside | selected cells (training Sharpe, t) | trades | net 1 tick | net 2 ticks |",
              "|---|---|---|---|---|---|---|---|"]
        for rn, rd in o["rounds"].items():
            sel = "; ".join(f"{c['cell']} @ {C.loc[c['combo'], 'exit']} ({c['sharpe']:.2f}, {c['t']:.2f})"
                            for c in rd["selected"]) or "none"
            L.append(f"| {rn} | {rd['n_eligible_combos']} | {rd['n_eligible_cells']} | "
                     f"{'yes' if rd['stand_aside'] else 'no'} | {sel} | {rd['n_trades']} | "
                     f"${_f(rd['net1'])} | ${_f(rd['net2'])} |")
        dsr = o["deflated"]
        L += ["", f"Combined out-of-sample stream 2013-2015: {o['n_trades']} trades, net ${_f(o['net1'])} at 1 tick, "
              f"${_f(o['net2'])} at 2 ticks per side; annualised Sharpe {_f(o['sharpe'])} over {o['n_days']} sessions. "
              f"By year: " + ", ".join(f"{y} ${_f(v['net1'])} / ${_f(v['net2'])}" for y, v in o["yearly"].items()) + ".",
              f"Deflated Sharpe probability: {_f(dsr['prob'], 3) if dsr else 'n/a (no variance)'}"
              + (f" (Sharpe {_f(dsr['sr'])}, expected max under the null {_f(dsr['sr0'])}, effective N {dsr['n_trials']})"
                 if dsr else "") + ".", ""]
        if len(o["trades"]):
            t = o["trades"]
            L.append(f"Traded entries: {int((t['side'] > 0).sum())} long, {int((t['side'] < 0).sum())} short; "
                     f"by combo: " + ", ".join(f"{C.loc[c, 'combo_id']} {n}" for c, n in t.groupby('combo').size().items()) + ".")
            L.append("")
    L += ["## Procedure-level nulls (500 shuffles each)", "",
          "| null | procedure | screen v2 (OOS and PE v2 > null q90) | screen v1 (OOS and PE v1 p < 0.10) | OOS > 0 at 1 and 2 ticks | mean stand-aside rounds |",
          "|---|---|---|---|---|---|"]
    for mode in ("shuffle_flip", "shuffle"):
        r = R["rates"].get(mode, {})
        name = "(ii) shuffle + sign flip" if mode == "shuffle_flip" else "(i) shuffle"
        for p in pr.PROCEDURES:
            x = r.get(p, {})
            L.append(f"| {name} | {p} | {_f(100 * x.get('screen_v2', float('nan')), 1)}% | "
                     f"{_f(100 * x.get('screen_v1', float('nan')), 1)}% | {_f(100 * x.get('oos_ok', float('nan')), 1)}% | "
                     f"{_f(x.get('mean_stand_aside_rounds'), 2)} |")
    en = R["effective_n"]
    L += ["", f"## Multiple testing over the {U.C:,} combos (design 2010-06-07 to 2015-12-31, daily net at 1 tick)", "",
          f"- Effective independent trials: clustering (average linkage, cut at correlation 0.5) {en['clustering']}; "
          f"eigenvalue (Li-Ji, cross-check) {_f(en['eigen'], 1)}; raw {en['n_raw']}.",
          f"- Variance of annualised Sharpe across combos: {_f(R['var_sr'], 4)}.",
          f"- PBO (CSCV, {R['pbo']['blocks']} blocks, {R['pbo']['n_combos']:,} splits, {R['pbo']['n_obs']} sessions): "
          f"{_f(R['pbo']['pbo'], 3)}; median logit {_f(R['pbo']['logit_median'], 2)}; OOS-on-IS Sharpe slope {_f(R['pbo']['slope'], 3)}.",
          f"- Hansen SPA (stationary bootstrap, mean block 5, flat benchmark): p {_f(R['spa']['spa_p'], 4)} "
          f"(lower {_f(R['spa']['spa_p_lower'], 4)}, upper {_f(R['spa']['spa_p_upper'], 4)}); White RC p {_f(R['spa']['rc_p'], 4)}; "
          f"best combo {C.loc[R['spa']['best'], 'combo_id']}.", "",
          f"Runtime {R['runtime_s']:.0f} s."]
    if "rules" in R:
        L += diagnostics_md(R, U, cfg)
    return "\n".join(L)


def log_looks(ledger: trials.Ledger, R: dict, run_id: str, cfg: dict, look: str = "D1") -> list:
    commit_rows = []
    menu = "v1" if look == "D1" else "v2"
    markets = ",".join(sorted(R.get("markets") or ("es", "nq")))
    label = "|POST-LOOK" if look == "D2" else ""
    from research import backtester as bt
    commit, dirty = bt.git_state()
    commit += "-dirty" if dirty else ""
    for p in pr.PROCEDURES:
        o = R["procedures"][p]
        commit_rows.append(ledger.record(
            trial_id=f"{run_id}_{p}_{look}", script=SCRIPT, family=FAMILY,
            variant=f"{p}|{look}|menu {menu}{label}",
            params={"rounds": ["R1", "R2", "R3"], "pe": "v2", "run_id": run_id},
            market=markets, daily=o["stream"][["session_date", "net_pnl"]], n_trades=o["n_trades"],
            code_commit=commit, write=False, menu_version=menu, procedure=p,
            look_id=look, partition="design"))
    ledger.append(commit_rows)
    return commit_rows


# ---------------------------------------------------------------- CLI

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("pe2-sanity")
    s.add_argument("--noise", type=int, default=200)
    s.add_argument("--planted", type=int, default=100)
    s.add_argument("--null", type=int, default=200)
    s.add_argument("--workers", type=int, default=WORKERS)
    s.add_argument("--out", type=Path, default=RESULTS / "pe2sanity",
                   help="checkpoint folder; rerun with the same folder to resume")
    r = sub.add_parser("run")
    r.add_argument("--look", choices=("D2", "D3"), required=True)     # D1 is done and logged
    r.add_argument("--workers", type=int, default=WORKERS)
    r.add_argument("--null-out", type=Path, default=None,
                   help="checkpoint folder for the null draws (default results/design_run/<look>_nulls); "
                        "rerun to resume")
    r.add_argument("--no-export", action="store_true")
    a = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    log = lambda x: print(x, flush=True)  # noqa: E731
    if a.cmd == "pe2-sanity":
        if a.noise < 200:
            print("WARNING: fewer than the 200 noise universes the owner asked for")
        res = pe2_sanity(a.noise, a.planted, a.null, workers=a.workers, log=log, out=a.out)
        print(json.dumps(res["summary"], indent=2))
        print(f"files: {a.out}")
        return 0 if res["summary"]["noise_ok"] else 2
    from research import combo_engine as ce
    cfg = pr.load_config()
    look = a.look
    ledger = trials.Ledger.at(ROOT)
    if any(x.get("look_id") == look for x in ledger.rows()):
        raise SystemExit(f"refused: look {look} is already in the trial ledger")
    U = ce.load_design_universe(look)
    if U.moves is None:
        raise SystemExit("market moves missing: run combo_engine.write_market_moves() first")
    run_id = f"{now:%Y%m%d-%H%M%S}_design_{look}"
    R = run(U, cfg, workers=a.workers, menu=look, log=log, null_out=a.null_out or RESULTS / f"{look}_nulls")
    R["rules"], R["triggers"] = rule_table(U, cfg), trigger_table(U)
    R["fade_days"], R["gate"] = fade_worst_days(U, cfg, R), gate(R)
    R["markets"] = sorted(U.combos["market"].unique())
    out = RESULTS / run_id
    out.mkdir(parents=True, exist_ok=True)
    R["nulls"].to_csv(out / "nulls.csv", index=False)
    for p in pr.PROCEDURES:
        R["procedures"][p]["stream"].to_csv(out / f"stream_{p}.csv", index=False)
        if len(R["procedures"][p]["trades"]):
            R["procedures"][p]["trades"].to_csv(out / f"trades_{p}.csv", index=False)
    R["triggers"].to_csv(out / "triggers.csv", index=False)
    slim = {k: v for k, v in R.items() if k not in ("real", "nulls", "procedures", "triggers")}
    slim["procedures"] = {p: {k: v for k, v in o.items() if k not in ("stream", "trades")}
                          for p, o in R["procedures"].items()}
    (out / "summary.json").write_text(json.dumps(slim, indent=2, default=str), encoding="utf-8")
    txt = report(R, U, run_id, cfg, look)
    (REPORT / f"design_look_{look}.md").write_text(txt, encoding="utf-8")
    log_looks(ledger, R, run_id, cfg, look)
    print(txt)
    print(f"files: {out}")
    if not a.no_export:
        from research.workbook_hook import refresh_workbook
        refresh_workbook()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
