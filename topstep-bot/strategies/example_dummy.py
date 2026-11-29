"""A do-nothing strategy for testing the plumbing."""
from typing import Optional

from strategies.base import Signal, Strategy


class DummyStrategy(Strategy):
    name = "dummy"

    def on_bar(self, bar: dict) -> Optional[Signal]:
        return None
