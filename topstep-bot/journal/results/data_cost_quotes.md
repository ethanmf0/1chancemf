# Databento data-cost quotes (2026-12-04). Nothing bought.

Quotes from Databento `metadata.get_cost` and `metadata.get_billable_size` only (research/cost_quotes.py; raw
answers: results/cost_quotes/20261204-192836_all.json). Dataset GLBX.MDP3, parent symbology (`<ROOT>.FUT`,
stype_in=parent), the same form as our ES/NQ download. "Latest" = 2026-11-28, the end of our ES/NQ download.

Free-call check: Databento's metered-pricing page says "Access to metadata, symbology, and account management is
free." One probe call was made first (ES ohlcv-1m, 2018-06-01..02, quoted $0.0089); the owner confirmed on the
portal that it caused no charge before the rest were made.

Remaining credit: about $66, expiring about late May 2027 (owner's figure, not checked here).

## Quotes

| Data | Window | Cost $ | Billable size | Fits in $66 alone? |
|---|---|---|---|---|
| RTY ohlcv-1m | 2010-06-06..2018-12-31 | 1.72 | 26 MB | yes (see note 1) |
| RTY ohlcv-1m | 2010-06-06..2026-11-28 | 13.45 | 206 MB | yes |
| YM ohlcv-1m | 2010-06-06..2018-12-31 | 11.81 | 181 MB | yes |
| YM ohlcv-1m | 2010-06-06..2026-11-28 | 24.00 | 368 MB | yes |
| 6E ohlcv-1m | 2010-06-06..2018-12-31 | 14.00 | 215 MB | yes |
| 6E ohlcv-1m | 2010-06-06..2026-11-28 | 28.61 | 439 MB | yes |
| ZN ohlcv-1m | 2010-06-06..2018-12-31 | 12.35 | 189 MB | yes |
| ZN ohlcv-1m | 2010-06-06..2026-11-28 | 24.91 | 382 MB | yes |
| CL ohlcv-1m | 2010-06-06..2018-12-31 | 130.79 | 2,006 MB | NO |
| CL ohlcv-1m | 2010-06-06..2026-11-28 | 329.79 | 5,059 MB | NO |
| GC ohlcv-1m | 2010-06-06..2018-12-31 | 26.48 | 406 MB | yes |
| GC ohlcv-1m | 2010-06-06..2026-11-28 | 58.53 | 898 MB | yes (uses ~89%) |
| ES mbp-1 | 2018-06-01..2018-06-30 (1 month) | 9.67 | 5,766 MB | yes |

Combinations that fit (sums of the quotes above, before any price change):
- Development window only, RTY + YM + 6E + ZN: $39.88; plus GC: $66.36 (just over $66).
- Full window to latest, RTY + YM: $37.45; RTY + YM + ZN: $62.36.
- CL does not fit in any window.

Notes:
1. RTY on CME (E-mini Russell 2000) only started trading in mid-2017; before that the Russell futures traded on ICE,
   which is not in GLBX.MDP3. That is why the 2010-2018 RTY quote is so small: it covers about 1.5 years, not 8.5.
   (Date from general knowledge; not checked in this task.)
2. Parent symbology `<ROOT>.FUT` covers every contract under the root, including calendar spreads. That is probably
   why CL is so expensive (many actively traded months). A continuous-contract request (e.g. `CL.c.0`) would
   likely be much cheaper but was NOT quoted (not in the brief); it can be quoted for free if wanted.
3. An omitted `end` does NOT mean "latest": Databento then quotes only a short window from the start. A first run
   made that mistake (tiny quotes, and a 422 "None of the symbols could be resolved" for RTY); it was rerun with an
   explicit end. Both runs are in results/cost_quotes/.
4. Quotes are prices at 2026-12-04 and can change.

## Free official sources for economic release times

Not fetched in this task; listed for the owner to confirm before anything is built.

| Release | Official source | What it gives |
|---|---|---|
| CPI, PPI, Employment Situation (NFP), JOLTS, ECI | BLS release calendar, bls.gov/schedule (current year and yearly archive pages) | release date and time (usually 08:30 ET) |
| FOMC statements, minutes, press conferences | Federal Reserve, federalreserve.gov/monetarypolicy/fomccalendars.htm (current) and the FOMC historical materials pages | meeting dates; statement time stated on each statement |
| GDP, PCE / personal income | BEA release schedule, bea.gov/news/schedule | release date and time (usually 08:30 ET) |
| Historical release DATES for all of the above | St. Louis Fed FRED/ALFRED `release/dates` API (free key) | dates only, no times: times would come from the agency pages |

Plan to store (not created yet, needs owner approval): `config/events.yaml`

```yaml
# Scheduled US macro releases. Times in US/Eastern as published; code converts to UTC/CT.
source_checked: YYYY-MM-DD
events:
  - {date: 2015-01-09, time_et: "08:30", event: NFP,  source: "https://www.bls.gov/schedule/..."}
  - {date: 2015-01-28, time_et: "14:00", event: FOMC, source: "https://www.federalreserve.gov/..."}
```

Built by a small script from the agency pages (dates cross-checked against ALFRED), with a test that every row has
a source URL and a time, and that times convert correctly across daylight-saving changes. Use: a session filter or a
setup variant (would be a menu v2 change, counted).
