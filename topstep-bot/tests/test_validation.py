"""Tests for research/validation.py. Synthetic data only; every random seed is
fixed so the p-values below are exact and the tests are deterministic."""
import copy
import json

import numpy as np
import pandas as pd
import pytest

from research import backtester as bt
from research import topstep_sim as ts
from research import validation as v
from strategies.base import Signal, Strategy
from strategies.example_dummy import DummyStrategy

CT = "America/Chicago"
SPEC = bt.ContractSpec("T", "NQ", 0.25, 20.0, 2.5)
ENG = bt.default_engine_config()
RULES = ts.load_rules()
SENS = {"stop_ticks": {"type": "int", "min": 1, "max": 4000}}
DUMMY_P = 17 / 41         # exact p(net) of the seed-7 dummy vs its matched null


# ------------------------------------------------------------ synthetic world

def synth(dates, seed=42, edge=True, n_bars=121):
    """Bars 09:00-11:00 CT per date. A random walk, except that the 10:00 bar
    always rises exactly 5 ticks when edge=True."""
    rng = np.random.default_rng(seed)
    frames, px = [], 100.0
    for d in dates:
        t = pd.date_range(f"{d:%Y-%m-%d} 09:00", periods=n_bars, freq="min", tz=CT)
        o, c = np.empty(n_bars), np.empty(n_bars)
        for i in range(n_bars):
            o[i] = px
            step = (1.25 if edge and t[i].hour == 10 and t[i].minute == 0
                    else round(float(rng.normal(0, 0.25)) * 4) / 4)
            c[i] = o[i] + step
            px = c[i]
        hi = np.maximum(o, c) + np.round(rng.uniform(0, 0.5, n_bars) * 4) / 4
        lo = np.minimum(o, c) - np.round(rng.uniform(0, 0.5, n_bars) * 4) / 4
        frames.append(pd.DataFrame({
            "ts_utc": t.tz_convert("UTC"), "ts_chicago": t,
            "session_date": pd.Timestamp(d.date()), "open": o, "high": hi,
            "low": lo, "close": c, "volume": 10, "instrument_id": 1,
            "is_roll": False, "adj_offset": 0.0, "excluded": False}))
    return pd.concat(frames, ignore_index=True)


class Edge(Strategy):
    """Buys at the 09:59 CT close, exits one bar later."""
    name, version = "edge", "1.0.0"

    def __init__(self, stop_ticks=40):
        self.stop_ticks = stop_ticks

    def params(self):
        return {"stop_ticks": self.stop_ticks}

    def on_bar(self, ctx):
        if ctx.pos_side != 0:
            return Signal("flat")
        if ctx.ct_minute == 9 * 60 + 59:
            return Signal("buy", 1, self.stop_ticks)


class GridStrat(Strategy):
    """Same trade as Edge but the side is a tunable parameter."""
    name, version = "gridstrat", "1.0.0"

    def __init__(self, side="buy"):
        self.side = side

    def params(self):
        return {"side": self.side}

    @classmethod
    def param_grid(cls):
        return {"side": ["sell", "buy"]}

    def on_bar(self, ctx):
        if ctx.pos_side != 0:
            return Signal("flat")
        if ctx.ct_minute == 9 * 60 + 59:
            return Signal(self.side, 1, 40)


def cfg_2019():
    cfg = v.load_vconfig()
    cfg = copy.deepcopy(cfg)
    cfg["periods"]["validation"] = {"start": "2019-01-01", "end": "2019-12-31"}
    return cfg


DATES = pd.bdate_range("2019-01-02", periods=250)
BARS = synth(DATES)
LOADER = lambda market, start, end, holdout: (BARS, None)  # noqa: E731


@pytest.fixture
def reg(tmp_path):
    return tmp_path / "registry.csv"


def entry_for(strategy, reg, markets=("nq",), sens=SENS, module="x"):
    sid = v.register(strategy, module, "synthetic hypothesis", list(markets),
                     sens, path=reg)
    return v.lookup(sid, reg)


def run_validate(entry, factory, tmp_path, cfg=None, **kw):
    args = dict(contracts=1, null_seeds=40, boot_paths=200, loader=LOADER,
                factory=factory, spec=SPEC, eng=ENG, rules=RULES,
                runs_path=tmp_path / "runs.csv", other=False, log=lambda *a: None)
    args.update(kw)
    return v.validate(entry, "nq", cfg or cfg_2019(), **args)


# ------------------------------------------------------------ registry

def test_unregistered_version_is_refused(reg):
    with pytest.raises(v.UnregisteredError, match="not registered"):
        v.lookup("edge-1.0.0", reg)
    entry_for(Edge(), reg)
    assert v.lookup("edge-1.0.0", reg)["family"] == "edge"
    with pytest.raises(v.UnregisteredError):
        v.lookup("edge-1.0.1", reg)


def test_registered_parameters_and_version_must_match_the_code(reg):
    entry = entry_for(Edge(), reg)
    v.check_matches(entry, Edge())
    with pytest.raises(v.RegistryError, match="parameters differ"):
        v.check_matches(entry, Edge(stop_ticks=50))
    other = Edge()
    other.version = "1.0.1"
    with pytest.raises(v.RegistryError, match="registry entry"):
        v.check_matches(entry, other)


def test_registration_is_append_only_and_validated(reg):
    entry_for(Edge(), reg)
    with pytest.raises(v.RegistryError, match="already registered"):
        entry_for(Edge(), reg)
    with pytest.raises(v.RegistryError, match="hypothesis"):
        v.register(GridStrat(), "x", "  ", ["nq"], {}, path=reg)
    with pytest.raises(v.RegistryError, match="not a parameter"):
        v.register(GridStrat(), "x", "h", ["nq"], {"nope": SENS["stop_ticks"]}, path=reg)
    with pytest.raises(v.RegistryError, match="markets"):
        v.register(GridStrat(), "x", "h", ["spx"], {}, path=reg)
    rows = pd.read_csv(reg)
    assert list(rows.strategy_id) == ["edge-1.0.0"]
    assert rows.param_grid.isna().all()          # Edge declares no grid


def test_registry_stores_the_declared_param_grid(reg):
    e = entry_for(GridStrat(), reg, sens={})
    assert json.loads(e["param_grid"]) == {"side": ["sell", "buy"]}


def test_family_run_count_and_warning(tmp_path):
    runs = tmp_path / "runs.csv"
    fields = v.RUN_FIELDS
    for fam, period in [("edge", "validation")] * 4 + [("edge", "development"), ("other", "validation")]:
        v._append_row(runs, fields, {"family": fam, "period": period})
    assert v.family_validation_runs("edge", runs) == 4
    assert v.family_validation_runs("other", runs) == 1
    assert v.family_validation_runs("none", runs) == 0
    cfg = cfg_2019()
    assert cfg["family_warn_after_runs"] == 3


def test_report_warns_once_family_has_more_than_three_runs(tmp_path, reg):
    entry = entry_for(Edge(), reg)
    runs = tmp_path / "runs.csv"
    for _ in range(3):
        v._append_row(runs, v.RUN_FIELDS, {"family": "edge", "period": "validation"})
    R = run_validate(entry, lambda ov: Edge(**(ov or {})), tmp_path)
    assert R["family_runs"] == 4
    assert "WARNING: family `edge`" in v.render_report(R, cfg_2019())
    R3 = run_validate(entry, lambda ov: Edge(**(ov or {})), tmp_path / "x",
                      runs_path=tmp_path / "none.csv")
    assert R3["family_runs"] == 1
    assert "WARNING: family" not in v.render_report(R3, cfg_2019())


# ------------------------------------------------------------ alpha / p-values

def test_g2_alpha_bonferroni_and_none():
    cfg = cfg_2019()
    assert cfg["gates"]["g2_alpha_adjust"] == "bonferroni"
    assert v.alpha_used(cfg, 1) == 0.05
    assert v.alpha_used(cfg, 4) == pytest.approx(0.0125)
    cfg["gates"]["g2_alpha_adjust"] = "none"
    assert v.alpha_used(cfg, 4) == 0.05
    cfg["gates"]["g2_alpha_adjust"] = "sidak"
    with pytest.raises(ValueError):
        v.alpha_used(cfg, 2)


def test_p_value_arithmetic_including_ties():
    null = [1, 2, 3, 4]
    assert v.p_value(10, null) == 1 / 5          # beats all: (1+0)/(1+4)
    assert v.p_value(0, null) == 5 / 5           # beats none
    assert v.p_value(3, null) == 3 / 5           # tie with 3 counts against: k=2
    assert v.p_value(2.5, null) == 3 / 5         # k=2 (3 and 4)
    assert v.p_value(float("nan"), null) == 1.0
    assert v.p_value(5, []) == 1.0


def test_bonferroni_tightens_g2_for_a_retested_family(tmp_path, reg):
    entry = entry_for(Edge(), reg)
    make = lambda ov: Edge(**(ov or {}))  # noqa: E731
    first = run_validate(entry, make, tmp_path)
    assert first["gates"]["G2"]["status"] == "PASS"
    runs = tmp_path / "runs3.csv"
    for _ in range(2):                    # two earlier looks -> this is the 3rd
        v._append_row(runs, v.RUN_FIELDS, {"family": "edge", "period": "validation"})
    third = run_validate(entry, make, tmp_path, runs_path=runs)
    assert third["p"]["net"] == first["p"]["net"] == pytest.approx(1 / 41)
    assert third["alpha_used"] == pytest.approx(0.05 / 3)
    assert third["alpha_raw"] == 0.05
    assert third["gates"]["G2"]["status"] == "FAIL"      # 0.0244 > 0.0167
    assert "raw 0.05" in third["gates"]["G2"]["detail"]
    rep = v.render_report(third, cfg_2019())
    assert "raw 0.05, used 0.0167" in rep


# ------------------------------------------------------------ matched null

def _trade_frame():
    sig = pd.to_datetime(["2019-03-04 15:30", "2019-03-05 16:00", "2019-06-03 16:30",
                          "2019-07-01 17:00", "2020-02-03 17:30", "2020-02-04 18:00"],
                         utc=True)
    n = len(sig)
    return pd.DataFrame({
        "session_date": pd.to_datetime(["2019-03-04", "2019-03-05", "2019-06-03",
                                        "2019-07-01", "2020-02-03", "2020-02-04"]),
        "signal_bar_utc": sig, "entry_utc": sig + pd.Timedelta(minutes=1),
        "exit_utc": sig + pd.Timedelta(minutes=1) + pd.to_timedelta(
            [4, 8, 15, 2, 21, 9], unit="min"),
        "entry_price": [100.0] * n,
        "exit_reason": ["signal", "stop", "target", "cutoff", "stop_gap", "signal"],
        "stop_price": [99.0, 98.5, 99.0, 99.5, 98.0, 99.0],
        "target_price": [102.0, np.nan, 101.0, np.nan, 103.0, 102.5],
    })


def test_matched_null_copies_counts_minutes_pairs_and_holds():
    t = _trade_frame()
    daily = pd.DataFrame({"session_date": pd.bdate_range("2019-01-02", "2020-12-31")})
    inp = v.null_inputs(t, daily, 0.25)
    assert inp["per_year"] == {2019: 4, 2020: 2}
    # UTC -> Chicago: CST in March 2019 and Feb 2020, CDT in June/July 2019
    assert inp["minutes"] == [570, 600, 690, 720, 690, 720]
    # (stop ticks, target ticks, max hold): only signal exits keep a max hold
    assert inp["records"] == [(4, 8, 4), (6, None, None), (4, 4, None),
                              (2, None, None), (8, 12, None), (4, 10, 9)]
    a, b = v.MatchedRandom(5, inp), v.MatchedRandom(5, inp)
    c = v.MatchedRandom(6, inp)
    assert a.schedule == b.schedule and a.schedule != c.schedule
    per_year = {}
    for d, mins in a.schedule.items():
        per_year[d.year] = per_year.get(d.year, 0) + len(mins)
        assert d in set(pd.to_datetime(daily.session_date))
        assert all(m in set(inp["minutes"]) for m in mins)
        assert mins == sorted(mins, key=v.session_offset)
    assert per_year == {2019: 4, 2020: 2}


def test_matched_null_run_respects_one_position_and_copied_sets(tmp_path, reg):
    pdata = v.load_period("nq", "validation", cfg_2019(), ENG, LOADER)
    trades, daily = v.backtest(pdata, Edge(), SPEC, ENG)
    inp = v.null_inputs(trades, daily, SPEC.tick_size)
    assert inp["records"] == [(40, None, 1)] * 250      # exited by flat signal
    nt, _ = v.backtest(pdata, v.MatchedRandom(3, inp), SPEC, ENG)
    assert 240 <= len(nt) <= 250
    nt = nt.sort_values("entry_utc")
    assert (nt["exit_utc"].to_numpy()[:-1] <= nt["entry_utc"].to_numpy()[1:]).all()
    assert set(nt["side"]) == {"long", "short"}
    stop_ticks = ((nt.entry_price - nt.stop_price).abs() / 0.25).round()
    assert set(stop_ticks) == {40.0} and nt.target_price.isna().all()
    hold = (nt.exit_utc - nt.entry_utc).dt.total_seconds() / 60
    assert hold.max() <= 2
    sig_min = (nt.signal_bar_utc.dt.tz_convert(CT).dt.hour * 60
               + nt.signal_bar_utc.dt.tz_convert(CT).dt.minute)
    assert (sig_min >= 9 * 60 + 59).all() and (sig_min <= 10 * 60 + 5).all()


# ------------------------------------------------------------ null records / variance

def _fake_ctx(pos_side=0, ct_minute=0, ts_min=0):
    from types import SimpleNamespace
    return SimpleNamespace(pos_side=pos_side, ct_minute=ct_minute, ts_min=ts_min)


def _inputs(records):
    return {"per_year": {2019: 0}, "sessions_by_year": {2019: [pd.Timestamp("2019-01-02")]},
            "minutes": [0], "records": records}


def test_null_slots_are_compared_in_session_order_not_clock_order():
    # slot 08:30 CT (510). The session opens 17:00 CT (1020) the evening
    # before, so at 17:00 and at 23:59 the slot is still in the future.
    assert v.session_offset(1020) == 0 and v.session_offset(0) == 420
    assert v.session_offset(510) == 930 and v.session_offset(959) == 1379
    mr = v.MatchedRandom(1, _inputs([(10, None, None)]))
    mr._queue = [510]
    for early in (1020, 1100, 1439, 0, 300, 509):
        assert mr.on_bar(_fake_ctx(ct_minute=early)) is None, early
    assert mr.on_bar(_fake_ctx(ct_minute=510)) is not None       # on time
    mr._queue = [510]
    assert mr.on_bar(_fake_ctx(ct_minute=600)) is not None       # carried late
    mr._queue = [1030, 510]           # evening slot sorts before morning slot
    mr._queue.sort(key=v.session_offset)
    assert mr._queue == [1030, 510]


def test_null_entries_follow_the_strategys_time_of_day_with_evening_bars():
    morning = BARS[BARS["session_date"] < pd.Timestamp("2019-02-01")]
    evening = morning.copy()
    for col in ("ts_utc", "ts_chicago"):
        evening[col] = evening[col] - pd.Timedelta(hours=16)   # 09:00 -> 17:00 prev day
    bars = pd.concat([evening, morning]).sort_values("ts_utc").reset_index(drop=True)
    cfg = cfg_2019()
    cfg["periods"]["validation"] = {"start": "2019-01-01", "end": "2019-12-31"}
    pdata = v.load_period("nq", "validation", cfg, ENG, lambda *a: (bars, None))
    trades, daily = v.backtest(pdata, Edge(), SPEC, ENG)
    assert len(trades) > 15
    inp = v.null_inputs(trades, daily, 0.25)
    for seed in (1, 2, 3):
        nt, _ = v.backtest(pdata, v.MatchedRandom(seed, inp), SPEC, ENG)
        assert len(nt) > 10
        ct = nt["entry_ct"].dt.hour * 60 + nt["entry_ct"].dt.minute
        assert ((ct >= 10 * 60) & (ct <= 10 * 60 + 6)).all(), sorted(set(ct))


def test_null_sampled_record_keeps_stop_target_and_hold_from_the_same_trade():
    records = [(10, 20, 5), (11, None, None), (12, 22, 7)]
    mr = v.MatchedRandom(1, _inputs(records))
    mr._queue = [0] * 300
    seen = set()
    for _ in range(300):
        sig = mr.on_bar(_fake_ctx())
        seen.add((sig.stop_ticks, sig.target_ticks, mr._next_hold))
    assert seen == set(records)            # whole records, never mixed fields


def test_stop_target_exits_get_no_max_hold_and_signal_exits_get_theirs():
    # a trade that exited by stop/target/cutoff: the null is never timed out
    mr = v.MatchedRandom(1, _inputs([(11, None, None)]))
    mr._queue = [0]
    assert mr.on_bar(_fake_ctx()).stop_ticks == 11
    for minute in range(0, 5000, 7):
        assert mr.on_bar(_fake_ctx(pos_side=1, ts_min=minute)) is None
    # a trade that exited by flat signal after 5 minutes: flat after 5 minutes
    mr = v.MatchedRandom(1, _inputs([(10, 20, 5)]))
    mr._queue = [0]
    mr.on_bar(_fake_ctx())
    assert mr.on_bar(_fake_ctx(pos_side=1, ts_min=1000)) is None   # entry bar
    for m in (1001, 1002, 1003):
        assert mr.on_bar(_fake_ctx(pos_side=1, ts_min=m)) is None
    sig = mr.on_bar(_fake_ctx(pos_side=1, ts_min=1004))            # exits at +5
    assert sig is not None and sig.side == "flat"


def test_trade_stats_and_variance_diagnostic_ratio_and_warning():
    t = _trade_frame()
    t["net_pnl"] = [10.0, -10.0, 20.0, -20.0, 30.0, -30.0]
    daily = pd.DataFrame({"net_pnl": [10.0, -10.0, 30.0, -30.0]})
    st = v.trade_stats(t, daily)
    assert st["daily_std"] == pytest.approx(daily.net_pnl.std(ddof=1))
    assert st["trade_std"] == pytest.approx(t.net_pnl.std(ddof=1))
    assert st["reasons"] == {"signal": 2, "stop": 2, "target": 1, "cutoff": 1}
    assert st["mean_hold"] == pytest.approx(np.mean([4, 8, 15, 2, 21, 9]))
    strat = {**st, "daily_std": 10.0}
    low = [{"daily_std": 6.0, "trade_std": 1.0, "mean_hold": 5.0, "reasons": {"stop": 1}, "n": 1},
           {"daily_std": 8.0, "trade_std": 3.0, "mean_hold": 7.0, "reasons": {"signal": 3}, "n": 3}]
    d = v.variance_diagnostic(strat, low, [0.80, 1.25])
    assert d["ratio"] == pytest.approx(0.7) and "LOWER variance" in d["warning"]
    assert "IN FAVOUR of the strategy" in d["warning"]
    assert d["null"]["mean_hold"] == 6.0 and d["null"]["trade_std"] == 2.0
    assert d["null"]["reason_share"] == {"signal": 0.75, "stop": 0.25}
    ok = v.variance_diagnostic(strat, [{**low[0], "daily_std": 10.0}], [0.80, 1.25])
    assert ok["ratio"] == 1.0 and ok["warning"] is None
    high = v.variance_diagnostic(strat, [{**low[0], "daily_std": 13.0}], [0.80, 1.25])
    assert "HIGHER variance" in high["warning"] and "AGAINST" in high["warning"]
    narrow = v.variance_diagnostic(strat, low, [0.60, 1.25])    # band from config
    assert narrow["warning"] is None


def test_variance_diagnostic_is_in_the_report_and_the_journal_row(tmp_path, reg):
    entry = entry_for(Edge(), reg)
    R = run_validate(entry, lambda ov: Edge(**(ov or {})), tmp_path)
    var = R["var"]
    assert set(var["strategy"]) == {"daily_std", "trade_std", "mean_hold", "reason_share"}
    assert var["strategy"]["reason_share"] == {"signal": 1.0}
    assert var["null"]["reason_share"].get("signal", 0) > 0.99      # same exits
    # the planted edge earns exactly $10 every session (std 0), the null does not
    assert var["strategy"]["daily_std"] == 0 and var["ratio"] == float("inf")
    assert "HIGHER variance" in var["warning"]
    same = v.variance_diagnostic({"daily_std": 0.0, "trade_std": 0.0, "mean_hold": 1.0,
                                  "reasons": {"stop": 1}, "n": 1},
                                 [{"daily_std": 0.0, "trade_std": 0.0, "mean_hold": 1.0,
                                   "reasons": {"stop": 1}, "n": 1}], [0.8, 1.25])
    assert same["ratio"] == 1.0 and same["warning"] is None
    text = v.render_report(R, cfg_2019())
    assert "## Variance diagnostic" in text and "daily P&L std $" in text
    assert "exit mix" in text and "Daily std ratio null/strategy" in text
    # force a warning: the text appears at the top and in the console table
    R["var"] = v.variance_diagnostic(
        {**var["strategy"], "reasons": {"stop": 1}, "daily_std": 100.0},
        [{"daily_std": 10.0, "trade_std": 1.0, "mean_hold": 1.0, "reasons": {"stop": 1}, "n": 1}],
        cfg_2019()["gates"]["variance_ratio_warn"])
    assert "WARNING: null daily P&L std is 0.10x" in v.render_report(R, cfg_2019())
    assert "WARNING null daily P&L std" in v.gate_table(R)
    p = v.write_outputs(R, cfg_2019(), tmp_path / "rep", tmp_path / "runs.csv")
    row = pd.read_csv(tmp_path / "runs.csv").iloc[-1]
    assert row.daily_std_ratio == pytest.approx(0.1) and bool(row.var_warning)
    assert row.strat_daily_std == 100.0 and row.null_daily_std == 10.0
    assert row.strat_hold_min == 1.0 and row.null_hold_min == 1.0


def test_journal_header_migration_keeps_old_rows(tmp_path):
    path = tmp_path / "runs.csv"
    old = v.RUN_FIELDS[:-6]
    with open(path, "w", newline="", encoding="utf-8") as f:
        import csv as _csv
        w = _csv.writer(f)
        w.writerow(old)
        w.writerow(["x"] * len(old))
    v._append_row(path, v.RUN_FIELDS, {"validation_id": "new", "var_warning": True})
    rows = pd.read_csv(path, dtype=str, keep_default_na=False)
    assert list(rows.columns) == v.RUN_FIELDS
    assert rows.validation_id.tolist() == ["x", "new"]
    assert rows.var_warning.tolist() == ["", "True"]
    assert rows.loc[0, "report"] == "x"          # old values untouched
    bad = tmp_path / "bad.csv"
    bad.write_text("other,header\n1,2\n")
    with pytest.raises(RuntimeError, match="header"):
        v._append_row(bad, v.RUN_FIELDS, {})


# ------------------------------------------------------------ planted edge

def test_planted_edge_passes_g1_and_g2_and_the_dummy_fails_g2(tmp_path, reg):
    entry = entry_for(Edge(), reg)
    R = run_validate(entry, lambda ov: Edge(**(ov or {})), tmp_path)
    b = R["base"]
    assert (b["n"], b["net"]) == (250, 2500.0)     # (5 - 2) ticks * $5 - $5 fees = $10 x 250
    assert b["exp_r"] == pytest.approx(0.05)
    assert R["gates"]["G0"]["status"] == "PASS"
    assert R["gates"]["G1"]["status"] == "PASS"
    assert R["p"]["net"] == pytest.approx(1 / 41)            # beats all 40 null runs
    assert R["gates"]["G2"]["status"] == "PASS"
    assert R["null"]["realised_ratio"] == pytest.approx(1.0)
    assert max(R["null"]["net"]) < 2500
    # cost stress: 1 tick of edge left, fees 7.5 -> -$2.50 per trade
    assert R["stress"]["net"] == pytest.approx(-625.0)
    assert R["gates"]["G3"]["status"] == "FAIL"
    assert R["gates"]["G4"]["status"] == "PASS"
    assert R["gates"]["G6"]["status"] == "N/A"
    assert R["verdict"] == "FAIL"                  # G3/G5 fail; edge is too thin

    dreg = tmp_path / "dummy_registry.csv"
    dummy = DummyStrategy(seed=7, entry_prob=0.02)
    dentry = entry_for(dummy, dreg, module="example_dummy")
    params = json.loads(dentry["params"])
    D = run_validate(dentry, lambda ov: DummyStrategy(**{**params, **(ov or {})}),
                     tmp_path)
    assert D["base"]["n"] == 296 and D["base"]["net"] < 0
    assert D["p"]["net"] == pytest.approx(DUMMY_P)           # fixed seeds: exact
    assert D["gates"]["G1"]["status"] == "FAIL"
    assert D["gates"]["G2"]["status"] == "FAIL"
    assert D["verdict"] == "FAIL"
    assert D["null"]["realised_ratio"] < 0.9                 # short bars: warns
    assert "null realised only" in v.render_report(D, cfg_2019())


# ------------------------------------------------------------ stress / sensitivity

def test_cost_stress_uses_two_tick_slippage_and_fees_times_1_5():
    cfg = cfg_2019()
    pdata = v.load_period("nq", "validation", cfg, ENG, LOADER)
    base = v.metrics(v.backtest(pdata, Edge(), SPEC, ENG)[0], 1)
    st = v.run_stress(pdata, lambda ov: Edge(), SPEC, ENG, 1, cfg)
    assert base["net"] == 2500.0
    assert st["net"] == pytest.approx(250 * (1 * 0.25 * 20 - 2 * 2.5 * 1.5))
    cfg["gates"]["g3"] = {"slippage_ticks": 3, "fee_multiplier": 1.0}
    st3 = v.run_stress(pdata, lambda ov: Edge(), SPEC, ENG, 1, cfg)
    assert st3["net"] == pytest.approx(250 * ((5 - 6) * 5 - 5))   # 5-tick edge, 6 ticks slip, $5 fees


def test_sensitivity_values_rounding_clamping_and_duplicates():
    steps = [-0.20, -0.10, 0.10, 0.20]
    keep, dropped = v.sensitivity_values(40, {"type": "int", "min": 1, "max": 4000}, steps)
    assert keep == [(-0.2, 32), (-0.1, 36), (0.1, 44), (0.2, 48)] and dropped == []
    keep, dropped = v.sensitivity_values(7, {"type": "int", "min": 1, "max": 4000}, steps)
    # base 7: 5.6 -> 6, 6.3 -> 6 (duplicate), 7.7 -> 8, 8.4 -> 8 (duplicate)
    assert keep == [(-0.2, 6), (0.1, 8)] and dropped == [(-0.1, 6), (0.2, 8)]
    # base 3: -10% -> 2.7 -> 3 (same as base, dropped); +10% -> 3.3 -> 3 dropped
    keep, dropped = v.sensitivity_values(3, {"type": "int", "min": 1, "max": 4000}, steps)
    assert keep == [(-0.2, 2), (0.2, 4)] and [d[0] for d in dropped] == [-0.1, 0.1]
    # clamping to min/max
    keep, _ = v.sensitivity_values(40, {"type": "int", "min": 35, "max": 45}, steps)
    assert keep == [(-0.2, 35), (-0.1, 36), (0.1, 44), (0.2, 45)]
    # floats are not rounded, only clamped
    keep, _ = v.sensitivity_values(0.004, {"type": "float", "min": 0.0035, "max": 0.0045}, steps)
    assert keep == [(-0.2, 0.0035), (-0.1, 0.0036), (0.1, 0.0044), (0.2, 0.0045)]
    # duplicates after clamping are dropped
    keep, dropped = v.sensitivity_values(40, {"type": "int", "min": 38, "max": 42}, steps)
    assert keep == [(-0.2, 38), (0.1, 42)]
    assert dropped == [(-0.1, 38), (0.2, 42)]


def test_run_sensitivity_runs_each_variation_and_reports_the_worst(reg):
    cfg = cfg_2019()
    pdata = v.load_period("nq", "validation", cfg, ENG, LOADER)
    entry = entry_for(Edge(), reg)
    s = v.run_sensitivity(pdata, entry, lambda ov: Edge(**(ov or {})), SPEC, ENG,
                          1, cfg, base_net1=2500.0)
    assert [(r["step"], r["value"]) for r in s["rows"]] == [
        (-0.2, 32), (-0.1, 36), (0.1, 44), (0.2, 48)]
    assert all(r["net"] == 2500.0 for r in s["rows"])      # stop never hit
    assert s["share_profitable"] == 1.0 and not s["any_below_floor"]
    assert s["floor"] == 1250.0 and s["worst"]["net"] == 2500.0


# ------------------------------------------------------------ gates from config

def _R(**over):
    R = {"base": {"n": 150, "net": 1000.0, "exp_r": 0.1},
         "alpha_used": 0.05, "alpha_raw": 0.05, "family_runs": 1,
         "p": {"net": 0.03}, "stress": {"net": 500.0},
         "sens": {"rows": [1], "share_profitable": 0.8, "any_below_floor": False,
                  "worst": {"param": "p", "step": -0.2, "net": 800.0},
                  "base_net": 1000.0, "floor": 500.0},
         "null": {"ts_net": [-100.0] * 10, "ts_pass": [5.0] * 10},
         "ts": {"exp_net": 50.0, "pass_pct": 20.0}, "wf": {"net": 10.0, "n": 5}}
    R.update(over)
    return R


def test_gate_thresholds_come_from_config():
    cfg = cfg_2019()
    out = v.evaluate_gates(_R(), cfg)
    assert out["verdict"] == "PASS"
    assert all(g["status"] in ("PASS", "N/A") for g in out["gates"].values())
    c = copy.deepcopy(cfg); c["gates"]["g0_min_trades"] = 151
    assert v.evaluate_gates(_R(), c)["verdict"] == "INSUFFICIENT EVIDENCE"
    c = copy.deepcopy(cfg); c["gates"]["g4"]["min_share_profitable"] = 0.9
    assert v.evaluate_gates(_R(), c)["gates"]["G4"]["status"] == "FAIL"
    c = copy.deepcopy(cfg); c["gates"]["g5_null_percentile"] = 95
    R = _R(null={"ts_net": [100.0] * 10, "ts_pass": [5.0] * 10})
    assert v.evaluate_gates(R, c)["gates"]["G5"]["status"] == "FAIL"
    assert v.evaluate_gates(_R(alpha_used=0.02), cfg)["gates"]["G2"]["status"] == "FAIL"
    assert v.evaluate_gates(_R(wf={"net": -1.0, "n": 5}), cfg)["gates"]["G6"]["status"] == "FAIL"
    assert v.evaluate_gates(_R(wf=None), cfg)["gates"]["G6"]["status"] == "N/A"


def test_g4_fails_when_base_net_is_not_positive_or_a_variation_collapses():
    cfg = cfg_2019()
    s = _R()["sens"]
    assert v.evaluate_gates(_R(sens={**s, "base_net": -5.0}), cfg)["gates"]["G4"]["status"] == "FAIL"
    assert v.evaluate_gates(_R(sens={**s, "base_net": 0.0}), cfg)["gates"]["G4"]["status"] == "FAIL"
    assert v.evaluate_gates(_R(sens={**s, "any_below_floor": True}), cfg)["gates"]["G4"]["status"] == "FAIL"


def test_insufficient_evidence_is_not_fail_or_pass():
    out = v.evaluate_gates(_R(base={"n": 99, "net": 1e6, "exp_r": 1.0}), cfg_2019())
    assert out["gates"]["G0"]["status"] == "FAIL"
    assert out["verdict"] == "INSUFFICIENT EVIDENCE"


# ------------------------------------------------------------ walk-forward

def test_walk_forward_windows_dates_and_no_overlap():
    w = v.wf_windows("2010-06-07", "2018-12-31", 3, 1, 1)
    assert len(w) == 6
    assert w[0] == tuple(pd.Timestamp(x) for x in
                         ("2010-06-07", "2012-12-31", "2013-01-01", "2013-12-31"))
    assert w[1][0] == pd.Timestamp("2011-01-01") and w[1][2] == pd.Timestamp("2014-01-01")
    assert w[-1][3] == pd.Timestamp("2018-12-31")
    for tr_s, tr_e, te_s, te_e in w:
        assert tr_s < tr_e < te_s <= te_e
        assert tr_s >= pd.Timestamp("2010-06-07") and te_e <= pd.Timestamp("2018-12-31")
    assert v.wf_windows("2010-06-07", "2012-12-31", 3, 1, 1) == []
    assert len(v.wf_windows("2010-01-01", "2013-12-31", 3, 1, 1)) == 1


def test_walk_forward_picks_best_train_param_and_joins_test_years_only():
    cfg = cfg_2019()
    cfg["periods"]["development"] = {"start": "2010-01-01", "end": "2014-12-31"}
    dates = pd.DatetimeIndex([d for y in range(2010, 2015)
                              for d in pd.bdate_range(f"{y}-03-01", periods=12)])
    bars = synth(dates)
    loader = lambda m, s, e, h: (bars, None)  # noqa: E731
    dev = v.load_period("nq", "development", cfg, ENG, loader)
    wf = v.run_walk_forward({"side": ["sell", "buy"]}, dev,
                            lambda ov: GridStrat(**(ov or {})), SPEC, ENG, 1, cfg)
    assert wf["grid_points"] == 2 and len(wf["windows"]) == 2
    w0, w1 = wf["windows"]
    assert (w0["train"], w0["test"]) == ("2010-01-01..2012-12-31", "2013-01-01..2013-12-31")
    assert (w1["train"], w1["test"]) == ("2011-01-01..2013-12-31", "2014-01-01..2014-12-31")
    assert w0["chosen"] == {"side": "buy"} == w1["chosen"]   # the planted edge is long
    assert w0["test_trades"] == w1["test_trades"] == 12
    assert w0["test_net"] == pytest.approx(12 * 10.0)
    assert wf["n"] == 24 and wf["net"] == pytest.approx(240.0)   # 2013 + 2014 only


# ------------------------------------------------------------ holdout / outputs

def test_holdout_dates_are_refused_everywhere(reg):
    cfg = cfg_2019()
    cfg["periods"]["validation"]["end"] = "2023-01-05"
    with pytest.raises(bt.HoldoutError):
        v.check_periods(cfg, "2023-01-01")
    entry = entry_for(Edge(), reg)
    with pytest.raises(bt.HoldoutError):
        v.validate(entry, "nq", cfg, loader=LOADER, factory=lambda ov: Edge(),
                   spec=SPEC, eng=ENG, rules=RULES, other=False, log=lambda *a: None)
    cfg = cfg_2019()
    cfg["periods"]["development"]["start"] = "2023-01-01"
    with pytest.raises(bt.HoldoutError):
        v.check_periods(cfg, "2023-01-01")
    late = synth(pd.bdate_range("2023-01-03", periods=3))
    with pytest.raises(bt.HoldoutError):
        bt.prepare(late, None, ENG)                      # engine guard still there
    real = v.load_vconfig()
    assert real["periods"]["validation"] == {"start": "2019-01-01", "end": "2022-12-31"}
    assert real["periods"]["development"] == {"start": "2010-06-07", "end": "2018-12-31"}


def test_market_must_be_registered(reg, tmp_path):
    entry = entry_for(Edge(), reg, markets=("es",))
    with pytest.raises(v.RegistryError, match="registered for es"):
        run_validate(entry, lambda ov: Edge(), tmp_path)


def test_report_and_journal_row_written_append_only(tmp_path, reg):
    entry = entry_for(Edge(), reg)
    R = run_validate(entry, lambda ov: Edge(**(ov or {})), tmp_path)
    runs, rep_dir = tmp_path / "runs.csv", tmp_path / "reports"
    p1 = v.write_outputs(R, cfg_2019(), rep_dir, runs)
    p2 = v.write_outputs(R, cfg_2019(), rep_dir, runs)      # same day: new name
    assert p1 != p2 and p1.exists() and p2.exists()
    rows = pd.read_csv(runs)
    assert len(rows) == 2
    r = rows.iloc[0]
    assert (r.strategy_id, r.market, r.verdict, r.G2) == ("edge-1.0.0", "nq", "FAIL", "PASS")
    assert r.alpha_raw == 0.05 and r.alpha_used == 0.05 and r.family_runs == 1
    assert r.report == p1.name and p1.name.startswith("edge-1.0.0_nq_validation_")
    text = p1.read_text(encoding="utf-8")
    for needle in ("## Verdict: FAIL", "G2 beats random", "alpha used", "Sensitivity",
                   "n/a: the strategy declares no parameter grid", "Holdout (2023+) not loaded"):
        assert needle in text


def test_advisory_other_market_is_reported_and_not_a_gate(tmp_path, reg):
    entry = entry_for(Edge(), reg)
    R = run_validate(entry, lambda ov: Edge(**(ov or {})), tmp_path, other=True)
    assert R["other"]["market"] == "es" and R["other"]["n"] == 250
    assert "G7" not in R["gates"]
    assert "Advisory: es" in v.render_report(R, cfg_2019())
