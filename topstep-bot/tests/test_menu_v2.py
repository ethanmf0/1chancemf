"""Menu v2 (limit round, Task 4): research units, ZN roll gap, per-market
constants and the resting-limit triggers T2L / T5L. Synthetic data, except the
tests that say they use ZN design data (skipped when it is not there)."""
import numpy as np
import pandas as pd
import pytest

from components import data, exits as X
from components import triggers as T
from components.features import TICK
from research import backtester as bt
from research import combo_engine as ce
from research import data_pipeline as dp
from research import market_constants as mc
from research import procedure as pr
from strategies.example_dummy import DummyStrategy
from tests.test_triggers import sess_from, walk_world

V1 = ce.load_cfg()
V2 = mc.load_cfg()
HAVE_ZN = (bt.PROCESSED / "zn_1m_front.parquet").exists()
HAVE_ES = (bt.PROCESSED / "es_1m_front.parquet").exists()
needs_zn = pytest.mark.skipif(not HAVE_ZN, reason="processed ZN data not available")


def quoted_zn(start, end):
    b = pd.read_parquet(bt.PROCESSED / "zn_1m_front.parquet", columns=bt.BAR_COLUMNS,
                        filters=[("session_date", ">=", pd.Timestamp(start)),
                                 ("session_date", "<=", pd.Timestamp(end))])
    return b.reset_index(drop=True)


# ---------------------------------------------------------------- research units (decision A)

def test_research_units_of_es_nq_are_the_quoted_prices():
    bars, _ = walk_world(pd.bdate_range("2012-01-02", periods=1))
    for m in ("es", "nq"):
        assert bt.to_research(bars, m) is bars
        assert bt.research_contract(bt.tradable_contracts()[m]) == bt.load_contract(bt.tradable_contracts()[m])


def test_research_contracts_keep_tick_value_and_fee():
    for name in ("ZN", "M6E"):
        q, r = bt.load_contract(name), bt.research_contract(name)
        assert r.tick_size == 0.25 and r.tick_value == pytest.approx(q.tick_value)
        assert r.fee_per_side == q.fee_per_side
    with pytest.raises(ValueError, match="M6E ticks"):
        bt.research_contract("6E")
    assert bt.market_tick_value("es") == 1.25 and bt.market_tick_value("nq") == 0.5
    assert bt.market_tick_value("zn") == 15.625


def frame(prices, offset=0.0):
    p = np.asarray(prices, float)
    return pd.DataFrame({"open": p[:, 0], "high": p[:, 1], "low": p[:, 2], "close": p[:, 3],
                         "adj_offset": offset})


def test_conversion_and_back_on_the_grid():
    q = frame([[1.2345, 1.2350, 1.2340, 1.2347]], offset=0.0013)
    r = bt.to_research(q, "6e")
    assert list(r.iloc[0, :4]) == [12345 * 0.25, 12350 * 0.25, 12340 * 0.25, 12347 * 0.25]
    assert r["adj_offset"][0] == 13 * 0.25
    for k in bt.PRICE_COLUMNS:
        assert bt.to_quoted(r[k].to_numpy(), "6e") == pytest.approx(q[k].to_numpy(), abs=1e-12)
    z = frame([[125 + 1 / 64, 126.0, 124.5, 125.0]])
    assert list(bt.to_research(z, "zn").iloc[0, :4]) == [(125 * 64 + 1) / 4, 126 * 16.0, 124.5 * 16, 2000.0]


def test_6e_half_ticks_round_high_up_low_down_open_close_nearest():
    q = frame([[1.23455, 1.23475, 1.23435, 1.23465]])
    r = bt.to_research(q, "6e").iloc[0]
    assert (r["high"], r["low"]) == (12348 * 0.25, 12343 * 0.25)
    assert (r["open"], r["close"]) == (12346 * 0.25, 12346 * 0.25)      # exact halves: even tick
    assert r["low"] <= min(r["open"], r["close"]) <= max(r["open"], r["close"]) <= r["high"]


def test_an_off_grid_zn_price_raises():
    with pytest.raises(ValueError, match="off the tradable grid"):
        bt.to_research(frame([[125.001, 126.0, 124.0, 125.0]]), "zn")


@needs_zn
def test_zn_design_trades_have_identical_dollar_pnl_in_both_units():
    q = quoted_zn("2012-01-01", "2012-06-30")
    sess = pd.read_parquet(bt.PROCESSED / "zn_sessions.parquet")
    r, _ = data.load("zn", "2012-01-01", "2012-06-30")
    for k in bt.PRICE_COLUMNS:
        assert (bt.to_quoted(r[k].to_numpy(), "zn") == q[k].to_numpy()).all()
    a = bt.run_backtest(q, sess, DummyStrategy(seed=3, stop_ticks=12, target_ticks=20),
                        bt.load_contract("ZN"), bt.default_engine_config()).trades
    b = bt.run_backtest(r, sess, DummyStrategy(seed=3, stop_ticks=12, target_ticks=20),
                        bt.research_contract("ZN"), bt.default_engine_config()).trades
    assert len(a) == len(b) > 100 and {"stop", "target"} <= set(a["exit_reason"])
    assert list(a["exit_reason"]) == list(b["exit_reason"])
    assert np.allclose(a["net_pnl"], b["net_pnl"]) and np.allclose(a["gross_pnl"], b["gross_pnl"])
    assert np.allclose(bt.to_quoted(b["entry_price"].to_numpy(), "zn"), a["entry_price"])


# ---------------------------------------------------------------- roll gap (decision B)

def test_roll_gap_median_of_the_last_common_minutes():
    t = pd.date_range("2012-03-01 12:00", periods=100, freq="min", tz="UTC")
    new = np.r_[np.full(40, 9.0), np.full(59, 2.0), 7.0]          # one bad last print
    out = pd.concat([pd.DataFrame({"session_date": pd.Timestamp("2012-03-01"), "instrument_id": i,
                                   "ts_utc": t, "close": c})
                     for i, c in ((1, np.zeros(100)), (2, new))])
    rolls = pd.DataFrame([{"decision_session": pd.Timestamp("2012-03-01"),
                           "effective_session": pd.Timestamp("2012-03-02"), "old_id": 1, "new_id": 2}])
    c = pd.DataFrame({"symbol": ["A", "B"], "expiry": [pd.Timestamp("2012-03-20")] * 2}, index=[1, 2])
    last = dp.roll_gaps(out, rolls, c)
    med = dp.roll_gaps(out, rolls, c, 60)
    assert last["gap"][0] == 7.0 and last["gap_method"][0] == "last_common_minute"
    assert med["gap"][0] == 2.0 and med["gap_method"][0] == "median_common_60"
    assert dp.Config.load(market="zn").gap_common_minutes == 60
    assert dp.Config.load(market="es").gap_common_minutes == 0


# ---------------------------------------------------------------- constants

def test_round_trip_formula_reproduces_the_registered_values():
    assert mc.round_trip_ticks("MES") == 3.0 and mc.round_trip_ticks("MNQ") == 4.4
    assert mc.round_trip_ticks("ZN") == 2.2
    cfg = pr.load_config()
    for m, name in (("es", "MES"), ("nq", "MNQ")):
        for p, mult in mc.BAR_MULTIPLE.items():
            assert pr.min_gross_ticks(p, m, cfg) == pytest.approx(mult * mc.round_trip_ticks(name))
    assert pr.min_gross_ticks("P1", "zn", cfg) == 4.4
    assert pr.min_gross_ticks("P1b", "zn", cfg) == 3.3
    assert V2["cost_rt_ticks"]["zn"] == mc.round_trip_ticks("ZN")
    from research import stage1_setups as s1
    assert s1.load_cfg()["cost_rt_ticks"]["zn"] == V2["cost_rt_ticks"]["zn"]


def test_v2_universe_and_es_nq_settings_unchanged_from_v1():
    cdf = ce.combos(V2)
    assert (cdf["market"] == "zn").sum() == 1764 and len(cdf) == 3 * 1764
    assert (cdf["market"].isin(["es", "nq"]) & cdf["trigger"].isin(V2["new_triggers"])).sum() == 784
    for k in ("setup_variants", "window_start_ct", "exits", "max_rth_gap_min", "design_end", "period"):
        assert V2[k] == V1[k], k
    assert V2["triggers"] == V1["triggers"] + ["T2L", "T5L"]
    for k in ("disaster_stop_ticks", "round_level_points", "e1_horizon_min", "contracts"):
        for m in ("es", "nq"):
            assert V2[k][m] == V1[k][m], (k, m)
    assert V2["round_level_points"]["zn"] == 1.0 * 64 * 0.25
    assert "6e" not in V2["markets"] and V2["parked_markets"] == ["6e"]


@pytest.mark.skipif(not (HAVE_ZN and HAVE_ES), reason="processed data not available")
def test_zn_disaster_stop_recomputes():
    r = mc.disaster_stop("zn")
    assert r["ticks"] == V2["disaster_stop_ticks"]["zn"]
    assert r["median_adr20_es"] == pytest.approx(V2["adr20_medians_ticks"]["es"])
    assert r["median_adr20_zn"] == pytest.approx(V2["adr20_medians_ticks"]["zn"])


def test_zn_e1_horizons_are_the_shortest_stage1_pass():
    p = ce.ROOT / "results" / "stage1" / V2["stage1_run"]["zn"] / "tests.csv"
    if not p.exists():
        pytest.skip("Stage 1 output not present")
    t = pd.read_csv(p)
    assert len(t) == 32 and set(t["market"]) == {"zn"} and set(t["bar_ticks"]) == {4.4}
    order = {"h30": 30, "h60": 60, "h120": 120, "close": None}
    for s in ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "none"):
        hs = [order[h] for h in t[(t["setup"] == f"{s}@v1") & t["pass"]]["horizon"]]
        want = None if not hs or all(h is None for h in hs) else min(h for h in hs if h is not None)
        assert ce.horizon(V2, "zn", s) == want, s


# ---------------------------------------------------------------- T2L

L = 100.0


def day(n=40, base=99.5, **bars):
    """n flat bars at `base` (high/low 1 tick around); bar<k> = (h, l, c)."""
    c = np.full(n, base)
    h, l = c + TICK, c - TICK
    for k, (hi, lo, cl) in bars.items():
        h[int(k[3:])], l[int(k[3:])], c[int(k[3:])] = hi, lo, cl
    return c, h, l


def t2l(c, h, l, levels=(("PDH", L),), **kw):
    s = sess_from(c, h, l, levels=levels, **kw)
    return s, T.BY_CODE["T2L"].events(s)


def test_t2l_needs_a_close_within_4_ticks_and_a_trade_through():
    c, h, l = day(bar10=(L, 99.25, 99.5), bar20=(L + TICK, 99.25, 99.5))
    _, (k, side, lev, lim, armed) = t2l(c, h, l)
    assert k.tolist() == [19] and side.tolist() == [-1] and lim.tolist() == [L]   # the touch at bar 10 did not fill
    assert armed.tolist() == [19]
    c, h, l = day(base=L - 5 * TICK, bar20=(L + TICK, 98.5, 98.75))               # never within 4 ticks
    assert len(t2l(c, h, l)[1][0]) == 0


def test_t2l_order_stays_after_price_moves_away_and_mirrors_below():
    c, h, l = day(bar30=(L + TICK, 98, 98))
    c[5:30], h[5:30], l[5:30] = 97.0, 97.25, 96.75                   # far from the level
    _, (k, side, _, _, armed) = t2l(c, h, l)
    assert k.tolist() == [29] and armed.tolist() == [4]
    c, h, l = day(base=L + 2 * TICK, bar20=(L + 3 * TICK, L - TICK, L + 2 * TICK))
    _, (k, side, _, lim, _) = t2l(c, h, l)
    assert k.tolist() == [19] and side.tolist() == [1] and lim.tolist() == [L]


def test_t2l_data_gap_cancels_and_a_later_close_places_again():
    c, h, l = day(bar20=(L + TICK, 99.25, 99.5), bar25=(L + TICK, 99.25, 99.5))
    s = sess_from(c, h, l, levels=(("PDH", L),))
    s.ts = s.ts + np.where(np.arange(s.n) >= 20, 20, 0)             # 20 minutes missing before bar 20
    k, _, _, _, armed = T.BY_CODE["T2L"].events(s)
    assert 19 not in k.tolist()                                     # nothing fills across the gap
    assert k.tolist() == [24] and armed.tolist() == [24]            # placed again after it


def test_t2l_no_fill_from_13_00_and_window_is_rth():
    c, h, l = day(bar9=(L + TICK, 99.25, 99.5), bar10=(L + TICK, 99.25, 99.5))
    _, (k, _, _, _, _) = t2l(c, h, l, start_ct=13 * 60 - 10)        # bar 10 starts 13:00
    assert k.tolist() == [8]
    c, h, l = day(bar9=(L + TICK, 99.25, 99.5))
    assert len(t2l(c, h, l, start_ct=8 * 60)[1][0]) == 0            # bars 0..9 are before 08:30


def test_t2l_off_grid_level_rests_away_from_price():
    x = L + 0.125                                                   # half tick (roll offset)
    c, h, l = day(bar10=(L + TICK, 99.25, 99.5), bar20=(L + 2 * TICK, 99.25, 99.5))
    _, (k, _, _, lim, _) = t2l(c, h, l, levels=(("PDH", x),))
    assert k.tolist() == [19] and lim.tolist() == [L + TICK]


def test_candidates_come_in_the_order_price_reaches_them():
    c, h, l = day(bar20=(L + 4 * TICK, 99.25, 99.5))
    _, (k, _, _, lim, _) = t2l(c, h, l, levels=(("PDC", L + 2 * TICK), ("PDH", L)))
    assert k.tolist() == [19, 19] and lim.tolist() == [L, L + 2 * TICK]


# ---------------------------------------------------------------- T5L

def test_t5l_prices_round_away_from_vwap_and_need_20_rth_bars():
    rng = np.random.default_rng(4)
    c = 100 + np.round(rng.normal(0, 6, 200)) * TICK
    s = sess_from(c, c + 4 * TICK, c - 4 * TICK)
    k, side, lev, lim, armed = T.BY_CODE["T5L"].events(s)
    assert len(k) > 5 and (k == armed).all() and (lev == -1).all() and (s.n_rth[k] >= 20).all()
    band = s.vwap[k] - side * 2 * s.sd_v[k]
    assert (np.abs(lim / TICK - np.round(lim / TICK)) < 1e-9).all()
    assert (-side * (lim - band) >= -1e-9).all() and (np.abs(lim - band) < TICK + 1e-9).all()
    for i in range(len(k)):
        assert bt.limit_fill(int(side[i]), lim[i], s.h[k[i] + 1], s.l[k[i] + 1], TICK)


@pytest.mark.parametrize("code", ["T2L", "T5L"])
def test_limit_events_do_not_look_ahead(code):
    bars, sess = walk_world(pd.bdate_range("2012-01-02", periods=25), seed=8, sd=3.0)
    S = ce.build_market(bars, sess, "es", V2)[-1]
    full = T.BY_CODE[code].events(S)
    cut = 1100                                      # bars kept
    short = sess_from(S.c[:cut], S.h[:cut], S.l[:cut])
    for name in ("o", "h", "l", "c", "v", "ts", "ct", "vwap", "sd_v", "n_rth"):
        setattr(short, name, getattr(S, name)[:cut])
    short.levels, short.cutoff = S.levels, S.cutoff
    part = T.BY_CODE[code].events(short)
    keep = full[0] + 1 < cut
    assert keep.sum() > 0
    for a, b in zip(full, part):
        assert np.array_equal(a[keep], b)


# ---------------------------------------------------------------- engine

def v2_small(setups=("S1+", "S7", "none"), exits=("E1", "E2_m1_r2", "E4", "E5", "E6_30")):
    c = dict(V2)
    c["markets"] = ["es"]
    c["setup_variants"] = [v for v in V2["setup_variants"] if v["name"] in setups]
    c["triggers"], c["exits"] = ["T2L", "T5L"], list(exits)
    return c


@pytest.fixture(scope="module")
def synth():
    dates = pd.bdate_range("2012-01-02", periods=45)
    bars, sess = walk_world(dates, seed=21, sd=3.0)
    cfg = v2_small()
    S = ce.build_market(bars, sess, "es", cfg)
    cdf = ce.combos(cfg)
    tr = ce.market_trades(S, "es", cfg, {c: i for i, c in enumerate(cdf["combo_id"])})
    return bars, sess, cfg, S, cdf, tr


def reference(S, code, sv, rule, cfg):
    """The resting orders played bar by bar, independently of the candidate
    arrays: [(session date, signal bar time, side, limit)]."""
    out = []
    ws = max(ce._minute(cfg["window_start_ct"][sv["setup"]]), 510)
    for s in S:
        if not s.tradeable:
            continue
        allowed = ce._allowed(s, sv, np.array([-1, 1]))
        if allowed is None:
            continue
        sides = [sd for sd, ok in zip((-1, 1), allowed) if ok]
        orders, used, free = {}, set(), 0           # (name, side) -> limit
        j = 1
        while j < s.n:
            k = j - 1                               # the close of bar k places / re-prices
            if s.ts[j] - s.ts[k] > 15:
                orders = {}
                j += 1
                continue
            if code == "T5L":
                orders = {}
            if k >= free and ws <= s.ct[k] < 780:
                if code == "T2L":
                    for lv in s.levels:
                        for sd in sides:
                            if 0 < (lv.price - s.c[k]) * -sd <= 4 * TICK and lv.key not in used:
                                orders[(lv.key, sd)] = lv.price
                elif s.n_rth[k] >= 20 and s.sd_v[k] > 0:
                    for sd in sides:
                        if sd not in used:
                            g = (s.vwap[k] - sd * 2 * s.sd_v[k]) / TICK
                            orders[(sd, sd)] = (np.ceil(g - 1e-6) if sd < 0 else np.floor(g + 1e-6)) * TICK
            if s.ct[j] >= 780 or s.ts[j] >= s.cutoff:
                j += 1
                continue
            hit = sorted((sd * (s.o[j] - px), sd, name, px) for (name, sd), px in orders.items()
                         if bt.limit_fill(sd, px, s.h[j], s.l[j], TICK))
            took = None
            for _, sd, name, px in hit:
                t = X.simulate(s, k, sd, rule, ce.horizon(cfg, "es", sv["setup"]),
                               cfg["disaster_stop_ticks"]["es"], cfg["round_level_points"]["es"],
                               limit=px, until=j)
                if t is not None:
                    took = t
                    used.add(name)
                    out.append((s.date, int(s.ts[k]), sd, float(px)))
                    break
            if took:
                orders, free = {}, took.exec_bar
                j = took.exec_bar + 1               # placed again from the exit bar's close
            else:
                j += 1
    return out


@pytest.mark.parametrize("code", ["T2L", "T5L"])
def test_engine_matches_a_bar_by_bar_replay_of_the_orders(synth, code):
    _, _, cfg, S, cdf, tr = synth
    total = 0
    for i, r in cdf[cdf["trigger"] == code].iterrows():
        sv = next(v for v in cfg["setup_variants"] if v["name"] == r["setup_variant"])
        g = tr[tr["combo"] == i]
        got = list(zip(g["session_date"], g["sig_utc_min"], g["side"], g["fill"]))
        assert got == reference(S, code, sv, X.BY_VARIANT[r["exit"]], cfg), r["combo_id"]
        total += len(got)
    assert total > 100


def test_limit_parity_with_the_backtester(synth):
    bars, sess, cfg, _, cdf, tr = synth
    ecfg = bt.default_engine_config()
    prep = bt.prepare(bars, sess, ecfg)
    spec = bt.load_contract("MES")
    checked = 0
    epoch = pd.Timestamp(0, tz="UTC")
    for i in tr["combo"].unique():
        t = tr[tr["combo"] == i].sort_values("entry_utc_min").reset_index(drop=True)
        res = bt.run_prepared(prep, ce._Replay(t, True), spec, ecfg)
        b = res.trades
        assert len(b) == len(t), cdf.loc[i, "combo_id"]
        for col, mine in (("entry_utc", "entry_utc_min"), ("exit_utc", "exit_utc_min")):
            assert (((b[col] - epoch) // pd.Timedelta(minutes=1)).to_numpy() == t[mine].to_numpy()).all()
        assert np.allclose(b["entry_price"], t["fill"]) and np.allclose(b["exit_price"], t["exit_px"])
        assert np.allclose(b["net_pnl"], t["net1"]) and list(b["exit_reason"]) == list(t["exit_reason"])
        assert res.counters["ignored_signals"] == 0
        checked += len(t)
    assert checked > 300


def test_limit_combo_rules_hold(synth):
    _, _, _, _, cdf, tr = synth
    trig = cdf.loc[tr["combo"], "trigger"].to_numpy()
    assert (tr["entry_ct"] < 780).all() and (tr["sig_ct"] >= 510).all()
    for (c, _), g in tr.groupby(["combo", "session_date"]):
        g = g.sort_values("entry_utc_min")
        assert (g["sig_utc_min"].to_numpy()[1:] >= g["exit_utc_min"].to_numpy()[:-1]).all()
        if cdf.loc[c, "trigger"] == "T5L":
            assert g["side"].is_unique                    # one fade per side per session
        else:
            assert g["level"].is_unique                   # one fill per level per session
    t5 = tr[trig == "T5L"]
    entry_cost = t5["c1"] - np.where(t5["exit_reason"] == "target", 0.0, 1.25)
    assert len(t5) and np.allclose(entry_cost, 1.22)      # fees only: no entry slippage
