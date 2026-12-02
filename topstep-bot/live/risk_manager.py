"""The final say on every order (Step 8).

check(request, state, cfg) is a PURE function: no clock, no broker, no files.
The bot assembles `state` and passes the answer to the executor; the executor
refuses anything that is not an Approved. Rules come from config/risk.yaml and
config/topstep_50k.yaml. A None limit switches that rule off (tests only).

Exit orders (flat signals, forced exits) are always approved: the risk manager
never blocks a way out of a position.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class RiskConfig:
    max_daily_loss: Optional[float]
    mll_buffer: Optional[float]
    mll_flatten_distance: Optional[float]
    max_contracts: Optional[int]
    max_trades_per_day: Optional[int]
    max_consecutive_losses: Optional[int]
    flatten_time_ct: str
    max_data_age_seconds: Optional[float]
    stop_confirm_seconds: float
    reconcile_seconds: float


def load_risk_config(path: Path | None = None) -> RiskConfig:
    with open(path or ROOT / "config" / "risk.yaml", encoding="utf-8") as f:
        c = yaml.safe_load(f)
    return RiskConfig(
        max_daily_loss=c["max_daily_loss"],
        mll_buffer=c["mll_buffer"],
        mll_flatten_distance=c["mll_flatten_distance"],
        max_contracts=c["max_contracts"],
        max_trades_per_day=c["max_trades_per_day"],
        max_consecutive_losses=c["stop_trading_after_consecutive_losses"],
        flatten_time_ct=str(c["flatten_time_ct"]),
        max_data_age_seconds=c["max_data_age_seconds"],
        stop_confirm_seconds=float(c["stop_confirm_seconds"]),
        reconcile_seconds=float(c["reconcile_seconds"]),
    )


def relaxed(cfg: RiskConfig) -> RiskConfig:
    """Every limit off, flatten time kept: for parity tests with the backtester."""
    return RiskConfig(None, None, None, None, None, None, cfg.flatten_time_ct,
                      None, cfg.stop_confirm_seconds, cfg.reconcile_seconds)


@dataclass(frozen=True)
class OrderRequest:
    kind: str                         # entry | exit
    side: int                         # +1 buy, -1 sell
    contracts: int = 1
    stop_ticks: Optional[int] = None
    target_ticks: Optional[int] = None
    reason: str = "signal"            # exits: signal | forced
    strategy_id: str = ""
    bar_ts_min: int = 0               # bar the decision was made on


@dataclass(frozen=True)
class RiskState:
    now: float                        # epoch seconds
    last_bar_end: Optional[float]     # epoch seconds of the last bar's close
    flatten_at: Optional[float]       # epoch seconds, this session's cutoff
    balance: float
    floor: Optional[float]
    open_pnl: float                   # open P&L (use the worst point if known)
    realised_today: float             # net of fees
    open_contracts: int               # open position size
    pending_entry: bool               # an entry order is already working
    trades_today: int
    consecutive_losses: int
    halted: bool = False              # reconciler mismatch: human restart needed
    locked: Optional[str] = None      # forced exit earlier this session
    account_mode: str = "combine"
    scaling_cap: Optional[int] = None  # micros allowed by the scaling plan (xfa)


@dataclass(frozen=True)
class Approved:
    request: OrderRequest


@dataclass(frozen=True)
class Rejected:
    request: OrderRequest
    rule: str
    reason: str


def check(req: OrderRequest, state: RiskState, cfg: RiskConfig):
    """Approved | Rejected(rule, reason). Order of the rules is fixed."""
    if req.kind == "exit":
        return Approved(req)
    if req.kind != "entry":
        return Rejected(req, "BAD_REQUEST", f"unknown order kind {req.kind!r}")

    def no(rule, reason):
        return Rejected(req, rule, reason)

    if state.halted:
        return no("HALTED", "reconciler flagged a mismatch: human restart required")
    if state.locked:
        return no("LOCKED", f"no entries for the rest of the session ({state.locked})")
    if req.stop_ticks is None or req.stop_ticks <= 0:
        return no("NO_STOP", "entry without a stop")
    if req.contracts < 1:
        return no("BAD_REQUEST", f"contracts {req.contracts}")
    if state.open_contracts > 0 or state.pending_entry:
        return no("POSITION_OPEN", "one position at a time")
    if state.flatten_at is not None and state.now >= state.flatten_at:
        return no("FLATTEN_TIME", "at or after the flatten time")
    if cfg.max_data_age_seconds is not None:
        if state.last_bar_end is None:
            return no("STALE_DATA", "no bar received yet")
        age = state.now - state.last_bar_end
        if age > cfg.max_data_age_seconds:
            return no("STALE_DATA", f"last bar is {age:.0f}s old "
                      f"(max {cfg.max_data_age_seconds:.0f}s)")
    day_pnl = state.realised_today + state.open_pnl
    if cfg.max_daily_loss is not None and day_pnl <= -cfg.max_daily_loss:
        return no("DAILY_LOSS", f"today's P&L {day_pnl:.2f} <= -{cfg.max_daily_loss}")
    if cfg.mll_buffer is not None and state.floor is not None:
        room = state.balance + state.open_pnl - state.floor
        if room < cfg.mll_buffer:
            return no("MLL_BUFFER", f"only ${room:.2f} above the floor "
                      f"(buffer {cfg.mll_buffer})")
    if cfg.max_contracts is not None and req.contracts > cfg.max_contracts:
        return no("MAX_CONTRACTS", f"{req.contracts} > {cfg.max_contracts}")
    if (state.account_mode == "xfa" and state.scaling_cap is not None
            and req.contracts > state.scaling_cap):
        return no("SCALING_CAP", f"{req.contracts} > scaling plan {state.scaling_cap} micros")
    if cfg.max_trades_per_day is not None and state.trades_today >= cfg.max_trades_per_day:
        return no("MAX_TRADES", f"{state.trades_today} trades today")
    if (cfg.max_consecutive_losses is not None
            and state.consecutive_losses >= cfg.max_consecutive_losses):
        return no("CONSEC_LOSSES", f"{state.consecutive_losses} losing trades in a row")
    return Approved(req)


def forced_exit_reason(state: RiskState, cfg: RiskConfig) -> Optional[str]:
    """Why an OPEN position must be closed now, or None. Pure, like check().
    open_pnl should be the worst point of the bar (conservative)."""
    if state.open_contracts <= 0:
        return None
    day_pnl = state.realised_today + state.open_pnl
    if cfg.max_daily_loss is not None and day_pnl <= -cfg.max_daily_loss:
        return f"daily loss limit: today's P&L {day_pnl:.2f} <= -{cfg.max_daily_loss}"
    if cfg.mll_flatten_distance is not None and state.floor is not None:
        room = state.balance + state.open_pnl - state.floor
        if room < cfg.mll_flatten_distance:
            return (f"floor distance: ${room:.2f} above the MLL floor "
                    f"(< {cfg.mll_flatten_distance})")
    return None
