"""Tests for research/backtester.py: one test per rule, on small synthetic bars.

Synthetic spec: tick 0.25, $20/point (NQ-like), fee $2.50/side, 1 tick slip.
"""
import json

import numpy as np
import pandas as pd
import pytest

from research import backtester as bt
from research.backtester import (ContractSpec, EngineConfig, HoldoutError,
                                 run_backtest)
from strategies.base import Signal, Strategy
from strategies.example_dummy import DummyStrategy

CT = "America/Chicago"
SPEC = ContractSpec("T", "NQ", 0.25, 20.0, 2.5)
CFG = EngineConfig(slippage_ticks=1, flat_time_ct="15:00",
                   early_close_buffer_min=5, max_fill_gap_min=15,
                   holdout_start="2023-01-01")


# ------------------------------------------------------------ helpers

def make_bars(rows, start="2020-03-03 08:30", session="2020-03-03", inst=1,
              offset=0.0, excluded=False, is_roll=False):
    """rows: list of (open, high, low, close), one per minute."""
    ts = pd.date_range(start, periods=len(rows), freq="min", tz=CT)
    r = np.array(rows, dtype=float)
    df = pd.DataFrame({
        "ts_utc": ts.tz_convert("UTC"), "ts_chicago": ts,
        "session_date": pd.Timestamp(session),
        "open": r[:, 0], "high": r[:, 1], "low": r[:, 2], "close": r[:, 3],
        "volume": 10, "instrument_id": inst, "is_roll": False,
        "adj_offset": offset, "excluded": excluded,
    })
    if is_roll:
        df.loc[0, "is_roll"] = True
    return df


def flat(n, price=100.0):
    return [(price, price + 0.5, price - 0.5, price)] * n


class Scripted(Strategy):
    """Sends the given signals at global bar index (ctx.n - 1)."""
    name, version = "scripted", "1"

    def __init__(self, sigs=None):
        self.sigs = sigs or {}
        self.calls = []
        self.sessions = []

    def on_session_start(self, d):
        self.sessions.append(d)

    def on_bar(self, ctx):
        assert len(ctx.close) == ctx.n          # cannot see past this bar
        assert len(ctx.adj_close) == ctx.n
        self.calls.append(ctx.n - 1)
        return self.sigs.get(ctx.n - 1)


def run(bars, sigs=None, spec=SPEC, cfg=CFG, sessions=None):
    strat = Scripted(sigs)
    res = run_backtest(bars, sessions, strat, spec, cfg)
    return res, strat


def buy(stop=40, target=None, qty=1):
    return Signal("buy", qty, stop, target)


def sell(stop=40, target=None, qty=1):
    return Signal("sell", qty, stop, target)


# ------------------------------------------------------------ fills

def test_fill_at_next_bar_open_not_signal_close():
    rows = flat(3) + [(105, 105.5, 104.5, 105)] + flat(4, 105)
    res, _ = run(make_bars(rows), {2: buy()})   # signal bar close is 100
    t = res.trades.iloc[0]
    assert t.entry_price == 105.25               # next open 105 + 1 tick
    assert t.entry_bar == 3


def test_slippage_configurable_entry_and_exit():
    rows = flat(3) + flat(6)
    for ticks in (0, 1, 2):
        cfg = EngineConfig(**{**CFG.__dict__, "slippage_ticks": ticks})
        res, _ = run(make_bars(rows), {2: buy(), 5: Signal("flat")}, cfg=cfg)
        t = res.trades.iloc[0]
        assert t.entry_price == 100 + ticks * 0.25
        assert t.exit_price == 100 - ticks * 0.25
        assert t.slippage_cost == pytest.approx(2 * ticks * 0.25 * 20)


def test_short_slippage_is_against_you():
    res, _ = run(make_bars(flat(9)), {2: sell(), 5: Signal("flat")})
    t = res.trades.iloc[0]
    assert t.entry_price == 99.75 and t.exit_price == 100.25
    assert t.side == "short"


def test_fees_per_contract_per_side():
    res, _ = run(make_bars(flat(9)), {2: buy(qty=3), 5: Signal("flat")})
    t = res.trades.iloc[0]
    assert t.fees == 2.5 * 3 * 2
    assert t.net_pnl == pytest.approx(t.gross_pnl - 15.0)
    assert res.daily.net_pnl.iloc[0] == pytest.approx(t.net_pnl)


def test_flat_signal_exits_at_next_open():
    rows = flat(6) + [(103, 103.5, 102.5, 103)] + flat(2, 103)
    res, _ = run(make_bars(rows), {2: buy(), 5: Signal("flat")})
    t = res.trades.iloc[0]
    assert t.exit_reason == "signal" and t.exit_bar == 6
    assert t.exit_price == 103 - 0.25


# ------------------------------------------------------------ stops / targets

def _stop_target_rows(bar4):
    return flat(3) + [(100, 100.5, 99.5, 100)] + [bar4] + flat(4)


def test_stop_and_target_same_bar_stop_first():
    # fill 100.25: stop 98.25, target 102.25 (needs 102.5). Bar hits both.
    rows = _stop_target_rows((100, 103, 97, 100))
    res, _ = run(make_bars(rows), {2: buy(8, 8)})
    t = res.trades.iloc[0]
    assert t.exit_reason == "stop"
    assert t.exit_price == 98.25 - 0.25
    assert t.stop_price == 98.25


def test_stop_same_bar_stop_first_short():
    rows = _stop_target_rows((100, 103, 97, 100))
    res, _ = run(make_bars(rows), {2: sell(8, 8)})
    t = res.trades.iloc[0]       # fill 99.75: stop 101.75, target 97.75
    assert t.exit_reason == "stop" and t.exit_price == 101.75 + 0.25


def test_stop_gap_fills_at_open_when_worse():
    rows = _stop_target_rows((95, 96, 94, 95))
    res, _ = run(make_bars(rows), {2: buy(8, 8)})
    t = res.trades.iloc[0]
    assert t.exit_reason == "stop_gap"
    assert t.exit_price == 95 - 0.25            # worse than the 98.25 stop


def test_stop_gap_short():
    rows = _stop_target_rows((105, 106, 104, 105))
    res, _ = run(make_bars(rows), {2: sell(8, 8)})
    t = res.trades.iloc[0]
    assert t.exit_reason == "stop_gap" and t.exit_price == 105 + 0.25


def test_target_needs_one_tick_through_and_has_no_slippage():
    touch = _stop_target_rows((100.1, 102.25, 99.9, 102))   # touches only
    res, _ = run(make_bars(touch), {2: buy(8, 8)})
    assert res.trades.iloc[0].exit_reason == "cutoff_lastclose"
    through = _stop_target_rows((100.1, 102.5, 99.9, 102))  # through by 1 tick
    res, _ = run(make_bars(through), {2: buy(8, 8)})
    t = res.trades.iloc[0]
    assert t.exit_reason == "target" and t.exit_price == 102.25
    assert t.slippage_cost == pytest.approx(0.25 * 20)       # entry side only


def test_entry_without_stop_ticks_is_rejected():
    for bad in (Signal("buy", 1), Signal("buy", 1, 0), Signal("sell", 1, None, 8)):
        with pytest.raises(ValueError, match="stop_ticks"):
            run(make_bars(flat(6)), {2: bad})


def test_entry_signal_while_in_position_is_ignored():
    res, _ = run(make_bars(flat(9)), {2: buy(), 4: sell(), 6: Signal("flat")})
    assert len(res.trades) == 1 and res.counters["ignored_signals"] == 1
    assert res.trades.iloc[0].side == "long"


def test_strategy_called_every_bar_including_in_position():
    res, strat = run(make_bars(flat(9)), {2: buy()})
    assert strat.calls == list(range(9))


# ------------------------------------------------------------ session rules

def _afternoon(n=16, start="2020-03-03 14:55"):
    return make_bars(flat(n), start=start)


def test_forced_flat_at_1500_ct():
    res, _ = run(_afternoon(), {0: buy()})       # 14:55 bar, fills 14:56
    t = res.trades.iloc[0]
    assert t.exit_reason == "cutoff"
    assert (t.exit_ct.hour, t.exit_ct.minute) == (15, 0)
    assert t.exit_price == 100 - 0.25


def test_flat_time_configurable():
    cfg = EngineConfig(**{**CFG.__dict__, "flat_time_ct": "15:05"})
    res, _ = run(_afternoon(), {0: buy()}, cfg=cfg)
    t = res.trades.iloc[0]
    assert (t.exit_ct.hour, t.exit_ct.minute) == (15, 5)


def test_no_entry_at_or_after_cutoff():
    res, _ = run(_afternoon(), {4: buy()})       # 14:59 signal -> 15:00 fill
    assert len(res.trades) == 0 and res.counters["cancelled_orders"] == 1
    res, _ = run(_afternoon(), {8: buy()})       # 15:03 signal
    assert len(res.trades) == 0


def test_early_close_session_flat_five_minutes_before_close():
    bars = make_bars(flat(20), start="2020-03-03 11:55")  # last bar 12:14
    sess = pd.DataFrame({
        "session_date": [pd.Timestamp("2020-03-03")],
        "closed_at_end": [True],
        "last_bar_ct": [bars["ts_chicago"].iloc[-1]],
    })
    res, _ = run(bars, {0: buy()}, sessions=sess)
    t = res.trades.iloc[0]
    assert t.exit_reason == "cutoff"
    assert (t.exit_ct.hour, t.exit_ct.minute) == (12, 10)
    # same bars, not flagged early: only the session end closes the trade
    res2, _ = run(bars, {0: buy()})
    assert res2.trades.iloc[0].exit_reason == "cutoff_lastclose"


def test_early_close_blocks_late_entries():
    bars = make_bars(flat(20), start="2020-03-03 11:55")
    sess = pd.DataFrame({"session_date": [pd.Timestamp("2020-03-03")],
                         "closed_at_end": [True],
                         "last_bar_ct": [bars["ts_chicago"].iloc[-1]]})
    res, _ = run(bars, {14: buy()}, sessions=sess)   # 12:09 signal -> 12:10
    assert len(res.trades) == 0


def test_halt_style_closed_at_end_does_not_move_cutoff():
    bars = make_bars(flat(16), start="2020-03-03 14:55")
    sess = pd.DataFrame({"session_date": [pd.Timestamp("2020-03-03")],
                         "closed_at_end": [True],
                         "last_bar_ct": [pd.Timestamp("2020-03-03 15:14", tz=CT)]})
    res, _ = run(bars, {0: buy()}, sessions=sess)
    assert res.trades.iloc[0].exit_ct.minute == 0     # still 15:00


def test_gap_in_data_never_fills_across_long_gap():
    a = make_bars(flat(4), start="2020-03-03 09:00")
    b = make_bars(flat(4), start="2020-03-03 10:00")   # 56 minute hole
    bars = pd.concat([a, b], ignore_index=True)
    res, _ = run(bars, {3: buy()})
    assert len(res.trades) == 0 and res.counters["cancelled_orders"] == 1


# ------------------------------------------------------------ rolls / exclusions

def test_no_trade_across_roll():
    s1 = make_bars(flat(6), session="2020-03-03", inst=1, offset=5.0)
    s2 = make_bars(flat(6), start="2020-03-04 08:30", session="2020-03-04",
                   inst=2, offset=0.0, is_roll=True)
    bars = pd.concat([s1, s2], ignore_index=True)
    # signal on the last bar of session 1 must not fill on the roll session
    res, _ = run(bars, {5: buy()})
    assert len(res.trades) == 0 and res.counters["cancelled_orders"] == 1
    # a position held to the end of session 1 is closed before the roll
    cfg = EngineConfig(**{**CFG.__dict__, "flat_time_ct": "23:00"})
    res, _ = run(bars, {2: buy()}, cfg=cfg)
    t = res.trades.iloc[0]
    assert t.exit_reason == "cutoff_lastclose" and t.exit_bar == 5


def test_contract_change_inside_session_raises():
    s = make_bars(flat(6))
    s.loc[3:, "instrument_id"] = 2
    with pytest.raises(ValueError, match="instrument_id"):
        run(s, {})


def test_excluded_sessions_are_skipped_entirely():
    good = make_bars(flat(6), session="2020-03-03")
    bad = make_bars(flat(6), start="2020-03-04 08:30", session="2020-03-04",
                    excluded=True)
    good2 = make_bars(flat(6), start="2020-03-05 08:30", session="2020-03-05")
    bars = pd.concat([good, bad, good2], ignore_index=True)
    # script a trade on every bar index: only non-excluded bars may trade
    res, strat = run(bars, {i: buy() for i in range(18)})
    assert strat.calls == list(range(12))               # 6 + 6, none for bad
    assert pd.Timestamp("2020-03-04") not in set(res.trades.session_date)
    assert len(strat.sessions) == 2 and res.summary["sessions_excluded"] == 1
    assert pd.Timestamp("2020-03-04") not in set(res.daily.session_date)


# ------------------------------------------------------------ holdout

def test_holdout_dates_refused():
    bars = make_bars(flat(6), session="2023-01-03", start="2023-01-03 08:30")
    with pytest.raises(HoldoutError):
        run(bars, {})


def test_load_market_never_reads_holdout(monkeypatch):
    seen = []

    def fake(path, columns=None):
        seen.append(str(path))
        if "sessions" in str(path):
            return pd.DataFrame({"session_date": [], "closed_at_end": [],
                                 "last_bar_ct": []})
        return make_bars(flat(6))
    monkeypatch.setattr(pd, "read_parquet", fake)
    bt.load_market("nq")
    assert seen and not any("holdout" in p for p in seen)
    with pytest.raises(ValueError):
        bt.load_market("nq_holdout")
    with pytest.raises(HoldoutError):
        bt.load_market("nq", end="2023-01-05")
    with pytest.raises(HoldoutError):
        bt.load_market("nq", end="2023-01-01")


# ------------------------------------------------------------ contract specs

def test_contract_yaml_values():
    c = {n: bt.load_contract(n) for n in ("ES", "MES", "NQ", "MNQ")}
    assert [c[n].point_value for n in ("ES", "MES", "NQ", "MNQ")] == [50, 5, 20, 2]
    assert all(x.tick_size == 0.25 for x in c.values())
    assert c["NQ"].tick_value == 5.0 and c["MNQ"].tick_value == 0.5
    assert [c[n].fee_per_side for n in ("ES", "NQ", "MES", "MNQ")] == [1.89, 1.89, 0.61, 0.61]
    assert bt.load_yaml("contracts.yaml")["default_contract"] == {"es": "MES", "nq": "MNQ"}


def test_nq_is_ten_times_mnq():
    rows = flat(3) + [(100, 100.5, 99.5, 100)] + [(100.1, 104, 99.9, 103)] + flat(4)
    sigs = {2: buy(8, 8)}
    r1, _ = run(make_bars(rows), sigs, spec=bt.load_contract("NQ"))
    r2, _ = run(make_bars(rows), sigs, spec=bt.load_contract("MNQ"))
    assert r1.trades.gross_pnl.iloc[0] == pytest.approx(10 * r2.trades.gross_pnl.iloc[0])


# ------------------------------------------------------------ stats / outputs

def test_summary_stats_and_r_multiple():
    spec = ContractSpec("T", "NQ", 0.25, 20.0, 0.0)
    cfg = EngineConfig(**{**CFG.__dict__, "slippage_ticks": 0})
    win = make_bars(flat(3) + [(100.1, 102.5, 99.9, 102)] + flat(2), session="2020-03-03")
    loss = make_bars(flat(3) + [(100.1, 100.2, 97.9, 98)] + flat(2),
                     start="2020-03-04 08:30", session="2020-03-04")
    bars = pd.concat([win, loss], ignore_index=True)
    res, _ = run(bars, {2: buy(8, 8), 8: buy(4)}, spec=spec, cfg=cfg)
    s = res.summary
    assert s["trades"] == 2
    assert res.trades.net_pnl.tolist() == [40.0, -20.0]
    assert res.trades.r_multiple.tolist() == [1.0, -1.0]
    assert s["win_rate"] == 0.5 and s["profit_factor"] == 2.0
    assert s["net_profit"] == 20.0 and s["expectancy_usd"] == 10.0
    assert s["expectancy_r"] == 0.0 and s["avg_win"] == 40.0 and s["avg_loss"] == -20.0
    assert s["max_drawdown"] == 20.0 and s["worst_day"] == -20.0
    assert s["fees_unverified"] is True        # CFG has no fees_verified date


def test_min_intraday_pnl_counts_unrealised_dip():
    rows = flat(3) + [(100, 100.5, 99.0, 100)] + flat(2) + [(100, 100.5, 99.5, 100)] * 2
    res, _ = run(make_bars(rows), {2: buy(), 6: Signal("flat")})
    # entry fee -2.5, then low 99.0 vs fill 100.25 = -1.25 pts * $20 = -25
    assert res.daily.min_intraday_pnl.iloc[0] == pytest.approx(-27.5)
    assert list(res.daily.columns) == ["session_date", "net_pnl", "trades",
                                       "fees", "min_intraday_pnl"]


def test_daily_rows_for_days_without_trades():
    res, _ = run(make_bars(flat(6)), {})
    assert len(res.daily) == 1 and res.daily.net_pnl.iloc[0] == 0
    assert res.summary["trades"] == 0 and res.summary["profit_factor"] is None


def test_adjusted_prices_are_point_in_time():
    seen = {}

    class Rec(Strategy):
        name, version = "rec", "1"

        def on_bar(self, ctx):
            seen[(str(ctx.session_date.date()), ctx.n)] = ctx.adj_close.copy()

    def go(off2):
        s1 = make_bars(flat(4, 100), session="2020-03-03", inst=1, offset=5.0)
        s2 = make_bars(flat(4, 110), start="2020-03-04 08:30",
                       session="2020-03-04", inst=2, offset=off2, is_roll=True)
        seen.clear()
        run_backtest(pd.concat([s1, s2], ignore_index=True), None, Rec(), SPEC, CFG)
        return dict(seen)

    a = go(0.0)
    assert list(a[("2020-03-03", 4)]) == [100.0] * 4         # raw: no future gap
    assert list(a[("2020-03-04", 5)]) == [105.0] * 4 + [110.0]  # old bars shifted
    b = go(-40.0)                                            # future offset changed
    for k in a:
        if k[0] == "2020-03-03":
            assert list(a[k]) == list(b[k])


def test_journal_row_appended_with_single_header(tmp_path):
    p = tmp_path / "runs.csv"
    bt.append_journal({"run_id": "a", "strategy": "x"}, p)
    bt.append_journal({"run_id": "b", "strategy": "x"}, p)
    lines = p.read_text().strip().splitlines()
    assert len(lines) == 3 and lines[0].startswith("run_id,")


def test_cli_writes_files_and_journal(tmp_path, monkeypatch):
    bars = pd.concat([make_bars(flat(400), session="2020-03-03"),
                      make_bars(flat(400), start="2020-03-04 08:30",
                                session="2020-03-04")], ignore_index=True)
    monkeypatch.setattr(bt, "load_market", lambda *a, **k: (bars, None))
    monkeypatch.setattr(bt, "RESULTS", tmp_path / "res")
    monkeypatch.setattr(bt, "JOURNAL_CSV", tmp_path / "j.csv")
    monkeypatch.setattr(bt.append_journal, "__defaults__", (tmp_path / "j.csv",))
    rc = bt.main(["--market", "nq", "--strategy", "example_dummy", "--seed", "1",
                  "--param", "entry_prob=0.05", "--inspect", "3"])
    assert rc == 0
    run_dir = next((tmp_path / "res").iterdir())
    for f in ("trades.csv", "daily.csv", "summary.json", "inspect.txt"):
        assert (run_dir / f).exists()
    s = json.loads((run_dir / "summary.json").read_text())
    assert s["contract"] == "MNQ" and s["fees_unverified"] is False
    assert (tmp_path / "j.csv").read_text().count("\n") == 2


# ------------------------------------------------------------ look-ahead

def _walk(n_sessions=3, n=300, seed=7):
    rng = np.random.default_rng(seed)
    parts, px = [], 100.0
    for d in range(n_sessions):
        rows = []
        for _ in range(n):
            o = px
            c = o + rng.normal(0, 0.4)
            rows.append((o, max(o, c) + abs(rng.normal(0, 0.2)),
                         min(o, c) - abs(rng.normal(0, 0.2)), c))
            px = c
        day = pd.Timestamp("2020-03-03") + pd.Timedelta(days=d)
        parts.append(make_bars(rows, start=f"{day:%Y-%m-%d} 08:30",
                               session=f"{day:%Y-%m-%d}",
                               offset=float(n_sessions - d)))
    return pd.concat(parts, ignore_index=True)


class Honest(Strategy):
    """Momentum rule using only ctx data. Logs every decision."""
    name, version = "honest", "1"

    def __init__(self):
        self.log = []

    def on_bar(self, ctx):
        sig = None
        c = ctx.adj_close
        if ctx.n >= 12 and ctx.pos_side == 0:
            if c[-1] > c[-11:-1].max():
                sig = Signal("buy", 1, 12, 24)
            elif c[-1] < c[-11:-1].min():
                sig = Signal("sell", 1, 12, 24)
        elif ctx.pos_side != 0 and c[-1] == c[-6:].min() and ctx.n % 7 == 0:
            sig = Signal("flat")
        self.log.append((ctx.n, None if sig is None else
                         (sig.side, sig.contracts, sig.stop_ticks, sig.target_ticks)))
        return sig


class Cheater(Strategy):
    """Peeks at the NEXT bar through a side channel (the full close array)."""
    name, version = "cheat", "1"

    def __init__(self, full_close):
        self.full, self.log = full_close, []

    def on_bar(self, ctx):
        sig = None
        if ctx.n < len(self.full):
            up = self.full[ctx.n] > self.full[ctx.n - 1]
            sig = Signal("buy" if up else "sell", 1, 12, 24)
        self.log.append((ctx.n, None if sig is None else (sig.side, 1, 12, 24)))
        return sig


def _mirror_after(bars, t):
    """Replace every bar after index t with its mirror image about close[t]."""
    m = bars.copy()
    pivot = bars["close"].iloc[t]
    f = m.index > t
    o, h, lo, c = (m.loc[f, k].to_numpy() for k in ("open", "high", "low", "close"))
    m.loc[f, "open"], m.loc[f, "close"] = 2 * pivot - o, 2 * pivot - c
    m.loc[f, "high"], m.loc[f, "low"] = 2 * pivot - lo, 2 * pivot - h
    m.loc[f, "adj_offset"] = m.loc[f, "adj_offset"] + 25.0
    m.loc[f, "volume"] = 99
    return m


def _decisions_up_to(make_strategy, bars, t):
    strat = make_strategy(bars)
    res = run_backtest(bars, None, strat, SPEC, CFG)
    return [d for d in strat.log if d[0] <= t + 1], res


def test_no_lookahead_decisions_and_fills_before_t_are_unchanged():
    bars = _walk()
    for t in (150, 299, 450, 700):
        d1, r1 = _decisions_up_to(lambda b: Honest(), bars, t)
        d2, r2 = _decisions_up_to(lambda b: Honest(), _mirror_after(bars, t), t)
        assert d1 == d2 and any(x[1] for x in d1)
        a = r1.trades[r1.trades.exit_bar <= t].drop(columns=["session_date"])
        b = r2.trades[r2.trades.exit_bar <= t].drop(columns=["session_date"])
        pd.testing.assert_frame_equal(a.reset_index(drop=True), b.reset_index(drop=True))


def test_lookahead_test_catches_a_cheating_strategy():
    bars = _walk()
    t = 150
    d1, _ = _decisions_up_to(lambda b: Cheater(b["close"].to_numpy()), bars, t)
    mirrored = _mirror_after(bars, t)
    d2, _ = _decisions_up_to(lambda b: Cheater(mirrored["close"].to_numpy()),
                             mirrored, t)
    assert d1 != d2


# ------------------------------------------------------------ dummy strategy

def test_dummy_is_seeded_and_reproducible():
    bars = _walk()

    def go(seed):
        strat = DummyStrategy(seed=seed, entry_prob=0.05, window_start_ct=0,
                              window_end_ct=1440)
        return run_backtest(bars, None, strat, SPEC, CFG).trades
    a, b, c = go(1), go(1), go(2)
    assert len(a) > 5
    pd.testing.assert_frame_equal(a, b)
    assert len(a) != len(c) or not a.entry_bar.equals(c.entry_bar)


def test_closed_session_with_no_bars_in_sessions_table_is_ignored():
    sess = pd.DataFrame({
        "session_date": [pd.Timestamp("2020-03-02"), pd.Timestamp("2020-03-03")],
        "closed_at_end": [True, False],
        "last_bar_ct": [pd.NaT, pd.Timestamp("2020-03-03 08:35", tz=CT)],
    })
    res, _ = run(make_bars(flat(6)), {2: buy()}, sessions=sess)
    assert len(res.trades) == 1


def test_min_intraday_pnl_uses_stop_fill_not_bar_extreme_when_stopped():
    # long fills 100.25, stop 98.25 fills 98.0; the bar low (90) is far below
    rows = flat(3) + [(100, 100.5, 99.5, 100)] + [(100, 100.2, 90, 91)] + flat(3)
    res, _ = run(make_bars(rows), {2: buy(8)})
    t = res.trades.iloc[0]
    assert t.exit_reason == "stop" and t.exit_price == 98.0
    realised = (98.0 - 100.25) * 20 - 2.5 - 2.5      # gross minus both fees
    assert t.net_pnl == pytest.approx(realised)
    assert res.daily.min_intraday_pnl.iloc[0] == pytest.approx(realised)
    assert res.daily.min_intraday_pnl.iloc[0] > (90 - 100.25) * 20   # not the low


def test_min_intraday_pnl_uses_stop_fill_not_bar_extreme_when_stopped_short():
    rows = flat(3) + [(100, 100.5, 99.5, 100)] + [(100, 110, 99.8, 109)] + flat(3)
    res, _ = run(make_bars(rows), {2: sell(8)})
    t = res.trades.iloc[0]                       # fills 99.75, stop 101.75
    assert t.exit_price == 102.0
    realised = (99.75 - 102.0) * 20 - 5.0
    assert res.daily.min_intraday_pnl.iloc[0] == pytest.approx(realised)


def test_min_intraday_pnl_still_uses_bar_extreme_when_not_stopped():
    # existing behaviour: low 99.0 with stop far away (checked by the older
    # test too), here with a target hit later in a different bar
    rows = flat(3) + [(100, 100.5, 99.0, 100)] + [(100, 103, 99.9, 102)] + flat(3)
    res, _ = run(make_bars(rows), {2: buy(40, 8)})
    assert res.trades.iloc[0].exit_reason == "target"
    assert res.daily.min_intraday_pnl.iloc[0] == pytest.approx(-2.5 - 25.0)


def test_fees_unverified_comes_from_config():
    cfg = EngineConfig(**{**CFG.__dict__, "fees_verified": "2026-12-02"})
    res, _ = run(make_bars(flat(9)), {2: buy(), 5: Signal("flat")}, cfg=cfg)
    assert res.summary["fees_unverified"] is False
    assert res.summary["fees_verified"] == "2026-12-02"
    assert "fees verified 2026-12-02" in bt.fmt_summary("r", res.summary, res, 0.0)
    res, _ = run(make_bars(flat(9)), {2: buy(), 5: Signal("flat")})
    assert res.summary["fees_unverified"] is True
    assert "VERIFY placeholders" in bt.fmt_summary("r", res.summary, res, 0.0)
    real = bt.default_engine_config()
    assert real.fees_verified == "2026-12-02"


def test_run_backtest_equals_prepare_plus_run_prepared_and_prep_is_reusable():
    bars = _walk()

    def fresh():
        return DummyStrategy(seed=3, entry_prob=0.05, window_start_ct=0,
                             window_end_ct=1440)
    direct = run_backtest(bars, None, fresh(), SPEC, CFG)
    prep = bt.prepare(bars, None, CFG)
    split = bt.run_prepared(prep, fresh(), SPEC, CFG)
    again = bt.run_prepared(prep, fresh(), SPEC, CFG)       # same prep, 2nd run
    assert len(direct.trades) > 5
    for other in (split, again):
        pd.testing.assert_frame_equal(direct.trades, other.trades)
        pd.testing.assert_frame_equal(direct.daily, other.daily)
        assert direct.summary["net_profit"] == other.summary["net_profit"]
        assert direct.counters == other.counters
    # a different slippage on the same prep changes prices, not the schedule
    cfg2 = EngineConfig(**{**CFG.__dict__, "slippage_ticks": 2})
    wide = bt.run_prepared(prep, fresh(), SPEC, cfg2)
    assert wide.summary["net_profit"] < direct.summary["net_profit"]
