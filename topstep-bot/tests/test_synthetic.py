"""research/synthetic.py: within-session shuffle, session-order shuffle,
price noise. Synthetic bars only."""
import numpy as np
import pandas as pd
import pytest

from research import backtester as bt
from research import synthetic as sy

CT = "America/Chicago"
TICK = 0.25


def bars_for(dates, seed=0, n_bars=None, ar=0.0, planted_minute=None):
    """Sessions 08:30.. CT. Random walk on the tick grid. `ar`: each session's
    drift follows the previous session's return (day-to-day momentum).
    `planted_minute`: that bar index always rises 6 ticks."""
    rng = np.random.default_rng(seed)
    frames, px, prev_ret = [], 3000.0, 0.0
    for k, d in enumerate(dates):
        n = n_bars or int(rng.integers(40, 70))
        t = pd.date_range(f"{d:%Y-%m-%d} 08:30", periods=n, freq="min", tz=CT)
        drift = ar * prev_ret / n
        o, c = np.empty(n), np.empty(n)
        open0 = px + TICK * int(rng.integers(-4, 5))       # overnight gap
        p = open0
        for i in range(n):
            o[i] = p
            step = 6 * TICK if planted_minute == i else round((rng.normal(0, 1) + drift / TICK)) * TICK
            c[i] = o[i] + step
            p = c[i] if i == n - 1 else c[i] + TICK * int(rng.integers(-1, 2))
        prev_ret = c[-1] - open0
        px = c[-1]
        hi = np.maximum(o, c) + TICK * rng.integers(0, 3, n)
        lo = np.minimum(o, c) - TICK * rng.integers(0, 3, n)
        frames.append(pd.DataFrame({
            "ts_utc": t.tz_convert("UTC"), "ts_chicago": t, "session_date": pd.Timestamp(d.date()),
            "open": o, "high": hi, "low": lo, "close": c, "volume": rng.integers(1, 100, n),
            "instrument_id": 1 if k < len(dates) // 2 else 2, "is_roll": False,
            "adj_offset": 0.0 if k >= len(dates) // 2 else 10.0, "excluded": False}))
    return pd.concat(frames, ignore_index=True)


DATES = pd.bdate_range("2019-03-01", periods=60)


def _units(df):
    """Per session: first bar (open, close) and the multiset of (gap, body) of bars 2..n."""
    out = {}
    for d, s in df.groupby("session_date"):
        o, c = s["open"].to_numpy(), s["close"].to_numpy()
        gap = np.log(o[1:] / c[:-1])
        body = np.log(c[1:] / o[1:])
        out[d] = (o[0], c[0], c[-1], sorted(zip(np.round(gap, 9), np.round(body, 9))))
    return out


def _valid_ohlc(df):
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    return bool((h >= np.maximum(o, c) - 1e-9).all() and (l <= np.minimum(o, c) + 1e-9).all())


# ---------------------------------------------------------------- intraday shuffle

def test_intraday_shuffle_keeps_open_close_and_moves_destroys_timing():
    b = bars_for(DATES)
    s = sy.shuffle_intraday(b, seed=1, tick=None)
    u0, u1 = _units(b), _units(s)
    for d in u0:
        o0, first_c0, last0, m0 = u0[d]
        o1, first_c1, last1, m1 = u1[d]
        assert o1 == pytest.approx(o0) and first_c1 == pytest.approx(first_c0)
        assert last1 == pytest.approx(last0, rel=1e-12)            # session close kept
        assert np.allclose(np.array(m0), np.array(m1))             # same bar moves
    moved = sum(not np.allclose(b.loc[b.session_date == d, "close"],
                                s.loc[s.session_date == d, "close"]) for d in u0)
    assert moved == len(u0)                                        # timing changed
    assert _valid_ohlc(s)
    for col in ("ts_utc", "session_date", "instrument_id", "adj_offset", "excluded"):
        assert s[col].equals(b[col])
    for d in u0:                                                   # volume travels with the bar
        assert sorted(s.loc[s.session_date == d, "volume"]) == sorted(b.loc[b.session_date == d, "volume"])


def test_intraday_shuffle_rounds_to_tick_valid_and_reproducible():
    b = bars_for(DATES)
    s1, s2 = sy.shuffle_intraday(b, 7, TICK), sy.shuffle_intraday(b, 7, TICK)
    assert s1.equals(s2) and not s1.equals(sy.shuffle_intraday(b, 8, TICK))
    for k in ("open", "high", "low", "close"):
        assert np.allclose(s1[k] / TICK, np.round(s1[k] / TICK))
    assert _valid_ohlc(s1)
    last = s1.groupby("session_date")["close"].last() - b.groupby("session_date")["close"].last()
    assert (last.abs() <= 2 * TICK).all()                         # close kept up to rounding
    bt.prepare(s1, None, bt.default_engine_config())               # the backtester accepts it


def test_planted_time_of_day_edge_disappears_under_intraday_shuffle():
    b = bars_for(DATES, planted_minute=10)

    def move_at_10(df):
        return float(np.mean([g["close"].iloc[10] - g["open"].iloc[10]
                              for _, g in df.groupby("session_date")]))
    assert move_at_10(b) == pytest.approx(6 * TICK)
    after = np.mean([move_at_10(sy.shuffle_intraday(b, k, TICK)) for k in range(5)])
    assert abs(after) < 0.5                                       # 1.5 points before


def test_session_long_hold_is_unchanged_by_intraday_shuffle():
    """Why G12 needs a sessions mode: a hold from the session open to the
    session close earns exactly the same on intraday-shuffled data."""
    b = bars_for(DATES)
    s = sy.shuffle_intraday(b, 3, tick=None)

    def hold(df):
        g = df.groupby("session_date")
        return (g["close"].last() - g["open"].first()).to_numpy()
    assert np.allclose(hold(s), hold(b))


# ---------------------------------------------------------------- session-order shuffle

def _sessions_table(b, early=None):
    rows = []
    for d, g in b.groupby("session_date"):
        rows.append({"session_date": d, "closed_at_end": d == early,
                     "last_bar_ct": g["ts_chicago"].iloc[-1], "first_bar_ct": g["ts_chicago"].iloc[0]})
    return pd.DataFrame(rows)


def test_session_shuffle_keeps_each_day_intact_and_continuous():
    b = bars_for(DATES)
    early = DATES[5]
    sess = _sessions_table(b, early)
    s, ns = sy.shuffle_sessions(b, sess, seed=4, tick=None)
    assert len(s) == len(b) and (np.diff(s["ts_utc"].astype("int64")) > 0).all()
    assert sorted(s["session_date"].unique()) == sorted(b["session_date"].unique())
    # each slot holds one original session: same bar count, same relative path
    src = {d: g for d, g in b.groupby("session_date")}
    by_len = {}
    for d, g in src.items():
        by_len.setdefault(len(g), []).append(g)
    moved_dates = 0
    for d, g in s.groupby("session_date"):
        rel = g["close"].to_numpy() - g["open"].iloc[0]          # moves in points kept exactly
        assert any(np.allclose(rel, c["close"].to_numpy() - c["open"].iloc[0]) for c in by_len[len(g)])
        assert (g["ts_chicago"].dt.strftime("%H:%M").iloc[0]) == "08:30"
        moved_dates += (len(g) != len(src[d])
                        or not np.allclose(g["close"].to_numpy(), src[d]["close"].to_numpy()))
    assert moved_dates > len(DATES) // 2
    assert (s["adj_offset"] == 0).all() and _valid_ohlc(s)
    # continuity: next open = previous close x exp(the content session's own gap)
    o, c = s.groupby("session_date")["open"].first(), s.groupby("session_date")["close"].last()
    gaps = o.to_numpy()[1:] - c.to_numpy()[:-1]
    # the generator's gaps are <= 4 ticks, except the synthetic roll (offset 10 -> 0
    # with no raw jump) whose back-adjusted gap is about -10 points and travels with it
    big = gaps[np.abs(gaps) > 4 * TICK + 1e-9]
    assert len(big) <= 1 and all(abs(x + 10) <= 1.0 for x in big)
    # total move: start at the raw first open; end = start + (adjusted last close -
    # adjusted first open) - the overnight gap of the session placed first
    # (the first half carries adj_offset 10)
    ob = b.groupby("session_date")["open"].first() + b.groupby("session_date")["adj_offset"].first()
    cb = b.groupby("session_date")["close"].last() + b.groupby("session_date")["adj_offset"].last()
    own_gap = np.r_[0.0, ob.to_numpy()[1:] - cb.to_numpy()[:-1]]
    first_placed = np.random.default_rng(4).permutation(len(DATES))[0]
    end = b["open"].iloc[0] + (cb.iloc[-1] - ob.iloc[0]) - own_gap[first_placed]
    assert c.iloc[-1] == pytest.approx(end, abs=1e-9)
    for k in ("open", "high", "low", "close"):                   # still on the tick grid
        assert np.allclose(s[k] / TICK, np.round(s[k] / TICK))
    # the early-close row travelled with its bars
    row = ns[ns["closed_at_end"]]
    assert len(row) == 1
    new_d = row["session_date"].iloc[0]
    assert row["last_bar_ct"].iloc[0] == s.loc[s.session_date == new_d, "ts_chicago"].iloc[-1]
    assert len(s[s.session_date == new_d]) == len(b[b.session_date == early])
    eng = bt.default_engine_config()
    bt.prepare(sy.shuffle_sessions(b, sess, 4, TICK)[0], ns, eng)


def test_planted_day_to_day_edge_disappears_under_session_shuffle():
    dates = pd.bdate_range("2019-01-02", periods=200)
    b = bars_for(dates, seed=5, n_bars=30, ar=0.9)

    def lag1(df):
        g = df.groupby("session_date")
        r = np.log(g["close"].last() / g["open"].first()).to_numpy()
        return float(np.corrcoef(r[:-1], r[1:])[0, 1])
    assert lag1(b) > 0.5
    after = [lag1(sy.shuffle_sessions(b, None, k, TICK)[0]) for k in range(5)]
    assert abs(float(np.mean(after))) < 0.15


# ---------------------------------------------------------------- price noise

def test_noise_moves_each_price_by_at_most_one_tick_and_is_reproducible():
    b = bars_for(DATES)
    n1 = sy.price_noise(b, 11, TICK)
    for k in ("open", "high", "low", "close"):
        d = (n1[k] - b[k]).abs()
        assert (d <= TICK + 1e-9).all()
        assert np.allclose(n1[k] / TICK, np.round(n1[k] / TICK))
    assert set(np.round((n1["open"] - b["open"]) / TICK).astype(int)) == {-1, 0, 1}
    assert _valid_ohlc(n1)
    assert n1.equals(sy.price_noise(b, 11, TICK)) and not n1.equals(sy.price_noise(b, 12, TICK))
    two = sy.price_noise(b, 11, TICK, ticks=2)
    assert ((two["close"] - b["close"]).abs() <= 2 * TICK + 1e-9).all()
