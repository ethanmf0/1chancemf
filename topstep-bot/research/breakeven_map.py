"""Break-even edge map (verification round, Task 1). SYNTHETIC data only.

Question: how much net edge per trade does a strategy need before a Topstep
50K attempt has positive expected value, and before it beats the matched-
random null's 95th percentile (the exam's G5 definition)?

Synthetic trades (no market data is read):
  Every session has exactly N trades (N in {1, 3, 6}). Each trade's NET P&L
  in ticks = scale x (u - mean u) + E, where u is drawn from a payoff shape
  with standard deviation 1 (the shift keeps the spread and moves the win and
  loss sizes together):
    symmetric     win rate 50%, win = loss
    skewed        win rate 25%, win = 4 x loss            (rare big winner)
    fat_tail      win rate 80%, win = 0.25 x loss, 17% regular loss,
                  3% tail loss of 3 x loss                (high win rate)
  `scale` = per-trade spread in ticks (MES 6/12/24, MNQ 20/40/80; 24 and 80 are
  the menu's disaster stops). For a strategy stream the draws are centred so
  the stream's mean net per trade is EXACTLY E (no sampling luck in the mean).
  For the null (gross expectancy 0, so net = minus the round-trip cost: MES 3,
  MNQ 4.4 ticks) the draws are NOT centred, like the matched-random null whose
  mean varies by seed.
  Intraday low: conservative, every trade is first counted at its full loss
  (the regular loss size, or its own loss if larger) before it resolves.

Topstep: research/topstep_sim.py rules from config/topstep_50k.yaml, 10 micros,
DLL off, bootstrap paths of timeout + horizon = 60 + 120 sessions, block 5,
1,000 paths, as the exam (config/validation.yaml). The attempt loop is
vectorised across paths here (parity test against ts.run_attempt). A reset is
a new attempt ($49), so expected net per attempt already prices it. API fee:
TopstepX API subscription, default $14.50 per 30 calendar days, prorated over
each attempt's whole length (Combine + XFA sessions x 365/252), shown with and
without. Variants: base rules, consistency rule off, trailing floor off
(static floor; ts.simulate_* trailing=False).

Break-even 1: smallest E with expected net per attempt > 0.
Break-even 2: smallest E with expected net > 0 AND > null p95 AND pass % >
null p95 pass % (G5). Both found on a 0.25-tick grid, then bisected to 0.05.

Minis (brief 2026-12-05): ES / NQ = ONE mini, set against ten MES / MNQ: the
same exposure, spreads in index points, shapes, trade counts, random draws and
rule variants. Only the fee differs. The mini is simulated as ten
micro-equivalents (Topstep counts micros 10:1), so it needs --contracts 10.
E is NET of costs, so a strategy stream at a given E is identical for both;
the fee moves the zero-edge null and the GROSS edge needed (E + round trip).

Round trip in ticks = round(2 + round-turn fee / tick value, 1), fees from
config/contracts.yaml.

Not a trial: synthetic, nothing goes to journal/trials.csv.

Usage:  python -m research.breakeven_map [--null-seeds 100 --paths 1000]
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research import topstep_sim as ts  # noqa: E402
from research.backtester import git_state  # noqa: E402
from research.market_constants import round_trip_ticks  # noqa: E402

VERSION = "1.1.0"
RESULTS = ROOT / "results" / "breakeven"
REPORT = ROOT / "journal" / "results" / "breakeven_edge_map.md"

MARKETS = {  # $ per tick at 1 micro(-equivalent), round-trip cost in ticks (1 tick/side + fees)
    "MES": {"tick_value": 1.25, "cost_rt_ticks": round_trip_ticks("MES"), "scales": (6, 12, 24)},
    "MNQ": {"tick_value": 0.50, "cost_rt_ticks": round_trip_ticks("MNQ"), "scales": (20, 40, 80)},
}
MINIS = {"ES": "MES", "NQ": "MNQ"}      # one mini = ten of this micro
for _mini, _micro in MINIS.items():
    MARKETS[_mini] = {**MARKETS[_micro], "cost_rt_ticks": round_trip_ticks(_mini)}
TICK_POINTS = 0.25
TRADES_PER_DAY = (1, 3, 6)
VARIANTS = ("base", "no_consistency", "no_trailing")
CAL_PER_SESSION = 365 / 252


# ---------------------------------------------------------------- shapes

def shape(name: str):
    """(values, probs, regular_loss) in units with std 1."""
    if name == "symmetric":
        v, p = np.array([1.0, -1.0]), np.array([0.5, 0.5])
    elif name == "skewed":
        v, p = np.array([4.0, -1.0]), np.array([0.25, 0.75])
    elif name == "fat_tail":
        v, p = np.array([0.25, -1.0, -3.0]), np.array([0.80, 0.17, 0.03])
    else:
        raise ValueError(name)
    m = float(v @ p)
    sd = math.sqrt(float(((v - m) ** 2) @ p))
    return v / sd, p, 1.0 / sd


SHAPES = ("symmetric", "skewed", "fat_tail")


def draw_units(name: str, n_days: int, n_per_day: int, rng) -> np.ndarray:
    v, p, _ = shape(name)
    return rng.choice(v, size=(n_days, n_per_day), p=p)


def daily_frame(units: np.ndarray, name: str, scale: float, e_ticks: float | None,
                tick_value: float, centre: bool) -> tuple:
    """Daily (net $, intraday low $) at 1 micro from unit draws.
    centre=True: trades shifted so the mean is exactly e_ticks.
    centre=False: e_ticks is the expected value (shift = e - shape mean 0)."""
    v, p, reg_loss = shape(name)
    x = units * scale
    x = x - (x.mean() if centre else float(v @ p) * scale)
    x = x + e_ticks
    adverse = np.maximum(reg_loss * scale, -np.minimum(x, 0))   # ticks, >= 0
    cum = np.cumsum(x, axis=1)
    before = cum - x
    low = np.minimum((before - adverse).min(axis=1), cum.min(axis=1))
    low = np.minimum(low, 0.0)
    return x.sum(axis=1) * tick_value, low * tick_value


# ---------------------------------------------------------------- vectorised attempts

def sim_attempts(net: np.ndarray, low: np.ndarray, trd: np.ndarray, contracts: int,
                 rules: ts.Rules, timeout: int = 60, horizon: int = 120,
                 trailing: bool = True) -> dict:
    """Vectorised ts.run_attempt(start=0, dll off, policy asap, no dates) over
    P paths. net/low/trd: (P, L) at 1 contract. Returns per-path arrays."""
    P, L = net.shape
    rows = np.arange(P)
    # ---- Combine
    c = min(contracts, rules.cap_micro)
    bal = np.full(P, rules.start_balance)
    peak = bal.copy()
    floor = bal - rules.mll
    best = np.zeros(P)
    tdays = np.zeros(P, dtype=int)
    active = np.ones(P, dtype=bool)
    outcome = np.zeros(P, dtype=int)          # 0 timeout, 1 pass, -1 fail
    last = np.full(P, -1)
    for d in range(min(timeout, L)):
        a = active
        if not a.any():
            break
        day = net[:, d] * c
        lo = np.minimum(low[:, d] * c, day)
        last[a] = d
        fail = a & (bal + lo <= floor)
        outcome[fail] = -1
        a = a & ~fail
        bal = np.where(a, bal + day, bal)
        tdays = tdays + (a & (trd[:, d] > 0))
        best = np.where(a & (day > best), day, best)
        if trailing:
            up = a & (bal > peak)
            peak = np.where(up, bal, peak)
            floor = np.where(up, np.maximum(floor, np.minimum(peak - rules.mll,
                                                              rules.start_balance)), floor)
        profit = bal - rules.start_balance
        with np.errstate(divide="ignore"):
            need = np.maximum(rules.profit_target, best / rules.consistency)
        ok = a & (tdays >= rules.min_days) & (profit >= need)
        outcome[ok] = 1
        active = a & ~ok
    if (last < 0).any():
        raise ValueError("no sessions available")
    cdays = last + 1
    blocks = (((last * ts.CAL_PER_SESSION).astype(int)) // 30) + 1
    fees = blocks * rules.monthly_fee + np.where(outcome == 1, rules.activation_fee, 0.0)
    # ---- XFA for passed paths, from session last + 1
    passed = outcome == 1
    xb = np.full(P, rules.x_start)
    xpeak = xb.copy()
    xfloor = xb - rules.x_mll
    prev = xb.copy()
    wins = np.zeros(P, dtype=int)
    base = np.full(P, np.nan)
    paid = np.zeros(P)
    npay = np.zeros(P, dtype=int)
    breached = np.zeros(P, dtype=bool)
    xdays = np.zeros(P, dtype=int)
    live = passed.copy()
    mins = np.array([m for m, _ in rules.scaling])
    lots = np.array([l for _, l in rules.scaling])
    for d in range(horizon):
        idx = last + 1 + d
        inb = idx < L
        live = live & inb
        if not live.any():
            break
        j = np.minimum(idx, L - 1)
        lot = lots[np.maximum((prev[:, None] >= mins[None, :]).sum(axis=1) - 1, 0)]
        cc = np.minimum(np.minimum(contracts, lot * 10), rules.cap_micro)
        day = net[rows, j] * cc
        lo = np.minimum(low[rows, j] * cc, day)
        xdays = np.where(live, d + 1, xdays)
        br = live & (xb + lo <= xfloor)
        breached |= br
        live = live & ~br
        xb = np.where(live, xb + day, xb)
        if trailing:
            up = live & (xb > xpeak)
            xpeak = np.where(up, xb, xpeak)
            xfloor = np.where(up, np.maximum(xfloor, np.minimum(xpeak - rules.x_mll,
                                                                rules.x_start)), xfloor)
        wins = wins + (live & (day >= rules.win_min))
        elig = live & (wins >= rules.win_days) & (
            np.isnan(base) | (not rules.profit_since_last) | (xb > np.nan_to_num(base, nan=-np.inf)))
        amt = np.minimum(rules.max_frac * xb, rules.cap_request)
        amt = np.where(elig & (xb > 0) & (amt >= rules.min_request), amt, 0.0)
        payk = amt > 0
        xb = xb - amt
        xfloor = np.where(payk, np.maximum(xfloor, rules.x_after_payout), xfloor)
        paid += amt * rules.share
        npay += payk
        wins = np.where(payk, 0, wins)
        base = np.where(payk, xb, base)
        prev = np.where(live, xb, prev)
    return {"outcome": outcome, "cdays": cdays, "fees": fees, "paid": paid,
            "n_payouts": npay, "breached": breached & passed, "xdays": xdays}


def summarise(r: dict, api_fee: float) -> dict:
    sessions = r["cdays"] + r["xdays"]
    api = api_fee * sessions * CAL_PER_SESSION / 30.0
    net = r["paid"] - r["fees"]
    passed = r["outcome"] == 1
    return {"exp_net": float(net.mean()), "exp_net_api": float((net - api).mean()),
            "pass_pct": 100.0 * float(passed.mean()),
            "fail_pct": 100.0 * float((r["outcome"] == -1).mean()),
            "xfa_paid_pct": (100.0 * float((r["n_payouts"][passed] > 0).mean())
                             if passed.any() else float("nan")),
            "exp_fees": float(r["fees"].mean()), "exp_api": float(api.mean()),
            "exp_payout": float(r["paid"].mean()),
            "mean_sessions": float(sessions.mean())}


# ---------------------------------------------------------------- one cell

@dataclasses.dataclass
class Cell:
    market: str
    shape: str
    n_per_day: int
    scale: float
    variant: str


def rules_for(variant: str, rules: ts.Rules) -> tuple:
    if variant == "no_consistency":
        return dataclasses.replace(rules, consistency=math.inf), True
    if variant == "no_trailing":
        return rules, False
    return rules, True


def run_stream(daily_net, daily_low, idx, contracts, rules, variant, api_fee, timeout, horizon):
    r_, trailing = rules_for(variant, rules)
    net, low = daily_net[idx], daily_low[idx]
    trd = np.ones_like(net)
    res = sim_attempts(net, low, trd, contracts, r_, timeout, horizon, trailing)
    return summarise(res, api_fee)


def sharpe(daily_net: np.ndarray) -> tuple:
    sd = float(daily_net.std(ddof=1))
    d = float(daily_net.mean()) / sd if sd > 0 else float("nan")
    return d, d * math.sqrt(252)


def evaluate_cell(cell: Cell, rules, args, rng_seed: list) -> dict:
    mk = MARKETS[cell.market]
    tv, cost = mk["tick_value"], mk["cost_rt_ticks"]
    need = args.timeout + args.horizon
    # ---- null: gross 0, net = -cost, not centred, null_seeds streams
    null = {"exp_net": [], "exp_net_api": [], "pass_pct": []}
    for k in range(args.null_seeds):
        rng = np.random.default_rng([*rng_seed, 1, k])
        u = draw_units(cell.shape, args.stream, cell.n_per_day, rng)
        dn, dl = daily_frame(u, cell.shape, cell.scale, -cost, tv, centre=False)
        idx = ts.make_paths(args.stream, args.paths, need, args.block, int(rng.integers(1 << 31)))
        s = run_stream(dn, dl, idx, args.contracts, rules, cell.variant, args.api_fee,
                       args.timeout, args.horizon)
        for key in null:
            null[key].append(s[key])
    p95 = {k: float(np.percentile(v, args.null_pct)) for k, v in null.items()}
    # ---- strategy: common random numbers across E
    rng = np.random.default_rng([*rng_seed, 0])
    u = draw_units(cell.shape, args.stream, cell.n_per_day, rng)
    idx = ts.make_paths(args.stream, args.paths, need, args.block, int(rng.integers(1 << 31)))
    cache = {}

    def at(e):
        e = round(float(e), 4)
        if e not in cache:
            dn, dl = daily_frame(u, cell.shape, cell.scale, e, tv, centre=True)
            s = run_stream(dn, dl, idx, args.contracts, rules, cell.variant, args.api_fee,
                           args.timeout, args.horizon)
            s["sharpe_daily"], s["sharpe_ann"] = sharpe(dn)
            cache[e] = s
        return cache[e]

    grid = np.round(np.arange(args.e_min, args.e_max + 1e-9, args.e_step), 4)
    rows = [{"E": e, **at(e)} for e in grid]

    def tests(api: bool):
        k = "exp_net_api" if api else "exp_net"
        be1 = lambda s: s[k] > 0                                       # noqa: E731
        be2 = lambda s: (s[k] > 0 and s[k] > p95[k]                    # noqa: E731
                         and s["pass_pct"] > p95["pass_pct"])
        return be1, be2

    out = {}
    for api in (False, True):
        for name, f in zip(("be_positive", "be_beats_null"), tests(api)):
            key = f"{name}{'_api' if api else ''}"
            out[key] = find_breakeven(grid, at, f, args.tol)
            e = out[key]
            out[f"{key}_sharpe_ann"] = at(e)["sharpe_ann"] if e is not None else None
            out[f"{key}_sharpe_daily"] = at(e)["sharpe_daily"] if e is not None else None
    return {"rows": rows, "null_p95": p95, "breakeven": out,
            "null_mean_exp_net": float(np.mean(null["exp_net"]))}


def find_breakeven(grid, at, ok, tol) -> float | None:
    """Smallest grid E from which ok() holds at that E and every larger grid
    E, then bisected between it and the previous grid point."""
    flags = [ok(at(e)) for e in grid]
    if not flags[-1]:
        return None
    i = len(flags) - 1
    while i > 0 and flags[i - 1]:
        i -= 1
    if i == 0:
        return float(grid[0])
    lo, hi = float(grid[i - 1]), float(grid[i])
    while hi - lo > tol:
        mid = round((lo + hi) / 2, 4)
        if ok(at(mid)):
            hi = mid
        else:
            lo = mid
    return round(hi, 2)


# ---------------------------------------------------------------- report

E_FLOOR = [None]       # grid minimum of the run being reported (set by write_report)


def fmt(e):
    e = none(e)
    if e is None:
        return "> max"
    if E_FLOOR[0] is not None and e <= E_FLOOR[0] + 1e-9:
        return f"<= {E_FLOOR[0]:.2f}"
    return f"{e:.2f}"


def mini_table(be: pd.DataFrame, markets: dict, e_min: float) -> pd.DataFrame:
    """Base rules, per mini cell with its micro twin: the minimum net E (null
    p95 + API fee) in ticks and index points, and mini minus ten micros in net
    ticks and in gross ticks (net E + round trip)."""
    E_FLOOR[0] = e_min
    keys = ["shape", "n_per_day", "scale"]
    b = be[be.variant == "base"]
    rows = []
    for mini, micro in MINIS.items():
        twin = b[b.market == micro].set_index(keys)
        for _, r in b[b.market == mini].iterrows():
            k = tuple(r[x] for x in keys)
            if k not in twin.index:
                continue
            a, c = none(r.be_beats_null_api), none(twin.loc[k, "be_beats_null_api"])
            exact = all(v is not None and v > e_min + 1e-9 for v in (a, c))
            gross = (a + markets[mini]["cost_rt_ticks"]) - (c + markets[micro]["cost_rt_ticks"]) if exact else None
            rows.append({"market": mini, "micro": micro, **dict(zip(keys, k)),
                         "micro_net_ticks": fmt(c), "net_ticks": fmt(a),
                         "net_points": f"{a * TICK_POINTS:.3f}" if a is not None and a > e_min + 1e-9 else "n/a",
                         "diff_net_ticks": f"{a - c:+.2f}" if exact else "n/a",
                         "diff_gross_ticks": f"{gross:+.2f}" if exact else "n/a",
                         "diff": a - c if exact else float("nan")})
    return pd.DataFrame(rows)


def mini_section(be: pd.DataFrame, meta: dict) -> list:
    t = mini_table(be, meta["markets"], float(meta["e_min"]))
    if t.empty:
        return []
    mk = meta["markets"]
    L = ["", "## One mini against ten micros (base rules, null p95 + API fee)", "",
         "Same exposure, same synthetic draws; only the fee differs. Round trip in ticks (1 tick/side + "
         "fees, config/contracts.yaml: ES/NQ $3.78, MES/MNQ $1.22; "
         "https://help.topstep.com/en/articles/8284213, verified 2026-12-05): "
         + ", ".join(f"{m} {mk[m]['cost_rt_ticks']:g}" for m in mk) + ".", "",
         "Net E is after costs, so the strategy side of a cell is identical for the mini and the ten micros; "
         "a net difference comes only from the zero-edge null, whose net per trade is minus the round trip. "
         "Gross = net E + round trip: what the signal itself must earn.", ""]
    for mini, g in t.groupby("market", sort=False):
        micro = MINIS[mini]
        d = g["diff"].dropna()
        saving = mk[micro]["cost_rt_ticks"] - mk[mini]["cost_rt_ticks"]
        L.append(f"- {mini} against 10 {micro}: round trip {saving:.1f} ticks ({saving * TICK_POINTS:.3f} index "
                 f"points) lower. Net E needed differs in {int((d.abs() > 1e-9).sum())} of {len(d)} comparable "
                 f"cells" + (f" (from {d.min():+.2f} to {d.max():+.2f} ticks)" if len(d) else "")
                 + f"; where it does not, the gross edge needed is {saving:.1f} ticks lower with the mini.")
        moved = g[g["diff"].abs() > 1e-9]
        floor = g[(g.micro_net_ticks.str.startswith("<=")) & ~g.net_ticks.str.startswith("<=")]
        if len(moved) or len(floor):
            scales = sorted(set(moved.scale) | set(floor.scale))
            L.append(f"  - The differing cells are all at spread {', '.join(f'{x:g}' for x in scales)} ticks"
                     + (f"; {len(floor)} more are at the grid floor for the micros and above it for the mini"
                        if len(floor) else "")
                     + ". A cheaper zero-edge null is harder to beat, so the mini's net bar rises there.")
    L += ["", "Sizing: a mini moves in 10-micro steps, so sizing is coarser under the $2,000 trailing drawdown "
          "(1 ES ~ 10 MES, 1 NQ ~ 10 MNQ). This map holds the size at one mini; it does not value the "
          "finer steps of micros.", "",
          "| mini | shape | N/day | scale (ticks) | 10 micros: net E (ticks) | mini: net E (ticks) | "
          "mini: net E (index points) | mini - micros, net (ticks) | mini - micros, gross (ticks) |",
          "|" + "---|" * 9]
    for r in t.itertuples():
        L.append(f"| {r.market} | {r.shape} | {r.n_per_day} | {r.scale:g} | {r.micro_net_ticks} | {r.net_ticks} | "
                 f"{r.net_points} | {r.diff_net_ticks} | {r.diff_gross_ticks} |")
    return L


def write_report(path: Path, run_id: str, be: pd.DataFrame, meta: dict, headline: dict,
                 null: pd.DataFrame | None = None) -> None:
    E_FLOOR[0] = float(meta["e_min"])
    trips = ", ".join(f"{m} {v['cost_rt_ticks']:g}" for m, v in meta["markets"].items())
    minis = " (ES / NQ: 1 mini = the same exposure)" if set(meta["markets"]) & set(MINIS) else ""
    L = [f"# Break-even edge map (synthetic), run {run_id}", "",
         "SYNTHETIC trade streams, not market data and not a trial. Method and parameters: "
         "research/breakeven_map.py docstring; data: results/breakeven/" + run_id + "/.", "",
         f"Settings: {meta['contracts']} micros{minis}, DLL off, {meta['paths']} bootstrap paths per stream "
         f"(block {meta['block']}, Combine timeout {meta['timeout']}, XFA horizon {meta['horizon']} "
         f"sessions), stream {meta['stream']} sessions, null {meta['null_seeds']} seeds (p{meta['null_pct']}), "
         f"API fee ${meta['api_fee']:.2f} per 30 days. Rules verified {meta['rules_verified']}.", "",
         f"E = net expectancy per trade in ticks, AFTER costs (1 tick/side + fees; round trip in ticks: "
         f"{trips}). Every session trades N times. 'beats null' = the G5 definition: expected "
         "net/attempt > 0, > null p95 and pass % > null p95.", "",
         "## Headline", ""]
    for m, h in headline.items():
        L.append(f"- {m}: {h}")
    L += mini_section(be, meta)
    L += ["", "## Minimum net E per trade (ticks), base rules", "",
          "Columns: >0 = expected net per attempt > 0; null = also beats the null p95 (G5); "
          "+API = with the $14.50/month API fee; Sharpe = annualised daily Sharpe at that E.", ""]
    hdr = ("| market | shape | N/day | scale | E >0 | E >0 +API | E null | E null +API | Sharpe at null +API |")
    L += [hdr, "|" + "---|" * 9]
    b = be[be.variant == "base"]
    for _, r in b.iterrows():
        sh = r["be_beats_null_api_sharpe_ann"]
        L.append(f"| {r.market} | {r['shape']} | {r.n_per_day} | {r.scale:g} | {fmt(r.be_positive)} | "
                 f"{fmt(r.be_positive_api)} | {fmt(r.be_beats_null)} | {fmt(r.be_beats_null_api)} | "
                 f"{'n/a' if pd.isna(sh) else f'{sh:.2f}'} |")
    L += ["", "## Effect of the rules: E null +API under each variant (ticks)", "",
          "Same random draws in every variant, so differences are the rule alone.", "",
          "| market | shape | N/day | scale | base | consistency off | trailing off |", "|" + "---|" * 7]
    keys = ["market", "shape", "n_per_day", "scale"]
    for key, g in be.groupby(keys, sort=False):
        v = {r.variant: r.be_beats_null_api for r in g.itertuples()}
        L.append(f"| {key[0]} | {key[1]} | {key[2]} | {key[3]:g} | {fmt(v.get('base'))} | "
                 f"{fmt(v.get('no_consistency'))} | {fmt(v.get('no_trailing'))} |")
    if null is not None:
        nb = null[null.variant == "base"]
        pos = nb[nb.filter(like="_exp_net").iloc[:, 0] > 0]
        L += ["", "## Zero-edge null: expected net per attempt (base rules, no API fee)", "",
              f"Null = gross edge 0 (net = minus the round trip). Cells where even the null's p"
              f"{meta['null_pct']:g} is above $0: {len(pos)} of {len(nb)}"
              + ("" if pos.empty else " (" + "; ".join(
                  f"{r.market} {r.shape} N={r.n_per_day} s={r.scale:g}" for r in pos.itertuples()) + ")")
              + ".", ""]
    L += ["", "## Findings", "",
          "- There is no single break-even number. The minimum E depends strongly on trades per day and "
          "on the per-trade spread; the headline gives the range per trade frequency.",
          "- The bullets below were written from the micro cells (run 20261204-180319_breakeven).",
          "- 1 trade a day at 10 micros is often too little P&L per day, for two reasons (E = 8 ticks "
          "figures from grid.csv): (a) the XFA payout rule: a winning day needs net >= $150. MES "
          "fat_tail scale 6 passes 100% of Combines but 0% of XFAs pay; MNQ symmetric and fat_tail "
          "scale 20 and MNQ fat_tail scale 40 also pay 0%. (b) the Combine timeout: on MNQ, 8 ticks "
          "x $0.50 x 10 = $40 a day, so $3,000 takes about 75 sessions against a 60-session limit; "
          "MNQ 1/day pass rates are 23-48% even at E = 8 (MNQ fat_tail scale 80 pays out in 77% of "
          "XFAs but still loses on the pass rate). These cells show '> max'.",
          "- High variance is a lottery: losses per attempt are capped at the fees, payouts are not, so "
          "for large spreads and many trades a day (mostly MNQ scale 80) the expected net per attempt is "
          "positive even with NEGATIVE net E per trade, and the zero-edge null's p95 is above $0. "
          "'Expected net per attempt > 0' alone is therefore not evidence of edge; the G5 null "
          "comparison is what carries the information, and it binds only in those cells.",
          "- Consistency rule (55%): almost no effect at these settings; switching it off changes the "
          "break-even only in high-variance cells (table above), by under 0.6 tick.",
          "- Trailing drawdown: no change or under 0.4 tick in most cells; the largest effects are in "
          "high-variance MNQ cells (scale 80), where a static floor lowers the break-even by about "
          "0.6-1.2 ticks. In six cells a static floor is slightly worse (up to 0.25 tick); not "
          "investigated.",
          "", "## Notes", "",
          "- Every session trades exactly N times; real strategies skip days, which lowers the "
          "per-day edge and raises the per-trade E needed.",
          "- Intraday low is conservative (every trade first goes to its full loss).",
          "- Unpaid XFA balance at the horizon counts as $0 (as topstep_sim).",
          "- '> max' = not reached inside the E grid "
          f"({meta['e_min']}..{meta['e_max']} ticks).",
          "- Expected net per attempt vs E for every cell: grid.csv. Null p95 per cell: null.csv."]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def none(x):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else x


def make_headline(be: pd.DataFrame, e_min: float = -2.0) -> dict:
    """Per market: the HARDEST reached break-even (null p95 + API fee, base
    rules) per trade frequency, i.e. what every candidate at that frequency
    must clear across the three shapes and spreads, plus unreached cells."""
    E_FLOOR[0] = e_min
    out = {}
    b = be[be.variant == "base"]
    for m in sorted(b.market.unique()):
        parts = []
        for n in sorted(b.n_per_day.unique()):
            c = b[(b.market == m) & (b.n_per_day == n)]["be_beats_null_api"]
            x, miss = c.dropna(), int(c.isna().sum())
            parts.append(f"{n}/day {fmt(x.max()) if len(x) else '> max'} ticks"
                         + (f" ({miss} of {len(c)} cells not reachable)" if miss else ""))
        out[m] = ("net E per trade needed to beat the zero-edge null p95 with the API fee (base rules, "
                  "hardest of the 9 shape x spread cells): " + "; ".join(parts))
    return out


def rebuild_report(run_dir: Path, report: Path) -> dict:
    """Rewrite the markdown and meta headline from a finished run's CSVs."""
    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    be = pd.read_csv(run_dir / "breakeven.csv")
    null = pd.read_csv(run_dir / "null.csv")
    meta["headline"] = make_headline(be, float(meta["e_min"]))
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")
    write_report(report, meta["run_id"], be, meta, meta["headline"], null)
    return meta["headline"]


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--contracts", type=int, default=10)
    ap.add_argument("--paths", type=int, default=1000)
    ap.add_argument("--block", type=int, default=5)
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--horizon", type=int, default=120)
    ap.add_argument("--stream", type=int, default=1500)
    ap.add_argument("--null-seeds", type=int, default=100)
    ap.add_argument("--null-pct", type=float, default=95)
    ap.add_argument("--api-fee", type=float, default=14.50)
    ap.add_argument("--e-min", type=float, default=-2.0)
    ap.add_argument("--e-max", type=float, default=8.0)
    ap.add_argument("--e-step", type=float, default=0.25)
    ap.add_argument("--tol", type=float, default=0.05)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--markets", nargs="+", default=list(MARKETS))
    ap.add_argument("--out", default=str(RESULTS))
    ap.add_argument("--report", default=str(REPORT))
    ap.add_argument("--report-only", help="rebuild the report from results/breakeven/<run_id>")
    a = ap.parse_args(argv)
    if set(a.markets) & set(MINIS) and a.contracts != 10:
        raise SystemExit("ES / NQ are one mini = ten micro-equivalents: they need --contracts 10")
    if a.report_only:
        for m, h in rebuild_report(Path(a.report_only), Path(a.report)).items():
            print(f"{m}: {h}")
        return 0

    rules = ts.load_rules()
    t0 = time.time()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "_breakeven"
    out = Path(a.out) / run_id
    out.mkdir(parents=True, exist_ok=True)
    grid_rows, null_rows, be_rows = [], [], []
    ci = 0
    for m in a.markets:
        for sh in SHAPES:
            for n in TRADES_PER_DAY:
                for sc in MARKETS[m]["scales"]:
                    for v in VARIANTS:
                        ci += 1
                        cell = Cell(m, sh, n, float(sc), v)
                        seed = [a.seed, list(MARKETS).index(MINIS.get(m, m)), SHAPES.index(sh), n,
                                int(sc)]                     # a mini draws as its micro
                        r = evaluate_cell(cell, rules, a, seed)   # same draws for every variant
                        base = dataclasses.asdict(cell)
                        grid_rows += [{**base, **row} for row in r["rows"]]
                        null_rows.append({**base, **{f"p{a.null_pct:g}_{k}": v_
                                                     for k, v_ in r["null_p95"].items()},
                                          "null_mean_exp_net": r["null_mean_exp_net"]})
                        be_rows.append({**base, **r["breakeven"]})
                        print(f"[{ci}] {m} {sh} N={n} s={sc} {v}: E>0 {fmt(r['breakeven']['be_positive'])}"
                              f" null+api {fmt(r['breakeven']['be_beats_null_api'])}"
                              f" ({time.time() - t0:.0f}s)", flush=True)
    be = pd.DataFrame(be_rows)
    null = pd.DataFrame(null_rows)
    pd.DataFrame(grid_rows).to_csv(out / "grid.csv", index=False)
    null.to_csv(out / "null.csv", index=False)
    be.to_csv(out / "breakeven.csv", index=False)
    headline = make_headline(be, a.e_min)
    commit, dirty = git_state()
    meta = {"version": VERSION, "run_id": run_id, "synthetic": True, "trial": False,
            "contracts": a.contracts, "paths": a.paths, "block": a.block, "timeout": a.timeout,
            "horizon": a.horizon, "stream": a.stream, "null_seeds": a.null_seeds,
            "null_pct": a.null_pct, "api_fee": a.api_fee, "e_min": a.e_min, "e_max": a.e_max,
            "e_step": a.e_step, "tol": a.tol, "seed": a.seed,
            "markets": {m: MARKETS[m] for m in a.markets},
            "rules_verified": rules.verified, "runtime_s": round(time.time() - t0, 1),
            "headline": headline, "code_commit": commit, "code_dirty": dirty}
    (out / "meta.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")
    write_report(Path(a.report), run_id, be, meta, headline, null)
    for m, h in headline.items():
        print(f"{m}: {h}")
    print(f"files: {out}  report: {a.report}  runtime {meta['runtime_s']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
