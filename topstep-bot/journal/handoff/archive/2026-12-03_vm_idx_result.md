# Result: vm_idx gross/net pre-check — VERDICT: KILL

Run 20261203-120942_vm_idx, development data only (2010-06-07..2018-12-31).
Files: results/precheck/vm_idx/20261203-120942_vm_idx/ (summary.csv, yearly.csv, sessions.csv,
topstep.csv, report.txt). 18 rows (base costs) in journal/precheck_runs.csv, family vm_idx.

## What was built
- research/precheck_vm_idx.py (new): event study as planned. Cutoffs from bt.prepare (15:00 CT,
  early close minus 5 min), adj_offset asserted constant per session, k = 1 / mean(1/sigma),
  floor(x + 0.5) rounding, Topstep via ts.run_rolling (verdict) and ts.run_bootstrap on
  ts.make_paths (1000 paths, block 5, seed 1), timeout 60, horizon 120, DLL off, contracts=1 with
  exposure inside the $ series.
- tests/test_precheck_vm_idx.py (new): 22 tests. Full suite: 337 passed.
- No existing file changed.

## Sample
| | ES | NQ |
|---|---|---|
| sessions loaded / excluded | 2199 / 7 | 2199 / 7 |
| missing entry bar / >15-min gap | 10 / 0 | 10 / 21 |
| valid | 2182 | 2161 |
| common sample | 2011-06-27..2018-12-31, 1909 | 2011-06-28..2018-12-31, 1898 |
| k (frozen) | 0.007679 | 0.008546 |
| early-close exits / later 17:0x entry bar | 65 / 0 | 64 / 8 |

## Summary (base costs unless marked; $ per session; Topstep = expected net per attempt, Combine pass %)
| Mkt | Var | Cap | Held | Sharpe base | Sharpe stress | Mean $ | SD $ | Rolling net / pass | Bootstrap net / pass |
|---|---|---|---|---|---|---|---|---|---|
| ES | V0 | 1 | 1909 | -0.002 | -0.469 | -0.01 | 85.07 | -152 / 0.0% | -147 / 0.0% |
| ES | V0 | 2 | 1909 | -0.002 | -0.469 | -0.02 | 170.14 | -145 / 0.0% | -135 / 1.5% |
| ES | V0 | 4 | 1909 | -0.002 | -0.469 | -0.05 | 340.29 | -103 / 6.4% | -23 / 16.3% |
| ES | V1 | 1 | 1753 | -0.128 | -0.603 | -0.62 | 76.74 | -152 / 0.0% | -147 / 0.0% |
| ES | V1 | 2 | 1753 | +0.002 | -0.487 | +0.01 | 81.78 | -152 / 0.0% | -147 / 0.0% |
| ES | V1 | 4 | 1753 | +0.002 | -0.487 | +0.01 | 81.78 | -152 / 0.0% | -147 / 0.0% |
| ES | V2 | 1 | 1033 | -0.139 | -0.624 | -0.39 | 44.22 | -152 / 0.0% | -147 / 0.0% |
| ES | V2 | 2 | 1033 | +0.092 | -0.386 | +0.30 | 52.30 | -152 / 0.0% | -147 / 0.0% |
| ES | V2 | 4 | 1033 | +0.092 | -0.386 | +0.30 | 52.30 | -152 / 0.0% | -147 / 0.0% |
| NQ | V0 | 1 | 1898 | +0.178 | +0.012 | +1.07 | 95.87 | -154 / 0.0% | -146 / 0.0% |
| NQ | V0 | 2 | 1898 | +0.178 | +0.012 | +2.15 | 191.73 | -148 / 0.1% | -128 / 2.9% |
| NQ | V0 | 4 | 1898 | +0.178 | +0.012 | +4.29 | 383.46 | -92 / 10.6% | +36 / 23.1% |
| NQ | V1 | 1 | 1747 | +0.075 | -0.096 | +0.40 | 85.87 | -154 / 0.0% | -147 / 0.0% |
| NQ | V1 | 2 | 1747 | +0.182 | +0.009 | +1.05 | 91.53 | -154 / 0.0% | -146 / 0.0% |
| NQ | V1 | 4 | 1747 | +0.182 | +0.009 | +1.05 | 91.53 | -154 / 0.0% | -146 / 0.0% |
| NQ | V2 | 1 | 930 | +0.188 | +0.004 | +0.50 | 42.19 | -155 / 0.0% | -147 / 0.0% |
| NQ | V2 | 2 | 930 | +0.345 | +0.173 | +1.15 | 52.76 | -155 / 0.0% | -147 / 0.0% |
| NQ | V2 | 4 | 930 | +0.345 | +0.173 | +1.15 | 52.76 | -155 / 0.0% | -147 / 0.0% |

Caps 2 and 4 are identical for V1/V2: k/sigma averages 1.0 and never rounds above 2 in this
sample, so the cap of 4 never binds.

## Yearly net $ of each market's best V2 cell (V2 cap 2; cap 4 identical)
| Year | ES base | ES stress | NQ base | NQ stress |
|---|---|---|---|---|
| 2010 | - | - | - | - |
| 2011 (from 27/28 Jun) | -62 | -65 | +54 | +48 |
| 2012 | -55 | -560 | +262 | +72 |
| 2013 | +637 | +159 | +901 | +707 |
| 2014 | -882 | -1,197 | -288 | -411 |
| 2015 | -927 | -1,107 | -1,527 | -1,597 |
| 2016 | -997 | -1,379 | -914 | -1,079 |
| 2017 | +1,757 | +827 | +2,750 | +2,473 |
| 2018 | +1,106 | +896 | +935 | +880 |
Year rule (base): ES net without best year -1,180 (fail); NQ -577 (fail). Every one of the 36
cells fails the year rule.

## Cost drag, %/yr (annual cost $ / average notional), V0 at 1 contract
| Year | ES base | ES stress | NQ base | NQ stress |
|---|---|---|---|---|
| 2011 (half year) | 8.09 | 13.53 | 6.37 | 9.24 |
| 2012 | 13.85 | 23.17 | 10.69 | 15.50 |
| 2013 | 11.31 | 18.91 | 8.88 | 12.88 |
| 2014 | 9.43 | 15.77 | 7.05 | 10.22 |
| 2015 | 9.34 | 15.62 | 6.46 | 9.38 |
| 2016 | 9.19 | 15.37 | 6.28 | 9.11 |
| 2017 | 7.76 | 12.98 | 4.92 | 7.14 |
| 2018 | 6.93 | 11.59 | 4.06 | 5.89 |
Average entry price by year, ES: 1,223 / 1,375 / 1,638 / 1,925 / 2,055 / 2,088 / 2,443 / 2,748
(2011-2018); NQ: 2,266 / 2,638 / 3,036 / 3,844 / 4,430 / 4,562 / 5,751 / 7,002.

## Verdict: KILL (both kill conditions hold)
1. Sharpe steps: no (market, cap) has both V1 >= V0 + 0.1 and V2 >= V1 + 0.1.
   ES: V1 - V0 = -0.126 / +0.004 / +0.004 at caps 1/2/4. NQ: V1 - V0 = -0.103 / +0.004 / +0.004.
   (V2 does improve on V1 on NQ cap 2/4, +0.163, and ES cap 2/4, +0.090, but the V1 step fails.)
2. V2 expected net per attempt (rolling) <= 0 at every cap on both markets: -$152 (ES), -$155 (NQ).
   V2 passes the Combine in 0.0% of rolling starts and 0.0% of bootstrap paths: at 1-2 micros
   the daily P&L is too small to reach the $3,000 target in 60 sessions.
The only positive Topstep number in the run is NQ V0 cap 4 on the bootstrap (+$36, 23.1% pass),
which is the plain long baseline, not timing, and is -$92 on rolling starts.

## Notes
- The daily round trip (MES $3.72 base) roughly equals ES's average gross per session
  ($3.71 at 1 MES): the session-long long position earned its gross and paid it all to costs.
  Cost drag is 7-14%/yr on ES at base costs, larger than the index's yearly return in most years.
- V2 (sitting out high-vol sessions) does cut SD by 38% (ES) and 45% (NQ) versus V0 cap 1 and lifts NQ Sharpe to 0.345,
  but at this size it cannot pass a Combine, and every cell fails the year rule (2017 carries it).

## Known limits
- Long-only: much of any result is market beta; V0 is there to separate timing from beta.
- Daily round trip cost is large in 2010-2014 (ES ~1,150-2,000), smaller later; see cost drag.
- Evidence is monthly stock factors (Moreira and Muir 2017); daily ES/NQ may differ.
- k is calibrated on the whole dev sample (a scale constant only, frozen).
- min_intraday uses the bar low from the entry bar on, with costs charged up front (conservative).
