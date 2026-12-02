"""Engine sanity check: a random strategy must earn zero before costs.

Runs the seeded dummy strategy on seeds 1-20, per market, in two configs:
  A  current dummy parameters (stop 40 ticks, target 80 ticks)
  B  time exits only: stop_ticks 4000 (never triggers), no target; exits by
     flat signal or the forced-flat cutoff only.

Reports mean pre-cost P&L per trade (gross_pnl + slippage_cost) pooled over
all trades and seeds, its standard error and z. Config B must have |z| < 2.
These runs are engine checks and are NOT written to journal/backtest_runs.csv.

Usage: python -m research.sanity_random [--out journal/handoff/result.md]
"""
from __future__ import annotations

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research import backtester as bt  # noqa: E402
from strategies.example_dummy import DummyStrategy  # noqa: E402

SEEDS = range(1, 21)
CONFIGS = {
    "A": {},                                          # current parameters
    "B": {"stop_ticks": 4000, "target_ticks": None},  # time exits only
}


def run_cell(args):
    market, cfg_name = args
    cfg = bt.default_engine_config()
    spec = bt.load_contract(bt.load_yaml("contracts.yaml")["default_contract"][market])
    bars, sessions = bt.load_market(market, None, "2022-12-31", cfg.holdout_start)
    per_seed, pooled = [], []
    reasons: dict[str, int] = {}
    for seed in SEEDS:
        strat = DummyStrategy(seed=seed, **CONFIGS[cfg_name])
        res = bt.run_backtest(bars, sessions, strat, spec, cfg)
        pre = (res.trades["gross_pnl"] + res.trades["slippage_cost"]).to_numpy()
        pooled.append(pre)
        per_seed.append(float(pre.mean()) if len(pre) else float("nan"))
        for k, v in res.trades["exit_reason"].value_counts().items():
            reasons[k] = reasons.get(k, 0) + int(v)
    x = np.concatenate(pooled)
    n = len(x)
    mean = float(x.mean())
    se = float(x.std(ddof=1) / np.sqrt(n))
    ps = np.array(per_seed)
    se_seed = float(ps.std(ddof=1) / np.sqrt(len(ps)))
    return {"market": market, "config": cfg_name, "contract": spec.name,
            "n": n, "mean": mean, "se": se, "z": mean / se,
            "se_seed": se_seed, "z_seed": float(ps.mean()) / se_seed,
            "reasons": reasons}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "journal" / "handoff" / "result.md"))
    a = ap.parse_args(argv)
    cells = [(m, c) for m in ("nq", "es") for c in CONFIGS]
    with ProcessPoolExecutor(max_workers=4) as ex:
        rows = list(ex.map(run_cell, cells))
    lines = [
        "## Task 1: multi-seed sanity check (seeds 1-20, 2010-2022)",
        "",
        "Pre-cost P&L per trade = gross_pnl + slippage_cost, in $ of the "
        "traded micro (MNQ, MES). Pooled over all trades of all 20 seeds.",
        "z (pooled) = mean / pooled SE, as specified. z (by seed) uses the "
        "spread of the 20 per-seed means; the seeds share one price history, "
        "so this is the more honest of the two.",
        "",
        "| market | config | trades | mean $/trade | SE | z (pooled) | z (by seed) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(f"| {r['market']} ({r['contract']}) | {r['config']} | "
                     f"{r['n']:,} | {r['mean']:+.3f} | {r['se']:.3f} | "
                     f"{r['z']:+.2f} | {r['z_seed']:+.2f} |")
    b_ok = all(abs(r["z"]) < 2 for r in rows if r["config"] == "B")
    lines += ["", f"**Pass condition (config B, |z| < 2 on both markets, pooled): "
              f"{'PASS' if b_ok else 'FAIL - ENGINE BIAS, STOP'}**", "",
              "Exit reasons (all seeds):", ""]
    for r in rows:
        lines.append(f"- {r['market']} {r['config']}: {r['reasons']}")
    text = "\n".join(lines) + "\n"
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(text, encoding="utf-8")
    print(text)
    return 0 if b_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
