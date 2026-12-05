"""Databento cost QUOTES only (verification round, Task 2). Buys nothing.

Only two endpoints can be called, enforced by an allow-list:
  metadata.get_cost          -> cost in US dollars of a request
  metadata.get_billable_size -> billable size in bytes of a request
Databento's metered-pricing page says "Access to metadata, symbology, and
account management is free." No data endpoint (timeseries.get_range,
batch.submit_job) can be reached from this module.

The API key comes from .env (DATABENTO_API_KEY) only. It is sent as HTTP basic
auth and never printed, logged or written to a file.

Usage:
  python -m research.cost_quotes probe
      ONE get_cost call: ES ohlcv-1m, 2018-06-01..2018-06-02 (one day). Then
      the owner checks the Databento portal usage page shows no charge.
  python -m research.cost_quotes all --owner-confirmed-free
      The full quote table (only after the owner confirms the probe was free).
  python -m research.cost_quotes markets --owner-confirmed-free
      Limit round, Task 2: ZN, 6E, GC, CL as parent, volume-ranked continuous
      v.0 and v.1, full window.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://hist.databento.com/v0/"
ALLOWED = ("metadata.get_cost", "metadata.get_billable_size")
DATASET = "GLBX.MDP3"
STYPES = ("parent", "continuous")
OUT = ROOT / "results" / "cost_quotes"

PROBE = {"symbols": "ES.FUT", "schema": "ohlcv-1m", "start": "2018-06-01", "end": "2018-06-02"}

ROOTS = ("RTY", "YM", "6E", "ZN", "CL", "GC")
# "Latest" = the end of our ES/NQ download (data/raw/*/metadata.json). An omitted
# end is NOT "latest": Databento then quotes only a short window from start.
LATEST = "2026-11-28"
WINDOWS = (("2010-06-06", "2018-12-31"), ("2010-06-06", LATEST))
MARKET_ROOTS = ("ZN", "6E", "GC", "CL")
MBP_SAMPLE = {"symbols": "ES.FUT", "schema": "mbp-1", "start": "2018-06-01", "end": "2018-07-01"}


class NotAllowed(RuntimeError):
    pass


def api_key(env_path: Path | None = None) -> str:
    try:
        from dotenv import dotenv_values
        key = dotenv_values(env_path or ROOT / ".env").get("DATABENTO_API_KEY")
    except ImportError:                                  # pragma: no cover
        key = None
    key = key or os.environ.get("DATABENTO_API_KEY")
    if not key:
        raise SystemExit("DATABENTO_API_KEY missing from .env")
    return key


def build_url(endpoint: str, params: dict) -> str:
    if endpoint not in ALLOWED:
        raise NotAllowed(f"{endpoint} is not a free metadata quote endpoint")
    q = {"dataset": DATASET, "stype_in": "parent", **{k: v for k, v in params.items() if v is not None}}
    if q["stype_in"] not in STYPES:
        raise NotAllowed(f"stype_in {q['stype_in']!r} is not one of {STYPES}")
    return BASE + endpoint + "?" + urllib.parse.urlencode(q)


def call(endpoint: str, params: dict, key: str, opener=urllib.request.urlopen):
    req = urllib.request.Request(build_url(endpoint, params))
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{key}:".encode()).decode())
    for attempt in range(3):
        try:
            with opener(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:              # message without the key or headers
            body = e.read().decode(errors="replace")[:300]
            return {"error": f"HTTP {e.code}: {body}"}
        except (urllib.error.URLError, TimeoutError) as e:
            err = f"network: {getattr(e, 'reason', e)}"
    return {"error": err}


def quote(params: dict, key: str, opener=urllib.request.urlopen, size: bool = True) -> dict:
    row = dict(params)
    row["cost_usd"] = call("metadata.get_cost", params, key, opener)
    if size:
        row["billable_bytes"] = call("metadata.get_billable_size", params, key, opener)
    return row


def full_requests() -> list:
    reqs = [{"symbols": f"{r}.FUT", "schema": "ohlcv-1m", "start": s, "end": e}
            for r in ROOTS for s, e in WINDOWS]
    return reqs + [dict(MBP_SAMPLE)]


def market_requests() -> list:
    start, end = WINDOWS[1]
    reqs = []
    for r in MARKET_ROOTS:
        for sym, stype in ((f"{r}.FUT", "parent"), (f"{r}.v.0", "continuous"), (f"{r}.v.1", "continuous")):
            reqs.append({"symbols": sym, "stype_in": stype, "schema": "ohlcv-1m", "start": start, "end": end})
    return reqs


def save(rows: list, tag: str) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}_{tag}.json"
    p.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return p


def main(argv=None, opener=urllib.request.urlopen) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=["probe", "all", "markets"])
    ap.add_argument("--owner-confirmed-free", action="store_true")
    a = ap.parse_args(argv)
    key = api_key()
    if a.mode == "probe":
        rows = [quote(PROBE, key, opener, size=False)]
    else:
        if not a.owner_confirmed_free:
            raise SystemExit("refused: run 'probe' first and have the owner confirm on the Databento "
                             "portal that it was not charged, then pass --owner-confirmed-free")
        reqs = full_requests() if a.mode == "all" else market_requests()
        rows = [quote(r, key, opener) for r in reqs]
    for r in rows:
        print(json.dumps(r))
    print(f"saved: {save(rows, a.mode)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
