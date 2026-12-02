"""flowsd — the systemd user service that owns all triggers.

Starts at login, loads every automation from
``~/.local/share/flows/automations/``, watches charging / Wi-Fi / time,
and runs matching automations through the engine. The GUI app does not
need to stay open; closing it changes nothing about scheduled
automations. Run history is kept locally (last 50 runs per automation)
and shown in the Automation list.

Install: ``systemctl --user enable --now flowsd`` (see systemd/flowsd.service).
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from .engine import Context, run_automation
from .ha import HAClient
from .model import Automation, default_data_dir, load_all
from .places import PlaceStore
from .providers import load_providers
from .triggers import (DBusWatcher, TriggerWatcher, read_power_supply,
                       read_wifi_ssid, seconds_until_next_time_trigger_for)


class History:
    def __init__(self, path: Path):
        self.path = path
        self.entries: dict[str, list[dict]] = {}
        if path.is_file():
            try:
                self.entries = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self.entries = {}

    def record(self, automation_id: str, trace) -> None:
        items = self.entries.setdefault(automation_id, [])
        items.append(trace.to_dict())
        self.entries[automation_id] = items[-50:]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.entries, indent=2) + "\n", encoding="utf-8")


class Daemon:
    def __init__(self, data_dir: Path | None = None, ha_url: str | None = None):
        self.data_dir = data_dir or default_data_dir()
        self.automations: list[Automation] = load_all(self.data_dir / "automations")
        self.places = PlaceStore.load(self.data_dir / "places.json")
        self.history = History(self.data_dir / "history.json")
        self.ha = HAClient(ha_url) if ha_url else None
        self.providers = load_providers(self.data_dir / "addons")
        self._time_fired: set[str] = set()  # (automation, date, time) already run today

    def _context(self) -> Context:
        reading = read_power_supply()
        return Context(now=datetime.now(), charging=reading.charging,
                       battery_pct=reading.battery_pct,
                       wifi_ssid=read_wifi_ssid(), ha=self.ha, places=self.places,
                       providers=self.providers)

    def _matches_trigger(self, automation: Automation, trigger_type: str,
                         reading) -> bool:
        trigger = automation.trigger or {}
        t = trigger.get("type")
        if t != trigger_type:
            return False
        if t == "battery.reached":
            return reading.battery_pct >= int(trigger.get("percent", 100))
        if t == "battery.below":
            return reading.battery_pct < int(trigger.get("percent", 0))
        if t == "wifi.joined":
            return reading.wifi_ssid == trigger.get("ssid")
        if t == "wifi.left":
            return True  # ssid was the network we left; checked by watcher edge
        return True

    def on_event(self, trigger_type: str, reading) -> None:
        ctx = self._context()
        for automation in self.automations:
            if not automation.enabled or not automation.trigger:
                continue
            if not self._matches_trigger(automation, trigger_type, reading):
                continue
            if automation.run_mode == "ask":
                print(f"flowsd: {automation.name} wants to run — "
                      "ask-before-running is not implemented headless; skipping")
                continue
            trace = run_automation(automation, ctx)
            self.history.record(automation.id, trace)
            print(f"flowsd: {automation.name}: {trace.outcome} "
                  f"({'; '.join(b.detail for b in trace.blocks if b.detail)})")

    def check_time_triggers(self) -> None:
        now = datetime.now()
        stamp = now.strftime("%Y-%m-%d %H:%M")
        for automation in self.automations:
            if not automation.enabled or not automation.trigger:
                continue
            trigger = automation.trigger
            if trigger.get("type") != "time.of_day":
                continue
            if trigger.get("time") != now.strftime("%H:%M"):
                continue
            days = trigger.get("days")
            if days and now.strftime("%a") not in days:
                continue
            key = f"{automation.id} {stamp}"
            if key in self._time_fired:
                continue
            self._time_fired.add(key)
            trace = run_automation(automation, self._context())
            self.history.record(automation.id, trace)
            print(f"flowsd: {automation.name}: {trace.outcome}")

    def run(self) -> None:
        print(f"flowsd: loaded {len(self.automations)} automation(s) "
              f"from {self.data_dir / 'automations'}"
              f" + {len(self.providers)} add-on provider(s)")
        # Efficient path first: D-Bus signals wake the daemon only when
        # something actually happens (see triggers.py). Polling is the
        # fallback for systems without Gio / D-Bus.
        if DBusWatcher.available():
            print("flowsd: event-driven triggers via D-Bus (UPower, "
                  "NetworkManager, GeoClue) — no polling")
            import threading
            # Time triggers still need a wake-up, but only at the exact
            # next due time, not every 5 s.
            def time_loop():
                while True:
                    wait = seconds_until_next_time_trigger_for(
                        self.automations, datetime.now())
                    time.sleep(wait if wait is not None else 3600)
                    self.check_time_triggers()
            threading.Thread(target=time_loop, daemon=True).start()
            DBusWatcher(self.on_event).run_forever()
            return
        print("flowsd: D-Bus unavailable — falling back to 5 s polling")
        watcher = TriggerWatcher(self.on_event)
        while True:
            watcher.poll_once()
            self.check_time_triggers()
            # Sleep until the next time trigger is due, capped at 60 s,
            # instead of a fixed 5 s — fewer wake-ups when idle.
            wait = seconds_until_next_time_trigger_for(
                self.automations, datetime.now())
            time.sleep(min(wait, 60) if wait is not None else 60)


def main() -> None:
    import os
    Daemon(ha_url=os.environ.get("FLOWS_HA_URL")).run()


if __name__ == "__main__":
    main()
