"""Refresh journal/strategy_results.xlsx at the end of a research run.

Called by run_grid, the pre-check scripts and validation after their own
outputs are written. Never raises: a failure prints a warning and the run
still succeeds. Kept separate so a missing openpyxl cannot break the
research scripts' imports.
"""
from __future__ import annotations

import sys


def refresh_workbook() -> int:
    try:
        from research import export_results
    except Exception as e:                      # noqa: BLE001 - must not fail the run
        print(f"WARNING: results workbook not refreshed: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    return export_results.export_safely()
