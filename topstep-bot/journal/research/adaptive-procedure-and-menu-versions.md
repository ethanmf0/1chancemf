# Adaptive selection procedures P1 and P1b, menu versioning and the 2016-2018 seal (2026-12-03)

Copied into the repo by the Build chat on 2026-12-04 from the claude.ai Project doc claude/adaptive-procedure-and-menu-versions.md (verbatim). The Project doc is the master; if they differ, ask the owner.

AMENDMENT 2026-12-04 (owner, before any real combo data): the persistence criterion PE in section 4.6 and the persistence half of CHECKPOINT C1 are replaced by PE v2. Full definition: the "Task 3 review" section of journal/handoff/review.md (archived later under journal/handoff/archive/). Null (i) and null (ii) are defined in research/proc_null.py and journal/handoff/result.md (Task 3). P1/P1b SELECTION is unchanged (still ranks on net Sharpe). The claude.ai Project copy of this document has the full amended text.

Research track CL, owner decisions of 2026-12-03 recorded (12:59 and 13:03 London), procedures P1 and P1b pre-registered. Research only. Stage 1 (setups only, 2010-06-07 to 2015-12-31) was run by the Build chat on 2026-12-03 and its result is in section 4.9; P1 and P1b themselves have not been run and are unchanged. No brief has been written; the Build chat queues the engine work after the current rounds.

## 1. Owner decisions (2026-12-03)

At 12:59:
1. Menu approved as menu v1. It is a living menu: components can be added, changed or dropped at any time on dev data, as long as every change and every test is logged and counted. The menu is versioned (v1, v2, ...).
2. The sign of each directional setup is read from the data. Both readings (H+ and H-) are stated up front.
3. Range-state setups S6-S8 are gates, tested on the lift in absolute forward move against the unchanged bar numbers.
4. The 30- and 60-minute rows stay (64 Stage 1 tests).
5. Disaster stop ES 24 / NQ 80 ticks and the 13:00 CT trigger cut-off are confirmed.
6. New direction: the goal is an adaptive system. What gets validated is the adaptation procedure, not one fixed combination. Walk-forward on dev (select on three years, trade the next), with the 2013-2018 out-of-sample result as the procedure's score. Only a passing procedure goes to the exam (2019-2022), adapting the same way. Every combination tried inside the procedure counts toward the test budget.

At 13:03:
7. Seal 2016-2018: YES. Design and tuning of the menu and of the procedure use only rounds R1-R3 (trade years 2013-2015). R4-R6 (trade years 2016-2018) run once, after menu v1 (or its latest version) and procedures P1 and P1b are frozen; that run is the inner exam. The seal is recorded in section 3 and in the idea log.
8. P1b is pre-registered now, alongside P1, before any data is run: identical to P1 except eligibility gross >= 1.5x round trip and t >= 2. Both are judged separately on the same criteria and both procedures are counted.
9. The menu document is relabelled menu v1 and the idea log updated now, so the documents agree. Done in the same step as this document.
10. Build note for the Build chat's brief: each combo has no in-window fitting, so backtest each combo once over dev and slice per year and window.

At 15:19 (report, not a decision): Stage 1 result received from the Build chat; logged in section 4.9, the menu document (section 8) and the idea log. Instruction with it: log it, and note for P1 that directional edge must come from triggers and that S7, S8 and S6 are usable gates.

## 2. Naming and versioning

- Menu v1 = the document claude/setup-trigger-exit-menu.md (repo copy: journal/research/setup-trigger-exit-menu.md), as approved on 2026-12-03. An earlier first draft of the library (7 setups, 6 triggers, 6 exits, built from partial reading) is retired and is not a menu version.
- Rules for changing the menu:
  - Any addition, change or removal creates a new version (v2, v3, ...) with a change-log row below: date, what changed, why, which data had been seen when the decision was made, and how many combinations it adds to or removes from the universe.
  - Dev data only. Validation 2019-2022 and holdout 2023+ are never used to change the menu.
  - Under the seal (section 3), decisions to change the menu may use rounds R1-R3 (years 2010-2015) and nothing later. Once the freeze in section 3 is declared, the menu does not change before the inner exam.
  - A change made after seeing a walk-forward result is marked "post-look". A post-look change makes the earlier result for the old version unusable as clean evidence for the new one. Since 2026-12-03 15:05 Stage 1 results exist, so any menu change from now on is post-look with respect to Stage 1.
  - Dropped components stay in the log and their tests stay counted.
- Procedures are versioned too. P1 and P1b are fixed below. Any change to a setting of either (including a change motivated by R1-R3 results) creates a new procedure (P2, P3, ...), is logged with its reason, and is counted as an additional procedure variant. Editing P1 or P1b in place is not allowed.
- Walk-forward looks are counted: each complete run of a procedure version on a menu version over rounds R1-R3 is one design look (D1, D2, ...). The single run over R4-R6 per frozen procedure is one inner-exam look (X1 for P1, X2 for P1b). The Stage 1 run is counted in its 64 tests, not as a design look.

### Change log

| Version | Date | Change | Data seen | Universe size |
|---|---|---|---|---|
| menu v1 | 2026-12-03 | Approved: S1-S8, T1-T7, E1-E6 | none at approval; Stage 1 (2010-2015) seen later the same day, no change made | 2,744 combinations (section 4) |

Procedure log: P1 and P1b pre-registered 2026-12-03, 13:03, no data seen. Neither has been run. Stage 1 (setups only) was seen 15:05-15:19 the same day; P1 and P1b were not edited.

## 3. The seal on 2016-2018 (owner decision, 2026-12-03 13:03)

What is sealed: all dev-period data from 2016-01-01 to 2018-12-31, in every form: returns, trade lists, per-year statistics, charts, summary numbers of anything that includes those years. Rounds R4, R5 and R6 trade 2016, 2017 and 2018; their training windows (2013-2015, 2014-2016, 2015-2017) include sealed years from R5 on.

What may be used for design and tuning: data from 2010-06-07 to 2015-12-31. This covers rounds R1-R3 (select on 2010-06-07 to 2012-12-31, trade 2013; select on 2011-2013, trade 2014; select on 2012-2014, trade 2015) and Stage 1 on setups (restricted to 2010-06-07 to 2015-12-31, year rule rescaled from 6 of 9 to 4 of 6 years, see the menu document). Stage 1 was run on exactly that window.

Freeze: menu (latest version) and procedures P1 and P1b are declared frozen in writing in this document with the date before the sealed run. After the freeze, no component, setting or criterion changes.

Inner exam: after the freeze, R4-R6 run once for P1 and once for P1b, on the full R1-R6 stream. Both are judged on the pass criteria in 4.6 using the full 2013-2018 out-of-sample stream. Each run is one look and is counted (X1, X2).

After the inner exam: the results are final for that frozen menu and procedure pair. They are not tuned against. If the pair fails and a redesign is wanted, the redesign counts as a new menu or procedure version, and 2016-2018 is recorded as burnt (it has been seen and is no longer clean); a second inner exam on it would be development, not an exam. Only the 2019-2022 exam is a clean test either way.

Engineering rule for the Build chat (so the seal holds in code, not just in intent): store the per-combo trade lists in two partitions, design (up to 2015-12-31) and sealed (2016-01-01 onward); the sealed partition is not opened, summarised or plotted by any script until a freeze flag is set in a config file by the owner. Indicator warm-up reads earlier data only. A single backtest pass over all dev data is fine as long as the sealed output is written to the sealed partition and not displayed.

## 4. Procedures P1 and P1b (pre-registered; every setting fixed before any run)

### 4.1 What is selected
A combination (combo) = setup variant x trigger x exit x market.
- Setup variants (14): S1-S5 each with reading H+ (trade direction = setup sign) and H- (opposite) = 10; gates S6, S7, S8 (trigger direction as defined) = 3; "no setup" (trigger alone) = 1.
- Triggers T1-T7 (7). Exits E1 plus the 13 Stage 3 variants (14). Markets ES, NQ (2).
- Universe U = 14 x 7 x 14 x 2 = 2,744 combos for menu v1.
- A combo with a directional setup trades a trigger event only if the trigger's direction equals the setup's chosen reading. Triggers are active from the setup's decision time to 13:00 CT, or from 09:00 CT for "no setup" and for gates decided at 08:30. One trade per level per session; flat by 15:00 CT; one position at a time; disaster stop ES 24 / NQ 80 ticks wherever the exit has no tighter stop.
- A cell = (setup variant, trigger, market). Within a cell only the best exit (by the ranking metric) is kept.

### 4.2 Walk-forward schedule (calendar years, rolling 3-year window, refit once a year)

| Round | Select on | Trade | Use |
|---|---|---|---|
| R1 | 2010-06-07 to 2012-12-31 (2.6 years) | 2013 | design |
| R2 | 2011-2013 | 2014 | design |
| R3 | 2012-2014 | 2015 | design |
| R4 | 2013-2015 | 2016 | sealed, inner exam |
| R5 | 2014-2016 | 2017 | sealed, inner exam |
| R6 | 2015-2017 | 2018 | sealed, inner exam |

No changes inside a trading year. The exam later uses the same rule: select on 2016-2018, trade 2019; 2017-2019, trade 2020; 2018-2020, trade 2021; 2019-2021, trade 2022. From R2 of the exam onward the training window contains validation years; each traded year is still unseen when selected. Nothing from 2023+ is ever used.

Design-phase scoring (R1-R3 only, 2013-2015, three years): used to debug the machinery and to decide whether a menu or procedure change is warranted, not as a pass test. Pass tests apply on the full six-year stream after the freeze (4.6).

### 4.3 Eligibility on the training window (all must hold; base cost = 1 tick per side plus fees)

| Rule | P1 | P1b |
|---|---|---|
| 1. Trades | >= 25 per year of window (R1: 65, others: 75) and >= 15 in each full calendar year (>= 8 in 2010) | same |
| 2. Mean gross per trade | >= 2.0x round-trip cost (MES 6 ticks, MNQ 8.8 ticks) | >= 1.5x round-trip cost (MES 4.5 ticks, MNQ 6.6 ticks) |
| 3. Net at 1 tick per side and at 2 ticks per side | both > 0 | both > 0 |
| 4. t-statistic of mean net per trade | >= 3.0 | >= 2.0 |
| 5. Year rule | net positive in at least 2 calendar years; net excluding the best year > 0; no single year > 50% of positive net | same |
| 6. Net excluding the best 5% of trades | > 0 | same |

Notes. Rule 4 for P1 is set against 2,744 correlated combos: the largest chance t among that many is about 3-3.5. P1b at t >= 2 will let chance combos through; that is its purpose (it tests whether the downstream null and persistence tests can still tell signal from noise) and its cost. For MES, rule 3 binds above 1.5x: at 2 ticks per side plus fees the round trip is about 5 ticks, so P1b's MES gross must be at least about 5 ticks. For MNQ, 1.5x (6.6 ticks) is above the 2-tick cost (about 6.4 ticks), so rule 2 binds.

### 4.4 Ranking and choice (both procedures)
- Metric: annualised (sqrt 252) Sharpe of daily net P&L for 1 micro per trade, zero on days without a trade, at base cost. Ties: higher t-statistic.
- Rank eligible cells by their best exit. Take the top N = 3 cells greedily, skipping a cell whose training-window daily P&L correlates > 0.7 with a cell already chosen.
- If fewer than 3 are eligible, trade fewer. If none, stand aside for the year. That is a valid outcome and is reported, not repaired.

### 4.5 Trading the selected cells (both procedures)
1 micro (MES or MNQ per the cell's market) per trade. One position at a time across the three cells; when signals coincide or arrive during a position, the higher-ranked cell takes it and the other signal is skipped. Costs 1 tick per side plus fees; the same stream is also re-costed at 2 ticks per side.

### 4.6 Score and pass criteria (fixed now; same for P1 and P1b), on the concatenated 2013-2018 out-of-sample stream after the freeze
- PA: net > 0 at 1 tick and at 2 ticks per side.
- PB: net positive in at least 4 of 6 years; net excluding the best year > 0; no year > 50% of positive net.
- PC: at least 150 out-of-sample trades (the 25-per-year G0 pace over 6 years).
- PD: out-of-sample net Sharpe above the 95th percentile of a random-selection null: 10,000 draws that, each year, pick the same number of cells as the procedure picked that year (zero if it stood aside) at random among cells meeting only eligibility rule 1, traded under the same rules. The null is built per procedure.
- PE: persistence: across all cells meeting rule 1, the Spearman rank correlation between training-window Sharpe and next-year Sharpe, pooled over the six rounds, is > 0 with a permutation p < 0.05. This tests the core assumption that past ranking predicts future performance. PE is the same number for P1 and P1b only if both use the same pool; it is computed once and shared.
- PF: Topstep simulator on the out-of-sample stream at 10 micros per trade: expected net per attempt > 0 and above the matched-random null 95th percentile (the exam's G5 definition). Sizing is a placeholder; the Build chat fixes the final rule.
- A procedure passes only if PA-PF all hold. P1 and P1b are judged separately; neither can rescue the other and no criterion is relaxed for the second.
- Report also: selected cells per year, stand-aside years, long/short split, correlation of the stream to long-only index returns, in-sample to out-of-sample Sharpe decay.
- Power warning: six years give a standard error of about 0.4 on an annual Sharpe, so only an out-of-sample Sharpe of roughly 0.8 or more is distinguishable from zero by itself. That is why PD and PE exist.

### 4.7 What goes to the exam (default, pre-stated)
A procedure that passes PA-PF goes to the exam (2019-2022), adapting the same way. If both pass, both go to the exam, and the exam's Bonferroni factor for repeated looks counts two procedures. If only one passes, only that one goes. Nothing goes to the exam without passing; the exam is never used to choose between procedures.

### 4.8 Counting
- Each menu version adds its full universe to the trial count: menu v1 = 2,744 combos, plus the 64 Stage 1 tests = 2,808 for this track. Stage 2 and Stage 3 as separate staged runs are no longer needed for the adaptive route; if run as diagnostics they add up to 120. The Stage 1 run on 2026-12-03 used 64 of the 2,808; the count does not change.
- Procedure variants counted: 2 (P1, P1b). Each future procedure (P2, ...) adds one. Design looks (D1, ...) and inner-exam looks (X1, X2) are counted separately.
- Pooled count if the Build chat wants one number: 112 dev grid combinations + 2 Q variations + 18 planned vm_idx dev runs + 2,808 = 2,940, plus 2 procedure variants. The 2,744 combos are highly correlated; the Build chat should estimate the effective number of independent trials (clustering the combo return matrix) for deflated Sharpe, and compute the probability of backtest overfitting by combinatorially symmetric cross-validation on the full combo matrix before any exam. Under the seal, the design-phase PBO uses 2010-2015 only; the sealed years enter PBO only after the freeze.
- Compute plan: each combo has no in-window fitting (its rules and parameters are fixed in the menu), so backtest each combo once over all dev data (2010-06-07 to 2018-12-31), store its trades, and slice per year and per window afterwards. About 2,744 backtests at roughly 4 seconds each, about 3 hours single-threaded, once per menu version. The rounds, the null and the permutation tests work on the stored trades. The portfolio priority rule (4.5) is applied afterwards as a conflict-resolution step. Stored trades go into the design and sealed partitions (section 3).

### 4.9 Stage 1 result and what it means for P1 and P1b (logged 2026-12-03 15:19)

Run 20261203-150549_stage1 (Build chat), 2010-06-07 to 2015-12-31, 64 tests, 12 pass, none directional. Summary as reported to me; the per-test table and overlap matrix are in the run output. Full result in the menu document, section 8. In short:
- S1-S5: no pass on ES or NQ. Largest directional effect 4.56 ticks (NQ S2 at +120 minutes, t 1.03).
- S7 wide overnight range: pass on NQ at all horizons (+11.8 to +22.2 ticks) and ES at +120 minutes and the close. S8 control: pass. S6 NR7: pass with a negative E (smaller moves after NR7: -8.95 ES, -21.7 NQ ticks to the close), volatility clustering. No test had a null pass share above 5%.

Note for P1 and P1b (requested): directional edge has to come from triggers; S6, S7 and S8 are usable gates (S6 as an anti-gate marking quiet days).

Consequences, none acted on:
- P1 and P1b are unchanged. The universe stays 2,744 combos. The 64 Stage 1 tests are counted whatever their outcome.
- 10 of the 14 setup variants (S1-S5 with H+ and H-) rest on setups that Stage 1 found carry no directional forward edge. That is 1,960 of the 2,744 combos. They add multiplicity to the random-selection null, PBO and the effective-trial estimate without Stage 1 support. The four remaining variants (S6, S7, S8, no setup) are 784 combos.
- Pruning S1-S5 would be a menu v2 change: post-look with respect to Stage 1, allowed on design data under the seal, counted, with a change-log row. I have not made it, for two reasons: Stage 1 tests the unconditional forward move after a setup, not a trigger-setup interaction (a setup can still sharpen a trigger's entries with no forward edge of its own); and the owner has not asked. If pruning is chosen, it shrinks the universe to 784 and the trial count by 1,960; the Stage 1 tests already run stay counted.
- Gates move the size of the move, not the direction. They help a combo only if its trigger has a directional edge, or by raising gross ticks per trade against fixed costs. S6-present combos (quiet days) should rank poorly for breakout-type triggers; the procedure will find that or not without help. An "NR7 absent" gate would be a menu v2 addition, post-look, not made.
- Power: Stage 1 on 5.6 years means directional effects below roughly 13 ticks at the NQ close could not be detected. Absence of a pass is not evidence of no effect smaller than that.

## 5. How P1 and P1b could fail

1. They stand aside. P1's rules 2-4 are demanding; with 2,744 combos at 3 years of data, zero or one eligible cell in most rounds is plausible. Then PC fails. That is the honest answer. P1b relaxes rules 2 and 4 to test exactly this; if P1 stands aside and P1b does not, the comparison is informative only if P1b passes PD and PE. Stage 1 (no directional setup edge) makes this more likely, since the only unconditional structure found is in range, not direction.
2. Selection noise. With thousands of combos the top Sharpe in any window is mostly luck. P1b is weaker than P1 here (t >= 2 passes many chance combos). PE is the direct test of whether ranking works.
3. Near-duplicate cells. Combos sharing trigger events produce nearly identical trades; the 0.7 correlation rule limits it, but effective N can still be 1-2.
4. Market drift masquerading as edge. 2013-2018 was a rising market; long-biased combos can rank well in every window and look persistent. Report beta and long/short split; a drift-driven pass is not accepted.
5. Cost model. 1 tick per side is optimistic for breakout triggers (T1, T3) filled into fast moves; the 2-tick stress is mandatory.
6. Regime lag. A three-year window reacts slowly; a regime that changes mid-year is carried into the next year unchanged.
7. Living-menu leakage, now bounded by the seal. Menu and procedure changes may use 2010-2015 only; the inner exam on 2016-2018 is clean only if nothing is changed after it. If the inner exam is used to justify a redesign, 2016-2018 is burnt and only the 2019-2022 exam remains clean. The walk-forward result is a screen; the exam is the only test that counts.
8. Design phase is short: R1-R3 gives three traded years (2013-2015, about 75 trades per year if a procedure trades at the G0 pace), too few to tune anything finer than "does the machinery work". Do not read design-phase performance as evidence.
9. Small out-of-sample sample: six years, probably a few hundred trades at most; large variance in all pass tests.
10. Topstep fit. Selected cells may have trade-level variance too large for a $2,000 trailing loss; PF checks this only at placeholder sizing.
11. Two procedures double the chance that one passes by luck. Counting both and the Bonferroni factor in the exam covers it; it is not covered by treating a pass of P1b alone as a result without noting that it needed the looser rule.

## 6. Open points

- Owner (default stated, change if wrong): both procedures that pass go to the exam together (4.7).
- Owner: prune the S1-S5 variants from the universe (menu v2, post-look) or keep them (default: keep, as 4.9 explains). Same question for an "NR7 absent" gate variant (default: not added).
- Stage 1 window: applied as 2010-06-07 to 2015-12-31, 4 of 6 years, and run on it. Closed unless the owner objects.
- Build chat: engine support for combos (setup state + trigger + exit), per-combo trade storage in design and sealed partitions with the freeze flag, portfolio conflict resolution, random-selection null, permutation tests, effective-trial estimate, PBO (design-phase on 2010-2015, full after the freeze).

## Log

- 2026-12-03 12:59: owner decisions recorded; menu v1 approved as living; Stage 1 design confirmed (64 tests); procedure P1 drafted, universe 2,744 combos, settings fixed, not run. No data looked at.
- 2026-12-03 13:03: seal on 2016-2018 adopted; P1b pre-registered; menu document relabelled menu v1; Stage 1 window and year rule adjusted to the seal. Build note on single backtest per combo added. No data looked at.
- 2026-12-03 15:19: Stage 1 result logged (12 of 64 pass, 0 directional; S7, S8, S6 gates). Note for P1 recorded: directional edge must come from triggers. P1, P1b and menu v1 unchanged; pruning and NR7-absent options listed as open, not acted on.
