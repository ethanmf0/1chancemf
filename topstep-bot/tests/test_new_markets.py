"""ZN and 6E (limit round, Task 3): expiry rules, per-market settings,
contract values, and the same loader guards and seal as ES/NQ."""
import pandas as pd
import pytest

from components import data
from research import backtester as bt
from research import data_pipeline as dp
from research import seal


@pytest.mark.parametrize("rule,year,month,want", [
    ("ust_note", 2012, 3, "2012-03-21"), ("ust_note", 2020, 6, "2020-06-19"),
    ("fx", 2012, 3, "2012-03-19"), ("fx", 2020, 6, "2020-06-15"), ("fx", 2015, 12, "2015-12-14"),
    ("third_friday", 2020, 9, "2020-09-18")])
def test_nominal_expiry(rule, year, month, want):
    assert dp.nominal_expiry(year, month, rule) == pd.Timestamp(want)


def test_decode_expiry_with_a_numeric_root_and_a_decade_wrap():
    seen = pd.Timestamp("2019-06-01", tz="UTC")
    assert dp.decode_expiry("6EM0", "6E", seen, "fx") == pd.Timestamp("2020-06-15")
    assert dp.decode_expiry("ZNH9", "ZN", seen, "ust_note") == dp.nominal_expiry(2029, 3, "ust_note")
    with pytest.raises(ValueError):
        dp.nominal_expiry(2020, 3, "nope")


def test_es_nq_settings_are_the_unchanged_defaults():
    base = dp.Config.load()
    assert dp.Config.load(market="es") == base == dp.Config.load(market="nq")
    assert (base.roll_months, base.force_bdays, base.expiry_rule) == ("HMUZ", 2, "third_friday")
    assert base.halt_last_session == pd.Timestamp("2021-06-25")


def test_new_market_settings():
    zn, fx = dp.Config.load(market="zn"), dp.Config.load(market="6e")
    assert (zn.force_bdays, zn.expiry_rule) == (11, "ust_note")
    assert (fx.force_bdays, fx.expiry_rule) == (0, "fx")
    assert zn.halt_last_session < pd.Timestamp("2010-01-01")      # no 15:15 equity halt
    assert zn.holdout_start == fx.holdout_start == pd.Timestamp("2023-01-01")


@pytest.mark.parametrize("name,tick_value,round_turn", [("ZN", 15.625, 2.62), ("6E", 6.25, 4.22), ("M6E", 1.25, 1.00)])
def test_contract_values(name, tick_value, round_turn):
    c = bt.load_contract(name)
    assert c.tick_value == pytest.approx(tick_value) and 2 * c.fee_per_side == pytest.approx(round_turn)


def test_configured_markets():
    assert bt.markets() == ("es", "nq", "zn", "6e")
    assert bt.tradable_contracts() == {"es": "MES", "nq": "MNQ", "zn": "ZN", "6e": "M6E"}
    with pytest.raises(ValueError, match="market"):
        bt.load_market("gc")


@pytest.mark.parametrize("market", ["zn", "6e"])
def test_the_seal_and_the_holdout_guard_new_markets(market):
    def never(*a):
        raise AssertionError("loader must not be reached")
    for start, end in (("2016-01-01", "2016-12-31"), ("2010-06-07", None), ("2015-01-01", "2019-06-30")):
        with pytest.raises(seal.SealError):
            data.load(market, start, end, loader=never)
    with pytest.raises(bt.HoldoutError):
        bt.load_market(market, "2022-01-01", "2023-06-30")
    with pytest.raises(seal.SealError):
        data.load_dev_for_sealed_write(market)


@pytest.mark.parametrize("market", ["zn", "6e"])
def test_processed_files_split_at_the_holdout_and_load_in_design(market):
    if not (bt.PROCESSED / f"{market}_1m_front.parquet").exists():
        pytest.skip("processed data not available")
    bars, sessions = data.load(market, "2010-06-07", "2010-12-31")
    assert len(bars) > 50_000 and bars["session_date"].max() <= pd.Timestamp("2010-12-31")
    rolls = pd.read_parquet(bt.PROCESSED / f"{market}_rolls.parquet")
    assert (rolls["effective_session"] < pd.Timestamp("2023-01-01")).all() and rolls["gap"].notna().all()
