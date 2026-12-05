"""Combo engine for menu v1 (verification round, Task 4).

A combo = setup variant x trigger x exit x market (config/combos_v1.yaml;
2,744 for menu v1). Each combo is backtested ONCE over development data with
the backtester's fill rules (components/exits.simulate), and its trades are
stored in two partitions:
  results/combos/v1/design/   sessions <= 2015-12-31   (read by research)
  results/combos/v1/sealed/   sessions >= 2016-01-01   (write-only until the
                              owner sets seal.frozen: true; research/seal.py)
Sealed bars are read only through components.data.load_dev_for_sealed_write
(callable from this module only); sealed trades go straight to
seal.SealedWriter. Nothing this module returns, prints, logs or records
(trial ledger, report, summary) is computed from a sealed session.

Per market:
  1. feature table + setup states S1-S8 (components/setups.py)
  2. per session: intraday arrays (components/intraday.py)
  3. trigger events T1-T7 per session (components/triggers.py)
  4. per combo: events filtered by tradeable session, setup state/direction,
     window; walked in time, one position at a time, one TRADED event per
     level per session; each taken event's trade simulated once per
     (exit, E1 horizon) and cached.

    python -m research.combo_engine              # full universe, both partitions
    python -m research.combo_engine --config config/combos_v2.yaml   # menu v2: only the new combos
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from components import data, exits as X, features, intraday as I, setups, triggers as T
from research import backtester as bt
from research import procedure as pr
from research import seal, trials

ROOT = bt.ROOT
CONFIG = ROOT / "config" / "combos_v1.yaml"
OUT = ROOT / "results" / "combos"
SCRIPT = "research/combo_engine.py"
TRADE_COLS = ["combo", "session_date", "sig_ct", "entry_ct", "exit_ct", "entry", "exit",
              "entry_utc_min", "exit_utc_min", "side", "fill", "exit_px", "exit_reason",
              "stop_ticks", "target_ticks", "level", "gross", "c1", "c2", "net1", "flat_sig_utc_min",
              "sig_utc_min"]


def load_cfg(path: Path | None = None) -> dict:
    with open(path or CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _minute(hhmm: str) -> int:
    h, m = str(hhmm).split(":")
    return int(h) * 60 + int(m)


def session_minute(ct) -> np.ndarray:
    """Minutes since the 17:00 CT session open."""
    return (np.asarray(ct, int) - 17 * 60) % 1440


def combos(cfg: dict) -> pd.DataFrame:
    rows = []
    for m in cfg["markets"]:
        for sv in cfg["setup_variants"]:
            for t in cfg["triggers"]:
                for e in cfg["exits"]:
                    rows.append({"combo_id": f"{m}|{sv['name']}|{t}|{e}", "cell": f"{m}|{sv['name']}|{t}",
                                 "exit": e, "market": m, "setup_variant": sv["name"], "setup": sv["setup"],
                                 "trigger": t})
    return pd.DataFrame(rows)


def new_combos(cfg: dict) -> pd.DataFrame:
    """The combos a run of this menu has to backtest and count: all of them,
    except that a market of `stored_in_v1` needs only the `new_triggers` (its
    other combos are the stored menu v1 ones). Index = combo number."""
    cdf = combos(cfg)
    old = cdf["market"].isin(cfg.get("stored_in_v1") or []) & ~cdf["trigger"].isin(cfg.get("new_triggers") or [])
    return cdf[~old].reset_index(drop=True)


def horizon(cfg: dict, market: str, setup: str):
    return (cfg.get("e1_horizon_min", {}).get(market) or {}).get(setup)


# ---------------------------------------------------------------- per market

def build_market(bars: pd.DataFrame, sessions: pd.DataFrame | None, market: str, cfg: dict) -> list:
    """Session objects (components/intraday.Session) with setup states."""
    table = features.build(bars, sessions)
    st = {s.code: setups.states(table, s) for s in setups.SETUPS}
    ecfg = bt.default_engine_config()
    prep = bt.prepare(bars, sessions, ecfg)
    pos = {pd.Timestamp(d): i for i, d in enumerate(table["session_date"])}
    out = []
    step = float(cfg["round_level_points"][market])
    for s in range(len(prep.starts)):
        i = pos[pd.Timestamp(prep.dates[s])]
        S = I.build_session(prep, s, table, i, step, int(cfg["max_rth_gap_min"]))
        S.states = {code: st[code][i] for code in st}
        out.append(S)
    I.fill_c20_medians(out)
    return out


def _allowed(S: I.Session, sv: dict, sides: np.ndarray) -> np.ndarray | None:
    """Mask of events a setup variant may trade in this session (None: none)."""
    if sv["setup"] == "none":
        return np.ones(len(sides), bool)
    state = S.states.get(sv["setup"])
    if state is None:
        return None
    if sv["reading"] == "gate":
        return np.ones(len(sides), bool) if bool(state) else None
    if state == 0:
        return None
    return sides == int(sv["reading"]) * int(state)


def market_trades(sessions: list, market: str, cfg: dict, combo_index: dict, log=None) -> pd.DataFrame:
    """Every trade of every combo of `market` listed in combo_index
    (combo_id -> combo number), over all given sessions."""
    spec = bt.research_contract(cfg["contracts"][market])
    tv, fee = spec.tick_value, spec.fee_per_side
    disaster = int(cfg["disaster_stop_ticks"][market])
    step = float(cfg["round_level_points"][market])
    rules = [X.BY_VARIANT[e] for e in cfg["exits"]]
    rows = []
    wanted = {c.split("|")[2] for c in combo_index if c.split("|")[0] == market}
    for tcode in cfg["triggers"]:
        if tcode not in wanted:
            continue
        trig = T.BY_CODE[tcode]
        is_limit = getattr(trig, "limit", False)
        empty = T.EMPTY_LIMIT if is_limit else T.EMPTY
        ev = [trig.events(S) if S.tradeable else empty for S in sessions]
        cache: dict = {}
        for sv in cfg["setup_variants"]:
            ws = _minute(cfg["window_start_ct"][sv["setup"]])
            if tcode == "T3":
                ws = max(ws, I.T3_FIRST)
            hz = horizon(cfg, market, sv["setup"])
            per_session = []
            for si, S in enumerate(sessions):
                if is_limit:                 # armed: last bar that (re-)placed the order
                    ks, sides, levs, lims, armed = ev[si]
                else:
                    ks, sides, levs = ev[si]
                    lims, armed = np.full(len(ks), np.nan), ks
                if not len(ks):
                    continue
                ok = _allowed(S, sv, sides)
                if ok is None:
                    continue
                ok = ok & (S.ct[armed] >= ws)
                if ok.any():
                    per_session.append((si, ks[ok], sides[ok], levs[ok], lims[ok], armed[ok]))
            for rule in rules:
                cid = f"{market}|{sv['name']}|{tcode}|{rule.variant}"
                if cid not in combo_index:
                    continue
                cn = combo_index[cid]
                for si, ks, sides, levs, lims, armed in per_session:
                    S = sessions[si]
                    free, used = -1, set()
                    for k, side, lev, lim, arm in zip(ks.tolist(), sides.tolist(), levs.tolist(),
                                                      lims.tolist(), armed.tolist()):
                        # `use`: what a trade uses up (a level; for T5L a side; else nothing)
                        use = ("side", side) if is_limit and trig.once == "side" else \
                            (lev if lev >= 0 else None)
                        if arm < free or (use is not None and use in used):
                            continue
                        key = (si, k, side, rule.variant, hz, lim if is_limit else None)
                        if key not in cache:
                            cache[key] = X.simulate(S, k, side, rule, hz, disaster, step,
                                                    limit=lim if is_limit else None,
                                                    until=k + 1 if is_limit else None)
                        t = cache[key]
                        if t is None:
                            continue
                        free = t.exec_bar
                        if use is not None:
                            used.add(use)
                        gross, c1, c2, net1 = X.costs(t, tv, fee)
                        rows.append((cn, S.date, int(S.ct[k]), int(S.ct[t.entry]), int(S.ct[t.exit_bar]),
                                     int(session_minute(S.ct[t.entry])), int(session_minute(S.ct[t.exit_bar])),
                                     int(S.ts[t.entry]), int(S.ts[t.exit_bar]), side, t.fill, t.exit_px,
                                     t.reason, t.stop_ticks, -1 if t.target_ticks is None else t.target_ticks,
                                     lev, gross, c1, c2, net1,
                                     int(S.ts[t.flat_sig]) if t.flat_sig >= 0 else -1, int(S.ts[k])))
        if log:
            log(f"{market} {tcode} done")
    return pd.DataFrame(rows, columns=TRADE_COLS)


# ---------------------------------------------------------------- run

def _design_calendar(sessions: list, design_end: pd.Timestamp) -> list:
    return [S.date for S in sessions if S.date <= design_end]


def run(cfg: dict | None = None, *, out_root: Path | None = None, loader=None,
        ledger: trials.Ledger | None = None, log=print, seal_path: Path | None = None,
        config_path: Path | None = None) -> dict:
    """Backtest every combo once, write both partitions, log the combos in the
    trial ledger (design statistics only). Returns design-only information."""
    cfg = cfg or load_cfg()
    t0 = time.time()
    now = datetime.now(timezone.utc)
    run_id = f"{now:%Y%m%d-%H%M%S}_combos_{cfg['menu_version']}"
    root = (out_root or OUT) / cfg["menu_version"]
    ddir, sdir = root / "design", root / "sealed"
    ddir.mkdir(parents=True, exist_ok=True)
    design_end = pd.Timestamp(cfg["design_end"])
    s0 = seal.load_seal(seal_path)
    if design_end >= s0["start"]:
        raise SystemExit("design_end must be before the seal start")
    cdf = new_combos(cfg)
    index = {c: i for i, c in enumerate(cdf["combo_id"])}
    design_parts, calendars, runtime = [], {}, {}
    for m in cfg["markets"]:
        tm = time.time()
        bars, sess = data.load_dev_for_sealed_write(m, loader=loader)
        S = build_market(bars, sess, m, cfg)
        del bars, sess
        tr = market_trades(S, m, cfg, index, log=log)
        is_design = tr["session_date"] <= design_end
        seal.SealedWriter(sdir / f"trades_{m}.parquet", seal_path).write(tr[~is_design].reset_index(drop=True))
        d = tr[is_design].reset_index(drop=True)
        del tr
        seal.check_design_rows(d, seal_path)
        d.to_parquet(ddir / f"trades_{m}.parquet", index=False)
        design_parts.append(d)
        calendars[m] = _design_calendar(S, design_end)
        del S
        runtime[m] = round(time.time() - tm, 1)
    design = pd.concat(design_parts, ignore_index=True)
    cal = pd.DataFrame([{"market": m, "session_date": d} for m, ds in calendars.items() for d in ds])
    seal.check_design_rows(cal, seal_path)
    cal.to_parquet(ddir / "sessions.parquet", index=False)
    cdf.to_csv(root / "combos.csv", index=False)
    stats = design_stats(design, cdf, calendars)
    stats.to_csv(ddir / "combo_stats.csv", index=False)
    per_year = (design.assign(year=pd.to_datetime(design["session_date"]).dt.year)
                .groupby(["combo", "year"]).size().unstack(fill_value=0))
    per_year = per_year.reindex(range(len(cdf)), fill_value=0)
    per_year.insert(0, "combo_id", cdf["combo_id"].to_numpy())
    per_year.to_csv(ddir / "trades_per_year.csv", index=False)
    summary = {"run_id": run_id, "menu_version": cfg["menu_version"], "combos": len(cdf),
               "design_period": [str(min(min(v) for v in calendars.values()).date()),
                                 str(design_end.date())],
               "design_trades": int(len(design)), "runtime_s": round(time.time() - t0, 1),
               "runtime_market_s": runtime,
               "config": Path(config_path or CONFIG).resolve().relative_to(ROOT).as_posix()}
    (root / "design_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    if ledger is not None:
        summary["ledger_rows"] = log_trials(ledger, cdf, design, calendars, cfg, run_id)
    return {"summary": summary, "stats": stats, "per_year": per_year, "out": root}


def daily_net(design: pd.DataFrame, combo: int, cal: list) -> pd.DataFrame:
    d = design[design["combo"] == combo].groupby("session_date")["net1"].sum()
    idx = pd.DatetimeIndex(cal)
    return pd.DataFrame({"session_date": idx, "net_pnl": d.reindex(idx, fill_value=0.0).to_numpy()})


def design_stats(design: pd.DataFrame, cdf: pd.DataFrame, calendars: dict) -> pd.DataFrame:
    g = design.groupby("combo")
    out = cdf[["combo_id", "market", "setup_variant", "trigger", "exit"]].copy()
    out["n_trades"] = g.size().reindex(out.index, fill_value=0).to_numpy()
    for k in ("gross", "net1"):
        out[f"{k}_sum"] = g[k].sum().reindex(out.index, fill_value=0.0).to_numpy()
    out["net2_sum"] = (g["gross"].sum() - g["c2"].sum()).reindex(out.index, fill_value=0.0).to_numpy()
    tv = out["market"].map({m: bt.market_tick_value(m) for m in out["market"].unique()}).to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        out["mean_gross_ticks"] = out["gross_sum"] / out["n_trades"] / tv
    out["long_share"] = g["side"].apply(lambda s: float((s > 0).mean())).reindex(out.index).to_numpy()
    return out


def log_trials(ledger: trials.Ledger, cdf: pd.DataFrame, design: pd.DataFrame, calendars: dict,
               cfg: dict, run_id: str) -> int:
    """One ledger row per combo (design partition statistics only)."""
    have = ledger.ids()
    commit, dirty = bt.git_state()
    commit += "-dirty" if dirty else ""
    rows = []
    by_combo = {c: g for c, g in design.groupby("combo")}
    for i, r in cdf.iterrows():
        tid = trials.safe_id(f"{cfg['family']}_{r['combo_id']}")
        if tid in have:
            continue
        g = by_combo.get(i, design.iloc[:0])
        cal = pd.DatetimeIndex(calendars[r["market"]])
        dn = g.groupby("session_date")["net1"].sum().reindex(cal, fill_value=0.0)
        daily = pd.DataFrame({"session_date": cal, "net_pnl": dn.to_numpy()})
        rows.append(ledger.record(
            trial_id=tid, script=SCRIPT, family=cfg["family"], variant=r["combo_id"],
            params={"setup_variant": r["setup_variant"], "trigger": r["trigger"], "exit": r["exit"],
                    "e1_horizon_min": horizon(cfg, r["market"], r["setup"]), "run_id": run_id},
            market=r["market"], daily=daily, n_trades=len(g), code_commit=commit, write=False,
            menu_version=cfg["menu_version"], partition="design"))
    ledger.append(rows)
    return len(rows)


# ---------------------------------------------------------------- design universe (Task 5)

RTH_MINUTES = 390          # 08:30 open to the 14:59 bar's close


def market_moves(table: pd.DataFrame) -> pd.DataFrame:
    """Per session: RTH move in points (14:59 close - 08:30 open, raw prices of
    one contract) and its minutes (0 when either bar is missing or the session
    is excluded). Used by PE v2's drift term."""
    ok = (~table["excluded"].astype(bool)) & np.isfinite(table["rth_close"]) & np.isfinite(table["open_0830"])
    return pd.DataFrame({"session_date": table["session_date"],
                         "move": np.where(ok, table["rth_close"] - table["open_0830"], 0.0),
                         "minutes": np.where(ok, RTH_MINUTES, 0)})


def write_market_moves(cfg: dict | None = None, menu: str = "v1", out_root: Path | None = None,
                       loader=None) -> Path:
    """Design-period market moves for every market (components.data.load: the
    seal applies) -> results/combos/<menu>/design/market_moves.parquet."""
    cfg = cfg or load_cfg()
    parts = []
    for m in cfg["markets"]:
        bars, sess = data.load(m, cfg["period"]["start"], cfg["design_end"], loader=loader)
        parts.append(market_moves(features.build(bars, sess, with_sigma=False)).assign(market=m))
    df = pd.concat(parts, ignore_index=True)
    seal.check_design_rows(df)
    p = (out_root or OUT) / menu / "design" / "market_moves.parquet"
    p.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(p, index=False)
    return p


# design looks: the stored (menu, markets) parts that make up each universe.
# D2 is POST-LOOK (menu v2 came from looking at D1); D3 is a new market.
LOOKS = {"D1": (("v1", ("es", "nq")),),
         "D2": (("v1", ("es", "nq")), ("v2", ("es", "nq"))),
         "D3": (("v2", ("zn",)),)}


def _load_part(root: Path, markets) -> tuple:
    """(combos, trades, calendar, market moves or None) of the given markets in
    one menu's design partition; trade combo numbers renumbered 0..C-1."""
    ddir = root / "design"
    cdf = pd.read_csv(root / "combos.csv")
    files = sorted(ddir.glob("trades_*.parquet"))
    if markets is None:
        markets = [p.stem.split("_", 1)[1] for p in files]
    keep = cdf["market"].isin(markets).to_numpy()
    new = np.full(len(cdf), -1)
    new[keep] = np.arange(keep.sum())
    tr = pd.concat([pd.read_parquet(ddir / f"trades_{m}.parquet") for m in sorted(markets)],
                   ignore_index=True)
    tr["combo"] = new[tr["combo"].to_numpy()]
    if (tr["combo"] < 0).any():
        raise ValueError(f"{root.name}: trades of a market outside {list(markets)}")
    cal = pd.read_parquet(ddir / "sessions.parquet")
    cal = cal[cal["market"].isin(markets)]
    mm = None
    if (ddir / "market_moves.parquet").exists():
        mm = pd.read_parquet(ddir / "market_moves.parquet")
        mm = mm[mm["market"].isin(markets)]
    return cdf[keep].reset_index(drop=True), tr, cal, mm


def load_design_universe(menu: str = "v1", out_root: Path | None = None) -> pr.Universe:
    """procedure.Universe over design partitions only, with each trade's side x
    holding minutes and the market moves (if written). `menu`: a menu folder
    (all its markets) or a look of LOOKS (its parts, combos stacked in order)."""
    parts = LOOKS.get(menu) or ((menu, None),)
    cdfs, trs, cals, mms, offset = [], [], [], [], 0
    for folder, markets in parts:
        cdf, tr, cal, mm = _load_part((out_root or OUT) / folder, markets)
        tr["combo"] += offset
        offset += len(cdf)
        cdfs.append(cdf)
        trs.append(tr)
        cals.append(cal)
        mms.append(mm)
    cdf = pd.concat(cdfs, ignore_index=True)
    if not cdf["combo_id"].is_unique:
        raise ValueError(f"{menu}: a combo is in more than one part")
    tr = pd.concat(trs, ignore_index=True)
    cal = pd.concat(cals, ignore_index=True).drop_duplicates()
    seal.check_design_rows(tr)
    seal.check_design_rows(cal)
    by_part = [c.groupby("market")["session_date"].apply(lambda d: tuple(sorted(d))) for c in cals]
    for m in cdf["market"].unique():
        if len({s[m] for s in by_part if m in s.index}) > 1:
            raise ValueError(f"{menu}: the parts disagree on the {m} session calendar")
    dates = np.array(sorted(set(pd.to_datetime(cal["session_date"]).to_numpy().astype("datetime64[D]"))))
    day = np.searchsorted(dates, pd.to_datetime(tr["session_date"]).to_numpy().astype("datetime64[D]"))
    tv = cdf["market"].map({m: bt.market_tick_value(m) for m in cdf["market"].unique()}).to_numpy()
    moves = minutes = None
    if all(x is not None for x in mms):
        mm = pd.concat(mms, ignore_index=True).drop_duplicates()
        if mm.duplicated(["market", "session_date"]).any():
            raise ValueError(f"{menu}: the parts disagree on the market moves")
        seal.check_design_rows(mm)
        moves, minutes = {}, {}
        for m, g in mm.groupby("market"):
            d = pd.to_datetime(g["session_date"]).to_numpy().astype("datetime64[D]")
            i = np.searchsorted(dates, d)
            ok = (i < len(dates)) & (dates[np.minimum(i, len(dates) - 1)] == d)
            moves[m], minutes[m] = np.zeros(len(dates)), np.zeros(len(dates))
            moves[m][i[ok]] = g["move"].to_numpy(float)[ok]
            minutes[m][i[ok]] = g["minutes"].to_numpy(float)[ok]
    sh = tr["side"].to_numpy(float) * (tr["exit"].to_numpy(float) - tr["entry"].to_numpy(float))
    return pr.Universe(dates, cdf[["combo_id", "cell", "exit", "market", "trigger"]], tv,
                       tr["combo"].to_numpy(), day, tr["entry"].to_numpy(), tr["exit"].to_numpy(),
                       tr["gross"].to_numpy(float), tr["c1"].to_numpy(float), tr["c2"].to_numpy(float),
                       sh=sh, side=tr["side"].to_numpy(float), moves=moves, minutes=minutes)


class _Replay:
    """Backtester Strategy that sends a combo's stored entries and flat signals."""

    def __new__(cls, trades: pd.DataFrame, limit: bool = False):
        from strategies.base import Signal, Strategy

        class Replay(Strategy):
            name, version = "combo_replay", "1"

            def __init__(self):
                self.entries = {int(r.sig_utc_min): r for r in trades.itertuples()}
                self.flats = {int(r.flat_sig_utc_min) for r in trades.itertuples() if r.flat_sig_utc_min >= 0}

            def on_bar(self, ctx):
                if ctx.ts_min in self.flats and ctx.pos_side != 0:
                    return Signal("flat")
                r = self.entries.get(ctx.ts_min)
                if r is not None and ctx.pos_side == 0:
                    terms = {"order_type": "limit", "limit_price": float(r.fill),
                             "expiry_bars": 1} if limit else {}
                    return Signal("buy" if r.side > 0 else "sell", 1, int(r.stop_ticks),
                                  None if r.target_ticks < 0 else int(r.target_ticks), **terms)
                return None
        return Replay()


def parity_check(n_per_market: int = 8, seed: int = 1, menu: str = "v1", cfg: dict | None = None,
                 out_root: Path | None = None) -> dict:
    """On real DESIGN data only (components.data.load, the seal applies):
    (1) recompute sampled combos from design bars alone and compare with the
    stored design partition (the one-pass run over all development data);
    (2) replay the non-E3 sampled combos through research/backtester.py and
    compare every trade."""
    cfg = cfg or load_cfg()
    root = (out_root or OUT) / menu
    cdf = pd.read_csv(root / "combos.csv")
    rng = np.random.default_rng(seed)
    ecfg = bt.default_engine_config()
    out = {"seed": seed, "markets": {}}
    for m in [m for m in cfg["markets"] if (cdf["market"] == m).any()]:
        pool = cdf.index[cdf["market"] == m].to_numpy()
        lim = pool[cdf.loc[pool, "trigger"].isin([t.code for t in T.LIMIT_TRIGGERS]).to_numpy()]
        rest = np.setdiff1d(pool, lim)
        if len(lim) and len(rest):          # half the sample from each limit trigger, the rest others
            per = max(1, n_per_market // 4)
            pick = np.concatenate([rng.choice(lim[cdf.loc[lim, "trigger"].to_numpy() == t.code], per,
                                              replace=False) for t in T.LIMIT_TRIGGERS
                                   if (cdf.loc[lim, "trigger"] == t.code).any()])
            pick = np.concatenate([pick, rng.choice(rest, n_per_market - len(pick), replace=False)])
        else:
            pick = rng.choice(pool, size=n_per_market, replace=False)
        bars, sess = data.load(m, cfg["period"]["start"], cfg["design_end"])
        S = build_market(bars, sess, m, cfg)
        tr = market_trades(S, m, cfg, {cdf.loc[i, "combo_id"]: int(i) for i in pick})
        stored = pd.read_parquet(root / "design" / f"trades_{m}.parquet")
        prep = bt.prepare(bars, sess, ecfg)
        spec = bt.research_contract(cfg["contracts"][m])
        res = []
        for i in pick:
            a = tr[tr["combo"] == i].reset_index(drop=True)
            b = stored[stored["combo"] == i].reset_index(drop=True)
            same = len(a) == len(b) and bool(np.allclose(a["net1"], b["net1"])) and \
                (a["entry_utc_min"].to_numpy() == b["entry_utc_min"].to_numpy()).all()
            row = {"combo_id": cdf.loc[i, "combo_id"], "trades": int(len(a)), "same_as_stored": bool(same)}
            if cdf.loc[i, "exit"].startswith("E3"):
                row["backtester"] = "n/a (E3 trailing stop)"
            else:
                limit = getattr(T.BY_CODE[cdf.loc[i, "trigger"]], "limit", False)
                r = bt.run_prepared(prep, _Replay(a, limit), spec, ecfg)
                t = r.trades
                epoch = pd.Timestamp(0, tz="UTC")
                ok = len(t) == len(a) and r.counters["ignored_signals"] == 0
                if ok and len(t):
                    ok = bool(((t["entry_utc"] - epoch) // pd.Timedelta(minutes=1)).to_numpy().tolist()
                              == a["entry_utc_min"].tolist()
                              and ((t["exit_utc"] - epoch) // pd.Timedelta(minutes=1)).to_numpy().tolist()
                              == a["exit_utc_min"].tolist()
                              and np.allclose(t["net_pnl"], a["net1"]))
                row["backtester"] = "identical" if ok else "DIFFERENT"
            res.append(row)
        out["markets"][m] = res
    out["all_ok"] = all(r["same_as_stored"] and r["backtester"] != "DIFFERENT"
                        for v in out["markets"].values() for r in v)
    (root / "design" / "parity.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", type=Path, default=CONFIG)
    ap.add_argument("--no-ledger", action="store_true")
    a = ap.parse_args(argv)
    cfg = load_cfg(a.config)
    led = None if a.no_ledger else trials.Ledger.at(ROOT)
    from research import combo_engine as engine    # as `python -m`, this file is __main__; the
    r = engine.run(cfg, ledger=led, log=lambda s: print(s, flush=True),    # sealed loader checks the module name
                   config_path=a.config)
    engine.write_market_moves(cfg, cfg["menu_version"])
    print(json.dumps(r["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
