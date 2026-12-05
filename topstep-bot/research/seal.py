"""The development-data seal (config/research.yaml `seal`). One place to check
it, called by every research loader: components/data.py, run_grid and the
precheck_* scripts. The validation exam does not call it.

While `frozen` is false, any date range that touches [seal.start, seal.end]
is refused, an open-ended range (a missing date) is refused, and loaded bars
are checked again so no sealed session can come back.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "research.yaml"


class SealError(SystemExit):
    """Raised for any attempt to use sealed development data."""


def load_seal(path: Path | None = None) -> dict:
    with open(path or CONFIG, encoding="utf-8") as f:
        s = yaml.safe_load(f)["seal"]
    return {"start": pd.Timestamp(s["start"]), "end": pd.Timestamp(s["end"]),
            "frozen": bool(s["frozen"])}


def _msg(s: dict, what: str) -> str:
    return (f"refused: {what} touches the SEALED development range "
            f"{s['start'].date()}..{s['end'].date()} (config/research.yaml seal.frozen is "
            "false). Research may use 2010-06-07..2015-12-31 only; the owner unfreezes the "
            "seal by setting frozen: true.")


def check_range(start, end, path: Path | None = None) -> None:
    s = load_seal(path)
    if start is None or end is None:
        if not s["frozen"]:
            raise SealError("refused: a research range needs an explicit start and end "
                            "while the development seal is in force (config/research.yaml)")
        return
    a, b = sorted((pd.Timestamp(start), pd.Timestamp(end)))   # a reversed range covers the same days
    if not s["frozen"] and a <= s["end"] and b >= s["start"]:
        raise SealError(_msg(s, f"{a.date()}..{b.date()}"))


def check_bars(bars: pd.DataFrame, path: Path | None = None) -> None:
    s = load_seal(path)
    if s["frozen"] or bars is None or bars.empty:
        return
    d = pd.to_datetime(bars["session_date"])
    bad = d[(d >= s["start"]) & (d <= s["end"])]
    if len(bad):
        raise SealError(_msg(s, f"loaded data (session {bad.min().date()})"))


def open_sealed(file: Path, path: Path | None = None) -> pd.DataFrame:
    """Read a file of the SEALED trade partition (results/combos/<menu>/sealed/).
    Raises SealError while the seal is in force: nothing may read, summarise,
    plot or print the sealed partition until the owner sets frozen: true."""
    s = load_seal(path)
    if not s["frozen"]:
        raise SealError(_msg(s, f"the sealed trade partition ({Path(file).name})"))
    return pd.read_parquet(file)


class SealedWriter:
    """Write-only sink for the sealed trade partition. write() checks that
    every row is a sealed session, writes the parquet file and returns
    nothing: no counts, no statistics, no log line."""

    def __init__(self, file: Path, path: Path | None = None):
        self.file = Path(file)
        self._path = path

    def write(self, rows: pd.DataFrame) -> None:
        s = load_seal(self._path)
        d = pd.to_datetime(rows["session_date"]) if len(rows) else pd.Series([], dtype="datetime64[ns]")
        if len(rows) and (d < s["start"]).any():
            raise ValueError("SealedWriter: a row before the seal start would land in the sealed partition")
        self.file.parent.mkdir(parents=True, exist_ok=True)
        rows.to_parquet(self.file, index=False)
        return None


def check_design_rows(rows: pd.DataFrame, path: Path | None = None) -> None:
    """A design-partition frame must hold no session on or after the seal start
    (whatever the frozen flag says: the partitions are fixed by date)."""
    s = load_seal(path)
    if len(rows) and (pd.to_datetime(rows["session_date"]) >= s["start"]).any():
        raise SealError(_msg(s, "a design-partition frame"))


def default_end(dev_end: str, path: Path | None = None) -> str:
    """The latest end a research run may use by default: the day before the
    seal while it is in force, else the development end."""
    s = load_seal(path)
    if s["frozen"] or pd.Timestamp(dev_end) < s["start"]:
        return dev_end
    return str((s["start"] - pd.Timedelta(days=1)).date())
