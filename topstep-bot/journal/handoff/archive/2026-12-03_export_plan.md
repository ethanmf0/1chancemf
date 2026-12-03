# Plan: research/export_results.py (auto-refresh journal/strategy_results.xlsx)

Brief: journal/handoff/review.md (2026-12-03). Waiting for approval before any code.

## What I found
- Sources on disk: grids results/grid/orb_tr, results/grid/gap_fade, legacy results/mom_grid (one run each);
  pre-checks results/precheck/eu_open, results/precheck/vm_idx; journal/precheck_runs.csv (22 rows),
  journal/validation_runs.csv (dummy only), journal/strategy_registry.csv (dummy only).
- grid.csv columns differ per strategy (setting columns, gross only on orb_tr/gap_fade, day counters).
  Pre-check summary.csv files have nothing in common (eu_open: rule/market/mean/t...; vm_idx: market/variant/cap/cost/sharpe/total...).
- openpyxl is NOT installed in .venv. LibreOffice is NOT installed.
- The current workbook has cached formula values (it was recalculated in LibreOffice). openpyxl writes formulas with no
  cached value, so a viewer that does not calculate (VS Code Office Viewer) shows those cells empty. See question 1.
- Existing tests that call run_grid.main / precheck main exit at the date guard before any output, so the hook will not
  touch the real workbook from them.

## Files
New
- research/export_results.py: discovery, workbook build, `main(argv)`, `export_safely()` (catches everything, prints a warning).
- journal/strategy_notes.yaml: hand-written text, seeded from build_xlsx_reference.py and the current workbook.
- tests/test_export_results.py.
Changed
- research/run_grid.py, research/precheck_eu_open.py, research/precheck_vm_idx.py, research/validation.py (`run` only, and not with --no-write):
  add `--no-export`, call `export_results.export_safely()` after outputs are written. run_mom_grid passes through to run_grid.
- CLAUDE.md: one line under How to work (text from the brief).
- requirements.txt: openpyxl (+ et_xmlfile); pip install into .venv.
- git rm journal/handoff/build_xlsx_reference.py in the same commit.

## Discovery (no hard-coded run ids)
- Grids: results/grid/<strategy>/<run_id>/grid.csv; results/mom_grid/<run_id>/ maps to strategy id `mkt_intraday_mom`.
  Latest run = max run_id (timestamps sort). Older runs go to Run history.
- Pre-checks: results/precheck/<family>/<run_id>/summary.csv (+ yearly.csv if present). Same latest/older rule.
  Verdict = last row for that family in journal/precheck_runs.csv.
- Validation: all rows of journal/validation_runs.csv, grouped by `family` for the Summary.
- Registry: status "Registered" and hypothesis fallback when a strategy has no notes entry.
- Strategy key = grid folder name / pre-check family / validation `family`. One Summary row per key; a grid strategy that
  later gets validation rows shows the latest validation verdict in the same row.

## Tabs
1. Summary: title, key figures (formulas), strategy table, lessons (from yaml). Per row: id/name, family, hypothesis, source,
   markets, stage, period (text from yaml; blank + "(no notes yet)" when missing), then formulas into the data tab:
   combinations = COUNT, profitable at 1 tick = COUNTIF(net,">0"), at 2 ticks = COUNTIF(net_2tick,">0"),
   best/median/worst = MAX/MEDIAN/MIN(net), best PF = MAX(profit_factor), latest verdict, status, main reason.
   A column a tab lacks gives "n/a".
2. One grid tab per strategy (name from yaml `tab`, else "<id> grid"): every grid.csv column in file order, header from a
   mapping (market -> Market, net -> Net P&L ($), P -> Opening range P (min)...; unknown -> raw name), number format by
   column. Formula columns: Costs = gross - net (only if gross exists, after gross), Net per trade (after net),
   Net / max drawdown (after max_drawdown), Change at 2 ticks = net_2tick - net (after net_2tick), Result (last).
3. One tab per pre-check family: every summary.csv column, same header/format mapping, plus a yearly block below
   (yearly.csv pivoted by year: key columns = those before `year`, value = `net` if present, else the first column after `year`).
   Profitable counts on the Summary need to know which column is "net at 1 tick" and "at 2 ticks"; that differs per family,
   so the yaml entry may give `net_col`, `net2_col` and an optional row filter (vm_idx: total where cost=base / cost=stress;
   eu_open: net_2 / net_4, mean net ticks). Without these the Summary shows "n/a". Formulas use COUNTIFS/MAXIFS/MINIFS
   for filtered rows; MEDIAN with a filter has no plain formula, so that one cell is a Python value (marked in Definitions).
4. Net by year: every grid's yearly.csv, one row per combination; setting = the key columns joined ("variant=A, T=0.5"),
   stop ticks looked up from grid.csv via stop_level. Same formula columns as the reference (total, profitable years,
   best year, total excluding best).
5. Validation exam: all rows; same columns as the reference plus G7/G8/G9 when present (validator 1.1.0 columns), generic
   over what the CSV has.
6. Run history: every run found (strategy/family, run id, path, rows, used on tab yes/no).
7. Idea pipeline and Definitions: from yaml / a fixed definitions list in the exporter.
- Style copied from the reference (Arial 10, navy headers, banding, freeze, filters, formats, conditional colours,
  source line in row 3, no comments).
- Write to a temp file in journal/, then os.replace. PermissionError (Excel lock) -> clear message, exit 2, temp file removed.

## Differences from the current workbook I expect (will list exact ones in result.md)
- Grid tabs gain columns the reference hid (stop_level, trades_2tick, day counters, best5pct on ORB/gap).
- Momentum variant shows "A"/"B" instead of "A: prior close" unless I add an optional value-label map in yaml (I will).
- eu_open and vm_idx tabs lose the hand-made derived columns (eu_open fee/pass-bar inputs, vm_idx base vs stress side by
  side, Topstep columns already in summary.csv stay). Summary best/median/worst for eu_open becomes mean net ticks, not $.
- Hand-written subtitles (row 2) move to yaml `description`; the exporter never writes them otherwise.

## Questions
1. Cached values: without LibreOffice, formula cells are empty in VS Code Office Viewer until the file is opened and saved
   in Excel. Options: (a) formulas only, accept blanks in the viewer; (b) I also compute each formula's value in Python and
   write it into the file as the cached value (more code, values match Excel's); (c) install LibreOffice and recalc headless
   when available. I recommend (b).
2. OK that pre-check Summary metrics come from optional `net_col`/`net2_col` hints in strategy_notes.yaml?

## Tests (tests/test_export_results.py, tmp_path, synthetic CSVs)
As listed in the brief: new grid + new pre-check family discovered; latest run chosen, older on Run history; unknown column
kept with raw name; Summary formula text points at the right ranges and Python recompute matches; "(no notes yet)";
locked target (patch os.replace to raise PermissionError) -> exit non-zero, no temp file left; run_grid / both pre-checks /
validation call the exporter (mocked) and an exporter exception does not fail them; --no-export skips it. Full suite after.

## Then
Run on real results, compare with the current workbook cell by cell for numbers (strategies, combination counts, net,
PF, yearly totals), write journal/handoff/result.md, commit.
