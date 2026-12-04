# Setup / trigger / exit component menu, menu v1 (APPROVED 2026-12-03 as a living menu; written before any data was looked at)

Copied into the repo by the Build chat on 2026-12-04 from the claude.ai Project doc claude/setup-trigger-exit-menu.md (verbatim). The Project doc is the master; if they differ, ask the owner.

Research track CL alongside vm_idx. Research only: nothing is built, and no data has been looked at for this track.

Naming: this document is menu v1. The first draft of this library (7 setups, 6 triggers, 6 exits) was built from about 20 pages of each book with no outside search; it is retired, was never approved, and is not a menu version. Menu versions start here: v1 = this document as approved on 2026-12-03. The menu is living: components can be added, changed or dropped on development data at any time, as long as every change and every test is logged and counted. Each change creates a new version (v2, v3, ...) with a row in the change log in claude/adaptive-procedure-and-menu-versions.md. The seal on 2016-2018 (section 12) limits which data may be used to decide such changes.

Rules carried over from the project: entry from 17:00 CT, flat by 15:00 CT, one position at a time, every entry has a stop in ticks, micros (MES/MNQ), data is ES/NQ 1-minute OHLCV only, development data 2010-06-07 to 2018-12-31 only (validation 2019-2022 and holdout 2023+ untouched). Inside development data, 2016-2018 is sealed (section 12). No reversed or continuation versions of failed families A (market intraday momentum), B (timely opening range breakout) or M (large-gap reversal) unless an independent, pre-stated published reason exists. Sources whose sample reaches 2019 or later are used as hypothesis sources only: no parameter in this menu is taken from them. Every test below is logged and counted.

## 1. What was read and searched

Books (full text was extracted with pdftotext, so everything is searchable; this is what was actually read, not skimmed):
- Aziz, "Advanced Techniques in Day Trading": read in full the opening range breakout strategy and its rules, the Fallen Angel and ABCD strategy introductions, and the trade-management section (scaling out, break-even stops, never widening a stop). The VWAP strategy section was keyword-scanned only. Stock-selection, platform and psychology chapters were not read. The book is built for individual stocks ("stocks in play"), not index futures.
- Trader Dale, "Order Flow Trading Setups": read the take-profit, stop-loss and volume-profile setups #1 and #2 sections in full. The footprint, delta and imbalance setups were identified but not studied in detail, because they cannot be computed from our data.
- Insignia, "Short-Term Futures Trading Secrets": chapters 1-10 (1-8 in the first round, 9-10 in this round: Keltner channel logic and putting the rules together).
- None of the three books contains a backtest with costs. Every claim in them is grade D (anecdote).

Outside search (this round): 19 web searches, 11 papers or pages fetched in full or in part, and 4 pages opened in Claude in Chrome (QuantifiedStrategies; the first load hit a bot check and then loaded; two of the four returned the same opening-range page; one was a 404). Topics: support and resistance levels and stop-order clustering, stop-loss theory, technical-rule reality checks on futures, VWAP, opening range and narrow-range patterns, gap fills, pivot points, regime classification, exits and trailing stops, time-of-day patterns, volume and serial correlation.

Not read (so no claim rests on it): Concretum Group paid articles (including their four-exit-policy study on SOXX, their VIX-band article and their 0DTE article), the full texts of Osler (2000, 2003), Kavajecz and Odders-White (2004), Donaldson and Kim (1993) and Campbell-Grossman-Wang (1993) (abstracts and summaries only), Crabel's 1990 book, the chart images in the Oxford Strat narrow-range page, paid QuantifiedStrategies strategies, and the forums (NexusFi, Elite Trader, Reddit), which are not evidence in any case.

## 2. Evidence grades and the base rate

Grades used below:
- A: peer-reviewed or equivalent, index futures or index ETF, intraday, net of costs, out of sample or independently replicated.
- B: peer-reviewed or credible working paper, but another market, an old or non-overlapping period, no costs, or in-sample only.
- C: practitioner or student backtest with disclosed data and rules, not replicated.
- D: book, vendor, forum or marketing anecdote.
- N: nothing found.

Headline: no component in this menu has grade A evidence. That is the honest finding of the wide search, and it is the reason the library is tested in stages.

Base rate from the literature, which sets my prior that most components fail:
- Park and Irwin (2004, US futures 1985-2004, White Reality Check and Hansen SPA): technical rules generally were not profitable after correcting for data snooping.
- Sullivan, Timmermann and White (1999): 26 rule families on 100 years of the DJIA; the data-snooping-adjusted result for simple rules was weak. Hsu and Kuan (2005) found that the best rules on NASDAQ and Russell 2000 did beat buy-and-hold even with costs, so the picture is mixed by market.
- Schulmeister (WIFO 2008): 2,580 models on S&P 500 futures. Daily models stopped working. 30-minute models, 1983-2007, averaged 7.2% gross and 2.6% net per year (cost 0.01% per trade), contrarian rules (9.1% gross) ahead of trend rules (4.8%), but the last sub-period (2004-2007) was about -0.7% gross. Intraday was the last refuge and it was fading by the 2000s.
- Failure evidence from our own dev runs: families A, B, M lose before costs on ES.

## 3. Conventions (apply to every component)

- Clock is CT. Bars are 1-minute OHLCV stamped by start time. A decision at time D uses only bars that started before D. The entry reference price P0 is the open of the bar starting at D (the backtester's next-bar-open rule).
- RTH = bars starting 08:30 to 14:59 CT. ON (overnight) = bars from 17:00 CT on the previous calendar day to 08:29 CT. "Prior session" = previous trading day with a full RTH session.
- Anything compared across sessions (moving averages, prior-day levels) uses the adjusted continuous series. Within one session raw and adjusted differences are identical.
- Skip a session if it has a roll inside the window, more than 5 missing bars in the window, an early close, or a holiday label. Same skip rules as vm_idx.
  [Build chat note 2026-12-04: as implemented in Stage 1 and vm_idx, the missing-bar rule is "a run of missing minutes longer than 15 inside RTH", not "more than 5 missing bars" (quiet minutes have no bar). Use the implemented rule.]
- Tick = 0.25 point for ES and NQ. ADR20 = mean RTH (high minus low) over the previous 20 sessions, in ticks. ATR5 = mean true range of the last 14 five-minute bars, in ticks.
- Costs for pass bars (owner's rule): MES about 3 ticks and MNQ about 4.4 ticks round trip equivalent at 1 tick per side plus fees. The bar is 2x that: MES 6 ticks, MNQ 8.8 ticks.
- Per-year frequencies marked "est." are my estimates from market structure, not measurements. Stage 1 reports the real counts.

## 4. Not tested, with reasons

- Trader Dale order-flow setups (volume at bid and ask, stacked imbalances, absorption, cumulative delta, big-limit-order detection) and volume-based take profit: need trade-side or order-book data. Parked.
- Volume-profile setups (high-volume nodes, P/b/D shapes): need volume by price. Only a crude bar-based approximation is possible. Parked unless the owner approves an approximation.
- Opening gap setups: overlap killed family M and its continuation version is barred.
- First-half-hour direction: family A.
- Timed opening-range width and ORB: family B. Opening-range width is not offered as a setup either; it would be a context version of B.
- ADX trend/range: dropped. ADX has no ES/NQ evidence, its information (trend strength) is largely covered by S1 and S8, and lagged-indicator rules have the weakest base rate in section 2.
- Day of week: dropped. No intraday ES/NQ evidence (Admati and Pfleiderer 1989 is theory; the one SPY table I found, Zarattini-Aziz-Barbon, shows Wednesday strongest only for their own strategy). High data-mining risk.
- EMA reclaim, MACD turn, candlestick patterns (first-draft triggers): dropped. Indicator and candlestick rules have no ES/NQ evidence found and a negative base rate (section 2).
- Volume-spike bar (first-draft trigger): parked. Mesfin (2026) reports volume signals failing on MNQ 2021-25; Marx (2026) documents vendor changes in opening-bar volume. Both samples sit in the holdout, so failure evidence only; no rule can be designed from them.
- Overnight/EU-open window effects: family Q, parked.
- Break-even and partial-profit exits (Aziz: sell part at first target, move stop to break-even): no published test found; needs at least 2 micros per trade and doubles exit fees. Revisit only if a combination survives Stage 3.

## 5. Setups (context known at the decision time; Stage 1)

Eight setups: five directional (the setup carries a sign, tested as signed forward return) and three range-state (no sign; tested as the lift in absolute forward move, and used afterwards as gates).

### S1 Daily trend state (directional; decision D = 08:30 CT)
Definition: C_k = close of the 14:59 bar of prior session k. SMA50 = mean of C over the last 50 sessions through D-1. State s = +1 if C_{D-1} > SMA50, else s = -1. Always on.
Why traders use it: "trade with the higher-time-frame trend" (Aziz, Insignia, and the daily filters QuantifiedStrategies adds to its opening-range tests).
Evidence: B for the idea at 1-12 month horizons (Moskowitz, Ooi and Pedersen 2012; Hurst, Ooi and Pedersen 2017, diversified futures portfolios, weakest in equity indices). N at intraday forward windows.
Frequency: every session, about 250 per year.
Failure: the daily trend effect divided over 6.5 hours is a fraction of a tick; this is mostly a baseline for the "trade with the trend" rule every book repeats.

### S2 Prior-session volume-conditioned move (directional; D = 08:30 CT)
Definition: ret = ln(C_{D-1} / C_{D-2}) (RTH close to RTH close). A = mean of |ret| over the 20 sessions before D-1. VR = RTH volume of session D-1 divided by mean RTH volume of sessions D-21 to D-2. If |ret| >= 0.75 x A and VR >= 1.2: s = -sign(ret). If |ret| >= 0.75 x A and VR <= 0.8: s = +sign(ret). Otherwise no state.
Why traders use it: "high-volume washouts bounce, low-volume drifts keep going."
Evidence: B. Campbell, Grossman and Wang (QJE 1993): for stock indexes and large stocks the first-order daily autocorrelation declines with volume (reversal after high-volume moves, continuation after low-volume moves), explained by market makers accommodating liquidity trades. Daily CRSP data, old sample. N for ES/NQ intraday forward windows.
Frequency: est. 40-60 sessions per year.
Failure: the effect is on close-to-close daily returns; the part that lands in the next 30 minutes to 6 hours may be negligible; volume definitions differ between 1993 stocks and 2010s futures.

### S3 Position versus prior-day range (directional; D = 10:00 CT)
Definition: PDH and PDL = highest high and lowest low of prior-session RTH bars. P = open of the 10:00 bar. s = +1 if P > PDH, s = -1 if P < PDL, otherwise no state.
Why traders use it: prior-day high and low are the most watched levels; a break is read as continuation, a failure as a trap.
Evidence: B for the mechanism, in FX only. Osler (J. Finance 2003; FRBNY Economic Policy Review 2000): stop-loss orders cluster just beyond round numbers and take-profit orders at them, and dealer-published support and resistance levels predicted intraday trend interruptions (six firms, 1996-98, one-minute quotes). Kavajecz and Odders-White (RFS 2004): support and resistance levels coincide with peaks in limit-order-book depth (equities). C for pivot levels: a student draft on SPX daily pivots (1990-2022) reports profits with no significance tests and no costs. N for PDH/PDL on ES/NQ.
Frequency: est. 70-90 sessions per year (above PDH about 20-25%, below PDL about 10-15% of sessions).
Failure: widely watched levels may be arbitraged; the state overlaps S4 and S5 and often a gap.

### S4 Position versus overnight range (directional; D = 10:00 CT)
Definition: ONH and ONL = highest high and lowest low of ON bars. s = +1 if P > ONH, s = -1 if P < ONL, otherwise no state.
Why traders use it: overnight extremes are where RTH participants first have to respond.
Evidence: N. No test found for ES/NQ. Same level-clustering mechanism as S3 (Osler), but the overnight range is formed in thin trading.
Frequency: est. 90-110 sessions per year.
Failure: the overnight range is set by thin trade and may be noise; strong overlap with gap days.

### S5 Position versus session VWAP (directional; D = 10:00 CT)
Definition: VWAP = sum of typical price (H+L+C)/3 times 1-minute volume over RTH bars 08:30-09:59, divided by the sum of volume. d = (P - VWAP) / ADR20 in the same units. s = sign(d) if |d| >= 0.15, otherwise no state. (0.15 is fixed now and not tuned.)
Why traders use it: VWAP is the benchmark institutions are measured against; day traders buy above and sell below (Aziz).
Evidence: C-, contested. Zarattini and Aziz (2023, SSRN 4631351) report on QQQ, 2018-2023, a long-above and short-below VWAP rule with Sharpe 2.1. That sample sits in our validation and holdout periods, so it is a hypothesis source only. In the QuantConnect replication thread, participants could not reproduce the headline, found it sensitive to a minimum-distance filter, and reported that realistic spreads made it far less attractive. Different anonymous sources claim VWAP works as mean reversion instead (see T5); the conflict is flagged, not resolved.
Frequency: est. 150 sessions per year.
Failure: VWAP after 90 minutes mostly reflects the open; the sign could be continuation or reversion, so Stage 1 reads the sign rather than assuming it.

### S6 Narrow-range day, NR7 (range-state; D = 08:30 CT)
Definition: R_k = RTH (high minus low) of session k. Present if R_{D-1} is the smallest of R_{D-7} to R_{D-1}.
Why traders use it: Crabel's volatility-contraction rule, a quiet day is followed by expansion.
Evidence: C/D. Crabel (1990 book, not read). Oxford Strat tested Crabel's Narrow Range N-Day plus opening-range breakout on 42 futures 1980-2013 and rated it C (no readable numbers, hypothetical). Zarattini, Aziz and Barbon (2024/25) report that on NR4 and NR7 days their SPY breakout strategy earned 22 and 16 bps per day against 12 unconditionally (a sample through 2024, so hypothesis only). Opposing literature: volatility clusters, which predicts a narrow day is followed by a narrow day.
Frequency: about one session in seven, est. 36 per year.
Failure: the sign of the effect is open; vol clustering says range stays low, so a pass could come in the opposite direction.

### S7 Wide overnight range (range-state; D = 08:30 CT)
Definition: ONR = ONH minus ONL of the ON bars. Present if ONR >= 1.25 x the median ONR of the previous 20 sessions.
Why traders use it: a wide overnight range means news or foreign-session activity, so RTH is expected to be active.
Evidence: B descriptive. Andersen, Su, Todorov and Zhang (2023): S&P 500 futures volatility has a pronounced time-of-day pattern (about three times higher at the close than at lunch) and a rising share outside US hours. N for use as a gate.
Frequency: est. 60 sessions per year.
Failure: largely volatility clustering again.

### S8 High-volatility regime (range-state; D = 08:30 CT; also the positive control)
Definition: sigma_D exactly as in the vm_idx spec: RV_k = sum of squared 1-minute log returns inside session k (17:00 to 15:00), sigma_D = sqrt(mean of RV_k over the 21 valid sessions D-21 to D-1). Present if sigma_D is strictly greater than the median of sigma over the previous 252 sessions (so Stage 1 for S8 starts about June 2011).
Why traders use it: "volatile days offer room for breakouts."
Evidence: B. Volatility clustering is among the most robust facts in finance (used in Moreira and Muir 2017). The Zarattini, Aziz and Barbon SPY strategy shows Sharpe rising with VIX (C, hypothesis only).
Frequency: about half of sessions, est. 125 per year.
Failure: none expected for the forward absolute move. That is the point: S8 is a positive control. If S8 does not show a lift in forward absolute move, the test code is broken.

## 6. Triggers (entry events; Stage 2 only)

Level set L used by T1, T2 and T7: PDH, PDL, prior-session close (PDC), ONH, ONL, and round levels (multiples of 50 points for ES, 100 points for NQ). Each level can trigger at most one trade per session. All triggers are evaluated on completed 1-minute bars; entry is the open of the next bar. Triggers are only active from the setup's decision time until 13:00 CT.

### T1 Level break (continuation)
Rule: for level lambda in L, a bar closes at least 2 ticks beyond lambda after the previous bar closed on the other side or at lambda. Direction = direction of the break.
Why traders use it: breaking a level triggers stop orders and breakout buying, and the move extends.
Evidence: B in other markets, mixed. Osler (2003, FX): stop-loss orders cluster just beyond round numbers, so a crossing triggers unusually rapid moves. Donaldson and Kim (JFQA 1993, DJIA): the DJIA is restrained by multiples of 100 and, once through, moves more than otherwise. Against: CXO Advisory found no clustering of S&P 500 closes near round numbers. ES/NQ minute-level test: N.
Frequency: est. 100-200 events per year before setup filtering.
Failure: the break is already priced; stops cluster beyond the level, so the first move is reversed (see T7).

### T2 Level rejection (bounce / fade)
Rule: a bar's high reaches within 2 ticks of level lambda from below (or beyond it) but the bar closes at least 4 ticks back below lambda; mirror for lows. Direction = away from the level.
Why traders use it: take-profit orders and resting liquidity sit at levels, so price turns there.
Evidence: B in other markets. Osler (2003, FX): take-profit orders cluster at round numbers, which explains reversals at levels. Kavajecz and Odders-White (2004, equities): levels coincide with order-book depth peaks. Chung and Bellotti (2021, arXiv): bounce probability is higher than in shuffled series for EURUSD, a UK stock and Brent, minute data from 2018, with no profitability test and no costs (C). N for ES/NQ net of costs.
Frequency: est. 150-300 events per year before setup filtering.
Failure: a rejection at a level is the mirror of a failed break; the two (T1, T2) are mutually exclusive bets on the same events and are counted as separate pre-stated hypotheses, as Osler states both predictions.

### T3 Compression breakout
Rule: C20 = highest high minus lowest low of the last 20 completed bars. Compression if C20 <= 0.5 x the median C20 at the same clock time over the previous 20 sessions. Trigger: a bar closes beyond the 20-bar high (long) or low (short). Active 09:00-13:00 CT.
Why traders use it: volatility contraction precedes expansion (Crabel).
Evidence: C, mostly failure evidence. Marx (QuantConnect forum 2026, preregistered NQ opening-range rule): 2015-2019 out of sample Sharpe -0.33, -4.0% per year, 426 trades; 2020-2026 Sharpe 0.63, 649 trades; the top 10 trades made 66% of profit. QuantifiedStrategies: simple ES opening-range breakouts earn at best 0.04% per trade; an NQ rule with an undisclosed daily filter shows 198 trades, 0.27% average, profit factor 2 (vendor claim, rule not disclosed: D). Dev results from family B (ORB) were negative before costs on ES. T3 is not tied to the open, but belongs to the same breakout family: if it fails in every context it is not reopened.
Frequency: est. 100-200 events per year before filtering.
Failure: breakouts fail in range-bound regimes; the profit is concentrated in a few large days.

### T4 VWAP trend pullback
Rule: long context = close above VWAP and VWAP now higher than 10 bars ago. Trigger: a bar's low reaches within 2 ticks of VWAP (or below), then a bar closes above both VWAP and the prior bar's high. Mirror for shorts.
Why traders use it: the Aziz VWAP trend entry, buying a pullback to institutional average price in an uptrend.
Evidence: D (Aziz) and C- (Zarattini and Aziz 2023, the contested QQQ result above; hypothesis only).
Frequency: est. 100-250 events per year before filtering.
Failure: after a VWAP touch in a range day there is no trend to resume.

### T5 VWAP band fade
Rule: sigma_V = volume-weighted standard deviation of typical price around VWAP over RTH so far (at least 20 minutes of data). If a bar closes at least 2 sigma_V above VWAP, short at the next open; at least 2 sigma_V below, long.
Why traders use it: price stretched far from VWAP tends to snap back.
Evidence: D. A TradingView author reports Bonferroni-significant VWAP mean reversion in ETFs; vendor, unreviewed, no numbers used. It conflicts with the trend reading in T4. Both are stated now so neither is chosen after seeing data.
Frequency: est. 50-150 events per year.
Failure: strong trend days keep running; a fade into a trend is the classic account blow-up.

### T6 Impulse, pullback, resume (flag)
Rule: ATR1 = mean true range of the last 60 completed 1-minute bars. Up-impulse: within the last 30 bars the highest close exceeds the lowest low by at least 8 x ATR1 and the high came after the low. Pullback: a later close retraces 30-60% of that impulse. Trigger: a bar closes above the prior bar's high after the pullback. Mirror for down-impulses.
Why traders use it: flags and ABCD patterns are the standard continuation trade in Aziz and Brooks.
Evidence: D (Aziz, Brooks). C for one academic flag-pattern paper on DJIA intraday data (about 91,000 observations), which optimises and compares rules on the same data (in-sample).
Frequency: est. 50-150 events per year.
Failure: the pattern is subjective and every parameter was chosen by eye.

### T7 Failed break (trap)
Rule: after a T1-type break of level lambda, if within the next 5 bars a bar closes at least 2 ticks back across lambda, enter in the direction of the return through the level.
Why traders use it: failed breakouts trap traders and stop out, so the reversal can be fast ("stop run").
Evidence: B for the mechanism (Osler, stop orders clustering beyond levels), D for the trade (Brooks, "failed flags" article, anecdote).
Frequency: est. 30-80 events per year.
Failure: this is the complement of T1 on the same events; Stage 2 results for T1, T2 and T7 are correlated. They are counted separately.

## 7. Exits (management after entry; Stage 3 only)

Stage 2 baseline exit E1 is always used first. Stage 3 compares every other exit with E1 on the same entries. In the adaptive route (procedure P1/P1b, see claude/adaptive-procedure-and-menu-versions.md) all exits are part of the combo universe from the start.

### E1 Time exit with a disaster stop (baseline)
Rule: exit at the open of the bar after the Stage 1 horizon that passed, or the close of the 14:59 bar, whichever is first. Disaster stop (so every entry has a stop): ES 24 ticks, NQ 80 ticks (top of the existing market-specific grids, not tuned).
Evidence: baseline; no claim.

### E2 ATR stop with R target
Rule: stop = m x ATR5 (ticks, rounded) from entry, m in {1, 1.5, 2}; target = r x stop, r in {1.5, 2}. Stop first on same-bar touches; target needs the bar to trade 1 tick through. Otherwise hold to the E1 horizon.
Why traders use it: fixed risk and reward per trade (Aziz, Trader Dale: stop 10-20% of average daily range).
Evidence: B in theory, mixed. Kaminski and Lo (JFM 2014): under a random walk stop-loss rules always reduce expected return; they can add value only if returns have momentum or regime switching. Lo and Remorov (JFM 2017): value depends on serial correlation, volatility and transaction costs; per the CXO Advisory summary, tight stops in individual stocks lowered returns after costs and wide stops did better. MyPivots (ES gap fade 2002-2004, 528 gaps): optimised stops converged to no stop. Conclusion: stops are Topstep risk control, not alpha. Stage 3 tests what they cost.

### E3 ATR trailing stop
Rule: stop = highest close since entry (lowest for shorts) minus m x ATR5, m in {2, 3, 4}; initial stop = same formula at entry.
Why traders use it: let winners run, cut losers (chandelier or trailing stop, Aziz).
Evidence: C, in-sample and authors' own. Zarattini, Aziz and Barbon (SPY): using the opposite band as stop gave Sharpe 0.61, the current band plus VWAP as trailing stop 1.24; volatility-scaled 1.33 (sample through 2024, hypothesis only). Research Affiliates (2025) reports trailing stops improve skew and drawdown for trend and alternative-risk-premia strategies (portfolio level, not intraday).

### E4 VWAP-cross exit
Rule: exit at the next open after a 1-minute bar closes on the wrong side of session VWAP by at least 2 ticks (below for longs).
Why traders use it: Aziz stops a long on a close below VWAP; Zarattini use VWAP as part of their trailing stop.
Evidence: D (Aziz) and C (Zarattini). Concretum's study of four exit policies on a trend signal with VWAP and Parabolic SAR is paywalled and unread; its public teaser says optimising one metric costs another.

### E5 Next-level target
Rule: target = the nearest level in L beyond entry in the trade direction, minus 1 tick; if none is within 1.0 x ADR20, no target (time exit). The target fills only if the bar trades 1 tick through it.
Why traders use it: Aziz targets the next technical level and exits on a new 5-minute low if none exists; Trader Dale takes profit just before heavy-volume areas (not computable here).
Evidence: B in FX (Osler 2003: take-profit orders cluster at round numbers, so price stalls there). N for ES/NQ.

### E6 Stale-trade exit
Rule: if after M minutes the trade's best unrealised gain is below 0.5 x ATR5, exit at the next open. M in {30, 60}.
Why traders use it: "if it is not working quickly, it is wrong."
Evidence: N for intraday ES/NQ. Schulmeister (daily-scale positions) found profitable positions lasted about 2.6 days against 1.0 for unprofitable ones, so cutting stale trades is directionally plausible only at that scale.

## 8. Stage 1 design (setups only, no trigger, no exit)

Goal: find which setup contexts carry a forward-return difference before any trigger or exit exists. Approved by the owner on 2026-12-03 (all four horizons kept, sign read from data, S6-S8 as gates on absolute forward move).

Data (changed by the seal, section 12): ES and NQ 1-minute, 2010-06-07 to 2015-12-31 only. 2016-2018 is sealed and is not read by Stage 1. Decision times as listed per setup (08:30 CT for S1, S2, S6, S7, S8; 10:00 CT for S3, S4, S5). P0 = open of the bar starting at the decision time. Horizons (4): +30 minutes, +60 minutes, +120 minutes, and the close of the 14:59 bar. Forward price = open of the bar starting at D+h (and the 14:59 close for the last horizon). Returns are in ticks, gross (no costs). Warm-up sessions needed by the inputs are dropped (50 for S1, 252 for S8).

Test statistics:
- Directional (S1-S5): x_t = s_t x (r_t - rbar), where r_t is the forward return in ticks and rbar is the mean forward return over ALL eligible sessions at the same decision time and horizon (drift removed). E = mean of x_t over sessions with a state. The sign is read from the data, not assumed: a significant negative E is an edge in the opposite direction (the pre-stated continuation and reversion readings are both on file here).
- Range-state (S6-S8): E = mean |r_t| over sessions with the setup present minus the same over all other sessions (Welch t-test). These setups are gates, not trades.

Pass bar (owner's rule): |E| >= 2x round-trip cost in ticks (MES 6, MNQ 8.8), AND |t| >= 2, AND the yearly E has the same sign as the pooled E in at least 4 of the 6 calendar years 2010-2015 (2010 is partial; this is the original 6-of-9 rule at the same two-thirds share, rescaled because of the seal). A pass for S6-S8 means "usable as a gate in Stage 2", not "tradable edge". For S8 the years 2010 and early 2011 have no state (warm-up), so its year count is the years with data.

Reporting per test: n sessions, E, t, per-year E, share of the setup's days that overlap each other setup (overlap matrix), sessions per year.

Null calibration (computation only, not extra looks): 1,000 random permutations of the state labels over sessions per test, preserving label frequency; report the share of null runs that pass the full triple bar. If that share exceeds 5% for a test, the test cannot separate signal from chance.

Tests: 8 setups (S1-S5 directional pooled, S6, S7, S8 present-versus-absent) x 4 horizons x 2 markets = 64 logged tests. The count is unchanged by the shorter window.

Stage 1 RESULT (run 20261203-150549_stage1): 12 of 64 pass, 0 directional. S1-S5 pass nothing on ES or NQ. S7 passes on NQ at all horizons and on ES at +120 and the close; S8 (control) passes; S6 passes with a NEGATIVE E (smaller moves after NR7). Directional edge has to come from triggers; S6, S7, S8 are usable gates. Full output: results/stage1/20261203-150549_stage1/ and journal/handoff/archive/2026-12-03_stage1_result.md.

## 9. Stage 2 outline (diagnostic in the adaptive route)

Triggers T1-T7 tested only inside passing setups. A directional setup's sign gives the trade direction (as found in Stage 1); a gate setup allows any direction the trigger defines. Baseline exit E1 with the horizon that passed in Stage 1. Compared with matched random entries in the same setup and clock windows (100 seeds, same number of entries per session, same direction rule), as in research/validation.py. Pass: mean gross per trade >= 2x round-trip cost, t >= 2, beats the random null at p < 0.05/7 per setup-market cell (7 triggers), at least 4 of 6 years, at least 140 dev trades (the 25-per-year G0 pace over 5.6 years), and the year-concentration rule. Cells: up to 3 passing setups x 2 markets = 6 cells x 7 triggers = 42 tests.

## 10. Stage 3 outline (diagnostic in the adaptive route)

Exits E2-E6 only on (setup, trigger, market) combinations that pass Stage 2, up to 6 combinations. E2: 3 stop multiples x 2 targets = 6 variants; E3: 3; E4: 1; E5: 1; E6: 2; total 13 variants. Each compared with E1 on the same entries: improvement in mean net per trade of at least one round-trip cost, paired t >= 2, 4 of 6 years; the Topstep simulator expected net per attempt is the final arbiter. Up to 13 x 6 = 78 tests. Prior (Kaminski and Lo): exits will mostly cost expected return; their job is the Topstep risk profile.

## 11. Test budget (for deflated Sharpe)

- Stage 1: 64 tests (fixed).
- Stage 2: at most 42. Stage 3: at most 78. Both are optional diagnostics in the adaptive route.
- Staged-route upper bound: 184.
- Adaptive route (procedures P1 and P1b): the combo universe is 2,744 combinations (14 setup variants x 7 triggers x 14 exits x 2 markets), counted once per menu version. Track total with Stage 1 = 2,808. Two procedure variants (P1, P1b) are counted on top. Details and pooling in claude/adaptive-procedure-and-menu-versions.md.
- If one pooled trial count is wanted: 112 dev grid combinations (families A, B, M) + 2 pre-check variations (Q1, Q2) + 18 planned vm_idx dev runs + 2,808 = 2,940. The Build chat decides how to pool and estimates effective independent trials.

## 12. Owner decisions (recorded 2026-12-03)

At 12:59 London:
1. Menu approved as menu v1 and living: components may be added, changed or dropped on development data, with every change and test logged and counted; versions v1, v2, ...
2. Sign of directional setups read from the data (two-sided), both readings stated up front: approved.
3. S6-S8 as gates tested on the lift in absolute forward move: approved.
4. The 30- and 60-minute rows: kept.
5. Disaster stop ES 24 / NQ 80 ticks and the 13:00 CT trigger cut-off: confirmed.
6. Direction: adaptive system; validate the adaptation procedure, not a fixed combination.

At 13:03 London:
7. Seal 2016-2018: YES. Design and tuning of the menu and of the procedure use only rounds R1-R3 (trade years 2013-2015). R4-R6 (trade years 2016-2018) run once, after menu v1 (or its latest version) and procedures P1 and P1b are frozen; that run is the inner exam.
8. Procedure P1b is pre-registered alongside P1 (eligibility gross >= 1.5x round trip and t >= 2; everything else as P1). Both are judged separately on the same criteria and both are counted.
9. This document is relabelled menu v1 now, and the idea log gets the matching entry now.

Consequence of the seal for this document: Stage 1 is restricted to 2010-06-07 to 2015-12-31 and its year rule is rescaled from 6 of 9 years to 4 of 6 (section 8). All other Stage 1 design elements are unchanged.

## Sources (grades in the text)

- Osler, "Currency Orders and Exchange Rate Dynamics" (J. Finance 2003; FRBNY Staff Report 125): newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf
- Osler, "Support for Resistance" (FRBNY Economic Policy Review, July 2000): newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.html
- Kavajecz and Odders-White, "Technical Analysis and Liquidity Provision" (RFS 2004): econpapers.repec.org/RePEc:oup:rfinst:v:17:y:2004:i:4:p:1043-1071
- Donaldson and Kim, "Price Barriers in the Dow Jones Industrial Average" (JFQA 1993): ideas.repec.org/a/cup/jfinqa/v28y1993i03p313-330_00.html
- CXO Advisory, clustering of market closes near round numbers: cxoadvisory.com/animal-spirits/clustering-of-market-closes-near-round-numbers
- Chung and Bellotti, "Evidence and Behaviour of Support and Resistance Levels" (arXiv 2101.07410)
- Kaminski and Lo, "When Do Stop-Loss Rules Stop Losses?" (JFM 2014): dspace.mit.edu/handle/1721.1/114876; Lo and Remorov (JFM 2017) via cxoadvisory.com/equity-premium/stop-losses-on-stock-positions-in-depth
- Sullivan, Timmermann and White (J. Finance 1999); Park and Irwin, "A Reality Check on Technical Trading Rule Profits in US Futures Markets" (2004): ageconsearch.umn.edu/record/19039; Hsu and Kuan (J. Financial Econometrics 2005): core.ac.uk/download/37964017.pdf
- Schulmeister, "Profitability of Technical Stock Trading: Has it Moved from Daily to Intraday Data?" (WIFO WP 323/2008): wifo.ac.at/wp-content/uploads/upload-8775/WP_2007_323.pdf
- Zarattini and Aziz, "VWAP: The Holy Grail for Day Trading Systems" (SSRN 4631351, 2023) and the QuantConnect replication thread: quantconnect.com/forum/discussion/16706
- Zarattini, Aziz and Barbon, "Beat the Market: An Effective Intraday Momentum Strategy for S&P500 ETF (SPY)" (2024/25): alexandria.unisg.ch (SSRN)
- Zarattini, Barbon and Aziz, "A Profitable Day Trading Strategy for the US Equity Market" (SSRN 4729284): alexandria.unisg.ch
- Marx, NQ opening range preregistered test (QuantConnect forum 21814, 2026); Mesfin, "A Validated Volatility-Volume-Gap Classifier... MNQ" (arXiv 2605.11423, 2026): failure evidence only, holdout-period samples
- QuantifiedStrategies, "Opening Range Breakout Strategy (ORB): Backtest": quantifiedstrategies.com/opening-range-breakout-strategy/
- Oxford Strat, Narrow Range N-Day pattern: oxfordstrat.com/trading-strategies/narrow-range/
- MyPivots, "Fading the Gap" (ES 2002-2004): mypivots.com/gapfill
- Punit Arani, SPX intraday pivot-point draft: punitarani.github.io/spx-intraday-pivot-points
- Campbell, Grossman and Wang, "Trading Volume and Serial Correlation in Stock Returns" (QJE 1993): econpapers.repec.org/RePEc:oup:qjecon:v:108:y:1993:i:4:p:905-939.
- Andersen, Su, Todorov and Zhang, "Intraday Periodic Volatility Curves" (2023): kellogg.northwestern.edu/faculty/todorov/htm/papers/cal.pdf
- Moskowitz, Ooi and Pedersen (JFE 2012), Hurst, Ooi and Pedersen (2017): cited from existing project notes, not re-read this round.
- Books: Aziz, Advanced Techniques in Day Trading; Trader Dale, Order Flow Trading Setups; Insignia, Short-Term Futures Trading Secrets (user-supplied PDFs).

## Log

- 2026-12-03 (earlier): first draft retired (built from partial books, no outside search). Menu fixed after the wide search: S1-S8, T1-T7, E1-E6. Stage 1 design fixed (64 tests, 8 setups). No data looked at.
- 2026-12-03 12:59: menu approved as menu v1, living, versioned. Owner decisions 1-6 recorded in section 12.
- 2026-12-03 13:03: seal on 2016-2018 and P1b pre-registered (decisions 7-9). Document relabelled menu v1. Stage 1 window and year rule adjusted to 2010-2015, 4 of 6 years. No data looked at; 0 tests run.
- 2026-12-03 15:19: Stage 1 result logged (section 8).
