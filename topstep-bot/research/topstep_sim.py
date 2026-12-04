"""Topstep 50K rules simulator (Step 6): Combine, then Express Funded Account.

Takes the daily.csv of one backtest run (made at 1 contract) and asks: how
would this daily P&L series fare under Topstep's Combine and XFA rules?
Rules come only from config/topstep_50k.yaml (verified date in the summary).

Scaling: daily net_pnl and min_intraday_pnl are multiplied by `contracts`
(micros). The backtest holds one position at a time and fees/slippage are
linear in size, so this is exact apart from real-world size-dependent
slippage. Only micros are modelled.

Combine (per day, in this order):
  1. DLL mode (optional): if min_intraday_pnl <= -DLL, the day's P&L and its
     low both become -DLL (approximation: trading stops for the day).
  2. FAIL if start-of-day balance + day low <= floor (intraday touch). This
     is checked BEFORE the pass test, so a day that touches the floor fails
     even if it closes above the target.
  3. Balance += day P&L. Floor = highest end-of-day balance - MLL, never
     falls, capped at the starting balance.
  4. PASS if trading days >= 2 (days with >= 1 trade) and profit >=
     max(target, best_day / 0.55). The best day includes today, so extra
     profit has to come on a later day when today sets a new best.
  5. No pass within `timeout` sessions = timeout.
  Cost: monthly fee per started 30-calendar-day block + activation on pass.

XFA (Standard path), from the session after the pass: balance 0, floor
-2,000 trailing end of day and locked at 0. Contracts = min(requested,
scaling-plan lots from the PREVIOUS end-of-day balance x 10 micros). Payout
once 5 winning days (net >= 150) are counted, and, after the first payout,
balance is above the balance left by the last payout. Request =
min(50% of balance, cap) if >= minimum. The first payout sets the floor to
0. The winning-day count restarts at each payout (the payout day does not
count toward the next five). The trader gets 90%.

Not modelled: resets and re-buying, the Live Funded Account, the 4,000 cap,
minis, and unpaid XFA balance at the horizon (counts as $0).

Usage:
    python -m research.topstep_sim --run results/backtests/<run_id> \
        --contracts 1 3 10 --dll off on --start 2010-01-01 --end 2018-12-31
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research.backtester import git_state, load_yaml  # noqa: E402

VERSION = "1.0.0"
RESULTS = ROOT / "results" / "topstep_sim"
JOURNAL_CSV = ROOT / "journal" / "topstep_sim_runs.csv"
CAL_PER_SESSION = 1.45          # 365 / 252, for paths with no real dates
BENCHMARK = {"combine_pass_pct": 16.8, "funded_paid_pct": 33.3,
             "source": "Topstep 2025 published figures"}


# ---------------------------------------------------------------- rules

@dataclass(frozen=True)
class Rules:
    verified: str
    start_balance: float
    profit_target: float
    mll: float
    consistency: float
    min_days: int
    cap_micro: int
    dll_amount: float
    monthly_fee: float
    activation_fee: float
    x_start: float
    x_mll: float
    x_after_payout: float
    scaling: tuple            # ((min_balance, lots), ...) ascending
    win_min: float
    win_days: int
    profit_since_last: bool
    max_frac: float
    cap_request: float
    min_request: float
    share: float


def load_rules() -> Rules:
    c = load_yaml("topstep_50k.yaml")
    cb, x, p = c["combine"], c["xfa"], c["xfa"]["payout"]
    scaling = tuple((-math.inf if t["min_balance"] is None else float(t["min_balance"]),
                     int(t["lots"])) for t in x["scaling_plan"])
    return Rules(
        verified=str(c["verified"]),
        start_balance=float(cb["starting_balance"]),
        profit_target=float(cb["profit_target"]),
        mll=float(cb["max_loss_limit"]),
        consistency=float(cb["consistency_target"]),
        min_days=int(cb["min_trading_days"]),
        cap_micro=int(cb["max_contracts_micro"]),
        dll_amount=float(cb["daily_loss_limit_if_enabled"]),
        monthly_fee=float(c["costs"]["combine_monthly_fee"]),
        activation_fee=float(c["costs"]["activation_fee"]),
        x_start=float(x["starting_balance"]),
        x_mll=float(x["max_loss_limit"]),
        x_after_payout=float(x["mll_after_payout"]),
        scaling=scaling,
        win_min=float(p["winning_day_min_net"]),
        win_days=int(p["winning_days_required"]),
        profit_since_last=bool(p["profit_since_last_payout"]),
        max_frac=float(p["max_fraction_of_balance"]),
        cap_request=float(p["cap_per_request"]),
        min_request=float(p["min_request"]),
        share=float(p["trader_share"]),
    )


# ---------------------------------------------------------------- series

@dataclass
class Series:
    """Daily P&L at ONE contract. dates: ordinal day numbers or None."""
    net: list
    mn: list
    trd: list
    dates: list | None = None

    def __len__(self):
        return len(self.net)

    def take(self, idx) -> "Series":
        return Series([self.net[i] for i in idx], [self.mn[i] for i in idx],
                      [self.trd[i] for i in idx], None)


def series_from_frame(df: pd.DataFrame) -> Series:
    d = pd.to_datetime(df["session_date"]).to_numpy().astype("datetime64[D]")
    return Series(df["net_pnl"].astype(float).tolist(),
                  df["min_intraday_pnl"].astype(float).tolist(),
                  df["trades"].astype(int).tolist(),
                  d.astype(np.int64).tolist())


# ---------------------------------------------------------------- floors
# End-of-day floor rules, shared with live/fake_broker.py.

def combine_floor_after_eod(floor: float, peak: float, bal: float, rules: Rules):
    """(floor, peak) after an end-of-day balance: floor = highest EOD balance
    - MLL, never falls, capped at the starting balance."""
    if bal > peak:
        peak = bal
        floor = max(floor, min(peak - rules.mll, rules.start_balance))
    return floor, peak


def xfa_floor_after_eod(floor: float, peak: float, bal: float, rules: Rules):
    """Same for the XFA: trails the highest EOD balance, locks at 0."""
    if bal > peak:
        peak = bal
        floor = max(floor, min(peak - rules.x_mll, rules.x_start))
    return floor, peak


# ---------------------------------------------------------------- combine

@dataclass
class CombineResult:
    outcome: str        # pass | fail | timeout
    days: int           # sessions used, including the last one
    end: int            # index of the last session used
    blocks: int         # started 30-calendar-day blocks
    fees: float
    profit: float
    floors: list | None = None


def _blocks(s: Series, start: int, last: int) -> int:
    if s.dates is not None:
        cal = s.dates[last] - s.dates[start]
    else:
        cal = int((last - start) * CAL_PER_SESSION)
    return int(cal // 30) + 1


def simulate_combine(s: Series, start: int, contracts: int, rules: Rules,
                     dll: bool = False, timeout: int = 60,
                     trace: bool = False, trailing: bool = True) -> CombineResult:
    """trailing=False: a what-if with a STATIC floor at start - MLL (the
    real rule trails; used only to measure what the trailing rule costs)."""
    c = min(contracts, rules.cap_micro)
    bal = rules.start_balance
    peak = bal
    floor = bal - rules.mll
    best = 0.0
    tdays = 0
    floors = [] if trace else None
    outcome = "timeout"
    last = start - 1
    n = len(s.net)
    for d in range(timeout):
        i = start + d
        if i >= n:
            break
        day = s.net[i] * c
        low = min(s.mn[i] * c, day)
        if dll and low <= -rules.dll_amount:
            day = low = -rules.dll_amount
        last = i
        if bal + low <= floor:               # floor first, then pass
            outcome = "fail"
            if trace:
                floors.append(floor)
            break
        bal += day
        if s.trd[i] > 0:
            tdays += 1
        if day > best:
            best = day
        if trailing:
            floor, peak = combine_floor_after_eod(floor, peak, bal, rules)
        if trace:
            floors.append(floor)
        profit = bal - rules.start_balance
        if tdays >= rules.min_days and profit >= max(
                rules.profit_target, best / rules.consistency):
            outcome = "pass"
            break
    if last < start:
        raise ValueError("no sessions available at this start")
    blocks = _blocks(s, start, last)
    fees = blocks * rules.monthly_fee + (rules.activation_fee
                                         if outcome == "pass" else 0.0)
    return CombineResult(outcome, last - start + 1, last, blocks, fees,
                         bal - rules.start_balance, floors)


# ---------------------------------------------------------------- XFA

def lots_allowed(balance: float, rules: Rules) -> int:
    lots = rules.scaling[0][1]
    for min_bal, l in rules.scaling:
        if balance >= min_bal:
            lots = l
    return lots


def payout_request(balance: float, rules: Rules, policy: str = "asap") -> float:
    """Amount requested now, or 0.0 if not allowed (below minimum)."""
    if balance <= 0:
        return 0.0
    want = rules.max_frac * balance
    amt = min(want, rules.cap_request)
    if amt < rules.min_request:
        return 0.0
    if policy == "full_cap" and want < rules.cap_request:
        return 0.0
    return amt


def apply_payout(balance: float, floor: float, amount: float, rules: Rules):
    """New (balance, floor). The first payout sets the floor to 0."""
    return balance - amount, max(floor, rules.x_after_payout)


@dataclass
class XfaResult:
    payouts: list           # requested amounts
    trader_paid: float
    breached: bool
    days: int
    final_balance: float
    truncated: bool
    balances: list | None = None
    contracts_used: list | None = None


def simulate_xfa(s: Series, start: int, contracts: int, rules: Rules,
                 dll: bool = False, horizon: int = 120, policy: str = "asap",
                 trace: bool = False, trailing: bool = True) -> XfaResult:
    """trailing=False: what-if with a static floor at -MLL; the first payout
    still sets it to 0."""
    bal = rules.x_start
    peak = bal
    floor = bal - rules.x_mll
    prev = bal
    wins = 0
    base = None             # balance left by the last payout
    payouts: list = []
    paid = 0.0
    breached = truncated = False
    n = len(s.net)
    days = 0
    balances = [] if trace else None
    used = [] if trace else None
    for d in range(horizon):
        i = start + d
        if i >= n:
            truncated = True
            break
        c = min(contracts, lots_allowed(prev, rules) * 10, rules.cap_micro)
        day = s.net[i] * c
        low = min(s.mn[i] * c, day)
        if dll and low <= -rules.dll_amount:
            day = low = -rules.dll_amount
        days = d + 1
        if trace:
            used.append(c)
        if bal + low <= floor:
            breached = True
            if trace:
                balances.append(bal + low)
            break
        bal += day
        if trailing:
            floor, peak = xfa_floor_after_eod(floor, peak, bal, rules)
        if day >= rules.win_min:
            wins += 1
        if wins >= rules.win_days and (
                base is None or not rules.profit_since_last or bal > base):
            amt = payout_request(bal, rules, policy)
            if amt > 0:
                bal, floor = apply_payout(bal, floor, amt, rules)
                payouts.append(amt)
                paid += amt * rules.share
                wins = 0
                base = bal
        prev = bal
        if trace:
            balances.append(bal)
    return XfaResult(payouts, paid, breached, days, bal, truncated,
                     balances, used)


# ---------------------------------------------------------------- attempts

@dataclass
class Attempt:
    outcome: str
    days: int
    fees: float
    paid: float
    n_payouts: int
    breached: bool


def run_attempt(s: Series, start: int, contracts: int, rules: Rules,
                dll: bool, timeout: int, horizon: int, policy: str,
                trailing: bool = True) -> Attempt:
    cr = simulate_combine(s, start, contracts, rules, dll, timeout, trailing=trailing)
    if cr.outcome != "pass":
        return Attempt(cr.outcome, cr.days, cr.fees, 0.0, 0, False)
    xr = simulate_xfa(s, cr.end + 1, contracts, rules, dll, horizon, policy,
                      trailing=trailing)
    return Attempt("pass", cr.days, cr.fees, xr.trader_paid, len(xr.payouts),
                   xr.breached)


def aggregate(att: list) -> dict:
    n = len(att)
    if n == 0:
        raise ValueError("no attempts")
    passes = [a for a in att if a.outcome == "pass"]
    pct = lambda k: 100.0 * sum(1 for a in att if a.outcome == k) / n
    nets = np.array([a.paid - a.fees for a in att])
    out = {
        "attempts": n,
        "pass_pct": pct("pass"), "fail_pct": pct("fail"),
        "timeout_pct": pct("timeout"),
        "median_days_to_pass": (float(np.median([a.days for a in passes]))
                                if passes else None),
        "xfa_count": len(passes),
        "xfa_paid_pct": None, "xfa_mean_payouts": None,
        "xfa_mean_trader_paid": None, "xfa_breached_pct": None,
        "exp_fees": float(np.mean([a.fees for a in att])),
        "exp_trader_payout": float(np.mean([a.paid for a in att])),
        "exp_net": float(nets.mean()),
        "se_net": float(nets.std(ddof=1) / math.sqrt(n)) if n > 1 else None,
    }
    if passes:
        m = len(passes)
        out["xfa_paid_pct"] = 100.0 * sum(a.n_payouts > 0 for a in passes) / m
        out["xfa_mean_payouts"] = sum(a.n_payouts for a in passes) / m
        out["xfa_mean_trader_paid"] = sum(a.paid for a in passes) / m
        out["xfa_breached_pct"] = 100.0 * sum(a.breached for a in passes) / m
    return out


def run_rolling(s: Series, contracts: int, rules: Rules, dll: bool = False,
                timeout: int = 60, horizon: int = 120, policy: str = "asap"):
    """One Combine from every start that leaves timeout+horizon sessions."""
    need = timeout + horizon
    starts = range(0, len(s) - need + 1)
    if len(starts) <= 0:
        raise ValueError(f"need at least {need} sessions, have {len(s)}")
    att = [run_attempt(s, i, contracts, rules, dll, timeout, horizon, policy)
           for i in starts]
    res = aggregate(att)
    res["starts_used"] = len(starts)
    res["starts_skipped"] = len(s) - len(starts)
    return res


def make_paths(n: int, n_paths: int, length: int, block: int, seed: int):
    """Block-bootstrap index paths of shape (n_paths, length)."""
    if n < length:
        raise ValueError(f"bootstrap needs at least {length} sessions, have {n}")
    if block > n:
        raise ValueError("block longer than the series")
    rng = np.random.default_rng(seed)
    nb = -(-length // block)
    starts = rng.integers(0, n - block + 1, size=(n_paths, nb))
    idx = (starts[:, :, None] + np.arange(block)).reshape(n_paths, nb * block)
    return idx[:, :length]


def run_bootstrap(path_series: list, contracts: int, rules: Rules,
                  dll: bool = False, timeout: int = 60, horizon: int = 120,
                  policy: str = "asap", trailing: bool = True):
    att = [run_attempt(p, 0, contracts, rules, dll, timeout, horizon, policy, trailing)
           for p in path_series]
    return aggregate(att)


# ---------------------------------------------------------------- driver

def select_range(df: pd.DataFrame, start: str | None, end: str | None,
                 holdout_start: str) -> pd.DataFrame:
    d = pd.to_datetime(df["session_date"])
    if d.max() >= pd.Timestamp(holdout_start):
        raise RuntimeError(f"daily.csv reaches {d.max().date()}, inside the "
                           f"holdout (>= {holdout_start})")
    keep = pd.Series(True, index=df.index)
    if start:
        keep &= d >= pd.Timestamp(start)
    if end:
        keep &= d <= pd.Timestamp(end)
    out = df[keep].reset_index(drop=True)
    if out.empty:
        raise ValueError("no sessions in the selected range")
    return out


def run_grid(s: Series, rules: Rules, contracts_list, dll_list, paths: int,
             seed: int, block: int, timeout: int, horizon: int, policy: str):
    warnings = []
    for c in contracts_list:
        if c > rules.cap_micro:
            warnings.append(f"contracts {c} exceeds the Combine cap of "
                            f"{rules.cap_micro} micros; capped")
    idx = make_paths(len(s), paths, timeout + horizon, block, seed)
    path_series = [s.take(row) for row in idx]
    rows = []
    for c in contracts_list:
        for dll in dll_list:
            rows.append({
                "contracts": c, "dll": dll,
                "rolling": run_rolling(s, c, rules, dll, timeout, horizon, policy),
                "bootstrap": run_bootstrap(path_series, c, rules, dll, timeout,
                                           horizon, policy),
            })
    return rows, warnings


def _f(v, fmt="{:.1f}"):
    return "n/a" if v is None else fmt.format(v)


def _line(tag, m):
    return (f"{tag} pass {_f(m['pass_pct'])}% fail {_f(m['fail_pct'])}% "
            f"tmo {_f(m['timeout_pct'])}% med {_f(m['median_days_to_pass'], '{:.0f}')}d"
            f" | xfa paid {_f(m['xfa_paid_pct'])}% breach {_f(m['xfa_breached_pct'])}%"
            f" pays {_f(m['xfa_mean_payouts'], '{:.2f}')}"
            f" | fees ${m['exp_fees']:.0f} payout ${m['exp_trader_payout']:.0f}"
            f" net ${m['exp_net']:+.0f}")


def fmt_summary(sim_id: str, meta: dict, rows: list, warnings: list) -> str:
    lines = [
        f"{sim_id} | {meta['market']}/{meta['contract']} {meta['strategy']} "
        f"seed {meta['seed']} | {meta['first_session']}..{meta['last_session']} "
        f"({meta['sessions']} sessions)",
        f"rolling: {rows[0]['rolling']['starts_used']} starts, "
        f"{rows[0]['rolling']['starts_skipped']} skipped (<180 sessions left); "
        f"rolling starts OVERLAP, treat as one sample. bootstrap: "
        f"{meta['paths']} paths, block {meta['block']}",
        f"benchmark ({BENCHMARK['source']}): Combine pass "
        f"{BENCHMARK['combine_pass_pct']}%, funded traders paid "
        f"{BENCHMARK['funded_paid_pct']}% (definitions differ from ours)",
    ]
    for r in rows:
        tag = f"c={r['contracts']:<2} dll={'on ' if r['dll'] else 'off'}"
        lines.append(f"{tag} roll {_line('', r['rolling'])}")
        lines.append(f"{' ' * len(tag)} mc   {_line('', r['bootstrap'])}")
    for w in warnings:
        lines.append(f"WARNING {w}")
    if meta.get("fees_unverified"):
        lines.append("WARNING source run used unverified fee placeholders")
    return "\n".join(lines)


JOURNAL_FIELDS = [
    "sim_id", "run_utc", "source_run", "strategy", "strategy_version",
    "market", "contract", "seed", "first_session", "last_session", "sessions",
    "rules_verified", "contracts", "dll", "timeout", "horizon",
    "payout_policy", "paths", "block", "sim_seed", "roll_starts",
    "roll_pass_pct", "roll_xfa_paid_pct", "roll_exp_net",
    "mc_pass_pct", "mc_xfa_paid_pct", "mc_exp_net", "code_commit",
    "code_dirty"]


def append_journal(rows: list[dict], path: Path = JOURNAL_CSV) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists() or path.stat().st_size == 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=JOURNAL_FIELDS)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in JOURNAL_FIELDS})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True, help="results/backtests/<run_id>")
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--contracts", type=int, nargs="+", default=[1, 2, 3, 5, 10])
    ap.add_argument("--dll", nargs="+", choices=["off", "on"], default=["off", "on"])
    ap.add_argument("--paths", type=int, default=5000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--block", type=int, default=5)
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--horizon", type=int, default=120)
    ap.add_argument("--payout-policy", choices=["asap", "full_cap"], default="asap")
    ap.add_argument("--out", default=str(RESULTS))
    a = ap.parse_args(argv)

    rules = load_rules()
    run_dir = Path(a.run)
    daily = pd.read_csv(run_dir / "daily.csv")
    src = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    holdout = str(load_yaml("sessions.yaml")["holdout_start"])
    daily = select_range(daily, a.start, a.end, holdout)
    s = series_from_frame(daily)
    first, last = str(daily["session_date"].iloc[0]), str(daily["session_date"].iloc[-1])

    rows, warnings = run_grid(s, rules, a.contracts, [d == "on" for d in a.dll],
                              a.paths, a.seed, a.block, a.timeout, a.horizon,
                              a.payout_policy)
    now = datetime.now(timezone.utc)
    sim_id = (f"{now:%Y%m%d-%H%M%S}_{src['market']}_{src['contract']}_"
              f"{first[:4]}-{last[:4]}_{src['strategy']}")
    meta = {"market": src["market"], "contract": src["contract"],
            "strategy": src["strategy"], "seed": src.get("seed"),
            "first_session": first, "last_session": last,
            "sessions": len(s), "paths": a.paths, "block": a.block,
            "fees_unverified": bool(src.get("fees_unverified"))}
    out = Path(a.out) / sim_id
    out.mkdir(parents=True, exist_ok=True)
    summary = {
        "simulator_version": VERSION, "sim_id": sim_id,
        "source_run": src.get("run_id", run_dir.name),
        "strategy_version": src.get("strategy_version"), **meta,
        "rules_verified": rules.verified, "timeout": a.timeout,
        "horizon": a.horizon, "payout_policy": a.payout_policy,
        "sim_seed": a.seed, "benchmarks": BENCHMARK, "warnings": warnings,
        "notes": ["rolling starts overlap: not independent samples",
                  "unpaid XFA balance at the horizon counts as $0",
                  "DLL mode is an approximation (day P&L set to -1000)",
                  "micros only; resets, Live Funded Account not modelled"],
        "configs": rows,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2),
                                      encoding="utf-8")
    commit, dirty = git_state()
    append_journal([{
        "sim_id": sim_id, "run_utc": now.isoformat(timespec="seconds"),
        "source_run": summary["source_run"], "strategy": src["strategy"],
        "strategy_version": src.get("strategy_version"),
        "market": src["market"], "contract": src["contract"],
        "seed": src.get("seed"), "first_session": first, "last_session": last,
        "sessions": len(s), "rules_verified": rules.verified,
        "contracts": r["contracts"], "dll": "on" if r["dll"] else "off",
        "timeout": a.timeout, "horizon": a.horizon,
        "payout_policy": a.payout_policy, "paths": a.paths, "block": a.block,
        "sim_seed": a.seed, "roll_starts": r["rolling"]["starts_used"],
        "roll_pass_pct": round(r["rolling"]["pass_pct"], 2),
        "roll_xfa_paid_pct": _f(r["rolling"]["xfa_paid_pct"], "{:.2f}"),
        "roll_exp_net": round(r["rolling"]["exp_net"], 2),
        "mc_pass_pct": round(r["bootstrap"]["pass_pct"], 2),
        "mc_xfa_paid_pct": _f(r["bootstrap"]["xfa_paid_pct"], "{:.2f}"),
        "mc_exp_net": round(r["bootstrap"]["exp_net"], 2),
        "code_commit": commit, "code_dirty": dirty,
    } for r in rows], JOURNAL_CSV)
    print(fmt_summary(sim_id, meta, rows, warnings))
    print(f"files: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
