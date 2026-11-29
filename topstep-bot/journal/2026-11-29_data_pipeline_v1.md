# 2026-11-29 - Data pipeline v1.0.0 (Step 4)

Script: research/data_pipeline.py v1.0.0, settings config/sessions.yaml.
Output: data/processed/{es,nq}_1m_front[_holdout].parquet plus rolls,
sessions and meta files. Report: data/processed/pipeline_report.txt.
Raw source: Databento GLBX.MDP3 ohlcv-1m, ES.FUT and NQ.FUT parents.

- Main (sessions < 2023-01-01): ES 4,378,886 bars, NQ 4,204,750 bars,
  3,233 sessions each, 51 rolls each. Holdout written separately, not analysed.
- Roll: volume crossover, effective next session, never back; 0 forced rolls.
  Rolls take effect 2-4 calendar days before expiry (mostly Mon/Tue of
  expiry week).
- Roll bars look like ordinary session opens (median 52nd percentile of
  same-weekday opens after back-adjustment).
- 15:15 CT halt measured: last session 2021-06-25.
- 46 sessions excluded (condition.json degraded days + 2014-12-31 manual).
- Found: instrument_ids are reused by CME between a spread and an outright
  (never two outrights); pipeline now rejects an outright id with 2 symbols.
- Found: ESM6/NQM6 expired 2026-06-18 (Juneteenth); expiry uses the observed
  last trading day for holiday-shifted contracts.
- Open for Ethan: check inferred holidays / early closes against CME's
  calendar, especially holiday sessions from 2012-11 to 2014-04 that have no
  bars at all, and the 15:00 CT closes printed in the report.
