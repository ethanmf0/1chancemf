"""Exits E1-E6, menu v1: E1 plus the 13 Stage 3 variants = 14 exit variants.

simulate() plays one trade through the session with the backtester's own fill
rules (research/backtester.py: entry_fill, entry_allowed, bar_exit order,
cutoff_exit, market_exit) and its bar order:
  1. forced flat at/after the cutoff (15:00 CT, early-close rule)
  2. a flat signal sent at the previous bar's close fills at this bar's open
  3. stop / target inside this bar, stop first; a target needs 1 tick through
  4. decisions at this bar's close (flat signals for the next bar)
The trade is the same as the backtester's for a Strategy that sends the entry
at the signal bar with stop_ticks / target_ticks and the flat signals at the
same bars (tests/test_combo_engine.py checks this).

Limit entries (simulate(..., limit=price, until=bar)): the order sent at bar k
rests from k + 1 and fills by backtester.limit_fill, up to bar `until`; no
entry slippage; on the fill bar only the stop is checked. A trigger that
re-prices its order every bar passes the last order's signal bar as k and
until = k + 1. E3 moves its stop every
bar, which the backtester's Signal cannot express; it uses the same bar rule.

Every exit also ends at the E1 time exit (the Stage 1 horizon for the setup x
market, or the 14:59 close = the 15:00 cutoff) and has the disaster stop
(ES 24 / NQ 80 ticks) wherever its own stop is wider or absent.

Readings (config/combos_v1.yaml):
  E1  flat signal at the close of the first bar starting >= entry + h - 1
      minutes -> exit at the next bar's open (the open of the bar at entry + h
      when no bar is missing).
  E2  stop = round(m x ATR5) ticks (>= 1, capped at the disaster stop); target
      = round(r x stop) ticks, from the fill.
  E3  stop = highest close since entry (lowest for shorts) - round(m x ATR5)
      ticks, updated at each bar close; initial = fill - that distance (capped
      at the disaster stop). ATR5 as known at the signal bar's close.
  E4  flat signal at the close of a bar >= 2 ticks on the wrong side of the RTH
      VWAP (the entry bar included).
  E5  target = nearest level of L beyond the fill (round levels: the next
      multiple) minus 1 tick, at least 1 tick away, used only if within
      1.0 x ADR20 ticks of the fill; otherwise no target.
  E6  at the close of the first bar with (bar close time - entry) >= M minutes,
      flat if the best excursion so far (high for longs) < 0.5 x ATR5. For a
      limit entry the fill bar counts only its close, not its high (low for
      shorts), which may have traded before the fill.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from components.base import Exit
from components.features import TICK
from components.intraday import Session
from research import backtester as bt


@dataclass(frozen=True)
class ExitRule(Exit):
    variant: str
    kind: str                       # E1..E6
    m: float | None = None          # ATR multiple (E2, E3)
    r: float | None = None          # target multiple (E2)
    minutes: int | None = None      # E6

    @property
    def code(self):                 # Component.id -> "E2@v1"
        return self.kind


def menu_exits() -> list:
    ex = [ExitRule("E1", "E1")]
    ex += [ExitRule(f"E2_m{m:g}_r{r:g}", "E2", m=m, r=r) for m in (1, 1.5, 2) for r in (1.5, 2)]
    ex += [ExitRule(f"E3_m{m:g}", "E3", m=m) for m in (2, 3, 4)]
    ex += [ExitRule("E4", "E4"), ExitRule("E5", "E5")]
    ex += [ExitRule(f"E6_{M}", "E6", minutes=M) for M in (30, 60)]
    return ex


EXITS = menu_exits()
BY_VARIANT = {e.variant: e for e in EXITS}


@dataclass
class Trade:
    sig: int            # local index of the signal bar
    entry: int          # entry bar (sig + 1; later for a resting limit)
    exit_bar: int       # bar the backtester records as the exit bar
    exec_bar: int       # bar in which the exit happens (a new signal may come at or after it)
    side: int
    fill: float
    exit_px: float
    reason: str
    slipped: bool       # exit paid slippage (everything except a target)
    stop_ticks: int
    target_ticks: int | None
    flat_sig: int       # local index of the bar that sent the flat signal (-1: none)
    limit: bool = False # limit entry: no entry slippage


def _first(mask: np.ndarray) -> int:
    i = int(np.argmax(mask)) if len(mask) else 0
    return i if len(mask) and mask[i] else -1


def nearest_level_target(s: Session, fill: float, side: int, round_step: float) -> int | None:
    """E5 target in ticks from the fill, or None."""
    lv = [x.price for x in s.levels if x.kind != "R"]
    if side > 0:
        nxt = math.floor(fill / round_step + 1e-9) * round_step + round_step   # next multiple above
        cands = [p for p in lv + [nxt, nxt + round_step] if p - TICK - fill >= TICK - 1e-9]
        if not cands:
            return None
        p = min(cands)
        t = (p - TICK - fill) / TICK
    else:
        nxt = math.ceil(fill / round_step - 1e-9) * round_step - round_step
        cands = [p for p in lv + [nxt, nxt - round_step] if fill - (p + TICK) >= TICK - 1e-9]
        if not cands:
            return None
        p = max(cands)
        t = (fill - (p + TICK)) / TICK
    t = int(round(t))
    if not np.isfinite(s.adr20) or t > s.adr20:
        return None
    return t


def limit_entry_bar(s: Session, k: int, side: int, limit: float, until: int | None = None,
                    max_gap: int = 15) -> int | None:
    """The bar in which a limit order sent at bar k fills, or None: never
    traded through by `until` (inclusive), or cancelled first by the cutoff or
    a data gap."""
    last = s.n - 1 if until is None else min(until, s.n - 1)
    for j in range(k + 1, last + 1):
        if not bt.entry_allowed(int(s.ts[j]), int(s.ts[j - 1]), s.cutoff, max_gap):
            return None
        if bt.limit_fill(side, limit, float(s.h[j]), float(s.l[j]), TICK):
            return j
    return None


def simulate(s: Session, k: int, side: int, rule: ExitRule, horizon: int | None, disaster: int,
             round_step: float, slip_ticks: int = 1, max_gap: int = 15,
             limit: float | None = None, until: int | None = None) -> Trade | None:
    """The trade a signal at bar k makes, or None (no entry: no next bar,
    entry blocked by the cutoff or a data gap, limit never filled, or ATR5
    unknown)."""
    n = s.n
    slip = slip_ticks * TICK
    is_limit = limit is not None
    if is_limit:
        e = limit_entry_bar(s, k, side, limit, until, max_gap)
        if e is None:
            return None
        fill = float(limit)
    else:
        e = k + 1
        if e >= n or not bt.entry_allowed(int(s.ts[e]), int(s.ts[k]), s.cutoff, max_gap):
            return None
        fill = bt.entry_fill(float(s.o[e]), side, slip)
    atr5 = s.atr5[k]
    if rule.kind in ("E2", "E3", "E6") and not (np.isfinite(atr5) and atr5 > 0):
        return None
    stop_t, tgt_t = disaster, None
    if rule.kind == "E2":
        st = max(1, int(round(rule.m * atr5)))
        stop_t = min(st, disaster)
        tgt_t = max(1, int(round(rule.r * stop_t)))
    elif rule.kind == "E5":
        tgt_t = nearest_level_target(s, fill, side, round_step)

    ts = s.ts
    jc = e + _first(ts[e:] >= s.cutoff) if _first(ts[e:] >= s.cutoff) >= 0 else n   # cutoff bar
    sl = slice(e, jc)
    H, L, O, C = s.h[sl], s.l[sl], s.o[sl], s.c[sl]
    if is_limit:                    # the fill bar's open came before the fill
        O = np.r_[fill, O[1:]]

    # stop per bar
    if rule.kind == "E3":
        dist = max(1, int(round(rule.m * atr5))) * TICK
        base = fill - side * min(dist, disaster * TICK)
        if side > 0:
            best = np.r_[-np.inf, np.maximum.accumulate(C)[:-1]] if len(C) else C
            stop = np.maximum(base, best - dist)
        else:
            best = np.r_[np.inf, np.minimum.accumulate(C)[:-1]] if len(C) else C
            stop = np.minimum(base, best + dist)
        stop_t = int(round(abs(fill - base) / TICK))
    else:
        st_px, tg_px, trig = bt.bracket_prices(fill, side, stop_t, tgt_t, TICK)
        stop = np.full(len(H), st_px)
    if rule.kind == "E3" or tgt_t is None:
        tg_px = trig = None
    # stop / target bar (step 3)
    if side > 0:
        hit_s = L <= stop
        hit_t = (H >= trig) if trig is not None else np.zeros(len(H), bool)
    else:
        hit_s = H >= stop
        hit_t = (L <= trig) if trig is not None else np.zeros(len(H), bool)
    if is_limit:
        hit_t[:1] = False           # no target on the fill bar
    j3 = _first(hit_s | hit_t)

    # flat signals (step 4 -> fill at the next bar's open)
    flats = []
    if horizon is not None:
        f = _first(ts[sl] >= ts[e] + horizon - 1)
        if f >= 0:
            flats.append(f)
    if rule.kind == "E4":
        vw = s.vwap[sl]
        f = _first(np.isfinite(vw) & (side * (C - vw) <= -2 * TICK + 1e-9))
        if f >= 0:
            flats.append(f)
    if rule.kind == "E6":
        f = _first(ts[sl] + 1 - ts[e] >= rule.minutes)
        if f >= 0:
            fav = (H if side > 0 else L)[:f + 1]
            if is_limit:
                fav = np.r_[max(fill, C[0]) if side > 0 else min(fill, C[0]), fav[1:]]
            exc = (fav.max() - fill) if side > 0 else (fill - fav.min())
            if exc < 0.5 * atr5 * TICK:
                flats.append(f)
    f_sig = min(flats) if flats else -1
    jf = f_sig + 1 if f_sig >= 0 else -1                  # local (relative to e) bar of the flat fill
    if jf >= len(H):
        jf = -1                                            # would fill at/after the cutoff bar

    cands = []
    if j3 >= 0:
        cands.append((j3, 3))
    if jf >= 0:
        cands.append((jf, 2))
    if cands:
        j, step = min(cands)
        bar = e + j
        if step == 2:
            px = bt.market_exit(float(s.o[bar]), side, slip)
            return Trade(k, e, bar, bar, side, fill, px, "signal", True, stop_t, tgt_t, e + f_sig, is_limit)
        no_tgt = is_limit and j == 0
        px, why, _ = bt.bar_exit(side, float(stop[j]), None if no_tgt else tg_px, None if no_tgt else trig,
                                 float(O[j]), float(H[j]), float(L[j]), slip)
        return Trade(k, e, bar, bar, side, fill, px, why, why != "target", stop_t, tgt_t, -1, is_limit)
    if jc < n:                                             # forced flat (step 1 of the cutoff bar)
        px, why, prev = bt.cutoff_exit(int(ts[jc]), s.cutoff, float(s.o[jc]), float(s.c[jc - 1]),
                                       side, slip, max_gap)
        return Trade(k, e, jc - 1 if prev else jc, jc, side, fill, px, why, True, stop_t, tgt_t, -1, is_limit)
    px = bt.market_exit(float(s.c[n - 1]), side, slip)    # data ended before the cutoff
    return Trade(k, e, n - 1, n, side, fill, px, "cutoff_lastclose", True, stop_t, tgt_t, -1, is_limit)


def costs(t: Trade, tick_value: float, fee_per_side: float, slip_ticks=(1, 2)) -> tuple:
    """(gross, c1, c2, net1) in $ at 1 micro. The trade was played at
    slip_ticks[0]; c = fees + slippage on a market entry and on a slipped exit.
    The 2-tick cost re-costs the same trade (stop and target prices are not
    moved), as the procedures' 2-tick stress does."""
    legs = int(not t.limit) + int(t.slipped)
    pv = tick_value / TICK
    net1 = (t.exit_px - t.fill) * t.side * pv - 2 * fee_per_side
    c1 = 2 * fee_per_side + legs * slip_ticks[0] * tick_value
    c2 = 2 * fee_per_side + legs * slip_ticks[1] * tick_value
    return net1 + c1, c1, c2, net1
