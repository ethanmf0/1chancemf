"""research/data_download.py against a fake Databento. No network, no money."""
import hashlib
import io
import json
import urllib.error
import urllib.parse
import urllib.request

import pytest

from research import data_download as dd

KEY = "db-SECRETKEY123"
DATA = b"zstd bytes"
HASH = "sha256:" + hashlib.sha256(DATA).hexdigest()


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Fake:
    def __init__(self, cost=26.76, jobs=(), fail=None):
        self.cost, self.jobs, self.fail = cost, list(jobs), fail
        self.posts = []

    def __call__(self, req, timeout=None):
        u = urllib.parse.urlparse(req.full_url)
        end = u.path.rsplit("/", 1)[-1]
        if end == "metadata.get_cost":
            return Resp(json.dumps(self.cost).encode())
        if end == "batch.list_jobs":
            return Resp(json.dumps(self.jobs).encode())
        if end == "batch.get_job_details":
            jid = urllib.parse.parse_qs(u.query)["job_id"][0]
            return Resp(json.dumps(next(j for j in self.jobs if j["id"] == jid)).encode())
        if end == "batch.submit_job":
            if self.fail:
                raise self.fail
            q = dict(urllib.parse.parse_qsl(req.data.decode()))
            self.posts.append(q)
            job = {"id": f"J{len(self.posts)}", "state": "queued", "api_key": KEY,
                   "symbols": q["symbols"], "schema": q["schema"]}
            self.jobs.append({**job, "state": "done", "cost_usd": 25.0})
            return Resp(json.dumps(job).encode())
        if end == "batch.list_files":
            return Resp(json.dumps([{"filename": "x.csv.zst", "size": len(DATA), "hash": HASH,
                                     "urls": {"https": "https://api.databento.com/v0/f/x.csv.zst"}}]).encode())
        return Resp(DATA)


def test_only_the_approved_list_is_submitted_once(tmp_path):
    led, fake = tmp_path / "l.json", Fake()
    dd.submit(KEY, fake, led)
    assert [p["symbols"] for p in fake.posts] == ["ZN.FUT", "6E.FUT"]
    for p in fake.posts:
        assert p["stype_in"] == "parent" and p["schema"] == "ohlcv-1m" and p["dataset"] == "GLBX.MDP3"
        assert (p["start"], p["end"], p["split_duration"]) == ("2010-06-06", "2026-11-28", "none")
    dd.submit(KEY, fake, led)
    assert len(fake.posts) == 2
    assert KEY not in led.read_text()


def test_cap(tmp_path):
    fake = Fake(cost=28.01)
    with pytest.raises(dd.Refused, match="above"):
        dd.submit(KEY, fake, tmp_path / "l.json")
    assert fake.posts == []


def test_existing_databento_job_blocks_submit(tmp_path):
    fake = Fake(jobs=[{"id": "old", "symbols": ["ZN.FUT"], "schema": "ohlcv-1m"}])
    with pytest.raises(dd.Refused, match="already has a job"):
        dd.submit(KEY, fake, tmp_path / "l.json")
    assert fake.posts == []


def test_unclear_failure_is_never_retried_but_a_rejection_may_be(tmp_path):
    led = tmp_path / "l.json"
    with pytest.raises(TimeoutError):
        dd.submit(KEY, Fake(fail=TimeoutError()), led)
    again = Fake()
    with pytest.raises(dd.Refused, match="no job id"):
        dd.submit(KEY, again, led)
    assert again.posts == []
    led2 = tmp_path / "l2.json"
    err = urllib.error.HTTPError("u", 422, "bad", {}, io.BytesIO(b"bad param"))
    with pytest.raises(dd.Refused, match="422"):
        dd.submit(KEY, Fake(fail=err), led2)
    assert json.loads(led2.read_text()) == {}


def test_fetch_verifies_and_records_billed_cost(tmp_path):
    led, fake = tmp_path / "l.json", Fake()
    dd.submit(KEY, fake, led)
    assert dd.fetch(KEY, fake, led, tmp_path / "raw")
    assert (tmp_path / "raw" / "zn" / "x.csv.zst").read_bytes() == DATA
    assert json.loads(led.read_text())["6e"]["billed_usd"] == 25.0
    assert KEY not in led.read_text()


def test_key_only_goes_to_databento():
    for url in ("https://evil.example/x", "http://api.databento.com/x", "https://databento.com.evil.io/x"):
        with pytest.raises(dd.Refused):
            dd._auth(urllib.request.Request(url), KEY)
