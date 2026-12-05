# Break-even edge map (synthetic), run 20261205-201157_breakeven

SYNTHETIC trade streams, not market data and not a trial. Method and parameters: research/breakeven_map.py docstring; data: results/breakeven/20261205-201157_breakeven/.

Settings: 10 micros (ES / NQ: 1 mini = the same exposure), DLL off, 1000 bootstrap paths per stream (block 5, Combine timeout 60, XFA horizon 120 sessions), stream 1500 sessions, null 100 seeds (p95), API fee $14.50 per 30 days. Rules verified 2026-12-02.

E = net expectancy per trade in ticks, AFTER costs (1 tick/side + fees; round trip in ticks: MES 3, MNQ 4.4, ES 2.3, NQ 2.8). Every session trades N times. 'beats null' = the G5 definition: expected net/attempt > 0, > null p95 and pass % > null p95.

## Headline

- ES: net E per trade needed to beat the zero-edge null p95 with the API fee (base rules, hardest of the 9 shape x spread cells): 1/day 6.97 ticks (1 of 9 cells not reachable); 3/day 1.31 ticks; 6/day 0.41 ticks
- MES: net E per trade needed to beat the zero-edge null p95 with the API fee (base rules, hardest of the 9 shape x spread cells): 1/day 6.97 ticks (1 of 9 cells not reachable); 3/day 1.31 ticks; 6/day 0.41 ticks
- MNQ: net E per trade needed to beat the zero-edge null p95 with the API fee (base rules, hardest of the 9 shape x spread cells): 1/day 7.47 ticks (4 of 9 cells not reachable); 3/day 2.28 ticks; 6/day 0.72 ticks
- NQ: net E per trade needed to beat the zero-edge null p95 with the API fee (base rules, hardest of the 9 shape x spread cells): 1/day 7.47 ticks (4 of 9 cells not reachable); 3/day 2.28 ticks; 6/day 0.72 ticks

## One mini against ten micros (base rules, null p95 + API fee)

Same exposure, same synthetic draws; only the fee differs. Round trip in ticks (1 tick/side + fees, config/contracts.yaml: ES/NQ $3.78, MES/MNQ $1.22; https://help.topstep.com/en/articles/8284213, verified 2026-12-05): MES 3, MNQ 4.4, ES 2.3, NQ 2.8.

Net E is after costs, so the strategy side of a cell is identical for the mini and the ten micros; a net difference comes only from the zero-edge null, whose net per trade is minus the round trip. Gross = net E + round trip: what the signal itself must earn.

- ES against 10 MES: round trip 0.7 ticks (0.175 index points) lower. Net E needed differs in 0 of 26 comparable cells (from +0.00 to +0.00 ticks); where it does not, the gross edge needed is 0.7 ticks lower with the mini.
- NQ against 10 MNQ: round trip 1.6 ticks (0.400 index points) lower. Net E needed differs in 5 of 21 comparable cells (from +0.00 to +1.81 ticks); where it does not, the gross edge needed is 1.6 ticks lower with the mini.
  - The differing cells are all at spread 80 ticks; 2 more are at the grid floor for the micros and above it for the mini. A cheaper zero-edge null is harder to beat, so the mini's net bar rises there.

Sizing: a mini moves in 10-micro steps, so sizing is coarser under the $2,000 trailing drawdown (1 ES ~ 10 MES, 1 NQ ~ 10 MNQ). This map holds the size at one mini; it does not value the finer steps of micros.

| mini | shape | N/day | scale (ticks) | 10 micros: net E (ticks) | mini: net E (ticks) | mini: net E (index points) | mini - micros, net (ticks) | mini - micros, gross (ticks) |
|---|---|---|---|---|---|---|---|---|
| ES | symmetric | 1 | 6 | 5.88 | 5.88 | 1.470 | +0.00 | -0.70 |
| ES | symmetric | 1 | 12 | 2.84 | 2.84 | 0.710 | +0.00 | -0.70 |
| ES | symmetric | 1 | 24 | 2.31 | 2.31 | 0.578 | +0.00 | -0.70 |
| ES | symmetric | 3 | 6 | 0.78 | 0.78 | 0.195 | +0.00 | -0.70 |
| ES | symmetric | 3 | 12 | 0.62 | 0.62 | 0.155 | +0.00 | -0.70 |
| ES | symmetric | 3 | 24 | 0.19 | 0.19 | 0.048 | +0.00 | -0.70 |
| ES | symmetric | 6 | 6 | 0.41 | 0.41 | 0.102 | +0.00 | -0.70 |
| ES | symmetric | 6 | 12 | 0.25 | 0.25 | 0.062 | +0.00 | -0.70 |
| ES | symmetric | 6 | 24 | -0.56 | -0.56 | -0.140 | +0.00 | -0.70 |
| ES | skewed | 1 | 6 | 2.81 | 2.81 | 0.703 | +0.00 | -0.70 |
| ES | skewed | 1 | 12 | 2.19 | 2.19 | 0.547 | +0.00 | -0.70 |
| ES | skewed | 1 | 24 | 1.41 | 1.41 | 0.352 | +0.00 | -0.70 |
| ES | skewed | 3 | 6 | 0.78 | 0.78 | 0.195 | +0.00 | -0.70 |
| ES | skewed | 3 | 12 | 0.47 | 0.47 | 0.117 | +0.00 | -0.70 |
| ES | skewed | 3 | 24 | -0.72 | -0.72 | -0.180 | +0.00 | -0.70 |
| ES | skewed | 6 | 6 | 0.31 | 0.31 | 0.077 | +0.00 | -0.70 |
| ES | skewed | 6 | 12 | 0.16 | 0.16 | 0.040 | +0.00 | -0.70 |
| ES | skewed | 6 | 24 | -0.47 | -0.47 | -0.117 | +0.00 | -0.70 |
| ES | fat_tail | 1 | 6 | > max | > max | n/a | n/a | n/a |
| ES | fat_tail | 1 | 12 | 6.97 | 6.97 | 1.742 | +0.00 | -0.70 |
| ES | fat_tail | 1 | 24 | 3.38 | 3.38 | 0.845 | +0.00 | -0.70 |
| ES | fat_tail | 3 | 6 | 1.31 | 1.31 | 0.328 | +0.00 | -0.70 |
| ES | fat_tail | 3 | 12 | 0.78 | 0.78 | 0.195 | +0.00 | -0.70 |
| ES | fat_tail | 3 | 24 | -0.28 | -0.28 | -0.070 | +0.00 | -0.70 |
| ES | fat_tail | 6 | 6 | 0.38 | 0.38 | 0.095 | +0.00 | -0.70 |
| ES | fat_tail | 6 | 12 | 0.12 | 0.12 | 0.030 | +0.00 | -0.70 |
| ES | fat_tail | 6 | 24 | -0.59 | -0.59 | -0.147 | +0.00 | -0.70 |
| NQ | symmetric | 1 | 20 | > max | > max | n/a | n/a | n/a |
| NQ | symmetric | 1 | 40 | 7.47 | 7.47 | 1.867 | +0.00 | -1.60 |
| NQ | symmetric | 1 | 80 | 1.69 | 1.69 | 0.422 | +0.00 | -1.60 |
| NQ | symmetric | 3 | 20 | 1.72 | 1.72 | 0.430 | +0.00 | -1.60 |
| NQ | symmetric | 3 | 40 | 1.44 | 1.44 | 0.360 | +0.00 | -1.60 |
| NQ | symmetric | 3 | 80 | -1.12 | -0.50 | -0.125 | +0.62 | -0.98 |
| NQ | symmetric | 6 | 20 | 0.72 | 0.72 | 0.180 | +0.00 | -1.60 |
| NQ | symmetric | 6 | 40 | -0.25 | -0.25 | -0.062 | +0.00 | -1.60 |
| NQ | symmetric | 6 | 80 | -1.16 | -0.16 | -0.040 | +1.00 | -0.60 |
| NQ | skewed | 1 | 20 | 6.09 | 6.09 | 1.522 | +0.00 | -1.60 |
| NQ | skewed | 1 | 40 | 4.50 | 4.50 | 1.125 | +0.00 | -1.60 |
| NQ | skewed | 1 | 80 | 1.12 | 1.94 | 0.485 | +0.82 | -0.78 |
| NQ | skewed | 3 | 20 | 1.78 | 1.78 | 0.445 | +0.00 | -1.60 |
| NQ | skewed | 3 | 40 | 0.56 | 0.56 | 0.140 | +0.00 | -1.60 |
| NQ | skewed | 3 | 80 | -0.09 | 0.88 | 0.220 | +0.97 | -0.63 |
| NQ | skewed | 6 | 20 | 0.53 | 0.53 | 0.133 | +0.00 | -1.60 |
| NQ | skewed | 6 | 40 | -0.69 | -0.69 | -0.172 | +0.00 | -1.60 |
| NQ | skewed | 6 | 80 | <= -2.00 | -1.78 | -0.445 | n/a | n/a |
| NQ | fat_tail | 1 | 20 | > max | > max | n/a | n/a | n/a |
| NQ | fat_tail | 1 | 40 | > max | > max | n/a | n/a | n/a |
| NQ | fat_tail | 1 | 80 | > max | > max | n/a | n/a | n/a |
| NQ | fat_tail | 3 | 20 | 2.28 | 2.28 | 0.570 | +0.00 | -1.60 |
| NQ | fat_tail | 3 | 40 | 1.12 | 1.12 | 0.280 | +0.00 | -1.60 |
| NQ | fat_tail | 3 | 80 | -1.56 | 0.25 | 0.062 | +1.81 | +0.21 |
| NQ | fat_tail | 6 | 20 | 0.53 | 0.53 | 0.133 | +0.00 | -1.60 |
| NQ | fat_tail | 6 | 40 | -0.06 | -0.06 | -0.015 | +0.00 | -1.60 |
| NQ | fat_tail | 6 | 80 | <= -2.00 | -0.94 | -0.235 | n/a | n/a |

## Minimum net E per trade (ticks), base rules

Columns: >0 = expected net per attempt > 0; null = also beats the null p95 (G5); +API = with the $14.50/month API fee; Sharpe = annualised daily Sharpe at that E.

| market | shape | N/day | scale | E >0 | E >0 +API | E null | E null +API | Sharpe at null +API |
|---|---|---|---|---|---|---|---|---|
| MES | symmetric | 1 | 6 | 5.88 | 5.88 | 5.88 | 5.88 | 15.56 |
| MES | symmetric | 1 | 12 | 2.62 | 2.84 | 2.62 | 2.84 | 3.76 |
| MES | symmetric | 1 | 24 | 2.12 | 2.31 | 2.12 | 2.31 | 1.53 |
| MES | symmetric | 3 | 6 | 0.72 | 0.78 | 0.72 | 0.78 | 3.55 |
| MES | symmetric | 3 | 12 | 0.53 | 0.62 | 0.53 | 0.62 | 1.41 |
| MES | symmetric | 3 | 24 | -0.12 | 0.19 | -0.12 | 0.19 | 0.22 |
| MES | symmetric | 6 | 6 | 0.38 | 0.41 | 0.38 | 0.41 | 2.67 |
| MES | symmetric | 6 | 12 | 0.09 | 0.25 | 0.09 | 0.25 | 0.80 |
| MES | symmetric | 6 | 24 | -0.69 | -0.56 | -0.69 | -0.56 | -0.89 |
| MES | skewed | 1 | 6 | 2.72 | 2.81 | 2.72 | 2.81 | 7.28 |
| MES | skewed | 1 | 12 | 2.06 | 2.19 | 2.06 | 2.19 | 2.90 |
| MES | skewed | 1 | 24 | 1.06 | 1.41 | 1.06 | 1.41 | 0.95 |
| MES | skewed | 3 | 6 | 0.69 | 0.78 | 0.69 | 0.78 | 3.55 |
| MES | skewed | 3 | 12 | 0.38 | 0.47 | 0.38 | 0.47 | 1.10 |
| MES | skewed | 3 | 24 | -0.78 | -0.72 | -0.78 | -0.72 | -0.81 |
| MES | skewed | 6 | 6 | 0.28 | 0.31 | 0.28 | 0.31 | 2.03 |
| MES | skewed | 6 | 12 | 0.06 | 0.16 | 0.06 | 0.16 | 0.50 |
| MES | skewed | 6 | 24 | -0.50 | -0.47 | -0.50 | -0.47 | -0.77 |
| MES | fat_tail | 1 | 6 | > max | > max | > max | > max | n/a |
| MES | fat_tail | 1 | 12 | 6.97 | 6.97 | 6.97 | 6.97 | 9.68 |
| MES | fat_tail | 1 | 24 | 3.38 | 3.38 | 3.38 | 3.38 | 2.26 |
| MES | fat_tail | 3 | 6 | 1.31 | 1.31 | 1.31 | 1.31 | 5.98 |
| MES | fat_tail | 3 | 12 | 0.66 | 0.78 | 0.66 | 0.78 | 1.78 |
| MES | fat_tail | 3 | 24 | -0.44 | -0.28 | -0.44 | -0.28 | -0.32 |
| MES | fat_tail | 6 | 6 | 0.31 | 0.38 | 0.31 | 0.38 | 2.41 |
| MES | fat_tail | 6 | 12 | 0.09 | 0.12 | 0.09 | 0.12 | 0.41 |
| MES | fat_tail | 6 | 24 | -0.69 | -0.59 | -0.69 | -0.59 | -1.01 |
| MNQ | symmetric | 1 | 20 | > max | > max | > max | > max | n/a |
| MNQ | symmetric | 1 | 40 | 6.97 | 7.47 | 6.97 | 7.47 | 2.96 |
| MNQ | symmetric | 1 | 80 | -0.41 | 1.69 | -0.41 | 1.69 | 0.34 |
| MNQ | symmetric | 3 | 20 | 1.53 | 1.72 | 1.53 | 1.72 | 2.38 |
| MNQ | symmetric | 3 | 40 | 1.25 | 1.44 | 1.25 | 1.44 | 1.00 |
| MNQ | symmetric | 3 | 80 | -1.38 | -1.12 | -1.12 | -1.12 | -0.38 |
| MNQ | symmetric | 6 | 20 | 0.62 | 0.72 | 0.62 | 0.72 | 1.44 |
| MNQ | symmetric | 6 | 40 | -0.53 | -0.25 | -0.53 | -0.25 | -0.23 |
| MNQ | symmetric | 6 | 80 | -1.25 | -1.16 | -1.25 | -1.16 | -0.56 |
| MNQ | skewed | 1 | 20 | 5.91 | 6.09 | 5.91 | 6.09 | 4.84 |
| MNQ | skewed | 1 | 40 | 4.16 | 4.50 | 4.16 | 4.50 | 1.78 |
| MNQ | skewed | 1 | 80 | 0.09 | 1.12 | 1.12 | 1.12 | 0.22 |
| MNQ | skewed | 3 | 20 | 1.59 | 1.78 | 1.59 | 1.78 | 2.42 |
| MNQ | skewed | 3 | 40 | 0.25 | 0.56 | 0.25 | 0.56 | 0.39 |
| MNQ | skewed | 3 | 80 | -1.19 | -0.62 | -0.09 | -0.09 | -0.03 |
| MNQ | skewed | 6 | 20 | 0.41 | 0.53 | 0.41 | 0.53 | 1.03 |
| MNQ | skewed | 6 | 40 | -0.88 | -0.69 | -0.88 | -0.69 | -0.65 |
| MNQ | skewed | 6 | 80 | <= -2.00 | <= -2.00 | <= -2.00 | <= -2.00 | -1.00 |
| MNQ | fat_tail | 1 | 20 | > max | > max | > max | > max | n/a |
| MNQ | fat_tail | 1 | 40 | > max | > max | > max | > max | n/a |
| MNQ | fat_tail | 1 | 80 | > max | > max | > max | > max | n/a |
| MNQ | fat_tail | 3 | 20 | 1.94 | 2.28 | 1.94 | 2.28 | 3.09 |
| MNQ | fat_tail | 3 | 40 | 0.94 | 1.12 | 0.94 | 1.12 | 0.71 |
| MNQ | fat_tail | 3 | 80 | <= -2.00 | -1.56 | <= -2.00 | -1.56 | -0.53 |
| MNQ | fat_tail | 6 | 20 | 0.44 | 0.53 | 0.44 | 0.53 | 1.03 |
| MNQ | fat_tail | 6 | 40 | -0.25 | -0.06 | -0.25 | -0.06 | -0.06 |
| MNQ | fat_tail | 6 | 80 | <= -2.00 | <= -2.00 | <= -2.00 | <= -2.00 | -0.97 |
| ES | symmetric | 1 | 6 | 5.88 | 5.88 | 5.88 | 5.88 | 15.56 |
| ES | symmetric | 1 | 12 | 2.62 | 2.84 | 2.62 | 2.84 | 3.76 |
| ES | symmetric | 1 | 24 | 2.12 | 2.31 | 2.12 | 2.31 | 1.53 |
| ES | symmetric | 3 | 6 | 0.72 | 0.78 | 0.72 | 0.78 | 3.55 |
| ES | symmetric | 3 | 12 | 0.53 | 0.62 | 0.53 | 0.62 | 1.41 |
| ES | symmetric | 3 | 24 | -0.12 | 0.19 | -0.12 | 0.19 | 0.22 |
| ES | symmetric | 6 | 6 | 0.38 | 0.41 | 0.38 | 0.41 | 2.67 |
| ES | symmetric | 6 | 12 | 0.09 | 0.25 | 0.09 | 0.25 | 0.80 |
| ES | symmetric | 6 | 24 | -0.69 | -0.56 | -0.69 | -0.56 | -0.89 |
| ES | skewed | 1 | 6 | 2.72 | 2.81 | 2.72 | 2.81 | 7.28 |
| ES | skewed | 1 | 12 | 2.06 | 2.19 | 2.06 | 2.19 | 2.90 |
| ES | skewed | 1 | 24 | 1.06 | 1.41 | 1.06 | 1.41 | 0.95 |
| ES | skewed | 3 | 6 | 0.69 | 0.78 | 0.69 | 0.78 | 3.55 |
| ES | skewed | 3 | 12 | 0.38 | 0.47 | 0.38 | 0.47 | 1.10 |
| ES | skewed | 3 | 24 | -0.78 | -0.72 | -0.78 | -0.72 | -0.81 |
| ES | skewed | 6 | 6 | 0.28 | 0.31 | 0.28 | 0.31 | 2.03 |
| ES | skewed | 6 | 12 | 0.06 | 0.16 | 0.06 | 0.16 | 0.50 |
| ES | skewed | 6 | 24 | -0.50 | -0.47 | -0.50 | -0.47 | -0.77 |
| ES | fat_tail | 1 | 6 | > max | > max | > max | > max | n/a |
| ES | fat_tail | 1 | 12 | 6.97 | 6.97 | 6.97 | 6.97 | 9.68 |
| ES | fat_tail | 1 | 24 | 3.38 | 3.38 | 3.38 | 3.38 | 2.26 |
| ES | fat_tail | 3 | 6 | 1.31 | 1.31 | 1.31 | 1.31 | 5.98 |
| ES | fat_tail | 3 | 12 | 0.66 | 0.78 | 0.66 | 0.78 | 1.78 |
| ES | fat_tail | 3 | 24 | -0.44 | -0.28 | -0.44 | -0.28 | -0.32 |
| ES | fat_tail | 6 | 6 | 0.31 | 0.38 | 0.31 | 0.38 | 2.41 |
| ES | fat_tail | 6 | 12 | 0.09 | 0.12 | 0.09 | 0.12 | 0.41 |
| ES | fat_tail | 6 | 24 | -0.69 | -0.59 | -0.69 | -0.59 | -1.01 |
| NQ | symmetric | 1 | 20 | > max | > max | > max | > max | n/a |
| NQ | symmetric | 1 | 40 | 6.97 | 7.47 | 6.97 | 7.47 | 2.96 |
| NQ | symmetric | 1 | 80 | -0.41 | 1.69 | -0.41 | 1.69 | 0.34 |
| NQ | symmetric | 3 | 20 | 1.53 | 1.72 | 1.53 | 1.72 | 2.38 |
| NQ | symmetric | 3 | 40 | 1.25 | 1.44 | 1.25 | 1.44 | 1.00 |
| NQ | symmetric | 3 | 80 | -1.38 | -1.12 | -0.50 | -0.50 | -0.17 |
| NQ | symmetric | 6 | 20 | 0.62 | 0.72 | 0.62 | 0.72 | 1.44 |
| NQ | symmetric | 6 | 40 | -0.53 | -0.25 | -0.53 | -0.25 | -0.23 |
| NQ | symmetric | 6 | 80 | -1.25 | -1.16 | -0.16 | -0.16 | -0.08 |
| NQ | skewed | 1 | 20 | 5.91 | 6.09 | 5.91 | 6.09 | 4.84 |
| NQ | skewed | 1 | 40 | 4.16 | 4.50 | 4.16 | 4.50 | 1.78 |
| NQ | skewed | 1 | 80 | 0.09 | 1.12 | 1.94 | 1.94 | 0.38 |
| NQ | skewed | 3 | 20 | 1.59 | 1.78 | 1.59 | 1.78 | 2.42 |
| NQ | skewed | 3 | 40 | 0.25 | 0.56 | 0.25 | 0.56 | 0.39 |
| NQ | skewed | 3 | 80 | -1.19 | -0.62 | 0.88 | 0.88 | 0.30 |
| NQ | skewed | 6 | 20 | 0.41 | 0.53 | 0.41 | 0.53 | 1.03 |
| NQ | skewed | 6 | 40 | -0.88 | -0.69 | -0.88 | -0.69 | -0.65 |
| NQ | skewed | 6 | 80 | <= -2.00 | <= -2.00 | -1.78 | -1.78 | -0.89 |
| NQ | fat_tail | 1 | 20 | > max | > max | > max | > max | n/a |
| NQ | fat_tail | 1 | 40 | > max | > max | > max | > max | n/a |
| NQ | fat_tail | 1 | 80 | > max | > max | > max | > max | n/a |
| NQ | fat_tail | 3 | 20 | 1.94 | 2.28 | 1.94 | 2.28 | 3.09 |
| NQ | fat_tail | 3 | 40 | 0.94 | 1.12 | 0.94 | 1.12 | 0.71 |
| NQ | fat_tail | 3 | 80 | <= -2.00 | -1.56 | 0.25 | 0.25 | 0.09 |
| NQ | fat_tail | 6 | 20 | 0.44 | 0.53 | 0.44 | 0.53 | 1.03 |
| NQ | fat_tail | 6 | 40 | -0.25 | -0.06 | -0.25 | -0.06 | -0.06 |
| NQ | fat_tail | 6 | 80 | <= -2.00 | <= -2.00 | -0.94 | -0.94 | -0.46 |

## Effect of the rules: E null +API under each variant (ticks)

Same random draws in every variant, so differences are the rule alone.

| market | shape | N/day | scale | base | consistency off | trailing off |
|---|---|---|---|---|---|---|
| MES | symmetric | 1 | 6 | 5.88 | 5.88 | 5.88 |
| MES | symmetric | 1 | 12 | 2.84 | 2.84 | 2.84 |
| MES | symmetric | 1 | 24 | 2.31 | 2.31 | 2.25 |
| MES | symmetric | 3 | 6 | 0.78 | 0.78 | 0.78 |
| MES | symmetric | 3 | 12 | 0.62 | 0.62 | 0.62 |
| MES | symmetric | 3 | 24 | 0.19 | 0.19 | -0.12 |
| MES | symmetric | 6 | 6 | 0.41 | 0.41 | 0.41 |
| MES | symmetric | 6 | 12 | 0.25 | 0.25 | 0.22 |
| MES | symmetric | 6 | 24 | -0.56 | -0.50 | -0.84 |
| MES | skewed | 1 | 6 | 2.81 | 2.81 | 2.81 |
| MES | skewed | 1 | 12 | 2.19 | 2.19 | 2.19 |
| MES | skewed | 1 | 24 | 1.41 | 1.41 | 1.41 |
| MES | skewed | 3 | 6 | 0.78 | 0.78 | 0.78 |
| MES | skewed | 3 | 12 | 0.47 | 0.47 | 0.47 |
| MES | skewed | 3 | 24 | -0.72 | -0.72 | -0.66 |
| MES | skewed | 6 | 6 | 0.31 | 0.31 | 0.31 |
| MES | skewed | 6 | 12 | 0.16 | 0.16 | 0.16 |
| MES | skewed | 6 | 24 | -0.47 | -0.47 | -0.75 |
| MES | fat_tail | 1 | 6 | > max | > max | > max |
| MES | fat_tail | 1 | 12 | 6.97 | 6.97 | 6.97 |
| MES | fat_tail | 1 | 24 | 3.38 | 3.38 | 3.38 |
| MES | fat_tail | 3 | 6 | 1.31 | 1.31 | 1.31 |
| MES | fat_tail | 3 | 12 | 0.78 | 0.78 | 0.78 |
| MES | fat_tail | 3 | 24 | -0.28 | -0.28 | -0.25 |
| MES | fat_tail | 6 | 6 | 0.38 | 0.38 | 0.38 |
| MES | fat_tail | 6 | 12 | 0.12 | 0.12 | 0.09 |
| MES | fat_tail | 6 | 24 | -0.59 | -0.59 | -0.75 |
| MNQ | symmetric | 1 | 20 | > max | > max | > max |
| MNQ | symmetric | 1 | 40 | 7.47 | 7.47 | 7.47 |
| MNQ | symmetric | 1 | 80 | 1.69 | 1.69 | 0.47 |
| MNQ | symmetric | 3 | 20 | 1.72 | 1.72 | 1.72 |
| MNQ | symmetric | 3 | 40 | 1.44 | 1.44 | 1.50 |
| MNQ | symmetric | 3 | 80 | -1.12 | -1.12 | -1.12 |
| MNQ | symmetric | 6 | 20 | 0.72 | 0.72 | 0.72 |
| MNQ | symmetric | 6 | 40 | -0.25 | -0.25 | -0.62 |
| MNQ | symmetric | 6 | 80 | -1.16 | -0.66 | <= -2.00 |
| MNQ | skewed | 1 | 20 | 6.09 | 6.09 | 6.09 |
| MNQ | skewed | 1 | 40 | 4.50 | 4.50 | 4.50 |
| MNQ | skewed | 1 | 80 | 1.12 | 1.12 | 0.50 |
| MNQ | skewed | 3 | 20 | 1.78 | 1.78 | 1.78 |
| MNQ | skewed | 3 | 40 | 0.56 | 0.56 | 0.47 |
| MNQ | skewed | 3 | 80 | -0.09 | -0.09 | -0.72 |
| MNQ | skewed | 6 | 20 | 0.53 | 0.53 | 0.56 |
| MNQ | skewed | 6 | 40 | -0.69 | -0.69 | -0.88 |
| MNQ | skewed | 6 | 80 | <= -2.00 | <= -2.00 | <= -2.00 |
| MNQ | fat_tail | 1 | 20 | > max | > max | > max |
| MNQ | fat_tail | 1 | 40 | > max | > max | > max |
| MNQ | fat_tail | 1 | 80 | > max | > max | > max |
| MNQ | fat_tail | 3 | 20 | 2.28 | 2.28 | 2.28 |
| MNQ | fat_tail | 3 | 40 | 1.12 | 1.12 | 1.28 |
| MNQ | fat_tail | 3 | 80 | -1.56 | -1.56 | <= -2.00 |
| MNQ | fat_tail | 6 | 20 | 0.53 | 0.53 | 0.59 |
| MNQ | fat_tail | 6 | 40 | -0.06 | -0.06 | 0.19 |
| MNQ | fat_tail | 6 | 80 | <= -2.00 | <= -2.00 | <= -2.00 |
| ES | symmetric | 1 | 6 | 5.88 | 5.88 | 5.88 |
| ES | symmetric | 1 | 12 | 2.84 | 2.84 | 2.84 |
| ES | symmetric | 1 | 24 | 2.31 | 2.31 | 2.25 |
| ES | symmetric | 3 | 6 | 0.78 | 0.78 | 0.78 |
| ES | symmetric | 3 | 12 | 0.62 | 0.62 | 0.62 |
| ES | symmetric | 3 | 24 | 0.19 | 0.19 | -0.12 |
| ES | symmetric | 6 | 6 | 0.41 | 0.41 | 0.41 |
| ES | symmetric | 6 | 12 | 0.25 | 0.25 | 0.22 |
| ES | symmetric | 6 | 24 | -0.56 | -0.50 | -0.84 |
| ES | skewed | 1 | 6 | 2.81 | 2.81 | 2.81 |
| ES | skewed | 1 | 12 | 2.19 | 2.19 | 2.19 |
| ES | skewed | 1 | 24 | 1.41 | 1.41 | 1.41 |
| ES | skewed | 3 | 6 | 0.78 | 0.78 | 0.78 |
| ES | skewed | 3 | 12 | 0.47 | 0.47 | 0.47 |
| ES | skewed | 3 | 24 | -0.72 | -0.72 | -0.66 |
| ES | skewed | 6 | 6 | 0.31 | 0.31 | 0.31 |
| ES | skewed | 6 | 12 | 0.16 | 0.16 | 0.16 |
| ES | skewed | 6 | 24 | -0.47 | -0.47 | -0.75 |
| ES | fat_tail | 1 | 6 | > max | > max | > max |
| ES | fat_tail | 1 | 12 | 6.97 | 6.97 | 6.97 |
| ES | fat_tail | 1 | 24 | 3.38 | 3.38 | 3.38 |
| ES | fat_tail | 3 | 6 | 1.31 | 1.31 | 1.31 |
| ES | fat_tail | 3 | 12 | 0.78 | 0.78 | 0.78 |
| ES | fat_tail | 3 | 24 | -0.28 | -0.28 | -0.25 |
| ES | fat_tail | 6 | 6 | 0.38 | 0.38 | 0.38 |
| ES | fat_tail | 6 | 12 | 0.12 | 0.12 | 0.09 |
| ES | fat_tail | 6 | 24 | -0.59 | -0.59 | -0.75 |
| NQ | symmetric | 1 | 20 | > max | > max | > max |
| NQ | symmetric | 1 | 40 | 7.47 | 7.47 | 7.47 |
| NQ | symmetric | 1 | 80 | 1.69 | 1.69 | 0.47 |
| NQ | symmetric | 3 | 20 | 1.72 | 1.72 | 1.72 |
| NQ | symmetric | 3 | 40 | 1.44 | 1.44 | 1.50 |
| NQ | symmetric | 3 | 80 | -0.50 | -0.50 | 0.34 |
| NQ | symmetric | 6 | 20 | 0.72 | 0.72 | 0.72 |
| NQ | symmetric | 6 | 40 | -0.25 | -0.25 | -0.62 |
| NQ | symmetric | 6 | 80 | -0.16 | -0.16 | -1.03 |
| NQ | skewed | 1 | 20 | 6.09 | 6.09 | 6.09 |
| NQ | skewed | 1 | 40 | 4.50 | 4.50 | 4.50 |
| NQ | skewed | 1 | 80 | 1.94 | 1.94 | 2.03 |
| NQ | skewed | 3 | 20 | 1.78 | 1.78 | 1.78 |
| NQ | skewed | 3 | 40 | 0.56 | 0.56 | 0.47 |
| NQ | skewed | 3 | 80 | 0.88 | 0.91 | 0.00 |
| NQ | skewed | 6 | 20 | 0.53 | 0.53 | 0.56 |
| NQ | skewed | 6 | 40 | -0.69 | -0.69 | -0.88 |
| NQ | skewed | 6 | 80 | -1.78 | -0.41 | -1.38 |
| NQ | fat_tail | 1 | 20 | > max | > max | > max |
| NQ | fat_tail | 1 | 40 | > max | > max | > max |
| NQ | fat_tail | 1 | 80 | > max | > max | > max |
| NQ | fat_tail | 3 | 20 | 2.28 | 2.28 | 2.28 |
| NQ | fat_tail | 3 | 40 | 1.12 | 1.12 | 1.28 |
| NQ | fat_tail | 3 | 80 | 0.25 | 0.25 | -0.53 |
| NQ | fat_tail | 6 | 20 | 0.53 | 0.53 | 0.59 |
| NQ | fat_tail | 6 | 40 | -0.06 | -0.06 | 0.19 |
| NQ | fat_tail | 6 | 80 | -0.94 | -0.94 | -1.00 |

## Zero-edge null: expected net per attempt (base rules, no API fee)

Null = gross edge 0 (net = minus the round trip). Cells where even the null's p95 is above $0: 12 of 108 (MNQ symmetric N=3 s=80; MNQ skewed N=1 s=80; MNQ skewed N=3 s=80; MNQ fat_tail N=3 s=80; MNQ fat_tail N=6 s=80; NQ symmetric N=3 s=80; NQ symmetric N=6 s=80; NQ skewed N=1 s=80; NQ skewed N=3 s=80; NQ skewed N=6 s=80; NQ fat_tail N=3 s=80; NQ fat_tail N=6 s=80).


## Findings

- There is no single break-even number. The minimum E depends strongly on trades per day and on the per-trade spread; the headline gives the range per trade frequency.
- The bullets below were written from the micro cells (run 20261204-180319_breakeven).
- 1 trade a day at 10 micros is often too little P&L per day, for two reasons (E = 8 ticks figures from grid.csv): (a) the XFA payout rule: a winning day needs net >= $150. MES fat_tail scale 6 passes 100% of Combines but 0% of XFAs pay; MNQ symmetric and fat_tail scale 20 and MNQ fat_tail scale 40 also pay 0%. (b) the Combine timeout: on MNQ, 8 ticks x $0.50 x 10 = $40 a day, so $3,000 takes about 75 sessions against a 60-session limit; MNQ 1/day pass rates are 23-48% even at E = 8 (MNQ fat_tail scale 80 pays out in 77% of XFAs but still loses on the pass rate). These cells show '> max'.
- High variance is a lottery: losses per attempt are capped at the fees, payouts are not, so for large spreads and many trades a day (mostly MNQ scale 80) the expected net per attempt is positive even with NEGATIVE net E per trade, and the zero-edge null's p95 is above $0. 'Expected net per attempt > 0' alone is therefore not evidence of edge; the G5 null comparison is what carries the information, and it binds only in those cells.
- Consistency rule (55%): almost no effect at these settings; switching it off changes the break-even only in high-variance cells (table above), by under 0.6 tick.
- Trailing drawdown: no change or under 0.4 tick in most cells; the largest effects are in high-variance MNQ cells (scale 80), where a static floor lowers the break-even by about 0.6-1.2 ticks. In six cells a static floor is slightly worse (up to 0.25 tick); not investigated.

## Notes

- Every session trades exactly N times; real strategies skip days, which lowers the per-day edge and raises the per-trade E needed.
- Intraday low is conservative (every trade first goes to its full loss).
- Unpaid XFA balance at the horizon counts as $0 (as topstep_sim).
- '> max' = not reached inside the E grid (-2.0..8.0 ticks).
- Expected net per attempt vs E for every cell: grid.csv. Null p95 per cell: null.csv.
