# CLAUDE.md — topstep-bot rulebook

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
- Write every plan to journal/handoff/plan.md before asking for approval.
- Write tests alongside every module. Run them before saying it works.
- Keep changes small. Tell me which files you changed and why.
- All times stored in UTC; convert to Chicago time for session rules.
- After each task, write a short summary to journal/handoff/result.md,
  then commit. If journal/handoff/review.md exists, read it before
  starting work.
- After any run that writes results, make sure journal/strategy_results.xlsx
  was refreshed (python -m research.export_results).
