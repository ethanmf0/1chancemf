"""Tests for research/validation.py. Synthetic data only; every random seed is
fixed so the p-values below are exact and the tests are deterministic."""
import copy
import json

import numpy as np
import pandas as pd
import pytest

from research import backtester as bt
from research import topstep_sim as ts
from research import trials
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
                runs_path=tmp_path / "runs.csv", other=False, log=lambda *a: None,
                ledger=trials.Ledger(tmp_path / "trials.csv", tmp_path / "trials"))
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
    old = v.RUN_FIELDS[:v.RUN_FIELDS.index("strat_daily_std")]   # header before the variance columns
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
         "ts": {"exp_net": 50.0, "pass_pct": 20.0}, "wf": {"net": 10.0, "n": 5},
         # validator 1.1.0 inputs (G7-G9), all passing
         "delay": {"net": 400.0, "n": 150, "exp_r": 0.05, "bars": 1},
         "conc": {"n": 150, "k": 8, "share": 0.05, "net_wo_best": 300.0,
                  "best_year": 2020, "net_wo_best_year": 200.0},
         "ci": {"mean": 1.0, "low": 0.2, "high": 1.8, "ci": 0.9, "block": 5},
         # validator 1.2.0 inputs (G10-G13), all passing; G11 needs the grid's PBO
         "dsr": {"prob": 0.97, "sr": 2.0, "sr0": 0.5, "mode": "family", "n_raw": 5, "n_eff": 3},
         "shuffle": {"mode": "intraday", "percentile": 95.0,
                     "kinds": {"intraday": {"p": 200.0, "nets": [0.0] * 20}}},
         "noise": {"nets": [900.0] * 20, "median": 900.0, "ticks": 1, "share": 0.5}}
    R["wf"] = {"net": 10.0, "n": 5, "pbo": {"pbo": 0.1, "n_variants": 4, "n_combos": 12870,
                                            "slope": -0.1}}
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
    # the advisory run adds no gate and changes no gate (G7-G9 are real gates
    # since validator 1.1.0, so check against a run without the advisory)
    assert set(R["gates"]) == {f"G{i}" for i in range(14)}     # G10-G13 since 1.2.0
    R0 = run_validate(entry, lambda ov: Edge(**(ov or {})), tmp_path, other=False)
    assert R["gates"] == R0["gates"] and R["verdict"] == R0["verdict"]
    assert "Advisory: es" in v.render_report(R, cfg_2019())


# ------------------------------------------------------------ validator 1.1.0: G7-G9, regimes

def _trades(nets, years):
    return pd.DataFrame({"session_date": [pd.Timestamp(f"{y}-06-03") for y in years],
                         "net_pnl": [float(x) for x in nets]})


def test_g8_best_share_rounds_up_to_whole_trades():
    for n, k in ((100, 5), (101, 6), (20, 1), (1, 1), (119, 6), (121, 7)):
        c = v.concentration(_trades([1.0] * n, [2019] * n), 1, 0.05)
        assert c["k"] == k, n
    assert v.concentration(_trades([], []), 1, 0.05)["k"] == 0


def test_g8_removes_best_trades_and_best_year_pass_and_fail():
    cfg = cfg_2019()
    # pass: 20 x +10 in 2019, 20 x +10 in 2020 -> k=2; tie on years -> 2019 first
    c = v.concentration(_trades([10] * 40, [2019] * 20 + [2020] * 20), 2, 0.05)
    assert (c["k"], c["net_wo_best"]) == (2, 2 * (400 - 20))
    assert (c["best_year"], c["best_year_net"], c["net_wo_best_year"]) == (2019, 400, 400)
    assert v.evaluate_gates(_R(conc=c), cfg)["gates"]["G8"]["status"] == "PASS"
    # fail (a) only: 95 x -1 and 5 x +100 -> without the best 5 trades: -95.
    # Years: 2019 2x100-30 = 170, 2020 2x100-30 = 170, 2021 100-35 = 65;
    # best year 2019 (tie -> first), without it 235 > 0
    nets = [100] * 2 + [-1] * 30 + [100] * 2 + [-1] * 30 + [100] + [-1] * 35
    years = [2019] * 32 + [2020] * 32 + [2021] * 36
    c = v.concentration(_trades(nets, years), 1, 0.05)
    assert (c["k"], c["net_wo_best"], c["best_year"], c["net_wo_best_year"]) == (5, -95, 2019, 235)
    assert v.evaluate_gates(_R(conc=c), cfg)["gates"]["G8"]["status"] == "FAIL"
    # fail (b): 2019 40 x +25, 2020 2 x -5 -> k=3: 1000-75-10 = 915; without 2019: -10
    c = v.concentration(_trades([25] * 40 + [-5] * 2, [2019] * 40 + [2020] * 2), 1, 0.05)
    assert (c["k"], c["net_wo_best"], c["best_year"], c["net_wo_best_year"]) == (3, 915, 2019, -10)
    out = v.evaluate_gates(_R(conc=c), cfg)
    assert out["gates"]["G8"]["status"] == "FAIL" and out["verdict"] == "FAIL"
    # one year only: removing it leaves 0 -> fail
    c = v.concentration(_trades([10] * 30, [2019] * 30), 1, 0.05)
    assert c["net_wo_best_year"] == 0
    assert v.evaluate_gates(_R(conc=c), cfg)["gates"]["G8"]["status"] == "FAIL"


def test_g9_positive_series_passes_zero_mean_fails_and_seed_is_fixed():
    cfg = cfg_2019()
    rng = np.random.default_rng(0)
    pos = 10 + rng.normal(0, 1, 500)
    a = v.daily_ci(pos, 1, cfg)
    assert a["resamples"] == 10000 and a["block"] == 5
    assert 9 < a["low"] < a["mean"] < a["high"] < 11
    assert v.evaluate_gates(_R(ci=a), cfg)["gates"]["G9"]["status"] == "PASS"
    noise = rng.normal(0, 10, 500)
    noise -= noise.mean()
    z = v.daily_ci(noise, 1, cfg)
    assert z["low"] < 0 < z["high"]
    out = v.evaluate_gates(_R(ci=z), cfg)
    assert out["gates"]["G9"]["status"] == "FAIL" and out["verdict"] == "FAIL"
    assert v.daily_ci(pos, 1, cfg) == a                       # same seed, same interval
    c2 = copy.deepcopy(cfg); c2["defaults"]["bootstrap_seed"] = 2
    assert v.daily_ci(pos, 1, c2)["low"] != a["low"]
    # contracts scale the interval linearly
    assert v.daily_ci(pos, 3, cfg)["low"] == pytest.approx(3 * a["low"])
    # 90% two-sided -> 5th and 95th percentile of the resampled means
    idx = ts.make_paths(500, 10000, 500, 5, 1)
    means = pos[idx].mean(axis=1)
    assert a["low"] == pytest.approx(np.percentile(means, 5))
    assert a["high"] == pytest.approx(np.percentile(means, 95))


def test_one_failing_new_gate_makes_the_verdict_fail():
    cfg = cfg_2019()
    assert v.evaluate_gates(_R(), cfg)["verdict"] == "PASS"
    d, c, ci = _R()["delay"], _R()["conc"], _R()["ci"]
    for over, gate in ((dict(delay={**d, "net": -1.0}), "G7"),
                       (dict(delay={**d, "net": 0.0}), "G7"),
                       (dict(conc={**c, "net_wo_best": -1.0}), "G8"),
                       (dict(conc={**c, "net_wo_best_year": 0.0}), "G8"),
                       (dict(ci={**ci, "low": -0.01}), "G9"),
                       (dict(ci={**ci, "low": 0.0}), "G9"),
                       (dict(delay=None), "G7"), (dict(ci={**ci, "low": None}), "G9")):
        out = v.evaluate_gates(_R(**over), cfg)
        assert out["gates"][gate]["status"] == "FAIL", over
        assert out["verdict"] == "FAIL", over


def test_session_vol_uses_only_past_returns_and_ignores_rolls():
    closes = np.array([100, 101, 100, 102, 103, 101, 104, 104, 105, 103, 102, 106, 107.0])
    offs = np.zeros(len(closes))
    vol = v.session_vol(closes, offs, 3)
    r = np.log(closes[1:] / closes[:-1])                 # r[i] = return of session i+1
    assert np.isnan(vol[:4]).all()                       # needs returns of sessions 1..3
    assert vol[4] == pytest.approx(np.std(r[0:3], ddof=1))
    assert vol[12] == pytest.approx(np.std(r[8:11], ddof=1))
    # changing session 10's close changes nothing up to and including day 10
    c2 = closes.copy(); c2[10] = 150.0
    v2 = v.session_vol(c2, offs, 3)
    np.testing.assert_array_equal(v2[:11], vol[:11])
    assert v2[11] != vol[11]
    # a roll: the old contract traded 10 below the new one (offset 10 -> 0),
    # flat prices in each contract give zero returns, not a +10% jump
    rv = v.session_vol([100, 100, 100, 110, 110, 110, 110], [10, 10, 10, 0, 0, 0, 0], 3)
    assert np.nanmax(rv) == 0.0


def test_vol_buckets_cut_points_and_unknown_days():
    cuts, b = v.vol_buckets([0, 1, 2, 3, 4, 5, 6, np.nan], 3)
    assert cuts.tolist() == [2.0, 4.0]
    assert b.tolist() == [0, 0, 0, 1, 1, 2, 2, -1]     # vol == cut point -> lower bucket
    cuts, b = v.vol_buckets(np.arange(1.0, 10.0), 3)
    assert cuts == pytest.approx([1 + 8 / 3, 1 + 16 / 3])
    assert b.tolist() == [0, 0, 0, 1, 1, 1, 2, 2, 2]


def _regime_bars(n_days, bump_day=None):
    """Bars 14:55-15:04 CT per day; the 14:59 bar's close is the day's close."""
    rng = np.random.default_rng(3)
    dates = pd.bdate_range("2019-01-02", periods=n_days)
    frames = []
    for i, d in enumerate(dates):
        t = pd.date_range(f"{d:%Y-%m-%d} 14:55", periods=10, freq="min", tz=CT)
        o = 100 + rng.normal(0, 1, 10).round(2)
        c = o + 0.25
        if bump_day is not None and i >= bump_day:
            o, c = o + 5 * (i - bump_day + 1), c + 5 * (i - bump_day + 1)
        frames.append(pd.DataFrame({
            "ts_utc": t.tz_convert("UTC"), "ts_chicago": t,
            "session_date": pd.Timestamp(d.date()), "open": o, "high": np.maximum(o, c),
            "low": np.minimum(o, c), "close": c, "volume": 1, "instrument_id": 1,
            "is_roll": False, "adj_offset": 0.0, "excluded": False}))
    return pd.concat(frames, ignore_index=True)


def test_session_close_is_the_bar_before_the_cutoff_and_future_bars_do_not_move_vol():
    b = _regime_bars(40)
    prep = bt.prepare(b, None, ENG)
    dates, closes, _ = v.session_closes(prep)
    first = b[b.session_date == dates[0]]
    assert closes[0] == first.loc[first.ts_chicago.dt.minute == 59, "close"].item()   # 14:59 bar
    vol = v.session_vol(*v.session_closes(prep)[1:], 20)
    b2 = _regime_bars(40, bump_day=30)                  # change every bar from day 30 on
    vol2 = v.session_vol(*v.session_closes(bt.prepare(b2, None, ENG))[1:], 20)
    np.testing.assert_array_equal(vol2[:31], vol[:31])  # day 30's vol uses days <= 29
    assert not np.allclose(vol2[31:], vol[31:])
    # buckets against FIXED cut points are therefore unchanged too
    cuts = np.quantile(vol[20:], [1 / 3, 2 / 3])
    np.testing.assert_array_equal(np.searchsorted(cuts, vol[20:31]),
                                  np.searchsorted(cuts, vol2[20:31]))


def test_new_gates_end_to_end_report_and_journal(tmp_path, reg):
    entry = entry_for(Edge(), reg)
    R = run_validate(entry, lambda ov: Edge(**(ov or {})), tmp_path)
    # G7: signal at 09:59 now fills at the 10:01 open; Edge sees its position
    # at 10:01 and sends flat, filled at the 10:03 open (missing the 10:00 edge)
    exp = 0.0
    for _, day in BARS.groupby("session_date"):
        op = day.set_index(day.ts_chicago.dt.strftime("%H:%M"))["open"]
        exp += ((op["10:03"] - 0.25) - (op["10:01"] + 0.25)) * 20 - 5
    dl = R["delay"]
    assert dl["n"] == 250 and dl["net"] == pytest.approx(exp) and dl["net"] < 0
    assert dl["dropped"] == 0
    assert R["gates"]["G7"]["status"] == "FAIL"
    # G8: 250 x $10 -> best 13 removed: 2370; only 2019 -> 0 without it
    c = R["conc"]
    assert (c["k"], c["net_wo_best"], c["best_year"], c["net_wo_best_year"]) == (13, 2370, 2019, 0)
    assert R["gates"]["G8"]["status"] == "FAIL"
    # G9: every day +$10 exactly -> interval [10, 10]
    assert R["ci"]["low"] == pytest.approx(10) and R["ci"]["high"] == pytest.approx(10)
    assert R["gates"]["G9"]["status"] == "PASS"
    # regimes: one year; no warm-up bars here, and 20 returns need 21 closes,
    # so the first 21 sessions have no vol (unknown)
    rg = R["regime"]
    assert [(r["key"], r["days"], r["n"], r["net"]) for r in rg["by_year"]] == [(2019, 250, 250, 2500)]
    unknown = [r for r in rg["by_vol"] if r["key"] == -1]
    assert unknown and unknown[0]["days"] == 21
    assert sum(r["days"] for r in rg["by_vol"]) == 250
    assert sum(r["n"] for r in rg["by_vol"]) == 250
    assert len(rg["by_vol"]) == 4 and len(rg["cuts_ann"]) == 2
    runs, rep = tmp_path / "runs.csv", tmp_path / "reports"
    p = v.write_outputs(R, cfg_2019(), rep, runs)
    row = pd.read_csv(runs, dtype=str, keep_default_na=False).iloc[0]
    assert (row.G7, row.G8, row.G9, row.validator_version) == ("FAIL", "FAIL", "PASS", "1.2.0")
    assert float(row.delay_net) == pytest.approx(round(exp, 2))
    assert (row.net_wo_best5pct, row.net_wo_best_year, row.best_year) == ("2370.0", "0.0", "2019")
    assert (float(row.ci_low), float(row.ci_high)) == (10.0, 10.0)
    text = p.read_text(encoding="utf-8")
    for needle in ("G7 delay", "G8 concentration", "G9 bootstrap CI", "## G7 delay",
                   "## G8 profit concentration", "moving-block bootstrap, block 5",
                   "## Regime breakdown (report only, not a gate)", "| unknown |"):
        assert needle in text


def test_migration_from_validator_1_0_0_keeps_old_rows_and_verdicts(tmp_path):
    path = tmp_path / "runs.csv"
    old = v.RUN_FIELDS[:v.RUN_FIELDS.index("G7")]
    assert old[-1] == "var_warning"
    old_row = [f"v{i}" for i in range(len(old))]
    old_row[old.index("verdict")] = "FAIL"
    with open(path, "w", newline="", encoding="utf-8") as f:
        import csv as _csv
        w = _csv.writer(f)
        w.writerow(old)
        w.writerow(old_row)
    v._append_row(path, v.RUN_FIELDS, {"validation_id": "new", "G7": "PASS", "ci_low": 1.5})
    rows = pd.read_csv(path, dtype=str, keep_default_na=False)
    assert list(rows.columns) == v.RUN_FIELDS
    assert rows.iloc[0][old].tolist() == old_row                 # old values untouched
    new_cols = v.RUN_FIELDS[len(old):]
    assert new_cols[:9] == ["G7", "G8", "G9", "delay_net", "net_wo_best5pct",
                            "net_wo_best_year", "best_year", "ci_low", "ci_high"]
    assert rows.iloc[0][new_cols].tolist() == [""] * len(new_cols)
    assert (rows.iloc[1].G7, rows.iloc[1].ci_low) == ("PASS", "1.5")


# ------------------------------------------------------------ validator 1.2.0: G10-G13

def test_each_round2_gate_failing_alone_fails_the_verdict():
    cfg = cfg_2019()
    R0 = _R()
    assert v.evaluate_gates(R0, cfg)["verdict"] == "PASS"
    d, sh, nz, wf = R0["dsr"], R0["shuffle"], R0["noise"], R0["wf"]
    k2 = {"intraday": {"p": 200.0, "nets": []}, "sessions": {"p": 1000.0, "nets": []}}
    for over, gate in ((dict(dsr={**d, "prob": 0.949}), "G10"),
                       (dict(dsr={**d, "prob": None, "reason": "cannot deflate: x"}), "G10"),
                       (dict(dsr=None), "G10"),
                       (dict(wf={**wf, "pbo": {**wf["pbo"], "pbo": 0.21}}), "G11"),
                       (dict(wf={**wf, "pbo": {"error": "too few rows"}}), "G11"),
                       (dict(shuffle={**sh, "kinds": {"intraday": {"p": 1000.0, "nets": []}}}), "G12"),
                       (dict(shuffle={**sh, "mode": "both", "kinds": k2}), "G12"),
                       (dict(shuffle=None), "G12"),
                       (dict(noise={**nz, "median": 499.0}), "G13"),
                       (dict(noise={**nz, "median": -1.0}), "G13"),
                       (dict(noise=None), "G13")):
        out = v.evaluate_gates(_R(**over), cfg)
        assert out["gates"][gate]["status"] == "FAIL", over
        assert out["verdict"] == "FAIL", over
    # boundaries pass
    assert v.evaluate_gates(_R(dsr={**d, "prob": 0.95}), cfg)["gates"]["G10"]["status"] == "PASS"
    assert v.evaluate_gates(_R(noise={**nz, "median": 500.0}), cfg)["gates"]["G13"]["status"] == "PASS"
    c = copy.deepcopy(cfg); c["gates"]["g11"]["max_pbo"] = 0.05
    assert v.evaluate_gates(_R(), c)["gates"]["G11"]["status"] == "FAIL"


def test_g11_is_na_for_single_rule_strategies():
    cfg = cfg_2019()
    for wf in (None, {"net": 10.0, "n": 5, "pbo": None}):
        out = v.evaluate_gates(_R(wf=wf), cfg)
        assert out["gates"]["G11"]["status"] == "N/A" and out["verdict"] == "PASS"


def _noisy_daily(seed, n=250, mu=1.0):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({"session_date": pd.bdate_range("2019-01-02", periods=n),
                         "net_pnl": rng.normal(mu, 10.0, n)})


def test_dsr_block_small_n_rules_and_counting(tmp_path):
    from research import overfit
    cfg = cfg_2019()
    L = trials.Ledger(tmp_path / "t.csv", tmp_path / "d")
    daily = _noisy_daily(1)
    s = trials.series_stats(daily["net_pnl"])
    # counted N = 1 (only this exam): plain probabilistic Sharpe, SR0 = 0
    one = v.dsr_block(daily, "fam", [], cfg, L, "family")
    assert (one["n_raw"], one["sr0"]) == (1, 0.0)
    psr = overfit.probabilistic_sharpe(s["sharpe"] / np.sqrt(252), 0.0, 250, s["skew"], s["kurt"])
    assert one["prob"] == pytest.approx(psr)
    # N >= 2 but fewer than 2 Sharpes (partial rows only): cannot deflate
    for i in range(2):
        L.record(trial_id=f"p{i}", script="s", family="fam", variant="v", params=None,
                 market="nq", daily=None, n_trades=10)
    cant = v.dsr_block(daily, "fam", [], cfg, L, "family")
    assert cant["prob"] is None and cant["reason"].startswith("cannot deflate")
    assert v.evaluate_gates(_R(dsr=cant), cfg)["gates"]["G10"]["status"] == "FAIL"
    # with series: deflated below the single-trial value; partial rows are own clusters
    for i in range(3):
        L.record(trial_id=f"f{i}", script="s", family="fam", variant="v", params=None,
                 market="nq", daily=_noisy_daily(10 + i, mu=0.0), n_trades=10)
    L.record(trial_id="anc", script="s", family="search", variant="v", params=None,
             market="nq", daily=_noisy_daily(20, mu=0.0), n_trades=10)
    L.record(trial_id="other", script="s", family="zzz", variant="v", params=None,
             market="nq", daily=daily, n_trades=10)
    fam = v.dsr_block(daily, "fam", [], cfg, L, "family")
    assert fam["n_raw"] == 6 and fam["n_sharpes"] == 4 and fam["n_eff"] == 6
    assert fam["prob"] < one["prob"] and fam["sr0"] > 0
    anc = v.dsr_block(daily, "fam", ["search"], cfg, L, "family")
    assert anc["n_raw"] == 7
    allm = v.dsr_block(daily, "fam", [], cfg, L, "all")
    # "other" is an identical series: it joins this exam's cluster
    assert allm["n_raw"] == 8 and allm["n_eff"] == 7
    flat = _noisy_daily(1).assign(net_pnl=0.0)
    assert v.dsr_block(flat, "fam", [], cfg, L, "family")["reason"].startswith("Sharpe undefined")


def test_g12_intraday_shuffle_destroys_the_planted_edge_and_sessions_keeps_it():
    cfg = cfg_2019()
    pdata = v.load_period("nq", "validation", cfg, ENG, LOADER)
    make = lambda ov: Edge(**(ov or {}))  # noqa: E731
    real = v.metrics(v.backtest(pdata, Edge(), SPEC, ENG)[0], 1)["net"]
    sh = v.run_shuffle(pdata, make, SPEC, ENG, 1, cfg, "both")
    assert set(sh["kinds"]) == {"intraday", "sessions"} and sh["mode"] == "both"
    intra, sess = sh["kinds"]["intraday"], sh["kinds"]["sessions"]
    assert len(intra["nets"]) == cfg["gates"]["g12"]["seeds"]
    assert real > max(intra["nets"]) and intra["mean"] < 0.3 * real
    # the edge is inside each day, so moving whole days around keeps it
    assert sess["mean"] == pytest.approx(real, rel=0.2)
    out = v.evaluate_gates(_R(base={"n": 250, "net": real, "exp_r": 0.1}, shuffle=sh), cfg)
    assert out["gates"]["G12"]["status"] == "FAIL"
    only = v.run_shuffle(pdata, make, SPEC, ENG, 1, cfg, "intraday")
    out = v.evaluate_gates(_R(base={"n": 250, "net": real, "exp_r": 0.1}, shuffle=only), cfg)
    assert out["gates"]["G12"]["status"] == "PASS"
    with pytest.raises(ValueError):
        v.run_shuffle(pdata, make, SPEC, ENG, 1, cfg, "weekly")


def test_g13_noise_runs_seeds_and_survives_on_a_robust_edge():
    cfg = cfg_2019()
    pdata = v.load_period("nq", "validation", cfg, ENG, LOADER)
    nz = v.run_noise(pdata, lambda ov: Edge(**(ov or {})), SPEC, ENG, 1, cfg)
    assert len(nz["nets"]) == 20 and len(set(nz["nets"])) > 1
    assert nz["median"] > 0
    again = v.run_noise(pdata, lambda ov: Edge(**(ov or {})), SPEC, ENG, 1, cfg)
    assert again["nets"] == nz["nets"]                       # seeds reproducible


def test_walk_forward_reports_the_grid_pbo():
    cfg = cfg_2019()
    cfg["periods"]["development"] = {"start": "2010-01-01", "end": "2014-12-31"}
    dates = pd.DatetimeIndex([d for y in range(2010, 2015)
                              for d in pd.bdate_range(f"{y}-03-01", periods=12)])
    dev = v.load_period("nq", "development", cfg, ENG, lambda m, s, e, h: (synth(dates), None))
    wf = v.run_walk_forward({"side": ["sell", "buy"]}, dev,
                            lambda ov: GridStrat(**(ov or {})), SPEC, ENG, 1, cfg)
    pb = wf["pbo"]
    assert pb["n_variants"] == 2 and pb["n_obs"] == 48 and 0.0 <= pb["pbo"] <= 1.0
    assert pb["pbo"] == 0.0                                  # buy always wins in and out of sample
    one =v.run_walk_forward({"side": ["buy"]}, dev, lambda ov: GridStrat(**(ov or {})),
                             SPEC, ENG, 1, cfg)
    assert one["pbo"] is None


def test_registry_shuffle_mode_and_ancestors(tmp_path):
    reg = tmp_path / "reg.csv"
    old = v.REG_FIELDS[:v.REG_FIELDS.index("ancestors")]
    with open(reg, "w", newline="", encoding="utf-8") as f:
        import csv as _csv
        w = _csv.writer(f)
        w.writerow(old)
        w.writerow(["old-1.0.0"] + [""] * (len(old) - 1))
    sid = v.register(Edge(), "x", "h", ["nq"], SENS, path=reg, ancestors=["search", ""],
                     shuffle_mode="sessions")
    e = v.lookup(sid, reg)
    assert (e["ancestors"], e["shuffle_mode"]) == ("search", "sessions")
    assert v.lookup("old-1.0.0", reg)["shuffle_mode"] == ""          # old row: blank -> intraday
    with pytest.raises(v.RegistryError):
        v.register(GridStrat(), "x", "h", ["nq"], {}, path=reg, shuffle_mode="weekly")


def test_round2_end_to_end_report_journal_and_exam_look(tmp_path, reg):
    sid = v.register(Edge(), "x", "synthetic hypothesis", ["nq"], SENS, path=reg,
                     shuffle_mode="both")
    entry = v.lookup(sid, reg)
    R = run_validate(entry, lambda ov: Edge(**(ov or {})), tmp_path)
    assert R["shuffle"]["mode"] == "both" and R["gates"]["G11"]["status"] == "N/A"
    assert R["gates"]["G12"]["status"] == "FAIL"                  # sessions shuffle keeps a daily edge
    assert R["dsr"]["reason"].startswith("Sharpe undefined")      # +$10 every day exactly
    runs, rep = tmp_path / "runs.csv", tmp_path / "reports"
    p = v.write_outputs(R, cfg_2019(), rep, runs)
    row = pd.read_csv(runs, dtype=str, keep_default_na=False).iloc[0]
    assert (row.G10, row.G11, row.G12, row.validator_version) == ("FAIL", "N/A", "FAIL", "1.2.0")
    assert row.shuffle_mode == "both" and row.shuffle_net_p95.startswith("intraday:")
    assert row.noise_net_median != "" and row.trials_raw == "1"
    text = p.read_text(encoding="utf-8")
    for needle in ("G10 deflated Sharpe", "## G10 deflated Sharpe ratio", "## G11 probability",
                   "## G12 shuffled data (mode both)", "| sessions |", "## G13 price noise"):
        assert needle in text
    L = R["ledger"]
    look = L.rows()
    assert len(look) == 1 and look[0]["exam_look"] == "True" and look[0]["family"] == "edge"
    assert look[0]["trial_id"] == row.validation_id and len(L.load_daily(look[0])) == 250
    # the next exam of the family counts the first one
    R2 = run_validate(entry, lambda ov: Edge(**(ov or {})), tmp_path)
    assert R2["dsr"]["n_raw"] == 2
