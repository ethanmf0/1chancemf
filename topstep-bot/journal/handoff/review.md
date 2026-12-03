# Brief: research/export_results.py - keep journal/strategy_results.xlsx up to date automatically

From: Build chat, 2026-12-03. Owner (Ethan) wants the results workbook updated after every run, not only when the Build chat rebuilds it.
Usual round: /clear first; plan to journal/handoff/plan.md and wait for approval, build, test, write journal/handoff/result.md, commit.

## Starting point
journal/handoff/build_xlsx_reference.py is the script the Build chat has used to build the current journal/strategy_results.xlsx (open the workbook to see the target look). It is hard-coded: fixed run folders, one hand-written tab per strategy, summary text typed in. Turn it into a maintained, generic exporter in the repo. After this round, delete the reference file (git rm) in the same commit.

## What to build: research/export_results.py
`python -m research.export_results` rebuilds journal/strategy_results.xlsx from the files already on disk. It never runs backtests and never reads market data.
- Sources, discovered automatically (no hard-coded run ids):
  - Development grids: every results/grid/<strategy>/<run_id>/ (grid.csv, yearly.csv) and results/mom_grid/<run_id>/ (legacy location). Use the LATEST run per strategy (by run id); list older runs on a "Run history" tab.
  - Pre-checks: every results/precheck/<family>/<run_id>/ (summary.csv, yearly.csv where present) plus journal/precheck_runs.csv.
  - Validation: journal/validation_runs.csv (all rows, every look).
  - Registry: journal/strategy_registry.csv.
- Tabs:
  - Summary: one row per strategy or pre-check family, computed from the data with formulas where possible (combinations, profitable at 1 tick, profitable at 2 ticks, best/median/worst net, best PF, latest verdict).
  - One tab per grid strategy, generic: show every column grid.csv has, with readable headers from a mapping (unknown columns get their raw name), plus the formula columns the reference uses (net per trade, net / max drawdown, costs = gross - net when gross exists, Result).
  - One tab per pre-check family, generic over its summary.csv columns.
  - Net by year (grids), Validation exam, Run history, Definitions.
- Text that a person writes (hypothesis, source, main reason, lessons, idea pipeline) comes from a new hand-edited file journal/strategy_notes.yaml (one entry per strategy/family id, plus a lessons list and an idea-pipeline list). Seed it from the text in build_xlsx_reference.py and from the current workbook. A strategy with results but no notes entry still appears, with blank text cells and a "(no notes yet)" marker. The exporter never invents text.
- Same style as the reference: Arial 10, navy headers, banded rows, frozen headers, filters, number formats, conditional colours, source line in row 3 of each tab (no cell comments: VS Code's Office Viewer could not read them).
- Writes to a temp file then replaces the workbook. If the workbook is open in Excel (file locked), print a clear message and exit non-zero without crashing anything else.

## Keeping it constantly updated
1. Call the exporter at the end of research/run_grid.py, every research/precheck_*.py, and research/validation.py (after their own outputs are written). A failure in the exporter prints a warning and does NOT fail the run. Add a --no-export flag to each for tests.
2. Add a line to CLAUDE.md under the handoff rules: "After any run that writes results, make sure journal/strategy_results.xlsx was refreshed (python -m research.export_results)."
3. openpyxl: add to requirements.txt and install in .venv (pip install openpyxl). Formulas are written as formulas; Excel calculates them when the file opens (no LibreOffice needed). Say if cached values are needed for any viewer.

## Tests (tests/test_export_results.py, temp folders, synthetic CSVs)
- Discovers a new grid strategy folder and a new pre-check family without code changes; latest run chosen; older run on Run history.
- Unknown grid columns still exported with raw names.
- Summary formulas reference the right ranges (check formula text and, by recomputing in Python, the values).
- Strategy without a notes entry shows "(no notes yet)".
- Locked or unwritable target: clean error, exit code non-zero, no partial file left.
- run_grid / precheck scripts call the exporter, and an exporter exception does not fail the run (mock it).
- All existing tests still pass.

## Then
Run it once on the real results and check the produced workbook matches the current one in content (same strategies, same numbers). List any differences in result.md.
