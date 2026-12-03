# Result: research/export_results.py (auto-refresh journal/strategy_results.xlsx)

Brief: journal/handoff/review.md. Plan: journal/handoff/plan.md (approved 2026-12-03 with: formulas only, no cached
values; pre-check net columns named per family in strategy_notes.yaml).

## What was built
- `python -m research.export_results` rebuilds journal/strategy_results.xlsx from files on disk only (no backtests,
  no market data). Options: `--root`, `--out`. Exit 0 on success, 2 if the target is locked/unwritable (clear
  message, temp file removed, old workbook untouched).
- Discovery: results/grid/<strategy>/<run_id>/, legacy results/mom_grid/<run_id>/ (= mkt_intraday_mom),
  results/precheck/<family>/<run_id>/, journal/precheck_runs.csv, validation_runs.csv, strategy_registry.csv.
  Latest run id per strategy/family is used; every run is listed on Run history.
- Tabs: Summary, one per grid strategy, one per pre-check family (with yearly block), Net by year, Validation exam,
  Run history, Idea pipeline, Definitions. Source line in row 3 of each tab. Formulas only (no cached values).
- journal/strategy_notes.yaml: all hand-written text (seeded from build_xlsx_reference.py), plus optional per-tab
  title/description, header overrides, value labels, and pre-check `net_1tick` / `net_2tick` hints
  (vm_idx: total where cost=base / stress; eu_open: net_2 / net_4). No entry -> "(no notes yet)"; no hint -> "n/a".
- Hooks: research/workbook_hook.py `refresh_workbook()` is called at the end of run_grid (and so run_mom_grid),
  precheck_eu_open, precheck_vm_idx, validation `register` and `run` (not with --no-write). Each has `--no-export`.
  Exporter failures (including missing openpyxl) print a warning; the run still returns 0.
- CLAUDE.md: refresh line added under How to work. requirements.txt: openpyxl 3.1.5, et_xmlfile 2.0.0 (installed).
- journal/handoff/build_xlsx_reference.py removed.

## Tests
tests/test_export_results.py: 17 tests (discovery of a new grid and a new pre-check family, latest vs older run,
unknown column kept, Summary formula ranges checked as text and recomputed in Python, pre-check filters and "n/a",
"(no notes yet)", validation family row, Net by year stop lookup, locked target, export_safely, hooks in run_grid /
both pre-checks / validation with a failing exporter, missing openpyxl). Full suite: 354 passed. The suite does not
touch the real workbook.

## Real run vs the previous workbook (committed in 1ca99d9)
Same numbers:
- Grid tabs: 48 / 40 / 24 rows; every column shared with the old tabs has identical values (0 differences).
- Net by year: 112 rows, same per-row totals.
- Summary for dummy, mkt_intraday_mom, orb_tr, gap_fade: combinations, profitable at 1 / 2 ticks, best / median /
  worst net, best PF all identical.
Differences:
1. The old workbook had no vm_idx at all (no tab, empty Summary row 18). New: "Vol-managed pre-check" tab and Summary
   row (18 base cells, 13 profitable at 1 tick, 8 at 2 ticks, best $8,144, median $671, worst -$1,185, verdict KILL).
   Key figure "combinations and pre-check cells" is therefore 134 (was 116).
2. eu_open Summary best/median/worst are now mean net ticks per session from net_2 (3.98 / 0.33 / -1.12) instead of
   total $ at 1 micro computed with hand-entered tick values (1,994 / 431 / -3,055). Counts unchanged (4, 2, 1).
3. Pre-check tabs are generic over summary.csv: eu_open lost the hand-made columns (tick value, fee $, pass bar,
   total net $, "Q2 against pass bar", verdict column) and the yearly block's "Best year"; vm_idx shows one row per
   (market, variant, cap, cost), 36 rows, instead of base and stress side by side, without "Sharpe gain vs V0",
   "Result", and the cost-drag / average-price block (yearly block shows net only).
4. Grid tabs show every grid.csv column: added stop_level, trades_2tick, day counters, best 5% share on ORB / gap;
   "Change at 2 ticks" now on all three grids (was momentum only).
5. Verdict is the logged one: "INCONCLUSIVE" (was "Inconclusive"), "KILL" (was "Rejected (kill)"). Grid verdicts
   ("Rejected in development") still come from the notes because nothing logs them. Column renamed "Latest verdict".
6. Validation exam: pass rates in percent as in the CSV (were fractions); added Family and Validator columns; Period
   shows the CSV value "validation" (was typed "2019-2022").
7. Net by year "Setting" is generated ("variant=A: prior close, T=0.0", "g_thr=0.002, F=0.5") instead of hand text.
8. New Run history tab; Pre-checks tab renamed "European-open pre-check"; key figure labels reworded.

## Notes
- Summary uses MAXIFS / MINIFS and one array formula MEDIAN(IF(...)) for filtered pre-check and validation rows:
  needs Excel 2019 or 365. Values appear when Excel opens the file.
- A strategy with only a notes entry and no results is not shown (nothing to report).
