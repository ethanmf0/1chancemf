"""vm_idx pre-check: a gross/net event study, NOT a strategy or backtest.

Idea C1 (Moreira and Muir, JF 2017, volatility-managed portfolios): scale
long index exposure down when recent volatility is high. Their evidence is
monthly US stock factors; this tests session-long ES/NQ holds on our
development data before any strategy is built.

Per CME session D (17:00 CT on the previous trading day to the cutoff;
Sunday evening belongs to Monday):
  entry   open of the first bar at or after 17:00 CT and before 17:05 CT
  exit    close of the last bar that opens before the cutoff (14:59 on a
          normal day). Cutoffs come from backtester.prepare: 15:00 CT, or
          the early close minus the 5-minute buffer.
  skip    no entry or exit bar, or a run of more than 15 missing minutes
          between the entry and exit bars (quiet minutes have no bar).
          Roll sessions are NOT skipped: adj_offset is constant inside a
          session (asserted), so raw = adjusted.
  RV_k    sum of squared log returns of consecutive bar closes, first bar of
          the session to the exit bar
  sigma_D sqrt(mean RV over the last 21 valid sessions before D)
  HIGH_D  sigma_D > median sigma of the previous 252 non-excluded sessions
          that have a sigma (strict)
Common sample: valid sessions with HIGH_D defined. Variants per cap C:
  V0 = C; V1 = min(C, max(0, floor(k / sigma + 0.5))); V2 = V1, 0 if HIGH.
  k = 1 / mean(1 / sigma) over the common sample (mean k / sigma = 1).
P&L at the day's raw prices, ES sized in MES, NQ in MNQ. Costs per held
session: exposure x (2 x slip ticks x tick value + 2 x fee per side), from
config/contracts.yaml (base 1 tick/side, stress 2).

Development dates only (2010-06-07..2018-12-31); later dates are refused
before any file is read; the loader is the backtester's load_market, which
never opens *_holdout files.

    python -m research.precheck_vm_idx
"""
from __future__ import annotations

import argparse
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from research import backtester as bt
from research import seal
from research import topstep_sim as ts
from research.precheck_eu_open import append_journal
from research.workbook_hook import refresh_workbook

DEV_START, DEV_END = "2010-06-07", "2018-12-31"
ENTRY_MIN, SLACK = 17 * 60, 5
MAX_GAP = 15
RV_SESSIONS, MED_SESSIONS = 21, 252
CAPS = (1, 2, 4)
VARIANTS = ("V0", "V1", "V2")
SLIP = {"base": 1, "stress": 2}          # ticks per side
YEARS = list(range(2010, 2019))
CONTRACT = {"es": "MES", "nq": "MNQ"}
SHARPE_STEP = 0.1
# Topstep settings: the validation exam's (config/validation.yaml defaults)
TS_TIMEOUT, TS_HORIZON, TS_DLL = 60, 120, False
BOOT_PATHS, BOOT_BLOCK, BOOT_SEED = 1000, 5, 1
JOURNAL = bt.ROOT / "journal" / "precheck_runs.csv"


# ------------------------------------------------------------ guards and data

def check_dates(start: str, end: str) -> None:
    seal.check_range(start, end)                # the development seal (config/research.yaml)
    if pd.Timestamp(end) > pd.Timestamp(DEV_END):
        raise SystemExit(f"refused: end {end} is after {DEV_END} (development only)")
    if pd.Timestamp(start) < pd.Timestamp(DEV_START):
        raise SystemExit(f"refused: start {start} is before {DEV_START}")


def load(market: str, start: str, end: str):
    check_dates(start, end)
    return bt.load_market(market, start, end)


# ------------------------------------------------------------ per session

def session_table(bars: pd.DataFrame, sessions: pd.DataFrame | None,
                  cfg: bt.EngineConfig | None = None) -> pd.DataFrame:
    """One row per session date: status, entry/exit/low prices and times, RV."""
    cfg = cfg or bt.default_engine_config()
    bars = bars.sort_values("ts_utc").reset_index(drop=True)
    excl_dates = sorted(pd.Timestamp(d) for d in
                        bars.loc[bars["excluded"], "session_date"].unique())
    rows = [{"session_date": d, "status": "excluded"} for d in excl_dates]
    p = bt.prepare(bars, sessions, cfg)
    op, hi, lo, cl = (p.arrays[k] for k in ("open", "high", "low", "close"))
    for a, e, d, cut in zip(p.starts, p.ends, p.dates, p.cutoffs):
        d = pd.Timestamp(d)
        r = {"session_date": d, "status": "valid", "entry": np.nan, "exit": np.nan,
             "low": np.nan, "entry_ct": np.nan, "exit_ct": np.nan,
             "max_gap": np.nan, "rv": np.nan,
             "cutoff_ct": bt.cutoff_ct_minutes([cut])[0]}
        if np.unique(p.offset[a:e]).size > 1:
            raise ValueError(f"{d.date()}: adj_offset changes inside the session")
        c, tm = p.ct_min[a:e], p.ts_min[a:e]
        en = np.flatnonzero((c >= ENTRY_MIN) & (c < ENTRY_MIN + SLACK))
        before = np.flatnonzero(tm < cut)
        if len(en) == 0:
            r["status"] = "missing_entry"
        elif len(before) == 0 or before[-1] <= en[0]:
            r["status"] = "missing_exit"
        else:
            i, j = en[0], before[-1]
            gap = int(np.max(np.diff(tm[i:j + 1])) - 1)
            lr = np.diff(np.log(cl[a:a + j + 1]))
            r.update(entry=op[a + i], exit=cl[a + j], low=float(lo[a + i:a + j + 1].min()),
                     entry_ct=int(c[i]), exit_ct=int(c[j]), max_gap=gap,
                     rv=float(np.sum(lr * lr)))
            if gap > MAX_GAP:
                r["status"] = "gap"
        rows.append(r)
    t = pd.DataFrame(rows).sort_values("session_date").reset_index(drop=True)
    return t


def add_vol(t: pd.DataFrame, n_rv: int = RV_SESSIONS,
            n_med: int = MED_SESSIONS) -> pd.DataFrame:
    """sigma_D from the previous n_rv valid sessions; HIGH_D against the
    median of the previous n_med sigma values; common-sample flag."""
    t = t.copy()
    valid = (t["status"] == "valid").to_numpy()
    vp = np.flatnonzero(valid)
    rv = t["rv"].to_numpy(float)
    cs = np.r_[0.0, np.cumsum(rv[vp])]
    cnt = np.searchsorted(vp, np.arange(len(t)), side="left")   # valid sessions before i
    sig = np.full(len(t), np.nan)
    ok = cnt >= n_rv
    sig[ok] = np.sqrt((cs[cnt[ok]] - cs[cnt[ok] - n_rv]) / n_rv)
    sig[(t["status"] == "excluded").to_numpy()] = np.nan
    t["sigma"] = sig
    has = t["sigma"].notna()
    med = t.loc[has, "sigma"].shift(1).rolling(n_med, min_periods=n_med).median()
    t["sigma_median"] = np.nan
    t.loc[has, "sigma_median"] = med
    t["high"] = np.where(t["sigma_median"].notna(),
                         (t["sigma"] > t["sigma_median"]).astype(float), np.nan)
    t["common"] = valid & t["high"].notna().to_numpy()
    return t


# ------------------------------------------------------------ sizing and P&L

def round_half_up(x):
    return np.floor(np.asarray(x, float) + 0.5)


def calibrate_k(sigma) -> float:
    s = np.asarray(sigma, float)
    return float(1.0 / np.mean(1.0 / s))


def exposure(variant: str, cap: int, sigma, high, k: float) -> np.ndarray:
    s = np.asarray(sigma, float)
    if variant == "V0":
        return np.full(len(s), float(cap))
    x = np.minimum(cap, np.maximum(0.0, round_half_up(k / s)))
    if variant == "V2":
        x = np.where(np.asarray(high, float) == 1, 0.0, x)
    return x


def cost_per_contract(contract: str, slip_ticks: int) -> float:
    s = bt.load_contract(contract)
    return 2 * slip_ticks * s.tick_value + 2 * s.fee_per_side


def pnl(c: pd.DataFrame, expo, contract: str, slip_ticks: int) -> dict:
    """Daily gross, cost, net and min-intraday $ at the given exposures."""
    s = bt.load_contract(contract)
    x = np.asarray(expo, float)
    gross = (c["exit"].to_numpy(float) - c["entry"].to_numpy(float)) * s.point_value * x
    cost = x * cost_per_contract(contract, slip_ticks)
    low = (c["low"].to_numpy(float) - c["entry"].to_numpy(float)) * s.point_value * x
    return {"gross": gross, "cost": cost, "net": gross - cost, "mn": low - cost,
            "notional": x * c["entry"].to_numpy(float) * s.point_value}


# ------------------------------------------------------------ stats

def sharpe(net) -> float:
    n = np.asarray(net, float)
    sd = float(n.std(ddof=1)) if len(n) > 1 else float("nan")
    return float(n.mean() / sd * math.sqrt(252)) if sd > 0 else float("nan")


def year_rule(yearly: dict) -> tuple:
    """(passes, net without best year, best year net, positive years' net)."""
    v = {y: x for y, x in yearly.items() if not math.isnan(x)}
    if not v:
        return False, float("nan"), float("nan"), float("nan")
    best = max(v.values())
    wo = sum(v.values()) - best
    pos = sum(x for x in v.values() if x > 0)
    return bool(wo > 0 and pos > 0 and best <= 0.5 * pos), wo, best, pos


def cost_drag(years, cost, notional, held) -> dict:
    """% per year: annual cost $ / average notional of held sessions."""
    out = {}
    yrs = np.asarray(years)
    for y in YEARS:
        m = (yrs == y) & held
        out[y] = (float(100.0 * cost[m].sum() / notional[m].mean())
                  if m.any() and notional[m].mean() > 0 else float("nan"))
    return out


def topstep_series(dates, net, mn, expo) -> ts.Series:
    d = pd.to_datetime(pd.Series(dates)).to_numpy().astype("datetime64[D]")
    return ts.Series([float(v) for v in net], [float(v) for v in mn],
                     [int(v > 0) for v in expo], d.astype(np.int64).tolist())


def topstep(s: ts.Series, rules: ts.Rules, idx: np.ndarray) -> dict:
    roll = ts.run_rolling(s, 1, rules, TS_DLL, TS_TIMEOUT, TS_HORIZON)
    net, mn, trd = (np.asarray(x) for x in (s.net, s.mn, s.trd))
    paths = [ts.Series(net[r].tolist(), mn[r].tolist(), trd[r].tolist(), None)
             for r in idx]
    boot = ts.run_bootstrap(paths, 1, rules, TS_DLL, TS_TIMEOUT, TS_HORIZON)
    return {"roll_exp_net": roll["exp_net"], "roll_pass_pct": roll["pass_pct"],
            "roll_starts": roll["starts_used"],
            "boot_exp_net": boot["exp_net"], "boot_pass_pct": boot["pass_pct"]}


def cell_stats(c: pd.DataFrame, expo, contract: str, slip: int) -> dict:
    p = pnl(c, expo, contract, slip)
    held = np.asarray(expo) > 0
    net = p["net"]
    yrs = c["session_date"].dt.year.to_numpy()
    yearly = {y: (float(net[yrs == y].sum()) if (yrs == y).any() else float("nan"))
              for y in YEARS}
    yr = year_rule(yearly)
    n = len(net)
    sd = float(net.std(ddof=1)) if n > 1 else float("nan")
    return {"held": int(held.sum()), "sharpe": sharpe(net), "mean": float(net.mean()),
            "sd": sd, "t": float(net.mean() / sd * math.sqrt(n)) if sd > 0 else float("nan"),
            "mean_gross": float(p["gross"].mean()), "total": float(net.sum()),
            "yearly": yearly, "year_rule": yr[0], "net_wo_best": yr[1],
            "best_year": yr[2], "pos_years_net": yr[3],
            "positive_years": int(sum(1 for v in yearly.values() if v > 0)),
            "drag": cost_drag(yrs, p["cost"], p["notional"], held), "_p": p}


# ------------------------------------------------------------ verdict

def verdict(cells: dict) -> tuple:
    """cells: {(market, variant, cap): base stats incl. roll_exp_net}.
    Returns (PASS|KILL|INCONCLUSIVE, why)."""
    markets = sorted({m for m, _, _ in cells})
    step = SHARPE_STEP
    for m in markets:
        for c in CAPS:
            v0, v1, v2 = (cells.get((m, v, c)) for v in VARIANTS)
            if not (v0 and v1 and v2):
                continue
            if (v1["sharpe"] >= v0["sharpe"] + step and v2["sharpe"] >= v1["sharpe"] + step
                    and v2["roll_exp_net"] > v0["roll_exp_net"] and v2["roll_exp_net"] > 0
                    and v2["year_rule"]):
                return "PASS", (f"{m.upper()} cap {c}: Sharpe V0 {v0['sharpe']:.2f}, "
                                f"V1 {v1['sharpe']:.2f}, V2 {v2['sharpe']:.2f}; V2 exp net "
                                f"${v2['roll_exp_net']:+.0f} > V0 ${v0['roll_exp_net']:+.0f} "
                                "and > 0; V2 year rule passes")
    keys = [(m, c) for m in markets for c in CAPS if all((m, v, c) in cells for v in VARIANTS)]
    if not keys:
        return "INCONCLUSIVE", "no complete cells"

    def no_steps(m, c):
        v0, v1, v2 = (cells[(m, v, c)] for v in VARIANTS)
        return not (v1["sharpe"] >= v0["sharpe"] + step) or \
            not (v2["sharpe"] >= v1["sharpe"] + step)
    a = all(no_steps(m, c) for m, c in keys)
    b = all(not (cells[(m, "V2", c)]["roll_exp_net"] > 0) for m, c in keys)
    if a or b:
        why = []
        if a:
            why.append("at every cap on both markets V1 < V0 + 0.1 or V2 < V1 + 0.1 Sharpe")
        if b:
            why.append("V2 expected net per attempt <= 0 at every cap on both markets")
        return "KILL", "; ".join(why)
    return "INCONCLUSIVE", "neither the pass bar nor a kill condition is met"


def verdict_table(cells: dict) -> list:
    L = []
    for (m, v, c), s in sorted(cells.items()):
        L.append(f"  {m.upper()} {v} C{c}: Sharpe {s['sharpe']:.3f}, exp net/attempt "
                 f"${s['roll_exp_net']:+.0f}, year rule {'pass' if s['year_rule'] else 'fail'}")
    return L


# ------------------------------------------------------------ run

def counters(t: pd.DataFrame) -> dict:
    s = t["status"].value_counts()
    v = t[t.status == "valid"]
    return {"total": len(t), "excluded": int(s.get("excluded", 0)),
            "missing_entry": int(s.get("missing_entry", 0)),
            "missing_exit": int(s.get("missing_exit", 0)),
            "gap_over_15": int(s.get("gap", 0)), "valid": len(v),
            "common": int(t["common"].sum()),
            "later_entry_bar": int((v.entry_ct != ENTRY_MIN).sum()),
            "early_close_exit": int((v.cutoff_ct != 15 * 60).sum())}


def analyse(t: pd.DataFrame, market: str, rules: ts.Rules | None,
            idx_cache: dict | None = None) -> dict:
    """All cells for one market. rules None: skip the Topstep simulator."""
    c = t[t["common"]].reset_index(drop=True)
    contract = CONTRACT[market]
    k = calibrate_k(c["sigma"])
    out = {"k": k, "start": c["session_date"].iloc[0], "end": c["session_date"].iloc[-1],
           "n": len(c), "cells": {}, "sessions": c[["session_date", "entry", "exit", "low",
                                                    "sigma", "sigma_median", "high"]].copy()}
    out["sessions"]["k_over_sigma"] = k / c["sigma"]
    yrs = c["session_date"].dt.year
    out["price"] = c.groupby(yrs)["entry"].mean().to_dict()
    idx = None
    if rules is not None:
        key = len(c)
        if idx_cache is not None and key in idx_cache:
            idx = idx_cache[key]
        else:
            idx = ts.make_paths(len(c), BOOT_PATHS, TS_TIMEOUT + TS_HORIZON,
                                BOOT_BLOCK, BOOT_SEED)
            if idx_cache is not None:
                idx_cache[key] = idx
    for v in VARIANTS:
        for cap in CAPS:
            x = exposure(v, cap, c["sigma"], c["high"], k)
            tag = f"{v}_C{cap}"
            out["sessions"][f"{tag}_expo"] = x
            for cost, slip in SLIP.items():
                s = cell_stats(c, x, contract, slip)
                p = s.pop("_p")
                out["sessions"][f"{tag}_gross"] = p["gross"]
                out["sessions"][f"{tag}_net_{cost}"] = p["net"]
                if rules is not None:
                    s.update(topstep(topstep_series(c["session_date"], p["net"], p["mn"], x),
                                     rules, idx))
                out["cells"][(market, v, cap, cost)] = s
    return out


def report(res: dict, cnt: dict, vd: tuple) -> str:
    L = ["vm_idx pre-check (gross/net event study, not a strategy)",
         f"development sessions {DEV_START}..{DEV_END}; long 17:00 CT -> cutoff "
         "(15:00 CT or early close - 5 min); ES in MES, NQ in MNQ",
         f"Topstep: rolling starts (verdict) and block bootstrap {BOOT_PATHS} paths, block "
         f"{BOOT_BLOCK}, seed {BOOT_SEED}; timeout {TS_TIMEOUT}, horizon {TS_HORIZON}, DLL off", ""]
    for m, r in res.items():
        L.append(f"[{m.upper()}] common sample {r['start'].date()}..{r['end'].date()} "
                 f"({r['n']} sessions), k = {r['k']:.6f}")
        L.append("   avg price by year: " + ", ".join(
            f"{y} {p:,.0f}" for y, p in r["price"].items()))
        for (mm, v, cap, cost), s in r["cells"].items():
            tsx = (f" | roll ${s['roll_exp_net']:+.0f} pass {s['roll_pass_pct']:.1f}%"
                   f" | boot ${s['boot_exp_net']:+.0f} pass {s['boot_pass_pct']:.1f}%"
                   if "roll_exp_net" in s else "")
            L.append(f"   {v} C{cap} {cost:<6} held {s['held']:>4} Sharpe {s['sharpe']:+.3f} "
                     f"mean ${s['mean']:+.2f} sd ${s['sd']:.2f} total ${s['total']:+,.0f} "
                     f"yr-rule {'pass' if s['year_rule'] else 'fail'}{tsx}")
        L.append("")
    for m, c in cnt.items():
        L.append(f"[sessions {m.upper()}] " + ", ".join(f"{k} {v}" for k, v in c.items()))
    L += ["", f"VERDICT: {vd[0]} ({vd[1]})", "base-cost numbers used:"]
    base = {(m, v, c): s for r in res.values() for (m, v, c, cost), s in r["cells"].items()
            if cost == "base"}
    L += verdict_table(base)
    L += ["limits: long-only (much of any result is beta; V0 separates timing from beta); "
          "daily round trip cost is large in 2010-2014; evidence is monthly stock factors; "
          "k is calibrated on the whole dev sample (a scale constant only)."]
    return "\n".join(L)


def record_trials(ledger, run_id: str, sessions: pd.DataFrame, base: dict, commit: str) -> None:
    """One trial per (market, variant, cap) at base costs, with its daily net
    over the common sample (sessions.csv columns <V>_C<cap>_net_base)."""
    for (m, v, c), s in base.items():
        rows = sessions[sessions["market"] == m]
        daily = pd.DataFrame({"session_date": pd.to_datetime(rows["session_date"]).to_numpy(),
                              "net_pnl": rows[f"{v}_C{c}_net_base"].astype(float).to_numpy()})
        ledger.record(trial_id=f"{run_id}_{v}_C{c}_{m}", script="research/precheck_vm_idx.py",
                      family="vm_idx", variant=f"{v}_C{c}", params={"variant": v, "cap": int(c)},
                      market=m, daily=daily, n_trades=s["held"], code_commit=commit)


def run(start: str = DEV_START, end: str | None = None, journal: Path | None = JOURNAL,
        out_root: Path | None = None, ledger=None) -> dict:
    """ledger: trials.Ledger; None -> the repo ledger when `journal` is set."""
    end = end or seal.default_end(DEV_END)
    check_dates(start, end)
    now = datetime.now(timezone.utc)
    run_id = f"{now:%Y%m%d-%H%M%S}_vm_idx"
    rules = ts.load_rules()
    res, cnt, sess = {}, {}, []
    for m in ("es", "nq"):
        bars, sessions = load(m, start, end)
        t = add_vol(session_table(bars, sessions))
        cnt[m] = counters(t)
        r = analyse(t, m, rules)
        res[m] = r
        s = r["sessions"].copy()
        s.insert(0, "market", m)
        sess.append(s)
    base = {(m, v, c): s for r in res.values() for (m, v, c, cost), s in r["cells"].items()
            if cost == "base"}
    vd = verdict(base)
    txt = report(res, cnt, vd)
    out = (out_root or bt.ROOT / "results" / "precheck" / "vm_idx") / run_id
    out.mkdir(parents=True, exist_ok=True)
    flat = [{"market": m, "variant": v, "cap": c, "cost": cost, "k": res[m]["k"],
             "sample_start": res[m]["start"].date(),
             **{kk: vv for kk, vv in s.items() if kk not in ("yearly", "drag")}}
            for r in res.values() for (m, v, c, cost), s in r["cells"].items()]
    pd.DataFrame(flat).to_csv(out / "summary.csv", index=False)
    pd.DataFrame([{"market": m, "variant": v, "cap": c, "cost": cost, "year": y,
                   "net": s["yearly"][y], "cost_drag_pct": s["drag"][y],
                   "avg_price": res[m]["price"].get(y, float("nan"))}
                  for r in res.values() for (m, v, c, cost), s in r["cells"].items()
                  for y in YEARS]).to_csv(out / "yearly.csv", index=False)
    pd.concat(sess).to_csv(out / "sessions.csv", index=False)
    ts_cols = ["roll_exp_net", "roll_pass_pct", "roll_starts", "boot_exp_net", "boot_pass_pct"]
    pd.DataFrame([{"market": m, "variant": v, "cap": c, "cost": cost,
                   **{kk: s[kk] for kk in ts_cols}}
                  for r in res.values() for (m, v, c, cost), s in r["cells"].items()]
                 ).to_csv(out / "topstep.csv", index=False)
    (out / "report.txt").write_text(txt, encoding="utf-8")
    if journal is not None:
        commit, dirty = bt.git_state()
        append_journal([{"run_id": run_id, "run_utc": now.isoformat(timespec="seconds"),
                         "family": "vm_idx", "variation": f"{v}_C{c}", "market": m,
                         "n": s["held"],
                         "mean_gross_ticks": round(s["mean_gross"] / bt.load_contract(
                             CONTRACT[m]).tick_value, 4),
                         "t": round(s["t"], 4), "positive_years": s["positive_years"],
                         "verdict": vd[0],
                         "code_commit": commit + ("-dirty" if dirty else "")}
                        for (m, v, c), s in base.items()], journal)
        from research import trials
        record_trials(ledger or trials.Ledger.at(bt.ROOT), run_id, pd.concat(sess), base,
                      commit + ("-dirty" if dirty else ""))
    return {"run_id": run_id, "out": out, "res": res, "counters": cnt,
            "verdict": vd, "report": txt}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--start", default=DEV_START)
    ap.add_argument("--end", default=seal.default_end(DEV_END))
    ap.add_argument("--no-export", action="store_true",
                    help="do not refresh journal/strategy_results.xlsx")
    a = ap.parse_args(argv)
    check_dates(a.start, a.end)
    r = run(a.start, a.end)
    print(r["report"])
    print(f"files: {r['out']}")
    if not a.no_export:
        refresh_workbook()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
