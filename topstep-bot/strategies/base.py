"""The interface every strategy follows."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal, Optional


@dataclass
class Signal:
    side: Literal["buy", "sell", "flat"]
    contracts: int = 0
    stop: Optional[float] = None
    target: Optional[float] = None


class Strategy(ABC):
    name: str = "base"

    @abstractmethod
    def on_bar(self, bar: dict) -> Optional[Signal]:
        """Called once per closed bar. Return a Signal or None."""
