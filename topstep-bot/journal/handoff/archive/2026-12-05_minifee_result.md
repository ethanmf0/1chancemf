# Result: break-even map, one-mini column (brief in review.md, 2026-12-05)

Run 20261205-201157_breakeven (synthetic, not a trial, no ledger rows). Report: journal/results/breakeven_edge_map.md.
Same shapes, spreads in index points, trade counts, random draws, null and rule variants; ES / NQ = 1 mini,
MES / MNQ = 10 micros. Round trip in ticks (1 tick/side + fees): MES 3.0, MNQ 4.4, ES 2.3, NQ 2.8.

E is net of costs, so at equal exposure the strategy side of a cell is the same for both. The fee acts only on
the zero-edge null and on the gross edge needed (net E + round trip).

Minimum net E per trade to beat the null p95 with the API fee (base rules, hardest of the 9 shape x spread cells):

| | 1 trade/day | 3/day | 6/day | against 10 micros |
|---|---|---|---|---|
| ES, ticks (index points) | 6.97 (1.74), 1 cell not reachable | 1.31 (0.33) | 0.41 (0.10) | same |
| NQ, ticks (index points) | 7.47 (1.87), 4 cells not reachable | 2.28 (0.57) | 0.72 (0.18) | same |

Cell by cell:
- ES: no difference in net E in any of the 26 comparable cells. Gross edge needed is 0.7 ticks (0.175 points)
  lower with the mini.
- NQ: net E differs in 5 of 21 comparable cells, all at spread 80 ticks: the mini needs 0.62 to 1.81 ticks MORE
  net, because its cheaper zero-edge null is harder to beat. Two further spread-80 cells sit at the grid floor
  (<= -2) for micros and above it for NQ. In the other 16 cells net E is equal and gross is 1.6 ticks (0.40
  points) lower with the mini. In gross terms one of the 5 cells is still worse for the mini (fat_tail 3/day
  spread 80: +0.21 ticks).
- The MES / MNQ cells are identical to run 20261204-180319_breakeven.

Limit: size is fixed at one mini. A mini moves in 10-micro steps, so sizing is coarser under the $2,000 trailing
drawdown; the map does not value the finer steps of micros.

Changed files: research/breakeven_map.py (ES / NQ, fees from config/contracts.yaml, mini section),
tests/test_breakeven_map.py (4 tests added), journal/results/breakeven_edge_map.md. The report's general
Findings bullets still describe the micro cells and say so.
NOT DONE: journal/strategy_results.xlsx was not refreshed (file open in Excel). Close it and run
python -m research.export_results; its Definitions tab then picks up the ES / NQ headlines.
Tests: full suite 599 passed before the run; after one added report line, the break-even and export tests passed.
