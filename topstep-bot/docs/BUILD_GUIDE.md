# Topstep Futures Bot: Build Guide

Nov 29, 2026 · @Ethan Miguel

## What you're building

You are building two separate systems with Claude Code, and the strategy is a plug-in that both of them share. Claude Code writes the code; the finished bot is ordinary Python that follows fixed rules, so there is no AI cost per trade.

**1. The research system** (runs on historical data, never touches an account):

- **Data store:** clean 1-minute Nasdaq futures bars (NQ/MNQ) from 2010.
- **Backtester:** replays the bars one at a time and records what the strategy would have done, with realistic costs.
- **Topstep rules simulator:** replays thousands of simulated Trading Combines and Express Funded Accounts to estimate how often you would pass and reach a payout.
- **Validation tests:** out-of-sample years, coin-flip comparison, parameter sensitivity.
- **Journal:** a permanent record of every test run and strategy version.

**2. The live system** (runs on your computer during the US session):

- **API client:** talks to TopstepX through the ProjectX API.
- **Strategy module:** the same code the backtester used, so live and tested behaviour match.
- **Risk manager:** separate from the strategy, with the final say on every order.
- **Order executor:** places entries with an attached stop, avoids duplicates, checks fills.
- **Reconciler, kill switch and alerts:** keep the bot's view of positions in line with Topstep's, stop everything on command, and message you on Discord.

**The rules the bot must obey (from our earlier research):**

- Futures only, on CME Group exchanges. Day trading only: flat by 3:10 PM Chicago time (21:10 London) every weekday.
- Bots are allowed on Trading Combines and Express Funded Accounts (up to 5) through the TopstepX API. Not on the Live Funded Account.
- The bot must run on your own computer: no VPS, VPN or remote server. No high-frequency trading. No opposite positions across your accounts.
- Payouts come from the Express Funded Accounts, so the research system must measure payout odds, not just profit.

**Not covered here:** choosing or designing the strategy. Every step below is built so that any strategy can be dropped in and tested the same way.

## Step 0: Costs, and when to pay

You can build and test the whole research system for about $20 a month. Only pay Topstep once the simulator says the strategy is worth it.

| Item | Cost (USD) | Pay when |
| --- | --- | --- |
| VS Code, Python, git | Free | Now |
| Claude Pro (includes Claude Code) | $20/month, or about $17/month annually | Now |
| Databento historical futures data | Pay per GB; $125 free credit on sign-up | Step 4 |
| TopstepX API (ProjectX) | $29/month, $14.50 with code "topstep"; one subscription covers all your accounts | Step 9, when you first connect |
| Topstep $50K Trading Combine (Standard) | $49/month; each reset after a rule breach costs the same | Step 9, after the simulator gives a green light |
| Express Funded Account activation | $149 one-time per account (Standard path) | When you pass |
| Discord alerts | Free | Step 8 |

Prices checked on 29 Nov 2026 and change often; confirm on [Topstep pricing](https://help.topstep.com/en/articles/9208217-topstep-pricing), [TopstepX API access](https://help.topstep.com/en/articles/11187768) and [Databento credits](https://databento.com/docs/faqs/usage-pricing-and-data-credits) before paying.

To keep costs down: build everything up to Step 8 before buying a Combine, cancel the Combine subscription in any month you aren't actively testing, and stay on Claude Pro unless you keep hitting its usage limits.

## Step 1: Set up the tools

This takes about an hour, and after it Claude Code can write, run and test code in one project folder.

1. **Subscribe to Claude Pro** at claude.ai. Claude Code is included; the free plan doesn't have it.
2. **Install VS Code** (free, from code.visualstudio.com).
3. **Install Claude Code** using Anthropic's current instructions at docs.claude.com. You can use it inside VS Code or from the Code tab in the Claude desktop app. Sign in with your Claude account.
4. **Install Python 3.11 or newer** and **git**. Ask Claude Code to check both are installed and set up a virtual environment for the project.
5. **Create the project folder** and open it in VS Code. Ask Claude Code to create this layout:

```
topstep-bot/
  CLAUDE.md            rulebook Claude Code reads every session (Step 2)
  .env                 API keys - never committed to git
  config/
    topstep_50k.yaml   account rules: limits, hours, contract specs
    risk.yaml          your own stricter limits
  data/                downloaded and cleaned bars (not in git)
  research/
    data_pipeline.py   download, clean, roll contracts (Step 4)
    backtester.py      bar-by-bar simulation (Step 5)
    topstep_sim.py     Combine / XFA pass and payout simulator (Step 6)
    validation.py      out-of-sample, coin flip, sensitivity (Step 7)
  strategies/
    base.py            the interface every strategy follows
    example_dummy.py   a do-nothing strategy for testing the plumbing
  live/
    api_client.py      TopstepX / ProjectX API (Step 8)
    risk_manager.py
    executor.py
    reconciler.py
    alerts.py
    run_bot.py
  journal/             test runs, trades, decisions (append only)
  tests/               automated checks for every module
```

6. **Turn the folder into a git repository** and commit after every working step. If Claude Code breaks something, you can always go back.

The key design choice is the `strategies/base.py` interface: the backtester and the live bot both call the same strategy code, so what you test is exactly what trades.

## Step 2: Write the rulebook (CLAUDE.md)

Claude Code reads a `CLAUDE.md` file in the project folder at the start of every session, so the rules you put there apply even when you forget to repeat them. Paste this in and adjust it as rules change:

```markdown
# Topstep futures bot - project rules

## Purpose
Automated intraday futures bot for Topstep Trading Combines and Express
Funded Accounts via the TopstepX (ProjectX) API. Research first, live last.

## Hard rules - never break these
- Never place, modify or cancel a real order unless I explicitly ask in
  this session. Default mode for every script is "dry run".
- Never connect to anything except the TopstepX/ProjectX API for orders.
- Never put API keys in code or logs. Read them from .env only.
- Never weaken a test to make it pass. If a test fails, explain why.
- Never change config/topstep_50k.yaml or config/risk.yaml without asking.
- Never invent prices, fills or results. If data is missing, say so.

## Topstep constraints (verify against Topstep's help centre)
- CME Group futures only. Flat by 15:10 Chicago time every weekday.
- Bot runs on my own computer only: no VPS, VPN or remote server.
- No high-frequency trading. No opposite positions across accounts.
- Account limits live in config/topstep_50k.yaml - always read from there.

## Research rules
- Signals use only data available at that moment. Fill at the NEXT
  bar's open, never the signal bar's close.
- Include commissions and at least 1 tick slippage per side.
- If stop and target are both hit in one bar, assume the stop hit first.
- Data from 2023 onwards is the final holdout. Do not use it until I say.
- Every backtest run is logged to journal/ with the strategy version.

## How to work
- Before coding anything non-trivial, show me a short plan and wait.
- Write tests alongside every module. Run them before saying it works.
- Keep changes small. Tell me which files you changed and why.
- All times stored in UTC; convert to Chicago time for session rules.
```

Re-read this file whenever you start a new component, and add a rule every time you catch Claude Code making the same mistake twice.

## Step 3: How to work with Claude Code

The safest pattern is one component per session: plan, build with tests, check, commit. You don't need to read every line of code, but you do need to check that each piece behaves as promised.

**The loop for every component:**

1. **Ask for a plan, not code.** "Plan the backtester. Don't write code yet. List the files, functions, and the tests you'll write."
2. **Push back on the plan.** Ask "what could make this give misleadingly good results?" before approving.
3. **Build with tests.** "Build it as planned, with tests. Run the tests and show me the output."
4. **Check with a known answer.** Feed it a tiny made-up example where you can work out the right result by hand (e.g. 10 bars, one trade) and confirm the code matches.
5. **Commit.** "Commit this with a clear message."

**Prompts that work well:**

- "Explain what this file does in plain English, then list anything that could go wrong."
- "Review backtester.py for look-ahead bias, as if you were trying to prove it's cheating."
- "This test failed. Explain why before changing anything. Do not edit the test."
- "Show me 5 random trades from the backtest with the bars around each one so I can check them by eye."

**Habits that protect you:**

- Start a fresh session for each component so old context doesn't confuse it.
- When a result looks too good, assume a bug first. In the video, 74% of the early profit turned out to be fake.
- Never give Claude Code your API keys in chat. Put them in `.env` yourself.
- Read the diff of any change to the risk manager or executor yourself, line by line, or ask me to review it here.

## Step 4: Get and clean the data

The goal is one clean file of 1-minute NQ bars from 2010 to today that every later step trusts. Bad data quietly ruins everything after it, so this step gets its own tests.

**Getting it:**

1. Create a Databento account. New users get $125 of free credit for historical data, which should cover this.
2. Put your Databento API key in `.env` yourself.
3. Ask Claude Code to write `data_pipeline.py` to download CME Globex (dataset `GLBX.MDP3`) 1-minute OHLCV bars for NQ and MNQ. Before downloading, check the cost estimate in the Databento portal so you don't spend more than the credit.
4. Save the raw download untouched, then write a cleaned copy (Parquet format is fast and small).

**Problems to handle, and what to tell Claude Code:**

- **Contract rolls.** NQ is a series of quarterly contracts (March, June, September, December). Raw data mixes them, which can make prices appear to jump. Ask for a continuous series that switches to the next contract on a fixed, documented rule, and records the price gap at each roll so the backtester never treats a roll as a trade.
- **Time zones.** Store everything in UTC. Convert to Chicago time only for session rules (the 15:10 close). The US and UK change clocks on different dates, so London-to-Chicago is usually 6 hours but sometimes 5. Never hard-code a London offset.
- **Missing bars.** Quiet minutes may have no bar. The pipeline should report gaps rather than invent prices.
- **Holidays and half days.** Mark them so the backtester doesn't expect normal hours.

**Checks to have Claude Code write as tests:**

- Every bar has high ≥ open/close ≥ low, and volume ≥ 0.
- No duplicate timestamps; timestamps strictly increase.
- A chart of the continuous series has no unexplained jumps at roll dates.
- A few prices match a published daily close for the same date.

When this passes, commit and don't change the cleaned data again without re-running all research. Results only compare fairly on identical data.

## Step 5: Build a backtester that can't lie

The backtester is the most important piece you'll build, because every decision you make later trusts its numbers. Build it before any strategy exists, using a dummy strategy that trades at random.

**How it should work:** step through the bars one at a time. At each bar the strategy sees only bars up to and including that one, and may request an order. The order fills on the next bar, never the current one.

**Rules to build in (each one should have a test):**

| Rule | Why it matters |
| --- | --- |
| Signal on a bar's close, fill at the next bar's open | Stops the strategy trading on a price it couldn't have known in time |
| Slippage: at least 1 tick against you per side, configurable | Real fills are worse than the chart price, especially on stops |
| Fees per contract per side, read from config | Small per trade, large across hundreds of trades |
| Stop and target both inside one bar → stop counts first | 1-minute bars don't show which happened first; assume the worse |
| Stop orders fill at the stop price or worse if the bar gaps through it | A stop is not a guaranteed price |
| Every position closed by 15:10 Chicago time | Topstep's daily flat rule |
| Contract values from config: NQ 0.25 tick = $5 ($20/point); MNQ 0.25 tick = $0.50 ($2/point) | Wrong multipliers make every result wrong by 10x |
| No trades across a contract roll | Avoids fake profits from the roll gap |

**The look-ahead test.** Ask Claude Code to write a test that changes all bars after a chosen moment and checks that every decision before that moment stays identical. If anything changes, the strategy is peeking at the future.

**Output for each run:** a trade list (entry and exit times, prices, contracts, fees, P&L in dollars and in R), a day-by-day P&L series, and a summary: net profit, win rate, average win and loss, profit factor, expectancy per trade, maximum drawdown, worst day.

**Check it by eye:** ask for 5 random trades with the surrounding bars printed, and confirm each entry and exit price is possible given those bars.

## Step 6: Build the Topstep rules simulator

This tells you, before you spend anything, roughly what share of Trading Combines your strategy would pass and how often a funded account would reach a payout. A strategy can be profitable over 15 years and still fail most Combines, because one bad week breaches the drawdown.

**Keep the rules in a config file, never in code.** Topstep changes its rules, and you'll want to test different account sizes. Example for the $50K Combine, with figures from third-party reviews in 2026 that you must confirm on Topstep's help centre before relying on them:

```yaml
# config/topstep_50k.yaml - VERIFY every value on help.topstep.com
account_size: 50000
profit_target: 3000          # Combine pass threshold
daily_loss_limit: 1000       # check whether it applies to XFAs on TopstepX
max_loss_limit: 2000         # trails the end-of-day balance high
max_loss_trailing: end_of_day
max_contracts_mini: 5
max_contracts_micro: 50
flat_by_chicago: "15:10"
consistency_rule: null       # fill in from current Topstep rules
payout_rules: null           # min winning days, min profit per day, caps
monthly_fee: 49
activation_fee: 149
```

**How the simulator works:**

1. Take the day-by-day results from the backtester.
2. Start a simulated Combine on a given day and apply the rules each day: stop the day at the daily loss limit, fail the Combine if the trailing maximum loss is breached, pass when the profit target is hit.
3. Repeat with a new start date every trading day across the history, so you see thousands of Combines that began in good and bad markets.
4. For each pass, continue into a simulated Express Funded Account and record whether it reaches the payout conditions before breaching.
5. Also shuffle the order of trading days many times (a Monte Carlo test) to see how much depends on luck of sequence.

**What it reports:**

- Combine pass rate, and how many days a pass usually takes.
- Payout rate for funded accounts, and the typical first payout.
- Expected cost per pass: monthly fees plus resets, divided by passes.
- Expected profit or loss per attempt after all fees.

Compare against Topstep's published 2025 figures: 16.8% of Combines passed and 33.3% of funded traders got a payout. A strategy is only worth paying for if it clearly beats those numbers out of sample.

## Step 7: Build the validation tests and the journal

These tools decide whether a strategy is real or a lucky fit to old data. Build them now so every future strategy faces the same exam.

**Split the history once, and write it down:**

| Period | Use |
| --- | --- |
| 2010 – 2018 | Development: try ideas, tune settings |
| 2019 – 2022 | Validation: check a few finalists, no re-tuning after looking |
| 2023 – today | Final holdout: run once, on one frozen strategy, at the very end |

**Tests to build into `validation.py`:**

- **Coin-flip test:** run random entries with the same stop, target, holding time and number of trades, thousands of times. The strategy should beat at least 95% of the random runs.
- **Sensitivity test:** move each setting up and down by about 20%. A real edge degrades gradually; a lucky fit collapses.
- **Walk-forward test:** tune on a few years, test on the next year, slide forward, repeat. Only the test years count.
- **Cost stress test:** double the slippage. If profit disappears, the edge is too thin to survive live trading.

**The journal** (simple CSV or SQLite files in `journal/`, never edited after writing):

- **Run log:** date, strategy name and version, settings, data period, all summary numbers, Topstep simulator results.
- **Strategy versions:** each time the rules change, a new version number. Results from different versions are never mixed.
- **Live decisions (later):** every trade and every no-trade decision with timestamps, prices, size, planned stop and target, and the actual fill.

Ask Claude Code to make each backtest automatically add a row to the run log. Then you can never quietly forget the 20 versions that failed, which is how most people fool themselves.

## Step 8: Build the live system

Every order passes through a risk manager that sits between the strategy and Topstep and can say no. The strategy only ever suggests trades; it never talks to the API itself.

&#91;embedded content: live system · how an order flows\]

The strategy never talks to Topstep directly; the reconciler can stop new trades whenever the bot's view and Topstep's disagree.

**API client (`api_client.py`).** Ask Claude Code to build it from ProjectX's official API documentation (give it the link; don't let it work from memory, because details change). Build in this order:

1. Log in with your API key from `.env` and read account details. Read-only, nothing else.
2. Stream live prices and build 1-minute bars. Compare them with TopstepX's chart for an hour to confirm they match.
3. Read open positions and working orders.
4. Only then add placing and cancelling orders, tested on a practice or Combine account at 1 micro contract.

**Risk manager (`risk_manager.py`).** Your own limits, stricter than Topstep's, kept in `config/risk.yaml`. Suggested starting rules:

- Stop opening trades once the day's loss (realised plus open) reaches half the daily loss limit.
- Stop opening trades well before the trailing maximum loss is near.
- Flatten everything at 15:00 Chicago time, 10 minutes before Topstep's cutoff.
- Cap contracts per trade and trades per day.
- Refuse any order without a stop attached.
- Refuse to trade if the last price update is more than about 2 minutes old, or if the bot's view of positions doesn't match Topstep's.

**Order executor (`executor.py`).** Places each entry with a stop (and target, if any) attached as a bracket. Gives every order a unique ID so a retry can never create a duplicate. If the stop isn't confirmed within a few seconds, it closes the position immediately.

**Reconciler (`reconciler.py`).** On start-up and every 30 seconds or so, compares positions and orders with what Topstep reports. Any mismatch stops new trading and alerts you.

**Kill switch.** A one-command way to cancel all orders, close all positions and stop the bot, e.g. a `flatten_all.py` script, tested regularly. Keep TopstepX open in your browser as a manual backup.

**Alerts (`alerts.py`).** Discord webhook messages for every entry, exit, error and risk-limit hit, plus an end-of-day summary.

**Several accounts.** To run up to 5 Express Funded Accounts, send the same trade, in the same direction, to each. Never hold opposite positions across accounts. Each account needs its own risk checks, since balances differ.

**Run modes.** `run_bot.py` should have a dry-run mode that does everything except send orders, logging what it would have done. This is the default.

## Step 9: Test in stages, then run it day to day

Move up one rung at a time, and only when the rung below has passed. Dropping back a rung after a surprise is normal.

1. **All automated tests pass**, including the look-ahead test.
2. **Research passes:** validation-period results beat the coin-flip test, survive doubled slippage, and the simulator's Combine pass rate clearly beats 16.8%.
3. **Freeze the strategy** as a numbered version. Run the final holdout once. Any later change means a new version and new tests.
4. **Dry run on live prices for at least 2 weeks.** The bot logs what it would have traded. Afterwards, run the backtester on the same days: the trades should match. Mismatches are bugs to fix now.
5. **One Trading Combine at 1 micro contract.** Here you pay for the first time ($49 Combine, $14.50 API). Check every fill against the plan, and check the stop was attached every time.
6. **Full planned size**, still inside the Combine.
7. **Express Funded Account(s).** Add further accounts one at a time, up to 5, only after the first one behaves as expected.

**Running it from the UK:**

- The US stock market opens at 14:30 London. Topstep's flat deadline of 15:10 Chicago is usually 21:10 London, but 20:10 for a few weeks each year (in March and around late October) when the US and UK clocks change on different dates. The bot works in Chicago time, so it handles this; your own schedule needs to as well.
- The computer must be on, awake and online for the whole trading window. Turn off sleep, use a wired connection if possible, and don't run updates during the session.
- A daily routine: start the bot before your trading window and check its first status message; glance at Discord alerts; after the close, check the end-of-day summary against the TopstepX dashboard.
- A weekly review: compare live results with what the backtest predicted for the same week, using the journal.

**Where Claude in Chrome fits:** reading Topstep and ProjectX documentation, checking rule changes, and looking at your TopstepX dashboard to summarise positions or results. Not clicking buy or sell: orders go through the API, where the risk manager can check them.

## Mistakes to avoid, and the build checklist

**Common ways this goes wrong:**

- **Trusting a beautiful backtest.** Almost always a bug: look-ahead, missing costs, or a roll treated as a trade.
- **Testing many ideas on the same years** until one looks good. Count every attempt in the journal; the more you try, the higher the bar.
- **Breaking Topstep's rules, not the market.** The video's two blown accounts came from a prop-firm mistake. The simulator and risk manager exist for this.
- **Position size too big to survive a normal losing streak.** Passing fast usually means sizing big, which also means failing fast.
- **Letting Claude Code edit tests or limits to "fix" a problem.** The rulebook forbids it; still check every diff to those files.
- **Running on a VPS or cloud server.** Against Topstep's terms.
- **Changing the strategy after a few bad days.** That's a new version and it starts the testing ladder again.

**Build checklist:**

- [ ] Claude Pro, VS Code, Claude Code, Python and git installed
- [ ] Project folder, git repository and CLAUDE.md created
- [ ] Databento data downloaded, cleaned and passing all data tests
- [ ] Backtester built and passing the look-ahead and known-answer tests
- [ ] Topstep rules config checked against Topstep's help centre
- [ ] Topstep simulator built and tested with the dummy strategy
- [ ] Validation tests and journal built
- [ ] Strategy interface ready (strategy work starts here)
- [ ] API client working in read-only mode
- [ ] Risk manager, executor, reconciler, kill switch and alerts built and tested
- [ ] Two weeks of dry run, matching the backtest
- [ ] First Combine at 1 micro contract
