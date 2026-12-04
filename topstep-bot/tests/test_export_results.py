"""research/export_results.py: discovery, generic tabs, Summary formulas,
locked target, and the hooks in the research scripts. Synthetic files only."""
from __future__ import annotations

import csv
import re
import statistics
from pathlib import Path

import openpyxl
import pandas as pd
import pytest
from openpyxl.worksheet.formula import ArrayFormula

from research import export_results as ex


# ---------------------------------------------------------------- fixtures
def write_csv(path: Path, rows: list):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


GRID_NEW = [
    {"market": "es", "contract": "MES", "X": "1", "stop_level": "0", "stop_ticks": "8", "trades": "100",
     "net": "-50.5", "gross": "120.0", "profit_factor": "0.9", "max_drawdown": "300.0",
     "net_2tick": "-200.0", "weird_col": "7"},
    {"market": "es", "contract": "MES", "X": "2", "stop_level": "0", "stop_ticks": "8", "trades": "80",
     "net": "40.0", "gross": "150.0", "profit_factor": "1.2", "max_drawdown": "100.0",
     "net_2tick": "5.0", "weird_col": "8"},
    {"market": "nq", "contract": "MNQ", "X": "1", "stop_level": "1", "stop_ticks": "40", "trades": "90",
     "net": "25.0", "gross": "60.0", "profit_factor": "1.05", "max_drawdown": "50.0",
     "net_2tick": "-3.0", "weird_col": "9"},
]


def yearly_for(grid):
    out = []
    for g in grid:
        for y, v in ((2010, 10.0), (2011, -4.0)):
            out.append({"market": g["market"], "X": g["X"], "stop_level": g["stop_level"], "year": str(y),
                        "trades": "5", "net": str(v + float(g["X"]))})
    return out


PRE = [
    {"market": "es", "cost": "base", "total": "100.0", "sharpe": "0.1"},
    {"market": "es", "cost": "stress", "total": "-10.0", "sharpe": "-0.1"},
    {"market": "nq", "cost": "base", "total": "-30.0", "sharpe": "0.0"},
    {"market": "nq", "cost": "stress", "total": "-60.0", "sharpe": "-0.2"},
    {"market": "es", "cost": "base", "total": "70.0", "sharpe": "0.05"},
]

VAL = [
    {"validation_id": "ctl_es_1", "run_utc": "2026-12-02T13:58:42+00:00", "strategy_id": "ctl-1.0.0",
     "family": "ctl", "market": "es", "trades": "100", "net_usd": "-10", "profit_factor": "0.9",
     "p_net": "0.5", "alpha_used": "0.05", "G0": "PASS", "G1": "FAIL", "verdict": "FAIL"},
    {"validation_id": "ctl_nq_1", "run_utc": "2026-12-02T14:00:00+00:00", "strategy_id": "ctl-1.0.0",
     "family": "ctl", "market": "nq", "trades": "100", "net_usd": "30", "profit_factor": "1.1",
     "p_net": "0.01", "alpha_used": "0.025", "G0": "PASS", "G1": "PASS", "verdict": "FAIL"},
]

NOTES = """
strategies:
  - id: newfam
    name: newfam pre-check
    hypothesis: Some written hypothesis.
    net_1tick: {column: total, where: {cost: base}}
    net_2tick: {column: total, where: {cost: stress}}
lessons: [First lesson.]
ideas:
  - {id: A, idea: An idea, source: Paper, status: Parked, stage: Research, notes: Note.}
"""


@pytest.fixture
def root(tmp_path):
    g = tmp_path / "results" / "grid" / "foo"
    write_csv(g / "20260101-000000" / "grid.csv", GRID_NEW[:1])
    write_csv(g / "20260101-000000" / "yearly.csv", yearly_for(GRID_NEW[:1]))
    write_csv(g / "20260102-000000" / "grid.csv", GRID_NEW)
    write_csv(g / "20260102-000000" / "yearly.csv", yearly_for(GRID_NEW))
    p = tmp_path / "results" / "precheck" / "newfam" / "20260103-000000_newfam"
    write_csv(p / "summary.csv", PRE)
    write_csv(p / "yearly.csv", [{"market": "es", "cost": "base", "year": "2010", "net": "5"},
                                 {"market": "es", "cost": "base", "year": "2011", "net": "-2"}])
    write_csv(tmp_path / "journal" / "precheck_runs.csv",
              [{"run_id": "20260103-000000_newfam", "family": "newfam", "verdict": "KILL"}])
    write_csv(tmp_path / "journal" / "validation_runs.csv", VAL)
    (tmp_path / "journal" / "strategy_notes.yaml").write_text(NOTES, encoding="utf-8")
    return tmp_path


def export(root: Path) -> openpyxl.Workbook:
    assert ex.main(["--root", str(root)]) == 0
    return openpyxl.load_workbook(root / "journal" / "strategy_results.xlsx")


def headers(ws, row=ex.HR):
    return [ws.cell(row, c).value for c in range(1, ws.max_column + 1)]


def summary_row(wb, name):
    ws = wb["Summary"]
    for r in range(13, ws.max_row + 1):
        if ws.cell(r, 1).value == name:
            return {headers(ws, 12)[c - 1]: ws.cell(r, c).value for c in range(1, 18)}
    raise AssertionError(f"{name} not on Summary")


# ---------------------------------------------------------------- a tiny evaluator for the Summary formulas
RNG = r"'(?:[^']|'')+'!\$[A-Z]+\$\d+:\$[A-Z]+\$\d+"


def values(wb, ref):
    m = re.fullmatch(r"'((?:[^']|'')+)'!\$([A-Z]+)\$(\d+):\$([A-Z]+)\$(\d+)", ref)
    ws = wb[m.group(1).replace("''", "'")]
    return [ws[f"{m.group(2)}{r}"].value for r in range(int(m.group(3)), int(m.group(5)) + 1)]


def evaluate(wb, f):
    text = f.text if isinstance(f, ArrayFormula) else f
    nums = lambda xs: [x for x in xs if isinstance(x, (int, float))]

    def filt(conds):
        pairs = re.findall(rf",({RNG}),\"([^\"]*)\"", conds)
        ok = None
        for ref, v in pairs:
            col = [str(x) == v for x in values(wb, ref)]
            ok = col if ok is None else [a and b for a, b in zip(ok, col)]
        return ok

    if m := re.fullmatch(rf"=(COUNT|MAX|MEDIAN|MIN)\(({RNG})\)", text):
        xs = nums(values(wb, m.group(2)))
        return {"COUNT": len, "MAX": max, "MEDIAN": statistics.median, "MIN": min}[m.group(1)](xs)
    if m := re.fullmatch(rf"=COUNTIF\(({RNG}),\">0\"\)", text):
        return sum(x > 0 for x in nums(values(wb, m.group(1))))
    if m := re.fullmatch(rf"=COUNTIF\(({RNG}),\"([^\"]*)\"\)", text):
        return sum(str(x) == m.group(2) for x in values(wb, m.group(1)))
    if text.startswith("=COUNTIFS("):
        pairs = re.findall(rf"({RNG}),\"([^\"]*)\"", text)
        assert len(pairs) == text.count('"') // 2, text

        def crit(x, v):
            if v == ">0":
                return isinstance(x, (int, float)) and x > 0
            if v == "<>":
                return x is not None
            return str(x) == v
        cols = [[crit(x, v) for x in values(wb, ref)] for ref, v in pairs]
        return sum(all(t) for t in zip(*cols))
    if m := re.fullmatch(rf"=_xlfn\.(MAXIFS|MINIFS)\(({RNG})((?:,{RNG},\"[^\"]*\")*)\)", text):
        xs = [x for x, o in zip(values(wb, m.group(2)), filt(m.group(3))) if o and isinstance(x, (int, float))]
        return max(xs) if m.group(1) == "MAXIFS" else min(xs)
    if m := re.fullmatch(rf"=MEDIAN\(IF\((.+),({RNG})\)\)", text):
        conds = "".join(f',{a},"{b}"' for a, b in re.findall(rf"\(?({RNG})=\"([^\"]*)\"\)?", m.group(1)))
        xs = [x for x, o in zip(values(wb, m.group(2)), filt(conds)) if o]
        return statistics.median(nums(xs))
    raise AssertionError(f"unhandled formula {text}")


# ---------------------------------------------------------------- tests
def test_discovers_new_grid_and_precheck_and_picks_latest_run(root):
    wb = export(root)
    assert "foo grid" in wb.sheetnames and "newfam pre-check" in wb.sheetnames
    ws = wb["foo grid"]
    assert ws.max_row == ex.HR + len(GRID_NEW)              # the latest run has 3 rows, the old one 1
    assert "20260102-000000" in ws["A3"].value
    hist = wb["Run history"]
    rows = [[hist.cell(r, c).value for c in range(1, 7)] for r in range(ex.HR + 1, hist.max_row + 1)]
    assert ["Development grid", "foo", "20260102-000000"] == rows[0][:3] and rows[0][5] == "Latest (shown)"
    assert ["Development grid", "foo", "20260101-000000"] == rows[1][:3] and rows[1][5] == "Older"
    assert any(r[1] == "newfam" and r[5] == "Latest (shown)" for r in rows)


def test_unknown_grid_column_kept_with_raw_name_and_formula_columns_added(root):
    ws = export(root)["foo grid"]
    h = headers(ws)
    assert "weird_col" in h and "X" in h
    assert ws.cell(ex.HR + 1, h.index("weird_col") + 1).value == 7
    for name in ("Costs: fees and slippage ($)", "Net per trade ($)", "Net / max drawdown",
                 "Change at 2 ticks ($)", "Result"):
        assert name in h
    assert h[-1] == "Result"
    assert h.index("Costs: fees and slippage ($)") == h.index("Gross P&L before costs ($)") + 1
    assert ws.cell(ex.HR + 1, 1).value == "ES"


def test_grid_summary_formulas_point_at_the_right_ranges_and_values(root):
    wb = export(root)
    row = summary_row(wb, "foo")
    ws = wb["foo grid"]
    h = headers(ws)
    net = ex.L(h.index("Net P&L ($)") + 1)
    last = ex.HR + len(GRID_NEW)
    assert row["Combinations or runs"] == f"=COUNT('foo grid'!${net}$5:${net}${last})"
    nets = [float(g["net"]) for g in GRID_NEW]
    expect = {"Combinations or runs": 3, "Profitable at 1 tick": 2, "Profitable at 2 ticks": 1,
              "Best net ($)": max(nets), "Median net ($)": statistics.median(nets), "Worst net ($)": min(nets),
              "Best profit factor": 1.2}
    for k, v in expect.items():
        assert evaluate(wb, row[k]) == pytest.approx(v), k


def test_precheck_summary_uses_notes_columns_and_filters(root):
    wb = export(root)
    row = summary_row(wb, "newfam pre-check")
    assert "COUNTIFS" in row["Profitable at 1 tick"] and '"base"' in row["Profitable at 1 tick"]
    # base rows: 100, -30, 70; stress rows: -10, -60
    expect = {"Combinations or runs": 3, "Profitable at 1 tick": 2, "Profitable at 2 ticks": 0,
              "Best net ($)": 100.0, "Median net ($)": 70.0, "Worst net ($)": -30.0}
    for k, v in expect.items():
        assert evaluate(wb, row[k]) == pytest.approx(v), k
    assert row["Best profit factor"] == "n/a"
    assert row["Latest verdict"] == "KILL"
    ws = wb["newfam pre-check"]
    assert any(ws.cell(r, 1).value and "by year" in str(ws.cell(r, 1).value) for r in range(1, ws.max_row + 1))


def test_precheck_without_notes_hints_shows_na(root):
    (root / "journal" / "strategy_notes.yaml").write_text("strategies: []\n", encoding="utf-8")
    row = summary_row(export(root), "newfam")
    for k in ("Profitable at 1 tick", "Profitable at 2 ticks", "Best net ($)", "Median net ($)", "Worst net ($)"):
        assert row[k] == "n/a"
    assert row["Combinations or runs"].startswith("=COUNTA(")


def test_strategy_without_notes_shows_marker_and_no_invented_text(root):
    wb = export(root)
    row = summary_row(wb, "foo")
    assert row["Hypothesis"] == ex.NO_NOTES
    for k in ("Family", "Source", "Stage reached", "Period tested", "Status", "Main reason"):
        assert row[k] is None, k
    assert wb["foo grid"]["A2"].value == ex.NO_NOTES
    noted = summary_row(wb, "newfam pre-check")
    assert noted["Hypothesis"] == "Some written hypothesis."


def test_validation_family_row_and_tab(root):
    wb = export(root)
    row = summary_row(wb, "ctl")
    assert evaluate(wb, row["Combinations or runs"]) == 2
    assert evaluate(wb, row["Profitable at 1 tick"]) == 1
    assert evaluate(wb, row["Best net ($)"]) == 30
    assert evaluate(wb, row["Median net ($)"]) == 10
    assert evaluate(wb, row["Best profit factor"]) == pytest.approx(1.1)
    assert row["Latest verdict"] == "FAIL"
    h = headers(wb["Validation exam"])
    assert "G0" in h and "G1" in h and "Beats null?" in h


def test_net_by_year_rows_and_stop_lookup(root):
    ws = export(root)["Net by year"]
    h = headers(ws)
    assert h[:4] == ["Strategy", "Market", "Setting", "Stop (ticks)"] and "2010" in h and "2011" in h
    rows = [[ws.cell(r, c).value for c in range(1, 7)] for r in range(ex.HR + 1, ws.max_row + 1)]
    assert len(rows) == 3
    assert rows[2][:4] == ["foo", "NQ", "X=1", 40]
    assert rows[0][4:6] == [11.0, -3.0]


def test_lessons_and_ideas_from_notes(root):
    wb = export(root)
    s = wb["Summary"]
    assert any(s.cell(r, 1).value == "1. First lesson." for r in range(1, s.max_row + 1))
    assert wb["Idea pipeline"].cell(ex.HR + 1, 2).value == "An idea"


def test_locked_target_clean_error_no_partial_file(root, monkeypatch, capsys):
    out = root / "journal" / "strategy_results.xlsx"
    out.write_bytes(b"original")

    def locked(*a, **k):
        raise PermissionError("locked")
    monkeypatch.setattr(ex.os, "replace", locked)
    assert ex.main(["--root", str(root)]) == 2
    assert "locked" in capsys.readouterr().err
    assert out.read_bytes() == b"original"
    assert [p.name for p in (root / "journal").iterdir() if p.suffix == ".xlsx"] == ["strategy_results.xlsx"]


def test_export_safely_never_raises(monkeypatch, capsys):
    def boom(argv):
        raise RuntimeError("bad")
    monkeypatch.setattr(ex, "main", boom)
    assert ex.export_safely() == 1
    assert "WARNING" in capsys.readouterr().err


# ---------------------------------------------------------------- hooks in the research scripts
@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_main(argv):
        seen.append(argv)
        raise RuntimeError("exporter broke")       # must not fail the run
    monkeypatch.setattr(ex, "main", fake_main)
    return seen


def _fake_grid(monkeypatch, tmp_path):
    from research import run_grid as g

    class Fake:
        name = "fake"

        @staticmethod
        def param_grid():
            return {"x": [1]}
    monkeypatch.setattr(g, "strategy_class", lambda name: Fake)
    monkeypatch.setattr(g, "run_market", lambda *a, **k: ([{"market": a[1], "net": 1.0}],
                                                          [{"market": a[1], "year": 2010, "net": 1.0}], {}))
    monkeypatch.setattr(g, "fill_day_counters", lambda df: df)
    monkeypatch.setattr(g, "summary_text", lambda *a, **k: "summary")
    monkeypatch.setattr(g.bt, "ROOT", tmp_path)
    return g


def test_run_grid_calls_exporter_and_survives_its_failure(monkeypatch, tmp_path, calls):
    g = _fake_grid(monkeypatch, tmp_path)
    assert g.main(["--strategy", "fake"]) == 0
    assert len(calls) == 1
    assert g.main(["--strategy", "fake", "--no-export"]) == 0
    assert len(calls) == 1


@pytest.mark.parametrize("modname", ["precheck_eu_open", "precheck_vm_idx"])
def test_prechecks_call_exporter_and_survive_its_failure(monkeypatch, tmp_path, calls, modname):
    import importlib
    mod = importlib.import_module(f"research.{modname}")
    monkeypatch.setattr(mod, "run", lambda s, e: {"report": "r", "out": tmp_path})
    assert mod.main([]) == 0
    assert len(calls) == 1
    assert mod.main(["--no-export"]) == 0
    assert len(calls) == 1


def test_validation_run_calls_exporter_after_writing(monkeypatch, tmp_path):
    from research import validation as v
    order = []
    monkeypatch.setattr(v, "load_vconfig", lambda: {})
    monkeypatch.setattr(v, "lookup", lambda i: {"strategy_id": i})
    monkeypatch.setattr(v, "validate", lambda *a, **k: {"runtime_s": 1.0})
    monkeypatch.setattr(v, "gate_table", lambda R: "gates")
    monkeypatch.setattr(v, "write_outputs", lambda R, cfg: order.append("write") or tmp_path / "r.md")
    monkeypatch.setattr(ex, "main", lambda argv: order.append("export") or 0)
    assert v.main(["run", "--id", "x", "--market", "es"]) == 0
    assert order == ["write", "export"]
    assert v.main(["run", "--id", "x", "--market", "es", "--no-export"]) == 0
    assert v.main(["run", "--id", "x", "--market", "es", "--no-write"]) == 0
    assert order == ["write", "export", "write"]


def test_validation_survives_exporter_failure(monkeypatch, tmp_path, calls):
    from research import validation as v
    monkeypatch.setattr(v, "load_vconfig", lambda: {})
    monkeypatch.setattr(v, "lookup", lambda i: {})
    monkeypatch.setattr(v, "validate", lambda *a, **k: {"runtime_s": 1.0})
    monkeypatch.setattr(v, "gate_table", lambda R: "gates")
    monkeypatch.setattr(v, "write_outputs", lambda R, cfg: tmp_path / "r.md")
    assert v.main(["run", "--id", "x", "--market", "es"]) == 0
    assert len(calls) == 1


def test_hook_survives_missing_exporter_module(monkeypatch, capsys):
    import builtins
    from research import workbook_hook
    real = builtins.__import__

    def no_openpyxl(name, *a, **k):
        if name == "research" and a and a[2] and "export_results" in a[2]:
            raise ImportError("No module named 'openpyxl'")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_openpyxl)
    assert workbook_hook.refresh_workbook() == 1
    assert "WARNING" in capsys.readouterr().err


def test_grid_pbo_block_summary_column_and_round2_validation_columns(root):
    write_csv(root / "results" / "grid" / "foo" / "20260102-000000" / "pbo.csv",
              [{"market": "es", "n_combos": "2", "n_days": "500", "blocks": "16", "pbo": "0.30",
                "slope": "-0.5", "intercept": "0.0", "logit_median": "-0.2", "note": ""},
               {"market": "nq", "n_combos": "1", "n_days": "500", "blocks": "16", "pbo": "",
                "slope": "", "intercept": "", "logit_median": "", "note": "PBO needs N >= 2"}])
    rows = [{**r, "G10": "FAIL", "G11": "N/A", "G12": "PASS", "G13": "FAIL", "dsr_prob": "0.4",
             "trials_raw": "7", "pbo": ""} for r in VAL]
    write_csv(root / "journal" / "validation_runs.csv", rows)
    wb = export(root)
    ws = wb["foo grid"]
    col_a = [ws.cell(r, 1).value for r in range(1, ws.max_row + 1)]
    assert any(isinstance(x, str) and x.startswith("Probability of backtest overfitting") for x in col_a)
    row = summary_row(wb, "foo")
    s = wb["Summary"]
    assert s.cell(12, 18).value == "Dev PBO (worst market)"
    r = next(i for i in range(13, s.max_row + 1) if s.cell(i, 1).value == "foo")
    f = s.cell(r, 18).value
    assert f.startswith("=MAX('foo grid'!$") and evaluate(wb, f) == pytest.approx(0.30)
    assert summary_row(wb, "ctl")["Combinations or runs"].startswith("=COUNTIF(")
    assert s.cell(next(i for i in range(13, s.max_row + 1) if s.cell(i, 1).value == "ctl"), 18).value == "n/a"
    h = headers(wb["Validation exam"])
    for name in ("G10", "G11", "G12", "G13", "Deflated Sharpe prob. (G10)", "Trials counted (raw)",
                 "PBO, dev grid (G11)"):
        assert name in h
    assert row["Hypothesis"] == ex.NO_NOTES


def test_stage1_tab_from_the_latest_tests_csv(root):
    for run, e in (("20260101-000000_stage1", 1.0), ("20260102-000000_stage1", 2.5)):
        d = root / "results" / "stage1" / run
        write_csv(d / "tests.csv", [{"market": "es", "setup": "S7@v1", "horizon": "h30", "n": "1000",
                                     "E": str(e), "t": "5.1", "pass": "True", "null_share": "0.01"}])
        write_csv(d / "yearly.csv", [{"market": "es", "setup": "S7@v1", "horizon": "h30",
                                      "year": str(y), "E": "1.0", "n": "200"} for y in (2011, 2012)])
    wb = export(root)
    ws = wb["Stage 1 setups"]
    h = headers(ws)
    assert "E" in h and "null_share" in h and "t-statistic" in h
    assert ws.cell(ex.HR + 1, h.index("E") + 1).value == 2.5            # latest run
    assert "20260102-000000_stage1" in ws["A3"].value
    hist = wb["Run history"]
    kinds = [hist.cell(r, 1).value for r in range(ex.HR + 1, hist.max_row + 1)]
    assert kinds.count("Stage 1 scan") == 2


def test_definitions_show_latest_breakeven_headline(root):
    import json
    for run, text in (("20260101-000000_breakeven", "old"), ("20260102-000000_breakeven", "new")):
        d = root / "results" / "breakeven" / run
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"run_id": run, "headline": {"MES": f"{text} 1.23"}}),
                                     encoding="utf-8")
    ws = export(root)["Definitions"]
    vals = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
    assert "Break-even edge, MES (synthetic)" in vals
    assert any(v.startswith("New 1.23") for v in vals)
    assert not any(v.startswith("Old 1.23") for v in vals)
