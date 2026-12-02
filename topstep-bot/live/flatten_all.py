"""Kill switch (Step 8): cancel all orders, close all positions, stop the bot.

    python -m live.flatten_all

Writes the STOP file (the bot's main loop checks it every cycle and stops),
then asks the broker to cancel everything and close everything. With no real
client yet it explains that and exits with code 2; the STOP file is still
written so a running bot halts.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from live.alerts import Alerts  # noqa: E402
from live.broker import BrokerClient  # noqa: E402

STOP_FILE = ROOT / "STOP"


def write_stop_file(path: Path = STOP_FILE) -> None:
    path.write_text("stop requested\n", encoding="utf-8")


def flatten_everything(broker: BrokerClient, alerts: Alerts | None = None,
                       reason: str = "kill_switch") -> dict:
    """Cancel all working orders and close all positions; report what is left."""
    broker.flatten_all(reason)
    left = {"positions": broker.positions(), "orders": broker.working_orders()}
    if alerts:
        alerts.send("kill_switch", f"{reason}: positions left {len(left['positions'])}, "
                    f"orders left {len(left['orders'])}")
    return left


def main(argv=None, broker: BrokerClient | None = None,
         stop_file: Path = STOP_FILE) -> int:
    write_stop_file(stop_file)
    alerts = Alerts()
    try:
        if broker is None:
            from live.api_client import ProjectXClient
            broker = ProjectXClient()
        left = flatten_everything(broker, alerts)
    except NotImplementedError as exc:
        print(f"STOP file written ({stop_file}). Could not flatten: {exc}")
        print("Flatten by hand in TopstepX until the real client is built.")
        return 2
    return 0 if not left["positions"] and not left["orders"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
