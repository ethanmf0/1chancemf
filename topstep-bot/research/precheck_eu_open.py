"""eu_open pre-check: a gross event study, NOT a strategy or backtest.

Idea Q (Muravyev and Bondarenko, JFQA 2022): the hours around the European
open earn the whole average market return, more so after a volatile Asian
session. This measures whether a gross effect exists in our development data
before any strategy or grid is built.

Per Globex session D (17:00 CT on the previous trading day to 16:00 CT on D;
Sunday evening belongs to Monday):
  entry  open of the first bar at or after 22:30 CT and before 22:35, on the
         calendar day before D (Sunday for Monday)
  exit   open of the first bar at or after 02:30 CT and before 02:35, on D
  skip   no such entry or exit bar, or a run of more than 15 missing minutes
         between the entry and exit bars (quiet minutes have no bar, so a
         short run is normal)
  gross  (exit - entry) / 0.25 ticks, long only
  V_D    sqrt(sum of squared log returns of consecutive bar closes, bars
         17:00..22:29 CT of the evening before D); needs at least 2 bars
  Q1     every valid session
  Q2     valid sessions with V_D > median of V over the previous 60 sessions
         that have a V value (strictly greater; V_D itself excluded; fewer
         than 60: no trade). Our version of the paper's claim, not its exact
         definition.
Prices: inside one session the point-in-time adjusted price equals the raw
price (adj_offset is constant within a session; checked), and the whole
window is inside one session, so raw open/close are used.

Development dates only (2010-06-07..2018-12-31); later dates are refused
before any file is read; the loader is the backtester's load_market, which
never opens *_holdout files.

    python -m research.precheck_eu_open
"""
from __future__ import annotations

import argparse
import csv
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from research import backtester as bt
from research import seal
from research.workbook_hook import refresh_workbook

DEV_START, DEV_END = "2010-06-07", "2018-12-31"
TICK = 0.25
ENTRY_MIN, EXIT_MIN, SLACK = 22 * 60 + 30, 2 * 60 + 30, 5     # 22:30, 02:30, 5 min
V_FIRST, V_LAST = 17 * 60, 22 * 60 + 29                      # 17:00..22:29
MAX_GAP = 15
LOOKBACK = 60
SLIP_RT = (2, 4)                 # round-trip slippage ticks: comparison, reference
REF_SLIP_RT = 4
YEARS = list(range(2010, 2019))
CONTRACT = {"es": "MES", "nq": "MNQ"}
PASS_MEAN = {"es": 10.0, "nq": 13.0}     # >= 2 x (4 ticks slippage + fee), rounded up
PASS_T, PASS_YEARS = 2.0, 6
KILL_MEAN, KILL_T = 4.0, 1.0
JOURNAL = bt.ROOT / "journal" / "precheck_runs.csv"
JOURNAL_FIELDS = ["run_id", "run_utc", "family", "variation", "market", "n",
                  "mean_gross_ticks", "t", "positive_years", "verdict", "code_commit"]


# ------------------------------------------------------------ guards and data

def check_dates(start: str, end: str) -> None:
    seal.check_range(start, end)                # the development seal (config/research.yaml)
    if pd.Timestamp(end) > pd.Timestamp(DEV_END):
        raise SystemExit(f"refused: end {end} is after {DEV_END} (development only)")
    if pd.Timestamp(start) < pd.Timestamp(DEV_START):
        raise SystemExit(f"refused: start {start} is before {DEV_START}")


def load(market: str, start: str, end: str) -> pd.DataFrame:
    check_dates(start, end)
    bars, _ = bt.load_market(market, start, end)
    return bars


# ------------------------------------------------------------ per session

def session_table(bars: pd.DataFrame) -> pd.DataFrame:
    """One row per session date: status, entry/exit prices and times, V_D."""
    b = bars.sort_values("ts_utc")
    ct = (b["ts_chicago"].dt.hour * 60 + b["ts_chicago"].dt.minute).to_numpy()
    cal = b["ts_chicago"].dt.tz_localize(None).dt.normalize().to_numpy()
    tmin = ((b["ts_utc"] - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(minutes=1)).to_numpy()
    sd = b["session_date"].to_numpy()
    op, cl = b["open"].to_numpy(float), b["close"].to_numpy(float)
    excl = b["excluded"].to_numpy(bool)
    off = b["adj_offset"].to_numpy(float) if "adj_offset" in b else np.zeros(len(b))
    rows = []
    bounds = np.flatnonzero(np.r_[True, sd[1:] != sd[:-1], True])
    for a, e in zip(bounds[:-1], bounds[1:]):
        d = pd.Timestamp(sd[a])
        r = {"session_date": d, "status": "valid", "entry": np.nan, "exit": np.nan,
             "entry_ct": np.nan, "exit_ct": np.nan, "max_gap": np.nan, "v": np.nan}
        if excl[a:e].any():
            r["status"] = "excluded"
            rows.append(r)
            continue
        if np.unique(off[a:e]).size > 1:
            raise ValueError(f"{d.date()}: adj_offset changes inside the session")
        c, k = ct[a:e], cal[a:e]
        eve = k < np.datetime64(d)                  # the evening before D
        day = k == np.datetime64(d)
        vm = eve & (c >= V_FIRST) & (c <= V_LAST)
        if vm.sum() >= 2:
            lr = np.diff(np.log(cl[a:e][vm]))
            r["v"] = float(math.sqrt(float(np.sum(lr * lr))))
        en = np.flatnonzero(eve & (c >= ENTRY_MIN) & (c < ENTRY_MIN + SLACK))
        ex = np.flatnonzero(day & (c >= EXIT_MIN) & (c < EXIT_MIN + SLACK))
        if len(en) == 0:
            r["status"] = "missing_entry"
        elif len(ex) == 0:
            r["status"] = "missing_exit"
        else:
            i, j = a + en[0], a + ex[0]
            gap = int(np.max(np.diff(tmin[i:j + 1])) - 1) if j > i else 0
            r.update(entry=op[i], exit=op[j], entry_ct=int(ct[i]), exit_ct=int(ct[j]),
                     max_gap=gap)
            if gap > MAX_GAP:
                r["status"] = "gap"
        rows.append(r)
    t = pd.DataFrame(rows)
    t["gross"] = (t["exit"] - t["entry"]) / TICK
    return t


def add_q2(t: pd.DataFrame, lookback: int = LOOKBACK) -> pd.DataFrame:
    """Median of the previous `lookback` V values (sessions with a V value,
    whatever their status; V_D itself excluded) and the Q2 flag."""
    t = t.copy()
    has_v = t["v"].notna() & (t["status"] != "excluded")
    vv = t.loc[has_v, "v"]
    med = vv.shift(1).rolling(lookback, min_periods=lookback).median()
    t["v_median"] = np.nan
    t.loc[has_v, "v_median"] = med
    valid = t["status"] == "valid"
    t["q2_state"] = ""
    t.loc[valid & t["v"].isna(), "q2_state"] = "no_v"
    t.loc[valid & t["v"].notna() & t["v_median"].isna(), "q2_state"] = "no_history"
    ok = valid & t["v"].notna() & t["v_median"].notna()
    t.loc[ok & (t["v"] > t["v_median"]), "q2_state"] = "traded"
    t.loc[ok & ~(t["v"] > t["v_median"]), "q2_state"] = "filter_off"
    t["q1"] = valid
    t["q2"] = t["q2_state"] == "traded"
    return t


# ------------------------------------------------------------ costs and stats

def fee_ticks(contract: str) -> float:
    s = bt.load_contract(contract)
    return 2 * s.fee_per_side / (s.tick_size * s.point_value)


def tick_value(contract: str) -> float:
    return bt.load_contract(contract).tick_value


def stats(sel: pd.DataFrame, contract: str) -> dict:
    g = sel["gross"].astype(float)
    n = len(g)
    sd = float(g.std(ddof=1)) if n > 1 else float("nan")
    mean = float(g.mean()) if n else float("nan")
    t = mean / (sd / math.sqrt(n)) if n > 1 and sd > 0 else float("nan")
    yr = sel.groupby(sel["session_date"].dt.year)["gross"].mean()
    yearly = {y: (float(yr[y]) if y in yr.index else float("nan")) for y in YEARS}
    fee = fee_ticks(contract)
    out = {"n": n, "mean": mean, "median": float(g.median()) if n else float("nan"),
           "sd": sd, "t": t, "hit": float((g > 0).mean()) if n else float("nan"),
           "positive_years": int(sum(1 for v in yearly.values() if v > 0)),
           "fee_ticks": fee, "usd_per_micro": mean * tick_value(contract)}
    for s in SLIP_RT:
        out[f"net_{s}"] = mean - s - fee
    out["yearly"] = yearly
    return out


def verdict(cells: dict) -> tuple:
    """cells: {(rule, market): stats}. Returns (PASS|KILL|INCONCLUSIVE, why)."""
    for m in PASS_MEAN:
        c = cells.get(("Q2", m))
        if c and c["n"] and c["mean"] >= PASS_MEAN[m] and c["t"] >= PASS_T \
                and c["positive_years"] >= PASS_YEARS:
            return "PASS", (f"Q2 {m}: mean {c['mean']:.2f} >= {PASS_MEAN[m]:.0f}, "
                            f"t {c['t']:.2f} >= {PASS_T:.0f}, "
                            f"{c['positive_years']} positive years >= {PASS_YEARS}")
    small = all(not (c["mean"] > KILL_MEAN) for c in cells.values())
    q2t = [cells[("Q2", m)]["t"] for m in PASS_MEAN if ("Q2", m) in cells]
    weak = len(q2t) == 2 and all(not (t >= KILL_T) for t in q2t)
    if small or weak:
        why = []
        if small:
            why.append(f"all four cells mean gross <= {KILL_MEAN:.0f} ticks")
        if weak:
            why.append(f"Q2 t < {KILL_T:.0f} on both markets")
        return "KILL", "; ".join(why)
    return "INCONCLUSIVE", "neither the pass bar nor a kill condition is met"


def counters(t: pd.DataFrame) -> dict:
    s = t["status"].value_counts()
    q = t["q2_state"].value_counts()
    v = t[t.status == "valid"]
    return {"total": len(t), "excluded": int(s.get("excluded", 0)),
            "missing_entry": int(s.get("missing_entry", 0)),
            "missing_exit": int(s.get("missing_exit", 0)),
            "gap_over_15": int(s.get("gap", 0)),
            "q1_traded": int((t.status == "valid").sum()),
            "q2_no_history": int(q.get("no_history", 0)),
            "q2_no_v": int(q.get("no_v", 0)),
            "q2_filter_off": int(q.get("filter_off", 0)),
            "q2_traded": int(q.get("traded", 0)),
            "later_entry_bar": int((v.entry_ct != ENTRY_MIN).sum()),
            "later_exit_bar": int((v.exit_ct != EXIT_MIN).sum())}


# ------------------------------------------------------------ report

def report(cells: dict, cnt: dict, verdict_line: tuple) -> str:
    L = ["eu_open pre-check (gross event study, not a strategy)",
         f"development sessions {DEV_START}..{DEV_END}; long 22:30 CT -> 02:30 CT",
         "Q2's filter is our version of the paper's claim (Asian-session "
         "volatility above its 60-session median), not the paper's definition.", ""]
    for (rule, m), c in cells.items():
        L.append(f"[{rule} {m.upper()} / {CONTRACT[m]}] n={c['n']} mean={c['mean']:.2f} "
                 f"median={c['median']:.2f} sd={c['sd']:.2f} t={c['t']:.2f} "
                 f"hit={c['hit']:.1%} positive years={c['positive_years']}/9")
        L.append(f"   net at 2 ticks RT {c['net_2']:.2f}, at 4 ticks RT {c['net_4']:.2f} "
                 f"(fee {c['fee_ticks']:.3f} ticks); mean gross ${c['usd_per_micro']:.2f} "
                 "per micro")
        L.append("   yearly mean gross: " + ", ".join(
            f"{y} {v:.2f}" for y, v in c["yearly"].items()))
    L.append("")
    for m, c in cnt.items():
        L.append(f"[sessions {m.upper()}] " + ", ".join(f"{k} {v}" for k, v in c.items()))
    L += ["", f"VERDICT: {verdict_line[0]} ({verdict_line[1]})",
          f"pass bar: Q2 on one market mean >= ES {PASS_MEAN['es']:.0f} / NQ "
          f"{PASS_MEAN['nq']:.0f} ticks, t >= {PASS_T:.0f}, >= {PASS_YEARS} of 9 "
          f"positive years; kill: all cells <= {KILL_MEAN:.0f} ticks or Q2 t < "
          f"{KILL_T:.0f} on both markets",
          "limits: fixed CT clock (about 3 weeks a year the window is one hour "
          "off the EU open); Q1 is expected to be small."]
    return "\n".join(L)


def append_journal(rows: list, path: Path = JOURNAL) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists() or path.stat().st_size == 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=JOURNAL_FIELDS)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in JOURNAL_FIELDS})


def daily_net(t: pd.DataFrame, rule: str, contract: str, slip_rt: int = SLIP_RT[0]) -> pd.DataFrame:
    """Daily net $ of one micro for a rule: every session in the table, $0
    when not traded; traded sessions earn (gross - slip_rt - fee) ticks, the
    same definition as the summary's net_2."""
    traded = t[rule.lower()].astype(bool).to_numpy()
    g = t["gross"].astype(float).to_numpy()
    net = np.where(traded, (g - slip_rt - fee_ticks(contract)) * tick_value(contract), 0.0)
    return pd.DataFrame({"session_date": t["session_date"].to_numpy(), "net_pnl": net})


def record_trials(ledger, run_id: str, tables: dict, cells: dict, commit: str) -> None:
    """One trial per (rule, market) cell with its daily net series."""
    for (rule, m), c in cells.items():
        ledger.record(trial_id=f"{run_id}_{rule}_{m}", script="research/precheck_eu_open.py",
                      family="eu_open", variant=rule, params={"rule": rule}, market=m,
                      daily=daily_net(tables[m], rule, CONTRACT[m]), n_trades=c["n"],
                      code_commit=commit)


def run(start: str = DEV_START, end: str | None = None, journal: Path | None = JOURNAL,
        out_root: Path | None = None, ledger=None) -> dict:
    """ledger: trials.Ledger; None -> the repo ledger when `journal` is set."""
    end = end or seal.default_end(DEV_END)
    check_dates(start, end)
    now = datetime.now(timezone.utc)
    run_id = f"{now:%Y%m%d-%H%M%S}_eu_open"
    tables, cells, cnt = {}, {}, {}
    for m in ("es", "nq"):
        t = add_q2(session_table(load(m, start, end)))
        t.insert(0, "market", m)
        tables[m] = t
        cnt[m] = counters(t)
    for rule in ("Q1", "Q2"):
        for m in ("es", "nq"):
            t = tables[m]
            cells[(rule, m)] = stats(t[t[rule.lower()]], CONTRACT[m])
    vd = verdict(cells)
    txt = report(cells, cnt, vd)
    out = (out_root or bt.ROOT / "results" / "precheck" / "eu_open") / run_id
    out.mkdir(parents=True, exist_ok=True)
    summ = [{"rule": r, "market": m, **{k: v for k, v in c.items() if k != "yearly"}}
            for (r, m), c in cells.items()]
    pd.DataFrame(summ).to_csv(out / "summary.csv", index=False)
    pd.DataFrame([{"rule": r, "market": m, "year": y, "mean_gross": v}
                  for (r, m), c in cells.items() for y, v in c["yearly"].items()]
                 ).to_csv(out / "yearly.csv", index=False)
    pd.concat(tables.values()).to_csv(out / "trades.csv", index=False)
    (out / "report.txt").write_text(txt, encoding="utf-8")
    if journal is not None:
        commit, dirty = bt.git_state()
        append_journal([{"run_id": run_id, "run_utc": now.isoformat(timespec="seconds"),
                         "family": "eu_open", "variation": r, "market": m,
                         "n": c["n"], "mean_gross_ticks": round(c["mean"], 4),
                         "t": round(c["t"], 4), "positive_years": c["positive_years"],
                         "verdict": vd[0],
                         "code_commit": commit + ("-dirty" if dirty else "")}
                        for (r, m), c in cells.items()], journal)
        from research import trials
        record_trials(ledger or trials.Ledger.at(bt.ROOT), run_id, tables, cells,
                      commit + ("-dirty" if dirty else ""))
    return {"run_id": run_id, "out": out, "cells": cells, "counters": cnt,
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
