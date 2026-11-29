import dataclasses

import numpy as np
import pandas as pd
import pytest

from research import data_pipeline as dp

T = pd.Timestamp


def utc(s):
    return T(s, tz="UTC")


def ct(s):
    return T(s, tz="America/Chicago").tz_convert("UTC")


CFG = dp.Config(
    halt_start=1515, halt_end=1530, halt_last_session=T("2021-06-25"),
    roll_months="HMUZ", force_bdays=2, min_closure_minutes=30,
    manual_exclusions=(), holdout_start=T("2023-01-01"),
)


def bars(contracts, start_ct, end_ct, skip=lambda t: False, vol=None):
    """Bars every scheduled-open minute for each (symbol, instrument_id).
    vol(symbol, ts_ct) -> volume; price = 100 for the first contract, +10 per
    later contract, so roll gaps are known."""
    m = np.arange(dp.to_minutes([ct(start_ct)])[0], dp.to_minutes([ct(end_ct)])[0])
    m = m[dp.scheduled_open(m)]
    ts = pd.DatetimeIndex(m * 60_000_000_000, tz="UTC")
    rows = []
    for k, (sym, iid) in enumerate(contracts):
        price = 100.0 + 10 * k
        for t in ts:
            tc = t.tz_convert("America/Chicago")
            if skip(tc):
                continue
            v = vol(sym, tc) if vol else 10
            rows.append((t, iid, sym, price, price + 1, price - 1, price, v))
    return pd.DataFrame(rows, columns=["ts_utc", "instrument_id", "symbol",
                                       "open", "high", "low", "close", "volume"])


def run_one(raw, cfg=CFG, degraded=(), extra=()):
    cal = dp.build_calendar([dp.to_minutes(raw["ts_utc"])] +
                            [dp.to_minutes(e["ts_utc"]) for e in extra], cfg)
    return dp.process_market(raw, "ES", cal, cfg, list(degraded)), cal


# ------------------------------------------------------------ contracts

def test_third_friday():
    assert dp.third_friday(2024, 3) == T("2024-03-15")
    assert dp.third_friday(2020, 9) == T("2020-09-18")


@pytest.mark.parametrize("sym,first,expected", [
    ("ESU0", "2010-06-06", "2010-09-17"),
    ("ESU0", "2019-07-21", "2020-09-18"),   # same symbol, next decade
    ("ESH0", "2019-01-11", "2020-03-20"),
    ("NQZ9", "2025-02-14", "2029-12-21"),
    ("ESZ24", "2023-09-27", "2024-12-20"),
])
def test_decode_expiry_handles_decade(sym, first, expected):
    root = sym[:2]
    assert dp.decode_expiry(sym, root, utc(first)) == T(expected)


def test_spreads_dropped_and_contracts_keyed_by_instrument_id():
    a = bars([("ESZ2", 1), ("ESH3", 2)], "2022-12-04 17:00", "2022-12-06 16:00")
    spread = a[a.instrument_id == 1].assign(instrument_id=99, symbol="ESZ2-ESH3")
    # same symbol as id 1, a decade later -> a different contract
    later = bars([("ESZ2", 3)], "2032-12-05 17:00", "2032-12-06 16:00")
    raw = pd.concat([a, spread, later], ignore_index=True)
    res, _ = run_one(raw)
    assert 99 not in res.contracts.index
    assert 99 not in set(res.front.instrument_id)
    assert res.contracts.loc[1, "expiry"] == T("2022-12-16")
    assert res.contracts.loc[3, "expiry"] == T("2032-12-17")


def test_holiday_shifted_expiry_uses_last_trading_day():
    # ESM6: third Friday 2026-06-19 is Juneteenth; last bar Thursday 06-18
    a = bars([("ESM6", 1)], "2026-06-14 17:00", "2026-06-18 09:00")
    b = bars([("ESU6", 2)], "2026-06-14 17:00", "2026-06-24 16:00")
    c = dp.build_contracts(pd.concat([a, b]), "ES", "HMUZ", b.ts_utc.max())
    assert c.loc[1, "third_friday"] == T("2026-06-19")
    assert c.loc[1, "expiry"] == T("2026-06-18") and c.loc[1, "expiry_shifted"]
    assert c.loc[2, "expiry"] == T("2026-09-18") and not c.loc[2, "expiry_shifted"]


def test_outright_instrument_id_with_two_symbols_is_rejected():
    raw = bars([("ESZ2", 1)], "2022-12-04 17:00", "2022-12-05 16:00")
    raw.loc[raw.index[-1], "symbol"] = "ESH3"
    with pytest.raises(RuntimeError, match="several outrights"):
        run_one(raw)


def test_integrity_flags_id_with_two_symbols_and_overlap():
    raw = pd.DataFrame({
        # id 1 trades 15:00-15:02 under two symbols; id 2 reuses ESH2 at 15:01
        "ts_utc": [utc("2022-01-03 15:00"), utc("2022-01-03 15:02"), utc("2022-01-03 15:01")],
        "instrument_id": [1, 1, 2], "symbol": ["ESH2", "ESM2", "ESH2"],
        "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1})
    iss = dp.instrument_integrity(raw, "ES")
    assert "maps to more than one symbol" in set(iss.issue)
    assert "overlaps another instrument_id with same symbol" in set(iss.issue)


# ------------------------------------------------------------ sessions

def test_session_dates_sunday_open_and_dst():
    s = dp.session_dates(pd.Series([
        ct("2024-07-14 17:00"),   # Sun open -> Mon
        ct("2024-07-15 15:59"),   # Mon -> Mon
        ct("2024-07-15 17:00"),   # Mon evening -> Tue
        ct("2024-01-14 17:00"),   # winter Sunday -> Mon
        ct("2018-08-05 16:59"),   # Sunday pre-open print (seen in real data) -> Mon
    ]))
    assert list(s) == [T("2024-07-15"), T("2024-07-15"), T("2024-07-16"), T("2024-01-15"),
                       T("2018-08-06")]


def test_scheduled_open_across_dst():
    m = dp.to_minutes([utc("2024-07-10 21:30"), utc("2024-07-10 22:00"),
                       utc("2024-01-10 22:30"), utc("2024-01-10 23:00"),
                       utc("2024-07-13 15:00"), utc("2024-07-14 22:00")])
    assert list(dp.scheduled_open(m)) == [False, True, False, True, False, True]


def test_halt_expected_before_cutoff_and_gap_after():
    skip = lambda t: (t.hour * 100 + t.minute >= 1515) and (t.hour * 100 + t.minute < 1530)
    for day, expect_gap in (("2021-06-23", 0), ("2021-06-30", 15)):
        prev = (T(day) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        raw = bars([("ESU1", 1)], f"{prev} 17:00", f"{day} 16:00", skip=skip)
        res, cal = run_one(raw)
        bar = res.front[res.front.ts_chicago == T(f"{day} 15:30", tz="America/Chicago")]
        assert int(bar.gap_before.iloc[0]) == expect_gap


# ------------------------------------------------------------ closures

def test_inferred_closures_early_close_holiday_and_quiet_minutes():
    def skip(t):
        d = t.strftime("%Y-%m-%d")
        if d == "2022-11-25" and t.hour >= 12 and t.hour < 16:   # early close 12:00
            return True
        if t.strftime("%Y-%m-%d %H") >= "2022-12-25 17" and t.strftime("%Y-%m-%d %H") < "2022-12-26 17":
            return True                                            # whole session
        if d == "2022-11-29" and t.hour == 2 and t.minute < 10:   # 10 quiet minutes
            return True
        return False
    raw = bars([("ESZ2", 1)], "2022-11-20 17:00", "2022-12-02 16:00", skip=skip)
    raw2 = bars([("ESH3", 2)], "2022-12-25 17:00", "2022-12-30 16:00", skip=skip)
    raw = pd.concat([raw, raw2], ignore_index=True)
    res, _ = run_one(raw)
    st = res.sessions.set_index("session_date")["status"]
    assert st[T("2022-11-25")] == "early_close"
    assert st[T("2022-12-26")] == "closed"
    assert st[T("2022-11-29")] == "normal"
    assert st[T("2022-11-28")] == "normal"           # weekend before is not a gap
    f = res.front.set_index("ts_chicago")
    assert f.loc[T("2022-11-29 02:10", tz="America/Chicago"), "gap_before"] == 10
    assert f.loc[T("2022-11-27 17:00", tz="America/Chicago"), "gap_before"] == 0


# ------------------------------------------------------------ roll

def _roll_raw(cross_day="2022-12-08", old_back_day=None):
    """ESZ2 (exp 2022-12-16) -> ESH3. ESH3 volume exceeds ESZ2 in the session
    dated cross_day. ESM3 is two expiries away and has by far the highest
    volume while ESZ2 is still front (sessions before 12-06): it must not be
    chosen. After that it is quiet, so it never legitimately overtakes ESH3."""
    def vol(sym, t):
        sess = (t + pd.Timedelta(hours=7)).strftime("%Y-%m-%d")
        if sym == "ESM3":
            return 1000 if sess < "2022-12-06" else 1
        if sym == "ESZ2":
            return 50 if (sess >= cross_day and sess != old_back_day) else 100
        return 60
    return bars([("ESZ2", 1), ("ESH3", 2), ("ESM3", 3)],
                "2022-12-04 17:00", "2022-12-16 16:00", vol=vol)


def test_roll_effective_next_session_after_volume_crossover():
    res, _ = run_one(_roll_raw())
    r = res.rolls.iloc[0]
    assert (r.decision_session, r.effective_session) == (T("2022-12-08"), T("2022-12-09"))
    assert r.reason == "volume" and r.gap == pytest.approx(10.0)
    front = res.sessions.set_index("session_date")["front_symbol"]
    assert front[T("2022-12-08")] == "ESZ2" and front[T("2022-12-09")] == "ESH3"
    assert 3 not in set(res.front.instrument_id)
    first = res.front[res.front.session_date == T("2022-12-09")].iloc[0]
    assert first.is_roll and res.front.is_roll.sum() == 1


def test_never_rolls_back():
    res, _ = run_one(_roll_raw(cross_day="2022-12-06", old_back_day="2022-12-08"))
    assert len(res.rolls) == 1
    assert set(res.front[res.front.session_date >= T("2022-12-07")].symbol) == {"ESH3"}


def test_forced_roll_when_no_crossover():
    res, _ = run_one(_roll_raw(cross_day="2099-01-01"))
    r = res.rolls.iloc[0]
    assert r.reason == "forced"
    # next session within 2 business days of Fri 2022-12-16 expiry -> Wed 14th
    assert r.effective_session == T("2022-12-14")


def test_back_adjust_offsets():
    rolls = pd.DataFrame({"effective_session": [T("2020-03-13"), T("2020-06-12")],
                          "gap": [2.0, -5.0]})
    s = pd.Series([T("2020-03-12"), T("2020-03-13"), T("2020-06-11"), T("2020-06-12")])
    assert list(dp.back_adjust_offsets(s, rolls)) == [-3.0, -5.0, -5.0, 0.0]


# ------------------------------------------------------------ exclusions

def test_excluded_sessions_degraded_and_manual():
    sessions = pd.Index([T("2014-12-30"), T("2014-12-31"), T("2015-01-02"),
                         T("2020-02-27"), T("2020-02-28"), T("2020-03-02")])
    manual = ((utc("2014-12-30 22:15"), utc("2015-01-01 23:00"), "manual"),)
    r = dp.excluded_sessions(sessions, ["2020-02-27"], manual)
    assert list(r != "") == [False, True, False, True, True, False]


def test_excluded_flag_on_bars():
    raw = bars([("ESH0", 1)], "2020-02-25 17:00", "2020-02-28 16:00")
    res, _ = run_one(raw, degraded=["2020-02-26"])
    ex = res.front.groupby("session_date").excluded.first()
    assert list(ex) == [True, True, False]   # 26th, 27th (starts 26th 17:00 CT), 28th


# ------------------------------------------------------------ holdout + output

def _holdout_raw(with_2023=True):
    raw = bars([("ESZ2", 1), ("ESH3", 2)], "2022-12-04 17:00", "2022-12-16 16:00",
               vol=lambda s, t: 100 if (s == "ESZ2") == (t < T("2022-12-08", tz="America/Chicago")) else 50)
    if with_2023:
        late = bars([("ESH3", 2), ("ESM3", 3)], "2023-03-05 17:00", "2023-03-17 16:00",
                    vol=lambda s, t: 100 if (s == "ESH3") == (t < T("2023-03-09", tz="America/Chicago")) else 50)
        raw = pd.concat([raw, late], ignore_index=True)
    return raw


def test_holdout_split_and_main_independent_of_holdout_data():
    res, _ = run_one(_holdout_raw(True))
    (front, rolls, sess), (hfront, hrolls, hsess) = dp.split_holdout(res, CFG.holdout_start)
    assert front.session_date.max() < T("2023-01-01")
    assert front.ts_utc.max() < utc("2023-01-01")
    assert hfront.session_date.min() >= T("2023-01-01")
    assert dp.validate(front, rolls, sess, CFG.holdout_start) == []
    assert dp.validate(hfront, hrolls, hsess) == []
    assert front.adj_offset.iloc[-1] == 0.0          # anchored inside main
    res2, _ = run_one(_holdout_raw(False))
    (front2, rolls2, _), _ = dp.split_holdout(res2, CFG.holdout_start)
    pd.testing.assert_frame_equal(front.drop(columns="gap_before"),
                                  front2.drop(columns="gap_before"))
    pd.testing.assert_frame_equal(rolls, rolls2)


def test_validate_catches_bad_bars_and_duplicates():
    res, _ = run_one(_holdout_raw(False))
    (front, rolls, sess), _ = dp.split_holdout(res, CFG.holdout_start)
    bad = front.copy()
    bad.loc[5, "high"] = bad.loc[5, "low"] - 1
    assert "bar with open/close outside high-low" in dp.validate(bad, rolls, sess)
    dup = pd.concat([front.iloc[:3], front.iloc[2:3], front.iloc[3:]], ignore_index=True)
    assert "timestamps not strictly increasing" in dp.validate(dup, rolls, sess)
    leak = front.copy()
    leak.loc[len(leak) - 1, "session_date"] = T("2023-01-03")
    assert "main file contains holdout data" in dp.validate(leak, rolls, sess, CFG.holdout_start)


def test_parquet_roundtrip_keeps_utc(tmp_path):
    res, _ = run_one(_holdout_raw(False))
    (front, _, _), _ = dp.split_holdout(res, CFG.holdout_start)
    p = tmp_path / "f.parquet"
    front.to_parquet(p, index=False)
    back = pd.read_parquet(p)
    assert str(back.ts_utc.dt.tz) == "UTC"
    assert str(back.ts_chicago.dt.tz) == "America/Chicago"
    pd.testing.assert_frame_equal(front, back, check_dtype=False)
