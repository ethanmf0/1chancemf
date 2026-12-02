"""Risk manager: one test per rule. check() is pure, so states are built by hand."""
import dataclasses

import pytest

from live import risk_manager as rm

CFG = rm.load_risk_config()
ENTRY = rm.OrderRequest("entry", 1, 1, stop_ticks=40, target_ticks=80)


def state(**over):
    base = dict(now=1000.0, last_bar_end=990.0, flatten_at=50000.0,
                balance=50000.0, floor=48000.0, open_pnl=0.0,
                realised_today=0.0, open_contracts=0, pending_entry=False,
                trades_today=0, consecutive_losses=0)
    base.update(over)
    return rm.RiskState(**base)


def rule_of(res):
    assert isinstance(res, rm.Rejected), res
    return res.rule


def test_config_values_match_the_approved_risk_yaml():
    assert (CFG.max_daily_loss, CFG.mll_buffer, CFG.mll_flatten_distance) == (500, 600, 300)
    assert (CFG.max_contracts, CFG.max_trades_per_day, CFG.max_consecutive_losses) == (10, 10, 3)
    assert (CFG.flatten_time_ct, CFG.max_data_age_seconds) == ("15:00", 120)
    assert (CFG.stop_confirm_seconds, CFG.reconcile_seconds) == (5, 30)


def test_clean_entry_is_approved():
    assert isinstance(rm.check(ENTRY, state(), CFG), rm.Approved)


def test_rule_refuse_entry_without_a_stop():
    for bad in (None, 0, -5):
        req = dataclasses.replace(ENTRY, stop_ticks=bad)
        assert rule_of(rm.check(req, state(), CFG)) == "NO_STOP"


def test_rule_daily_loss_counts_realised_plus_open():
    assert rule_of(rm.check(ENTRY, state(realised_today=-300, open_pnl=-200), CFG)) == "DAILY_LOSS"
    assert rule_of(rm.check(ENTRY, state(realised_today=-500), CFG)) == "DAILY_LOSS"   # <= limit
    assert isinstance(rm.check(ENTRY, state(realised_today=-499.99), CFG), rm.Approved)


def test_rule_buffer_above_the_mll_floor():
    assert rule_of(rm.check(ENTRY, state(balance=48599.99), CFG)) == "MLL_BUFFER"
    assert isinstance(rm.check(ENTRY, state(balance=48600), CFG), rm.Approved)
    assert rule_of(rm.check(ENTRY, state(balance=49000, open_pnl=-401), CFG)) == "MLL_BUFFER"
    assert isinstance(rm.check(ENTRY, state(floor=None, balance=1), CFG), rm.Approved)  # floor unknown


def test_rule_no_entries_at_or_after_the_flatten_time():
    assert rule_of(rm.check(ENTRY, state(now=50000.0), CFG)) == "FLATTEN_TIME"
    assert rule_of(rm.check(ENTRY, state(now=50001.0), CFG)) == "FLATTEN_TIME"
    assert isinstance(rm.check(ENTRY, state(now=49999.0, last_bar_end=49990.0), CFG), rm.Approved)


def test_rule_cap_contracts_per_trade():
    assert rule_of(rm.check(dataclasses.replace(ENTRY, contracts=11), state(), CFG)) == "MAX_CONTRACTS"
    assert isinstance(rm.check(dataclasses.replace(ENTRY, contracts=10), state(), CFG), rm.Approved)


def test_rule_xfa_scaling_plan_caps_contracts_but_combine_ignores_it():
    cfg = dataclasses.replace(CFG, max_contracts=50)
    req = dataclasses.replace(ENTRY, contracts=21)
    assert rule_of(rm.check(req, state(account_mode="xfa", scaling_cap=20), cfg)) == "SCALING_CAP"
    assert isinstance(rm.check(dataclasses.replace(ENTRY, contracts=20),
                               state(account_mode="xfa", scaling_cap=20), cfg), rm.Approved)
    assert isinstance(rm.check(req, state(account_mode="combine", scaling_cap=20), cfg), rm.Approved)


def test_rule_max_trades_per_day():
    assert rule_of(rm.check(ENTRY, state(trades_today=10), CFG)) == "MAX_TRADES"
    assert isinstance(rm.check(ENTRY, state(trades_today=9), CFG), rm.Approved)


def test_rule_stop_after_consecutive_losses():
    assert rule_of(rm.check(ENTRY, state(consecutive_losses=3), CFG)) == "CONSEC_LOSSES"
    assert isinstance(rm.check(ENTRY, state(consecutive_losses=2), CFG), rm.Approved)


def test_rule_refuse_when_the_last_bar_is_too_old():
    assert rule_of(rm.check(ENTRY, state(now=1111.0, last_bar_end=990.0), CFG)) == "STALE_DATA"  # 121 s
    assert isinstance(rm.check(ENTRY, state(now=1110.0, last_bar_end=990.0), CFG), rm.Approved)  # 120 s
    assert rule_of(rm.check(ENTRY, state(last_bar_end=None), CFG)) == "STALE_DATA"


def test_rule_refuse_when_the_reconciler_flagged_a_mismatch():
    assert rule_of(rm.check(ENTRY, state(halted=True), CFG)) == "HALTED"


def test_rule_one_position_at_a_time():
    assert rule_of(rm.check(ENTRY, state(open_contracts=1), CFG)) == "POSITION_OPEN"
    assert rule_of(rm.check(ENTRY, state(pending_entry=True), CFG)) == "POSITION_OPEN"


def test_rule_locked_after_a_forced_exit():
    assert rule_of(rm.check(ENTRY, state(locked="daily loss limit"), CFG)) == "LOCKED"


def test_exits_are_always_approved_even_when_everything_else_says_no():
    ex = rm.OrderRequest("exit", -1, 1)
    worst = state(halted=True, locked="x", now=9e9, realised_today=-9999, open_contracts=1)
    assert isinstance(rm.check(ex, worst, CFG), rm.Approved)


def test_unknown_request_kind_is_rejected():
    assert rule_of(rm.check(rm.OrderRequest("bogus", 1), state(), CFG)) == "BAD_REQUEST"


def test_a_null_limit_switches_the_rule_off():
    off = rm.relaxed(CFG)
    worst = state(realised_today=-1e6, balance=48001, trades_today=99,
                  consecutive_losses=99, now=1e6, last_bar_end=0.0, flatten_at=None)
    assert isinstance(rm.check(dataclasses.replace(ENTRY, contracts=500), worst, off), rm.Approved)
    assert off.flatten_time_ct == CFG.flatten_time_ct


def test_forced_exit_reason_daily_loss_and_floor_distance():
    pos = dict(open_contracts=1)
    assert rm.forced_exit_reason(state(**pos), CFG) is None
    assert "daily loss" in rm.forced_exit_reason(state(realised_today=-100, open_pnl=-400, **pos), CFG)
    # 50,000 + (-1,701) - 48,000 = 299 < 300
    assert "floor distance" in rm.forced_exit_reason(state(open_pnl=-1701, **pos), CFG.__class__(
        None, CFG.mll_buffer, CFG.mll_flatten_distance, CFG.max_contracts, CFG.max_trades_per_day,
        CFG.max_consecutive_losses, CFG.flatten_time_ct, CFG.max_data_age_seconds,
        CFG.stop_confirm_seconds, CFG.reconcile_seconds))
    assert rm.forced_exit_reason(state(open_pnl=-1700, **pos), dataclasses.replace(
        CFG, max_daily_loss=None)) is None                       # 300 is not < 300
    assert rm.forced_exit_reason(state(open_pnl=-9999, open_contracts=0), CFG) is None   # flat
