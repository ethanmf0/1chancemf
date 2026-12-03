"""Validation exam (Step 7): is a strategy real, or a lucky fit to old data?

Every strategy version must be registered first (journal/strategy_registry.csv,
append-only) and is then judged on the validation period against a MATCHED
RANDOM baseline: random entries that copy the strategy's trade count per year,
time of day, stops, targets and holding times, sides 50/50, run through the
same backtester. Thresholds live in config/validation.yaml.

Gates (validation period, at the chosen contract size):
  G0 sample        >= 100 trades, else verdict "insufficient evidence"
  G1 after-cost    net > 0 and expectancy R > 0
  G2 beats random  p(net $) < alpha against the matched null
                   (alpha = 0.05 / validation runs of the family, Bonferroni)
  G3 cost stress   net > 0 with 2-tick slippage and fees x1.5
  G4 sensitivity   >= 70% of -20/-10/+10/+20% variations profitable and none
                   below half of the base net (base net <= 0 fails)
  G5 Topstep econ  bootstrap expected net/attempt > 0 and above the null's
                   95th percentile; pass % above the null's 95th percentile
  G6 walk-forward  joined out-of-sample net > 0 (n/a without a param grid)
  G7 delay         net > 0 with every signal sent one bar late (normal costs)
  G8 concentration net > 0 without the best 5% of trades AND without the
                   best calendar year
  G9 bootstrap CI  lower bound of the 90% moving-block bootstrap interval of
                   the mean daily net > 0
Advisory (not a gate): the same strategy on the other market, and a regime
breakdown (per calendar year and per volatility tercile).

The holdout (2023+) is never loaded. Backtests run at 1 contract; dollar
figures are scaled linearly to `contracts` (p-values and G1-G4 do not depend
on size).

Usage:
    python -m research.validation register --strategy example_dummy \
        --param seed=1 --hypothesis "..." --markets nq,es \
        --sens stop_ticks:int:1:4000
    python -m research.validation run --id dummy-2.0.0 --market nq
"""
from __future__ import annotations

import argparse
import ast
import csv
import dataclasses
import itertools
import json
import math
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research import backtester as bt  # noqa: E402
from research import overfit  # noqa: E402
from research import synthetic  # noqa: E402
from research import topstep_sim as ts  # noqa: E402
from research import trials  # noqa: E402
from research.delay import DelayedSignals  # noqa: E402
from research.workbook_hook import refresh_workbook  # noqa: E402
from strategies.base import Signal, Strategy  # noqa: E402

VERSION = "1.2.0"
SHUFFLE_MODES = ("intraday", "sessions", "both")
CONFIG_PATH = ROOT / "config" / "validation.yaml"
REGISTRY_CSV = ROOT / "journal" / "strategy_registry.csv"
RUNS_CSV = ROOT / "journal" / "validation_runs.csv"
REPORT_DIR = ROOT / "journal" / "validation"
MARKETS = ("es", "nq")


class RegistryError(RuntimeError):
    pass


class UnregisteredError(RegistryError):
    pass


# ---------------------------------------------------------------- config

def check_periods(cfg: dict, holdout_start: str) -> None:
    cut = pd.Timestamp(holdout_start)
    per = cfg["periods"]
    for name in ("development", "validation"):
        p = per[name]
        if pd.Timestamp(p["start"]) >= cut or pd.Timestamp(p["end"]) >= cut:
            raise bt.HoldoutError(
                f"{name} period {p['start']}..{p['end']} reaches the holdout "
                f"(>= {holdout_start})")
        if pd.Timestamp(p["start"]) > pd.Timestamp(p["end"]):
            raise ValueError(f"{name} period starts after it ends")
    if pd.Timestamp(per["development"]["end"]) >= pd.Timestamp(per["validation"]["start"]):
        raise ValueError("development and validation periods overlap")


def load_vconfig(path: Path | None = None) -> dict:
    with open(path or CONFIG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    check_periods(cfg, str(bt.load_yaml("sessions.yaml")["holdout_start"]))
    return cfg


# ---------------------------------------------------------------- csv helpers

def _read_rows(path: Path) -> list[dict]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _migrate_header(path: Path, fields: list) -> None:
    """If an older journal file has fewer columns (a prefix of `fields`),
    rewrite it once with the new header; old rows keep their values and get
    empty cells for the new columns. Any other mismatch is an error."""
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    old = rows[0]
    if old == fields:
        return
    if fields[:len(old)] != old:
        raise RuntimeError(f"{path.name}: header does not match the code")
    pad = [""] * (len(fields) - len(old))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(fields)
        w.writerows(r + pad for r in rows[1:])


def _append_row(path: Path, fields: list, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists() or path.stat().st_size == 0
    if not new:
        _migrate_header(path, fields)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in fields})


# ---------------------------------------------------------------- registry

REG_FIELDS = ["strategy_id", "family", "version", "module", "registered_utc",
              "hypothesis", "markets", "params", "sensitivity", "param_grid",
              # validator 1.2.0 (older rows are blank: no ancestors, intraday)
              "ancestors", "shuffle_mode"]


def strategy_id(name: str, version: str) -> str:
    return f"{name}-{version}"


def register(strategy: Strategy, module: str, hypothesis: str, markets: list,
             sensitivity: dict, grid: dict | None = None,
             path: Path | None = None, now: datetime | None = None,
             ancestors: list | None = None, shuffle_mode: str = "intraday") -> str:
    """Append a strategy version to the registry. Refuses duplicates.
    ancestors: families whose trials also count for G10 (e.g. a search).
    shuffle_mode: G12 data shuffle, intraday / sessions / both."""
    path = path or REGISTRY_CSV
    if shuffle_mode not in SHUFFLE_MODES:
        raise RegistryError(f"shuffle_mode must be one of {SHUFFLE_MODES}")
    sid = strategy_id(strategy.name, strategy.version)
    if any(r["strategy_id"] == sid for r in _read_rows(path)):
        raise RegistryError(f"{sid} is already registered (append-only)")
    if not hypothesis.strip():
        raise RegistryError("a one-sentence hypothesis is required")
    bad = [m for m in markets if m not in MARKETS]
    if bad or not markets:
        raise RegistryError(f"markets must be from {MARKETS}, got {markets}")
    params = strategy.params()
    for p, spec in sensitivity.items():
        if p not in params:
            raise RegistryError(f"sensitivity parameter {p!r} is not a parameter")
        if spec["type"] not in ("int", "float"):
            raise RegistryError(f"{p}: type must be int or float")
        if not spec["min"] <= params[p] <= spec["max"]:
            raise RegistryError(f"{p}: base value outside [min, max]")
    if grid is None:
        grid = type(strategy).param_grid()
    now = now or datetime.now(timezone.utc)
    _append_row(path, REG_FIELDS, {
        "strategy_id": sid, "family": strategy.name,
        "version": strategy.version, "module": module,
        "registered_utc": now.isoformat(timespec="seconds"),
        "hypothesis": hypothesis.strip(), "markets": ",".join(markets),
        "params": json.dumps(params, sort_keys=True),
        "sensitivity": json.dumps(sensitivity, sort_keys=True),
        "param_grid": json.dumps(grid, sort_keys=True) if grid else "",
        "ancestors": ",".join(a for a in (ancestors or []) if a),
        "shuffle_mode": shuffle_mode,
    })
    return sid


def lookup(sid: str, path: Path | None = None) -> dict:
    for r in _read_rows(path or REGISTRY_CSV):
        if r["strategy_id"] == sid:
            return r
    raise UnregisteredError(
        f"{sid} is not registered: register it before validating")


def check_matches(entry: dict, strategy: Strategy) -> None:
    sid = strategy_id(strategy.name, strategy.version)
    if sid != entry["strategy_id"]:
        raise RegistryError(
            f"code is {sid} but the registry entry is {entry['strategy_id']}")
    if json.dumps(strategy.params(), sort_keys=True) != entry["params"]:
        raise RegistryError(
            f"{sid}: parameters differ from the registered ones; register a "
            "new version instead of editing a tested one")


def make_strategy(entry: dict, overrides: dict | None = None) -> Strategy:
    params = json.loads(entry["params"])
    if overrides:
        params = {**params, **overrides}
    return bt.load_strategy(entry["module"], None, params)


RUN_FIELDS = [
    "validation_id", "run_utc", "strategy_id", "family", "version", "market",
    "period", "contracts", "dll", "null_seeds", "null_seed_start",
    "boot_paths", "trades", "net_usd", "expectancy_r", "profit_factor",
    "p_net", "alpha_raw", "alpha_used", "family_runs", "G0", "G1", "G2", "G3",
    "G4", "G5", "G6", "verdict", "ts_exp_net", "ts_pass_pct",
    "null_ts_exp_net_p95", "null_ts_pass_p95", "null_realised_ratio",
    "runtime_s", "validator_version", "code_commit", "code_dirty", "report",
    "strat_daily_std", "null_daily_std", "daily_std_ratio", "strat_hold_min",
    "null_hold_min", "var_warning",
    # validator 1.1.0 (older rows are blank here)
    "G7", "G8", "G9", "delay_net", "net_wo_best5pct", "net_wo_best_year",
    "best_year", "ci_low", "ci_high",
    # validator 1.2.0 (older rows are blank here)
    "G10", "G11", "G12", "G13", "dsr_prob", "dsr_sr", "dsr_sr0", "trials_raw",
    "trials_eff", "dsr_prob_all", "trials_all_raw", "trials_all_eff", "pbo",
    "pbo_slope", "shuffle_mode", "shuffle_net_p95", "noise_net_median"]


def family_validation_runs(family: str, path: Path | None = None) -> int:
    return sum(1 for r in _read_rows(path or RUNS_CSV)
               if r["family"] == family and r["period"] == "validation")


def alpha_used(cfg: dict, family_runs_including_this: int) -> float:
    g = cfg["gates"]
    a = float(g["g2_alpha"])
    mode = g.get("g2_alpha_adjust", "none")
    if mode == "bonferroni":
        return a / max(1, family_runs_including_this)
    if mode == "none":
        return a
    raise ValueError(f"g2_alpha_adjust must be bonferroni or none, got {mode!r}")


# ---------------------------------------------------------------- data + runs

@dataclass
class PeriodData:
    prep: bt.Prepared
    start: pd.Timestamp
    end: pd.Timestamp
    bars: pd.DataFrame | None = None        # raw bars (incl. warm-up), for G12/G13
    sessions: pd.DataFrame | None = None


def load_period(market: str, period: str, cfg: dict, eng: bt.EngineConfig,
                loader=None) -> PeriodData:
    check_periods(cfg, eng.holdout_start)
    p = cfg["periods"][period]
    start, end = pd.Timestamp(p["start"]), pd.Timestamp(p["end"])
    warm = start - pd.Timedelta(days=int(cfg["periods"]["warmup_calendar_days"]))
    bars, sessions = (loader or bt.load_market)(
        market, str(warm.date()), str(end.date()), eng.holdout_start)
    return PeriodData(bt.prepare(bars, sessions, eng), start, end, bars, sessions)


def transformed_period(pdata: PeriodData, bars: pd.DataFrame, sessions,
                       eng: bt.EngineConfig) -> PeriodData:
    """The same period on transformed bars (prepared again)."""
    return PeriodData(bt.prepare(bars, sessions, eng), pdata.start, pdata.end,
                      bars, sessions)


def slice_period(res: bt.Result, start, end):
    t, d = res.trades, res.daily
    t = t[(t["session_date"] >= start) & (t["session_date"] <= end)]
    d = d[(d["session_date"] >= start) & (d["session_date"] <= end)]
    return t.reset_index(drop=True), d.reset_index(drop=True)


def backtest(pdata: PeriodData, strategy: Strategy, spec: bt.ContractSpec,
             eng: bt.EngineConfig):
    res = bt.run_prepared(pdata.prep, strategy, spec, eng)
    return slice_period(res, pdata.start, pdata.end)


def metrics(trades: pd.DataFrame, contracts: int) -> dict:
    n = len(trades)
    net1 = float(trades["net_pnl"].sum()) if n else 0.0
    wins = float(trades.loc[trades["net_pnl"] > 0, "net_pnl"].sum())
    losses = -float(trades.loc[trades["net_pnl"] < 0, "net_pnl"].sum())
    pf = wins / losses if losses > 0 else (math.inf if wins > 0 else 0.0)
    return {"n": n, "net1": net1, "net": net1 * contracts,
            "exp_r": float(trades["r_multiple"].mean()) if n else 0.0,
            "pf": pf,
            "win_rate": float((trades["net_pnl"] > 0).mean()) if n else 0.0}


# ---------------------------------------------------------------- topstep

def bootstrap_paths(n_sessions: int, cfg: dict, paths: int) -> np.ndarray:
    d = cfg["defaults"]
    return ts.make_paths(n_sessions, paths, d["timeout"] + d["horizon"],
                         d["block"], d["bootstrap_seed"])


def path_series(s: ts.Series, idx: np.ndarray) -> list:
    net, mn, trd = (np.asarray(x)[idx] for x in (s.net, s.mn, s.trd))
    return [ts.Series(a.tolist(), b.tolist(), c.tolist(), None)
            for a, b, c in zip(net, mn, trd)]


def topstep_metrics(daily: pd.DataFrame, contracts: int, idx: np.ndarray,
                    rules: ts.Rules, cfg: dict, dll: bool) -> dict:
    d = cfg["defaults"]
    agg = ts.run_bootstrap(path_series(ts.series_from_frame(daily), idx),
                           contracts, rules, dll, d["timeout"], d["horizon"])
    return {"pass_pct": agg["pass_pct"], "exp_net": agg["exp_net"],
            "xfa_paid_pct": agg["xfa_paid_pct"]}


# ---------------------------------------------------------------- matched null

def null_inputs(trades: pd.DataFrame, daily: pd.DataFrame, tick: float) -> dict:
    """What the matched null copies from a strategy's own trades.

    Each trade gives ONE record (stop_ticks, target_ticks, max_hold_minutes)
    sampled together. Only trades that exited by a flat signal carry a max
    hold (their holding time). Trades that exited by stop, stop_gap, target or
    the session cutoff carry none: the null reaches those exits through price
    and the cutoff, so it is not forced out earlier than the strategy."""
    ct = trades["signal_bar_utc"].dt.tz_convert(bt.CHICAGO)
    stop = ((trades["entry_price"] - trades["stop_price"]).abs() / tick).round().astype(int)
    tgt = ((trades["entry_price"] - trades["target_price"]).abs() / tick).round()
    hold = ((trades["exit_utc"] - trades["entry_utc"]).dt.total_seconds() / 60
            ).round().astype(int)
    records = [(int(s_), None if pd.isna(t_) else int(t_),
                int(h_) if r_ == "signal" else None)
               for s_, t_, h_, r_ in zip(stop, tgt, hold, trades["exit_reason"])]
    sd = pd.to_datetime(daily["session_date"])
    return {
        "per_year": trades["session_date"].dt.year.value_counts().sort_index().to_dict(),
        "sessions_by_year": {int(y): sorted(g.tolist()) for y, g in
                             sd.groupby(sd.dt.year)},
        "minutes": (ct.dt.hour * 60 + ct.dt.minute).astype(int).tolist(),
        "records": records,
    }


SESSION_OPEN_CT = 17 * 60     # a session opens 17:00 CT the previous evening


def session_offset(ct_minute: int) -> int:
    """Minutes since the 17:00 CT session open (0..1439). Chicago minutes of
    day wrap at midnight inside a session (17:00 = 1020 ... 08:30 = 510 comes
    LATER than 1020), so slots must be compared in session order."""
    return (int(ct_minute) - SESSION_OPEN_CT) % 1440


class MatchedRandom(Strategy):
    """Random entries copying a strategy's trade count per year, signal
    time of day and (stop, target, max hold) records. Sides are 50/50.
    A scheduled entry that cannot fire (already in a position, no bar at
    that minute) carries to the next flat bar in the session, else is
    dropped."""
    name = "matched_random"
    version = "1.0.0"

    def __init__(self, seed: int, inputs: dict):
        self.seed = seed
        self.inputs = inputs
        rng = np.random.default_rng(seed)
        self.schedule: dict = {}
        mins = inputs["minutes"]
        for year, n in inputs["per_year"].items():
            sess = inputs["sessions_by_year"][int(year)]
            for si, mi in zip(rng.integers(0, len(sess), n),
                              rng.integers(0, len(mins), n)):
                self.schedule.setdefault(pd.Timestamp(sess[si]), []).append(mins[mi])
        for v in self.schedule.values():
            v.sort(key=session_offset)
        self._rng = rng
        self._queue: list = []
        self._entry_ts = None
        self._hold = None
        self._next_hold = None

    def params(self) -> dict:
        return {"seed": self.seed}

    def on_session_start(self, session_date) -> None:
        self._queue = list(self.schedule.get(pd.Timestamp(session_date), []))
        self._entry_ts = None

    def on_bar(self, ctx):
        if ctx.pos_side != 0:
            if self._entry_ts is None:
                self._entry_ts, self._hold = ctx.ts_min, self._next_hold
            if self._hold is not None and ctx.ts_min - self._entry_ts >= self._hold - 1:
                return Signal("flat")
            return None
        self._entry_ts = None
        if self._queue and session_offset(self._queue[0]) <= session_offset(ctx.ct_minute):
            self._queue.pop(0)
            rng, inp = self._rng, self.inputs
            side = "buy" if rng.random() < 0.5 else "sell"
            st, tg, hold = inp["records"][int(rng.integers(0, len(inp["records"])))]
            self._next_hold = hold
            return Signal(side, 1, st, tg)
        return None


def trade_stats(trades: pd.DataFrame, daily: pd.DataFrame) -> dict:
    """Variance diagnostics at 1 contract: spread, holding time, exit mix."""
    hold = ((trades["exit_utc"] - trades["entry_utc"]).dt.total_seconds() / 60
            if len(trades) else pd.Series(dtype=float))
    reasons = trades["exit_reason"].replace({"stop_gap": "stop",
                                             "cutoff_lastclose": "cutoff"}
                                            ).value_counts().to_dict()
    return {"daily_std": float(daily["net_pnl"].std(ddof=1)) if len(daily) > 1 else 0.0,
            "trade_std": float(trades["net_pnl"].std(ddof=1)) if len(trades) > 1 else 0.0,
            "mean_hold": float(hold.mean()) if len(hold) else 0.0,
            "reasons": {k: int(v) for k, v in reasons.items()},
            "n": len(trades)}


def variance_diagnostic(strat: dict, null_runs: list, band) -> dict:
    """Strategy vs the mean of the null runs. Warns (never gates) when the
    null's daily P&L spread is outside `band` times the strategy's."""
    lo, hi = band
    mean = lambda k: float(np.mean([r[k] for r in null_runs]))  # noqa: E731
    tot = sum(sum(r["reasons"].values()) for r in null_runs) or 1
    reasons = {}
    for r in null_runs:
        for k, c in r["reasons"].items():
            reasons[k] = reasons.get(k, 0) + c
    null = {"daily_std": mean("daily_std"), "trade_std": mean("trade_std"),
            "mean_hold": mean("mean_hold"),
            "reason_share": {k: c / tot for k, c in sorted(reasons.items())}}
    n = sum(strat["reasons"].values()) or 1
    strat_share = {k: c / n for k, c in sorted(strat["reasons"].items())}
    if strat["daily_std"] > 0:
        ratio = null["daily_std"] / strat["daily_std"]
    else:                                   # strategy has no day-to-day spread
        ratio = 1.0 if null["daily_std"] == 0 else math.inf
    warning = None
    if ratio < lo:
        warning = (f"null daily P&L std is {ratio:.2f}x the strategy's (below {lo}): "
                   "the null has LOWER variance, so G5 pass % may be biased IN FAVOUR "
                   "of the strategy (the null passes the Combine less often)")
    elif ratio > hi:
        warning = (f"null daily P&L std is {ratio:.2f}x the strategy's (above {hi}): "
                   "the null has HIGHER variance, so G5 pass % may be biased AGAINST "
                   "the strategy (the null passes the Combine more often)")
    return {"strategy": {**{k: strat[k] for k in ("daily_std", "trade_std", "mean_hold")},
                         "reason_share": strat_share},
            "null": null, "ratio": ratio, "warning": warning}


def p_value(value: float, null_values) -> float:
    """(1 + k) / (1 + N), k = null runs >= value. Ties count against."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return 1.0
    k = sum(1 for v in null_values if v >= value)
    return (1 + k) / (1 + len(null_values))


def run_null(pdata, base_trades, base_daily, spec, eng, contracts, rules, cfg,
             idx, n_seeds, seed_start, dll, log=None) -> dict:
    inp = null_inputs(base_trades, base_daily, spec.tick_size)
    out = {k: [] for k in ("net", "exp_r", "pf", "ts_pass", "ts_net", "n", "stats")}
    for seed in range(seed_start, seed_start + n_seeds):
        t, d = backtest(pdata, MatchedRandom(seed, inp), spec, eng)
        if len(d) != len(base_daily):
            raise RuntimeError("null run covers different sessions than the strategy")
        m = metrics(t, contracts)
        tm = topstep_metrics(d, contracts, idx, rules, cfg, dll)
        out["net"].append(m["net"])
        out["exp_r"].append(m["exp_r"])
        out["pf"].append(m["pf"])
        out["n"].append(m["n"])
        out["stats"].append(trade_stats(t, d))
        out["ts_pass"].append(tm["pass_pct"])
        out["ts_net"].append(tm["exp_net"])
        if log and (seed - seed_start + 1) % 25 == 0:
            log(f"  null {seed - seed_start + 1}/{n_seeds}")
    out["target_trades"] = len(base_trades)
    out["realised_ratio"] = (float(np.mean(out["n"])) / len(base_trades)
                             if len(base_trades) else 0.0)
    return out


# ---------------------------------------------------------------- stress / sensitivity

def run_stress(pdata, make, spec, eng, contracts, cfg) -> dict:
    g3 = cfg["gates"]["g3"]
    eng2 = dataclasses.replace(eng, slippage_ticks=int(g3["slippage_ticks"]))
    spec2 = dataclasses.replace(spec, fee_per_side=spec.fee_per_side * float(g3["fee_multiplier"]))
    t, _ = backtest(pdata, make(None), spec2, eng2)
    return metrics(t, contracts)


def _round_half_up(x: float) -> int:
    return int(math.floor(x + 0.5))


def sensitivity_values(base, sp: dict, steps) -> tuple:
    """(variations, dropped). Int parameters are rounded and everything is
    clamped to [min, max]. Variations equal to the base or to an earlier
    variation are dropped and listed."""
    keep, dropped, seen = [], [], {base}
    for step in steps:
        v = base * (1 + step)
        v = _round_half_up(v) if sp["type"] == "int" else float(f"{v:.12g}")
        v = min(max(v, sp["min"]), sp["max"])
        if v in seen:
            dropped.append((step, v))
        else:
            seen.add(v)
            keep.append((step, v))
    return keep, dropped


def run_sensitivity(pdata, entry, make, spec, eng, contracts, cfg, base_net1,
                    factory=None) -> dict:
    g4 = cfg["gates"]["g4"]
    params = json.loads(entry["params"])
    rows, dropped = [], []
    for pname, sp in json.loads(entry["sensitivity"]).items():
        keep, drop = sensitivity_values(params[pname], sp, g4["steps"])
        dropped += [(pname, s, v) for s, v in drop]
        for step, v in keep:
            t, _ = backtest(pdata, make({pname: v}), spec, eng)
            m = metrics(t, contracts)
            rows.append({"param": pname, "step": step, "value": v,
                         "n": m["n"], "net": m["net"], "exp_r": m["exp_r"]})
    nets = [r["net"] for r in rows]
    base_net = base_net1 * contracts
    share = (sum(1 for x in nets if x > 0) / len(nets)) if nets else 0.0
    floor = base_net * (1 - g4["max_drop_of_base_net"])
    worst = min(rows, key=lambda r: r["net"]) if rows else None
    return {"rows": rows, "dropped": dropped, "share_profitable": share,
            "worst": worst, "base_net": base_net,
            "any_below_floor": bool(base_net > 0 and any(x < floor for x in nets)),
            "floor": floor}


# ---------------------------------------------------------------- walk-forward

def wf_windows(dev_start, dev_end, train_years: int, test_years: int,
               step_years: int) -> list:
    """(train_start, train_end, test_start, test_end), calendar years, all
    inside [dev_start, dev_end]. The first train window starts at dev_start."""
    dev_start, dev_end = pd.Timestamp(dev_start), pd.Timestamp(dev_end)
    out = []
    y = dev_start.year + train_years
    while True:
        ts_, te = pd.Timestamp(year=y, month=1, day=1), pd.Timestamp(
            year=y + test_years - 1, month=12, day=31)
        if te > dev_end:
            break
        tr_s = max(pd.Timestamp(year=y - train_years, month=1, day=1), dev_start)
        tr_e = pd.Timestamp(year=y - 1, month=12, day=31)
        out.append((tr_s, tr_e, ts_, te))
        y += step_years
    return out


def run_walk_forward(grid: dict, dev: PeriodData, make, spec, eng, contracts,
                     cfg) -> dict:
    """Tune on train years (best train net), test on the next year."""
    wf = cfg["gates"]["walk_forward"]
    windows = wf_windows(dev.start, dev.end, wf["train_years"], wf["test_years"],
                         wf["step_years"])
    names = list(grid)
    points = [dict(zip(names, vals)) for vals in itertools.product(*grid.values())]
    runs = [backtest(dev, make(p), spec, eng) for p in points]
    trades_by_point = [t for t, _ in runs]

    def part(t, a, b):
        return t[(t["session_date"] >= a) & (t["session_date"] <= b)]
    rows, joined = [], []
    for tr_s, tr_e, te_s, te_e in windows:
        train_nets = [float(part(t, tr_s, tr_e)["net_pnl"].sum())
                      for t in trades_by_point]
        best = int(np.argmax(train_nets))            # first best on ties
        test = part(trades_by_point[best], te_s, te_e)
        joined.append(test)
        rows.append({"train": f"{tr_s.date()}..{tr_e.date()}",
                     "test": f"{te_s.date()}..{te_e.date()}",
                     "chosen": points[best], "train_net": train_nets[best] * contracts,
                     "test_net": float(test["net_pnl"].sum()) * contracts,
                     "test_trades": len(test)})
    allt = pd.concat(joined, ignore_index=True) if joined else pd.DataFrame(
        {"net_pnl": [], "r_multiple": []})
    m = metrics(allt, contracts)
    return {"windows": rows, "net": m["net"], "n": m["n"], "exp_r": m["exp_r"],
            "grid_points": len(points), "pbo": grid_pbo([d for _, d in runs], cfg)}


# ---------------------------------------------------------------- G11 PBO

def grid_pbo(dailies: list, cfg: dict) -> dict | None:
    """PBO (CSCV) on the development daily net series of every grid point.
    None for a single point (nothing was selected). An error (too few
    sessions) is returned as {"error": ...}."""
    if len(dailies) < 2:
        return None
    M = np.column_stack([d["net_pnl"].to_numpy(float) for d in dailies])
    try:
        r = overfit.pbo(M, int(cfg["gates"]["g11"]["blocks"]))
    except ValueError as e:
        return {"error": str(e)}
    return {k: r[k] for k in ("pbo", "slope", "intercept", "n_combos", "blocks",
                              "n_variants", "n_obs", "logit_median")} | {
        "logit_q": [float(x) for x in np.percentile(r["logits"], [10, 25, 50, 75, 90])]}


# ---------------------------------------------------------------- G10 deflated Sharpe

def dsr_block(daily: pd.DataFrame, family: str, ancestors: list, cfg: dict,
              ledger: "trials.Ledger", mode: str) -> dict:
    """Deflated Sharpe of this exam's validation daily series against the
    counted trials in the ledger (this exam counts as one more trial).
    Counted N = 1: plain probabilistic Sharpe (SR0 = 0). N >= 2: needs at
    least 2 counted Sharpes for the variance, else it cannot deflate. The
    formula uses the effective (clustered) N."""
    g = cfg["gates"]["g10"]
    s = trials.series_stats(daily["net_pnl"])
    rows = trials.counted(ledger.rows(), family, ancestors, mode)
    cur = pd.Series(daily["net_pnl"].to_numpy(float),
                    index=pd.to_datetime(daily["session_date"]).to_numpy())
    series = {r["trial_id"]: ledger.load_daily(r) for r in rows}
    series["__this_exam__"] = cur
    eff = overfit.effective_n(series, float(g["cluster_corr"]), int(g["min_overlap_days"]))
    sharpes = [x for x in (trials.to_float(r.get("sharpe")) for r in rows) if x is not None]
    if s["sharpe"] is not None:
        sharpes.append(s["sharpe"])                 # this exam is one of the trials
    out = {"mode": mode, "n_raw": eff["n_raw"], "n_eff": eff["n_eff"],
           "n_with_series": eff["n_with_series"], "n_sharpes": len(sharpes),
           "sr": s["sharpe"], "skew": s["skew"], "kurt": s["kurt"], "n_days": s["n_days"],
           "var": None, "sr0": None, "prob": None, "reason": None}
    if s["sharpe"] is None:
        out["reason"] = "Sharpe undefined (zero variance or too few sessions)"
        return out
    skew = 0.0 if s["skew"] is None else s["skew"]
    kurt = 3.0 if s["kurt"] is None else s["kurt"]
    if eff["n_raw"] == 1:
        var, n_used = 0.0, 1
    elif len(sharpes) >= 2:
        var, n_used = float(np.var(sharpes, ddof=1)), eff["n_eff"]
    else:
        out["reason"] = (f"cannot deflate: {eff['n_raw']} counted trials but only "
                         f"{len(sharpes)} with a Sharpe")
        return out
    d = overfit.deflated_sharpe_detail(s["sharpe"], s["n_days"], skew, kurt, n_used, var)
    out.update(var=var, sr0=d["sr0"], prob=d["prob"], n_used=n_used)
    return out


# ---------------------------------------------------------------- G12 / G13 synthetic data

def _seeds(gcfg: dict) -> list:
    return list(range(int(gcfg["seed_start"]), int(gcfg["seed_start"]) + int(gcfg["seeds"])))


def run_shuffle(pdata: PeriodData, make, spec, eng, contracts, cfg, mode: str) -> dict:
    """Net of the strategy on shuffled copies of the period, per shuffle kind."""
    if mode not in SHUFFLE_MODES:
        raise ValueError(f"shuffle_mode must be one of {SHUFFLE_MODES}, got {mode!r}")
    g = cfg["gates"]["g12"]
    kinds = ["intraday", "sessions"] if mode == "both" else [mode]
    out = {"mode": mode, "kinds": {}, "percentile": float(g["percentile"])}
    for kind in kinds:
        nets, t0 = [], time.perf_counter()
        for seed in _seeds(g):
            if kind == "intraday":
                b, s = synthetic.shuffle_intraday(pdata.bars, seed, spec.tick_size), pdata.sessions
            else:
                b, s = synthetic.shuffle_sessions(pdata.bars, pdata.sessions, seed, spec.tick_size)
            t, _ = backtest(transformed_period(pdata, b, s, eng), make(None), spec, eng)
            nets.append(metrics(t, contracts)["net"])
        out["kinds"][kind] = {"nets": nets, "p": float(np.percentile(nets, g["percentile"])),
                              "mean": float(np.mean(nets)),
                              "sec_per_seed": (time.perf_counter() - t0) / max(1, len(nets))}
    return out


def run_noise(pdata: PeriodData, make, spec, eng, contracts, cfg) -> dict:
    g = cfg["gates"]["g13"]
    nets, t0 = [], time.perf_counter()
    for seed in _seeds(g):
        b = synthetic.price_noise(pdata.bars, seed, spec.tick_size, int(g["ticks"]))
        t, _ = backtest(transformed_period(pdata, b, pdata.sessions, eng), make(None), spec, eng)
        nets.append(metrics(t, contracts)["net"])
    return {"nets": nets, "median": float(np.median(nets)), "ticks": int(g["ticks"]),
            "share": float(g["min_share_of_real"]),
            "sec_per_seed": (time.perf_counter() - t0) / max(1, len(nets))}


# ---------------------------------------------------------------- G7 delay

def run_delay(pdata, make, spec, eng, contracts, cfg) -> dict:
    """The strategy with every signal sent g7_delay_bars bars late, normal costs."""
    strat = DelayedSignals(make(None), int(cfg["gates"]["g7_delay_bars"]))
    t, _ = backtest(pdata, strat, spec, eng)
    return {**metrics(t, contracts), "bars": strat.bars,
            "dropped": strat.dropped_total(), "released": strat.released}


# ---------------------------------------------------------------- G8 concentration

def concentration(trades: pd.DataFrame, contracts: int, share: float) -> dict:
    """Net without the best ceil(share x n) trades, and without the best
    calendar year (highest net $). Dollar figures scaled to `contracts`."""
    n = len(trades)
    k = math.ceil(round(share * n, 9)) if n else 0
    pnl = trades["net_pnl"].to_numpy(dtype=float) if n else np.array([])
    top = np.sort(pnl)[::-1][:k]
    net_wo_best = float(pnl.sum() - top.sum()) * contracts
    by_year = (trades.groupby(trades["session_date"].dt.year)["net_pnl"].sum()
               if n else pd.Series(dtype=float))
    if len(by_year):
        best_year = int(by_year.idxmax())       # first best on ties
        best_year_net = float(by_year.loc[best_year]) * contracts
        net_wo_year = float(by_year.drop(best_year).sum()) * contracts
    else:
        best_year, best_year_net, net_wo_year = None, 0.0, 0.0
    return {"n": n, "k": k, "share": share, "net_wo_best": net_wo_best,
            "best_trades_net": float(top.sum()) * contracts,
            "best_year": best_year, "best_year_net": best_year_net,
            "net_wo_best_year": net_wo_year,
            "years": {int(y): float(v) * contracts for y, v in by_year.items()}}


# ---------------------------------------------------------------- G9 bootstrap CI

def daily_ci(daily_net, contracts: int, cfg: dict) -> dict:
    """Moving-block bootstrap (defaults.block, defaults.bootstrap_seed) of the
    mean daily net: `resamples` paths as long as the series; two-sided `ci`."""
    x = np.asarray(daily_net, dtype=float) * contracts
    g9, d = cfg["gates"]["g9"], cfg["defaults"]
    ci = float(g9["ci"])
    tail = round(50 * (1 - ci), 10)
    out = {"n": len(x), "mean": float(x.mean()) if len(x) else 0.0,
           "ci": ci, "resamples": int(g9["resamples"]), "block": int(d["block"]),
           "seed": int(d["bootstrap_seed"]), "low": None, "high": None}
    if len(x) < out["block"] or len(x) == 0:
        return out
    idx = ts.make_paths(len(x), out["resamples"], len(x), out["block"], out["seed"])
    means = x[idx].mean(axis=1)
    out["low"], out["high"] = (float(v) for v in np.percentile(means, [tail, 100 - tail]))
    return out


# ---------------------------------------------------------------- regime breakdown

def session_closes(prep: bt.Prepared) -> tuple:
    """(dates, raw close, offset) per session: the close of the last bar that
    opens before the session's cutoff (15:00 CT, or the early-close cutoff).
    Read-only use of prepare() output; NaN when no such bar."""
    A, n = prep.arrays["close"], len(prep.dates)
    closes, offs = np.full(n, np.nan), np.full(n, np.nan)
    for s, (a, e, cut) in enumerate(zip(prep.starts, prep.ends, prep.cutoff_ct)):
        so = (prep.ct_min[a:e].astype(int) - SESSION_OPEN_CT) % 1440
        hit = np.flatnonzero(so < session_offset(cut))
        if len(hit):
            j = a + int(hit[-1])
            closes[s], offs[s] = A[j], prep.offset[j]
    return [pd.Timestamp(x) for x in prep.dates], closes, offs


def session_vol(closes, offsets, lookback: int) -> np.ndarray:
    """vol[d] = std (ddof=1) of the log returns of sessions d-lookback..d-1.
    Return of session d = log(close_d / (close_{d-1} + off_{d-1} - off_d)):
    the previous close in session d's contract, so a roll is not a move.
    Uses nothing after session d-1's close. NaN without `lookback` returns."""
    c, o = np.asarray(closes, float), np.asarray(offsets, float)
    r = np.full(len(c), np.nan)
    if len(c) > 1:
        r[1:] = np.log(c[1:] / (c[:-1] + o[:-1] - o[1:]))
    return pd.Series(r).rolling(lookback, min_periods=lookback).std(ddof=1
                                                                   ).shift(1).to_numpy()


def vol_buckets(vol, buckets: int) -> tuple:
    """(cut points, bucket per day). Cut points are quantiles i/buckets over
    the finite values; bucket = number of cut points strictly below the vol
    (vol <= q1 -> 0). NaN vol -> -1 (unknown)."""
    v = np.asarray(vol, float)
    fin = v[np.isfinite(v)]
    if not len(fin):
        return np.array([]), np.full(len(v), -1)
    cuts = np.quantile(fin, [i / buckets for i in range(1, buckets)])
    b = np.where(np.isfinite(v), np.searchsorted(cuts, v, side="left"), -1)
    return cuts, b


def _group_rows(trades: pd.DataFrame, key_days: pd.Series, key_trades: pd.Series,
                contracts: int) -> list:
    """One row per key of the days (days with no trades still get a row)."""
    rows = []
    for k in sorted(set(key_days.tolist())):
        t = trades[(key_trades == k).to_numpy()]
        m = metrics(t, contracts)
        rows.append({"key": k, "days": int((key_days == k).sum()), "n": m["n"],
                     "net": m["net"], "exp_r": m["exp_r"]})
    return rows


def regime_breakdown(pdata: PeriodData, trades: pd.DataFrame, daily: pd.DataFrame,
                     contracts: int, cfg: dict) -> dict:
    """Report only: net, trades, expectancy R per calendar year and per
    volatility bucket of the market's own prior-session realised vol."""
    rg = cfg["gates"]["regime"]
    dates, closes, offs = session_closes(pdata.prep)
    vol = pd.Series(session_vol(closes, offs, int(rg["vol_lookback_sessions"])),
                    index=dates)
    days = pd.to_datetime(daily["session_date"]).reset_index(drop=True)
    dv = vol.reindex(days).to_numpy()
    cuts, b = vol_buckets(dv, int(rg["buckets"]))
    bucket_of = dict(zip(days, b.tolist()))
    tdays = pd.to_datetime(trades["session_date"].reset_index(drop=True))
    by_year = _group_rows(trades, days.dt.year, tdays.dt.year, contracts)
    by_vol = _group_rows(trades, pd.Series(b), tdays.map(bucket_of), contracts)
    ann = math.sqrt(252)
    for r in by_vol:
        sel = dv[b == r["key"]]
        r["vol_lo"] = float(np.min(sel)) * ann if r["key"] >= 0 else None
        r["vol_hi"] = float(np.max(sel)) * ann if r["key"] >= 0 else None
    return {"by_year": by_year, "by_vol": by_vol,
            "cuts_ann": [float(c) * ann for c in cuts],
            "lookback": int(rg["vol_lookback_sessions"]), "buckets": int(rg["buckets"])}


# ---------------------------------------------------------------- gates

def evaluate_gates(R: dict, cfg: dict) -> dict:
    """Pure function of the collected numbers and config thresholds."""
    g = cfg["gates"]
    base, gates = R["base"], {}

    def put(name, ok, detail):
        gates[name] = {"status": "N/A" if ok is None else ("PASS" if ok else "FAIL"),
                       "detail": detail}
    put("G0", base["n"] >= g["g0_min_trades"],
        f"{base['n']} trades (need >= {g['g0_min_trades']})")
    put("G1", base["net"] > 0 and base["exp_r"] > 0,
        f"net ${base['net']:,.0f}, expectancy {base['exp_r']:+.3f}R")
    if R.get("p") is None:
        put("G2", False, "no null (no trades)")
    else:
        put("G2", R["p"]["net"] < R["alpha_used"],
            f"p(net) = {R['p']['net']:.4f} vs alpha used {R['alpha_used']:.4f} "
            f"(raw {R['alpha_raw']:.2f}, family runs {R['family_runs']})")
    st = R["stress"]
    put("G3", st["net"] > 0,
        f"net ${st['net']:,.0f} at {g['g3']['slippage_ticks']} ticks slippage, "
        f"fees x{g['g3']['fee_multiplier']}")
    s = R["sens"]
    if s["base_net"] <= 0:
        put("G4", False, f"base net ${s['base_net']:,.0f} <= 0")
    elif not s["rows"]:
        put("G4", False, "no valid variations")
    else:
        ok = (s["share_profitable"] >= g["g4"]["min_share_profitable"]
              and not s["any_below_floor"])
        w = s["worst"]
        put("G4", ok, f"{s['share_profitable']:.0%} profitable "
            f"(need >= {g['g4']['min_share_profitable']:.0%}); worst "
            f"{w['param']} {w['step']:+.0%} = ${w['net']:,.0f} vs floor ${s['floor']:,.0f}")
    if R.get("null") is None or R.get("ts") is None:
        put("G5", False, "no null")
    else:
        pct = g["g5_null_percentile"]
        n_net = float(np.percentile(R["null"]["ts_net"], pct))
        n_pass = float(np.percentile(R["null"]["ts_pass"], pct))
        t = R["ts"]
        ok = t["exp_net"] > 0 and t["exp_net"] > n_net and t["pass_pct"] > n_pass
        put("G5", ok, f"exp net/attempt ${t['exp_net']:+.0f} (null p{pct} "
            f"${n_net:+.0f}); pass {t['pass_pct']:.1f}% (null p{pct} {n_pass:.1f}%)")
    wf = R.get("wf")
    put("G6", None if wf is None else wf["net"] > 0,
        "n/a: no parameter grid" if wf is None else
        f"joined out-of-sample net ${wf['net']:,.0f} over {wf['n']} trades")
    dl = R.get("delay")
    if dl is None:
        put("G7", False, "no delay run")
    else:
        put("G7", dl["net"] > 0,
            f"net ${dl['net']:,.0f} with signals {dl['bars']} bar(s) late "
            f"({dl['n']} trades, {dl['exp_r']:+.3f}R; base ${base['net']:,.0f}, "
            f"{base['n']} trades)")
    c = R.get("conc")
    if c is None or c["n"] == 0:
        put("G8", False, "no trades")
    else:
        put("G8", c["net_wo_best"] > 0 and c["net_wo_best_year"] > 0,
            f"net ${c['net_wo_best']:,.0f} without best {c['k']} trades "
            f"({c['share']:.0%}); ${c['net_wo_best_year']:,.0f} without best "
            f"year {c['best_year']}")
    ci = R.get("ci")
    if ci is None or ci["low"] is None:
        put("G9", False, "too few sessions for the bootstrap")
    else:
        put("G9", ci["low"] > 0,
            f"mean daily net ${ci['mean']:,.2f}, {ci['ci']:.0%} CI "
            f"[${ci['low']:,.2f}, ${ci['high']:,.2f}] (moving-block, block {ci['block']})")
    # ---- validator 1.2.0
    d = R.get("dsr")
    if d is None:
        put("G10", False, "deflated Sharpe not computed")
    elif d["prob"] is None or not math.isfinite(d["prob"]):
        put("G10", False, d.get("reason") or "deflated Sharpe undefined")
    else:
        need = float(g["g10"]["min_prob"])
        put("G10", d["prob"] >= need,
            f"DSR {d['prob']:.3f} (need >= {need:.2f}); Sharpe {d['sr']:.2f} vs SR0 "
            f"{d['sr0']:.2f}; trials ({d['mode']}) raw {d['n_raw']}, effective {d['n_eff']}")
    pb = None if wf is None else wf.get("pbo")
    if wf is None or pb is None:
        put("G11", None, "n/a: single-rule strategy (no parameter grid)")
    elif "error" in pb:
        put("G11", False, f"PBO not computable: {pb['error']}")
    else:
        mx = float(g["g11"]["max_pbo"])
        put("G11", pb["pbo"] <= mx,
            f"PBO {pb['pbo']:.3f} (need <= {mx:.2f}) over {pb['n_variants']} dev grid "
            f"points, {pb['n_combos']:,} splits; degradation slope {pb['slope']:+.2f}")
    sh = R.get("shuffle")
    if sh is None or not sh["kinds"]:
        put("G12", False, "no shuffled runs")
    else:
        parts = [f"{k}: p{sh['percentile']:.0f} ${v['p']:,.0f}" for k, v in sh["kinds"].items()]
        put("G12", all(base["net"] > v["p"] for v in sh["kinds"].values()),
            f"net ${base['net']:,.0f} vs shuffled ({sh['mode']}) " + "; ".join(parts))
    nz = R.get("noise")
    if nz is None or not nz["nets"]:
        put("G13", False, "no noise runs")
    else:
        floor = nz["share"] * base["net"]
        put("G13", nz["median"] > 0 and nz["median"] >= floor,
            f"median net ${nz['median']:,.0f} over {len(nz['nets'])} seeds of "
            f"+-{nz['ticks']} tick noise (need > 0 and >= {nz['share']:.0%} of real "
            f"${base['net']:,.0f})")
    if gates["G0"]["status"] == "FAIL":
        verdict = "INSUFFICIENT EVIDENCE"
    elif all(gates[k]["status"] in ("PASS", "N/A") for k in
             ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9",
              "G10", "G11", "G12", "G13")):
        verdict = "PASS"
    else:
        verdict = "FAIL"
    return {"gates": gates, "verdict": verdict}


# ---------------------------------------------------------------- validate + report

def other_market(market: str) -> str:
    return "es" if market == "nq" else "nq"


def default_spec(market: str) -> bt.ContractSpec:
    return bt.load_contract(bt.load_yaml("contracts.yaml")["default_contract"][market])


def validate(entry: dict, market: str, cfg: dict, *, contracts: int | None = None,
             null_seeds: int | None = None, null_seed_start: int | None = None,
             boot_paths: int | None = None, dll: bool | None = None,
             loader=None, factory=None, spec: bt.ContractSpec | None = None,
             eng: bt.EngineConfig | None = None, rules: ts.Rules | None = None,
             runs_path: Path | None = None, other: bool = True, log=print,
             ledger: "trials.Ledger | None" = None) -> dict:
    """Run the whole exam. Returns the collected numbers plus the gate table."""
    t0 = time.perf_counter()
    ledger = ledger or trials.Ledger.at(ROOT)
    d = cfg["defaults"]
    contracts = contracts or d["contracts"]
    null_seeds = d["null_seeds"] if null_seeds is None else null_seeds
    null_seed_start = d["null_seed_start"] if null_seed_start is None else null_seed_start
    boot_paths = boot_paths or d["null_bootstrap_paths"]
    dll = d["dll"] if dll is None else dll
    eng = eng or bt.default_engine_config()
    rules = rules or ts.load_rules()
    check_periods(cfg, eng.holdout_start)
    if market not in entry["markets"].split(","):
        raise RegistryError(f"{entry['strategy_id']} is registered for "
                            f"{entry['markets']}, not {market}")
    spec = spec or default_spec(market)
    make = factory or (lambda ov: make_strategy(entry, ov))
    check_matches(entry, make(None))

    log(f"[{market}] loading validation period")
    pdata = load_period(market, "validation", cfg, eng, loader)
    trades, daily = backtest(pdata, make(None), spec, eng)
    base = metrics(trades, contracts)
    idx = bootstrap_paths(len(daily), cfg, boot_paths)
    ts_base = topstep_metrics(daily, contracts, idx, rules, cfg, dll)

    R = {"strategy_id": entry["strategy_id"], "family": entry["family"],
         "version": entry["version"], "market": market, "period": "validation",
         "contracts": contracts, "dll": dll, "null_seeds": null_seeds,
         "null_seed_start": null_seed_start, "boot_paths": boot_paths,
         "base": base, "ts": ts_base, "sessions": len(daily),
         "contract": spec.name, "null": None, "p": None, "var": None}
    if len(trades):
        log(f"[{market}] matched null x{null_seeds}")
        nl = run_null(pdata, trades, daily, spec, eng, contracts, rules, cfg,
                      idx, null_seeds, null_seed_start, dll, log)
        R["null"] = nl
        R["var"] = variance_diagnostic(
            trade_stats(trades, daily), nl["stats"],
            cfg["gates"]["variance_ratio_warn"])
        R["p"] = {"net": p_value(base["net"], nl["net"]),
                  "exp_r": p_value(base["exp_r"], nl["exp_r"]),
                  "pf": p_value(base["pf"], nl["pf"]),
                  "ts_pass": p_value(ts_base["pass_pct"], nl["ts_pass"]),
                  "ts_net": p_value(ts_base["exp_net"], nl["ts_net"])}
    log(f"[{market}] cost stress")
    R["stress"] = run_stress(pdata, make, spec, eng, contracts, cfg)
    log(f"[{market}] sensitivity")
    R["sens"] = run_sensitivity(pdata, entry, make, spec, eng, contracts, cfg,
                                base["net1"])
    grid = json.loads(entry["param_grid"]) if entry["param_grid"] else None
    R["wf"] = None
    if grid:
        log(f"[{market}] walk-forward")
        dev = load_period(market, "development", cfg, eng, loader)
        R["wf"] = run_walk_forward(grid, dev, make, spec, eng, contracts, cfg)
    log(f"[{market}] delay, concentration, bootstrap CI, regimes")
    R["delay"] = run_delay(pdata, make, spec, eng, contracts, cfg)
    R["conc"] = concentration(trades, contracts,
                              float(cfg["gates"]["g8"]["drop_best_trades_share"]))
    R["ci"] = daily_ci(daily["net_pnl"].to_numpy(), contracts, cfg)
    R["regime"] = regime_breakdown(pdata, trades, daily, contracts, cfg)
    ancestors = trials.parse_ancestors(entry.get("ancestors"))
    log(f"[{market}] deflated Sharpe (trial ledger)")
    R["daily"], R["ledger"], R["ancestors"] = daily, ledger, ancestors
    gmode = cfg["gates"]["g10"]["count"]
    R["dsr"] = dsr_block(daily, entry["family"], ancestors, cfg, ledger, gmode)
    R["dsr_other"] = dsr_block(daily, entry["family"], ancestors, cfg, ledger,
                               "all" if gmode == "family" else "family")
    smode = entry.get("shuffle_mode") or "intraday"
    log(f"[{market}] shuffled data ({smode}) and price noise")
    R["shuffle"] = run_shuffle(pdata, make, spec, eng, contracts, cfg, smode)
    R["noise"] = run_noise(pdata, make, spec, eng, contracts, cfg)
    R["other"] = None
    if other:
        om = other_market(market)
        log(f"[{om}] advisory run")
        ospec = default_spec(om)
        opd = load_period(om, "validation", cfg, eng, loader)
        ot, _ = backtest(opd, make(None), ospec, eng)
        R["other"] = {"market": om, "contract": ospec.name,
                      **metrics(ot, contracts)}
    R["family_runs"] = family_validation_runs(entry["family"], runs_path) + 1
    R["alpha_raw"] = float(cfg["gates"]["g2_alpha"])
    R["alpha_used"] = alpha_used(cfg, R["family_runs"])
    R["min_p"] = 1 / (1 + null_seeds) if null_seeds else None
    R.update(evaluate_gates(R, cfg))
    R["runtime_s"] = time.perf_counter() - t0
    return R


def render_report(R: dict, cfg: dict) -> str:
    g, b = cfg["gates"], R["base"]
    L = [f"# Validation: {R['strategy_id']} on {R['market']} ({R['contract']}), "
         f"{R['period']} period", "",
         f"Run {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC | validator "
         f"{VERSION} | {R['contracts']} contracts | {R['sessions']} sessions | "
         f"null seeds {R['null_seed_start']}..{R['null_seed_start'] + R['null_seeds'] - 1}"
         f" | {R['boot_paths']} bootstrap paths per run | DLL "
         f"{'on' if R['dll'] else 'off'}", "",
         f"## Verdict: {R['verdict']}", ""]
    if R["family_runs"] > cfg["family_warn_after_runs"]:
        L += [f"**WARNING: family `{R['family']}` has had {R['family_runs']} "
              f"validation runs (more than {cfg['family_warn_after_runs']}). "
              "Every extra look makes a lucky pass more likely.**", ""]
    if R["null"] and R["null"]["realised_ratio"] < g["null_realised_min_ratio"]:
        L += [f"**WARNING: the null realised only {R['null']['realised_ratio']:.0%} "
              f"of the strategy's trade count (below {g['null_realised_min_ratio']:.0%}).**", ""]
    if R.get("var") and R["var"]["warning"]:
        L += [f"**WARNING: {R['var']['warning']}.**", ""]
    if R["min_p"] is not None and R["alpha_used"] < R["min_p"]:
        L += [f"**WARNING: alpha used ({R['alpha_used']:.4f}) is below the smallest "
              f"p-value {R['null_seeds']} null runs can give ({R['min_p']:.4f}): "
              "G2 cannot pass. Use more null seeds.**", ""]
    L += ["| Gate | Result | Numbers |", "|---|---|---|"]
    names = {"G0": "G0 sample", "G1": "G1 after-cost edge", "G2": "G2 beats random",
             "G3": "G3 cost stress", "G4": "G4 sensitivity",
             "G5": "G5 Topstep economics", "G6": "G6 walk-forward",
             "G7": "G7 delay", "G8": "G8 concentration", "G9": "G9 bootstrap CI",
             "G10": "G10 deflated Sharpe", "G11": "G11 overfitting (PBO)",
             "G12": "G12 shuffled data", "G13": "G13 price noise"}
    for k, v in R["gates"].items():
        L.append(f"| {names[k]} | {v['status']} | {v['detail']} |")
    L += ["", "## Strategy (validation period)", "",
          f"- trades {b['n']}, net ${b['net']:,.0f}, expectancy {b['exp_r']:+.3f}R, "
          f"profit factor {b['pf']:.2f}, win rate {b['win_rate']:.1%}",
          f"- Topstep bootstrap: pass {R['ts']['pass_pct']:.1f}%, expected net per "
          f"attempt ${R['ts']['exp_net']:+.0f}",
          f"- G2 alpha: raw {R['alpha_raw']:.2f}, used {R['alpha_used']:.4f} "
          f"({g['g2_alpha_adjust']}, family runs including this one: {R['family_runs']})"]
    if R["null"]:
        n, p = R["null"], R["p"]
        pct = g["g5_null_percentile"]
        L += ["", f"## Matched random null ({len(n['net'])} runs; realised "
              f"{n['realised_ratio']:.0%} of the target {n['target_trades']} trades)", "",
              f"| metric | strategy | null mean | null p{pct} | p-value |",
              "|---|---:|---:|---:|---:|"]
        rows = [("net $", b["net"], n["net"], p["net"]),
                ("expectancy R", b["exp_r"], n["exp_r"], p["exp_r"]),
                ("profit factor", b["pf"], n["pf"], p["pf"]),
                ("Topstep pass %", R["ts"]["pass_pct"], n["ts_pass"], p["ts_pass"]),
                ("Topstep net/attempt $", R["ts"]["exp_net"], n["ts_net"], p["ts_net"])]
        for label, sv, nv, pv in rows:
            fin = [x for x in nv if math.isfinite(x)]
            L.append(f"| {label} | {sv:,.2f} | {np.mean(fin):,.2f} | "
                     f"{np.percentile(fin, pct):,.2f} | {pv:.4f} |")
    if R.get("var"):
        sv, nv = R["var"]["strategy"], R["var"]["null"]
        mix = lambda d: ", ".join(f"{k} {v:.0%}" for k, v in d.items())  # noqa: E731
        L += ["", "## Variance diagnostic (1 contract, per-run means for the null)", "",
              "| | strategy | null |", "|---|---:|---:|",
              f"| daily P&L std $ | {sv['daily_std']:.2f} | {nv['daily_std']:.2f} |",
              f"| trade P&L std $ | {sv['trade_std']:.2f} | {nv['trade_std']:.2f} |",
              f"| mean holding minutes | {sv['mean_hold']:.1f} | {nv['mean_hold']:.1f} |",
              f"| exit mix | {mix(sv['reason_share'])} | {mix(nv['reason_share'])} |", "",
              f"Daily std ratio null/strategy: {R['var']['ratio']:.2f} "
              f"(warning outside {cfg['gates']['variance_ratio_warn'][0]}-"
              f"{cfg['gates']['variance_ratio_warn'][1]}; warning only, not a gate)."]
    st = R["stress"]
    L += ["", "## Cost stress", "",
          f"- slippage {g['g3']['slippage_ticks']} ticks, fees x{g['g3']['fee_multiplier']}: "
          f"net ${st['net']:,.0f}, expectancy {st['exp_r']:+.3f}R"]
    s = R["sens"]
    L += ["", "## Sensitivity", "", "| parameter | change | value | net $ | expectancy R |",
          "|---|---:|---:|---:|---:|"]
    for r in s["rows"]:
        L.append(f"| {r['param']} | {r['step']:+.0%} | {r['value']} | "
                 f"{r['net']:,.0f} | {r['exp_r']:+.3f} |")
    L.append(f"\n{s['share_profitable']:.0%} of {len(s['rows'])} variations profitable. "
             + (f"Dropped (same as base or duplicate): {s['dropped']}." if s["dropped"] else ""))
    if R["wf"]:
        L += ["", "## Walk-forward (development period)", "",
              "| train | test | chosen | train net $ | test net $ | test trades |",
              "|---|---|---|---:|---:|---:|"]
        for r in R["wf"]["windows"]:
            L.append(f"| {r['train']} | {r['test']} | {r['chosen']} | "
                     f"{r['train_net']:,.0f} | {r['test_net']:,.0f} | {r['test_trades']} |")
        L.append(f"\nJoined out-of-sample: net ${R['wf']['net']:,.0f}, "
                 f"{R['wf']['n']} trades, expectancy {R['wf']['exp_r']:+.3f}R.")
    else:
        L += ["", "## Walk-forward", "", "n/a: the strategy declares no parameter grid."]
    L += render_new_gates(R)
    L += render_round2(R, cfg)
    if R["other"]:
        o = R["other"]
        L += ["", f"## Advisory: {o['market']} ({o['contract']}), same period (not a gate)",
              "", f"- trades {o['n']}, net ${o['net']:,.0f}, expectancy "
              f"{o['exp_r']:+.3f}R, profit factor {o['pf']:.2f}"]
    L += ["", f"Runtime {R['runtime_s']:.0f}s. Holdout (2023+) not loaded."]
    return "\n".join(L) + "\n"


def render_new_gates(R: dict) -> list:
    """Report sections for G7, G8, G9 and the regime breakdown (validator 1.1.0)."""
    L, b = [], R["base"]
    dl = R.get("delay")
    if dl:
        L += ["", f"## G7 delay (every signal {dl['bars']} bar(s) late, normal costs)", "",
              "| run | trades | net $ | expectancy R |", "|---|---:|---:|---:|",
              f"| base | {b['n']} | {b['net']:,.0f} | {b['exp_r']:+.3f} |",
              f"| delayed | {dl['n']} | {dl['net']:,.0f} | {dl['exp_r']:+.3f} |", "",
              f"Signals dropped at session ends: {dl['dropped']}."]
    c = R.get("conc")
    if c:
        L += ["", "## G8 profit concentration", "",
              f"- net without the best {c['k']} of {c['n']} trades "
              f"({c['share']:.0%}, rounded up): ${c['net_wo_best']:,.0f} "
              f"(those trades made ${c['best_trades_net']:,.0f})",
              f"- best year {c['best_year']} (${c['best_year_net']:,.0f}); net without it: "
              f"${c['net_wo_best_year']:,.0f}"]
    ci = R.get("ci")
    if ci:
        rng = ("n/a (too few sessions)" if ci["low"] is None else
               f"[${ci['low']:,.2f}, ${ci['high']:,.2f}]")
        L += ["", "## G9 bootstrap confidence interval of mean daily net", "",
              f"- moving-block bootstrap, block {ci['block']}, seed {ci['seed']}, "
              f"{ci['resamples']:,} resamples of {ci['n']} sessions (no-trade days = $0)",
              f"- mean daily net ${ci['mean']:,.2f}; {ci['ci']:.0%} interval {rng}"]
    rg = R.get("regime")
    if rg:
        L += ["", "## Regime breakdown (report only, not a gate)", "",
              "| year | days | trades | net $ | expectancy R |", "|---|---:|---:|---:|---:|"]
        for r in rg["by_year"]:
            L.append(f"| {r['key']} | {r['days']} | {r['n']} | {r['net']:,.0f} | "
                     f"{r['exp_r']:+.3f} |")
        L += ["", f"Volatility = std of the previous {rg['lookback']} sessions' log returns "
              "of the adjusted cutoff close (annualised x sqrt(252)); "
              f"{rg['buckets']} buckets, cut points over the validation days: "
              + ", ".join(f"{x:.1%}" for x in rg["cuts_ann"]) + ".", "",
              "| vol bucket | vol range | days | trades | net $ | expectancy R |",
              "|---|---|---:|---:|---:|---:|"]
        for r in rg["by_vol"]:
            name = "unknown" if r["key"] < 0 else f"{r['key'] + 1} of {rg['buckets']}"
            vr = ("" if r["vol_lo"] is None else
                  f"{r['vol_lo']:.1%} - {r['vol_hi']:.1%}")
            L.append(f"| {name} | {vr} | {r['days']} | {r['n']} | {r['net']:,.0f} | "
                     f"{r['exp_r']:+.3f} |")
    return L


def _fmt(x, spec=".3f"):
    return "n/a" if x is None or (isinstance(x, float) and not math.isfinite(x)) else format(x, spec)


def render_round2(R: dict, cfg: dict) -> list:
    """Report sections for G10-G13 (validator 1.2.0)."""
    L, b = [], R["base"]
    d, o = R.get("dsr"), R.get("dsr_other")
    if d:
        L += ["", "## G10 deflated Sharpe ratio (Bailey and Lopez de Prado 2014)", "",
              f"Validation daily net: {d['n_days']} sessions, Sharpe {_fmt(d['sr'], '.2f')} "
              f"(annualised), skew {_fmt(d['skew'], '.2f')}, kurtosis {_fmt(d['kurt'], '.2f')}. "
              "This exam counts as one more trial.", "",
              "| trials counted | raw N | effective N | with daily series | with Sharpe | "
              "V(Sharpe) | SR0 | DSR |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for x, tag in ((d, "gate"), (o, "shown only")):
            if x:
                L.append(f"| {x['mode']} ({tag}) | {x['n_raw']} | {x['n_eff']} | "
                         f"{x['n_with_series']} | {x['n_sharpes']} | {_fmt(x['var'])} | "
                         f"{_fmt(x['sr0'], '.2f')} | {_fmt(x['prob'])} |")
        g = cfg["gates"]["g10"]
        L += ["", f"Effective N: average-linkage clusters of daily net correlation, cut at "
              f"rho {g['cluster_corr']} (pairs with < {g['min_overlap_days']} common sessions "
              "uncorrelated; trials without a series are their own cluster). The formula uses "
              "the effective N; counted N = 1 is a plain probabilistic Sharpe (SR0 = 0)."
              + (f" Ancestors: {', '.join(R['ancestors'])}." if R.get("ancestors") else "")]
        for x in (d, o):
            if x and x.get("reason"):
                L.append(f"- {x['mode']}: {x['reason']}")
    wf = R.get("wf")
    pb = None if wf is None else wf.get("pbo")
    L += ["", "## G11 probability of backtest overfitting (CSCV, development grid)", ""]
    if pb is None:
        L.append("n/a: single-rule strategy (no parameter grid to select from).")
    elif "error" in pb:
        L.append(f"Not computable: {pb['error']}.")
    else:
        q = pb["logit_q"]
        L += [f"- {pb['n_variants']} grid points x {pb['n_obs']} development sessions, "
              f"{pb['blocks']} blocks, {pb['n_combos']:,} in/out-of-sample splits",
              f"- PBO {pb['pbo']:.3f}; logit of the IS-best point's OOS rank: p10 {q[0]:+.2f}, "
              f"p25 {q[1]:+.2f}, median {q[2]:+.2f}, p75 {q[3]:+.2f}, p90 {q[4]:+.2f}",
              f"- degradation: OOS Sharpe = {pb['intercept']:+.4f} {pb['slope']:+.3f} x IS Sharpe "
              "(daily units)"]
    sh = R.get("shuffle")
    if sh:
        L += ["", f"## G12 shuffled data (mode {sh['mode']})", "",
              "| shuffle | seeds | mean net $ | p" + f"{sh['percentile']:.0f} net $ | real net $ | "
              "s per seed |", "|---|---:|---:|---:|---:|---:|"]
        for k, v in sh["kinds"].items():
            L.append(f"| {k} | {len(v['nets'])} | {v['mean']:,.0f} | {v['p']:,.0f} | "
                     f"{b['net']:,.0f} | {v['sec_per_seed']:.1f} |")
        L += ["", "intraday: bars 2..n of each session permuted (open, close and bar moves kept, "
              "timing destroyed). sessions: whole sessions permuted in order and re-based "
              "(day-to-day structure destroyed)."]
    nz = R.get("noise")
    if nz:
        L += ["", f"## G13 price noise (+-{nz['ticks']} tick on every O, H, L, C)", "",
              f"- {len(nz['nets'])} seeds: median net ${nz['median']:,.0f}, min "
              f"${min(nz['nets']):,.0f}, max ${max(nz['nets']):,.0f}; real net ${b['net']:,.0f}",
              f"- {nz['sec_per_seed']:.1f} s per seed"]
    return L


def write_outputs(R: dict, cfg: dict, report_dir: Path | None = None,
                  runs_path: Path | None = None) -> Path:
    report_dir = report_dir or REPORT_DIR
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc)
    path = report_dir / (f"{R['strategy_id']}_{R['market']}_{R['period']}_"
                         f"{stamp:%Y-%m-%d}.md")
    if path.exists():                       # append-only: never overwrite
        path = path.with_name(path.stem + f"_{stamp:%H%M%S}.md")
    path.write_text(render_report(R, cfg), encoding="utf-8")
    commit, dirty = bt.git_state()
    gates, b, n = R["gates"], R["base"], R["null"]
    row = {
        "validation_id": f"{R['strategy_id']}_{R['market']}_{stamp:%Y%m%d-%H%M%S}",
        "run_utc": stamp.isoformat(timespec="seconds"),
        "strategy_id": R["strategy_id"], "family": R["family"],
        "version": R["version"], "market": R["market"], "period": R["period"],
        "contracts": R["contracts"], "dll": R["dll"],
        "null_seeds": R["null_seeds"], "null_seed_start": R["null_seed_start"],
        "boot_paths": R["boot_paths"], "trades": b["n"],
        "net_usd": round(b["net"], 2), "expectancy_r": round(b["exp_r"], 4),
        "profit_factor": round(b["pf"], 4) if math.isfinite(b["pf"]) else "inf",
        "p_net": "" if R["p"] is None else round(R["p"]["net"], 4),
        "alpha_raw": R["alpha_raw"], "alpha_used": round(R["alpha_used"], 5),
        "family_runs": R["family_runs"],
        **{k: gates[k]["status"] for k in gates},
        "verdict": R["verdict"], "ts_exp_net": round(R["ts"]["exp_net"], 2),
        "ts_pass_pct": round(R["ts"]["pass_pct"], 2),
        "null_ts_exp_net_p95": "" if n is None else round(float(np.percentile(
            n["ts_net"], cfg["gates"]["g5_null_percentile"])), 2),
        "null_ts_pass_p95": "" if n is None else round(float(np.percentile(
            n["ts_pass"], cfg["gates"]["g5_null_percentile"])), 2),
        "null_realised_ratio": "" if n is None else round(n["realised_ratio"], 3),
        "runtime_s": round(R["runtime_s"], 1), "validator_version": VERSION,
        "code_commit": commit, "code_dirty": dirty,
        "report": path.name,
        **({} if not R.get("var") else {
            "strat_daily_std": round(R["var"]["strategy"]["daily_std"], 3),
            "null_daily_std": round(R["var"]["null"]["daily_std"], 3),
            "daily_std_ratio": round(R["var"]["ratio"], 3),
            "strat_hold_min": round(R["var"]["strategy"]["mean_hold"], 2),
            "null_hold_min": round(R["var"]["null"]["mean_hold"], 2),
            "var_warning": R["var"]["warning"] is not None}),
        **({} if not R.get("delay") else {"delay_net": round(R["delay"]["net"], 2)}),
        **({} if not R.get("conc") else {
            "net_wo_best5pct": round(R["conc"]["net_wo_best"], 2),
            "net_wo_best_year": round(R["conc"]["net_wo_best_year"], 2),
            "best_year": "" if R["conc"]["best_year"] is None else R["conc"]["best_year"]}),
        **({} if not R.get("ci") or R["ci"]["low"] is None else {
            "ci_low": round(R["ci"]["low"], 2), "ci_high": round(R["ci"]["high"], 2)}),
        **_round2_fields(R),
    }
    _append_row(runs_path or RUNS_CSV, RUN_FIELDS, row)
    if R.get("ledger") is not None and R.get("daily") is not None:
        R["ledger"].record(
            trial_id=row["validation_id"], script="research/validation.py",
            family=R["family"], variant=R["strategy_id"], params=None,
            market=R["market"], daily=R["daily"], n_trades=b["n"],
            net=float(R["daily"]["net_pnl"].sum()),
            code_commit=commit + ("-dirty" if dirty else ""), exam_look=True,
            run_utc=row["run_utc"])
    return path


def _round2_fields(R: dict) -> dict:
    def r(x, nd=4):
        return "" if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(x, nd)
    out = {}
    d, o = R.get("dsr"), R.get("dsr_other")
    if d:
        out.update(dsr_prob=r(d["prob"]), dsr_sr=r(d["sr"]), dsr_sr0=r(d["sr0"]),
                   trials_raw=d["n_raw"], trials_eff=d["n_eff"])
    if o:
        key = "all" if o["mode"] == "all" else None
        if key:
            out.update(dsr_prob_all=r(o["prob"]), trials_all_raw=o["n_raw"],
                       trials_all_eff=o["n_eff"])
        elif d:            # gate counted all: the "all" columns hold the gate's numbers
            out.update(dsr_prob_all=r(d["prob"]), trials_all_raw=d["n_raw"],
                       trials_all_eff=d["n_eff"])
    pb = (R.get("wf") or {}).get("pbo")
    if pb and "error" not in pb:
        out.update(pbo=r(pb["pbo"]), pbo_slope=r(pb["slope"]))
    sh = R.get("shuffle")
    if sh and sh["kinds"]:
        out.update(shuffle_mode=sh["mode"], shuffle_net_p95=";".join(
            f"{k}:{v['p']:.2f}" for k, v in sh["kinds"].items()))
    nz = R.get("noise")
    if nz and nz["nets"]:
        out["noise_net_median"] = round(nz["median"], 2)
    return out


def gate_table(R: dict) -> str:
    lines = [f"{R['strategy_id']} | {R['market']}/{R['contract']} | "
             f"{R['contracts']} micros | trades {R['base']['n']} | verdict {R['verdict']}"]
    for k, v in R["gates"].items():
        lines.append(f"  {k} {v['status']:<4} {v['detail']}")
    if R["null"] and R["null"]["realised_ratio"] < 0.9:
        lines.append("  WARNING null realised < 90% of the strategy's trade count")
    if R.get("var") and R["var"]["warning"]:
        lines.append(f"  WARNING {R['var']['warning']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- cli

def _params(items: list) -> dict:
    out = {}
    for kv in items:
        k, v = kv.split("=", 1)
        out[k] = ast.literal_eval(v)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register")
    r.add_argument("--strategy", required=True, help="module in strategies/")
    r.add_argument("--param", action="append", default=[], help="k=v for the constructor")
    r.add_argument("--hypothesis", required=True)
    r.add_argument("--markets", required=True, help="e.g. nq,es")
    r.add_argument("--sens", action="append", default=[], help="name:type:min:max")
    r.add_argument("--grid", help="JSON {param: [values]} (default: strategy.param_grid())")
    r.add_argument("--ancestors", default="",
                   help="comma-separated families whose trials also count for G10")
    r.add_argument("--shuffle-mode", choices=SHUFFLE_MODES, default="intraday",
                   help="G12: intraday (timing inside the session matters), sessions "
                        "(session-long holds), both")
    r.add_argument("--no-export", action="store_true",
                   help="do not refresh journal/strategy_results.xlsx")
    v = sub.add_parser("run")
    v.add_argument("--no-export", action="store_true",
                   help="do not refresh journal/strategy_results.xlsx")
    v.add_argument("--id", required=True)
    v.add_argument("--market", required=True, choices=MARKETS)
    v.add_argument("--contracts", type=int)
    v.add_argument("--null-seeds", type=int)
    v.add_argument("--null-seed-start", type=int)
    v.add_argument("--boot-paths", type=int)
    v.add_argument("--dll", choices=["off", "on"])
    v.add_argument("--no-other", action="store_true")
    v.add_argument("--no-write", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "register":
        strat = bt.load_strategy(a.strategy, None, _params(a.param))
        sens = {}
        for item in a.sens:
            name, typ, lo, hi = item.split(":")
            cast = int if typ == "int" else float
            sens[name] = {"type": typ, "min": cast(lo), "max": cast(hi)}
        sid = register(strat, a.strategy, a.hypothesis, a.markets.split(","),
                       sens, json.loads(a.grid) if a.grid else None,
                       ancestors=trials.parse_ancestors(a.ancestors),
                       shuffle_mode=a.shuffle_mode)
        print(f"registered {sid}")
        if not a.no_export:
            refresh_workbook()
        return 0

    cfg = load_vconfig()
    entry = lookup(a.id)
    R = validate(entry, a.market, cfg, contracts=a.contracts,
                 null_seeds=a.null_seeds, null_seed_start=a.null_seed_start,
                 boot_paths=a.boot_paths,
                 dll=None if a.dll is None else a.dll == "on",
                 other=not a.no_other)
    print(gate_table(R))
    if not a.no_write:
        path = write_outputs(R, cfg)
        print(f"report: {path}")
    print(f"runtime {R['runtime_s']:.0f}s")
    if not a.no_write and not a.no_export:
        refresh_workbook()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
