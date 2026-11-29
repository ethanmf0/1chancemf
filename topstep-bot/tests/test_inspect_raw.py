import csv

import compression.zstd as zstd

from research.inspect_raw import (
    bar_problems, classify_symbol, decompress, epoch_minute,
    front_month_gaps, is_scheduled_open, scan,
)


def test_classify_symbol():
    assert classify_symbol("ESZ4", "ES") == "outright"
    assert classify_symbol("ESZ24", "ES") == "outright"
    assert classify_symbol("ESZ4-ESH5", "ES") == "spread"
    assert classify_symbol("NQZ4", "ES") == "other"
    assert classify_symbol("ESZ4:BF ESH5-ESM5", "ES") == "other"


def test_epoch_minute():
    assert epoch_minute("1970-01-01T00:00:00.000000000Z") == 0
    assert epoch_minute("1970-01-02T01:05:00.000000000Z") == 1440 + 65


def test_is_scheduled_open():
    m = lambda ts: epoch_minute(ts)
    # Wed 2024-07-10, CDT (UTC-5)
    assert is_scheduled_open(m("2024-07-10T14:30:00Z"))      # 09:30 CT
    assert not is_scheduled_open(m("2024-07-10T21:30:00Z"))  # 16:30 CT halt
    assert is_scheduled_open(m("2024-07-10T22:00:00Z"))      # 17:00 CT reopen
    # Fri 2024-07-12 after close, Sat, Sun before/after open
    assert not is_scheduled_open(m("2024-07-12T21:05:00Z"))
    assert not is_scheduled_open(m("2024-07-13T15:00:00Z"))
    assert not is_scheduled_open(m("2024-07-14T21:59:00Z"))  # Sun 16:59 CT
    assert is_scheduled_open(m("2024-07-14T22:00:00Z"))      # Sun 17:00 CT
    # Winter, CST (UTC-6): 16:30 CT = 22:30 UTC
    assert not is_scheduled_open(m("2024-01-10T22:30:00Z"))
    assert is_scheduled_open(m("2024-01-10T23:00:00Z"))


def test_bar_problems():
    assert bar_problems(10, 11, 9, 10.5, 5, "outright") == []
    assert "high<low" in bar_problems(10, 9, 11, 10, 5, "outright")
    assert "close_outside_range" in bar_problems(10, 11, 9, 12, 5, "outright")
    assert "zero_volume" in bar_problems(10, 11, 9, 10, 0, "outright")
    assert "nonpositive_price" in bar_problems(0, 1, 0, 1, 5, "outright")
    assert bar_problems(-1, 0, -2, -1, 5, "spread") == []


def _write_csv(path, rows):
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts_event", "rtype", "publisher_id", "instrument_id",
                    "open", "high", "low", "close", "volume", "symbol"])
        w.writerows(rows)


def test_scan_and_gaps(tmp_path):
    # Wed 2024-07-10 14:30-14:33 UTC; front ESU4 missing 14:32
    rows = [
        ["2024-07-10T14:30:00.000000000Z", 33, 1, 1, 100, 101, 99, 100, 10, "ESU4"],
        ["2024-07-10T14:30:00.000000000Z", 33, 1, 2, 5, 5, 5, 5, 1, "ESU4-ESZ4"],
        ["2024-07-10T14:31:00.000000000Z", 33, 1, 1, 100, 101, 99, 100, 10, "ESU4"],
        ["2024-07-10T14:31:00.000000000Z", 33, 1, 1, 100, 101, 99, 100, 10, "ESU4"],  # dup
        ["2024-07-10T14:33:00.000000000Z", 33, 1, 1, 100, 99, 101, 103, 0, "ESU4"],   # bad + spike
    ]
    p = tmp_path / "x.csv"
    _write_csv(p, rows)
    rep, front = scan(p, "es", "ES")
    assert rep.rows == 5
    assert rep.insts[("ESU4", "1")].duplicates == 1
    assert rep.insts[("ESU4-ESZ4", "2")].kind == "spread"
    assert rep.problems["high<low"] == 1 and rep.problems["zero_volume"] == 1
    assert len(rep.spikes) == 1
    assert front["2024-07-10"] == ("ESU4", "1")
    n, gaps = front_month_gaps(p, front)
    assert n == 3
    assert gaps == [(1, epoch_minute("2024-07-10T14:32:00Z"),
                     epoch_minute("2024-07-10T14:32:00Z"))]


def test_decompress_roundtrip(tmp_path):
    src = tmp_path / "a.csv.zst"
    src.write_bytes(zstd.compress(b"hello,world\n"))
    dst = tmp_path / "out" / "a.csv"
    decompress(src, dst)
    assert dst.read_bytes() == b"hello,world\n"
    assert src.exists()
