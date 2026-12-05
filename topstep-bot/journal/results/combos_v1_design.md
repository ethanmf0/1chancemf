# Combo engine, menu v1: design partition (verification round, Task 4)

Run `20261205-003223_combos_v1` (research/combo_engine.py, config/combos_v1.yaml). Everything below is from the
DESIGN partition only (2010-06-07 to 2015-12-31). Nothing about 2016-2018 is
reported here, not even counts; the sealed partition was written and not opened (research/seal.py).

## What ran
- 2,744 combos = 14 setup variants x 7 triggers (T1-T7) x 14 exits (E1 + 13 Stage 3 variants) x 2 markets
  (MES, MNQ; 1 micro per trade). Each combo backtested once over all development data with the backtester's
  fill rules (next-bar open, 1 tick slippage per side, fees $0.61 per side, stop first, target 1 tick
  through, flat 15:00 CT, no trade across a roll or a data gap > 15 minutes).
- Trades stored per market in `results/combos/v1/design/trades_<market>.parquet` and
  `results/combos/v1/sealed/trades_<market>.parquet` (write-only until `seal.frozen: true`).
- Runtime: 365 s for the whole pass (ES 219 s, NQ
  146 s), single-threaded; the procedures doc estimated about 3 hours.
- Trial ledger: 2,744 rows in journal/trials.csv (family combo_v1, menu_version v1, partition design; daily
  net series on the design calendar in results/trials/). The ledger got 4 new columns (menu_version,
  procedure, look_id, partition); older rows have them blank.
- Design trades: 2,083,914.

## Early-close rule corrected and Stage 1 re-run (owner decision 2026-12-05)
The session calendar flags every Friday of 2010-06 to 2012-12 as `closed_at_end` (the weekly close was
15:15 CT). The old rule (early close = closed_at_end) dropped those 123 Fridays (plus 3 other 15:15 closes)
from Stage 1 and made Monday's "prior full session" the Thursday. Now: early close = the session's forced
flat falls before 15:00 CT (components/features.early_close). Stage 1 was re-run under the corrected rule:
run `20261205-003039_stage1`, 64 new tests logged (the first run's 64 stay counted: 128 Stage 1 tests).
- Still 12 of 64 pass, 0 directional. S8 control passes (weakest NQ h60, t 5.07).
- Changes: ES S7 now passes only at the close (was +120 and the close); ES S8 now also passes at the close
  (still +120 as well). Everything else keeps its verdict.
- One test is now flagged "cannot separate from chance": NQ S6 at the close (null pass share 0.052 > 0.05;
  it still passes the bar).
- E1 horizons used (shortest passing horizon; the 14:59 close if none):

| setup | ES | NQ |
|---|---|---|
| S1-S5, no setup | 14:59 close | 14:59 close |
| S6 | 14:59 close | 14:59 close |
| S7 | 14:59 close (was +120 min under the old rule) | +30 min |
| S8 | +120 min | +60 min |

## Parity checks
- Synthetic (tests/test_combo_engine.py): every trade of a 147-combo test universe (3 setup variants x 7
  triggers x exits E1, two E2, E4, E5, both E6; 45 synthetic sessions) replayed through
  research/backtester.py is identical (entry and exit minute, prices, net, exit reason); stop, target,
  signal and cutoff exits all occur.
- Real design data (`results/combos/v1/design/parity.json`, 8 random combos per market): each combo
  recomputed from design bars alone equals the stored design partition from the one pass over all
  development data (so sealed bars do not change design trades), and the non-E3 combos replay identically
  through the backtester. E3 (a stop moved every bar) cannot be expressed as a backtester Signal; it uses the
  same bar rule and has hand-checked tests.

| combo | design trades | same as stored | backtester |
|---|---|---|---|
| es|none|T2|E6_30 | 1,944 | yes | identical |
| es|S4+|T5|E2_m1_r1.5 | 325 | yes | identical |
| es|S1+|T4|E2_m2_r1.5 | 2,107 | yes | identical |
| es|none|T2|E6_60 | 1,825 | yes | identical |
| es|S7|T4|E3_m3 | 711 | yes | n/a (E3 trailing stop) |
| es|S2+|T1|E2_m1_r1.5 | 672 | yes | identical |
| es|S6|T4|E4 | 644 | yes | identical |
| es|S4-|T1|E6_60 | 345 | yes | identical |
| nq|S6|T4|E5 | 358 | yes | identical |
| nq|S7|T6|E2_m1_r1.5 | 480 | yes | identical |
| nq|S3-|T5|E6_30 | 374 | yes | identical |
| nq|S1-|T2|E2_m2_r1.5 | 2,694 | yes | identical |
| nq|S4-|T5|E3_m4 | 363 | yes | n/a (E3 trailing stop) |
| nq|S5+|T7|E5 | 424 | yes | identical |
| nq|S8|T1|E3_m4 | 1,000 | yes | n/a (E3 trailing stop) |
| nq|S1+|T3|E3_m4 | 505 | yes | n/a (E3 trailing stop) |

## Trade counts (design partition)
Per combo: min 60, quartiles 274 / 485 / 821, max 15,891. No combo has zero
trades. 13 combos have fewer than 65 trades over 2010-06 to 2015 (the smallest eligibility rule-1 floor, R1);
125 combos have fewer than 15 trades in at least one full year 2011-2015.

All trades per year (both markets, all combos): 2010 145,516, 2011 402,711, 2012 336,604, 2013 350,435, 2014 405,591, 2015 443,057.

Median trades per combo per year, by market and trigger (2010 is June-December):

| market | trigger | 2010 | 2011 | 2012 | 2013 | 2014 | 2015 |
|---|---|---|---|---|---|---|---|
| es | T1 | 37 | 104 | 76 | 79 | 104 | 108 |
| es | T2 | 41 | 117 | 94 | 102 | 122 | 123 |
| es | T3 | 17 | 39 | 30 | 33 | 46 | 36 |
| es | T4 | 42 | 126 | 93 | 108 | 114 | 121 |
| es | T5 | 34 | 108 | 80 | 87 | 114 | 122 |
| es | T6 | 10 | 29 | 20 | 28 | 32 | 36 |
| es | T7 | 16 | 58 | 32 | 36 | 56 | 62 |
| nq | T1 | 50 | 124 | 101 | 106 | 130 | 132 |
| nq | T2 | 52 | 128 | 104 | 112 | 131 | 130 |
| nq | T3 | 23 | 43 | 41 | 44 | 49 | 43 |
| nq | T4 | 44 | 108 | 90 | 103 | 116 | 118 |
| nq | T5 | 32 | 116 | 94 | 96 | 117 | 111 |
| nq | T6 | 25 | 56 | 45 | 50 | 54 | 52 |
| nq | T7 | 34 | 79 | 66 | 68 | 90 | 97 |

Trades per combo by market and trigger (min, median, max over setup variants x exits):

| market | trigger | min | median | max |
|---|---|---|---|---|
| es | T1 | 220 | 505 | 2,579 |
| es | T2 | 238 | 608 | 3,171 |
| es | T3 | 85 | 205 | 1,240 |
| es | T4 | 236 | 604 | 6,265 |
| es | T5 | 64 | 542 | 15,098 |
| es | T6 | 60 | 152 | 888 |
| es | T7 | 135 | 257 | 1,396 |
| nq | T1 | 213 | 650 | 3,077 |
| nq | T2 | 221 | 664 | 3,148 |
| nq | T3 | 99 | 238 | 1,346 |
| nq | T4 | 218 | 603 | 5,208 |
| nq | T5 | 64 | 551 | 15,891 |
| nq | T6 | 149 | 281 | 1,553 |
| nq | T7 | 186 | 430 | 2,099 |

Median trades per combo by setup variant:

| setup_variant | es | nq |
|---|---|---|
| S1+ | 1,563 | 1,656 |
| S1- | 1,508 | 1,626 |
| S2+ | 425 | 431 |
| S2- | 410 | 430 |
| S3+ | 303 | 388 |
| S3- | 400 | 400 |
| S4+ | 212 | 378 |
| S4- | 340 | 384 |
| S5+ | 216 | 372 |
| S5- | 315 | 423 |
| S6 | 253 | 280 |
| S7 | 531 | 750 |
| S8 | 897 | 1,015 |
| none | 1,760 | 1,760 |

Median trades per combo by exit:

| exit | median trades |
|---|---|
| E1 | 388 |
| E2_m1_r1.5 | 668 |
| E2_m1_r2 | 647 |
| E2_m1.5_r1.5 | 544 |
| E2_m1.5_r2 | 529 |
| E2_m2_r1.5 | 474 |
| E2_m2_r2 | 463 |
| E3_m2 | 520 |
| E3_m3 | 436 |
| E3_m4 | 416 |
| E4 | 619 |
| E5 | 494 |
| E6_30 | 431 |
| E6_60 | 403 |

Exit reasons over all design trades: stop 50.5%, signal 19.1%, target 16.5%, cutoff 13.9%, stop_gap 0.0%.

Combos under 65 trades: es|S5+|T5|E1 (64), es|S5-|T6|E1 (60), es|S5-|T6|E2_m1.5_r1.5 (64), es|S5-|T6|E2_m1.5_r2 (63), es|S5-|T6|E2_m2_r1.5 (62), es|S5-|T6|E2_m2_r2 (62), es|S5-|T6|E3_m2 (63), es|S5-|T6|E3_m3 (60), es|S5-|T6|E3_m4 (60), es|S5-|T6|E5 (63), es|S5-|T6|E6_30 (60), es|S5-|T6|E6_60 (60), nq|S5+|T5|E1 (64).

Full tables: `results/combos/v1/design/combo_stats.csv` (per combo) and `trades_per_year.csv`.

## Readings used (config/combos_v1.yaml `readings`)
Approved a-e (horizon, level used up only by a traded event, windows, ATR5, T7 after any break) plus the
ones written down before the run: T1 previous close at or beyond the level; T2 approach from the other side;
T3 C20 of the 20 bars before the signal bar, median over 20 sessions with >= 15 values, every qualifying bar
an event; T4 a touch arms and a later bar fires once; T5 every bar beyond the 2-sd band is an event; T6 a
state machine with no timeout; every exit also carries the E1 time exit and the disaster stop; E2/E3 stop
distances rounded to ticks with ATR5 at the signal bar; E5 nearest level at least 1 tick away within ADR20;
E6 checked once at M minutes; the 2-tick cost re-costs the 1-tick trade.

## Things to look at
- T5 with tight E2 stops trades very often (up to 15,891 design trades for one combo, about 12 a
  day): after a stop-out the next stretched bar re-enters. That is the literal rule ("a bar closes at least
  2 sigma_V away"). If the intent was "first close beyond the band", that is a menu v2 change.
- Every exit ends at the E1 horizon too, so E3 trailing stops on NQ S7 (+30 min) and S8 (+60 min) have little
  room. The menu text does not say whether E2-E6 keep the E1 time exit; I applied it to all (E2 says so).
