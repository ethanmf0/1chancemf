"""TopstepX / ProjectX client: NOT BUILT. Needs TopstepX API access.

Every method raises NotImplementedError. Build it from the official ProjectX
API documentation, not from memory; do not guess endpoints.

Notes for whoever builds it:
* place_bracket takes stop/target as TICK distances from the FILL price (as
  the backtester and Signal do). The real client converts ticks to prices
  after the fill, or attaches the stop after the fill, whichever the official
  ProjectX API supports. The executor's stop-confirm watchdog covers the gap.
* Credentials come from .env only (names in .env.example): TOPSTEPX_USERNAME,
  TOPSTEPX_API_KEY, PROJECTX_ACCOUNT_ID. Never log them (live/alerts.py
  redacts known secrets).
* Warm-up: the real client must replay at least 30 prior sessions of bars
  before trading, for stateful strategies such as mkt_intraday_mom.
* Build order from docs/BUILD_GUIDE.md: read-only account details first, then
  streaming bars, then positions/orders, and only then placing orders on a
  practice or Combine account at 1 micro.
"""
from __future__ import annotations

import os
from pathlib import Path

from live.broker import BrokerClient

NEEDS_API = ("Needs TopstepX API access. Build from the official ProjectX API "
             "documentation, not from memory.")


class ProjectXClient(BrokerClient):
    def __init__(self, env_file: Path | None | str = ".env"):
        """Reads credential NAMES from the environment (.env). No network."""
        if env_file:
            try:
                from dotenv import load_dotenv
                load_dotenv(env_file)
            except ImportError:            # python-dotenv is optional here
                pass
        self.has_credentials = all(os.environ.get(k) for k in
                                   ("TOPSTEPX_USERNAME", "TOPSTEPX_API_KEY"))

    def account(self): raise NotImplementedError(NEEDS_API)
    def positions(self): raise NotImplementedError(NEEDS_API)
    def working_orders(self): raise NotImplementedError(NEEDS_API)
    def place_bracket(self, side, contracts, stop_ticks, target_ticks,
                      client_order_id): raise NotImplementedError(NEEDS_API)
    def close_position(self, client_order_id, reason="signal"): raise NotImplementedError(NEEDS_API)
    def cancel(self, order_id): raise NotImplementedError(NEEDS_API)
    def flatten_all(self, reason="flatten"): raise NotImplementedError(NEEDS_API)
    def events(self, since=0): raise NotImplementedError(NEEDS_API)
    def last_bar(self): raise NotImplementedError(NEEDS_API)
    def bar_arrays(self): raise NotImplementedError(NEEDS_API)
    def now(self): raise NotImplementedError(NEEDS_API)
    def sleep(self, seconds): raise NotImplementedError(NEEDS_API)
