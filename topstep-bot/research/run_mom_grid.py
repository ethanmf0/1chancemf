"""Development grid for strategies/mkt_intraday_mom.py: a thin wrapper around
research/run_grid.py (same grid, same engine, same rules).

    python -m research.run_mom_grid
"""
from __future__ import annotations

from research import run_grid


def main(argv=None) -> int:
    return run_grid.main(["--strategy", "mkt_intraday_mom", *(argv or [])])


if __name__ == "__main__":
    raise SystemExit(main())
