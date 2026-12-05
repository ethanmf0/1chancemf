# Raw data inspection: ZN and 6E (2026-12-05)

Source: Databento GLBX.MDP3, ohlcv-1m, parent symbology, 2010-06-06..2026-11-27. Full reports:
data/interim/{zn,6e}/inspection_report.txt and data/processed/pipeline_report_{zn,6e}.txt (not in git).
Price examples in those reports stop at 2015-12-31; counts cover all rows.

## Purchase

| Market | Job | Quoted $ | Billed $ (job details) | Records |
|---|---|---|---|---|
| ZN.FUT | GLBX-20261205-RTH48NGHXW | 24.909 | 24.909 | 6,822,928 |
| 6E.FUT | GLBX-20261205-PP9DE9JYPK | 28.611 | 28.611 | 7,836,969 |
| Total | | 53.52 | 53.52 | |

Approved cap $56. Please confirm the charge and the remaining credit on the Databento portal. Ledger:
journal/data_purchases.json. File hashes match Databento's file list.

## Raw files

| | ZN | 6E |
|---|---|---|
| Internal bar problems (high/low/open/close/volume) | none | none |
| Duplicate / out-of-order timestamps per instrument | 0 / 0 | 0 / 0 |
| Degraded days (condition.json) | 36 | 36 |
| Outright one-minute moves over 1% (all years) | 1 | 3,937 |

The largest 6E moves listed before 2016 are around 2015-03-18, 2010-08-11 and 2015-08-24.

## Processed front month

| | ZN | 6E |
|---|---|---|
| Main file (to 2022-12-30): bars / sessions | 4,012,744 / 3,237 | 4,316,976 / 3,233 |
| Holdout file (2023+): bars / sessions | 1,296,337 / 1,011 | 1,364,081 / 1,011 |
| Rolls main / holdout | 51 / 16 | 51 / 15 |
| Roll reasons | 67 volume | 65 volume, 1 forced (2014-06, degraded days) |
| Excluded sessions | 46 | 46 |
| Design sessions (to 2015-12-31) / excluded | 1,454 / 11 | 1,454 / 11 |
| Design sessions, median RTH bars 08:30-14:59 | 389 of 390 | 390 of 390 |
| Design sessions with 380+ RTH bars | 94% | 92% |

## Things to know

1. **6E roll gaps are unreliable under the ES/NQ gap rule.** The rule takes new minus old at the last common
   minute of the decision session. 6E has off-market prints in the final minutes of some Fridays. Against the
   median of the last 60 common minutes, 5 of 23 design rolls differ by more than 10 M6E ticks (14, 56, 77, 77,
   109); 12 differ by more than 2. ZN: none above 2. adj_offset feeds indicators and prior-day levels, not P&L.
   NOT changed; owner decision needed before Task 4.
2. 6E traded on a 0.0001 grid through 2015 (no half-tick prices in the design period), the same as the M6E tick.
3. ZN rolls take effect around the first days of the contract month, when volume actually moves.
4. ZN's own closure calendar marks 353 of 1,454 design sessions as late open (30+ quiet minutes after 17:00,
   included in "late_open" and "late_open+early_close"). RTH coverage is not affected.
5. The manual 2014-12-30..2015-01-01 exclusion (taken from ES/NQ) is applied to ZN and 6E too.

## Sources for contract facts (seen through web search 2026-12-05; CME pages timed out when fetched directly)

- ZN tick $15.625: https://www.cmegroup.com/trading/interest-rates/basics-of-us-treasury-futures.html
- ZN last trading day, 7th business day before the last business day of the month:
  https://cftc.gov/filings/ptc/ptc122315cbotdcm001.pdf (search excerpt was cut off)
- 6E tick 0.00005 = $6.25 on EUR 125,000: https://cmegroup.com/markets/fx/g10.html
- M6E tick 0.0001 = $1.25 on EUR 12,500: https://cmegroup.com/trading/fx/e-micros/e-micro-euro_contractSpecs_futures.html
- 6E last trading day, 2nd business day before the 3rd Wednesday, 09:16 CT:
  https://www.cmegroup.com/cn-t/markets/fx/g10/euro-fx.contractSpecs.html
- Fees: https://help.topstep.com/en/articles/8284213 (verified by the Build chat 2026-12-05)
- ZN first notice / position day: no source retrieved; no rule depends on it.

## Addendum (2026-12-05, limit round Task 4)

- **6E is PARKED** (owner, check C review): bought and processed, but the front month has off-market
  (prior-settlement) prints around rolls. Revisit only with trade-level data that carries condition flags. The
  proposed filter F6E was not applied and is not counted as a trial.
- **Correction to point 2 above:** 6E does have half-M6E-tick prices in the design period: 1,616 of 1,883,747
  bars (open 104, high 767, low 833, close 124 values). By year: 2010 256, 2011 367, 2012 310, 2013 298, 2014 230,
  2015 155. They are rounded at load (open and close nearest, high up, low down). 2016+ was not counted (6E
  parked).
- **Correction to the table "Processed front month":** the files hold ZN 4,013,959 main / 1,296,424 holdout bars
  and 6E 4,311,180 / 1,360,984. The table's figures differ. The files had these counts before the rebuild below
  too. Likely cause (not verified): the table was written before the forced-roll backstops were changed.
- **Roll gap (owner decision B):** ZN and 6E now use the median of new minus old over the last 60 common minutes
  of the decision session. Rebuilt: only adj_offset, gap and gap_method changed. ZN design rolls: 14 of 23 gaps
  changed, at most 2 ticks; 2 of the 23 medians lie between two ticks.

