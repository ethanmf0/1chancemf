"""Tests for research/topstep_sim.py. Synthetic daily series, each with an
answer that can be checked by hand against config/topstep_50k.yaml."""
import dataclasses
import json

import numpy as np
import pandas as pd
import pytest

from research import topstep_sim as ts
from research.topstep_sim import (Attempt, Series, aggregate, apply_payout,
                                  payout_request, simulate_combine,
                                  simulate_xfa)

R = ts.load_rules()


def S(net, mn=None, trd=None, dates=None):
    net = [float(x) for x in net]
    mn = [min(x, 0.0) for x in net] if mn is None else [float(x) for x in mn]
    trd = [1 if x else 0 for x in net] if trd is None else list(trd)
    return Series(net, mn, trd, dates)


def combine(net, mn=None, trd=None, contracts=1, rules=R, dll=False,
            timeout=None, dates=None):
    s = S(net, mn, trd, dates)
    return simulate_combine(s, 0, contracts, rules, dll,
                            timeout or len(s), trace=True)


def xfa(net, mn=None, contracts=1, rules=R, dll=False, policy="asap"):
    s = S(net, mn)
    return simulate_xfa(s, 0, contracts, rules, dll, len(s), policy, trace=True)


# ------------------------------------------------------------ rules file

def test_rules_come_from_config():
    assert (R.start_balance, R.mll, R.profit_target) == (50000, 2000, 3000)
    assert (R.consistency, R.min_days, R.cap_micro) == (0.55, 2, 50)
    assert (R.monthly_fee, R.activation_fee, R.dll_amount) == (49, 149, 1000)
    assert (R.x_start, R.x_mll, R.x_after_payout) == (0, 2000, 0)
    assert [l for _, l in R.scaling] == [2, 3, 5]
    assert (R.win_min, R.win_days, R.share) == (150, 5, 0.9)
    assert (R.max_frac, R.cap_request, R.min_request) == (0.5, 2000, 125)


# ------------------------------------------------------------ combine

def test_floor_trails_eod_highs_never_falls_and_locks_at_start_balance():
    r = combine([500, -300, 2000, -100])
    # EOD 50500 -> 48500 | 50200 -> stays | 52200 -> locks at 50000 | stays
    assert r.floors == [48500, 48500, 50000, 50000]
    assert r.outcome == "timeout"


def test_intraday_touch_of_floor_fails_even_if_day_closes_above_target():
    # after two +1000 days the floor is 50000; day 3 closes +1100 (would pass)
    r = combine([1000, 1000, 1100], mn=[0, 0, -2100])
    assert r.outcome == "fail" and r.days == 3
    ok = combine([1000, 1000, 1100], mn=[0, 0, -1500])   # low 50500, no touch
    assert ok.outcome == "pass" and ok.days == 3


def test_touching_the_floor_exactly_fails():
    r = combine([100], mn=[-2000])           # 50000 - 2000 == floor 48000
    assert r.outcome == "fail"
    assert combine([100], mn=[-1999.75]).outcome == "timeout"


def test_target_rises_when_best_day_exceeds_55_percent_of_profit():
    r = combine([2000, 1500, 300])
    # day 2: profit 3500 < 2000/0.55 = 3636; day 3: 3800 >= 3636 -> pass
    assert r.outcome == "pass" and r.days == 3
    flat = dataclasses.replace(R, consistency=1.0)
    assert combine([2000, 1500, 300], rules=flat).days == 2


def test_two_trading_day_minimum_counts_days_with_trades():
    no_consistency = dataclasses.replace(R, consistency=1.0)
    r = combine([3500, 0], trd=[1, 1], rules=no_consistency)
    assert r.outcome == "pass" and r.days == 2
    r = combine([3500, 0], trd=[1, 0], rules=no_consistency)
    assert r.outcome == "timeout"             # only one day with a trade


def test_dll_mode_caps_the_day_at_minus_1000():
    off = combine([-1500, 10], mn=[-1800, 0])
    on = combine([-1500, 10], mn=[-1800, 0], dll=True)
    assert off.profit == -1490 and on.profit == -990
    assert combine([-200], mn=[-1000], dll=True).profit == -1000   # <= triggers
    assert combine([-200], mn=[-999.75], dll=True).profit == -200


def test_dll_capped_low_still_hits_the_floor():
    r = combine([-1000, -1000], mn=[-1000, -2500], dll=True)
    # day 1 -> 49000. Day 2 low capped to -1000 -> 48000 == floor -> fail
    assert r.outcome == "fail" and r.days == 2


def test_combine_cap_is_50_micros():
    capped = combine([10], contracts=80)
    assert capped.profit == 10 * 50


def test_linear_contract_scaling_of_daily_pnl():
    one = combine([10, -5, 20], mn=[0, -5, 0], contracts=1)
    three = combine([10, -5, 20], mn=[0, -5, 0], contracts=3)
    assert one.profit == 25 and three.profit == 75


def test_timeout_is_a_separate_outcome_with_fees():
    r = combine([0] * 60, trd=[0] * 60, dates=list(range(0, 120, 2)), timeout=60)
    assert r.outcome == "timeout" and r.days == 60
    assert r.blocks == 4 and r.fees == 4 * 49          # 118 calendar days


def test_fees_blocks_and_activation_on_pass():
    r = combine([1700, 1700], dates=[0, 45])
    assert r.outcome == "pass" and r.blocks == 2
    assert r.fees == 2 * 49 + 149
    f = combine([-2100], dates=[100])
    assert f.outcome == "fail" and f.fees == 49          # one started block
    assert combine([1700, 1700], dates=[0, 29]).blocks == 1
    assert combine([1700, 1700], dates=[0, 30]).blocks == 2


def test_blocks_without_dates_use_1_45_calendar_days_per_session():
    r = combine([0] * 60, trd=[0] * 60, timeout=60)
    assert r.blocks == int(59 * 1.45) // 30 + 1 == 3


# ------------------------------------------------------------ xfa

def test_xfa_floor_trails_then_locks_at_zero():
    r = xfa([1000, 1500, -100], mn=[0, 0, -2100])
    # peak 2500 would put the floor at 500; it locks at 0, so a dip to 400 lives
    assert not r.breached and r.balances == [1000, 2500, 2400]
    r = xfa([1000, 1500, -100], mn=[0, 0, -2500])
    assert r.breached                          # 2500 - 2500 = 0 <= floor 0


def test_xfa_scaling_plan_limits_contracts_from_previous_eod_balance():
    r = xfa([100, 100, 100], contracts=50)
    # day 1: balance 0 -> 2 lots = 20 micros; day 2: 2,000 -> 5 lots = 50
    assert r.contracts_used == [20, 50, 50]
    assert r.balances[:2] == [2000, 7000]
    r = xfa([75, 10], contracts=50)
    assert r.contracts_used == [20, 30] and r.balances == [1500, 1800]  # 3 lots
    assert xfa([10], contracts=5).contracts_used == [5]    # asked for less


def test_payout_amount_is_50_percent_with_cap_and_minimum():
    assert payout_request(10000, R) == 2000      # cap
    assert payout_request(2000, R) == 1000       # 50%
    assert payout_request(250, R) == 125         # exactly the minimum
    assert payout_request(249, R) == 0           # 124.5 < 125
    assert payout_request(0, R) == payout_request(-50, R) == 0
    assert payout_request(3000, R, "full_cap") == 0
    assert payout_request(4000, R, "full_cap") == 2000


def test_payout_needs_five_winning_days_not_necessarily_consecutive():
    assert xfa([150] * 4).payouts == []
    assert xfa([149.99] * 5).payouts == []               # below 150 net
    r = xfa([150] * 5)
    assert r.payouts == [375.0] and r.trader_paid == pytest.approx(337.5)
    r = xfa([150, 150, -50, 150, 150, 150])
    assert r.payouts == [350.0]                          # 700 * 50%, day 6


def test_payout_pays_trader_90_percent_and_reduces_balance():
    r = xfa([400] * 5)
    assert r.payouts == [1000.0] and r.trader_paid == pytest.approx(900.0)
    assert r.final_balance == 1000.0


def test_winning_day_count_restarts_and_payout_day_does_not_count():
    assert xfa([400] * 9).payouts == [1000.0]            # 4 days after: none
    r = xfa([400] * 10)
    assert r.payouts == [1000.0, 1500.0]                 # 5th day after: paid


def test_profit_since_last_payout_is_required_after_the_first_payout():
    net = [400] * 5 + [-400, -400] + [150] * 5 + [150]
    r = xfa(net)
    # after payout 1 the balance is 1000; five wins only reach 950 -> no pay
    # until the next win lifts it to 1100
    assert r.payouts == [1000.0, 550.0]
    loose = dataclasses.replace(R, profit_since_last=False)
    assert xfa(net, rules=loose).payouts == [1000.0, 475.0]  # 950 * 50%


def test_first_payout_sets_floor_to_zero_even_when_it_was_lower():
    bal, floor = apply_payout(1600, -1500, payout_request(1600, R), R)
    assert (bal, floor) == (800, 0)
    assert bal + (-800) <= floor                         # a -800 dip breaches
    # same thing end to end: floor was -1,250 before the payout
    r = xfa([150] * 5 + [-100], mn=[0] * 5 + [-400])
    assert r.payouts == [375.0] and r.breached           # 375 - 400 < 0


def test_xfa_dll_caps_the_day_too():
    r = xfa([10, -1500], mn=[0, -1800], dll=True)
    assert r.balances == [10, -990]


# ------------------------------------------------------------ attempts

def test_aggregate_per_attempt_economics():
    att = [Attempt("pass", 10, 247, 900, 2, False),
           Attempt("fail", 3, 49, 0, 0, False),
           Attempt("timeout", 60, 147, 0, 0, False),
           Attempt("fail", 5, 49, 0, 0, False)]
    a = aggregate(att)
    assert (a["pass_pct"], a["fail_pct"], a["timeout_pct"]) == (25, 50, 25)
    assert a["median_days_to_pass"] == 10
    assert a["exp_fees"] == 123 and a["exp_trader_payout"] == 225
    assert a["exp_net"] == 102
    assert a["xfa_paid_pct"] == 100 and a["xfa_mean_payouts"] == 2
    assert a["xfa_mean_trader_paid"] == 900 and a["xfa_breached_pct"] == 0


def test_run_attempt_combine_pass_then_xfa_continues_next_day():
    net = [1700, 1700] + [150] * 5 + [0] * 200
    s = S(net)
    a = ts.run_attempt(s, 0, 1, R, False, 60, 120, "asap")
    assert a.outcome == "pass" and a.days == 2
    assert a.n_payouts == 1 and a.paid == pytest.approx(337.5)
    assert a.fees == 49 + 149 and not a.breached


# ------------------------------------------------------------ rolling / bootstrap

def test_rolling_skips_starts_without_180_sessions_left():
    s = S([0] * 200, trd=[0] * 200)
    r = ts.run_rolling(s, 1, R)
    assert r["starts_used"] == 21 and r["starts_skipped"] == 179
    assert r["timeout_pct"] == 100
    with pytest.raises(ValueError, match="at least 180"):
        ts.run_rolling(S([0] * 100), 1, R)


def test_bootstrap_is_reproducible_with_a_seed_and_uses_blocks():
    a = ts.make_paths(500, 50, 180, 5, seed=3)
    b = ts.make_paths(500, 50, 180, 5, seed=3)
    c = ts.make_paths(500, 50, 180, 5, seed=4)
    assert a.shape == (50, 180) and (a == b).all() and not (a == c).all()
    assert (np.diff(a[:, :5], axis=1) == 1).all()      # first block is contiguous
    assert a.min() >= 0 and a.max() < 500


def test_bootstrap_refuses_ranges_shorter_than_180_sessions():
    with pytest.raises(ValueError, match="at least 180"):
        ts.make_paths(179, 10, 180, 5, seed=1)
    ts.make_paths(180, 10, 180, 5, seed=1)


def test_bootstrap_results_reproducible():
    rng = np.random.default_rng(0)
    s = S(rng.normal(5, 150, 400).round(2))
    def go():
        idx = ts.make_paths(len(s), 40, 180, 5, seed=9)
        return ts.run_bootstrap([s.take(r) for r in idx], 3, R)
    assert go() == go()


def test_grid_warns_when_contracts_exceed_the_combine_cap():
    s = S([1.0] * 300)
    rows, warns = ts.run_grid(s, R, [1, 60], [False], 5, 1, 5, 60, 120, "asap")
    assert len(rows) == 2 and any("60" in w and "cap" in w for w in warns)


# ------------------------------------------------------------ range / holdout / cli

def test_select_range_and_holdout_guard():
    df = pd.DataFrame({"session_date": pd.date_range("2010-01-04", periods=30, freq="B")
                       .strftime("%Y-%m-%d"), "net_pnl": 1.0})
    out = ts.select_range(df, "2010-01-11", "2010-01-20", "2023-01-01")
    assert out.session_date.iloc[0] == "2010-01-11"
    assert out.session_date.iloc[-1] == "2010-01-20"
    with pytest.raises(ValueError):
        ts.select_range(df, "2011-01-01", None, "2023-01-01")
    with pytest.raises(RuntimeError, match="holdout"):
        ts.select_range(df, None, None, "2010-01-10")


def test_cli_writes_summary_and_journal_rows(tmp_path, monkeypatch):
    rng = np.random.default_rng(1)
    dates = pd.bdate_range("2015-01-01", periods=400)
    net = rng.normal(2, 60, 400).round(2)
    pd.DataFrame({"session_date": dates.strftime("%Y-%m-%d"), "net_pnl": net,
                  "trades": 1, "fees": 1.0,
                  "min_intraday_pnl": np.minimum(net, 0) - 5}
                 ).to_csv(tmp_path / "daily.csv", index=False)
    (tmp_path / "summary.json").write_text(json.dumps(
        {"market": "nq", "contract": "MNQ", "strategy": "x", "seed": 1,
         "strategy_version": "1", "run_id": "r", "fees_unverified": False}))
    monkeypatch.setattr(ts, "JOURNAL_CSV", tmp_path / "j.csv")
    rc = ts.main(["--run", str(tmp_path), "--contracts", "1", "3", "--dll",
                  "off", "on", "--paths", "30", "--seed", "2",
                  "--start", "2015-01-01", "--end", "2016-06-30",
                  "--out", str(tmp_path / "out")])
    assert rc == 0
    s = json.loads(next((tmp_path / "out").iterdir()).joinpath("summary.json").read_text())
    assert len(s["configs"]) == 4 and s["first_session"] == "2015-01-01"
    assert s["rules_verified"] == R.verified
    assert (tmp_path / "j.csv").read_text().strip().count("\n") == 4
