"""Rebuild journal/strategy_results.xlsx from the result files already on disk.

Never runs a backtest and never reads market data. Sources are found
automatically:
  - development grids: results/grid/<strategy>/<run_id>/grid.csv + yearly.csv
    and the legacy results/mom_grid/<run_id>/ (strategy mkt_intraday_mom);
  - pre-checks: results/precheck/<family>/<run_id>/summary.csv (+ yearly.csv)
    and journal/precheck_runs.csv (verdicts);
  - validation: journal/validation_runs.csv (every row, every look);
  - registry: journal/strategy_registry.csv.
The latest run (largest run id) per strategy / family is shown; older runs are
listed on the Run history tab. Text a person writes (hypotheses, sources,
reasons, lessons, idea pipeline, tab descriptions) comes only from
journal/strategy_notes.yaml; the exporter never invents text.

Formulas are written as formulas with no cached values: Excel calculates them
when the file opens.

    python -m research.export_results
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.formula import ArrayFormula

ROOT = Path(__file__).resolve().parents[1]
NO_NOTES = "(no notes yet)"
HR = 4                       # header row of every data tab
LEGACY_GRIDS = {"mom_grid": "mkt_intraday_mom"}

# ---------------------------------------------------------------- style
FONT, NAVY, BAND, GRID = "Arial", "1F3864", "F2F4F7", "D0D5DD"
f_base = Font(name=FONT, size=10)
f_bold = Font(name=FONT, size=10, bold=True)
f_title = Font(name=FONT, size=14, bold=True, color=NAVY)
f_sub = Font(name=FONT, size=10, italic=True, color="595959")
f_src = Font(name=FONT, size=8, italic=True, color="7F7F7F")
f_sect = Font(name=FONT, size=11, bold=True, color=NAVY)
f_head = Font(name=FONT, size=10, bold=True, color="FFFFFF")
fill_head = PatternFill("solid", fgColor=NAVY)
fill_band = PatternFill("solid", fgColor=BAND)
thin = Side(style="thin", color=GRID)
box = Border(left=thin, right=thin, top=thin, bottom=thin)
fill_good = PatternFill("solid", fgColor="E2EFDA")
fill_bad = PatternFill("solid", fgColor="FCE4E4")
fill_warn = PatternFill("solid", fgColor="FFF2CC")
f_good = Font(name=FONT, size=10, color="375623")
f_bad = Font(name=FONT, size=10, color="9C0006")
f_warn = Font(name=FONT, size=10, color="7F6000")

MONEY = '$#,##0;[Red]($#,##0);"-"'
MONEY2 = '$#,##0.00;[Red]($#,##0.00);"-"'
R3 = '0.000;[Red](0.000);"-"'
TICKS = '0.00;[Red](0.00);"-"'
PF = "0.00"
PCT = "0.0%"
INT = "#,##0"
RATIO = '0.00;[Red](0.00);"-"'

# Readable headers and number formats for known CSV columns. Unknown columns
# keep their raw name and get a format guessed from their values. A family's
# entry in strategy_notes.yaml can override a header (`headers:`).
COLS = {
    # grids
    "market": ("Market", None), "contract": ("Contract", None),
    "variant": ("Signal variant", None), "T": ("Size filter T (x daily std)", "0.0"),
    "P": ("Opening range P (min)", INT), "g_thr": ("Gap threshold", PCT),
    "F": ("Target F (share of gap)", "0.0"), "stop_level": ("Stop level", INT),
    "stop_ticks": ("Stop (ticks)", INT), "trades": ("Trades", INT),
    "net": ("Net P&L ($)", MONEY), "gross": ("Gross P&L before costs ($)", MONEY),
    "expectancy_r": ("Expectancy (R)", R3), "profit_factor": ("Profit factor", PF),
    "max_drawdown": ("Max drawdown ($)", MONEY),
    "best_day_share": ("Best day share of profit", PCT),
    "best5pct_trades_share": ("Best 5% of trades share of profit", PCT),
    "net_2tick": ("Net at 2-tick slippage ($)", MONEY),
    "trades_2tick": ("Trades at 2-tick slippage", INT),
    "long_trades": ("Long trades", INT), "long_net": ("Long net ($)", MONEY),
    "short_trades": ("Short trades", INT), "short_net": ("Short net ($)", MONEY),
    "net_2010_2013": ("Net 2010-2013 ($)", MONEY), "net_2014_2018": ("Net 2014-2018 ($)", MONEY),
    "days_early_close": ("Days skipped: early close", INT),
    "days_signal": ("Days with a signal", INT), "days_no_break": ("Days with no break", INT),
    "days_already_filled": ("Days gap already filled by 08:39", INT),
    "days_below_threshold": ("Days gap below threshold", INT),
    "days_no_open_bar": ("Days with no open bar", INT),
    "days_no_prior_close": ("Days with no prior close", INT),
    # pre-checks
    "rule": ("Rule", None), "n": ("Sessions", INT), "mean": ("Mean", "0.00"),
    "median": ("Median", "0.00"), "sd": ("SD", "0.00"), "t": ("t-statistic", "0.00"),
    "hit": ("Hit rate", PCT), "positive_years": ("Positive years (gross)", INT),
    "fee_ticks": ("Fee (ticks)", "0.00"), "usd_per_micro": ("Mean gross ($ per micro)", MONEY2),
    "net_2": ("Mean net, 1 tick per side (ticks)", TICKS),
    "net_4": ("Mean net, 2 ticks per side (ticks)", TICKS),
    "cap": ("Size cap (micros)", INT), "cost": ("Cost level", None), "k": ("k", "0.0000"),
    "sample_start": ("Sample start", None), "held": ("Sessions held", INT),
    "sharpe": ("Sharpe", R3), "mean_gross": ("Mean gross", "0.00"),
    "total": ("Total net ($)", MONEY), "year_rule": ("Year rule met", None),
    "net_wo_best": ("Net without best year ($)", MONEY), "best_year": ("Best year ($)", MONEY),
    "pos_years_net": ("Net of positive years ($)", MONEY),
    "roll_exp_net": ("Topstep rolling: net per attempt ($)", MONEY),
    "roll_pass_pct": ("Topstep rolling: pass rate (%)", "0.0"),
    "roll_starts": ("Topstep rolling: starts", INT),
    "boot_exp_net": ("Topstep bootstrap: net per attempt ($)", MONEY),
    "boot_pass_pct": ("Topstep bootstrap: pass rate (%)", "0.0"),
}

# Validation exam tab: chosen columns in this order (skipped when the CSV
# lacks one); gate columns G0, G1, ... are inserted where "GATES" stands.
VAL_COLS = [
    ("validation_id", "Run ID", None), ("run_utc", "Run time (UTC)", None),
    ("strategy_id", "Strategy", None), ("family", "Family", None), ("market", "Market", None),
    ("period", "Period", None), ("contracts", "Contracts", INT),
    ("family_runs", "Family look no.", INT), ("alpha_used", "Alpha used", "0.0000"),
    ("trades", "Trades", INT), ("net_usd", "Net P&L ($)", MONEY), ("=npt", "Net per trade ($)", MONEY2),
    ("expectancy_r", "Expectancy (R)", R3), ("profit_factor", "Profit factor", PF),
    ("p_net", "p-value vs random null", "0.0000"), ("=beats", "Beats null?", None),
    ("GATES", None, None), ("verdict", "Verdict", None),
    ("ts_exp_net", "Topstep expected net per attempt ($)", MONEY2),
    ("ts_pass_pct", "Topstep Combine pass rate (%)", "0.0"),
    ("null_ts_exp_net_p95", "Null 95th pct: net per attempt ($)", MONEY2),
    ("null_ts_pass_p95", "Null 95th pct: pass rate (%)", "0.0"),
    # validator 1.2.0
    ("dsr_prob", "Deflated Sharpe prob. (G10)", "0.000"),
    ("trials_raw", "Trials counted (raw)", INT), ("trials_eff", "Trials counted (effective)", INT),
    ("dsr_prob_all", "Deflated Sharpe prob., all trials", "0.000"),
    ("pbo", "PBO, dev grid (G11)", "0.000"), ("shuffle_mode", "Shuffle mode (G12)", None),
    ("shuffle_net_p95", "Shuffled net p95 ($)", None),
    ("noise_net_median", "Noise: median net ($) (G13)", MONEY2),
    ("validator_version", "Validator", None), ("code_commit", "Code commit", None),
    ("report", "Report file", None),
]

DEFINITIONS = [
    ("Net P&L ($)", "Profit after TopstepX fees and slippage, summed over all trades.", "Backtester"),
    ("Gross P&L before costs ($)", "Profit before fees and slippage. If this is negative, the idea has no edge at all.", "Backtester"),
    ("Costs: fees and slippage ($)", "Gross minus net: what fees and slippage took.", "Formula"),
    ("Net per trade ($)", "Net P&L divided by trades. Compare with the round-trip cost of about $3.72 (MES) or $2.22 (MNQ).", "Formula"),
    ("Expectancy (R)", "Average profit per trade in units of the risk taken (the stop distance). 0.10 means 10% of the risk is made per trade on average.", "Backtester"),
    ("Profit factor", "Gross profits divided by gross losses. Below 1.00 loses money; a real edge is usually well above 1.10.", "Backtester"),
    ("Max drawdown ($)", "Largest fall from a peak in the running P&L.", "Backtester"),
    ("Net / max drawdown", "Net P&L divided by max drawdown. Higher means more profit for the pain endured.", "Formula"),
    ("Net at 2-tick slippage ($)", "The same combination rerun with 2 ticks of slippage per side, a harsher cost test (gate G3 in the exam).", "Backtester"),
    ("Change at 2 ticks ($)", "Net at 2-tick slippage minus net at 1 tick: the cost of the extra tick per side.", "Formula"),
    ("Best day share of profit", "Share of total profit made on the single best day. Near 100% means one lucky day.", "Backtester"),
    ("Best 5% of trades share of profit", "Share of total profit from the best 5% of trades. Above 100% means the rest lost money.", "Backtester"),
    ("Result", "Loss, profit at 1 tick only, or profit at both 1 and 2 ticks.", "Formula"),
    ("Stop level / Stop (ticks)", "Stop level is the index into the strategy's stop list; Stop (ticks) is the distance. One tick is 0.25 points: $1.25 on MES, $0.50 on MNQ.", "Strategy spec"),
    ("Profitable at 1 tick / 2 ticks (Summary)", "Grids: combinations with net above zero at 1 and 2 ticks of slippage per side. Pre-checks: rows above zero in the net columns named for that family in journal/strategy_notes.yaml; n/a when none are named.", "Formula"),
    ("p-value vs random null", "Share of matched random strategies that did as well or better. Must be below the alpha used.", "Validation exam"),
    ("Alpha used", "0.05 divided by the number of exam looks for that strategy family (Bonferroni).", "Validation exam"),
    ("Topstep expected net per attempt ($)", "Average payout minus fees per Combine attempt in the Topstep simulator.", "Topstep simulator"),
    ("Null 95th pct", "What the best 5% of random strategies achieve. A real strategy must beat it (gate G5).", "Validation exam"),
    ("Profitable years", "Number of calendar years with net above zero.", "Formula"),
    ("Total excluding best year ($)", "Total net minus the best year. If this turns negative, one year carried the result.", "Formula"),
    ("Pass rates (%)", "Topstep pass rates are shown in percent, as in the source CSVs.", "Topstep simulator"),
]


# ---------------------------------------------------------------- discovery
@dataclass
class Run:
    kind: str           # "grid" or "precheck"
    key: str            # strategy id (grid) or family (pre-check)
    run_id: str
    path: Path


@dataclass
class Sources:
    grids: dict = field(default_factory=dict)       # key -> [Run] oldest first
    prechecks: dict = field(default_factory=dict)
    precheck_runs: list = field(default_factory=list)
    validation: list = field(default_factory=list)
    registry: list = field(default_factory=list)
    stage1: list = field(default_factory=list)      # [Run] oldest first (results/stage1)
    stage1_new: dict = field(default_factory=dict)  # family -> [Run], markets added later


def read_csv(path: Path) -> list:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def discover(root: Path) -> Sources:
    s = Sources()
    res = root / "results"
    for d in sorted((res / "grid").glob("*/*/grid.csv")):
        run = d.parent
        s.grids.setdefault(run.parent.name, []).append(Run("grid", run.parent.name, run.name, run))
    for legacy, key in LEGACY_GRIDS.items():
        for d in sorted((res / legacy).glob("*/grid.csv")):
            s.grids.setdefault(key, []).append(Run("grid", key, d.parent.name, d.parent))
    for d in sorted((res / "precheck").glob("*/*/summary.csv")):
        run = d.parent
        s.prechecks.setdefault(run.parent.name, []).append(Run("precheck", run.parent.name, run.name, run))
    s.stage1, s.stage1_new = [], {}
    for d in sorted((res / "stage1").glob("*/tests.csv")):
        added = d.parent.name.split("_stage1", 1)[-1].strip("_")     # "" for ES/NQ, "zn"
        key = f"stage1_setups_{added}" if added else "stage1_setups"
        (s.stage1_new.setdefault(key, []) if added else s.stage1).append(
            Run("stage1", key, d.parent.name, d.parent))
    for runs in (*s.grids.values(), *s.prechecks.values(), s.stage1, *s.stage1_new.values()):
        runs.sort(key=lambda r: r.run_id)
    j = root / "journal"
    s.precheck_runs = read_csv(j / "precheck_runs.csv")
    s.validation = read_csv(j / "validation_runs.csv")
    s.registry = read_csv(j / "strategy_registry.csv")
    return s


def load_notes(root: Path) -> dict:
    p = root / "journal" / "strategy_notes.yaml"
    if not p.exists():
        return {"strategies": [], "lessons": [], "ideas": []}
    d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {"strategies": d.get("strategies") or [], "lessons": d.get("lessons") or [],
            "ideas": d.get("ideas") or []}


# ---------------------------------------------------------------- helpers
def conv(v):
    """CSV string -> int / float / str / None."""
    if v is None or v == "":
        return None
    try:
        if re.fullmatch(r"[+-]?\d+", v):
            return int(v)
        x = float(v)
        return None if x != x else x          # NaN -> blank
    except ValueError:
        return v


def guess_fmt(values) -> str | None:
    nums = [v for v in values if v is not None]
    if not nums or not all(isinstance(v, (int, float)) for v in nums):
        return None
    return INT if all(isinstance(v, int) for v in nums) else "0.00"


def norm_key(v) -> str:
    try:
        return repr(float(v))
    except (TypeError, ValueError):
        return str(v)


def display(col: str, v, labels: dict):
    if v is None:
        return None
    lab = labels.get(col) or {}
    if str(v) in lab:
        return lab[str(v)]
    if col == "market" and isinstance(v, str):
        return v.upper()
    return v


def rel(root: Path, p: Path) -> str:
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        return p.as_posix()


def title(ws, t, sub, source, width):
    ws["A1"] = t
    ws["A1"].font = f_title
    ws["A2"] = sub
    ws["A2"].font = f_sub
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max(width, 1))
    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 30
    if source:
        ws["A3"] = source
        ws["A3"].font = f_src
    ws.sheet_view.showGridLines = False


def table(ws, hr, headers, rows, fmts, widths=None, wrap_cols=(), center_cols=()):
    """Header at row hr, rows below (values, '=formulas' or ArrayFormula).
    Returns the last row written."""
    for c, h in enumerate(headers, 1):
        cell = ws.cell(hr, c, h)
        cell.font, cell.fill, cell.border = f_head, fill_head, box
        cell.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
    ws.row_dimensions[hr].height = 42
    for i, row in enumerate(rows):
        r = hr + 1 + i
        for c, v in enumerate(row, 1):
            cell = ws.cell(r, c)
            if isinstance(v, ArrayFormula):
                v.ref = cell.coordinate
            cell.value = v
            cell.font, cell.border = f_base, box
            if c <= len(fmts) and fmts[c - 1]:
                cell.number_format = fmts[c - 1]
            if i % 2 == 1:
                cell.fill = fill_band
            if c in wrap_cols:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            elif c in center_cols:
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(vertical="center")
    if widths is None:
        widths = [max(8, min(18, len(str(h)) // 2 + 4)) for h in headers]
    for c, w in enumerate(widths, 1):
        cur = ws.column_dimensions[L(c)].width
        ws.column_dimensions[L(c)].width = max(w, cur or 0)
    return hr + len(rows)


def word_rules(ws, rng, good=(), warn=(), bad=(), bad_else=False):
    first = rng.split(":")[0]
    for vals, fill, font in ((good, fill_good, f_good), (warn, fill_warn, f_warn), (bad, fill_bad, f_bad)):
        for v in vals:
            ws.conditional_formatting.add(rng, FormulaRule(formula=[f'{first}="{v}"'], fill=fill, font=font, stopIfTrue=True))
    if bad_else:
        ws.conditional_formatting.add(rng, FormulaRule(formula=[f'{first}<>""'], fill=fill_bad, font=f_bad))


def sheet_name(wb, want: str) -> str:
    name = re.sub(r"[\[\]:*?/\\]", "-", want)[:31]
    base, i = name, 2
    while name in wb.sheetnames:
        suf = f" ({i})"
        name = base[:31 - len(suf)] + suf
        i += 1
    return name


def q(ws_title: str) -> str:
    return "'" + ws_title.replace("'", "''") + "'"


# ---------------------------------------------------------------- data tabs
@dataclass
class Block:
    """Where a strategy's rows live, for the Summary formulas."""
    sheet: str
    first: int
    last: int
    cols: dict                # csv column -> letter
    markets: list
    net: tuple | None = None  # (column, where dict) at 1 tick
    net2: tuple | None = None
    pf: str | None = None
    pbo_rng: str | None = None  # absolute range of the grid's PBO cells (pbo.csv)


def grid_tab(wb, root, run: Run, note: dict) -> Block:
    rows = read_csv(run.path / "grid.csv")
    cols = list(rows[0].keys()) if rows else []
    labels = note.get("value_labels") or {}
    heads = {**{c: COLS.get(c, (c, None)) for c in cols},
             **{c: (h, COLS.get(c, (c, None))[1]) for c, h in (note.get("headers") or {}).items()}}
    vals = {c: [conv(r[c]) for r in rows] for c in cols}

    spec = []                         # ("raw", col) or ("calc", id)
    for c in cols:
        spec.append(("raw", c))
        if c == "gross" and "net" in cols:
            spec.append(("calc", "costs"))
        if c == "net" and "trades" in cols:
            spec.append(("calc", "npt"))
        if c == "max_drawdown" and "net" in cols:
            spec.append(("calc", "ndd"))
        if c == "net_2tick" and "net" in cols:
            spec.append(("calc", "chg2"))
    if "net" in cols:
        spec.append(("calc", "result"))
    letter = {}
    for i, (k, name) in enumerate(spec, 1):
        letter[name] = L(i)

    calc_head = {"costs": ("Costs: fees and slippage ($)", MONEY), "npt": ("Net per trade ($)", MONEY2),
                 "ndd": ("Net / max drawdown", RATIO), "chg2": ("Change at 2 ticks ($)", MONEY),
                 "result": ("Result", None)}
    headers, fmts = [], []
    for k, name in spec:
        if k == "raw":
            h, f = heads[name]
            headers.append(h)
            fmts.append(f if f is not None else guess_fmt(vals[name]))
        else:
            headers.append(calc_head[name][0])
            fmts.append(calc_head[name][1])

    def calc(name, n):
        g = lambda c: f"{letter[c]}{n}"
        if name == "costs":
            return f"={g('gross')}-{g('net')}"
        if name == "npt":
            return f"=IF({g('trades')}=0,0,{g('net')}/{g('trades')})"
        if name == "ndd":
            return f"=IF({g('max_drawdown')}=0,0,{g('net')}/{g('max_drawdown')})"
        if name == "chg2":
            return f"={g('net_2tick')}-{g('net')}"
        if "net_2tick" in letter:
            return (f'=IF({g("net")}>0,IF({g("net_2tick")}>0,"Profit at 1 and 2 ticks",'
                    f'"Profit at 1 tick only"),"Loss")')
        return f'=IF({g("net")}>0,"Profit","Loss")'

    out = []
    for i, r in enumerate(rows):
        n = HR + 1 + i
        out.append([display(name, conv(r[name]), labels) if k == "raw" else calc(name, n) for k, name in spec])

    ws = wb.create_sheet(sheet_name(wb, note.get("tab") or f"{run.key} grid"))
    title(ws, note.get("title") or f"{note.get('name') or run.key}: development grid",
          note.get("description") or NO_NOTES,
          f"Source: {rel(root, run.path / 'grid.csv')}, {len(rows)} rows (latest of {run.key}'s grid runs; "
          f"older runs on Run history).", len(spec))
    last = table(ws, HR, headers, out, fmts, center_cols=(1, 2))
    if "result" in letter and rows:
        word_rules(ws, f"{letter['result']}{HR + 1}:{letter['result']}{last}",
                   good=("Profit at 1 and 2 ticks", "Profit"), warn=("Profit at 1 tick only",), bad=("Loss",))
    ws.freeze_panes = ws.cell(HR + 1, 3)
    if rows:
        ws.auto_filter.ref = f"A{HR}:{L(len(spec))}{last}"
    pbo_rng = None
    prows = read_csv(run.path / "pbo.csv")
    if prows:
        p0 = last + 3
        ws.cell(p0 - 1, 1, "Probability of backtest overfitting (CSCV over every combination's "
                           "daily net; report only, pbo.csv)").font = f_sect
        pcols = list(prows[0].keys())
        phead = {"market": "Market", "n_combos": "Combinations", "n_days": "Sessions",
                 "blocks": "Blocks", "pbo": "PBO", "slope": "Degradation slope",
                 "intercept": "Intercept", "logit_median": "Median logit", "note": "Note"}
        pfmt = {"n_combos": INT, "n_days": INT, "blocks": INT, "pbo": "0.000",
                "slope": "0.000", "intercept": "0.0000", "logit_median": "0.00"}
        plast = table(ws, p0, [phead.get(c, c) for c in pcols],
                      [[display(c, conv(r[c]), {}) for c in pcols] for r in prows],
                      [pfmt.get(c) for c in pcols], center_cols=(1,))
        if "pbo" in pcols:
            col = L(pcols.index("pbo") + 1)
            pbo_rng = f"{q(ws.title)}!${col}${p0 + 1}:${col}${plast}"
    return Block(ws.title, HR + 1, max(last, HR + 1), letter, pbo_rng=pbo_rng, markets=
                 sorted({str(r.get("market", "")).upper() for r in rows if r.get("market")}),
                 net=("net", {}) if "net" in cols else None,
                 net2=("net_2tick", {}) if "net_2tick" in cols else None,
                 pf="profit_factor" if "profit_factor" in cols else None)


def pivot_yearly(rows: list):
    """yearly.csv -> (key columns, value column, {key tuple: {year: value}})."""
    if not rows or "year" not in rows[0]:
        return [], None, {}
    cols = list(rows[0].keys())
    yi = cols.index("year")
    keys, after = cols[:yi], cols[yi + 1:]
    vcol = "net" if "net" in after else (after[0] if after else None)
    data = {}
    for r in rows:
        data.setdefault(tuple(r[k] for k in keys), {})[int(r["year"])] = conv(r[vcol]) if vcol else None
    return keys, vcol, data


def precheck_tab(wb, root, run: Run, note: dict, verdict: str | None,
                 main: str = "summary.csv", label: str = "pre-check") -> Block:
    rows = read_csv(run.path / main)
    cols = list(rows[0].keys()) if rows else []
    labels = note.get("value_labels") or {}
    over = note.get("headers") or {}
    headers, fmts = [], []
    for c in cols:
        h, f = COLS.get(c, (c, None))
        headers.append(over.get(c, h))
        fmts.append(f if f is not None else guess_fmt([conv(r[c]) for r in rows]))
    out = [[display(c, conv(r[c]), labels) for c in cols] for r in rows]
    ws = wb.create_sheet(sheet_name(wb, note.get("tab") or f"{run.key} {label}"))
    src = f"Source: {rel(root, run.path / main)}, {len(rows)} rows"
    if (run.path / "yearly.csv").exists():
        src += " (yearly block: yearly.csv)"
    src += f". Verdict in journal/precheck_runs.csv: {verdict or 'none logged'}."
    title(ws, note.get("title") or f"{note.get('name') or run.key}: {label}",
          note.get("description") or NO_NOTES, src, len(cols))
    last = table(ws, HR, headers, out, fmts, center_cols=(1, 2))
    ws.freeze_panes = ws.cell(HR + 1, 3)
    if rows:
        ws.auto_filter.ref = f"A{HR}:{L(len(cols))}{last}"

    keys, vcol, data = pivot_yearly(read_csv(run.path / "yearly.csv"))
    if data:
        years = sorted({y for d in data.values() for y in d})
        y0 = last + 3
        vh = over.get(vcol, COLS.get(vcol, (vcol, None))[0])
        ws.cell(y0 - 1, 1, f"{vh} by year (yearly.csv)").font = f_sect
        k = len(keys)
        a, b = L(k + 1), L(k + len(years))
        yrows = []
        for i, (kt, yv) in enumerate(data.items()):
            n = y0 + 1 + i
            yrows.append([display(c, conv(v), labels) for c, v in zip(keys, kt)] + [yv.get(y) for y in years] +
                         [f'=COUNTIF({a}{n}:{b}{n},">0")', f"=IFERROR(AVERAGE({a}{n}:{b}{n}),\"\")"])
        hdr = [over.get(c, COLS.get(c, (c, None))[0]) for c in keys] + [str(y) for y in years] + \
              ["Positive years", "Average of years"]
        yf = [None] * k + [TICKS] * len(years) + [INT, TICKS]
        ylast = table(ws, y0, hdr, yrows, yf, widths=[10] * len(hdr), center_cols=tuple(range(1, k + 1)))
        ws.conditional_formatting.add(f"{a}{y0 + 1}:{b}{ylast}",
                                      CellIsRule(operator="greaterThan", formula=["0"], fill=fill_good))

    def hint(name):
        h = note.get(name)
        if not h or not isinstance(h, dict) or h.get("column") not in cols:
            return None
        # match what the cells show (value labels and upper-case markets apply)
        where = {c: str(display(c, conv(str(v)), labels)) for c, v in (h.get("where") or {}).items() if c in cols}
        return (h["column"], where)

    return Block(ws.title, HR + 1, max(last, HR + 1), {c: L(i) for i, c in enumerate(cols, 1)},
                 sorted({str(r.get("market", "")).upper() for r in rows if r.get("market")}),
                 net=hint("net_1tick"), net2=hint("net_2tick"),
                 pf="profit_factor" if "profit_factor" in cols else None)


def net_by_year_tab(wb, root, latest: list, notes: dict):
    entries = []
    for run in latest:
        grid = read_csv(run.path / "grid.csv")
        keys, vcol, data = pivot_yearly(read_csv(run.path / "yearly.csv"))
        if not data:
            continue
        stops = {}
        for g in grid:
            if all(k in g for k in keys):
                stops[tuple(norm_key(g[k]) for k in keys)] = conv(g.get("stop_ticks"))
        entries.append((run, keys, data, stops))
    years = sorted({y for _, _, d, _ in entries for v in d.values() for y in v})
    ws = wb.create_sheet(sheet_name(wb, "Net by year"))
    width = 4 + len(years) + 4
    title(ws, "Net P&L by calendar year, every development combination",
          "One micro contract, 1 tick slippage per side. Setting = the grid parameters other than market and stop. "
          "Use this to see whether a result depends on one year.",
          "Source: yearly.csv of the latest run of each grid: " +
          "; ".join(rel(root, r.path / "yearly.csv") for r, *_ in entries) + ". A year with no trades is blank.",
          width)
    a, b = L(5), L(4 + len(years))
    tot, cnt, best = L(5 + len(years)), L(6 + len(years)), L(7 + len(years))
    rows = []
    for run, keys, data, stops in entries:
        note = notes.get(run.key, {})
        labels = note.get("value_labels") or {}
        for kt, yv in data.items():
            n = HR + 1 + len(rows)
            kv = dict(zip(keys, kt))
            setting = ", ".join(f"{k}={display(k, conv(v), labels)}" for k, v in kv.items()
                                if k not in ("market", "stop_level"))
            stop = stops.get(tuple(norm_key(v) for v in kt))
            rows.append([note.get("name") or run.key, str(kv.get("market", "")).upper(), setting,
                         stop if stop is not None else kv.get("stop_level")] +
                        [yv.get(y) for y in years] +
                        [f"=SUM({a}{n}:{b}{n})", f'=COUNTIF({a}{n}:{b}{n},">0")',
                         f"=MAX({a}{n}:{b}{n})", f"={tot}{n}-{best}{n}"])
    hdr = ["Strategy", "Market", "Setting", "Stop (ticks)"] + [str(y) for y in years] + \
          ["Total ($)", "Profitable years", "Best year ($)", "Total excluding best year ($)"]
    fmts = [None, None, None, INT] + [MONEY] * len(years) + [MONEY, INT, MONEY, MONEY]
    last = table(ws, HR, hdr, rows, fmts, widths=[22, 8, 26, 9] + [10] * len(years) + [12, 11, 12, 15],
                 center_cols=(2, 4))
    if rows:
        ws.conditional_formatting.add(f"{a}{HR + 1}:{b}{last}",
                                      CellIsRule(operator="greaterThan", formula=["0"], fill=fill_good))
        ws.auto_filter.ref = f"A{HR}:{L(len(hdr))}{last}"
    ws.freeze_panes = ws.cell(HR + 1, 5)


def validation_tab(wb, rows: list) -> Block:
    cols = list(rows[0].keys()) if rows else []
    gates = [c for c in cols if re.fullmatch(r"G\d+", c)]
    spec = []
    for c, h, f in VAL_COLS:
        if c == "GATES":
            spec += [(g, f"{g}", None) for g in gates]
        elif c.startswith("=") or c in cols:
            spec.append((c, h, f))
    letter = {c: L(i) for i, (c, _, _) in enumerate(spec, 1)}
    out = []
    for i, r in enumerate(rows):
        n = HR + 1 + i
        row = []
        for c, _, _ in spec:
            if c == "=npt":
                row.append(f"=IF({letter['trades']}{n}=0,0,{letter['net_usd']}{n}/{letter['trades']}{n})"
                           if "trades" in letter and "net_usd" in letter else None)
            elif c == "=beats":
                row.append(f'=IF({letter["p_net"]}{n}<{letter["alpha_used"]}{n},"Yes","No")'
                           if "p_net" in letter and "alpha_used" in letter else None)
            elif c == "run_utc":
                row.append(r[c].replace("T", " ").replace("+00:00", ""))
            else:
                row.append(display(c, conv(r[c]), {}))
        out.append(row)
    ws = wb.create_sheet(sheet_name(wb, "Validation exam"))
    title(ws, "Validation exam runs (2019-2022). Every run counts as a look.",
          "Gates from config/validation.yaml (G0 trades, G1 profit, G2 random null at the Bonferroni alpha, G3 costs, "
          "G4 robustness, G5 Topstep simulation, G6 walk-forward, and any later gates the validator adds).",
          f"Source: journal/validation_runs.csv, {len(rows)} rows, all looks.", len(spec))
    last = table(ws, HR, [h for _, h, _ in spec], out, [f for _, _, f in spec],
                 center_cols=tuple(i for i, (c, _, _) in enumerate(spec, 1)
                                   if c in gates or c in ("verdict", "market", "=beats")))
    if rows:
        rng_cols = [letter[g] for g in gates] + ([letter["verdict"]] if "verdict" in letter else [])
        for col in rng_cols:
            word_rules(ws, f"{col}{HR + 1}:{col}{last}", good=("PASS",), bad=("FAIL",))
        ws.auto_filter.ref = f"A{HR}:{L(len(spec))}{last}"
    ws.freeze_panes = ws.cell(HR + 1, 4)
    return Block(ws.title, HR + 1, max(last, HR + 1), letter, [])


def run_history_tab(wb, root, src: Sources):
    ws = wb.create_sheet(sheet_name(wb, "Run history"))
    title(ws, "Run history: every grid and pre-check run found on disk",
          "Only the latest run of each strategy or family feeds the other tabs.",
          "Source: folders under results/grid, results/mom_grid, results/precheck and results/stage1.", 6)
    rows = []
    main = {"grid": "grid.csv", "precheck": "summary.csv", "stage1": "tests.csv"}
    stage1 = {"stage1_setups": src.stage1} if src.stage1 else {}
    stage1.update(src.stage1_new)
    for kind, groups in (("Development grid", src.grids), ("Pre-check", src.prechecks),
                         ("Stage 1 scan", stage1)):
        for key in sorted(groups):
            runs = groups[key]
            for r in reversed(runs):
                f = r.path / main[r.kind]
                rows.append([kind, key, r.run_id, rel(root, r.path), len(read_csv(f)),
                             "Latest (shown)" if r is runs[-1] else "Older"])
    last = table(ws, HR, ["Kind", "Strategy or family", "Run ID", "Folder", "Rows", "Used"], rows,
                 [None, None, None, None, INT, None], widths=[16, 20, 26, 52, 8, 14], center_cols=(5, 6))
    if rows:
        word_rules(ws, f"F{HR + 1}:F{last}", good=("Latest (shown)",))
        ws.auto_filter.ref = f"A{HR}:F{last}"
    ws.freeze_panes = ws.cell(HR + 1, 1)


def ideas_tab(wb, ideas: list):
    ws = wb.create_sheet(sheet_name(wb, "Idea pipeline"))
    title(ws, "Idea pipeline: every strategy idea considered, including rejected ones",
          "Only ideas with a written hypothesis, published evidence and enough trades get a spec and a backtest.",
          "Source: journal/strategy_notes.yaml (ideas).", 6)
    keys = ["id", "idea", "source", "status", "stage", "notes"]
    rows = [[str(i.get(k, "")) if i.get(k) is not None else None for k in keys] for i in ideas]
    last = table(ws, HR, ["ID", "Idea", "Source", "Status", "Stage", "Notes"], rows, [None] * 6,
                 widths=[6, 36, 34, 13, 16, 70], wrap_cols=(2, 3, 6), center_cols=(1, 4, 5))
    if rows:
        word_rules(ws, f"D{HR + 1}:D{last}", bad=("Failed", "Rejected"),
                   warn=("Parked", "Inconclusive", "Unverified", "No spec", "Research only", "Filter only"))
    ws.freeze_panes = ws.cell(HR + 1, 1)


def breakeven_rows(root: Path) -> list:
    """One Definitions row per market from the latest break-even edge map
    (results/breakeven/<run_id>/meta.json), or none."""
    runs = sorted(p for p in (root / "results" / "breakeven").glob("*/meta.json"))
    if not runs:
        return []
    meta = json.loads(runs[-1].read_text(encoding="utf-8"))
    return [(f"Break-even edge, {m} (synthetic)",
             f"{h[0].upper()}{h[1:]}. E = net ticks per trade after costs; 10 micros; run "
             f"{meta['run_id']}, see journal/results/breakeven_edge_map.md.",
             "Break-even map") for m, h in meta.get("headline", {}).items()]


def definitions_tab(wb, root: Path | None = None):
    ws = wb.create_sheet(sheet_name(wb, "Definitions"))
    title(ws, "Definitions", "What each column means and how it is calculated.", None, 3)
    rows = [list(d) for d in DEFINITIONS] + ([list(r) for r in breakeven_rows(root)] if root else [])
    table(ws, HR, ["Term", "Meaning", "Comes from"], rows, [None] * 3,
          widths=[34, 100, 18], wrap_cols=(2,))
    ws.freeze_panes = ws.cell(HR + 1, 1)


# ---------------------------------------------------------------- summary
def _rng(blk: Block, col: str) -> str:
    c = blk.cols[col]
    return f"{q(blk.sheet)}!${c}${blk.first}:${c}${blk.last}"


def summary_formulas(blk: Block) -> list:
    """[combinations, profitable 1 tick, profitable 2 ticks, best, median, worst, best PF]."""
    def conds(where):
        return "".join(f',{_rng(blk, c)},"{v}"' for c, v in where.items())

    def mask(where):
        return "*".join(f'({_rng(blk, c)}="{v}")' for c, v in where.items())

    if not blk.cols:
        return [0] + ["n/a"] * 6
    if blk.net is None:
        first = next(iter(blk.cols))
        combos = f"=COUNTA({_rng(blk, first)})"
        return [combos, "n/a", "n/a", "n/a", "n/a", "n/a",
                f"=MAX({_rng(blk, blk.pf)})" if blk.pf else "n/a"]
    col, where = blk.net
    net = _rng(blk, col)
    if where:
        out = [f"=COUNTIFS({net[0:]},\"<>\"{conds(where)})", f'=COUNTIFS({net},">0"{conds(where)})']
    else:
        out = [f"=COUNT({net})", f'=COUNTIF({net},">0")']
    if blk.net2:
        c2, w2 = blk.net2
        out.append(f'=COUNTIFS({_rng(blk, c2)},">0"{conds(w2)})' if w2 else f'=COUNTIF({_rng(blk, c2)},">0")')
    else:
        out.append("n/a")
    if where:
        out += [f"=_xlfn.MAXIFS({net}{conds(where)})",
                ArrayFormula("A1", f"=MEDIAN(IF({mask(where)},{net}))"),
                f"=_xlfn.MINIFS({net}{conds(where)})"]
    else:
        out += [f"=MAX({net})", f"=MEDIAN({net})", f"=MIN({net})"]
    out.append(f"=MAX({_rng(blk, blk.pf)})" if blk.pf else "n/a")
    return out


def validation_formulas(blk: Block, family: str) -> list:
    fam, net = _rng(blk, "family"), _rng(blk, "net_usd")
    pf = _rng(blk, "profit_factor") if "profit_factor" in blk.cols else None
    return [f'=COUNTIF({fam},"{family}")', f'=COUNTIFS({fam},"{family}",{net},">0")', "n/a",
            f'=_xlfn.MAXIFS({net},{fam},"{family}")',
            ArrayFormula("A1", f'=MEDIAN(IF({fam}="{family}",{net}))'),
            f'=_xlfn.MINIFS({net},{fam},"{family}")',
            f'=_xlfn.MAXIFS({pf},{fam},"{family}")' if pf else "n/a"]


def summary_tab(ws, root, src: Sources, notes: dict, order: list, blocks: dict, vblock, lessons: list):
    title(ws, "Strategy results: Topstep futures bot",
          "Development 2010-06-07 to 2018-12-31 (tuning). Validation 2019-2022 (exam only, every look counts). "
          "Holdout 2023 onwards (untouched). Rebuilt by research/export_results.py from the result files on disk.",
          "Text columns (hypothesis, source, stage, status, main reason, lessons) come from journal/strategy_notes.yaml; "
          "numbers are formulas into the other tabs.", 17)
    sh = ["Strategy", "Family", "Hypothesis", "Source", "Markets", "Stage reached", "Period tested",
          "Combinations or runs", "Profitable at 1 tick", "Profitable at 2 ticks", "Best net ($)",
          "Median net ($)", "Worst net ($)", "Best profit factor", "Latest verdict", "Status", "Main reason",
          "Dev PBO (worst market)"]
    reg = {r.get("family"): r for r in src.registry}
    vlast = {}
    for r in src.validation:
        vlast[r.get("family")] = r.get("verdict")
    plast = {}
    for r in src.precheck_runs:
        plast[r.get("family")] = r.get("verdict")
    srows, dev_rows = [], []
    first_row = 13
    for i, key in enumerate(order):
        note = notes.get(key)
        n = note or {}
        blk = blocks.get(key)
        if blk is not None:
            nums = summary_formulas(blk)
            markets = ", ".join(blk.markets)
            dev_rows.append(first_row + i)
        else:
            nums = validation_formulas(vblock, key)
            markets = ", ".join(sorted({r["market"].upper() for r in src.validation if r.get("family") == key}))
        verdict = vlast.get(key) or plast.get(key) or n.get("verdict")
        status = n.get("status") or ("Registered" if key in reg else None)
        hyp = n.get("hypothesis") if note else NO_NOTES
        if not note and key in reg:
            hyp = f"{NO_NOTES} Registry: {reg[key].get('hypothesis')}"
        srows.append([n.get("name") or key, n.get("family_name"), hyp, n.get("source"), n.get("markets") or markets,
                      n.get("stage"), n.get("period")] + nums + [verdict, status, n.get("reason"),
                      f"=MAX({blk.pbo_rng})" if blk is not None and blk.pbo_rng else "n/a"])
    last = first_row + len(srows) - 1

    ws["A4"] = "Key figures"
    ws["A4"].font = f_sect
    dev = ",".join(f"{{c}}{r}" for r in dev_rows)
    kf = [("Strategies and pre-check families", f"=COUNTA(A{first_row}:A{max(last, first_row)})"),
          ("Latest verdict PASS", f'=COUNTIF(O{first_row}:O{max(last, first_row)},"PASS")'),
          ("Development combinations and pre-check cells run", f"=SUM({dev.format(c='H')})" if dev_rows else 0),
          ("Of those, profitable at 1 tick per side", f"=SUM({dev.format(c='I')})" if dev_rows else 0),
          ("Validation exam looks used", f"=COUNTA({q(vblock.sheet)}!A{vblock.first}:A{vblock.last})")]
    for i, (lab, fml) in enumerate(kf):
        r = 5 + i
        a = ws.cell(r, 1, lab)
        a.font, a.border = f_base, box
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        b = ws.cell(r, 4, fml)
        b.font, b.number_format, b.border = f_bold, INT, box
        b.alignment = Alignment(horizontal="center")
        for c in (2, 3):
            ws.cell(r, c).border = box

    ws["A11"] = "Strategies"
    ws["A11"].font = f_sect
    sf = [None] * 7 + [INT, INT, INT, MONEY, MONEY, MONEY, PF, None, None, None, "0.000"]
    sw = [22, 18, 40, 26, 9, 15, 11, 12, 11, 11, 12, 12, 12, 10, 16, 15, 46, 11]
    wrap = (1, 2, 3, 4, 6, 15, 16, 17)
    centre = (5, 7, 8, 9, 10, 18)
    table(ws, 12, sh, srows, sf, sw, wrap_cols=wrap, center_cols=centre)
    for r in range(first_row, last + 1):
        ws.row_dimensions[r].height = 66
        for c in range(1, 19):
            ws.cell(r, c).alignment = Alignment(wrap_text=c in wrap, vertical="top",
                                                horizontal="center" if c in centre else None)
    if srows:
        rng = f"O{first_row}:O{last}"
        word_rules(ws, rng, good=("PASS",), warn=("INCONCLUSIVE",), bad_else=True)
    lr = max(last, first_row) + 2
    ws.cell(lr, 1, "Lessons so far").font = f_sect
    for i, t in enumerate(lessons):
        c = ws.cell(lr + 1 + i, 1, f"{i + 1}. {t}")
        c.font = f_base
        ws.merge_cells(start_row=lr + 1 + i, start_column=1, end_row=lr + 1 + i, end_column=10)
    ws.freeze_panes = f"A{first_row}"


# ---------------------------------------------------------------- build
def build(root: Path) -> Workbook:
    src = discover(root)
    raw = load_notes(root)
    notes = {str(e["id"]): e for e in raw["strategies"] if isinstance(e, dict) and "id" in e}
    keys = set(src.grids) | set(src.prechecks) | {r.get("family") for r in src.validation if r.get("family")}
    order = [k for k in notes if k in keys] + sorted(keys - set(notes))

    wb = Workbook()
    ws_sum = wb.active
    ws_sum.title = "Summary"
    blocks = {}
    for key in order:
        if key in src.grids:
            blocks[key] = grid_tab(wb, root, src.grids[key][-1], notes.get(key, {}))
    for key in order:
        if key in src.prechecks and key not in blocks:
            verdict = None
            for r in src.precheck_runs:
                if r.get("family") == key:
                    verdict = r.get("verdict")
            blocks[key] = precheck_tab(wb, root, src.prechecks[key][-1], notes.get(key, {}), verdict)
    if src.stage1:
        st1 = {"tab": "Stage 1 setups", "title": "Stage 1 setup scan (menu v1): gross forward moves",
               "description": "Do setups S1-S8 shift forward returns? Event study in gross ticks, "
                              "2010-06-07..2015-12-31 (2016-2018 sealed). Directional: E = mean of "
                              "state x (r - mean r); range-state: mean |r| present - absent. Pass = cost "
                              "bar, |t| >= 2 and the yearly sign rule; null = share of label permutations "
                              "passing. Yearly block: E by year.",
               **notes.get("stage1_setups", {})}
        precheck_tab(wb, root, src.stage1[-1], st1, "per test (pass column)",
                     main="tests.csv", label="Stage 1")
    for key, runs in sorted(src.stage1_new.items()):
        name = key.rsplit("_", 1)[-1].upper()
        stn = {"tab": f"Stage 1 {name}", "title": f"Stage 1 setup scan on {name}: gross forward moves",
               "description": f"The same event study on {name}, in {name} tradable ticks, "
                              "2010-06-07..2015-12-31 (2016-2018 sealed).",
               **notes.get(key, {})}
        precheck_tab(wb, root, runs[-1], stn, "per test (pass column)", main="tests.csv",
                     label=f"Stage 1 {name}")
    net_by_year_tab(wb, root, [src.grids[k][-1] for k in order if k in src.grids], notes)
    vblock = validation_tab(wb, src.validation)
    run_history_tab(wb, root, src)
    ideas_tab(wb, raw["ideas"])
    definitions_tab(wb, root)
    summary_tab(ws_sum, root, src, notes, order, blocks, vblock, raw["lessons"])

    for ws in wb.worksheets:
        ws.sheet_properties.tabColor = NAVY if ws.title == "Summary" else "8EA9DB"
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    return wb


def write(wb: Workbook, out: Path) -> int:
    """Save to a temp file next to `out`, then replace `out`. Returns an exit code."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}.{os.getpid()}.tmp.xlsx")
    try:
        wb.save(tmp)
        os.replace(tmp, out)
    except PermissionError:
        print(f"export_results: cannot write {out}: the file is locked or read-only "
              f"(is it open in Excel? close it and run python -m research.export_results)", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"export_results: cannot write {out}: {e}", file=sys.stderr)
        return 2
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=str(ROOT), help="repository root (default: this repo)")
    ap.add_argument("--out", help="output path (default: <root>/journal/strategy_results.xlsx)")
    a = ap.parse_args(argv)
    root = Path(a.root)
    out = Path(a.out) if a.out else root / "journal" / "strategy_results.xlsx"
    code = write(build(root), out)
    if code == 0:
        print(f"export_results: wrote {out}")
    return code


def export_safely(argv=None) -> int:
    """Called at the end of research runs: never raises, warns on failure."""
    try:
        code = main(argv or [])
    except Exception as e:                      # noqa: BLE001 - must not fail the run
        print(f"WARNING: results workbook not refreshed: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if code != 0:
        print("WARNING: results workbook not refreshed (see message above).", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
