# Result: Step 6 brief (in progress)

## Task 1: real TopstepX fees - done (commit ee6cd41)

- config/contracts.yaml: fee_per_side ES/NQ 1.89, MES/MNQ 0.61 (round turn
  3.78 / 1.22), comments "TopstepX, verified 2026-12-02, article 8284213",
  `fees_verified: 2026-12-02` under `backtest`.
- research/backtester.py: EngineConfig.fees_verified read from config;
  summary `fees_unverified` = (fees_verified missing); summary warning line
  says "fees verified <date>" or "WARNING fees are VERIFY placeholders";
  journal row uses the same flag.
- tests/test_backtester.py: fee values test updated; new
  `test_fees_unverified_comes_from_config`; CLI test now expects verified.
  71 tests pass.
- Pre-done files committed as given (0b5cc79): config/topstep_50k.yaml,
  journal/handoff/archive/.

Dummy, seed 1, 2010-2022, real fees (journal rows, code_dirty = False):

NQ (MNQ): trades 3997 | win 36.7% | PF 0.75 | net -$10,294.34 (gross
-$5,418.00, fees $4,876.34, slippage $3,716.50) | max DD $10,423.08 |
worst day -$108.60.
ES (MES): trades 3659 | win 40.1% | PF 0.81 | net -$8,853.98 (gross
-$4,390.00, fees $4,463.98, slippage $8,960.00) | max DD $10,220.63 |
worst day -$162.38.

## Task 2: research/topstep_sim.py - plan shown, waiting for approval

No simulator code written yet.
