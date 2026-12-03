import csv, sys
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import FormulaRule, CellIsRule
from openpyxl.utils import get_column_letter as L
from openpyxl.comments import Comment

SRC = "<repo>/"  
MOM = SRC + "results/mom_grid/20261202-221741/"
ORB = SRC + "results/grid/orb_tr/20261202-230343/"
GAP = SRC + "results/grid/gap_fade/20261202-235436/"
VMI = SRC + "results/precheck/vm_idx/20261203-120942_vm_idx/"
PRE = SRC + "results/precheck/eu_open/20261203-002406_eu_open/"
OUT = sys.argv[1]

FONT = "Arial"
NAVY = "1F3864"
BAND = "F2F4F7"
GRID = "D0D5DD"
f_base = Font(name=FONT, size=10)
f_bold = Font(name=FONT, size=10, bold=True)
f_title = Font(name=FONT, size=14, bold=True, color=NAVY)
f_sub = Font(name=FONT, size=10, italic=True, color="595959")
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
PF = '0.00'
PCT = '0.0%'
INT = '#,##0'
RATIO = '0.00;[Red](0.00);"-"'

def num(x, nd=2):
    if x in ("", None):
        return None
    return round(float(x), nd)

def title(ws, t, sub, width_cols):
    ws["A1"] = t; ws["A1"].font = f_title
    ws["A2"] = sub; ws["A2"].font = f_sub
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=width_cols)
    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 30
    ws.sheet_view.showGridLines = False

def table(ws, hr, headers, rows, fmts, widths, wrap_cols=(), center_cols=()):
    """headers at row hr; rows list of lists (values or '=formula'); fmts per col."""
    for c, h in enumerate(headers, 1):
        cell = ws.cell(hr, c, h)
        cell.font = f_head; cell.fill = fill_head; cell.border = box
        cell.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
    ws.row_dimensions[hr].height = 42
    for i, row in enumerate(rows):
        r = hr + 1 + i
        for c, v in enumerate(row, 1):
            cell = ws.cell(r, c, v)
            cell.font = f_base; cell.border = box
            if fmts[c - 1]:
                cell.number_format = fmts[c - 1]
            if i % 2 == 1:
                cell.fill = fill_band
            al = {}
            if c in wrap_cols:
                al = dict(wrap_text=True, vertical="top")
            elif c in center_cols:
                al = dict(horizontal="center", vertical="center")
            else:
                al = dict(vertical="center")
            cell.alignment = Alignment(**al)
    for c, w in enumerate(widths, 1):
        ws.column_dimensions[L(c)].width = w
    return hr + len(rows)

def result_rules(ws, rng):
    first = rng.split(":")[0]
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'{first}="Loss"'], fill=fill_bad, font=f_bad))
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'{first}="Profit at 1 tick only"'], fill=fill_warn, font=f_warn))
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'{first}="Profit at 1 and 2 ticks"'], fill=fill_good, font=f_good))

def passfail_rules(ws, rng):
    first = rng.split(":")[0]
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'{first}="PASS"'], fill=fill_good, font=f_good))
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'{first}="FAIL"'], fill=fill_bad, font=f_bad))

wb = Workbook()
ws_sum = wb.active; ws_sum.title = "Summary"
ws_mom = wb.create_sheet("Momentum grid")
ws_orb = wb.create_sheet("ORB grid")
ws_gap = wb.create_sheet("Gap fade grid")
ws_pre = wb.create_sheet("Pre-checks")
ws_vm = wb.create_sheet("Vol-managed pre-check")
ws_yr = wb.create_sheet("Net by year")
ws_val = wb.create_sheet("Validation exam")
ws_idea = wb.create_sheet("Idea pipeline")
ws_def = wb.create_sheet("Definitions")

HR = 4  # header row on data tabs
YEARS = list(range(2010, 2019))

# ---------------- Momentum grid ----------------
mom = list(csv.DictReader(open(MOM + "grid.csv")))
rows = []
for i, d in enumerate(mom):
    n = HR + 1 + i
    rows.append([
        d["market"].upper(), d["contract"],
        "A: prior close" if d["variant"] == "A" else "B: 08:30 open",
        float(d["T"]), int(d["stop_ticks"]), int(d["trades"]),
        num(d["net"]), f"=IF(F{n}=0,0,G{n}/F{n})",
        num(d["expectancy_r"], 4), num(d["profit_factor"], 3), num(d["max_drawdown"]),
        f"=IF(K{n}=0,0,G{n}/K{n})", num(d["net_2tick"]), f"=M{n}-G{n}",
        num(d["best_day_share"], 4), num(d["best5pct_trades_share"], 4),
        f'=IF(G{n}>0,IF(M{n}>0,"Profit at 1 and 2 ticks","Profit at 1 tick only"),"Loss")'])
MOM_N = len(rows); MOM_LAST = HR + MOM_N
title(ws_mom, "Market intraday momentum (mkt_intraday_mom 1.0.0): development grid",
      "Development period 2010-06-07 to 2018-12-31. One micro contract per trade (MES or MNQ). Decision at the 14:29 CT close, entry 14:30 CT, exit 15:00 CT, one stop, no target. "
      "Costs: TopstepX fees plus 1 tick slippage per side; the 2-tick columns rerun the same grid at 2 ticks per side.", 17)
mh = ["Market", "Contract", "Signal variant", "Size filter T (x daily std)", "Stop (ticks)", "Trades",
      "Net P&L ($)", "Net per trade ($)", "Expectancy (R)", "Profit factor", "Max drawdown ($)",
      "Net / max drawdown", "Net at 2-tick slippage ($)", "Change at 2 ticks ($)",
      "Best day share of profit", "Best 5% of trades share of profit", "Result"]
mf = [None, None, None, "0.0", INT, INT, MONEY, MONEY2, R3, PF, MONEY, RATIO, MONEY, MONEY, PCT, PCT, None]
mw = [9, 10, 16, 13, 9, 9, 12, 12, 12, 10, 13, 12, 14, 13, 12, 14, 22]
table(ws_mom, HR, mh, rows, mf, mw, center_cols=(1, 2, 4, 5))
ws_mom.cell(HR, 1).comment = Comment(
    "Source: results/mom_grid/20261202-221741/grid.csv (topstep-bot), 48 rows, run 2026-12-02 by research/run_mom_grid.py. "
    "Best-day and best-5% shares are only computed for profitable combinations.", "Claude")
result_rules(ws_mom, f"Q{HR+1}:Q{MOM_LAST}")
ws_mom.freeze_panes = ws_mom.cell(HR + 1, 4)
ws_mom.auto_filter.ref = f"A{HR}:Q{MOM_LAST}"

# ---------------- ORB grid ----------------
orb = list(csv.DictReader(open(ORB + "grid.csv")))
rows = []
for i, d in enumerate(orb):
    n = HR + 1 + i
    rows.append([
        d["market"].upper(), d["contract"], int(d["P"]), int(d["stop_ticks"]), int(d["trades"]),
        num(d["gross"]), f"=F{n}-H{n}", num(d["net"]), f"=IF(E{n}=0,0,H{n}/E{n})",
        num(d["expectancy_r"], 4), num(d["profit_factor"], 3), num(d["max_drawdown"]),
        f"=IF(L{n}=0,0,H{n}/L{n})", num(d["net_2tick"]),
        int(d["long_trades"]), num(d["long_net"]), int(d["short_trades"]), num(d["short_net"]),
        num(d["net_2010_2013"]), num(d["net_2014_2018"]),
        num(d["best_day_share"], 4),
        f'=IF(H{n}>0,IF(N{n}>0,"Profit at 1 and 2 ticks","Profit at 1 tick only"),"Loss")'])
ORB_N = len(rows); ORB_LAST = HR + ORB_N
title(ws_orb, "Timely opening range breakout (orb_tr 1.0.0): development grid",
      "Development period 2010-06-07 to 2018-12-31. One micro contract per trade. Range = first P minutes from 08:30 CT; first close beyond the range enters (signals until 14:29 CT); "
      "one stop, no target, exit 15:00 CT; early-close sessions skipped. Costs: TopstepX fees plus 1 tick slippage per side.", 22)
oh = ["Market", "Contract", "Opening range P (min)", "Stop (ticks)", "Trades", "Gross P&L before costs ($)",
      "Costs: fees and slippage ($)", "Net P&L ($)", "Net per trade ($)", "Expectancy (R)", "Profit factor",
      "Max drawdown ($)", "Net / max drawdown", "Net at 2-tick slippage ($)", "Long trades", "Long net ($)",
      "Short trades", "Short net ($)", "Net 2010-2013 ($)", "Net 2014-2018 ($)", "Best day share of profit", "Result"]
of = [None, None, INT, INT, INT, MONEY, MONEY, MONEY, MONEY2, R3, PF, MONEY, RATIO, MONEY,
      INT, MONEY, INT, MONEY, MONEY, MONEY, PCT, None]
ow = [9, 10, 11, 9, 9, 13, 13, 12, 12, 12, 10, 13, 12, 14, 9, 12, 9, 12, 13, 13, 12, 22]
table(ws_orb, HR, oh, rows, of, ow, center_cols=(1, 2, 3, 4))
ws_orb.cell(HR, 1).comment = Comment(
    "Source: results/grid/orb_tr/20261202-230343/grid.csv (topstep-bot), 40 rows, run 2026-12-02 by research/run_grid.py. "
    "2010-2013 overlaps the paper's own sample.", "Claude")
result_rules(ws_orb, f"V{HR+1}:V{ORB_LAST}")
ws_orb.freeze_panes = ws_orb.cell(HR + 1, 5)
ws_orb.auto_filter.ref = f"A{HR}:V{ORB_LAST}"

# ---------------- Gap fade grid ----------------
gap = list(csv.DictReader(open(GAP + "grid.csv")))
rows = []
for i, d in enumerate(gap):
    n = HR + 1 + i
    rows.append([
        d["market"].upper(), d["contract"], float(d["g_thr"]), float(d["F"]), int(d["stop_ticks"]), int(d["trades"]),
        num(d["gross"]), f"=G{n}-I{n}", num(d["net"]), f"=IF(F{n}=0,0,I{n}/F{n})",
        num(d["expectancy_r"], 4), num(d["profit_factor"], 3), num(d["max_drawdown"]),
        f"=IF(M{n}=0,0,I{n}/M{n})", num(d["net_2tick"]),
        int(d["long_trades"]), num(d["long_net"]), int(d["short_trades"]), num(d["short_net"]),
        num(d["net_2010_2013"]), num(d["net_2014_2018"]), num(d["best_day_share"], 4),
        int(d["days_already_filled"]),
        f'=IF(I{n}>0,IF(O{n}>0,"Profit at 1 and 2 ticks","Profit at 1 tick only"),"Loss")'])
GAP_LAST = HR + len(rows)
title(ws_gap, "Opening gap fade (gap_fade 1.0.0): development grid",
      "Development period 2010-06-07 to 2018-12-31. One micro contract per trade. Gap = 08:30 CT open versus the prior session's 15:00 close. At 08:39 CT, if the gap is at least the threshold and not yet filled, "
      "fade it (gap up sells, gap down buys) at the 08:40 open. Target = F x the remaining gap, fixed stop, time exit at 13:00 CT. Costs: TopstepX fees plus 1 tick slippage per side.", 24)
gh = ["Market", "Contract", "Gap threshold", "Target F (share of gap)", "Stop (ticks)", "Trades", "Gross P&L before costs ($)",
      "Costs: fees and slippage ($)", "Net P&L ($)", "Net per trade ($)", "Expectancy (R)", "Profit factor",
      "Max drawdown ($)", "Net / max drawdown", "Net at 2-tick slippage ($)", "Long trades (gap-down fades)", "Long net ($)",
      "Short trades (gap-up fades)", "Short net ($)", "Net 2010-2013 ($)", "Net 2014-2018 ($)", "Best day share of profit",
      "Days gap already filled by 08:39", "Result"]
gf = [None, None, PCT, "0.0", INT, INT, MONEY, MONEY, MONEY, MONEY2, R3, PF, MONEY, RATIO, MONEY,
      INT, MONEY, INT, MONEY, MONEY, MONEY, PCT, INT, None]
gw = [9, 10, 10, 11, 9, 9, 13, 13, 12, 12, 12, 10, 13, 12, 14, 12, 12, 12, 12, 13, 13, 12, 12, 22]
table(ws_gap, HR, gh, rows, gf, gw, center_cols=(1, 2, 3, 4, 5))
ws_gap.cell(HR, 1).comment = Comment(
    "Source: results/grid/gap_fade/20261202-235436/grid.csv (topstep-bot), 24 rows, run 2026-12-02 by research/run_grid.py. "
    "Evidence base: Grant, Wolf and Yu (2005), S&P 500 futures 1987-2002.", "Claude")
result_rules(ws_gap, f"X{HR+1}:X{GAP_LAST}")
ws_gap.freeze_panes = ws_gap.cell(HR + 1, 6)
ws_gap.auto_filter.ref = f"A{HR}:X{GAP_LAST}"

# ---------------- Pre-checks ----------------
pre = list(csv.DictReader(open(PRE + "summary.csv")))
title(ws_pre, "Gross pre-checks: eu_open (European-open drift), 2010-2018",
      "Event study, not a backtest. Long 1 micro from the 22:30 CT bar open to the 02:30 CT bar open every session (Q1), or only after an Asian session with volatility above its 60-session median (Q2). "
      "Pass to build a grid: Q2 mean gross at least 2x the reference round-trip cost (2 ticks per side plus fees), t at least 2, and positive in at least 6 of 9 years.", 22)
TV = {"es": 1.25, "nq": 0.50}
BAR = {"es": 10, "nq": 13}
rows = []
for i, d in enumerate(pre):
    n = HR + 1 + i
    rows.append([
        "eu_open", d["rule"], "Every session" if d["rule"] == "Q1" else "After a volatile Asian session",
        d["market"].upper(), int(d["n"]), num(d["mean"], 3), num(d["median"], 2), num(d["sd"], 2), num(d["t"], 3),
        num(d["hit"], 4), int(d["positive_years"]), TV[d["market"]], 1.22, f"=M{n}/L{n}",
        f"=F{n}*L{n}", f"=F{n}-2-N{n}", f"=F{n}-4-N{n}", f"=E{n}*P{n}*L{n}", f"=E{n}*Q{n}*L{n}",
        BAR[d["market"]], f'=IF(B{n}="Q2",IF(AND(F{n}>=T{n},I{n}>=2,K{n}>=6),"Meets bar","Below bar"),"Not judged")',
        "INCONCLUSIVE"])
PRE_LAST = HR + len(rows)
ph = ["Family", "Rule", "Filter", "Market", "Sessions traded", "Mean gross (ticks)", "Median gross (ticks)", "SD (ticks)",
      "t-statistic", "Hit rate", "Positive years (of 9)", "Tick value ($, micro)", "Fee per round trip ($)", "Fee (ticks)",
      "Mean gross ($ per micro)", "Mean net, 1 tick per side (ticks)", "Mean net, 2 ticks per side (ticks)",
      "Total net, 1 tick per side ($)", "Total net, 2 ticks per side ($)", "Pass bar: mean gross (ticks)", "Q2 against pass bar", "Verdict"]
pf = [None, None, None, None, INT, "0.00", "0.00", "0.00", "0.00", PCT, INT, MONEY2, MONEY2, "0.00", MONEY2,
      "0.00;[Red](0.00);\"-\"", "0.00;[Red](0.00);\"-\"", MONEY, MONEY, INT, None, None]
pw = [10, 7, 24, 8, 10, 11, 11, 9, 9, 9, 10, 10, 10, 9, 11, 12, 12, 13, 13, 11, 13, 15]
table(ws_pre, HR, ph, rows, pf, pw, center_cols=(1, 2, 4, 5, 11, 20, 21, 22))
for r in range(HR + 1, PRE_LAST + 1):
    for c in (12, 13, 20):
        ws_pre.cell(r, c).font = Font(name=FONT, size=10, color="0000FF")
ws_pre.conditional_formatting.add(f"U{HR+1}:U{PRE_LAST}", FormulaRule(formula=[f'U{HR+1}="Meets bar"'], fill=fill_good, font=f_good))
ws_pre.conditional_formatting.add(f"U{HR+1}:U{PRE_LAST}", FormulaRule(formula=[f'U{HR+1}="Below bar"'], fill=fill_bad, font=f_bad))
ws_pre.conditional_formatting.add(f"V{HR+1}:V{PRE_LAST}", FormulaRule(formula=[f'V{HR+1}<>""'], fill=fill_warn, font=f_warn))
ws_pre.cell(HR, 1).comment = Comment(
    "Source: results/precheck/eu_open/20261203-002406_eu_open/summary.csv and yearly.csv (topstep-bot), run 2026-12-03 by research/precheck_eu_open.py. "
    "Blue cells are inputs: micro tick values, TopstepX fee $1.22 per round trip (config/contracts.yaml), and the pass bar (2 x (4 ticks + fee), rounded up).", "Claude")
# yearly block
yr0 = PRE_LAST + 3
ws_pre.cell(yr0 - 1, 1, "Mean gross per session by year (ticks)").font = f_sect
yrs = {}
for d in csv.DictReader(open(PRE + "yearly.csv")):
    yrs.setdefault((d["rule"], d["market"]), {})[int(d["year"])] = round(float(d["mean_gross"]), 2)
yrows = []
for i, ((rule, mk), v) in enumerate(yrs.items()):
    n = yr0 + 1 + i
    yrows.append([rule, mk.upper()] + [v.get(y) for y in YEARS] + [f'=COUNTIF(C{n}:K{n},">0")', f"=MAX(C{n}:K{n})", f"=AVERAGE(C{n}:K{n})"])
table(ws_pre, yr0, ["Rule", "Market"] + [str(y) for y in YEARS] + ["Positive years", "Best year", "Average of years"],
      yrows, [None, None] + ["0.00;[Red](0.00);\"-\""] * 9 + [INT, "0.00", "0.00"], [10, 7] + [9] * 9 + [10, 10, 10], center_cols=(1, 2))
for c, w in enumerate(pw, 1):
    ws_pre.column_dimensions[L(c)].width = w
ws_pre.conditional_formatting.add(f"C{yr0+1}:K{yr0+len(yrows)}", CellIsRule(operator="greaterThan", formula=["0"], fill=fill_good))
ws_pre.freeze_panes = ws_pre.cell(HR + 1, 5)

# ---------------- Vol-managed pre-check ----------------
vsum = {}
for d in csv.DictReader(open(VMI + "summary.csv")):
    vsum[(d["market"], d["variant"], d["cap"], d["cost"])] = d
title(ws_vm, "Volatility-managed long index (vm_idx): gross and net pre-check, 2010-2018",
      "Long 1 to 4 micros from the 17:00 CT open to the 14:59 CT close every session. V0 = constant size (plain long). V1 = size scaled down when the last 21 sessions were volatile. "
      "V2 = V1, and flat when volatility is above its 252-session median. Common sample from late June 2011. Base costs: 1 tick per side plus fees; stress: 2 ticks per side. Topstep = expected net per Combine attempt.", 20)
vh = ["Market", "Variant", "Size cap (micros)", "Sessions held", "Sharpe, base", "Sharpe, stress", "Sharpe gain vs V0 (same cap)",
      "Mean daily net, base ($)", "SD daily net ($)", "Total net, base ($)", "Total net, stress ($)", "Net without best year ($)",
      "Year rule", "Topstep rolling: net per attempt ($)", "Topstep rolling: pass rate", "Topstep bootstrap: net per attempt ($)",
      "Topstep bootstrap: pass rate", "Result"]
rows = []
order = [(m, v, c) for m in ("es", "nq") for v in ("V0", "V1", "V2") for c in ("1", "2", "4")]
for i, (m, v, c) in enumerate(order):
    n = HR + 1 + i
    b, st = vsum[(m, v, c, "base")], vsum[(m, v, c, "stress")]
    v0row = HR + 1 + order.index((m, "V0", c))
    rows.append([m.upper(), v, int(c), int(b["held"]), num(b["sharpe"], 3), num(st["sharpe"], 3), f"=E{n}-E{v0row}",
                 num(b["mean"]), num(b["sd"]), num(b["total"]), num(st["total"]), num(b["net_wo_best"]),
                 "Pass" if b["year_rule"] == "True" else "Fail",
                 num(b["roll_exp_net"]), num(b["roll_pass_pct"]) / 100, num(b["boot_exp_net"]), num(b["boot_pass_pct"]) / 100,
                 f'=IF(AND(J{n}>0,N{n}>0),"Profit and Topstep positive",IF(J{n}>0,"Profit, Topstep negative","Loss"))'])
VM_LAST = HR + len(rows)
vf = [None, None, INT, INT, "0.000;[Red](0.000);\"-\"", "0.000;[Red](0.000);\"-\"", "0.000;[Red](0.000);\"-\"",
      MONEY2, MONEY2, MONEY, MONEY, MONEY, None, MONEY, PCT, MONEY, PCT, None]
vw = [8, 8, 9, 9, 9, 9, 11, 11, 10, 11, 11, 12, 8, 13, 11, 13, 11, 24]
table(ws_vm, HR, vh, rows, vf, vw, center_cols=(1, 2, 3, 4, 13))
ws_vm.conditional_formatting.add(f"R{HR+1}:R{VM_LAST}", FormulaRule(formula=[f'R{HR+1}="Loss"'], fill=fill_bad, font=f_bad))
ws_vm.conditional_formatting.add(f"R{HR+1}:R{VM_LAST}", FormulaRule(formula=[f'R{HR+1}="Profit, Topstep negative"'], fill=fill_warn, font=f_warn))
ws_vm.conditional_formatting.add(f"R{HR+1}:R{VM_LAST}", FormulaRule(formula=[f'R{HR+1}="Profit and Topstep positive"'], fill=fill_good, font=f_good))
ws_vm.conditional_formatting.add(f"M{HR+1}:M{VM_LAST}", FormulaRule(formula=[f'M{HR+1}="Fail"'], fill=fill_bad, font=f_bad))
ws_vm.cell(HR, 1).comment = Comment(
    "Source: results/precheck/vm_idx/20261203-120942_vm_idx/summary.csv and yearly.csv (topstep-bot), run 2026-12-03 by research/precheck_vm_idx.py. "
    "Verdict KILL: no cell beat V0 by 0.1 Sharpe at both steps, and V2 lost money per Topstep attempt at every size.", "Claude")
yr0 = VM_LAST + 3
ws_vm.cell(yr0 - 1, 1, "Net by year at base costs ($), and the cost of the daily round trip as a share of position value").font = f_sect
ylist = {}
for d in csv.DictReader(open(VMI + "yearly.csv")):
    if d["cost"] != "base":
        continue
    ylist.setdefault((d["market"], d["variant"], d["cap"]), {})[int(d["year"])] = (d["net"], d["cost_drag_pct"], d["avg_price"])
yrows = []
for i, (m, v, c) in enumerate(order):
    n = yr0 + 1 + i
    yv = ylist[(m, v, c)]
    yrows.append([m.upper(), v, int(c)] + [num(yv[y][0]) if yv.get(y) and yv[y][0] != "" else None for y in YEARS] +
                 [f"=SUM(D{n}:L{n})", f'=COUNTIF(D{n}:L{n},">0")'])
YLAST = table(ws_vm, yr0, ["Market", "Variant", "Size cap"] + [str(y) for y in YEARS] + ["Total ($)", "Profitable years"],
              yrows, [None, None, INT] + [MONEY] * 9 + [MONEY, INT], None or [8, 8, 9] + [10] * 9 + [11, 10], center_cols=(1, 2, 3))
ws_vm.conditional_formatting.add(f"D{yr0+1}:L{YLAST}", CellIsRule(operator="greaterThan", formula=["0"], fill=fill_good))
dr0 = YLAST + 2
drows = []
for m in ("es", "nq"):
    yv = ylist[(m, "V0", "1")]
    drows.append([m.upper(), "Cost drag (% a year)", "V0, 1 micro"] + [num(yv[y][1], 4) / 100 if yv.get(y) and yv[y][1] != "" else None for y in YEARS])
    drows.append([m.upper(), "Average price", ""] + [num(yv[y][2], 0) if yv.get(y) and yv[y][2] != "" else None for y in YEARS])
table(ws_vm, dr0, ["Market", "Measure", "Basis"] + [str(y) for y in YEARS], drows, [None, None, None] + [None] * 9, [8, 18, 12] + [10] * 9, center_cols=(1,))
for r in range(dr0 + 1, dr0 + 1 + len(drows)):
    fmt = PCT if ws_vm.cell(r, 2).value.startswith("Cost") else INT
    for c in range(4, 13):
        ws_vm.cell(r, c).number_format = fmt
for c, w in enumerate(vw, 1):
    ws_vm.column_dimensions[L(c)].width = max(w, [8, 18, 12][c - 1] if c <= 3 else w)
ws_vm.freeze_panes = ws_vm.cell(HR + 1, 4)

# ---------------- Net by year ----------------
title(ws_yr, "Net P&L by calendar year, every development combination",
      "One micro contract, 1 tick slippage per side. 2010 starts on 7 June. Use this to see whether a result depends on one year (2018 has been the usual suspect).", 17)
yh = ["Strategy", "Market", "Setting", "Stop (ticks)"] + [str(y) for y in YEARS] + [
      "Total ($)", "Profitable years", "Best year ($)", "Total excluding best year ($)"]
yf = [None, None, None, INT] + [MONEY] * 9 + [MONEY, INT, MONEY, MONEY]
yw = [18, 8, 18, 9] + [10] * 9 + [12, 11, 12, 15]

def yearly_rows(path, keyfn, labelfn, stopmap, strat, start_row):
    data = {}
    for d in csv.DictReader(open(path)):
        data.setdefault(keyfn(d), {})[int(d["year"])] = float(d["net"])
    out = []
    for i, (k, yrs) in enumerate(data.items()):
        n = start_row + i
        out.append([strat, k[0].upper(), labelfn(k), stopmap[k[0]][int(k[-1])]] +
                   [round(yrs.get(y, 0.0), 2) for y in YEARS] +
                   [f"=SUM(E{n}:M{n})", f'=COUNTIF(E{n}:M{n},">0")', f"=MAX(E{n}:M{n})", f"=N{n}-P{n}"])
    return out

STOPS = {"es": (8, 12, 16, 24), "nq": (24, 40, 60, 80)}
yrows = yearly_rows(MOM + "yearly.csv", lambda d: (d["market"], d["variant"], d["T"], d["stop_level"]),
                    lambda k: f"Variant {k[1]}, T = {float(k[2]):.1f}", STOPS, "Intraday momentum", HR + 1)
yrows += yearly_rows(ORB + "yearly.csv", lambda d: (d["market"], d["P"], d["stop_level"]),
                     lambda k: f"P = {k[1]} min", STOPS, "Opening range breakout", HR + 1 + len(yrows))
yrows += yearly_rows(GAP + "yearly.csv", lambda d: (d["market"], d["g_thr"], d["F"], d["stop_level"]),
                     lambda k: f"Gap {float(k[1]):.1%}, F = {float(k[2]):.1f}", {"es": (12, 16, 24), "nq": (40, 60, 80)},
                     "Opening gap fade", HR + 1 + len(yrows))
YR_LAST = table(ws_yr, HR, yh, yrows, yf, yw, center_cols=(2, 4, 15))
ws_yr.cell(HR, 1).comment = Comment(
    "Source: results/mom_grid/20261202-221741/yearly.csv and results/grid/orb_tr/20261202-230343/yearly.csv (topstep-bot), run 2026-12-02. "
    "A year with no trades shows as a dash.", "Claude")
# year cells: green/red tint
ws_yr.conditional_formatting.add(f"E{HR+1}:M{YR_LAST}", CellIsRule(operator="greaterThan", formula=["0"], fill=fill_good))
ws_yr.freeze_panes = ws_yr.cell(HR + 1, 5)
ws_yr.auto_filter.ref = f"A{HR}:Q{YR_LAST}"

# check totals reconcile with grids (informational only)
# ---------------- Validation exam ----------------
val = list(csv.DictReader(open(SRC + "journal/validation_runs.csv")))
rows = []
for i, d in enumerate(val):
    n = HR + 1 + i
    rows.append([
        d["validation_id"], d["run_utc"].replace("T", " ").replace("+00:00", ""), d["strategy_id"],
        d["market"].upper(), "2019-2022", int(d["contracts"]), int(d["family_runs"]), float(d["alpha_used"]),
        int(d["trades"]), float(d["net_usd"]), f"=IF(I{n}=0,0,J{n}/I{n})",
        float(d["expectancy_r"]), float(d["profit_factor"]), float(d["p_net"]),
        f'=IF(N{n}<H{n},"Yes","No")',
        d["G0"], d["G1"], d["G2"], d["G3"], d["G4"], d["G5"], d["G6"], d["verdict"],
        float(d["ts_exp_net"]), float(d["ts_pass_pct"]) / 100,
        float(d["null_ts_exp_net_p95"]), float(d["null_ts_pass_p95"]) / 100,
        d["code_commit"], d["report"]])
VAL_LAST = HR + len(rows)
title(ws_val, "Validation exam runs (2019-2022). Every run counts as a look.",
      "Gates from config/validation.yaml: G0 at least 100 trades; G1 net and expectancy above 0; G2 beats the matched random null at the Bonferroni-adjusted alpha; "
      "G3 survives 2-tick slippage and fees x1.5; G4 parameter robustness; G5 Topstep simulation above the null 95th percentile; G6 walk-forward (grids only).", 29)
vh = ["Run ID", "Run time (UTC)", "Strategy", "Market", "Period", "Contracts", "Family look no.", "Alpha used",
      "Trades", "Net P&L ($)", "Net per trade ($)", "Expectancy (R)", "Profit factor", "p-value vs random null",
      "Beats null?", "G0 trades", "G1 profit", "G2 null", "G3 costs", "G4 robust", "G5 Topstep", "G6 walk-fwd",
      "Verdict", "Topstep expected net per attempt ($)", "Topstep Combine pass rate",
      "Null 95th pct: net per attempt ($)", "Null 95th pct: pass rate", "Code commit", "Report file"]
vf = [None, None, None, None, None, INT, INT, "0.0000", INT, MONEY, MONEY2, R3, PF, "0.0000", None,
      None, None, None, None, None, None, None, None, MONEY2, PCT, MONEY2, PCT, None, None]
vw = [32, 18, 13, 8, 11, 9, 9, 9, 8, 12, 12, 11, 9, 11, 8, 8, 8, 8, 8, 8, 9, 9, 9, 14, 12, 14, 12, 10, 46]
table(ws_val, HR, vh, rows, vf, vw, center_cols=tuple(range(4, 10)) + tuple(range(15, 24)))
ws_val.cell(HR, 1).comment = Comment(
    "Source: journal/validation_runs.csv (topstep-bot), 6 rows, runs 2026-12-02 by research/validation.py. "
    "Pass rates converted from percent to fractions.", "Claude")
passfail_rules(ws_val, f"P{HR+1}:W{VAL_LAST}")
ws_val.freeze_panes = ws_val.cell(HR + 1, 4)
ws_val.auto_filter.ref = f"A{HR}:AC{VAL_LAST}"

# ---------------- Summary ----------------
title(ws_sum, "Strategy results: Topstep futures bot",
      "Development 2010-06-07 to 2018-12-31 (tuning). Validation 2019-2022 (exam only, every look counts). Holdout 2023 onwards (untouched). "
      "Figures for one micro contract per trade in development, 10 micros in the exam. Last updated 3 Dec 2026 (00:30).", 17)
ws_sum["A4"] = "Key figures"; ws_sum["A4"].font = f_sect
kf = [
    ("Strategies tested", "=COUNTA(A13:A18)", INT),
    ("Strategies that passed the validation exam", '=COUNTIF(O13:O18,"PASS")', INT),
    ("Development combinations and pre-check cells run", "=SUM(H14:H18)", INT),
    ("Of those, profitable at 1 tick per side", "=SUM(I14:I18)", INT),
    ("Validation exam looks used", f"=COUNTA('Validation exam'!A{HR+1}:A{VAL_LAST})", INT),
]
for i, (lab, fml, fmt) in enumerate(kf):
    r = 5 + i
    a = ws_sum.cell(r, 1, lab); a.font = f_base; a.border = box
    ws_sum.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
    b = ws_sum.cell(r, 4, fml); b.font = f_bold; b.number_format = fmt; b.border = box
    b.alignment = Alignment(horizontal="center")
    for c in (2, 3):
        ws_sum.cell(r, c).border = box

ws_sum["A11"] = "Strategies"; ws_sum["A11"].font = f_sect
sh = ["Strategy", "Family", "Hypothesis", "Source", "Markets", "Stage reached", "Period tested",
      "Combinations or runs", "Profitable at 1 tick", "Profitable at 2 ticks", "Best net ($)",
      "Median net ($)", "Worst net ($)", "Best profit factor", "Verdict", "Status", "Main reason"]
M, O, V = "'Momentum grid'", "'ORB grid'", "'Validation exam'"
mr, orr, vr, gr = f"{HR+1}", f"{HR+1}", f"{HR+1}", f"{HR+1}"
P = "'Pre-checks'"
V = "'Vol-managed pre-check'"
G = "'Gap fade grid'"
srows = [
    ["dummy-2.0.0", "dummy", "None. Random entries, used as a control to prove the exam rejects a strategy with no edge.",
     "Internal control", "ES, NQ", "Validation exam", "2019-2022",
     f"=COUNTA({V}!A{vr}:A{VAL_LAST})", f'=COUNTIF({V}!J{vr}:J{VAL_LAST},">0")', "n/a",
     f"=MAX({V}!J{vr}:J{VAL_LAST})", f"=MEDIAN({V}!J{vr}:J{VAL_LAST})", f"=MIN({V}!J{vr}:J{VAL_LAST})",
     f"=MAX({V}!M{vr}:M{VAL_LAST})", "FAIL", "Closed (control)",
     "Failed as intended: lost about $38,000 on each market at 10 micros and did not beat the random null on either."],
    ["mkt_intraday_mom 1.0.0", "Market intraday momentum",
     "The direction of the day so far continues into the last half hour before the 15:00 CT close.",
     "Gao, Han, Li and Zhou (2018), Journal of Financial Economics", "ES, NQ", "Development grid", "2010-2018",
     f"=COUNT({M}!G{mr}:G{MOM_LAST})", f'=COUNTIF({M}!G{mr}:G{MOM_LAST},">0")', f'=COUNTIF({M}!M{mr}:M{MOM_LAST},">0")',
     f"=MAX({M}!G{mr}:G{MOM_LAST})", f"=MEDIAN({M}!G{mr}:G{MOM_LAST})", f"=MIN({M}!G{mr}:G{MOM_LAST})",
     f"=MAX({M}!J{mr}:J{MOM_LAST})", "Rejected in development", "Not registered",
     "Losing before costs on most combinations. The only profitable one (NQ, variant B, T = 1) made $350, almost all in 2018, and loses at 2 ticks."],
    ["orb_tr 1.0.0", "Opening range breakout",
     "The first break of the range formed in the first minutes after the 08:30 CT open continues for the rest of the session.",
     "Tsai et al. (2019), IEEE Access 7", "ES, NQ", "Development grid", "2010-2018",
     f"=COUNT({O}!H{orr}:H{ORB_LAST})", f'=COUNTIF({O}!H{orr}:H{ORB_LAST},">0")', f'=COUNTIF({O}!N{orr}:N{ORB_LAST},">0")',
     f"=MAX({O}!H{orr}:H{ORB_LAST})", f"=MEDIAN({O}!H{orr}:H{ORB_LAST})", f"=MIN({O}!H{orr}:H{ORB_LAST})",
     f"=MAX({O}!K{orr}:K{ORB_LAST})", "Rejected in development", "Not registered",
     "ES lost before costs on all 20 combinations. NQ's only profit ($578, PF 1.01) came 97% from one day and all from shorts."],
    ["gap_fade 1.0.0", "Opening gap fade",
     "Large gaps between the prior close and the 08:30 CT open overreact, so a gap still open at 08:39 partly reverses before 13:00.",
     "Grant, Wolf and Yu (2005), S&P 500 futures 1987-2002", "ES, NQ", "Development grid", "2010-2018",
     f"=COUNT({G}!I{gr}:I{GAP_LAST})", f'=COUNTIF({G}!I{gr}:I{GAP_LAST},">0")', f'=COUNTIF({G}!O{gr}:O{GAP_LAST},">0")',
     f"=MAX({G}!I{gr}:I{GAP_LAST})", f"=MEDIAN({G}!I{gr}:I{GAP_LAST})", f"=MIN({G}!I{gr}:I{GAP_LAST})",
     f"=MAX({G}!L{gr}:L{GAP_LAST})", "Rejected in development", "Killed",
     "Lost before costs on all 24 combinations; 60-65% of trades hit the stop. Gaps still open at 08:39 kept going instead of reversing."],
    ["eu_open pre-check (Q1, Q2)", "European-open drift",
     "Long E-mini across the European open (22:30 to 02:30 CT) earns most of the average return, more after a volatile Asian session.",
     "Muravyev and Bondarenko (2022), Journal of Financial and Quantitative Analysis", "ES, NQ", "Gross pre-check", "2010-2018",
     f"=COUNTA({P}!B{HR+1}:B{PRE_LAST})", f'=COUNTIF({P}!R{HR+1}:R{PRE_LAST},">0")', f'=COUNTIF({P}!S{HR+1}:S{PRE_LAST},">0")',
     f"=MAX({P}!R{HR+1}:R{PRE_LAST})", f"=MEDIAN({P}!R{HR+1}:R{PRE_LAST})", f"=MIN({P}!R{HR+1}:R{PRE_LAST})",
     "n/a", "Inconclusive", "Parked",
     "First real gross effect (t 4 to 5.4, positive in 8 or 9 of 9 years), but too small: Q2 averages 4.1 ticks on ES and 8.4 on NQ against a bar of 10 and 13."],
    ["vm_idx pre-check (V0, V1, V2)", "Volatility-managed long index",
     "Holding long all session but cutting size after volatile weeks earns a better risk-adjusted return than holding long at constant size.",
     "Moreira and Muir (2017), Journal of Finance", "ES, NQ", "Gross and net pre-check", "2011-2018",
     f"=COUNTA({V}!B{HR+1}:B{VM_LAST})", f'=COUNTIF({V}!J{HR+1}:J{VM_LAST},">0")', f'=COUNTIF({V}!K{HR+1}:K{VM_LAST},">0")',
     f"=MAX({V}!J{HR+1}:J{VM_LAST})", f"=MEDIAN({V}!J{HR+1}:J{VM_LAST})", f"=MIN({V}!J{HR+1}:J{VM_LAST})",
     "n/a", "Rejected (kill)", "Killed",
     "The daily round trip cost about as much as ES gained per session. Volatility timing cut risk but did not beat plain holding, and lost money per Topstep attempt at every size."],
]
sf = [None, None, None, None, None, None, None, INT, INT, INT, MONEY, MONEY, MONEY, PF, None, None, None]
sw = [22, 18, 40, 26, 9, 15, 11, 12, 11, 11, 12, 12, 12, 10, 16, 15, 46]
table(ws_sum, 12, sh, srows, sf, sw, wrap_cols=(1, 2, 3, 4, 6, 15, 16, 17), center_cols=(5, 7, 8, 9, 10))
for r in range(13, 19):
    ws_sum.row_dimensions[r].height = 66
    for c in range(1, 18):
        ws_sum.cell(r, c).alignment = Alignment(wrap_text=c in (1, 2, 3, 4, 6, 15, 16, 17), vertical="top",
                                                horizontal="center" if c in (5, 7, 8, 9, 10) else None)
ws_sum.conditional_formatting.add("O13:O18", FormulaRule(formula=['O13="PASS"'], fill=fill_good, font=f_good))
ws_sum.conditional_formatting.add("O13:O18", FormulaRule(formula=['O13="Inconclusive"'], fill=fill_warn, font=f_warn))
ws_sum.conditional_formatting.add("O13:O18", FormulaRule(formula=['O13<>"PASS"'], fill=fill_bad, font=f_bad))
ws_sum["A20"] = "Lessons so far"; ws_sum["A20"].font = f_sect
lessons = [
    "Every family so far lost before costs on ES; NQ showed at most a small gross effect that 1 tick of slippage plus fees removed.",
    "A round trip costs about $3.72 on MES and $2.22 on MNQ at 1 tick per side, so an intraday edge has to clear that on every trade.",
    "Every small positive NQ result leaned on 2018 and a few trades. Check the Net by year tab before trusting any profit.",
    "Strategies that trade almost every day pay costs about 250 times a year. Look for less frequent trades with bigger moves.",
    "Gaps still open at 08:39 CT kept going rather than reversing in 2010-2018. Results from 1987-2002 papers may no longer hold.",
    "Overnight (22:30 to 02:30 CT) shows a real but small upward drift. A statistically clear effect can still be too small to pay for costs and Topstep fees.",
    "Holding all session costs one round trip a day, about as much as ES gained per session at 2010-2018 prices (7-14% a year of position value). Long holds need a signal that beats plain holding.",
]
for i, t in enumerate(lessons):
    c = ws_sum.cell(21 + i, 1, f"{i+1}. {t}"); c.font = f_base
    ws_sum.merge_cells(start_row=21 + i, start_column=1, end_row=21 + i, end_column=10)
ws_sum.freeze_panes = "A13"

# ---------------- Idea pipeline ----------------
title(ws_idea, "Idea pipeline: every strategy idea considered, including rejected ones",
      "Mirrors the strategy idea log in the Strategy Research chat. Only ideas with a written hypothesis, published evidence and enough trades get a spec and a backtest.", 6)
ih = ["ID", "Idea", "Source", "Status", "Stage", "Notes"]
ideas = [
    ["A", "Market intraday momentum (A1 to A6 merged)", "Gao et al. 2018; Baltussen et al. 2021; Rosa 2022", "Failed", "Development grid",
     "Tested as mkt_intraday_mom 1.0.0. Reversed direction not tested: it would be mined from these results."],
    ["B", "Timely opening range breakout", "Tsai et al. 2019, IEEE Access 7", "Failed", "Development grid", "Tested as orb_tr 1.0.0."],
    ["C", "Classic 5-minute opening range breakout", "Zarattini and Aziz 2023/2024", "Rejected", "Research",
     "Evidence is on US stocks in play, not index futures. Idea B's failure also counts against it."],
    ["D", "Vendor and TradingView ORB scripts", "Edgeful, Tradeify, NinjaTrader blog and others", "Rejected", "Research",
     "Anecdotal, no costs, marketing claims, small samples."],
    ["E", "Intraday ORB (Holmberg, Lönnbark and Lundström 2013)", "Finance Research Letters", "Unverified", "Research",
     "Only the abstract seen. Same family as B, low priority."],
    ["F", "Pre-announcement drift before US macro news", "Kurov et al. 2017; Lucca and Moench", "Parked", "Research",
     "Direction depends on the surprise, unknown in advance; about 12 events a year fails G0. Needs an economic calendar."],
    ["G", "Intraday mean reversion after overextension", "Korajczyk and Sadka style", "Rejected", "Research",
     "Stock-level effect; market-level evidence points to momentum."],
    ["H", "Overnight gap fade", "Lou, Polk and Skouras 2019", "Research only", "Research",
     "Direction unsettled; would need a large-gap threshold to cut trade count."],
    ["I", "Volume and volatility regime filter", "CME 2025 article", "Filter only", "Research",
     "Descriptive; 2025 data sits in the holdout, so not used for rule design."],
    ["J", "ES versus NQ spread", "n/a", "Rejected", "Research",
     "Topstep treats ES, NQ, MES and MNQ as one correlated product, so a spread breaks the hedging rule."],
    ["K", "Event pre-release momentum", "Variant of F", "Parked", "Research",
     "Quiet pre-release windows, no evidence for the sign rule, most releases at 07:30 CT in thin trading."],
    ["L", "Post-release continuation", "Miao; Kurov et al.; unreviewed GitHub project", "No spec", "Research",
     "Futures price in news within about 5 minutes; any later continuation looks smaller than costs."],
    ["M", "Large-gap reversal (opening gap fade)", "Grant, Wolf and Yu 2005", "Failed", "Development grid",
     "Tested as gap_fade 1.0.0. A gap-continuation version is not allowed now: it would be mined from these results."],
    ["N", "European-open drift", "JFQA 2022, market return around the clock", "Parked", "Research",
     "Gross move per trade looks small and it trades daily. Sample period not yet checked."],
    ["O", "Overnight reversal before 3rd-Friday expiries", "Working paper", "Parked", "Research",
     "About 12 trades a year, too few for G0."],
    ["P", "Pre-FOMC morning drift", "Lucca and Moench 2015", "Rejected", "Research",
     "Kurov, Wolfe and Gilbert (2021) find the drift disappeared after 2015; about 8 trades a year also fails G0 and Topstep economics."],
    ["Q", "European-open drift (eu_open)", "Muravyev and Bondarenko 2022, JFQA", "Inconclusive", "Gross pre-check",
     "Real gross effect, too small to pass. Q2 filter is our version of the paper's claim; the paper's exact definition needs the PDF."],
    ["C1", "Volatility-managed long index (vm_idx)", "Moreira and Muir 2017", "Failed", "Gross and net pre-check",
     "Killed: timing did not beat plain holding by 0.1 Sharpe, and no size made money per Topstep attempt."],
    ["C2", "Time-series momentum on ES alone", "Moskowitz, Ooi and Pedersen 2012", "Parked", "Research",
     "2 to 6 trades a year, far below G0; trend following needs many markets."],
    ["C3", "Turn of the month", "Maberly and Waggoner 2000", "Rejected", "Research", "Effect gone in S&P futures after 1990."],
    ["X-AD", "Volume spikes, volatility classifiers, unexpected-volatility correlation and others", "Various", "Rejected", "Research",
     "Gross moves of 1 to 2 ticks, far below costs; details in the strategy search notes."],
]
I_LAST = table(ws_idea, HR, ih, ideas, [None] * 6, [6, 36, 34, 13, 16, 70], wrap_cols=(2, 3, 6), center_cols=(1, 4, 5))
for r in range(HR + 1, I_LAST + 1):
    ws_idea.row_dimensions[r].height = 30
    for c in range(1, 7):
        ws_idea.cell(r, c).alignment = Alignment(wrap_text=c in (2, 3, 6), vertical="top",
                                                 horizontal="center" if c in (1, 4, 5) else None)
ws_idea.conditional_formatting.add(f"D{HR+1}:D{I_LAST}", FormulaRule(formula=[f'OR(D{HR+1}="Failed",D{HR+1}="Rejected")'], fill=fill_bad, font=f_bad))
ws_idea.conditional_formatting.add(f"D{HR+1}:D{I_LAST}", FormulaRule(formula=[f'OR(D{HR+1}="Parked",D{HR+1}="Inconclusive",D{HR+1}="Unverified",D{HR+1}="No spec",D{HR+1}="Research only",D{HR+1}="Filter only")'], fill=fill_warn, font=f_warn))
ws_idea.freeze_panes = ws_idea.cell(HR + 1, 1)

# ---------------- Definitions ----------------
title(ws_def, "Definitions", "What each column means and how it is calculated.", 3)
defs = [
    ["Net P&L ($)", "Profit after TopstepX fees and slippage, summed over all trades.", "Backtester"],
    ["Gross P&L before costs ($)", "Profit before fees and slippage. If this is negative, the idea has no edge at all.", "Backtester"],
    ["Costs ($)", "Gross minus net: what fees and slippage took.", "Formula"],
    ["Net per trade ($)", "Net P&L divided by trades. Compare with the round-trip cost of about $3.72 (MES) or $2.22 (MNQ).", "Formula"],
    ["Expectancy (R)", "Average profit per trade in units of the risk taken (the stop distance). 0.10 means 10% of the risk is made per trade on average.", "Backtester"],
    ["Profit factor", "Gross profits divided by gross losses. Below 1.00 loses money; a real edge is usually well above 1.10.", "Backtester"],
    ["Max drawdown ($)", "Largest fall from a peak in the running P&L.", "Backtester"],
    ["Net / max drawdown", "Net P&L divided by max drawdown. Higher means more profit for the pain endured.", "Formula"],
    ["Net at 2-tick slippage ($)", "The same combination rerun with 2 ticks of slippage per side, a harsher cost test (gate G3 in the exam).", "Backtester"],
    ["Best day share of profit", "Share of total profit made on the single best day. Near 100% means one lucky day.", "Backtester"],
    ["Best 5% of trades share of profit", "Share of total profit from the best 5% of trades. Above 100% means the rest lost money.", "Backtester"],
    ["Result", "Loss, profit at 1 tick only, or profit at both 1 and 2 ticks.", "Formula"],
    ["Signal variant (momentum)", "A: return from the prior 15:00 CT close to 14:29 CT. B: return from the 08:30 CT open to 14:29 CT.", "Strategy spec"],
    ["Size filter T", "Trade only if the signal return is at least T times the standard deviation of the last 20 daily returns. T = 0 trades every day.", "Strategy spec"],
    ["Opening range P (min)", "Length of the opening range in minutes, starting at 08:30 CT.", "Strategy spec"],
    ["Stop (ticks)", "Stop distance. One tick is 0.25 points: $1.25 on MES, $0.50 on MNQ.", "Strategy spec"],
    ["p-value vs random null", "Share of 100 matched random strategies that did as well or better. Must be below the alpha used.", "Validation exam"],
    ["Alpha used", "0.05 divided by the number of exam looks for that strategy family (Bonferroni).", "Validation exam"],
    ["Topstep expected net per attempt ($)", "Average payout minus fees per Combine attempt in the Topstep simulator.", "Topstep simulator"],
    ["Null 95th pct", "What the best 5% of random strategies achieve. A real strategy must beat it (gate G5).", "Validation exam"],
    ["Profitable years", "Number of calendar years (2010 to 2018) with net above zero.", "Formula"],
    ["Total excluding best year ($)", "Total net minus the best year. If this turns negative, one year carried the result.", "Formula"],
]
table(ws_def, HR, ["Term", "Meaning", "Comes from"], defs, [None] * 3, [34, 100, 18], wrap_cols=(2,))
for r in range(HR + 1, HR + 1 + len(defs)):
    for c in range(1, 4):
        ws_def.cell(r, c).alignment = Alignment(wrap_text=(c == 2), vertical="top")
ws_def.freeze_panes = ws_def.cell(HR + 1, 1)

for ws in wb.worksheets:
    ws.sheet_properties.tabColor = NAVY if ws.title == "Summary" else "8EA9DB"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0

# move source notes out of comments into row 3 (some viewers cannot read comments)
for ws in wb.worksheets:
    cm = ws.cell(HR, 1).comment
    if cm is not None:
        ws.cell(3, 1, cm.text).font = Font(name=FONT, size=8, italic=True, color="7F7F7F")
        ws.cell(HR, 1).comment = None
wb.save(OUT)
print("saved", OUT)
