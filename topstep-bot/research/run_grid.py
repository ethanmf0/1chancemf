"""Development grid runner for any strategy with param_grid() (not validation).

Every grid combination, on each market, at 1 tick of slippage (the standard)
and again at 2 ticks. Development period only: an end date after 2018-12-31
or a start before 2010-06-07 is refused before any data is loaded. Uses only
the backtester's public functions. Every run is appended to
journal/backtest_runs.csv (the record of combinations tried; the 2-tick rows
are the same combinations again, slippage_ticks = 2).

The strategy class must take `market` ("es" / "nq") in its constructor.
Output: results/grid/<strategy>/<run_id>/grid.csv, yearly.csv, summary.txt.

    python -m research.run_grid --strategy orb_tr
"""
from __future__ import annotations

import argparse
import dataclasses
import itertools
import json
import math
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from research import backtester as bt
from research import seal
from research import overfit, trials
from research.workbook_hook import refresh_workbook

PBO_BLOCKS = 16

DEV_START, DEV_END = "2010-06-07", "2018-12-31"
EARLY_YEARS, LATE_YEARS = (2010, 2013), (2014, 2018)
MARKETS = ("es", "nq")
MIN_TRADES = 100
TOO_GOOD_R, TOO_GOOD_PF = 0.3, 1.5


def strategy_class(name: str):
    return type(bt.load_strategy(name, None, {"market": "es"}))


def grid_points(grid: dict) -> list:
    """Grid dict -> list of param dicts, in the dict's key order."""
    keys = list(grid)
    return [dict(zip(keys, vals)) for vals in itertools.product(*grid.values())]


def check_dates(start: str, end: str) -> None:
    seal.check_range(start, end)                # the development seal (config/research.yaml)
    if pd.Timestamp(end) > pd.Timestamp(DEV_END):
        raise SystemExit(f"refused: end {end} is after {DEV_END} "
                         "(development period only)")
    if pd.Timestamp(start) < pd.Timestamp(DEV_START):
        raise SystemExit(f"refused: start {start} is before {DEV_START}")


def best_share(net: pd.Series, frac: float = 0.05) -> float | None:
    """Share of total profit made by the best 5% of trades (None if the total
    is not positive)."""
    tot = float(net.sum())
    if len(net) == 0 or tot <= 0:
        return None
    k = max(1, math.ceil(frac * len(net)))
    return float(net.sort_values(ascending=False).iloc[:k].sum() / tot)


def best_day_share(daily: pd.DataFrame) -> float | None:
    tot = float(daily["net_pnl"].sum())
    if len(daily) == 0 or tot <= 0:
        return None
    return float(daily["net_pnl"].max() / tot)


def yearly(trades: pd.DataFrame) -> pd.DataFrame:
    if trades.empty:
        return pd.DataFrame(columns=["year", "trades", "net"])
    y = pd.to_datetime(trades["session_date"]).dt.year
    g = trades.groupby(y)["net_pnl"].agg(["count", "sum"])
    return g.rename(columns={"count": "trades", "sum": "net"}).rename_axis("year").reset_index()


def split_stats(trades: pd.DataFrame) -> dict:
    """Long/short and sub-period nets."""
    if trades.empty:
        z = 0.0
        return {"long_trades": 0, "long_net": z, "short_trades": 0, "short_net": z,
                "net_2010_2013": z, "net_2014_2018": z}
    lg, sh = trades[trades.side == "long"], trades[trades.side == "short"]
    y = pd.to_datetime(trades["session_date"]).dt.year
    return {"long_trades": len(lg), "long_net": float(lg.net_pnl.sum()),
            "short_trades": len(sh), "short_net": float(sh.net_pnl.sum()),
            "net_2010_2013": float(trades.net_pnl[y.between(*EARLY_YEARS)].sum()),
            "net_2014_2018": float(trades.net_pnl[y.between(*LATE_YEARS)].sum())}


def fill_day_counters(grid: pd.DataFrame) -> pd.DataFrame:
    """days_* columns: a status never seen in a row is 0, not blank."""
    cols = [c for c in grid.columns if c.startswith("days_")]
    if cols:
        grid = grid.copy()
        grid[cols] = grid[cols].fillna(0).astype(int)
    return grid


def tag(params: dict) -> str:
    return "_".join(f"{k}{v}" for k, v in params.items())


def run_market(name: str, market: str, start: str, end: str, run_stamp: str,
               grid: dict | None = None, journal=bt.append_journal, log=print,
               ledger: trials.Ledger | None = None, dailies: dict | None = None):
    """All grid points on one market. Returns (rows, yearly rows, trades by
    combination). With `ledger`, each combination (at 1 tick) is appended as a
    trial with its daily net series; `dailies` (if given) collects the 1-tick
    daily frames by combination key."""
    seal.check_range(start, end)            # also when called directly, not via main()
    cls = strategy_class(name)
    grid = grid or cls.param_grid()
    cfg1 = bt.default_engine_config()
    cfg2 = dataclasses.replace(cfg1, slippage_ticks=2)
    cname = bt.load_yaml("contracts.yaml")["default_contract"][market]
    spec = bt.load_contract(cname)
    bars, sessions = bt.load_market(market, start, end, cfg1.holdout_start)
    prep = bt.prepare(bars, sessions, cfg1)     # reused: independent of slippage
    commit, dirty = bt.git_state()
    rows, yrs, keep = [], [], {}
    for point in grid_points(grid):
        out, skips = {}, None
        for cfg in (cfg1, cfg2):
            strat = bt.load_strategy(name, None, {**point, "market": market})
            t0 = time.perf_counter()
            res = bt.run_prepared(prep, strat, spec, cfg)
            rt = time.perf_counter() - t0
            s = res.summary
            run_id = (f"{run_stamp}_{strat.name}_{market}_{cname}_{tag(point)}"
                      f"_sl{cfg.slippage_ticks}")
            journal({
                "run_id": run_id,
                "run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "strategy": strat.name, "strategy_version": strat.version,
                "backtester_version": bt.VERSION, "market": market,
                "contract": cname, "first_session": s["first_session"],
                "last_session": s["last_session"], "seed": "",
                "params": json.dumps(strat.params(), sort_keys=True),
                "slippage_ticks": cfg.slippage_ticks, "fee_per_side": spec.fee_per_side,
                "fees_unverified": s["fees_unverified"],
                "flat_time_ct": cfg.flat_time_ct, "code_commit": commit,
                "code_dirty": dirty, "trades": s["trades"],
                "net_profit": round(s["net_profit"], 2),
                "profit_factor": "" if s["profit_factor"] is None
                else round(s["profit_factor"], 4),
                "max_drawdown": round(s["max_drawdown"], 2),
                "runtime_s": round(rt, 2)})
            out[cfg.slippage_ticks] = res
            if cfg is cfg1 and hasattr(strat, "skip_counts"):
                skips = {k: 0 for k in getattr(strat, "STATUSES", ())}
                skips.update(strat.skip_counts())
        r1, r2 = out[1], out[2]
        s = r1.summary
        row = {"market": market, "contract": cname, **point,
               "stop_ticks": r1.summary["strategy_params"].get("stop_ticks"),
               "trades": s["trades"], "net": s["net_profit"],
               "gross": s["gross_profit"], "expectancy_r": s["expectancy_r"],
               "profit_factor": s["profit_factor"], "max_drawdown": s["max_drawdown"],
               "best_day_share": best_day_share(r1.daily),
               "best5pct_trades_share": best_share(r1.trades["net_pnl"]),
               "net_2tick": r2.summary["net_profit"],
               "trades_2tick": r2.summary["trades"], **split_stats(r1.trades)}
        if skips is not None:
            row.update({f"days_{k}": v for k, v in sorted(skips.items())})
        rows.append(row)
        for _, rr in yearly(r1.trades).iterrows():
            yrs.append({"market": market, **point, "year": int(rr.year),
                        "trades": int(rr.trades), "net": float(rr.net)})
        keep[(market,) + tuple(point.values())] = r1.trades
        if dailies is not None:
            dailies[(market,) + tuple(point.values())] = r1.daily
        if ledger is not None:
            ledger.record(trial_id=f"{run_stamp}_{name}_{market}_{tag(point)}",
                          script="research/run_grid.py", family=name, variant=tag(point),
                          params=point, market=market, daily=r1.daily,
                          n_trades=s["trades"], net=s["net_profit"],
                          code_commit=commit + ("-dirty" if dirty else ""))
        log(f"{market} {tag(point)}: {s['trades']} trades, net "
            f"${s['net_profit']:.0f}, 2-tick ${r2.summary['net_profit']:.0f}")
    return rows, yrs, keep


def flags(grid: pd.DataFrame, param_keys: list = ()) -> list:
    def label(r):
        return " ".join([r.market] + [f"{k}={r[k]}" for k in param_keys])
    out = []
    low = grid[(grid.trades < MIN_TRADES) | (grid.trades_2tick < MIN_TRADES)]
    for _, r in low.iterrows():
        out.append(f"FEWER THAN {MIN_TRADES} TRADES: {label(r)}: {r.trades}")
    for m, g in grid.groupby("market"):
        hi_r = (g.expectancy_r > TOO_GOOD_R).mean()
        hi_pf = (g.profit_factor > TOO_GOOD_PF).mean()
        if hi_r > 0.5:
            out.append(f"TOO GOOD: {m}: expectancy > {TOO_GOOD_R}R at {hi_r:.0%} of the grid")
        if hi_pf > 0.5:
            out.append(f"TOO GOOD: {m}: profit factor > {TOO_GOOD_PF} at {hi_pf:.0%} of the grid")
    if "long_net" in grid:
        one = grid[(grid.net > 0) & (((grid.long_net > grid.net) & (grid.short_net < 0))
                                     | ((grid.short_net > grid.net) & (grid.long_net < 0)))]
        for _, r in one.iterrows():
            side = "LONG" if r.long_net > r.net else "SHORT"
            out.append(f"ONE DIRECTION: {label(r)}: all profit from {side} "
                       f"(long ${r.long_net:.0f}, short ${r.short_net:.0f})")
    return out


def summary_text(grid: pd.DataFrame, yr: pd.DataFrame, keep: dict,
                 param_keys: list) -> str:
    L = ["== all grid points (1 tick slippage; net_2tick = same run at 2 ticks)"]
    L.append(grid.to_string(float_format=lambda x: f"{x:.3f}"))
    for m in sorted(grid.market.unique()):
        g = grid[grid.market == m].sort_values("net", ascending=False).head(3)
        L.append(f"\n== {m}: best 3 grid points by net $ (a description, not a selection)")
        for _, r in g.iterrows():
            sel = (yr.market == m)
            for k in param_keys:
                sel &= yr[k] == r[k]
            y = yr[sel].set_index("year")
            share = r.get("best5pct_trades_share")
            L.append(f"-- {m} " + " ".join(f"{k}={r[k]}" for k in param_keys)
                     + f" (stop {r.stop_ticks} ticks): {int(r.trades)} trades, "
                     f"net ${r.net:.0f}, best 5% of trades = "
                     + ("n/a" if share is None or pd.isna(share) else f"{share:.0%}")
                     + " of profit")
            L.append(y[["trades", "net"]].T.to_string(float_format=lambda x: f"{x:.0f}"))
    f = flags(grid, param_keys)
    L.append("\n== flags: " + ("none" if not f else ""))
    L.extend(f)
    return "\n".join(L)


def grid_pbo(dailies: dict, blocks: int = PBO_BLOCKS) -> list:
    """PBO (CSCV) per market over all combinations' daily net series (report
    only). One row per market."""
    out = []
    for m in sorted({k[0] for k in dailies}):
        frames = [d for k, d in dailies.items() if k[0] == m]
        row = {"market": m, "n_combos": len(frames), "n_days": len(frames[0]) if frames else 0,
               "blocks": blocks, "pbo": None, "slope": None, "intercept": None,
               "logit_median": None, "note": ""}
        try:
            M = np.column_stack([d["net_pnl"].to_numpy(float) for d in frames])
            r = overfit.pbo(M, blocks)
            row.update(pbo=r["pbo"], slope=r["slope"], intercept=r["intercept"],
                       logit_median=r["logit_median"])
        except ValueError as e:
            row["note"] = str(e)
        out.append(row)
    return out


def pbo_text(rows: list) -> str:
    L = ["\n== probability of backtest overfitting (CSCV, report only; exam gate G11 uses "
         "the registered grid)"]
    for r in rows:
        if r["pbo"] is None:
            L.append(f"{r['market']}: n/a ({r['note']})")
        else:
            L.append(f"{r['market']}: PBO {r['pbo']:.3f} over {r['n_combos']} combinations x "
                     f"{r['n_days']} sessions, {r['blocks']} blocks; median logit "
                     f"{r['logit_median']:+.2f}; degradation slope {r['slope']:+.3f}")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--strategy", required=True)
    ap.add_argument("--start", default=DEV_START)
    ap.add_argument("--end", default=seal.default_end(DEV_END))
    ap.add_argument("--no-export", action="store_true",
                    help="do not refresh journal/strategy_results.xlsx")
    a = ap.parse_args(argv)
    check_dates(a.start, a.end)
    cls = strategy_class(a.strategy)
    grid = cls.param_grid()
    if not grid:
        raise SystemExit(f"{a.strategy} has no param_grid()")
    stamp = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    out = bt.ROOT / "results" / "grid" / cls.name / stamp
    out.mkdir(parents=True, exist_ok=True)
    rows, yrs, keep, dailies = [], [], {}, {}
    ledger = trials.Ledger.at(bt.ROOT)
    for m in MARKETS:
        r, y, k = run_market(a.strategy, m, a.start, a.end, stamp, grid,
                             ledger=ledger, dailies=dailies)
        rows += r
        yrs += y
        keep.update(k)
    grid_df, yr = pd.DataFrame(rows), pd.DataFrame(yrs)
    grid_df = fill_day_counters(grid_df)
    grid_df.to_csv(out / "grid.csv", index=False)
    yr.to_csv(out / "yearly.csv", index=False)
    pb = grid_pbo(dailies)
    pd.DataFrame(pb).to_csv(out / "pbo.csv", index=False)
    txt = summary_text(grid_df, yr, keep, list(grid)) + pbo_text(pb)
    (out / "summary.txt").write_text(txt, encoding="utf-8")
    print(txt)
    print(f"files: {out}")
    if not a.no_export:
        refresh_workbook()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
