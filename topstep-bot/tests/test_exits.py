"""components/exits.py: E1-E6 played with the backtester's fill rules, by hand."""
import numpy as np
import pytest

from components import exits as X
from components import intraday as I
from components.features import TICK
from tests.test_triggers import sess_from

R = X.BY_VARIANT
DIS = 24          # ES disaster stop, ticks
STEP = 50.0


def flat(n=40, px=100.0):
    return np.full(n, px)


def test_fourteen_exit_variants():
    assert len(X.EXITS) == 14 and len({e.variant for e in X.EXITS}) == 14
    assert [e.variant for e in X.EXITS][:7] == ["E1", "E2_m1_r1.5", "E2_m1_r2", "E2_m1.5_r1.5",
                                                "E2_m1.5_r2", "E2_m2_r1.5", "E2_m2_r2"]


def test_e1_time_exit_opens_bar_at_entry_plus_h():
    c = flat()
    c[10:] = np.arange(30) * 0.25 + 100.0
    s = sess_from(c)
    t = X.simulate(s, 2, 1, R["E1"], 5, DIS, STEP)
    assert t.entry == 3 and t.fill == pytest.approx(s.o[3] + TICK)
    assert t.flat_sig == 7 and t.exit_bar == 8 and t.reason == "signal"       # open of the bar at entry + 5
    assert t.exit_px == pytest.approx(s.o[8] - TICK) and t.slipped
    t2 = X.simulate(s, 2, 1, R["E1"], None, DIS, STEP)                         # 14:59 close horizon
    assert t2.reason == "cutoff_lastclose" and t2.exit_bar == s.n - 1        # data ends before the cutoff
    s.cutoff = int(s.ts[20])
    t3 = X.simulate(s, 2, 1, R["E1"], None, DIS, STEP)
    assert t3.reason == "cutoff" and t3.exit_bar == 20 and t3.exit_px == pytest.approx(s.o[20] - TICK)
    assert X.simulate(s, 19, 1, R["E1"], None, DIS, STEP) is None             # entry bar at the cutoff


def test_disaster_stop_stop_first_and_gap():
    c = flat()
    lo = c - 0.25
    hi = c + 0.25
    lo[6] = 100.25 - 6.0 - 0.25           # fill 100.25 (open 100 + 1 tick), stop 24 ticks = 94.25
    hi[6] = 120.0                         # a target would also be hit: the stop counts first
    s = sess_from(c, h=hi, l=lo)
    t = X.simulate(s, 2, 1, R["E1"], None, DIS, STEP)
    assert t.reason == "stop" and t.exit_bar == 6 and t.exit_px == pytest.approx(94.25 - TICK)
    assert t.stop_ticks == 24
    c2 = c.copy()
    c2[6:] = 90.0
    s2 = sess_from(c2)                     # bar 6 opens at 100 then closes 90; bar 7 opens 90 < stop
    s2.o[6] = 93.0                         # gap through the stop at the open
    s2.h[6], s2.l[6] = 93.0, 90.0
    t2 = X.simulate(s2, 2, 1, R["E1"], None, DIS, STEP)
    assert t2.reason == "stop_gap" and t2.exit_px == pytest.approx(93.0 - TICK)


def test_e2_atr_stop_and_target_need_one_tick_through():
    c = flat(60)
    s = sess_from(c)
    s.atr5 = np.full(s.n, 4.0)            # ATR5 4 ticks
    rule = R["E2_m1.5_r2"]                # stop round(6) = 6 ticks, target 12 ticks
    k = 2
    fill = s.o[k + 1] + TICK
    tgt = fill + 12 * TICK
    s.h[8] = tgt                          # touches the target only
    s.h[9] = tgt + TICK                   # trades 1 tick through
    t = X.simulate(s, k, 1, rule, None, DIS, STEP)
    assert (t.stop_ticks, t.target_ticks) == (6, 12)
    assert t.reason == "target" and t.exit_bar == 9 and t.exit_px == pytest.approx(tgt) and not t.slipped
    s.atr5 = np.full(s.n, 30.0)           # 1.5 x 30 = 45 > 24 -> capped at the disaster stop
    t2 = X.simulate(s, k, 1, rule, None, DIS, STEP)
    assert t2.stop_ticks == 24 and t2.target_ticks == 48
    s.atr5 = np.full(s.n, np.nan)
    assert X.simulate(s, k, 1, rule, None, DIS, STEP) is None


def test_e3_trailing_stop_follows_the_highest_close():
    c = np.r_[flat(5), 101.0, 102.0, 103.0, 102.5, 101.0, flat(20, 101.0)]
    s = sess_from(c)
    s.atr5 = np.full(s.n, 2.0)            # m 2 -> distance 4 ticks = 1 point
    t = X.simulate(s, 2, 1, R["E3_m2"], None, DIS, STEP)
    # highest close 103 at bar 7 -> stop 102 from bar 8; bar 9 low (min(o, c) = 101) <= 102
    assert t.reason == "stop" and t.exit_bar == 9
    assert t.exit_px == pytest.approx(102.0 - TICK)
    s2 = sess_from(np.r_[flat(5), 99.5, 99.0, 98.0, flat(20, 98.0)])
    s2.atr5 = np.full(s2.n, 2.0)
    t2 = X.simulate(s2, 2, -1, R["E3_m2"], None, DIS, STEP)    # short: lowest close 98 -> stop 99
    assert t2.reason == "cutoff_lastclose" and t2.exit_px == pytest.approx(98.0 + TICK)
    s2.h[12] = 99.0                                              # a later high touching 99 stops it
    t3 = X.simulate(s2, 2, -1, R["E3_m2"], None, DIS, STEP)
    assert t3.reason == "stop" and t3.exit_bar == 12 and t3.exit_px == pytest.approx(99.0 + TICK)


def test_e4_vwap_cross_and_e6_stale_trade():
    c = np.r_[flat(10), 99.0, flat(20, 99.0)]
    s = sess_from(c)
    t = X.simulate(s, 2, 1, R["E4"], None, DIS, STEP)
    # bar 10 closes 99 < VWAP (~99.9) - 2 ticks -> flat at bar 11's open
    assert t.flat_sig == 10 and t.exit_bar == 11 and t.reason == "signal"
    s6 = sess_from(flat(80))
    s6.atr5 = np.full(s6.n, 8.0)          # needs 0.5 x 8 = 4 ticks of excursion
    t6 = X.simulate(s6, 2, 1, R["E6_30"], None, DIS, STEP)
    # entry bar 3 at minute ts[3]; the first close >= 30 minutes later is bar 32's close
    assert t6.flat_sig == 32 and t6.exit_bar == 33
    s6.h[10] = s6.o[3] + TICK + 1.0       # 4 ticks of excursion -> not stale
    t6b = X.simulate(s6, 2, 1, R["E6_30"], None, DIS, STEP)
    assert t6b.reason == "cutoff_lastclose"


def test_e5_next_level_target():
    s = sess_from(flat(40, 1000.0), levels=[("PDH", 1003.0), ("ONH", 1000.5), ("PDL", 990.0)])
    s.adr20 = 40.0
    fill = 1000.25                        # open 1000 + 1 tick
    # ONH 1000.5: 1000.25 target would be 0 ticks -> skipped; PDH 1003 -> 1002.75 = 10 ticks
    assert X.nearest_level_target(s, fill, 1, STEP) == 10
    # short: fill 999.75, PDL 990 -> 990.25 = 38 ticks <= ADR20 40
    assert X.nearest_level_target(s, 999.75, -1, STEP) == 38
    s.adr20 = 30.0
    assert X.nearest_level_target(s, 999.75, -1, STEP) is None
    s2 = sess_from(flat(40, 1048.0))      # only the round level 1050 above
    s2.adr20 = 40.0
    assert X.nearest_level_target(s2, 1048.25, 1, STEP) == int((1049.75 - 1048.25) / TICK)


def test_costs_by_hand():
    t = X.Trade(0, 1, 5, 5, 1, 100.25, 101.0, "target", False, 24, 3, -1)
    g, c1, c2, net1 = X.costs(t, 1.25, 0.61)
    assert net1 == pytest.approx(0.75 * 5 - 1.22)
    assert c1 == pytest.approx(1.22 + 1.25) and c2 == pytest.approx(1.22 + 2.5)   # entry slippage only
    t2 = X.Trade(0, 1, 5, 5, -1, 100.0, 100.5, "stop", True, 24, None, -1)
    g2, c1b, c2b, n2 = X.costs(t2, 0.5, 0.61)
    assert n2 == pytest.approx(-0.5 * 2 - 1.22) and c1b == pytest.approx(1.22 + 1.0)
    assert g2 == pytest.approx(n2 + c1b)
