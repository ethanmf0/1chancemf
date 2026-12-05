# Data purchase proposal (2026-12-05). Nothing bought; waiting for owner approval.

## Proposal

**Buy ZN and 6E as volume-ranked continuous v.0 + v.1, ohlcv-1m, 2010-06-06..2026-11-28: $47.40.**

| # | Symbol | stype_in | Schema | Window | Quote $ | Billable size |
|---|---|---|---|---|---|---|
| 1 | ZN.v.0 | continuous | ohlcv-1m | 2010-06-06..2026-11-28 | 19.31 | 296 MB |
| 2 | ZN.v.1 | continuous | ohlcv-1m | 2010-06-06..2026-11-28 | 3.49 | 53 MB |
| 3 | 6E.v.0 | continuous | ohlcv-1m | 2010-06-06..2026-11-28 | 20.69 | 317 MB |
| 4 | 6E.v.1 | continuous | ohlcv-1m | 2010-06-06..2026-11-28 | 3.91 | 60 MB |
| | **Total** | | | | **47.40** | 727 MB |

Dataset GLBX.MDP3. Remaining credit: about $66, expiring about late May 2027 (owner's figure; this module
cannot read the balance). About $18.60 would be left. Please check the balance on the portal before approving.

Why these two: tradable on TopstepX (ZN $2.62 round turn; 6E $4.22, M6E $1.00; fees verified by the Build chat
2026-12-05, https://help.topstep.com/en/articles/8284213), both outside the ES/NQ group, and the brief's default.

## All quotes (2026-12-05, full window)

| Market | parent `.FUT` | v.0 | v.1 | v.0 + v.1 | Saving vs parent |
|---|---|---|---|---|---|
| ZN | 24.91 | 19.31 | 3.49 | 22.80 | 2.11 |
| 6E | 28.61 | 20.69 | 3.91 | 24.60 | 4.01 |
| GC | 58.53 | 20.87 | 9.18 | 30.04 | 28.49 |
| CL | 329.79 | 20.80 | 17.48 | 38.28 | 291.51 |

Source: `metadata.get_cost` and `metadata.get_billable_size` only (research/cost_quotes.py, mode `markets`; raw
answers: results/cost_quotes/20261205-164150_markets.json). Sums are made from the unrounded quotes. Quotes can
change before purchase.

## Pairs that fit about $66 (v.0 + v.1)

| Basket | Total $ | Left of $66 |
|---|---|---|
| ZN + 6E (proposed) | 47.40 | 18.60 |
| ZN + GC | 52.84 | 13.16 |
| 6E + GC | 54.64 | 11.36 |
| ZN + CL | 61.09 | 4.91 |
| 6E + CL | 62.88 | 3.12 |

No three markets fit: the cheapest three (ZN + 6E + GC) cost $77.44. GC + CL costs $68.33. Adding only GC.v.0
or CL.v.0 to ZN + 6E also exceeds $66 ($68.27 / $68.21).

## Which symbology matches our ES/NQ roll

- Our rule: roll to the next contract in the cycle after the first session in which its volume exceeds the
  current one (or forced before expiry); adj_offset from both contracts' prices on that session.
- `.v.0` is the closest single series, but it switches on the previous day's volume rank (Databento symbology
  docs read 2026-12-05, https://databento.com/docs/standards-and-conventions/symbology; the exact switch time is
  not documented). Its prices are unadjusted, so alone it cannot give our roll gap. `.c.0` ranks by calendar and
  does not match.
- With `.v.0` + `.v.1` we keep our own roll rule on the two highest-ranked contracts.

## Risks of v.0 + v.1 (not checkable from quotes)

1. If a third contract outranks the next one around a roll, the next contract is missing on the session our rule
   needs. Expected to be unlikely for ZN and 6E (quarterly); more plausible for GC and CL. Task 3 will check every
   roll for both contracts. A roll that fails would need extra data (more cost, new approval) or the market is
   reported as not buildable. Parent has no such risk: ZN + 6E parent is $53.52, $6.12 more, and also fits.
2. Our pipeline needs each contract's raw symbol (month and year) for expiry. Continuous requests are expected
   to be labelled by the requested symbol plus instrument_id, so Task 3 must map instrument_id to raw symbol
   through Databento's symbology service (documented as free; not tried here).

## Decision needed

Reply with the exact list and total you approve, for example: "approve ZN.v.0, ZN.v.1, 6E.v.0, 6E.v.1,
ohlcv-1m, 2010-06-06..2026-11-28, $47.40". Nothing is downloaded before that.
