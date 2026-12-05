"""PAID Databento download of exactly the owner-approved list (limit round, Task 3).

Owner approval (2026-12-05, written): ZN.FUT and 6E.FUT, stype_in=parent,
ohlcv-1m, GLBX.MDP3, 2010-06-06..2026-11-28, quoted total $53.52; re-quote
first and stop if the new total is above $56.

Safety:
  * Only the requests in APPROVED can be submitted.
  * submit re-quotes first (free) and refuses above CAP_USD.
  * One batch job per market, submitted once, never retried. The intent is
    written to the ledger BEFORE the call: after an unclear failure the module
    refuses to submit that market again until a human has checked the portal.
  * An existing Databento job for the same request also blocks a submit.
  * The API key comes from .env, goes only to *.databento.com as basic auth,
    and is never printed or stored (job answers are filtered to JOB_FIELDS).

Usage:
  python -m research.data_download quote     free
  python -m research.data_download submit    PAID
  python -m research.data_download fetch     free: waits for nothing; downloads
                                             finished jobs into data/raw/<mkt>/
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import shutil
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from research import cost_quotes as cq

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
LEDGER = ROOT / "journal" / "data_purchases.json"
BASE = cq.BASE
CAP_USD = 56.00
_COMMON = {"schema": "ohlcv-1m", "stype_in": "parent", "start": "2010-06-06", "end": "2026-11-28"}
APPROVED = {"zn": {"symbols": "ZN.FUT", **_COMMON},
            "6e": {"symbols": "6E.FUT", **_COMMON}}
# same output form as the ES/NQ download (data/raw/es/metadata.json)
OUTPUT = {"stype_out": "instrument_id", "encoding": "csv", "compression": "zstd", "pretty_px": "true",
          "pretty_ts": "true", "map_symbols": "true", "split_symbols": "false", "split_duration": "none",
          "delivery": "download"}
JOB_FIELDS = ("id", "state", "cost_usd", "billed_size", "record_count", "dataset", "symbols", "schema",
              "stype_in", "start", "end", "ts_received", "ts_process_done", "ts_expiration", "progress")


class Refused(SystemExit):
    pass


def _auth(req: urllib.request.Request, key: str) -> urllib.request.Request:
    host = urllib.parse.urlparse(req.full_url).hostname or ""
    if not (req.full_url.startswith("https://") and host.endswith(".databento.com")):
        raise Refused(f"refusing to send the key to {host!r}")
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{key}:".encode()).decode())
    return req


def _get(endpoint: str, params: dict, key: str, opener):
    if endpoint not in ("batch.list_jobs", "batch.list_files", "batch.get_job_details"):
        raise Refused(f"{endpoint} is not allowed")
    url = BASE + endpoint + "?" + urllib.parse.urlencode(params)
    with opener(_auth(urllib.request.Request(url), key), timeout=120) as r:
        return json.loads(r.read().decode())


def clean(job: dict) -> dict:
    return {k: job[k] for k in JOB_FIELDS if k in job}


def list_jobs(key: str, opener) -> list:
    return [clean(j) for j in _get("batch.list_jobs", {"states": "queued,processing,done,expired"}, key, opener)]


def load_ledger(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def save_ledger(d: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    tmp.replace(path)


def quote(key: str, opener) -> tuple[dict, float]:
    out = {}
    for mkt, p in APPROVED.items():
        c = cq.call("metadata.get_cost", p, key, opener)
        if not isinstance(c, (int, float)):
            raise Refused(f"quote for {mkt} failed: {c}")
        out[mkt] = float(c)
    return out, sum(out.values())


def _same_request(job: dict, p: dict) -> bool:
    sym = job.get("symbols")
    sym = ",".join(sym) if isinstance(sym, list) else sym
    return sym == p["symbols"] and job.get("schema") == p["schema"]


def submit(key: str, opener, ledger_path: Path | None = None, log=print) -> dict:
    path = ledger_path or LEDGER
    led = load_ledger(path)
    todo = [m for m in APPROVED if m not in led]
    for m in APPROVED:
        if m in led and not led[m].get("job_id"):
            raise Refused(f"{m}: an earlier submit has no job id. Check the Databento portal before anything else.")
    if not todo:
        log("nothing to submit: every approved request already has a job")
        return led
    costs, total = quote(key, opener)
    log(f"re-quote: {json.dumps(costs)} total ${total:.4f} (cap ${CAP_USD:.2f})")
    if total > CAP_USD:
        raise Refused(f"re-quote ${total:.2f} is above ${CAP_USD:.2f}: stop and ask the owner")
    jobs = list_jobs(key, opener)
    for m in todo:
        hit = [j for j in jobs if _same_request(j, APPROVED[m])]
        if hit:
            raise Refused(f"{m}: Databento already has a job for this request: {hit}. Not submitting.")
    for m in todo:
        p = APPROVED[m]
        led[m] = {"request": {"dataset": cq.DATASET, **p}, "quoted_usd": costs[m],
                  "submitted_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "job_id": None}
        save_ledger(led, path)
        body = urllib.parse.urlencode({"dataset": cq.DATASET, **p, **OUTPUT}).encode()
        req = _auth(urllib.request.Request(BASE + "batch.submit_job", data=body, method="POST"), key)
        try:
            with opener(req, timeout=120) as r:
                job = clean(json.loads(r.read().decode()))
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:300]
            if 400 <= e.code < 500:                    # rejected: no job was created
                del led[m]
                save_ledger(led, path)
            raise Refused(f"{m}: submit failed, HTTP {e.code}: {msg}")
        led[m].update(job_id=job["id"], job=job)
        save_ledger(led, path)
        log(f"{m}: submitted job {job['id']} state {job.get('state')}")
    return led


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def fetch(key: str, opener, ledger_path: Path | None = None, raw: Path | None = None, log=print) -> bool:
    """Download the files of finished jobs, verify them, write manifest.json,
    record the billed cost. True when every approved market is on disk."""
    path = ledger_path or LEDGER
    led = load_ledger(path)
    jobs = {j["id"]: j for j in list_jobs(key, opener)}
    done = True
    for m in APPROVED:
        jid = led.get(m, {}).get("job_id")
        if not jid:
            log(f"{m}: no job")
            done = False
            continue
        job = jobs.get(jid, {})
        if job.get("state") == "done":             # list_jobs has no cost: ask for the details
            job = {**job, **clean(_get("batch.get_job_details", {"job_id": jid}, key, opener))}
        led[m]["job"] = {**led[m].get("job", {}), **job}
        save_ledger(led, path)
        if job.get("state") != "done":
            log(f"{m}: job {jid} state {job.get('state')} progress {job.get('progress')}")
            done = False
            continue
        files = _get("batch.list_files", {"job_id": jid}, key, opener)
        out = (raw or RAW) / m
        out.mkdir(parents=True, exist_ok=True)
        for f in files:
            name = Path(f["filename"]).name
            dst = out / name
            if not (dst.exists() and sha256(dst) == f["hash"]):
                tmp = out / (name + ".part")
                req = _auth(urllib.request.Request(f["urls"]["https"]), key)
                with opener(req, timeout=600) as r, tmp.open("wb") as fh:
                    shutil.copyfileobj(r, fh, length=1 << 22)
                if sha256(tmp) != f["hash"]:
                    raise Refused(f"{m}: hash mismatch for {name}")
                tmp.replace(dst)
            log(f"{m}: {name} {dst.stat().st_size:,} bytes, hash ok")
        if not any(f["filename"] == "manifest.json" for f in files):
            (out / "manifest.json").write_text(json.dumps({"job_id": jid, "files": files}, indent=4),
                                               encoding="utf-8")
        led[m]["billed_usd"] = led[m]["job"].get("cost_usd")
        led[m]["downloaded"] = True
        save_ledger(led, path)
        log(f"{m}: billed cost_usd {led[m]['billed_usd']}")
    return done


def main(argv=None, opener=urllib.request.urlopen) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=["quote", "submit", "fetch"])
    a = ap.parse_args(argv)
    key = cq.api_key()
    if a.mode == "quote":
        costs, total = quote(key, opener)
        print(json.dumps(costs), f"total ${total:.4f} cap ${CAP_USD:.2f}")
    elif a.mode == "submit":
        submit(key, opener)
    else:
        return 0 if fetch(key, opener) else 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
