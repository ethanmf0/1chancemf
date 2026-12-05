"""Triggers T1-T7, menu v1 (fixed parameters, not tuned).

events(session) returns every trigger event of the session as arrays
(k, side, level): k = local index of the SIGNAL bar (the bar whose close
fires the trigger; entry is the open of bar k + 1, as in the backtester),
side +1 long / -1 short, level = the level key (components/intraday.Level)
for T1, T2, T7, else -1. An event at bar k reads bars 0..k only.

Events are returned for signal bars starting 08:30..12:59 CT (T3 09:00..12:59);
the combo engine applies each setup's window, the setup state and direction,
one trade per level per session and one position at a time.

Readings of the menu text (config/combos_v1.yaml lists them too):
  T1  long: previous close <= level and close >= level + 2 ticks; short mirror.
  T2  short: previous close < level, high >= level - 2 ticks, close <= level - 4
      ticks ("reaches from below"); long mirror.
  T3  C20 = high - low of the 20 bars before the signal bar; compressed if
      C20 <= 0.5 x the median C20 at the same clock minute over the previous
      20 sessions; long if the close is above the high of those 20 bars.
      Every qualifying bar is an event.
  T4  armed (long) by a bar whose low <= VWAP + 2 ticks; a LATER bar with
      close > VWAP, close > previous high and VWAP > VWAP 10 bars ago fires and
      disarms. Short mirror. RTH bars only (VWAP needs >= 11 RTH bars).
  T5  short when close >= VWAP + 2 sd_V, long when close <= VWAP - 2 sd_V, after
      at least 20 RTH bars. Every qualifying bar is an event.
  T6  state machine over the whole session: impulse = within the last 30 bars
      the highest close (after the lowest low) exceeds the lowest low by
      >= 8 x ATR1; a new higher close extends it; a close retracing 30-60% of
      it is the pullback; a retrace > 60% cancels; after the pullback a bar
      closing above the previous high fires (long) and resets. Short mirror.
  T7  after any T1-type break of a level at bar b (traded or not), the first bar
      in b+1..b+5 closing >= 2 ticks back across the level fires, in the
      direction of the return.
"""
from __future__ import annotations

import numpy as np

from components.base import Trigger
from components.features import TICK
from components.intraday import RTH_FIRST, T3_FIRST, TRIGGER_END, Session

EMPTY = (np.zeros(0, int), np.zeros(0, int), np.zeros(0, np.int64))
EMPTY_LIMIT = EMPTY + (np.zeros(0), np.zeros(0, int))
MAX_GAP = 15                                      # config max_rth_gap / fill gap, minutes


def _pack(ks, sides, levels):
    if not len(ks):
        return EMPTY
    ks, sides, levels = np.asarray(ks, int), np.asarray(sides, int), np.asarray(levels, np.int64)
    o = np.lexsort((levels, ks))
    return ks[o], sides[o], levels[o]


def _in_window(s: Session, first: int = RTH_FIRST) -> np.ndarray:
    return (s.ct >= first) & (s.ct < TRIGGER_END)


class T1LevelBreak(Trigger):
    code, name = "T1", "level break"

    @staticmethod
    def breaks(s: Session):
        """All T1-type breaks in the session (any time): (k, side, level key, price)."""
        out = []
        if s.n < 2:
            return out
        pc, c = s.c[:-1], s.c[1:]
        for lv in s.levels:
            x = lv.price
            up = np.flatnonzero((pc <= x) & (c >= x + 2 * TICK)) + 1
            dn = np.flatnonzero((pc >= x) & (c <= x - 2 * TICK)) + 1
            out += [(int(k), 1, lv.key, x) for k in up] + [(int(k), -1, lv.key, x) for k in dn]
        return out

    def events(self, s: Session):
        w = _in_window(s)
        ev = [(k, sd, key) for k, sd, key, _ in self.breaks(s) if w[k]]
        return _pack(*zip(*ev)) if ev else EMPTY


class T2LevelRejection(Trigger):
    code, name = "T2", "level rejection"

    def events(self, s: Session):
        if s.n < 2:
            return EMPTY
        w = _in_window(s)[1:]
        pc, h, l, c = s.c[:-1], s.h[1:], s.l[1:], s.c[1:]
        ks, sides, levs = [], [], []
        for lv in s.levels:
            x = lv.price
            sh = np.flatnonzero(w & (pc < x) & (h >= x - 2 * TICK) & (c <= x - 4 * TICK)) + 1
            lg = np.flatnonzero(w & (pc > x) & (l <= x + 2 * TICK) & (c >= x + 4 * TICK)) + 1
            ks += sh.tolist() + lg.tolist()
            sides += [-1] * len(sh) + [1] * len(lg)
            levs += [lv.key] * (len(sh) + len(lg))
        return _pack(ks, sides, levs)


class T3Compression(Trigger):
    code, name = "T3", "compression breakout"
    N, MULT = 20, 0.5

    def events(self, s: Session):
        if s.n <= self.N or s.c20med is None:
            return EMPTY
        k = np.arange(self.N, s.n)
        k = k[(s.ct[k] >= T3_FIRST) & (s.ct[k] < TRIGGER_END)]
        if not len(k):
            return EMPTY
        med = s.c20med[s.ct[k] - T3_FIRST]
        comp = s.c20pre[k] <= self.MULT * med                   # NaN median -> False
        from numpy.lib.stride_tricks import sliding_window_view
        hi20 = sliding_window_view(s.h, self.N).max(1)[k - self.N]
        lo20 = sliding_window_view(s.l, self.N).min(1)[k - self.N]
        lg = k[comp & (s.c[k] > hi20)]
        sh = k[comp & (s.c[k] < lo20)]
        return _pack(np.r_[lg, sh], np.r_[np.ones(len(lg), int), -np.ones(len(sh), int)],
                     -np.ones(len(lg) + len(sh), np.int64))


class T4VwapPullback(Trigger):
    code, name = "T4", "VWAP trend pullback"
    LOOKBACK = 10

    def events(self, s: Session):
        ks, sides = [], []
        arm_l = arm_s = False
        vw, rth = s.vwap, s.n_rth
        for k in range(s.n):
            if not (s.ct[k] >= RTH_FIRST and s.ct[k] < TRIGGER_END) or not np.isfinite(vw[k]):
                continue
            ok_ctx = rth[k] > self.LOOKBACK and k >= self.LOOKBACK and np.isfinite(vw[k - self.LOOKBACK]) \
                and rth[k - self.LOOKBACK] >= 1
            if arm_l and ok_ctx and s.c[k] > vw[k] and s.c[k] > s.h[k - 1] and vw[k] > vw[k - self.LOOKBACK]:
                ks.append(k)
                sides.append(1)
                arm_l = False
            elif arm_s and ok_ctx and s.c[k] < vw[k] and s.c[k] < s.l[k - 1] and vw[k] < vw[k - self.LOOKBACK]:
                ks.append(k)
                sides.append(-1)
                arm_s = False
            if s.l[k] <= vw[k] + 2 * TICK:           # this bar arms; only a LATER bar can fire
                arm_l = True
            if s.h[k] >= vw[k] - 2 * TICK:
                arm_s = True
        return _pack(ks, sides, [-1] * len(ks))


class T5VwapBandFade(Trigger):
    code, name = "T5", "VWAP band fade"
    MIN_RTH, BAND = 20, 2.0

    def events(self, s: Session):
        w = _in_window(s) & (s.n_rth >= self.MIN_RTH) & np.isfinite(s.vwap) & (s.sd_v > 0)
        sh = np.flatnonzero(w & (s.c >= s.vwap + self.BAND * s.sd_v))
        lg = np.flatnonzero(w & (s.c <= s.vwap - self.BAND * s.sd_v))
        return _pack(np.r_[sh, lg], np.r_[-np.ones(len(sh), int), np.ones(len(lg), int)],
                     -np.ones(len(sh) + len(lg), np.int64))


class T6Flag(Trigger):
    code, name = "T6", "impulse, pullback, resume"
    WIN, MULT, RET_LO, RET_HI = 30, 8.0, 0.30, 0.60

    def events(self, s: Session):
        ks, sides = [], []
        for side in (1, -1):
            # mirror shorts by negating prices: a down-impulse is an up-impulse of -price
            c = s.c * side
            hi_ext = (s.h if side > 0 else -s.l)            # prior-bar "high" in mirrored space
            lo_ext = (s.l if side > 0 else -s.h)
            state, L, Hc, pb_k = 0, 0.0, 0.0, -1
            for k in range(s.n):
                atr = s.atr1[k] * TICK
                if state == 0:
                    if k + 1 < self.WIN or not np.isfinite(atr) or atr <= 0:
                        continue
                    a = k - self.WIN + 1
                    i_lo = a + int(np.argmin(lo_ext[a:k + 1]))
                    if i_lo >= k:
                        continue
                    i_hc = i_lo + 1 + int(np.argmax(c[i_lo + 1:k + 1]))
                    if c[i_hc] - lo_ext[i_lo] >= self.MULT * atr:
                        state, L, Hc = 1, lo_ext[i_lo], c[i_hc]
                        if i_hc < k:                         # bars after the high may already retrace
                            for j in range(i_hc + 1, k + 1):
                                state, Hc, pb_k = self._step(state, L, Hc, c[j], j, pb_k)
                                if state == 0:
                                    break
                    continue
                if state == 2 and k > pb_k and c[k] > hi_ext[k - 1] and self._retr(L, Hc, c[k]) <= self.RET_HI:
                    if _in_window(s)[k]:
                        ks.append(k)
                        sides.append(side)
                    state = 0
                    continue
                state, Hc, pb_k = self._step(state, L, Hc, c[k], k, pb_k)
        return _pack(ks, sides, [-1] * len(ks))

    def _retr(self, L, Hc, x):
        return (Hc - x) / (Hc - L)

    def _step(self, state, L, Hc, x, k, pb_k):
        if x > Hc:                                        # extension of the impulse
            return 1, x, -1
        r = self._retr(L, Hc, x)
        if r > self.RET_HI:
            return 0, Hc, -1
        if state == 1 and r >= self.RET_LO:
            return 2, Hc, k
        return state, Hc, pb_k


class T7FailedBreak(Trigger):
    code, name = "T7", "failed break"
    BARS = 5

    def events(self, s: Session):
        w = _in_window(s)
        ks, sides, levs = [], [], []
        for b, side, key, x in T1LevelBreak.breaks(s):
            for j in range(b + 1, min(b + 1 + self.BARS, s.n)):
                back = s.c[j] <= x - 2 * TICK if side > 0 else s.c[j] >= x + 2 * TICK
                if back:
                    if w[j]:
                        ks.append(j)
                        sides.append(-side)
                        levs.append(key)
                    break
        return _pack(ks, sides, levs)


# ---------------------------------------------------------------- menu v2: resting limit entries
#
# events(session) returns the CANDIDATE FILLS of the resting orders as arrays
# (k, side, level, limit, armed): an order at `limit` that rests during bar
# k + 1 trades through there (research/backtester.limit_fill). `armed` is the
# last bar whose close (re-)placed it; the order exists for a combo only if
# armed >= the first bar from which the combo may place orders (flat, inside the
# setup window). So one candidate list serves every combo. Candidates are in
# fill order: by bar, then the order reached first from that bar's open
# (side x (open - limit) ascending; ties: the sell, then the lower level key).
# `once` says what a filled trade uses up for the session.


def _no_gap(s: Session) -> np.ndarray:
    """ok[j]: a resting order survives into bar j (no data gap > 15 minutes
    before it, bar before the cutoff and before 13:00)."""
    ok = np.zeros(s.n, bool)
    ok[1:] = np.diff(s.ts) <= MAX_GAP
    return ok & (s.ts < s.cutoff) & (s.ct < TRIGGER_END)


def _segment_start(s: Session) -> np.ndarray:
    """For each bar j, the last bar <= j that follows a data gap (0 if none):
    orders resting before it were cancelled; its close may place new ones."""
    brk = np.r_[False, np.diff(s.ts) > MAX_GAP]
    return np.maximum.accumulate(np.where(brk, np.arange(s.n), 0))


def _pack_limit(s: Session, ks, sides, levs, limits, armed):
    if not len(ks):
        return EMPTY_LIMIT
    ks, sides, armed = (np.asarray(x, int) for x in (ks, sides, armed))
    levs, limits = np.asarray(levs, np.int64), np.asarray(limits, float)
    reach = sides * (s.o[ks + 1] - limits)
    o = np.lexsort((levs, sides, reach, ks))
    return ks[o], sides[o], levs[o], limits[o], armed[o]


def _trades_through(s: Session, side: int, limit) -> np.ndarray:
    if side > 0:
        return s.l <= limit - TICK + TICK * 1e-6
    return s.h >= limit + TICK - TICK * 1e-6


class T2LLevelLimit(Trigger):
    """When a bar closes below a level and within 4 ticks of it, rest a SELL
    limit at the level (mirror: BUY from above). The order stays until it fills,
    the combo takes a position, a data gap, or 13:00. (A bar closing 2 ticks
    beyond the level also cancels it, but such a bar has already traded through
    the limit, so the fill comes first.)"""
    code, name, limit, once = "T2L", "level fade, resting limit", True, "level"
    NEAR = 4

    def events(self, s: Session):
        if s.n < 2:
            return EMPTY_LIMIT
        ok, seg = _no_gap(s), _segment_start(s)
        window = (s.ct >= RTH_FIRST) & (s.ct < TRIGGER_END)
        out = [[], [], [], [], []]
        for lv in s.levels:
            x = lv.price
            for side in (-1, 1):
                dist = (x - s.c) * (-side)                  # > 0: price on the resting side
                arm = window & (dist > 0) & (dist <= self.NEAR * TICK + 1e-9)
                if not arm.any():
                    continue
                grid = x / TICK                             # a level between ticks (half-tick
                px = (np.ceil(grid - 1e-6) if side < 0      # roll offset) rounds AWAY from price
                      else np.floor(grid + 1e-6)) * TICK
                last = np.maximum.accumulate(np.where(arm, np.arange(s.n), -1))
                prev = np.r_[-1, last[:-1]]                 # last arming bar before bar j
                prev_seg = np.r_[0, seg[:-1]]
                j = np.flatnonzero(ok & _trades_through(s, side, px) & (prev >= 0) & (prev >= prev_seg))
                out[0] += (j - 1).tolist()
                out[1] += [side] * len(j)
                out[2] += [lv.key] * len(j)
                out[3] += [px] * len(j)
                out[4] += prev[j].tolist()
        return _pack_limit(s, *out)


class T5LVwapBandLimit(Trigger):
    """From 20 RTH bars on, rest a SELL limit at VWAP + 2 sd_V and a BUY limit
    at VWAP - 2 sd_V, re-priced at every bar close, rounded away from VWAP."""
    code, name, limit, once = "T5L", "VWAP band fade, resting limit", True, "side"
    MIN_RTH, BAND = 20, 2.0

    def events(self, s: Session):
        if s.n < 2:
            return EMPTY_LIMIT
        ok = _no_gap(s)
        live = ((s.ct >= RTH_FIRST) & (s.ct < TRIGGER_END) & (s.n_rth >= self.MIN_RTH)
                & np.isfinite(s.vwap) & (s.sd_v > 0))
        out = [[], [], [], [], []]
        for side in (-1, 1):
            band = (s.vwap - side * self.BAND * s.sd_v) / TICK
            px = (np.ceil(band - 1e-6) if side < 0 else np.floor(band + 1e-6)) * TICK
            k = np.flatnonzero(live[:-1] & ok[1:])
            lim = px[k]
            hit = (s.l[k + 1] <= lim - TICK + TICK * 1e-6) if side > 0 else \
                  (s.h[k + 1] >= lim + TICK - TICK * 1e-6)
            k, lim = k[hit], lim[hit]
            out[0] += k.tolist()
            out[1] += [side] * len(k)
            out[2] += [-1] * len(k)
            out[3] += lim.tolist()
            out[4] += k.tolist()
        return _pack_limit(s, *out)


TRIGGERS = [T1LevelBreak(), T2LevelRejection(), T3Compression(), T4VwapPullback(),
            T5VwapBandFade(), T6Flag(), T7FailedBreak()]           # menu v1
LIMIT_TRIGGERS = [T2LLevelLimit(), T5LVwapBandLimit()]            # added in menu v2
BY_CODE = {t.code: t for t in TRIGGERS + LIMIT_TRIGGERS}
