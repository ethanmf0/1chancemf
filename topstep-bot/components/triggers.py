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


TRIGGERS = [T1LevelBreak(), T2LevelRejection(), T3Compression(), T4VwapPullback(),
            T5VwapBandFade(), T6Flag(), T7FailedBreak()]
BY_CODE = {t.code: t for t in TRIGGERS}
