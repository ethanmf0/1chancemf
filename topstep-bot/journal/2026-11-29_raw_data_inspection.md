# 2026-11-29 - Raw data inspection (ES, NQ)

Script: research/inspect_raw.py (first version). No backtest, no strategy.
Input: data/raw/{es,nq}/glbx-mdp3-20100606-20261128.ohlcv-1m.csv.zst
(Databento GLBX.MDP3 ohlcv-1m, parent ES.FUT / NQ.FUT). SHA-256 matches
manifest; raw files unchanged. Output: data/interim/{es,nq}/.

- ES: 8,795,338 rows (71 outrights, 242 spreads). NQ: 7,411,643 rows
  (72 outrights, 173 spreads). 2010-06-06 22:00 -> 2026-11-27 18:14 UTC.
- No high<low, out-of-range open/close, zero volume, duplicates or
  out-of-order bars.
- Symbols use a 1-digit year and are reused each decade (ESU0 = 2010 and
  2020): key contracts on instrument_id, not symbol.
- Daily 15:15-15:30 CT gap 2010 to mid-2021 (old maintenance halt).
- Real outages: 2014-06-11..15 and 2014-09-22..26 (flagged degraded).
- 36 days flagged degraded in condition.json (identical for ES and NQ).
- NQ front month has many 1-4 minute gaps before 2018 (thin trading).
- 2023+ data counted only; prices not analysed beyond oddity checks.
