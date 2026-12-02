"""Alerts (Step 8): console + log file. Discord is a STUB in this step.

No network code at all: if discord_enabled is switched on, sending raises
NotImplementedError instead of calling out. ALERT_WEBHOOK_URL is never read
here and secrets are never written to the log (known secret values are
redacted from every message).
"""
from __future__ import annotations

import os
from pathlib import Path

EVENTS = ("entry", "exit", "rejection", "forced_exit", "halt", "error",
          "stop_unconfirmed", "kill_switch", "summary")
SECRET_ENV = ("TOPSTEPX_API_KEY", "TOPSTEPX_USERNAME", "ALERT_WEBHOOK_URL",
              "PROJECTX_ACCOUNT_ID")


def redact(text: str) -> str:
    for name in SECRET_ENV:
        val = os.environ.get(name, "")
        if len(val) >= 4:
            text = text.replace(val, "***")
    return text


class Alerts:
    def __init__(self, log_path: Path | None = None, discord_enabled: bool = False,
                 console_events=("halt", "error", "rejection", "forced_exit",
                                 "stop_unconfirmed", "kill_switch", "summary"),
                 quiet: bool = False):
        self.log_path = Path(log_path) if log_path else None
        self.discord_enabled = discord_enabled
        self.console_events = set(console_events)
        self.quiet = quiet
        self.sent: list = []              # (event, message), for tests
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def send(self, event: str, message: str) -> None:
        if event not in EVENTS:
            raise ValueError(f"unknown alert event {event!r}")
        msg = redact(message)
        self.sent.append((event, msg))
        line = f"[{event}] {msg}"
        if not self.quiet and event in self.console_events:
            print(line)
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        if self.discord_enabled:
            raise NotImplementedError(
                "Discord alerts are a stub in this step: no network code. "
                "Build the webhook sender when live testing starts.")

    def count(self, event: str) -> int:
        return sum(1 for e, _ in self.sent if e == event)
