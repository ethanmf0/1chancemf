"""FakeBroker, the stub ProjectX client, alerts, day counters, network guard."""
import inspect
import socket
import types

import pandas as pd
import pytest

from live import alerts as alerts_mod
from live import api_client, broker as broker_mod, fake_broker
from live.alerts import Alerts
from live.broker import BrokerDisconnected, OrderRejected
from live.fake_broker import FakeBroker, Faults, ReplayRangeError
from live.reconciler import LocalBook
from live.state import DayState
from research import backtester as bt
from research import topstep_sim as ts
from tests.livefix import ENG, RISK, SPEC, bars_from_prices, synth, world


def fb(bars, **kw):
    prep = bt.prepare(bars, None, ENG)
    return FakeBroker(prep, SPEC, ENG, **kw)


def drive(b, n_bars=None):
    """Run one session; yields nothing, just steps every bar."""
    info = b.start_session(0)
    for k in range(info.n_bars if n_bars is None else n_bars):
        b.begin_bar(k)
        b.fill_open_orders()
        b.process_bar()
        b.end_bar()
    return info


# ------------------------------------------------------------ replay limits

def test_replay_refuses_data_outside_the_development_period():
    late = bars_from_prices([100.0] * 5, session="2019-03-04", start="2019-03-04 09:00")
    with pytest.raises(ReplayRangeError, match="outside the development period"):
        fb(late)
    early = bars_from_prices([100.0] * 5, session="2010-01-04", start="2010-01-04 09:00")
    with pytest.raises(ReplayRangeError):
        fb(early)
    ok = bars_from_prices([100.0] * 5)
    assert fb(ok).n_sessions == 1


def test_replay_refuses_holdout_dates():
    hold = bars_from_prices([100.0] * 5, session="2023-02-01", start="2023-02-01 09:00")
    with pytest.raises(bt.HoldoutError):
        bt.prepare(hold, None, ENG)            # engine guard
    prep = bt.prepare(bars_from_prices([100.0] * 5), None, ENG)
    prep.dates[-1] = pd.Timestamp("2023-02-01")
    with pytest.raises(bt.HoldoutError):
        FakeBroker(prep, SPEC, ENG)            # broker guard on its own


def test_fake_broker_imports_the_backtester_fill_rules_instead_of_copying_them():
    assert fake_broker.bt is bt
    src = inspect.getsource(fake_broker)
    for name in ("entry_fill", "bracket_prices", "bar_exit", "cutoff_exit",
                 "entry_allowed", "market_exit", "round_trip", "update_adjusted"):
        assert f"bt.{name}" in src
        assert f"def {name}(" not in src
    assert "combine_floor_after_eod" in src and "xfa_floor_after_eod" in src


# ------------------------------------------------------------ orders and fills

def test_market_entry_fills_at_next_open_plus_slippage_with_a_working_stop():
    bars = bars_from_prices([100, 100, 100, 101, 101, 101, 101])
    b = fb(bars)
    info = b.start_session(0)
    for k in range(3):
        b.begin_bar(k); b.fill_open_orders(); b.process_bar(); b.end_bar()
    o = b.place_bracket(1, 2, 40, 80, "c1")
    assert o.status == "working" and b.working_orders()[0].kind == "entry"
    b.begin_bar(3); b.fill_open_orders(); b.process_bar(); b.end_bar()
    p = b.positions()[0]
    assert p.entry_price == 100 + 0.25                       # open 100 (prev close) + 1 tick
    assert p.stop_price == p.entry_price - 40 * 0.25
    assert p.target_price == p.entry_price + 80 * 0.25
    kinds = sorted(o.kind for o in b.working_orders())
    assert kinds == ["stop", "target"]
    fee = SPEC.fee_per_side * 2
    assert b.account().realised_today == pytest.approx(-fee)


def test_same_client_order_id_returns_the_same_order_and_never_a_second_position():
    b = fb(bars_from_prices([100.0] * 8))
    b.start_session(0)
    b.begin_bar(0); b.fill_open_orders(); b.process_bar(); b.end_bar()
    o1 = b.place_bracket(1, 1, 40, None, "same")
    o2 = b.place_bracket(1, 1, 40, None, "same")
    assert o1 is o2 and len(b.working_orders()) == 1
    b.begin_bar(1); b.fill_open_orders(); b.process_bar(); b.end_bar()
    b.place_bracket(1, 1, 40, None, "same")                  # replay of the same id
    assert b.positions()[0].contracts == 1 and len(b.fills()) == 1


def _long_then(prices, gap_open=None):
    bars = bars_from_prices(prices)
    if gap_open is not None:
        bars.loc[4, "open"] = gap_open
    b = fb(bars)
    b.start_session(0)
    for k in range(3):
        b.begin_bar(k); b.fill_open_orders(); b.process_bar(); b.end_bar()
    b.place_bracket(1, 1, 8, 8, "c")          # fills 100.25: stop 98.25, target 102.25
    for k in (3, 4):
        b.begin_bar(k); b.fill_open_orders(); b.process_bar(); b.end_bar()
    return b


def test_stop_and_target_use_the_backtester_rules():
    b = _long_then([100, 100, 100, 100, 95, 95, 95])
    last = b.fills()[-1]                       # falls through the stop inside bar 4
    assert (last.reason, last.price) == ("stop", 98.25 - 0.25) and b.positions() == []
    b = _long_then([100, 100, 100, 100, 95, 95, 95], gap_open=95.0)
    last = b.fills()[-1]                       # opens below the stop: worse fill
    assert (last.reason, last.price) == ("stop_gap", 95.0 - 0.25)
    b = _long_then([100, 100, 100, 100, 103, 103, 103])
    last = b.fills()[-1]                       # through the target by a tick, no slippage
    assert (last.reason, last.price) == ("target", 102.25)


def test_session_end_closes_what_is_left_at_the_last_close():
    b = fb(bars_from_prices([100.0] * 6))
    b.start_session(0)
    b.begin_bar(0); b.fill_open_orders(); b.process_bar(); b.end_bar()
    b.place_bracket(1, 1, 4000, None, "c")
    for k in range(1, 6):
        b.begin_bar(k); b.fill_open_orders(); b.process_bar(); b.end_bar()
    b.end_session()
    assert b.positions() == [] and b.fills()[-1].reason == "cutoff_lastclose"


# ------------------------------------------------------------ account and floor

def test_balance_and_floor_follow_topstep_sim_rules_at_end_of_day():
    rules = ts.load_rules()
    b = fb(bars_from_prices([100.0] * 6), mode="combine")
    assert (b.balance, b.floor) == (50000, 48000)
    b.start_session(0)
    b.balance = 51500.0                                      # pretend a winning day
    b.end_session()
    assert b.floor == 49500 and b.account().prev_eod_balance == 51500
    floor, peak = ts.combine_floor_after_eod(48000, 50000, 51500, rules)
    assert (b.floor, b.peak) == (floor, peak)
    b.balance = 49000.0                                      # losing day: floor never falls
    b.start_session(0); b.end_session()
    assert b.floor == 49500
    x = fb(bars_from_prices([100.0] * 6), mode="xfa")
    assert (x.balance, x.floor) == (0, -2000)
    x.start_session(0); x.balance = 3000.0; x.end_session()
    assert x.floor == 0                                      # locks at 0


def test_floor_breach_marks_the_account_liquidated():
    bars = bars_from_prices([100, 100, 100] + [100 - 40 * i for i in range(1, 60)])
    b = fb(bars)
    b.start_session(0)
    for k in range(3):
        b.begin_bar(k); b.fill_open_orders(); b.process_bar(); b.end_bar()
    b.place_bracket(1, 1, 4000, None, "c")
    for k in range(3, 62):
        b.begin_bar(k); b.fill_open_orders(); b.process_bar(); b.end_bar()
        if b.liquidated:
            break
    assert b.liquidated and b.account().liquidated


# ------------------------------------------------------------ fault injection

def test_fault_orders_rejected():
    b = fb(bars_from_prices([100.0] * 5), faults=Faults(reject_orders=True))
    b.start_session(0)
    with pytest.raises(OrderRejected):
        b.place_bracket(1, 1, 40, None, "c")
    assert b.working_orders() == []


def test_fault_stop_not_confirmed_leaves_a_position_without_a_stop():
    b = fb(bars_from_prices([100.0] * 8), faults=Faults(stop_not_confirmed=True))
    b.start_session(0)
    b.begin_bar(0); b.fill_open_orders(); b.process_bar(); b.end_bar()
    b.place_bracket(1, 1, 40, None, "c")
    b.begin_bar(1); b.fill_open_orders(); b.process_bar(); b.end_bar()
    assert b.positions()[0].stop_price is None
    assert not any(o.kind == "stop" for o in b.working_orders())


def test_fault_stale_feed_pushes_the_clock_past_the_last_bar():
    b = fb(bars_from_prices([100.0] * 5), faults=Faults(stale_feed_minutes=5))
    b.start_session(0)
    b.begin_bar(0); b.fill_open_orders(); b.process_bar(); bar = b.end_bar()
    assert b.now() - bar.end_seconds == 5 * 60


def test_fault_duplicate_fill_reports_arrive_twice_but_count_once():
    b = fb(bars_from_prices([100.0] * 8), faults=Faults(duplicate_fill_reports=True))
    b.start_session(0)
    b.begin_bar(0); b.fill_open_orders(); b.process_bar(); b.end_bar()
    b.place_bracket(1, 1, 40, None, "c")
    b.begin_bar(1); b.fill_open_orders(); b.process_bar(); b.end_bar()
    fills = [e.fill for e in b.events() if e.fill is not None]
    assert len(fills) == 2 and fills[0] is fills[1]
    book = LocalBook()
    new = book.apply(b.events())
    assert len(new) == 1 and book.position == (1, 1) and len(book.fills) == 1
    day = DayState(); day.new_session(b.sdate)
    for f in new:
        day.on_fill(f)
    assert day.trades == 1


def test_fault_position_silently_changed_at_the_broker():
    b = fb(bars_from_prices([100.0] * 5))
    b.start_session(0)
    b.begin_bar(0); b.fill_open_orders(); b.process_bar(); b.end_bar()
    book = LocalBook.from_broker(b)
    b.inject_position(1, 3)                                  # no event
    assert b.positions()[0].contracts == 3 and book.position is None
    assert b.events(book.last_seq) == []


def test_fault_disconnect_raises_on_every_call():
    b = fb(bars_from_prices([100.0] * 5), faults=Faults(disconnected=True))
    b.start_session(0)
    for call in (b.positions, b.working_orders, lambda: b.flatten_all("x"),
                 lambda: b.place_bracket(1, 1, 40, None, "c")):
        with pytest.raises(BrokerDisconnected):
            call()


# ------------------------------------------------------------ day counters

def test_day_counters_reset_each_session_and_rebuild_from_fills():
    d1, d2 = pd.Timestamp("2015-03-02"), pd.Timestamp("2015-03-03")
    mk = lambda i, entry, sd, gross=None, fee=1.0: broker_mod.Fill(  # noqa: E731
        i, "o", "c", 0, sd, 1, 1, 100.0, fee, "entry" if entry else "stop", entry, gross)
    fills = [mk(1, True, d1), mk(2, False, d1, -10.0), mk(3, True, d1),
             mk(4, False, d1, -5.0), mk(5, True, d2), mk(6, False, d2, 8.0)]
    day = DayState()
    day.rebuild(fills, d1)
    assert (day.trades, day.consecutive_losses) == (2, 2)
    day.rebuild(fills, d2)                                   # new session: reset
    assert (day.trades, day.consecutive_losses) == (1, 0)
    day.on_fill(mk(7, True, d2)); day.on_fill(mk(8, False, d2, -3.0))
    assert (day.trades, day.consecutive_losses) == (2, 1)
    day.new_session(pd.Timestamp("2015-03-04"))
    assert (day.trades, day.consecutive_losses, day.locked) == (0, 0, None)


# ------------------------------------------------------------ stub client

def test_projectx_client_methods_all_raise_not_implemented():
    c = api_client.ProjectXClient(env_file=None)
    calls = [c.account, c.positions, c.working_orders,
             lambda: c.place_bracket(1, 1, 40, None, "x"),
             lambda: c.close_position("x"), lambda: c.cancel("x"),
             lambda: c.flatten_all(), lambda: c.events(), c.last_bar,
             c.bar_arrays, c.now, lambda: c.sleep(1)]
    for call in calls:
        with pytest.raises(NotImplementedError, match="Needs TopstepX API access"):
            call()
    assert "official ProjectX API documentation" in api_client.NEEDS_API
    abstract = {n for n, f in broker_mod.BrokerClient.__dict__.items()
                if getattr(f, "__isabstractmethod__", False)}
    assert abstract == {n for n in abstract if n in vars(api_client.ProjectXClient)}


def test_stub_client_reads_credential_names_from_the_environment_only(monkeypatch):
    monkeypatch.setenv("TOPSTEPX_USERNAME", "someone")
    monkeypatch.setenv("TOPSTEPX_API_KEY", "key-123456")
    assert api_client.ProjectXClient(env_file=None).has_credentials
    src = inspect.getsource(api_client)
    assert "requests" not in src and "socket" not in src and "urllib" not in src


# ------------------------------------------------------------ alerts

def test_alerts_log_to_console_and_file_and_redact_secrets(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TOPSTEPX_API_KEY", "super-secret-key")
    a = Alerts(tmp_path / "a.log")
    a.send("error", "login with super-secret-key failed")
    a.send("entry", "bought")                                # not a console event
    out = capsys.readouterr().out
    assert "super-secret-key" not in out and "***" in out and "bought" not in out
    text = (tmp_path / "a.log").read_text()
    assert "super-secret-key" not in text and "bought" in text
    assert a.count("error") == 1 and a.sent[0][1] == "login with *** failed"
    with pytest.raises(ValueError):
        a.send("nonsense", "x")


def test_discord_is_a_stub_with_no_network_code(tmp_path):
    a = Alerts(tmp_path / "a.log", discord_enabled=True, quiet=True)
    with pytest.raises(NotImplementedError, match="stub"):
        a.send("halt", "x")
    src = inspect.getsource(alerts_mod)
    assert "requests" not in src and "urllib" not in src and "socket" not in src
    assert "ALERT_WEBHOOK_URL" in alerts_mod.SECRET_ENV      # redacted, never read for sending


# ------------------------------------------------------------ the network guard itself

def test_the_network_guard_blocks_connections():
    s = socket.socket()
    with pytest.raises(RuntimeError, match="network access is blocked"):
        s.connect(("127.0.0.1", 9))
    with pytest.raises(RuntimeError):
        socket.create_connection(("example.com", 80))
    s.close()


def _blown(halt):
    bars = bars_from_prices([100, 100, 100] + [100 - 40 * i for i in range(1, 30)] + [100.0] * 10)
    b = fb(bars, halt_on_liquidation=halt)
    b.start_session(0)
    for k in range(3):
        b.begin_bar(k); b.fill_open_orders(); b.process_bar(); b.end_bar()
    b.place_bracket(1, 1, 4000, None, "c1")
    k = 3
    while not b.liquidated:
        b.begin_bar(k); b.fill_open_orders(); b.process_bar(); b.end_bar(); k += 1
    b.flatten_all("test")
    b.place_bracket(1, 1, 4000, None, "c2")
    b.begin_bar(k); b.fill_open_orders(); b.process_bar(); b.end_bar()
    return b


def test_a_liquidated_account_takes_no_more_entries_unless_parity_mode_is_on():
    assert _blown(True).positions() == []                    # the account is closed
    assert len([f for f in _blown(True).fills() if f.is_entry]) == 1
    assert len(_blown(False).positions()) == 1               # parity runs keep trading
