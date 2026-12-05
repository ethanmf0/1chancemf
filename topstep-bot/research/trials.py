"""Trial ledger: one row per tested variant (journal/trials.csv), with each
trial's daily net P&L saved to results/trials/<trial_id>.parquet.

A trial is one variant (strategy or rule + parameters + market) at standard
costs (1 tick per side). Cost stresses (2-tick reruns, stress rows), the
matched null, G3/G4/G7 variations and walk-forward points are NOT trials.
Each validation exam run IS a trial (exam_look = True).

Statistics of the daily net series (every session in the period, $0 on
no-trade days):
  sharpe  annualised: mean / std (ddof 1) x sqrt(252); blank if std is 0
  skew    sample skewness (bias-corrected)
  kurt    Pearson kurtosis (normal = 3, bias-corrected), as the deflated
          Sharpe ratio formula needs
"""
from __future__ import annotations

import csv
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as sps

PERIODS_PER_YEAR = 252
FIELDS = ["trial_id", "run_utc", "script", "family", "variant", "params", "market",
          "period_start", "period_end", "n_days", "n_trades", "net", "sharpe", "skew",
          "kurt", "exam_look", "backfill", "daily_file", "code_commit",
          # verification round 2026-12-04 (older rows blank): menu version of a combo,
          # procedure (P1, P1b, ...), walk-forward look (D1, X1, ...), trade partition
          "menu_version", "procedure", "look_id", "partition"]
COUNT_MODES = ("family", "all")


def series_stats(net) -> dict:
    """Sharpe (annualised), skew, Pearson kurtosis of a daily net series."""
    x = np.asarray(net, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    out = {"n_days": n, "sharpe": None, "skew": None, "kurt": None}
    if n < 2:
        return out
    sd = float(x.std(ddof=1))
    if sd > 1e-9 * max(1.0, float(np.abs(x).max())):      # constant up to float noise -> blank
        out["sharpe"] = float(x.mean() / sd * math.sqrt(PERIODS_PER_YEAR))
        if n >= 4:
            out["skew"] = float(sps.skew(x, bias=False))
            out["kurt"] = float(sps.kurtosis(x, fisher=False, bias=False))
    return out


def safe_id(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.=+-]+", "-", text).strip("-")


def _r(x, nd=6):
    return "" if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(x, nd)


@dataclass(frozen=True)
class Ledger:
    csv: Path
    daily_dir: Path

    @classmethod
    def at(cls, root: Path) -> "Ledger":
        return cls(Path(root) / "journal" / "trials.csv", Path(root) / "results" / "trials")

    # ---------------------------------------------------------------- read
    def rows(self) -> list[dict]:
        if not self.csv.exists() or self.csv.stat().st_size == 0:
            return []
        with open(self.csv, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def ids(self) -> set:
        return {r["trial_id"] for r in self.rows()}

    def load_daily(self, row: dict) -> pd.Series | None:
        """The trial's daily net series indexed by session_date, or None."""
        name = row.get("daily_file") or ""
        p = self.daily_dir / name
        if not name or not p.exists():
            return None
        d = pd.read_parquet(p)
        return pd.Series(d["net_pnl"].to_numpy(float),
                         index=pd.to_datetime(d["session_date"]).to_numpy(),
                         name=row["trial_id"])

    # ---------------------------------------------------------------- write
    def save_daily(self, trial_id: str, daily: pd.DataFrame) -> str:
        self.daily_dir.mkdir(parents=True, exist_ok=True)
        name = f"{trial_id}.parquet"
        d = pd.DataFrame({"session_date": pd.to_datetime(daily["session_date"]).to_numpy(),
                          "net_pnl": daily["net_pnl"].to_numpy(float)})
        d.to_parquet(self.daily_dir / name, index=False)
        return name

    def append(self, rows: list[dict]) -> None:
        if not rows:
            return
        self.csv.parent.mkdir(parents=True, exist_ok=True)
        new = not self.csv.exists() or self.csv.stat().st_size == 0
        if not new:
            self.migrate()
        with open(self.csv, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if new:
                w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in FIELDS})

    def migrate(self) -> None:
        """An older ledger whose header is a prefix of FIELDS is rewritten once
        with the new header (old rows get blank new columns). Any other
        mismatch is an error."""
        with open(self.csv, newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        head = rows[0]
        if head == FIELDS:
            return
        if FIELDS[:len(head)] != head:
            raise RuntimeError(f"{self.csv.name}: header does not match the code")
        pad = [""] * (len(FIELDS) - len(head))
        with open(self.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(FIELDS)
            w.writerows(r + pad for r in rows[1:])

    def record(self, *, trial_id: str, script: str, family: str, variant: str,
               params: dict | None, market: str, daily: pd.DataFrame | None,
               n_trades: int | None, net: float | None = None, code_commit: str = "",
               exam_look: bool = False, backfill: str = "",
               period: tuple | None = None, run_utc: str | None = None,
               write: bool = True, **extra) -> dict:
        """Build a row from a daily net frame (session_date, net_pnl), save the
        series, append the row. `daily` None: what is known, stats blank.
        extra: menu_version, procedure, look_id, partition. write=False: build
        the row and save the series only (append the rows in one call)."""
        bad = set(extra) - {"menu_version", "procedure", "look_id", "partition"}
        if bad:
            raise TypeError(f"unknown ledger fields {sorted(bad)}")
        trial_id = safe_id(trial_id)
        row = {"trial_id": trial_id,
               "run_utc": run_utc or datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "script": script, "family": family, "variant": variant,
               "params": json.dumps(params, sort_keys=True, default=str) if params else "",
               "market": market, "n_trades": "" if n_trades is None else int(n_trades),
               "exam_look": bool(exam_look), "backfill": backfill, "code_commit": code_commit,
               **extra}
        if daily is not None and len(daily):
            s = series_stats(daily["net_pnl"])
            dates = pd.to_datetime(daily["session_date"])
            row.update({"period_start": str(dates.min().date()), "period_end": str(dates.max().date()),
                        "n_days": s["n_days"], "sharpe": _r(s["sharpe"]), "skew": _r(s["skew"]),
                        "kurt": _r(s["kurt"]),
                        "net": _r(float(daily["net_pnl"].sum()), 2) if net is None else _r(net, 2),
                        "daily_file": self.save_daily(trial_id, daily)})
        else:
            if period:
                row["period_start"], row["period_end"] = period
            row["net"] = "" if net is None else _r(net, 2)
        if write:
            self.append([row])
        return row


def counted(rows: list[dict], family: str, ancestors=(), mode: str = "family") -> list[dict]:
    """Trials that count for an exam of `family`: its own family plus its
    ancestors (mode family), or every trial in the ledger (mode all)."""
    if mode not in COUNT_MODES:
        raise ValueError(f"count mode must be one of {COUNT_MODES}, got {mode!r}")
    if mode == "all":
        return list(rows)
    fams = {family, *[a for a in ancestors if a]}
    return [r for r in rows if r.get("family") in fams]


def parse_ancestors(text: str | None) -> list:
    return [a.strip() for a in (text or "").split(",") if a.strip()]


def to_float(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None
