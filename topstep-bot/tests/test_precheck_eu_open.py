"""Tests for research/precheck_eu_open.py on hand-made overnight sessions."""
import math

import numpy as np
import pandas as pd
import pytest

from research import precheck_eu_open as pe

CT = "America/Chicago"


def night(session, prev_day, price=lambda i: 1000.0, drop=(), excluded=False,
          start="17:00", end="03:00"):
    """Bars every minute from prev_day 17:00 to session-day 03:00 CT.
    price(i) gives the bar's open and close for minute i (0 = 17:00)."""
    ts = pd.date_range(f"{prev_day} {start}", f"{session} {end}", freq="min", tz=CT)
    keep = [i for i in range(len(ts)) if ts[i].strftime("%H:%M") not in drop
            and i not in drop]
    ts = ts[keep]
    px = np.array([price(i) for i in keep], dtype=float)
    return pd.DataFrame({
        "ts_utc": ts.tz_convert("UTC"), "ts_chicago": ts,
        "session_date": pd.Timestamp(session), "open": px, "high": px + 0.25,
        "low": px - 0.25, "close": px, "volume": 1, "instrument_id": 1,
        "is_roll": False, "adj_offset": 0.0, "excluded": excluded})


def minute_of(hhmm, base="17:00"):
    h, m = map(int, hhmm.split(":"))
    b = 17 * 60
    return (h * 60 + m - b) % (24 * 60)


ENTRY_I, EXIT_I = minute_of("22:30"), minute_of("02:30")


def ramp_price(i):
    """Price steps up by 0.25 per minute after 22:30: the 02:30 open is
    240 minutes later, i.e. 240 ticks above the 22:30 open."""
    return 1000.0 + max(0, i - ENTRY_I) * 0.25


# ------------------------------------------------------------ window and gross

def test_window_crosses_midnight_and_gross_ticks():
    t = pe.session_table(night("2015-03-04", "2015-03-03", ramp_price))
    r = t.iloc[0]
    assert r.status == "valid"
    assert (r.entry_ct, r.exit_ct) == (22 * 60 + 30, 2 * 60 + 30)
    assert (r.entry, r.exit) == (1000.0, 1060.0)
    assert r.gross == 240.0


def test_monday_session_uses_sunday_2230():
    # Sunday evening bars only (Globex opens Sunday 17:00)
    t = pe.session_table(night("2015-03-02", "2015-03-01", ramp_price))
    r = t.iloc[0]
    assert r.status == "valid" and r.gross == 240.0


def test_missing_exact_bars_use_the_next_bar_within_5_minutes():
    t = pe.session_table(night("2015-03-04", "2015-03-03", ramp_price,
                               drop={"22:30", "22:31", "02:30"}))
    r = t.iloc[0]
    assert r.status == "valid"
    assert (r.entry_ct, r.exit_ct) == (22 * 60 + 32, 2 * 60 + 31)
    # entry 22:32 open = 1000.50; exit 02:31 open = 1000 + 241 x 0.25 = 1060.25
    assert r.gross == (1060.25 - 1000.50) / 0.25
    c = pe.counters(pe.add_q2(t))
    assert (c["later_entry_bar"], c["later_exit_bar"]) == (1, 1)


def test_no_entry_or_exit_bar_within_5_minutes_is_skipped_and_counted():
    gone_e = {f"22:{m}" for m in range(30, 35)}
    gone_x = {f"02:{m:02d}" for m in range(30, 35)}
    t1 = pe.session_table(night("2015-03-04", "2015-03-03", drop=gone_e))
    t2 = pe.session_table(night("2015-03-04", "2015-03-03", drop=gone_x))
    assert t1.iloc[0].status == "missing_entry" and t2.iloc[0].status == "missing_exit"
    # a bar at 22:35 is too late
    t3 = pe.session_table(night("2015-03-04", "2015-03-03", drop=gone_e - {"22:35"}))
    assert t3.iloc[0].status == "missing_entry"
    c = pe.counters(pe.add_q2(pd.concat([t1, t2])))
    assert (c["missing_entry"], c["missing_exit"], c["q1_traded"]) == (1, 1, 0)


def test_gap_rule_skips_only_runs_longer_than_15_minutes():
    fifteen = {f"00:{m:02d}" for m in range(10, 25)}          # 15 missing: kept
    sixteen = fifteen | {"00:25"}                             # 16 missing: skip
    many_short = {f"{h:02d}:{m:02d}" for h in (23, 0, 1) for m in range(0, 60, 2)}
    assert pe.session_table(night("2015-03-04", "2015-03-03", drop=fifteen)).iloc[0].status == "valid"
    t = pe.session_table(night("2015-03-04", "2015-03-03", drop=sixteen))
    assert t.iloc[0].status == "gap" and t.iloc[0].max_gap == 16
    # 90 quiet minutes in total, but never more than 1 in a row: valid
    assert pe.session_table(night("2015-03-04", "2015-03-03", drop=many_short)).iloc[0].status == "valid"


def test_excluded_sessions_are_skipped_and_counted():
    t = pe.session_table(pd.concat([
        night("2015-03-04", "2015-03-03", ramp_price, excluded=True),
        night("2015-03-05", "2015-03-04", ramp_price)], ignore_index=True))
    assert list(t.status) == ["excluded", "valid"]
    assert pe.counters(pe.add_q2(t))["excluded"] == 1


# ------------------------------------------------------------ V_D and the filter

def test_v_d_uses_only_bars_1700_to_2229():
    prices = {0: 100.0, 1: 101.0, 2: 100.0}           # 17:00, 17:01, 17:02

    def px(i):
        if i in prices:
            return prices[i]
        if i < minute_of("22:30"):
            return 100.0
        return 150.0 + i                              # after 22:29: ignored
    t = pe.session_table(night("2015-03-04", "2015-03-03", px))
    expect = math.sqrt(math.log(101 / 100) ** 2 + math.log(100 / 101) ** 2)
    assert t.iloc[0].v == pytest.approx(expect)


def test_v_d_with_a_quiet_minute_uses_consecutive_bars_present():
    def px(i):
        return {0: 100.0, 2: 104.0}.get(i, 104.0 if i > 2 else 100.0)
    t = pe.session_table(night("2015-03-04", "2015-03-03", px, drop={1}))
    assert t.iloc[0].v == pytest.approx(abs(math.log(104 / 100)))


def table(vs, status=None):
    n = len(vs)
    return pd.DataFrame({"session_date": pd.bdate_range("2012-01-02", periods=n),
                         "status": status or ["valid"] * n, "v": vs,
                         "gross": [1.0] * n})


def test_trailing_median_uses_only_the_previous_60_and_is_strict():
    vs = [float(i % 10) for i in range(60)] + [4.5, 4.5, 100.0]
    t = pe.add_q2(table(vs))
    assert t.q2_state.iloc[:60].eq("no_history").all()      # fewer than 60: no trade
    med = float(np.median(vs[0:60]))                         # 4.5
    assert t.v_median.iloc[60] == med
    assert t.q2_state.iloc[60] == "filter_off"               # equal is not greater
    # session 62: median of sessions 2..61 (its own V not included)
    assert t.v_median.iloc[62] == float(np.median(vs[2:62]))
    assert t.q2_state.iloc[62] == "traded"


def test_sessions_skipped_for_entry_or_exit_still_count_toward_the_median():
    vs = [1.0] * 30 + [9.0] * 30 + [5.1]
    st = ["missing_entry"] * 30 + ["valid"] * 31
    t = pe.add_q2(table(vs, st))
    assert t.v_median.iloc[60] == 5.0            # median of 30 x 1 and 30 x 9
    assert t.q2.iloc[60]
    assert not t.q2.iloc[:30].any()              # skipped sessions never trade


# ------------------------------------------------------------ guards

def test_date_guard_refuses_2019_and_pre_2010(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no file may be read")
    monkeypatch.setattr(pd, "read_parquet", boom)
    for start, end in (("2010-06-07", "2019-01-02"), ("2009-01-01", "2018-12-31")):
        with pytest.raises(SystemExit):
            pe.main(["--start", start, "--end", end])
        with pytest.raises(SystemExit):
            pe.load("es", start, end)


def test_the_loader_never_opens_holdout_files(monkeypatch):
    opened = []
    real = pd.read_parquet

    def spy(path, *a, **k):
        opened.append(str(path))
        return real(path, *a, **k)
    monkeypatch.setattr(pd, "read_parquet", spy)
    try:
        pe.load("es", "2015-12-01", "2015-12-31")   # 2016-2018 is sealed
    except FileNotFoundError:
        pass
    assert opened and not any("holdout" in p for p in opened)


# ------------------------------------------------------------ costs, stats, verdict

def test_fee_ticks_for_micros_and_net():
    assert pe.fee_ticks("MES") == pytest.approx(0.976)
    assert pe.fee_ticks("MNQ") == pytest.approx(2.44)
    t = table([1.0] * 4)
    t["gross"] = [10.0, 20.0, 0.0, 10.0]
    s = pe.stats(t, "MES")
    assert s["net_2"] == pytest.approx(10 - 2 - 0.976)
    assert s["net_4"] == pytest.approx(10 - 4 - 0.976)
    assert s["usd_per_micro"] == pytest.approx(10 * 1.25)


def test_stats_by_hand():
    t = pd.DataFrame({"session_date": pd.to_datetime(
        ["2010-07-01", "2010-08-01", "2011-03-01", "2012-03-01"]),
        "gross": [4.0, -2.0, 6.0, -4.0]})
    s = pe.stats(t, "MNQ")
    sd = float(np.std([4, -2, 6, -4], ddof=1))
    assert s["n"] == 4 and s["mean"] == 1.0 and s["median"] == 1.0
    assert s["t"] == pytest.approx(1.0 / (sd / 2))
    assert s["hit"] == 0.5
    assert s["yearly"][2010] == 1.0 and s["yearly"][2011] == 6.0
    assert s["yearly"][2012] == -4.0 and math.isnan(s["yearly"][2013])
    assert s["positive_years"] == 2


def cell(mean, t, years):
    return {"n": 1000, "mean": mean, "t": t, "positive_years": years}


def test_verdict_pass_kill_and_inconclusive():
    base = {("Q1", "es"): cell(3, 1.5, 5), ("Q1", "nq"): cell(3, 1.5, 5)}
    p = pe.verdict({**base, ("Q2", "es"): cell(10.0, 2.0, 6), ("Q2", "nq"): cell(5, 1.2, 5)})
    assert p[0] == "PASS"
    # NQ needs 13: 12.9 is not enough; ES 9.9 not enough either
    i = pe.verdict({**base, ("Q2", "es"): cell(9.9, 3, 9), ("Q2", "nq"): cell(12.9, 3, 9)})
    assert i[0] == "INCONCLUSIVE"
    k1 = pe.verdict({**base, ("Q2", "es"): cell(4, 1.5, 6), ("Q2", "nq"): cell(-1, 1.5, 6)})
    assert k1[0] == "KILL" and "all four" in k1[1]
    k2 = pe.verdict({**base, ("Q2", "es"): cell(8, 0.9, 6), ("Q2", "nq"): cell(8, 0.5, 6)})
    assert k2[0] == "KILL" and "t < 1" in k2[1]
    y = pe.verdict({**base, ("Q2", "es"): cell(11, 2.5, 5), ("Q2", "nq"): cell(5, 1.5, 4)})
    assert y[0] == "INCONCLUSIVE"                 # 5 positive years < 6


def test_journal_rows(tmp_path):
    p = tmp_path / "precheck_runs.csv"
    pe.append_journal([{"run_id": "x", "family": "eu_open", "variation": "Q1",
                        "market": "es", "n": 5, "verdict": "KILL"}], p)
    pe.append_journal([{"run_id": "y", "family": "eu_open", "variation": "Q2"}], p)
    d = pd.read_csv(p)
    assert list(d.columns) == pe.JOURNAL_FIELDS
    assert list(d.run_id) == ["x", "y"]
