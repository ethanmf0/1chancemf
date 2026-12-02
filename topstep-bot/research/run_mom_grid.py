"""Development grid for strategies/mkt_intraday_mom.py (not a validation run).

2 variants x 3 T x 4 stop levels x 2 markets = 48 parameter combinations, each
run at 1 tick of slippage (the standard) and again at 2 ticks. Development
period only; any end date after 2018-12-31 is refused. Uses only the
backtester's public functions. Every run is appended to
journal/backtest_runs.csv (96 rows: the 48 combinations tried, plus the same
48 at 2-tick slippage). Output: results/mom_grid/<run_id>/grid.csv, yearly.csv,
summary.txt.

    python -m research.run_mom_grid
"""
from __future__ import annotations

import argparse
import dataclasses
import itertools
import json
import math
import time
from datetime import datetime, timezone

import pandas as pd

from research import backtester as bt
from strategies.mkt_intraday_mom import STOP_TICKS, MktIntradayMom

DEV_START, DEV_END = "2010-06-07", "2018-12-31"
VARIANTS, TS, LEVELS = ("A", "B"), (0.0, 0.5, 1.0), (0, 1, 2, 3)
MARKETS = ("es", "nq")
MIN_TRADES = 100
TOO_GOOD_R, TOO_GOOD_PF = 0.3, 1.5


def grid_points():
    return list(itertools.product(VARIANTS, TS, LEVELS))


def check_dates(start: str, end: str) -> None:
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


def run_market(market: str, start: str, end: str, run_stamp: str, log=print):
    cfg1 = bt.default_engine_config()
    cfg2 = dataclasses.replace(cfg1, slippage_ticks=2)
    cname = bt.load_yaml("contracts.yaml")["default_contract"][market]
    spec = bt.load_contract(cname)
    bars, sessions = bt.load_market(market, start, end, cfg1.holdout_start)
    prep = bt.prepare(bars, sessions, cfg1)     # reused: independent of slippage
    commit, dirty = bt.git_state()
    rows, yrs, keep = [], [], {}
    for variant, T, level in grid_points():
        out = {}
        for cfg in (cfg1, cfg2):
            strat = MktIntradayMom(variant=variant, T=T, stop_level=level, market=market)
            t0 = time.perf_counter()
            res = bt.run_prepared(prep, strat, spec, cfg)
            rt = time.perf_counter() - t0
            s = res.summary
            run_id = (f"{run_stamp}_mkt_intraday_mom_{market}_{cname}_{variant}"
                      f"_T{T}_L{level}_sl{cfg.slippage_ticks}")
            bt.append_journal({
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
        r1, r2 = out[1], out[2]
        s = r1.summary
        rows.append({
            "market": market, "contract": cname, "variant": variant, "T": T,
            "stop_level": level, "stop_ticks": STOP_TICKS[market][level],
            "trades": s["trades"], "net": s["net_profit"],
            "expectancy_r": s["expectancy_r"], "profit_factor": s["profit_factor"],
            "max_drawdown": s["max_drawdown"],
            "best_day_share": best_day_share(r1.daily),
            "best5pct_trades_share": best_share(r1.trades["net_pnl"]),
            "net_2tick": r2.summary["net_profit"],
            "trades_2tick": r2.summary["trades"]})
        y = yearly(r1.trades)
        for _, rr in y.iterrows():
            yrs.append({"market": market, "variant": variant, "T": T,
                        "stop_level": level, "year": int(rr.year),
                        "trades": int(rr.trades), "net": float(rr.net)})
        keep[(variant, T, level)] = r1.trades
        log(f"{market} {variant} T={T} L={level}: {s['trades']} trades, net "
            f"${s['net_profit']:.0f}, 2-tick ${r2.summary['net_profit']:.0f}")
    return rows, yrs, keep


def flags(grid: pd.DataFrame, yr: pd.DataFrame) -> list:
    out = []
    low = grid[(grid.trades < MIN_TRADES) | (grid.trades_2tick < MIN_TRADES)]
    for _, r in low.iterrows():
        out.append(f"FEWER THAN {MIN_TRADES} TRADES: {r.market} {r.variant} "
                   f"T={r['T']} L={r.stop_level}: {r.trades}")
    for m, g in grid.groupby("market"):
        hi_r = (g.expectancy_r > TOO_GOOD_R).mean()
        hi_pf = (g.profit_factor > TOO_GOOD_PF).mean()
        if hi_r > 0.5:
            out.append(f"TOO GOOD: {m}: expectancy > {TOO_GOOD_R}R at {hi_r:.0%} of the grid")
        if hi_pf > 0.5:
            out.append(f"TOO GOOD: {m}: profit factor > {TOO_GOOD_PF} at {hi_pf:.0%} of the grid")
    return out


def summary_text(grid: pd.DataFrame, yr: pd.DataFrame, keep: dict) -> str:
    L = []
    cols = ["market", "variant", "T", "stop_level", "stop_ticks", "trades", "net",
            "expectancy_r", "profit_factor", "max_drawdown", "best_day_share",
            "best5pct_trades_share", "net_2tick"]
    L.append("== all 48 grid points (1 tick slippage; net_2tick = same run at 2 ticks)")
    L.append(grid[cols].to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    for m in MARKETS:
        g = grid[grid.market == m].sort_values("net", ascending=False).head(3)
        L.append(f"\n== {m}: best 3 grid points by net $ (a description, not a selection)")
        for _, r in g.iterrows():
            key = (r.variant, r["T"], int(r.stop_level))
            tr = keep[(m,) + key]
            y = yr[(yr.market == m) & (yr.variant == r.variant) & (yr["T"] == r["T"])
                   & (yr.stop_level == r.stop_level)].set_index("year")
            L.append(f"-- {m} {r.variant} T={r['T']} L={int(r.stop_level)} "
                     f"(stop {int(r.stop_ticks)} ticks): {int(r.trades)} trades, "
                     f"net ${r.net:.0f}, best 5% of trades = "
                     + ("n/a" if r.best5pct_trades_share is None
                        or pd.isna(r.best5pct_trades_share)
                        else f"{r.best5pct_trades_share:.0%}") + " of profit")
            L.append(y[["trades", "net"]].T.to_string(float_format=lambda x: f"{x:.0f}"))
    L.append("\n== sanity: variant B, T=0, net by year (a big edge in a flat year "
             "would be a red flag)")
    for m in MARKETS:
        z = yr[(yr.market == m) & (yr.variant == "B") & (yr["T"] == 0.0)]
        L.append(f"-- {m}")
        L.append(z.pivot(index="stop_level", columns="year", values="net")
                 .to_string(float_format=lambda x: f"{x:.0f}"))
    f = flags(grid, yr)
    L.append("\n== flags: " + ("none" if not f else ""))
    L.extend(f)
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--start", default=DEV_START)
    ap.add_argument("--end", default=DEV_END)
    a = ap.parse_args(argv)
    check_dates(a.start, a.end)
    now = datetime.now(timezone.utc)
    stamp = f"{now:%Y%m%d-%H%M%S}"
    out = bt.ROOT / "results" / "mom_grid" / stamp
    out.mkdir(parents=True, exist_ok=True)
    rows, yrs, keep = [], [], {}
    for m in MARKETS:
        r, y, k = run_market(m, a.start, a.end, stamp)
        rows += r
        yrs += y
        keep.update({(m,) + kk: v for kk, v in k.items()})
    grid, yr = pd.DataFrame(rows), pd.DataFrame(yrs)
    grid.to_csv(out / "grid.csv", index=False)
    yr.to_csv(out / "yearly.csv", index=False)
    txt = summary_text(grid, yr, keep)
    (out / "summary.txt").write_text(txt, encoding="utf-8")
    print(txt)
    print(f"files: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
