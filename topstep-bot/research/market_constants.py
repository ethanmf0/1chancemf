"""Per-market constants of menu v2, by rule (limit round, Task 4). Fixed before
any result of a new market was seen and written to config/combos_v2.yaml
(tests/test_menu_v2.py recomputes them).

  round trip     RT = round(2 + round-turn fee / tick value, 1) tradable ticks
                 (1 tick slippage per side + fees). Gives the registered MES 3.0
                 and MNQ 4.4.
  cost bars      Stage 1 and P1: 2 x RT; P1b: 1.5 x RT.
  disaster stop  round(24 x median ADR20 of the market (its ticks) / median
                 ADR20 of ES (ES ticks)) over 2010-06-07..2012-12-31, ADR20 as
                 the exits use it (components/intraday: mean RTH range of the
                 previous 20 full sessions).

    python -m research.market_constants zn
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from components import data, features
from research import backtester as bt

CONFIG = bt.ROOT / "config" / "combos_v2.yaml"
ADR_START, ADR_END = "2010-06-07", "2012-12-31"
ES_DISASTER_TICKS = 24
ADR_N = 20
BAR_MULTIPLE = {"P1": 2.0, "P1b": 1.5}


def load_cfg(path: Path | None = None) -> dict:
    with open(path or CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)


def round_trip_ticks(contract: str) -> float:
    c = bt.load_contract(contract)
    return round(2 + 2 * c.fee_per_side / c.tick_value, 1)


def new_market_bar(procedure: str, market: str, cfg: dict | None = None) -> float:
    cfg = cfg or load_cfg()
    return round(BAR_MULTIPLE[procedure] * float(cfg["cost_rt_ticks"][market]), 4)


def median_adr20(table: pd.DataFrame) -> float:
    """Median over the sessions of the table of ADR20 (ticks): the mean RTH
    range of the previous 20 FULL sessions; sessions without 20 are skipped."""
    full = table["full"].to_numpy(bool)
    rng = table["rth_range_ticks"].to_numpy(float)[full]
    adr = pd.Series(rng).rolling(ADR_N).mean().to_numpy()
    n_before = np.r_[0, np.cumsum(full)[:-1]]
    have = n_before >= ADR_N
    return float(np.median(adr[n_before[have] - 1]))


def disaster_stop(market: str, loader=None) -> dict:
    med = {}
    for m in ("es", market):
        bars, sess = data.load(m, ADR_START, ADR_END, loader=loader)
        med[m] = median_adr20(features.build(bars, sess, with_sigma=False))
    exact = ES_DISASTER_TICKS * med[market] / med["es"]
    return {"median_adr20_es": med["es"], f"median_adr20_{market}": med[market],
            "exact": exact, "ticks": int(round(exact))}


def main(markets) -> None:
    for m in markets:
        name = bt.tradable_contracts()[m]
        rt = round_trip_ticks(name)
        print(m, name, "RT", rt, "P1", 2 * rt, "P1b", 1.5 * rt, disaster_stop(m))


if __name__ == "__main__":
    main(sys.argv[1:] or ["zn"])
