"""Stage 1: do the menu-v1 setups shift forward returns at all?

ES and NQ by default (--markets for a market added later, e.g. zn; its prices
are in research units, so ticks are its tradable ticks), 2010-06-07..2015-12-31 only (the development seal covers 2016-2018).
For every setup (S1-S8), decision time D and horizon (+30, +60, +120 minutes:
open of the bar starting at D + h; and the 14:59 bar's close):
  r_t = (forward price - P0) / tick, gross ticks, P0 = open of the bar at D.
Eligible session at D: not excluded, not an early close, no run of missing RTH
minutes longer than 15, the decision bar and ALL four horizon bars present
(the four horizons use the same days). Warm-up sessions (state None) dropped.
  directional S1-S5: x_t = s_t (r_t - rbar), rbar = mean r over all eligible
    sessions at that D and horizon; E = mean x over state days; one-sample t.
  range-state S6-S8: E = mean |r| present - mean |r| absent; Welch t.
Pass: |E| >= cost_multiple x round trip (ES 6, NQ 8.8 ticks), |t| >= 2, and the
yearly E has the pooled sign in >= 4 of the years with data.
Null: permutations of the state labels across the test's sessions (same label
frequencies, seeded); share passing the full bar; flagged if > 5%.
S8 is a positive control: unless S8's E > 0 and t >= 2 at every horizon on both
markets, the run FAILS (exit 1; outputs written for diagnosis, no trials).

    python -m research.stage1_setups
    python -m research.stage1_setups --markets zn
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from components import data, features, setups
from research import backtester as bt
from research import precheck_eu_open as pe
from research import trials
from research.workbook_hook import refresh_workbook

CONFIG = bt.ROOT / "config" / "research.yaml"
MARKETS = ("es", "nq")
FAMILY = "stage1_setups"


def load_cfg(path: Path | None = None) -> dict:
    with open(path or CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)["stage1"]


def check_dates(start: str, end: str, cfg: dict) -> None:
    if pd.Timestamp(end) > pd.Timestamp(cfg["end"]):
        raise SystemExit(f"refused: Stage 1 ends at {cfg['end']} (got end {end})")
    if pd.Timestamp(start) < pd.Timestamp(cfg["start"]):
        raise SystemExit(f"refused: Stage 1 starts at {cfg['start']} (got start {start})")


def horizons(decision: int, cfg: dict) -> list:
    """[(label, minute or None for the 14:59 close)]."""
    return [(f"h{h}", decision + h) for h in cfg["horizons_min"]] + [("close", None)]


def forward(table: pd.DataFrame, minute: int | None) -> np.ndarray:
    col = "rth_close" if minute is None else f"open_{features.ct(minute)}"
    return table[col].to_numpy(float)


def eligible(table: pd.DataFrame, decision: int, cfg: dict) -> np.ndarray:
    ok = (~table["excluded"].to_numpy(bool) & ~table["early"].to_numpy(bool)
          & (table["max_rth_gap"].to_numpy(float) <= cfg["max_rth_gap_min"])
          & np.isfinite(forward(table, decision)))
    for _, mnt in horizons(decision, cfg):
        ok &= np.isfinite(forward(table, mnt))
    return ok


# ---------------------------------------------------------------- statistics

def directional_stats(lab: np.ndarray, r: np.ndarray, rbar: float, years: np.ndarray) -> dict:
    """lab: +1 / -1 / 0 per session; r: forward ticks."""
    m = lab != 0
    x = lab[m] * (r[m] - rbar)
    n = int(m.sum())
    E = float(x.mean()) if n else float("nan")
    sd = float(x.std(ddof=1)) if n > 1 else float("nan")
    t = E / (sd / np.sqrt(n)) if n > 1 and sd > 0 else float("nan")
    yearly = {}
    for y in np.unique(years):
        k = m & (years == y)
        yearly[int(y)] = {"n": int(k.sum()),
                          "E": float((lab[k] * (r[k] - rbar)).mean()) if k.any() else float("nan")}
    return {"n": n, "n_long": int((lab == 1).sum()), "n_short": int((lab == -1).sum()),
            "E": E, "t": t, "yearly": yearly}


def welch(a: np.ndarray, b: np.ndarray) -> tuple:
    if len(a) < 2 or len(b) < 2:
        return float("nan"), float("nan")
    E = float(a.mean() - b.mean())
    se = np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    return E, (E / se if se > 0 else float("nan"))


def range_stats(lab: np.ndarray, r: np.ndarray, years: np.ndarray) -> dict:
    """lab: True present / False absent."""
    a = np.abs(r)
    E, t = welch(a[lab], a[~lab])
    yearly = {}
    for y in np.unique(years):
        k = years == y
        p, q = a[k & lab], a[k & ~lab]
        yearly[int(y)] = {"n": int(k.sum()), "n_present": int(len(p)),
                          "E": float(p.mean() - q.mean()) if len(p) and len(q) else float("nan")}
    return {"n": int(len(lab)), "n_present": int(lab.sum()), "n_absent": int((~lab).sum()),
            "E": E, "t": t, "yearly": yearly}


def year_rule(E: float, yearly: dict) -> tuple:
    """(years whose E has the pooled sign, years with data)."""
    ys = [v["E"] for v in yearly.values() if np.isfinite(v["E"])]
    same = sum(1 for e in ys if np.isfinite(E) and np.sign(e) == np.sign(E) and e != 0)
    return same, len(ys)


def passes(E, t, same, bar_ticks, cfg) -> dict:
    pc = bool(np.isfinite(E) and abs(E) >= bar_ticks)
    pt = bool(np.isfinite(t) and abs(t) >= cfg["min_abs_t"])
    py = bool(same >= cfg["min_years_same_sign"])
    return {"pass_cost": pc, "pass_t": pt, "pass_years": py, "pass": pc and pt and py}


def null_share(directional: bool, lab: np.ndarray, r: np.ndarray, rbar: float,
               years: np.ndarray, bar_ticks: float, cfg: dict, seed: int) -> dict:
    """Share of label permutations passing the full bar (vectorised)."""
    P, n = int(cfg["permutations"]), len(lab)
    states = (lab != 0) if directional else lab.astype(bool)
    if n < 2 or states.sum() < 2 or (not directional and (~states).sum() < 2):
        nan = float("nan")                      # nothing to permute (e.g. warm-up only)
        return {"share": nan, "perms": P, "seed": seed, "E_p5": nan, "E_p95": nan}
    rng = np.random.default_rng(seed)
    idx = np.argsort(rng.random((P, n)), axis=1)
    L = lab[idx]
    uy = np.unique(years)
    if directional:
        L = L.astype(float)
        X = L * (r - rbar)[None, :]
        M = (L != 0).astype(float)
        cnt = M.sum(1)
        E = X.sum(1) / cnt
        var = ((X * X).sum(1) - cnt * E * E) / (cnt - 1)
        t = E / np.sqrt(var / cnt)
        Ey = np.stack([(X * (years == y)).sum(1) / np.where((M * (years == y)).sum(1) > 0,
                                                            (M * (years == y)).sum(1), np.nan)
                       for y in uy], axis=1)
    else:
        A = np.abs(r)[None, :]
        Lp = L.astype(float)
        La = 1.0 - Lp

        def mv(W, w):
            c = w.sum(1)
            mu = (W * w).sum(1) / c
            v = ((W * W * w).sum(1) - c * mu * mu) / (c - 1)
            return mu, v, c
        mp, vp, cp = mv(A, Lp)
        ma, va, ca = mv(A, La)
        E = mp - ma
        t = E / np.sqrt(vp / cp + va / ca)
        cols = []
        for y in uy:
            Y = (years == y)[None, :]
            cpy, cay = (Lp * Y).sum(1), (La * Y).sum(1)
            with np.errstate(invalid="ignore", divide="ignore"):
                e = (A * Lp * Y).sum(1) / cpy - (A * La * Y).sum(1) / cay
            cols.append(np.where((cpy > 0) & (cay > 0), e, np.nan))
        Ey = np.stack(cols, axis=1)
    with np.errstate(invalid="ignore"):
        same = ((np.sign(Ey) == np.sign(E)[:, None]) & np.isfinite(Ey) & (Ey != 0)).sum(1)
        ok = (np.abs(E) >= bar_ticks) & (np.abs(t) >= cfg["min_abs_t"]) & \
            (same >= cfg["min_years_same_sign"])
    return {"share": float(np.mean(ok)), "perms": P, "seed": seed,
            "E_p5": float(np.nanpercentile(E, 5)), "E_p95": float(np.nanpercentile(E, 95))}


# ---------------------------------------------------------------- scan

def scan_market(table: pd.DataFrame, market: str, cfg: dict, seed0: int = 0) -> dict:
    bar_ticks = cfg["cost_multiple"] * cfg["cost_rt_ticks"][market]
    years_all = table["session_date"].dt.year.to_numpy()
    st = {s.id: setups.states(table, s) for s in setups.SETUPS}
    tests, series, samples = [], {}, {}
    for si, s in enumerate(setups.SETUPS):
        D = s.decision_ct_minute
        elig = eligible(table, D, cfg)
        raw = st[s.id]
        has = np.array([x is not None for x in raw])
        sample = elig & has
        samples[s.id] = sample
        p0 = forward(table, D)
        for hi, (hlab, mnt) in enumerate(horizons(D, cfg)):
            r_all = (forward(table, mnt) - p0) / cfg["tick"]
            rbar = float(np.mean(r_all[elig]))
            r, yrs = r_all[sample], years_all[sample]
            if s.directional:
                lab = np.array([int(x) for x, k in zip(raw, sample) if k], dtype=int)
                res = directional_stats(lab, r, rbar, yrs)
                x = lab * (r - rbar)
            else:
                lab = np.array([bool(x) for x, k in zip(raw, sample) if k], dtype=bool)
                res = range_stats(lab, r, yrs)
                mabs = float(np.mean(np.abs(r_all[elig])))
                x = np.where(lab, np.abs(r) - mabs, 0.0)
            same, with_data = year_rule(res["E"], res["yearly"])
            flags = passes(res["E"], res["t"], same, bar_ticks, cfg)
            seed = int(cfg["permutation_seed"]) * 100003 + seed0 + si * 10 + hi
            nl = null_share(s.directional, lab, r, rbar, yrs, bar_ticks, cfg, seed)
            row = {"market": market, "setup": s.id, "name": s.name,
                   "kind": "directional" if s.directional else "range-state",
                   "decision_ct": f"{D // 60:02d}:{D % 60:02d}", "horizon": hlab,
                   "eligible": int(elig.sum()), "n": res["n"],
                   "n_long": res.get("n_long", ""), "n_short": res.get("n_short", ""),
                   "n_present": res.get("n_present", ""), "n_absent": res.get("n_absent", ""),
                   "rbar": rbar if s.directional else "", "E": res["E"], "t": res["t"],
                   "years_same_sign": same, "years_with_data": with_data, "bar_ticks": bar_ticks,
                   **flags, "null_share": nl["share"],
                   "null_flag": nl["share"] > cfg["null_flag_share"],
                   "null_E_p5": nl["E_p5"], "null_E_p95": nl["E_p95"], "null_seed": seed,
                   "yearly": res["yearly"]}
            tests.append(row)
            series[(s.id, hlab)] = pd.DataFrame(
                {"session_date": table["session_date"].to_numpy()[sample], "net_pnl": x})
    return {"tests": tests, "series": series, "states": st, "samples": samples}


def overlap(table: pd.DataFrame, res: dict) -> pd.DataFrame:
    """Share of setup i's active days (state +-1 / present, on its own sample)
    that are also active days of setup j."""
    act = {k: np.array([bool(x) if x is not None else False for x in v]) for k, v in res["states"].items()}
    rows = []
    for i in act:
        di = act[i] & res["samples"][i]
        for j in act:
            rows.append({"setup": i, "with": j, "days": int(di.sum()),
                         "share": float(act[j][di].mean()) if di.any() else float("nan")})
    return pd.DataFrame(rows)


def sessions_per_year(table: pd.DataFrame, res: dict) -> pd.DataFrame:
    yrs = table["session_date"].dt.year.to_numpy()
    rows = []
    for k, v in res["states"].items():
        act = np.array([bool(x) if x is not None else False for x in v]) & res["samples"][k]
        for y in np.unique(yrs):
            m = yrs == y
            rows.append({"setup": k, "year": int(y), "sample": int((res["samples"][k] & m).sum()),
                         "active": int((act & m).sum())})
    return pd.DataFrame(rows)


def control(tests: list) -> tuple:
    s8 = [t for t in tests if t["setup"].startswith("S8@")]
    markets = sorted({t["market"] for t in tests})
    ok = bool(s8) and all(np.isfinite(t["E"]) and t["E"] > 0 and np.isfinite(t["t"]) and t["t"] >= 2
                          for t in s8)
    worst = min(s8, key=lambda t: t["t"] if np.isfinite(t["t"]) else -np.inf) if s8 else None
    line = ("S8 control PASSED: E > 0 and t >= 2 at every horizon on "
            + ", ".join(sorted({t['market'].upper() for t in s8}))
            + (f" (weakest: {worst['market'].upper()} {worst['horizon']} E {worst['E']:+.2f} ticks, "
               f"t {worst['t']:.2f})" if worst else "")) if ok else (
        "CONTROL FAILED: S8 does not show E > 0 and t >= 2 at every horizon on "
        + ("both markets " if len(markets) == 2 else ", ".join(m.upper() for m in markets) + " ") +
        ""
        "- the test code is suspect; no result of this run may be used")
    return ok, line


def report(tests: list, ov: dict, spy: dict, ctrl_line: str, start: str, end: str, cfg: dict) -> str:
    markets = list(dict.fromkeys(t["market"] for t in tests))
    L = ["Stage 1 setup scan (menu v1): do setups shift forward returns? Gross ticks, not a strategy.",
         f"sessions {start}..{end} (2016-2018 sealed); horizons +"
         + ", +".join(str(h) for h in cfg["horizons_min"]) + " min and the 14:59 close",
         f"pass: |E| >= {cfg['cost_multiple']} x round trip ("
         + ", ".join(f"{m.upper()} {cfg['cost_multiple'] * cfg['cost_rt_ticks'][m]:g}" for m in markets)
         + f" ticks), |t| >= {cfg['min_abs_t']:g}, "
         f">= {cfg['min_years_same_sign']} years with the pooled sign; null: {cfg['permutations']} "
         f"label permutations, flag if > {cfg['null_flag_share']:.0%} pass", "", ctrl_line, ""]
    for m in markets:
        mt = [t for t in tests if t["market"] == m]
        if not mt:
            continue
        L.append(f"== {m.upper()} verdict table")
        L.append(f"{'setup':<7}{'D':>6}{'horizon':>8}{'n':>6}{'E':>9}{'t':>7}{'years':>7}{'null':>7}  result")
        for t in mt:
            L.append(f"{t['setup']:<7}{t['decision_ct']:>6}{t['horizon']:>8}{t['n']:>6}{t['E']:>+9.2f}"
                     f"{t['t']:>7.2f}{t['years_same_sign']:>4}/{t['years_with_data']:<2}{t['null_share']:>7.3f}  "
                     f"{'PASS' if t['pass'] else 'FAIL'}"
                     + ("  [cannot separate from chance]" if t["null_flag"] else ""))
        L.append("")
        o = ov[m].pivot(index="setup", columns="with", values="share")
        L.append(f"== {m.upper()} overlap (share of the row setup's active days that are active days of the column setup)")
        L.append(o.to_string(float_format=lambda x: f"{x:.2f}"))
        L.append("")
        p = spy[m].pivot(index="setup", columns="year", values="active")
        L.append(f"== {m.upper()} active sessions per year (state +-1 or present, eligible, after warm-up)")
        L.append(p.to_string())
        L.append("")
    n_pass = sum(t["pass"] for t in tests)
    n_dir = sum(t["pass"] for t in tests if t["kind"] == "directional")
    L.append(f"{len(tests)} tests; {n_pass} pass the full bar ({n_dir} directional). "
             "No strategy is built from Stage 1 alone.")
    return "\n".join(L)


def run(start: str | None = None, end: str | None = None, *, out_root: Path | None = None,
        ledger: trials.Ledger | None = None, journal: Path | None = pe.JOURNAL,
        loader=None, markets=MARKETS, cfg: dict | None = None) -> dict:
    cfg = cfg or load_cfg()
    start, end = start or cfg["start"], end or cfg["end"]
    check_dates(start, end, cfg)
    now = datetime.now(timezone.utc)
    run_id = f"{now:%Y%m%d-%H%M%S}_stage1"
    added = [m for m in markets if m not in MARKETS]
    if added:                                   # its own family of runs in the workbook
        if len(added) != len(markets):
            raise SystemExit("run ES/NQ and added markets separately")
        run_id += "_" + "_".join(added)
    tests, series, ov, spy = [], {}, {}, {}
    for m in markets:
        k = bt.markets().index(m)               # permutation seeds: es 0, nq 1000, zn 2000
        bars, sessions = data.load(m, start, end, loader=loader)
        table = features.build(bars, sessions)
        res = scan_market(table, m, cfg, seed0=k * 1000)
        tests += res["tests"]
        series.update({(m,) + key: v for key, v in res["series"].items()})
        ov[m], spy[m] = overlap(table, res), sessions_per_year(table, res)
    ok, line = control(tests)
    txt = report(tests, ov, spy, line, start, end, cfg)
    out = (out_root or bt.ROOT / "results" / "stage1") / run_id
    out.mkdir(parents=True, exist_ok=True)
    flat = [{k: v for k, v in t.items() if k != "yearly"} for t in tests]
    pd.DataFrame(flat).to_csv(out / "tests.csv", index=False)
    pd.DataFrame([{"market": t["market"], "setup": t["setup"], "horizon": t["horizon"], "year": y,
                   "E": v["E"], "n": v["n"]} for t in tests for y, v in t["yearly"].items()]
                 ).to_csv(out / "yearly.csv", index=False)
    pd.concat([d.assign(market=m) for m, d in ov.items()]).to_csv(out / "overlap.csv", index=False)
    pd.concat([d.assign(market=m) for m, d in spy.items()]).to_csv(out / "sessions_per_year.csv", index=False)
    pd.DataFrame([{k: t[k] for k in ("market", "setup", "horizon", "null_share", "null_flag",
                                     "null_E_p5", "null_E_p95", "null_seed")}
                  | {"perms": cfg["permutations"]} for t in tests]).to_csv(out / "null.csv", index=False)
    (out / "report.txt").write_text(txt, encoding="utf-8")
    if ok and journal is not None:
        commit, dirty = bt.git_state()
        commit = commit + ("-dirty" if dirty else "")
        pe.append_journal([{"run_id": run_id, "run_utc": now.isoformat(timespec="seconds"),
                            "family": FAMILY, "variation": f"{t['setup']}|{t['horizon']}",
                            "market": t["market"], "n": t["n"], "mean_gross_ticks": round(t["E"], 4),
                            "t": round(t["t"], 4), "positive_years": t["years_same_sign"],
                            "verdict": "PASS" if t["pass"] else "FAIL", "code_commit": commit}
                           for t in tests], journal)
        L = ledger or trials.Ledger.at(bt.ROOT)
        for t in tests:
            variant = f"{t['setup']}|{t['horizon']}|{t['market']}"
            L.record(trial_id=f"{run_id}_{variant}", script="research/stage1_setups.py",
                     family=FAMILY, variant=variant,
                     params={"setup": t["setup"], "horizon": t["horizon"], "decision_ct": t["decision_ct"]},
                     market=t["market"], daily=series[(t["market"], t["setup"], t["horizon"])],
                     n_trades=t["n"], net=None, code_commit=commit,
                     **({"menu_version": "v2", "partition": "design"} if added else {}))
    return {"run_id": run_id, "out": out, "tests": tests, "control_ok": ok, "control": line,
            "report": txt}


def main(argv=None) -> int:
    cfg = load_cfg()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--start", default=cfg["start"])
    ap.add_argument("--end", default=cfg["end"])
    ap.add_argument("--markets", nargs="+", default=list(MARKETS), choices=list(cfg["cost_rt_ticks"]))
    ap.add_argument("--no-export", action="store_true",
                    help="do not refresh journal/strategy_results.xlsx")
    a = ap.parse_args(argv)
    check_dates(a.start, a.end, cfg)
    r = run(a.start, a.end, cfg=cfg, markets=tuple(a.markets))
    print(r["report"])
    print(f"files: {r['out']}")
    if not a.no_export:
        refresh_workbook()
    return 0 if r["control_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
