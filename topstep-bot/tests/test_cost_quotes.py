import io
import json
import urllib.parse

import pytest

from research import cost_quotes as cq

KEY = "db-SECRETKEY123"


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_opener(seen):
    def op(req, timeout=None):
        seen.append(req)
        ep = urllib.parse.urlparse(req.full_url).path.rsplit("/", 1)[-1]
        return FakeResp(json.dumps(1.5 if ep == "metadata.get_cost" else 1000).encode())
    return op


@pytest.mark.parametrize("ep", ["timeseries.get_range", "batch.submit_job", "metadata.list_datasets"])
def test_only_quote_endpoints(ep):
    with pytest.raises(cq.NotAllowed):
        cq.build_url(ep, cq.PROBE)


def test_url_and_auth_without_key_in_url():
    seen = []
    row = cq.quote(cq.PROBE, KEY, fake_opener(seen))
    assert row["cost_usd"] == 1.5 and row["billable_bytes"] == 1000
    for r in seen:
        assert KEY not in r.full_url
        q = urllib.parse.parse_qs(urllib.parse.urlparse(r.full_url).query)
        assert q["dataset"] == ["GLBX.MDP3"] and q["stype_in"] == ["parent"]
        assert r.full_url.startswith(cq.BASE + "metadata.")


def test_probe_is_one_call_and_key_never_printed(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cq, "api_key", lambda: KEY)
    monkeypatch.setattr(cq, "OUT", tmp_path)
    seen = []
    assert cq.main(["probe"], opener=fake_opener(seen)) == 0
    assert len(seen) == 1 and "metadata.get_cost" in seen[0].full_url
    out = capsys.readouterr().out
    assert KEY not in out
    assert all(KEY not in p.read_text() for p in tmp_path.iterdir())


def test_all_needs_owner_confirmation(monkeypatch):
    monkeypatch.setattr(cq, "api_key", lambda: KEY)
    seen = []
    with pytest.raises(SystemExit):
        cq.main(["all"], opener=fake_opener(seen))
    assert seen == []


def test_full_request_list():
    reqs = cq.full_requests()
    assert len(reqs) == 13
    assert {r["symbols"] for r in reqs[:-1]} == {f"{x}.FUT" for x in cq.ROOTS}
    assert reqs[-1]["schema"] == "mbp-1"
    assert all(r["end"] in ("2018-12-31", cq.LATEST) for r in reqs[:-1])   # never an open end


def test_stype_in_allow_list():
    url = cq.build_url("metadata.get_cost", {**cq.PROBE, "symbols": "ZN.v.0", "stype_in": "continuous"})
    assert urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["stype_in"] == ["continuous"]
    with pytest.raises(cq.NotAllowed):
        cq.build_url("metadata.get_cost", {**cq.PROBE, "stype_in": "raw_symbol"})


def test_market_request_list():
    reqs = cq.market_requests()
    assert [r["symbols"] for r in reqs[:3]] == ["ZN.FUT", "ZN.v.0", "ZN.v.1"] and len(reqs) == 12
    assert [r["stype_in"] for r in reqs[:3]] == ["parent", "continuous", "continuous"]
    assert all((r["start"], r["end"]) == ("2010-06-06", cq.LATEST) for r in reqs)


def test_markets_needs_owner_confirmation(monkeypatch):
    monkeypatch.setattr(cq, "api_key", lambda: KEY)
    seen = []
    with pytest.raises(SystemExit):
        cq.main(["markets"], opener=fake_opener(seen))
    assert seen == []
