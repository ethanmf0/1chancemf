"""Development pass criteria for a research/run_grid.py run (not validation).

Reads grid.csv and yearly.csv of one run and judges, per market:
  best region = the single combination with the highest net at 1 tick
  1 gross    gross expectancy (gross $ / trades) > 0 in the best region
  2 robust   net > 0 at 1 tick in >= 60% of the combinations
  3 costs    net at 2 ticks > 0 in the best region
  4 years    net minus the best single year > 0, and the best year <= 50% of
             the sum of the positive years' nets (best region)
  5 concen.  best 5% of trades <= 50% of net (best region; net <= 0 fails)
  6 freq.    trades per year >= 25 (best region), over the development span
             2010-06-07..2018-12-31 = 8.57 years
Kill: ES gross <= 0 in every combination, or net at 1 tick < 0 in >= 10 of
12 (>= 5/6 of the combinations) on every market.

    python -m research.dev_criteria results/grid/<strategy>/<run_id>
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from research.run_grid import DEV_END, DEV_START

ROBUST_SHARE = 0.60
YEAR_SHARE_MAX = 0.50
TOP5_SHARE_MAX = 0.50
MIN_TRADES_PER_YEAR = 25
KILL_NEG_SHARE = 10 / 12
NOT_PARAMS = {"market", "year", "trades", "net"}


def dev_years(start: str = DEV_START, end: str = DEV_END) -> float:
    return ((pd.Timestamp(end) - pd.Timestamp(start)).days + 1) / 365.25


def param_keys(yearly: pd.DataFrame) -> list:
    return [c for c in yearly.columns if c not in NOT_PARAMS]


def market_criteria(grid: pd.DataFrame, yearly: pd.DataFrame, market: str,
                    years: float | None = None) -> dict:
    years = years or dev_years()
    keys = param_keys(yearly)
    g = grid[grid.market == market]
    best = g.loc[g.net.idxmax()]
    sel = yearly.market == market
    for k in keys:
        sel &= yearly[k] == best[k]
    yr = yearly[sel].set_index("year")["net"]
    pos = yr[yr > 0].sum()
    best_year = yr.max() if len(yr) else 0.0
    share5 = best.get("best5pct_trades_share")
    out = {
        "best": {k: best[k] for k in keys},
        "c1_gross_exp": best.gross / best.trades if best.trades else 0.0,
        "c2_share_positive": float((g.net > 0).mean()),
        "c3_net_2tick": float(best.net_2tick),
        "c4_net_ex_best_year": float(yr.sum() - best_year),
        "c4_best_year_share": float(best_year / pos) if pos > 0 else None,
        "c5_top5_share": None if share5 is None or pd.isna(share5) else float(share5),
        "c6_trades_per_year": float(best.trades / years),
        "yearly": yr.to_dict(),
        "net": float(best.net), "trades": int(best.trades),
    }
    out["pass"] = {
        1: out["c1_gross_exp"] > 0,
        2: out["c2_share_positive"] >= ROBUST_SHARE,
        3: out["c3_net_2tick"] > 0,
        4: out["c4_net_ex_best_year"] > 0 and out["c4_best_year_share"] is not None
           and out["c4_best_year_share"] <= YEAR_SHARE_MAX,
        5: out["net"] > 0 and out["c5_top5_share"] is not None
           and out["c5_top5_share"] <= TOP5_SHARE_MAX,
        6: out["c6_trades_per_year"] >= MIN_TRADES_PER_YEAR,
    }
    return out


def kill(grid: pd.DataFrame) -> dict:
    es = grid[grid.market == "es"]
    es_dead = bool(len(es)) and bool((es.gross <= 0).all())
    neg = {m: float((g.net < 0).mean()) for m, g in grid.groupby("market")}
    all_neg = bool(neg) and all(v >= KILL_NEG_SHARE - 1e-12 for v in neg.values())
    return {"es_gross_le0_everywhere": es_dead, "neg_share": neg,
            "neg_on_every_market": all_neg, "killed": es_dead or all_neg}


def report(grid: pd.DataFrame, yearly: pd.DataFrame) -> str:
    L = [f"Development pass criteria ({dev_years():.2f} years, "
         f"{DEV_START}..{DEV_END})"]
    allpass = True
    for m in sorted(grid.market.unique()):
        c = market_criteria(grid, yearly, m)
        p = c["pass"]
        allpass &= all(p.values())
        ok = lambda i: "PASS" if p[i] else "FAIL"
        bys = c["c4_best_year_share"]
        t5 = c["c5_top5_share"]
        L += [f"\n[{m}] best region: " + ", ".join(f"{k}={v}" for k, v in c["best"].items())
              + f" (net ${c['net']:.0f}, {c['trades']} trades)",
              f"  1 gross expectancy  ${c['c1_gross_exp']:.2f}/trade  {ok(1)}",
              f"  2 robustness        {c['c2_share_positive']:.0%} of combinations "
              f"net > 0 (need >= {ROBUST_SHARE:.0%})  {ok(2)}",
              f"  3 costs             net at 2 ticks ${c['c3_net_2tick']:.0f}  {ok(3)}",
              f"  4 years             net without best year ${c['c4_net_ex_best_year']:.0f}, "
              f"best year = " + ("n/a" if bys is None else f"{bys:.0%}")
              + f" of positive years (need <= {YEAR_SHARE_MAX:.0%})  {ok(4)}",
              f"  5 concentration     best 5% of trades = "
              + ("n/a (net <= 0)" if t5 is None else f"{t5:.0%}")
              + f" of net (need <= {TOP5_SHARE_MAX:.0%})  {ok(5)}",
              f"  6 frequency         {c['c6_trades_per_year']:.1f} trades/year "
              f"(need >= {MIN_TRADES_PER_YEAR})  {ok(6)}",
              "  yearly net: " + ", ".join(f"{y} {v:.0f}" for y, v in c["yearly"].items())]
    k = kill(grid)
    L += ["\nKill test:",
          f"  ES gross <= 0 in every combination: {k['es_gross_le0_everywhere']}",
          "  share of combinations with net < 0 at 1 tick: "
          + ", ".join(f"{m} {v:.0%}" for m, v in k["neg_share"].items())
          + f" (kill if >= {KILL_NEG_SHARE:.0%} on every market): {k['neg_on_every_market']}",
          f"  KILLED: {k['killed']}",
          f"\nPasses development on every market: {allpass and not k['killed']}"]
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run_dir")
    a = ap.parse_args(argv)
    d = Path(a.run_dir)
    print(report(pd.read_csv(d / "grid.csv"), pd.read_csv(d / "yearly.csv")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
