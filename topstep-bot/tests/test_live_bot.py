"""The bot end to end against the fake broker. No network, no real orders."""
import dataclasses
from pathlib import Path

import pandas as pd
import pytest

from live import api_client, flatten_all, run_bot as rb
from live import risk_manager as rm
from live.alerts import Alerts
from live.executor import Executor
from live.fake_broker import Faults
from live.flatten_all import flatten_everything
from live.reconciler import LocalBook, Reconciler
from research import backtester as bt
from strategies.base import Signal, Strategy
from strategies.example_dummy import DummyStrategy
from tests.livefix import (ENG, RISK, SPEC, AlwaysBuy, BuyOnce, Edge,
                           bars_from_prices, step, synth, world)

DATES = pd.bdate_range("2015-03-02", periods=3)
DATA = Path(__file__).resolve().parents[1] / "data" / "processed" / "nq_1m_front.parquet"


def kinds(bot):
    rows = bot.decisions.rows
    return [r["kind"] for r in rows]


def run_all(bars, strategy, **kw):
    broker, bot = world(bars, strategy, **kw)
    status = rb.run_replay(broker, bot)
    return broker, bot, status


def rows_of(out_dir):
    return pd.read_csv(Path(out_dir) / "decisions.csv")


# ------------------------------------------------------------ parity with the backtester

def same_trades(ref: pd.DataFrame, got: pd.DataFrame, upto_min=None) -> bool:
    """Compare the backtester's trades with the broker's round trips."""
    def emin(col):
        return col.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype(
            "datetime64[m]").astype("int64")
    r = pd.DataFrame({"entry_min": emin(ref.entry_utc), "exit_min": emin(ref.exit_utc),
                      "side": ref.side.map({"long": 1, "short": -1}),
                      "contracts": ref.contracts, "entry_price": ref.entry_price,
                      "exit_price": ref.exit_price, "fees": ref.fees,
                      "net_pnl": ref.net_pnl, "exit_reason": ref.exit_reason})
    g = got[r.columns]
    if upto_min is not None:
        r, g = r[r.exit_min < upto_min], g[g.exit_min < upto_min]
    pd.testing.assert_frame_equal(r.reset_index(drop=True), g.reset_index(drop=True),
                                  check_dtype=False)
    return True


@pytest.fixture(scope="module")
def nq2018():
    if not DATA.exists():
        pytest.skip("processed data not available")
    return bt.load_market("nq", "2018-01-01", "2018-12-31", ENG.holdout_start)


def test_parity_dummy_seed1_nq_2018_relaxed_limits_equals_the_backtester(nq2018):
    bars, sessions = nq2018
    ref = bt.run_backtest(bars, sessions, DummyStrategy(seed=1), SPEC, ENG).trades
    broker, bot = rb.build_replay(bars, sessions, DummyStrategy(seed=1), SPEC, ENG,
                                  rm.relaxed(RISK))
    status = rb.run_replay(broker, bot)
    assert status["status"] == "finished" and len(ref) > 100
    assert same_trades(ref, broker.round_trips())
    assert bot.alerts.count("rejection") == 0 and bot.alerts.count("forced_exit") == 0


def test_parity_with_the_real_risk_limits_every_difference_is_explained(nq2018, tmp_path):
    bars, sessions = nq2018
    ref = bt.run_backtest(bars, sessions, DummyStrategy(seed=1), SPEC, ENG).trades
    broker, bot = rb.build_replay(bars, sessions, DummyStrategy(seed=1), SPEC, ENG, RISK,
                                  out_dir=tmp_path)
    rb.run_replay(broker, bot)
    got = broker.round_trips()
    d = rows_of(tmp_path)
    events = d[d.kind.isin(["rejection", "forced_exit"])]
    if events.empty:
        assert same_trades(ref, got)                    # nothing to explain
    else:
        # every trade that closed before the first logged rejection / forced
        # exit is identical; after it the two worlds may legitimately differ
        cut = int(events.bar_ts_min.min()) + 1
        assert same_trades(ref, got, upto_min=cut)
        assert events.reason.notna().all() and events.rule.notna().all()


# ------------------------------------------------------------ cutoff and decisions

def test_bot_flattens_at_the_cutoff_like_the_backtester():
    bars = bars_from_prices([20000.0] * 25, session="2015-03-02", start="2015-03-02 14:50")
    broker, bot, _ = run_all(bars, BuyOnce(at=2))
    f = broker.fills()
    assert [x.reason for x in f] == ["entry", "cutoff"]
    ct = pd.Timestamp(f[1].ts_min * 60, unit="s", tz="UTC").tz_convert("America/Chicago")
    assert (ct.hour, ct.minute) == (15, 0) and f[1].price == 20000.0 - 0.25
    ref = bt.run_backtest(bars, None, BuyOnce(at=2), SPEC, ENG).trades
    assert same_trades(ref, broker.round_trips())


def test_decisions_csv_records_trades_and_no_trade_reasons(tmp_path):
    bars = synth(DATES, edge=True)
    broker, bot, _ = run_all(bars, Edge(), out_dir=tmp_path,
                             faults=Faults(stale_feed_minutes=0))
    d = rows_of(tmp_path)
    assert list(d.columns) == rb.DECISION_FIELDS
    assert set(d.kind) == {"signal", "order", "entry_fill", "exit_fill", "summary"}
    assert (d.kind == "summary").sum() == 3 and (d.kind == "entry_fill").sum() == 3
    assert bot.decisions.idle_bars > 300                    # counted, not written
    assert (tmp_path / "alerts.log").exists()
    # idle bars are written when asked (live default)
    out2 = tmp_path / "idle"
    run_all(bars, Edge(), out_dir=out2, log_idle=True)
    assert (rows_of(out2).kind == "idle").sum() > 300


def test_stale_feed_rejection_is_logged_with_its_reason(tmp_path):
    bars = synth(DATES, edge=True)
    broker, bot, _ = run_all(bars, Edge(), out_dir=tmp_path,
                             faults=Faults(stale_feed_minutes=5))
    d = rows_of(tmp_path)
    rej = d[d.kind == "rejection"]
    assert len(rej) >= 3 and set(rej.rule) == {"STALE_DATA"}
    assert rej.reason.str.contains("old").all()
    assert broker.fills() == [] and bot.alerts.count("rejection") == len(rej)


# ------------------------------------------------------------ executor

def test_executor_only_sends_orders_the_risk_manager_approved():
    broker, bot = world(synth(DATES[:1]), Edge())
    ex = bot.executor
    req = rm.OrderRequest("entry", 1, 1, 40)
    for bad in (req, rm.Rejected(req, "NO_STOP", "x"), "approved", None):
        with pytest.raises(TypeError, match="risk manager approved"):
            ex.submit(bad)
    assert broker.working_orders() == []


def test_a_retry_after_a_lost_acknowledgement_never_duplicates_the_order():
    bars = synth(DATES[:1], edge=False)
    broker, bot, _ = run_all(bars, BuyOnce(at=5), faults=Faults(drop_ack_once=True))
    entries = [f for f in broker.fills() if f.is_entry]
    assert len(entries) == 1 and len(broker._by_client) == 1
    assert bot.alerts.count("error") == 1                   # the failed first attempt
    # and directly: the same approved request twice -> the same order
    broker2, bot2 = world(bars, BuyOnce(at=5))
    broker2.start_session(0)
    approved = rm.Approved(rm.OrderRequest("entry", 1, 1, 4000, bar_ts_min=7))
    o1, o2 = bot2.executor.submit(approved), bot2.executor.submit(approved)
    assert o1 is o2 and len(broker2.working_orders()) == 1


def test_unconfirmed_stop_flattens_everything_and_alerts(tmp_path):
    bars = synth(DATES[:1], edge=False)
    broker, bot, _ = run_all(bars, AlwaysBuy(), faults=Faults(stop_not_confirmed=True),
                             out_dir=tmp_path)
    f = broker.fills()
    assert [x.reason for x in f] == ["entry", "stop_unconfirmed"]
    assert broker.positions() == [] and bot.alerts.count("stop_unconfirmed") == 1
    assert bot.day.locked == "stop not confirmed"
    rej = rows_of(tmp_path)
    assert set(rej[rej.kind == "rejection"].rule) <= {"LOCKED", "POSITION_OPEN"}
    assert "LOCKED" in set(rej.rule.dropna())
    assert broker._clock > 0 and bot.executor.stop_confirm_seconds == 5


def test_executor_waits_up_to_stop_confirm_seconds_before_flattening():
    broker, bot = world(synth(DATES[:1], edge=False), BuyOnce(at=3),
                        faults=Faults(stop_not_confirmed=True))
    info = broker.start_session(0)
    bot.start(); bot.on_session_start(info)
    for k in range(4):
        step(broker, bot, info, k)
    bar = step(broker, bot, info, 4)                        # the entry fills here
    assert broker.positions() == []                         # flattened at once
    assert broker.now() - bar.end_seconds == RISK.stop_confirm_seconds == 5


# ------------------------------------------------------------ reconciler

def start(broker, bot):
    info = broker.start_session(0)
    bot.start()
    bot.on_session_start(info)
    return info


def test_a_silent_position_change_halts_new_entries_until_a_human_restarts(tmp_path):
    bars = synth(DATES[:1], edge=False)
    broker, bot = world(bars, BuyOnce(at=40), out_dir=tmp_path)
    info = start(broker, bot)
    for k in range(5):
        step(broker, bot, info, k)
    assert not bot.halted
    broker.inject_position(1, 3)                            # changed behind our back
    step(broker, bot, info, 5)
    assert bot.halted and bot.recon.halted
    assert bot.alerts.count("halt") == 1
    assert "position" in bot.recon.problems[0]
    st = bot._risk_state(info)
    res = rm.check(rm.OrderRequest("entry", 1, 1, 40), st, RISK)
    assert isinstance(res, rm.Rejected) and res.rule == "HALTED"
    # a restart rebuilds from the broker: no mismatch, not halted
    bot2 = rb.Bot(broker, BuyOnce(at=40), RISK, bot.rules, Alerts(quiet=True),
                  rb.DecisionLog(None), strategy_id="x", stop_file=None)
    bot2.start()
    assert bot2.book.position == (1, 3) and bot2.recon.reconcile(broker.now()) == []
    assert not bot2.halted and not bot2.recon.halted


class Saboteur(Strategy):
    """At bar index 5 it changes the position at the broker behind the bot's back."""
    name, version = "saboteur", "1.0.0"
    broker = None

    def on_bar(self, ctx):
        if ctx.n - 1 == 5:
            self.broker.inject_position(-1, 1)


def test_run_replay_stops_with_status_halted_after_a_mismatch():
    strat = Saboteur()
    broker, bot = world(synth(DATES, edge=False), strat)
    strat.broker = broker
    status = rb.run_replay(broker, bot)
    assert status["status"] == "halted"
    assert bot.alerts.count("halt") == 1 and bot.halted
    assert broker.s == 0                                    # never reached session 2


def test_a_position_without_a_working_stop_is_flagged():
    bars = synth(DATES[:1], edge=False)
    broker, bot = world(bars, BuyOnce(at=3))
    info = start(broker, bot)
    for k in range(5):
        step(broker, bot, info, k)
    assert broker.positions()
    broker.pos.stop_ok = False                              # stop vanished at the broker
    probs = bot.recon.reconcile(broker.now())
    assert probs == ["open position has no working stop"]
    assert bot.recon.halted


def test_startup_reconcile_rebuilds_the_local_view_from_the_broker():
    bars = synth(DATES[:1], edge=False)
    broker, bot = world(bars, BuyOnce(at=3))
    info = start(broker, bot)
    for k in range(6):
        step(broker, bot, info, k)
    bot2 = rb.Bot(broker, Edge(), RISK, bot.rules, Alerts(quiet=True),
                  rb.DecisionLog(None), strategy_id="x", stop_file=None)
    bot2.start()                                            # never assumes flat
    assert bot2.book.position == (1, 1) and bot2.ctx.pos_side == 1
    assert bot2.ctx.pos_entry == broker.positions()[0].entry_price
    assert bot2.recon.reconcile(broker.now()) == []


# ------------------------------------------------------------ kill switch

def test_stop_file_flattens_and_stops_the_loop(tmp_path):
    stop = tmp_path / "STOP"
    bars = synth(DATES[:1], edge=False)
    broker, bot = world(bars, BuyOnce(at=3), stop_file=stop)
    info = start(broker, bot)
    for k in range(8):
        step(broker, bot, info, k)
    assert broker.positions()
    stop.write_text("x")
    assert step(broker, bot, info, 8) is None
    assert bot.stopped and broker.positions() == [] and broker.working_orders() == []
    assert bot.alerts.count("kill_switch") == 1
    assert broker.fills()[-1].reason == "stop_file"


def test_run_replay_stops_when_the_stop_file_exists(tmp_path):
    stop = tmp_path / "STOP"
    stop.write_text("x")
    broker, bot, status = run_all(synth(DATES, edge=False), BuyOnce(at=3), stop_file=stop)
    assert status["status"] == "stopped" and broker.fills() == []


def test_flatten_all_leaves_no_position_and_no_working_order():
    bars = synth(DATES[:1], edge=False)
    broker, bot = world(bars, BuyOnce(at=3, target_ticks=400))
    info = start(broker, bot)
    for k in range(4):                                      # entry order still pending
        step(broker, bot, info, k)
    assert broker.working_orders() and not broker.positions()
    left = flatten_everything(broker, bot.alerts)
    assert left == {"positions": [], "orders": []}
    broker2, bot2 = world(bars, BuyOnce(at=3, target_ticks=400))
    info2 = start(broker2, bot2)
    for k in range(7):                                      # position with stop + target
        step(broker2, bot2, info2, k)
    assert broker2.positions() and len(broker2.working_orders()) == 2
    left = flatten_everything(broker2)
    assert left == {"positions": [], "orders": []} and broker2.fills()[-1].reason == "kill_switch"


def test_kill_switch_cli_writes_the_stop_file_and_flattens(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                             # no real .env is read
    broker, bot = world(synth(DATES[:1], edge=False), BuyOnce(at=3))
    info = start(broker, bot)
    for k in range(7):
        step(broker, bot, info, k)
    stop = tmp_path / "STOP"
    assert flatten_all.main([], broker=broker, stop_file=stop) == 0
    assert stop.exists() and broker.positions() == [] and broker.working_orders() == []
    stop.unlink()
    # without the real client it cannot flatten, but still writes STOP
    assert flatten_all.main([], stop_file=stop) == 2 and stop.exists()


# ------------------------------------------------------------ restart mid-session

def test_restart_with_an_open_position_rebuilds_state_and_never_duplicates():
    bars = synth(DATES[:1], edge=False)
    broker, bot = world(bars, BuyOnce(at=3))
    info = start(broker, bot)
    for k in range(10):
        step(broker, bot, info, k)
    pos_before = broker.positions()[0]
    bot2 = rb.Bot(broker, BuyOnce(at=3), RISK, bot.rules, Alerts(quiet=True),
                  rb.DecisionLog(None), strategy_id="edge-1", stop_file=None,
                  tick_size=SPEC.tick_size)
    bot2.start()
    bot2.resume_session(info, bars_done=10)
    assert bot2.book.position == (1, 1) and bot2.day.trades == 1
    assert bot2.ctx.pos_side == 1 and bot2.ctx.pos_entry == pos_before.entry_price
    for k in range(10, info.n_bars):
        step(broker, bot2, info, k)
    broker.end_session()
    entries = [f for f in broker.fills() if f.is_entry]
    assert len(entries) == 1 and broker.positions() == []


def test_restart_with_a_pending_entry_does_not_send_a_second_one():
    bars = synth(DATES[:1], edge=False)
    broker, bot = world(bars, AlwaysBuy())                  # signals buy on every bar
    info = start(broker, bot)
    step(broker, bot, info, 0)                              # entry order now pending
    assert [o.kind for o in broker.working_orders()] == ["entry"]
    bot2 = rb.Bot(broker, AlwaysBuy(), RISK, bot.rules, Alerts(quiet=True),
                  rb.DecisionLog(None), strategy_id="alwaysbuy-1.0.0", stop_file=None,
                  tick_size=SPEC.tick_size)
    bot2.start()
    bot2.resume_session(info, bars_done=1)
    assert bot2.book.working                                # pending order known
    for k in range(1, info.n_bars):
        step(broker, bot2, info, k)
    broker.end_session()
    entries = [f for f in broker.fills() if f.is_entry]
    assert len(entries) == 1
    assert bot2.alerts.count("rejection") > 100             # POSITION_OPEN each bar


# ------------------------------------------------------------ forced exits

class BuyTwice(Strategy):
    name, version = "buytwice", "1.0.0"

    def __init__(self, first=2, second=60):
        self.first, self.second = first, second

    def on_bar(self, ctx):
        if ctx.n - 1 in (self.first, self.second) and ctx.pos_side == 0:
            return Signal("buy", 1, 4000)


class RestsALimit(Strategy):
    name, version = "restsalimit", "1.0.0"

    def on_bar(self, ctx):
        if ctx.n - 1 == 2:
            return Signal("buy", 1, 40, None, "limit", 19990.0)


def test_a_limit_signal_is_refused_not_sent_as_a_market_order(tmp_path):
    broker, bot, _ = run_all(falling(1, n=10), RestsALimit(), out_dir=tmp_path)
    assert broker.fills() == []
    rej = rows_of(tmp_path)
    rej = rej[rej.kind == "rejection"]
    assert list(rej.rule) == ["BAD_SIGNAL"] and "limit" in rej.reason.iloc[0]


def falling(step_pts, n=70, start=20000.0):
    return bars_from_prices([start] * 3 + [start - step_pts * i for i in range(1, n)])


def test_daily_loss_limit_closes_the_position_and_locks_entries(tmp_path):
    broker, bot, _ = run_all(falling(20), BuyTwice(), out_dir=tmp_path)
    f = broker.fills()
    assert [x.reason for x in f] == ["entry", "forced"]     # the 2nd buy was refused
    d = rows_of(tmp_path)
    forced = d[d.kind == "forced_exit"]
    assert len(forced) == 1 and "daily loss" in forced.reason.iloc[0]
    assert bot.alerts.count("forced_exit") == 1
    rej = d[d.kind == "rejection"]
    assert list(rej.rule) == ["LOCKED"] and "daily loss" in rej.reason.iloc[0]
    # decision bar: P&L (worst of the bar) <= -500; the exit fills at the NEXT open
    assert f[1].ts_min > int(forced.bar_ts_min.iloc[0])
    assert broker.positions() == []


def test_floor_distance_closes_the_position_and_locks_entries(tmp_path):
    cfg = dataclasses.replace(RISK, max_daily_loss=None)
    broker, bot, _ = run_all(falling(100, n=40), BuyTwice(second=30), cfg=cfg, out_dir=tmp_path)
    f = broker.fills()
    assert [x.reason for x in f] == ["entry", "forced"]
    d = rows_of(tmp_path)
    forced = d[d.kind == "forced_exit"]
    assert len(forced) == 1 and "floor distance" in forced.reason.iloc[0]
    assert d[d.kind == "rejection"].rule.tolist() == ["LOCKED"]
    # it closed BEFORE reaching the floor: balance after the exit is still above it
    assert broker.balance > broker.floor and not broker.liquidated


def test_forced_exit_locks_only_the_current_session():
    bars = pd.concat([falling(20, n=40),
                      bars_from_prices([20000.0] * 40, session="2015-03-03",
                                       start="2015-03-03 09:00")], ignore_index=True)
    broker, bot, _ = run_all(bars, AlwaysBuy(), cfg=dataclasses.replace(
        RISK, max_trades_per_day=None, max_consecutive_losses=None, mll_buffer=None))
    entries = [f for f in broker.fills() if f.is_entry]
    assert len(entries) >= 2                                # session 2 trades again
    assert any(f.reason == "forced" for f in broker.fills())


def test_max_trades_per_day_counts_entries_from_the_brokers_fills():
    class Churn(Strategy):
        name, version = "churn", "1.0.0"

        def on_bar(self, ctx):
            return Signal("flat") if ctx.pos_side else Signal("buy", 1, 4000)
    cfg = dataclasses.replace(RISK, max_consecutive_losses=None, max_daily_loss=None,
                              mll_flatten_distance=None, mll_buffer=None, max_trades_per_day=3)
    broker, bot, _ = run_all(synth(DATES[:1], edge=False), Churn(), cfg=cfg)
    assert len([f for f in broker.fills() if f.is_entry]) == 3
    assert bot.day.trades == 3 and bot.alerts.count("rejection") > 10


# ------------------------------------------------------------ modes and flags

def test_live_mode_is_refused_without_both_the_config_flag_and_the_cli_flag(monkeypatch, capsys):
    monkeypatch.setattr(bt, "load_market", lambda *a, **k: pytest.fail("data was loaded"))
    live_yaml = rb.load_live_config()
    assert live_yaml["live_enabled"] is False and live_yaml["calendar_file"] == ""
    # config false, cli flag given -> refused
    assert rb.main(["--mode", "live", "--i-understand-real-orders"]) == 3
    assert "live_enabled: false" in capsys.readouterr().out
    # config true, no cli flag -> refused
    monkeypatch.setattr(rb, "load_live_config", lambda path=None: {**live_yaml, "live_enabled": True})
    assert rb.main(["--mode", "live"]) == 3
    assert "--i-understand-real-orders" in capsys.readouterr().out
    # both: still cannot run, there is no real client
    assert rb.main(["--mode", "live", "--i-understand-real-orders"]) == 2
    assert "not built yet" in capsys.readouterr().out
    # neither
    monkeypatch.setattr(rb, "load_live_config", lambda path=None: live_yaml)
    assert rb.main(["--mode", "live"]) == 3
    assert rb.refuse_live({"live_enabled": True}, True) is None


def test_dry_run_exits_with_a_clear_message(capsys):
    assert rb.main(["--mode", "dry-run"]) == 2
    assert "not built yet" in capsys.readouterr().out


def test_replay_cli_end_to_end(tmp_path, capsys):
    if not DATA.exists():
        pytest.skip("processed data not available")
    out = tmp_path / "run"
    rc = rb.main(["--market", "nq", "--start", "2018-03-01", "--end", "2018-03-16",
                  "--seed", "1", "--relaxed", "--out", str(out)])
    assert rc == 0
    for name in ("decisions.csv", "trades.csv", "summary.json", "alerts.log"):
        assert (out / name).exists()
    assert '"status": "finished"' in capsys.readouterr().out


def test_replay_mode_refuses_the_holdout_and_other_non_development_dates():
    if not DATA.exists():
        pytest.skip("processed data not available")
    with pytest.raises(bt.HoldoutError):
        rb.main(["--market", "nq", "--start", "2022-12-01", "--end", "2023-01-10",
                 "--relaxed", "--out", "x"])
    with pytest.raises(Exception, match="outside the development period"):
        rb.main(["--market", "nq", "--start", "2019-03-01", "--end", "2019-03-10",
                 "--relaxed", "--out", "y"])
