"""One-off backfill of journal/trials.csv from the result files already on
disk (idempotent: trial ids already in the ledger are skipped).

full rows (daily net series saved):
  - results/backtests/<run_id>/daily.csv            (single backtests)
  - results/precheck/eu_open/<run>/trades.csv        (daily net as net_2: gross - 2 ticks - fee)
  - results/precheck/vm_idx/<run>/sessions.csv       (<V>_C<cap>_net_base)
partial rows (no daily series on disk; Sharpe, skew, kurtosis blank):
  - grid combinations from journal/backtest_runs.csv (1-tick rows; the 2-tick
    rows are cost stresses of the same trial)
  - exam looks from journal/validation_runs.csv (net per 1 contract)

    python -m research.backfill_trials
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import pandas as pd

from research import backtester as bt
from research import precheck_eu_open as pe
from research import trials


def _rows(path: Path) -> list:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _commit(row: dict) -> str:
    c = row.get("code_commit", "")
    return c + ("-dirty" if str(row.get("code_dirty", "")).lower() == "true" else "")


def backfill(root: Path, ledger: trials.Ledger, val_period=("2019-01-01", "2022-12-31")) -> dict:
    have = ledger.ids()
    counts = {"full": 0, "partial": 0, "skipped": 0}

    def add(**kw):
        tid = trials.safe_id(kw["trial_id"])
        if tid in have:
            counts["skipped"] += 1
            return
        kind = "full" if kw.get("daily") is not None else "partial"
        ledger.record(backfill=kind, **kw)
        have.add(tid)
        counts[kind] += 1

    runs = _rows(root / "journal" / "backtest_runs.csv")
    by_id = {r["run_id"]: r for r in runs}
    # single backtests with a daily.csv
    single = set()
    for d in sorted((root / "results" / "backtests").glob("*/daily.csv")):
        rid = d.parent.name
        r = by_id.get(rid, {})
        single.add(rid)
        daily = pd.read_csv(d, parse_dates=["session_date"])
        add(trial_id=rid, script="research/backtester.py", family=r.get("strategy", rid.split("_")[2]),
            variant=r.get("params", ""), params=json.loads(r["params"]) if r.get("params") else None,
            market=r.get("market", ""), daily=daily,
            n_trades=int(daily["trades"].sum()) if "trades" in daily else None,
            code_commit=_commit(r), run_utc=r.get("run_utc"))
    # grid combinations: 1-tick rows not covered above
    for r in runs:
        if r["run_id"] in single or str(r.get("slippage_ticks")) != "1":
            continue
        rid = r["run_id"][:-4] if r["run_id"].endswith("_sl1") else r["run_id"]
        params = json.loads(r["params"]) if r.get("params") else None
        add(trial_id=rid, script="research/run_grid.py", family=r["strategy"],
            variant=rid.split(f"_{r['contract']}_", 1)[-1], params=params, market=r["market"],
            daily=None, n_trades=int(r["trades"]), net=float(r["net_profit"]),
            period=(r["first_session"], r["last_session"]), code_commit=_commit(r),
            run_utc=r.get("run_utc"))
    # pre-checks
    pre = _rows(root / "journal" / "precheck_runs.csv")
    meta = {r["run_id"]: r for r in pre}
    for d in sorted((root / "results" / "precheck" / "eu_open").glob("*/trades.csv")):
        run_id = d.parent.name
        t = pd.read_csv(d, parse_dates=["session_date"])
        for col in ("q1", "q2"):
            t[col] = t[col].astype(str).str.lower() == "true"
        m0 = meta.get(run_id, {})
        for rule in ("Q1", "Q2"):
            for m in ("es", "nq"):
                tm = t[t["market"] == m].reset_index(drop=True)
                add(trial_id=f"{run_id}_{rule}_{m}", script="research/precheck_eu_open.py",
                    family="eu_open", variant=rule, params={"rule": rule}, market=m,
                    daily=pe.daily_net(tm, rule, pe.CONTRACT[m]),
                    n_trades=int(tm[rule.lower()].sum()), code_commit=m0.get("code_commit", ""),
                    run_utc=m0.get("run_utc"))
    for d in sorted((root / "results" / "precheck" / "vm_idx").glob("*/sessions.csv")):
        run_id = d.parent.name
        sess = pd.read_csv(d)
        summ = pd.read_csv(d.parent / "summary.csv")
        m0 = meta.get(run_id, {})
        for _, s in summ[summ["cost"] == "base"].iterrows():
            rows = sess[sess["market"] == s["market"]]
            tag = f"{s['variant']}_C{int(s['cap'])}"
            add(trial_id=f"{run_id}_{tag}_{s['market']}", script="research/precheck_vm_idx.py",
                family="vm_idx", variant=tag, params={"variant": s["variant"], "cap": int(s["cap"])},
                market=s["market"],
                daily=pd.DataFrame({"session_date": pd.to_datetime(rows["session_date"]).to_numpy(),
                                    "net_pnl": rows[f"{tag}_net_base"].astype(float).to_numpy()}),
                n_trades=int(s["held"]), code_commit=m0.get("code_commit", ""),
                run_utc=m0.get("run_utc"))
    # exam looks
    for r in _rows(root / "journal" / "validation_runs.csv"):
        k = int(r["contracts"]) if r.get("contracts") else 1
        add(trial_id=r["validation_id"], script="research/validation.py", family=r["family"],
            variant=r["strategy_id"], params=None, market=r["market"], daily=None,
            n_trades=int(r["trades"]), net=float(r["net_usd"]) / k, period=val_period,
            code_commit=_commit(r), exam_look=True, run_utc=r.get("run_utc"))
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=str(bt.ROOT))
    a = ap.parse_args(argv)
    root = Path(a.root)
    c = backfill(root, trials.Ledger.at(root))
    print(f"backfill: {c['full']} full, {c['partial']} partial, {c['skipped']} already in the ledger")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
