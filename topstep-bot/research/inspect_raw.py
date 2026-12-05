"""Decompress and inspect raw Databento OHLCV-1m files (one-off data check).

Reads   data/raw/<mkt>/*.csv.zst  (never modified)
Writes  data/interim/<mkt>/       (decompressed CSV, JSON copies, report)

Standard library only. Usage:
    python -m research.inspect_raw es nq
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import sys
from array import array
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import compression.zstd as zstd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
CHICAGO = ZoneInfo("America/Chicago")
MONTH_CODES = "FGHJKMNQUVXZ"

SPIKE_PCT = 1.0        # |close-to-close| move in one bar, outrights only
RANGE_PCT = 2.0        # (high-low)/close within one bar, outrights only
SPIKE_MAX_GAP_MIN = 5  # only compare bars at most this many minutes apart


# ---------- small pure helpers (unit tested) ----------

def classify_symbol(symbol: str, root: str) -> str:
    """'outright' (e.g. ESZ4), 'spread' (e.g. ESZ4-ESH5) or 'other'."""
    out = rf"{root}[{MONTH_CODES}]\d{{1,2}}"
    if re.fullmatch(out, symbol):
        return "outright"
    if re.fullmatch(rf"{out}-{out}", symbol):
        return "spread"
    return "other"


_EPOCH_DAY_CACHE: dict[str, int] = {}


def epoch_minute(ts: str) -> int:
    """'2010-06-06T22:01:00.000000000Z' -> minutes since 1970-01-01 UTC."""
    d = ts[:10]
    day = _EPOCH_DAY_CACHE.get(d)
    if day is None:
        day = (date.fromisoformat(d) - date(1970, 1, 1)).days
        _EPOCH_DAY_CACHE[d] = day
    return day * 1440 + int(ts[11:13]) * 60 + int(ts[14:16])


def minute_to_utc(m: int) -> datetime:
    return datetime.fromtimestamp(m * 60, tz=timezone.utc)


_CT_HOUR_CACHE: dict[int, tuple[int, int]] = {}


def is_scheduled_open(m: int) -> bool:
    """Is epoch minute m inside the regular CME Globex equity schedule?

    Schedule (Chicago time): Sun 17:00 -> Fri 16:00, closed 16:00-17:00
    Mon-Thu. Holidays and historical maintenance halts are NOT modelled,
    so they show up as gaps and are reported, not hidden.
    """
    hour = m // 60
    ct = _CT_HOUR_CACHE.get(hour)
    if ct is None:
        t = datetime.fromtimestamp(hour * 3600, tz=timezone.utc).astimezone(CHICAGO)
        ct = (t.weekday(), t.hour)  # Chicago offset is whole hours
        _CT_HOUR_CACHE[hour] = ct
    wd, h = ct
    if wd == 5:                      # Saturday
        return False
    if wd == 6:                      # Sunday: opens 17:00
        return h >= 17
    if h == 16:                      # daily halt 16:00-17:00
        return False
    if wd == 4 and h >= 16:          # Friday close
        return False
    return True


def bar_problems(o: float, h: float, l: float, c: float, v: int,
                 kind: str) -> list[str]:
    """Return the names of any internal inconsistencies in one bar."""
    p = []
    if h < l:
        p.append("high<low")
    if not (l <= o <= h):
        p.append("open_outside_range")
    if not (l <= c <= h):
        p.append("close_outside_range")
    if v <= 0:
        p.append("zero_volume")
    if kind == "outright" and min(o, h, l, c) <= 0:
        p.append("nonpositive_price")
    return p


# ---------- file handling ----------

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def decompress(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    with zstd.open(src, "rb") as fin, tmp.open("wb") as fout:
        shutil.copyfileobj(fin, fout, length=1 << 22)
    tmp.replace(dst)


# ---------- inspection ----------

@dataclass
class InstStats:
    symbol: str
    kind: str
    rows: int = 0
    volume: int = 0
    first: str = ""
    last: str = ""
    prev_min: int = -1
    prev_close: float = 0.0
    duplicates: int = 0
    out_of_order: int = 0


@dataclass
class Report:
    market: str
    columns: list[str] = field(default_factory=list)
    head: list[list[str]] = field(default_factory=list)
    rows: int = 0
    first_ts: str = ""
    last_ts: str = ""
    insts: dict[tuple[str, str], InstStats] = field(default_factory=dict)
    problems: Counter = field(default_factory=Counter)
    problem_examples: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    negative_spread_bars: int = 0
    rtypes: Counter = field(default_factory=Counter)
    publishers: Counter = field(default_factory=Counter)
    spikes: list[tuple[float, str, str]] = field(default_factory=list)
    wide_bars: int = 0
    wide_examples: list[tuple[float, str, str]] = field(default_factory=list)


def scan(csv_path: Path, market: str, root: str, examples_before: str = "9999"):
    """Pass 1: per-instrument stats, bar checks, daily volume per outright.
    Counts cover every row; rows or moves with prices are listed as examples
    only before `examples_before` (new markets: nothing from the sealed range)."""
    rep = Report(market)
    daily_vol: dict[str, Counter] = defaultdict(Counter)  # utc date -> key -> vol
    with csv_path.open(newline="", encoding="utf-8") as f:
        r = csv.reader(f)
        rep.columns = next(r)
        ix = {c: i for i, c in enumerate(rep.columns)}
        i_ts, i_id, i_sym = ix["ts_event"], ix["instrument_id"], ix["symbol"]
        i_o, i_h, i_l, i_c, i_v = (ix[k] for k in ("open", "high", "low", "close", "volume"))
        i_rt, i_pub = ix["rtype"], ix["publisher_id"]
        for row in r:
            if len(rep.head) < 10:
                rep.head.append(row)
            rep.rows += 1
            ts = row[i_ts]
            if not rep.first_ts or ts < rep.first_ts:
                rep.first_ts = ts
            if ts > rep.last_ts:
                rep.last_ts = ts
            rep.rtypes[row[i_rt]] += 1
            rep.publishers[row[i_pub]] += 1

            key = (row[i_sym], row[i_id])
            st = rep.insts.get(key)
            if st is None:
                st = InstStats(row[i_sym], classify_symbol(row[i_sym], root))
                st.first = ts
                rep.insts[key] = st
            o, h, l, c = float(row[i_o]), float(row[i_h]), float(row[i_l]), float(row[i_c])
            v = int(row[i_v])
            m = epoch_minute(ts)

            st.rows += 1
            st.volume += v
            st.last = ts
            if m == st.prev_min:
                st.duplicates += 1
            elif m < st.prev_min:
                st.out_of_order += 1

            for p in bar_problems(o, h, l, c, v, st.kind):
                rep.problems[p] += 1
                if len(rep.problem_examples[p]) < 5 and ts < examples_before:
                    rep.problem_examples[p].append(",".join(row))
            if st.kind == "spread" and min(o, h, l, c) < 0:
                rep.negative_spread_bars += 1

            if st.kind == "outright":
                daily_vol[ts[:10]][key] += v
                if c > 0 and (h - l) / c * 100 > RANGE_PCT:
                    rep.wide_bars += 1
                    if ts < examples_before:
                        rep.wide_examples.append(((h - l) / c * 100, ts, st.symbol))
                if 0 < m - st.prev_min <= SPIKE_MAX_GAP_MIN and st.prev_close > 0:
                    move = (c / st.prev_close - 1) * 100
                    if abs(move) > SPIKE_PCT:
                        rep.spikes.append((move if ts < examples_before else 0.0, ts, st.symbol))
            st.prev_min = max(st.prev_min, m)
            st.prev_close = c
    front = {d: vols.most_common(1)[0][0] for d, vols in daily_vol.items()}
    return rep, front


def front_month_gaps(csv_path: Path, front: dict[str, tuple[str, str]]):
    """Pass 2: minutes the daily highest-volume outright was missing
    while the market was scheduled open."""
    mins = array("q")
    with csv_path.open(newline="", encoding="utf-8") as f:
        r = csv.reader(f)
        cols = next(r)
        ix = {c: i for i, c in enumerate(cols)}
        i_ts, i_id, i_sym = ix["ts_event"], ix["instrument_id"], ix["symbol"]
        for row in r:
            ts = row[i_ts]
            if front.get(ts[:10]) == (row[i_sym], row[i_id]):
                mins.append(epoch_minute(ts))
    mins = sorted(set(mins))
    gaps = []  # (missing_open_minutes, start_min, end_min)
    for a, b in zip(mins, mins[1:]):
        if b - a > 1:
            missing = sum(1 for x in range(a + 1, b) if is_scheduled_open(x))
            if missing:
                gaps.append((missing, a + 1, b - 1))
    return len(mins), gaps


def load_conditions(path: Path) -> Counter:
    return Counter(d["condition"] for d in json.loads(path.read_text()))


def bad_condition_days(path: Path) -> list[tuple[str, str]]:
    return [(d["date"], d["condition"]) for d in json.loads(path.read_text())
            if d["condition"] != "available"]


# ---------- reporting ----------

def fmt_ct(m: int) -> str:
    return minute_to_utc(m).astimezone(CHICAGO).strftime("%Y-%m-%d %a %H:%M CT")


def render(rep: Report, n_front_minutes: int, gaps, cond: Counter,
           bad_days, hashes: dict) -> str:
    out = []
    w = out.append
    w(f"===== {rep.market.upper()} =====")
    w("\n-- File integrity --")
    for name, info in hashes.items():
        w(f"{name}: {info}")
    w("\n-- Columns --")
    w(", ".join(rep.columns))
    w("\n-- First 10 rows --")
    for row in rep.head:
        w(",".join(row))
    w(f"\nTotal rows: {rep.rows:,}")
    w(f"First ts:   {rep.first_ts}")
    w(f"Last ts:    {rep.last_ts}")
    w(f"rtype values: {dict(rep.rtypes)}   publisher_id values: {dict(rep.publishers)}")

    by_kind = defaultdict(list)
    for (sym, iid), st in rep.insts.items():
        by_kind[st.kind].append((iid, st))
    sym_counts = Counter(st.symbol for st in rep.insts.values())
    for kind in ("outright", "spread", "other"):
        items = sorted(by_kind.get(kind, []), key=lambda x: x[1].first)
        total = sum(st.rows for _, st in items)
        w(f"\n-- {kind.upper()}: {len(items)} instruments, {total:,} rows --")
        if not items:
            continue
        w(f"{'symbol':<14}{'inst_id':>10}{'rows':>12}{'volume':>14}  first -> last (UTC)")
        for iid, st in items:
            w(f"{st.symbol:<14}{iid:>10}{st.rows:>12,}{st.volume:>14,}  "
              f"{st.first[:16]} -> {st.last[:16]}")
    reused = {s: n for s, n in sym_counts.items() if n > 1}
    w(f"\nSymbols reused by more than one instrument_id: {len(reused)}"
      f" (e.g. {', '.join(list(reused)[:8])})")

    w("\n-- Oddity checks --")
    w(f"Bar problems: {dict(rep.problems) or 'none'}")
    for p, ex in rep.problem_examples.items():
        w(f"  {p} examples:")
        for e in ex:
            w(f"    {e}")
    w(f"Spread bars with negative prices (can be normal): {rep.negative_spread_bars:,}")
    dups = sum(st.duplicates for st in rep.insts.values())
    ooo = sum(st.out_of_order for st in rep.insts.values())
    w(f"Duplicate timestamps within an instrument: {dups:,}")
    w(f"Out-of-order timestamps within an instrument: {ooo:,}")
    w(f"Outright bars with |close-to-close| > {SPIKE_PCT}%: {len(rep.spikes):,}")
    for move, ts, sym in sorted((s for s in rep.spikes if s[0]), key=lambda x: -abs(x[0]))[:10]:
        w(f"    {move:+7.2f}%  {ts[:16]}  {sym}")
    w(f"Outright bars with high-low range > {RANGE_PCT}% of close: {rep.wide_bars:,}")
    for pct, ts, sym in sorted(rep.wide_examples, reverse=True)[:10]:
        w(f"    {pct:6.2f}%  {ts[:16]}  {sym}")

    w(f"\n-- Front-month gaps (daily highest-volume outright; {n_front_minutes:,} minutes with a bar) --")
    w("Counts minutes with no bar while the regular Globex schedule says open.")
    w("Holidays and maintenance halts are not modelled, so they appear here.")
    buckets = Counter()
    for missing, _, _ in gaps:
        buckets["1" if missing == 1 else "2-4" if missing < 5 else "5-29"
                if missing < 30 else "30-119" if missing < 120 else "120+"] += 1
    w(f"Gaps by length (minutes): {dict(sorted(buckets.items()))}")
    tod = Counter()
    for missing, a, b in gaps:
        if 5 <= missing < 120:
            tod[minute_to_utc(a).astimezone(CHICAGO).strftime("%H:%M")] += 1
    w(f"Most common start times (CT) of 5-119 min gaps: {tod.most_common(8)}")
    w("Largest 20 gaps:")
    for missing, a, b in sorted(gaps, reverse=True)[:20]:
        w(f"    {missing:>6} min  {fmt_ct(a)} -> {fmt_ct(b)}")

    w(f"\n-- condition.json --\n{dict(cond)}")
    for d, c in bad_days[:30]:
        w(f"    {d}: {c}")
    if len(bad_days) > 30:
        w(f"    ... {len(bad_days) - 30} more")
    return "\n".join(out)


def inspect_market(market: str) -> str:
    raw_dir, out_dir = RAW / market, INTERIM / market
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((raw_dir / "manifest.json").read_text())
    expected = {f["filename"]: f["hash"].removeprefix("sha256:") for f in manifest["files"]}

    hashes = {}
    zst = next(raw_dir.glob("*.csv.zst"))
    before = {p.name: (p.stat().st_size, sha256(p)) for p in raw_dir.iterdir() if p.is_file()}
    for name, (size, digest) in before.items():
        exp = expected.get(name)
        status = "matches manifest" if exp == digest else (
            "not in manifest" if exp is None else "MISMATCH vs manifest")
        hashes[name] = f"{size:,} bytes, sha256 {digest[:16]}..., {status}"

    csv_path = out_dir / zst.name.removesuffix(".zst")
    decompress(zst, csv_path)
    for name in ("condition.json", "manifest.json", "metadata.json"):
        shutil.copy2(raw_dir / name, out_dir / name)

    after = {p.name: (p.stat().st_size, sha256(p)) for p in raw_dir.iterdir() if p.is_file()}
    hashes["raw files unchanged after run"] = str(after == before)
    hashes["decompressed size"] = f"{csv_path.stat().st_size:,} bytes"

    root = market.upper()
    before = "9999" if market in ("es", "nq") else "2016-01-01"
    rep, front = scan(csv_path, market, root, before)
    n_front, gaps = front_month_gaps(csv_path, front)
    text = render(rep, n_front, gaps, load_conditions(raw_dir / "condition.json"),
                  bad_condition_days(raw_dir / "condition.json"), hashes)
    (out_dir / "inspection_report.txt").write_text(text, encoding="utf-8")
    return text


if __name__ == "__main__":
    for mkt in sys.argv[1:] or ["es", "nq"]:
        print(inspect_market(mkt))
        print()
