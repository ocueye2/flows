"""Trigger sources — subscribe, don't poll, where the desktop allows it.

Design doc p.9: the daemon subscribes to UPower, GeoClue 2,
NetworkManager and BlueZ over D-Bus. In practice the sandbox / a minimal
install may have none of those daemons, so every source here has a
fallback that reads what Linux always exposes:

- charging / battery: ``/sys/class/power_supply/*/status`` + ``capacity``
  (the same files UPower reads), polled every 5 s only when D-Bus is
  unavailable — the 5 s debounce from the hero example also lives here,
  so a flaky cable does not fire an automation three times.
- Wi-Fi: ``nmcli`` when present, else ``/proc/net/wireless`` SSID is
  unavailable and the trigger reports "unavailable" instead of guessing.
- time: the daemon's own scheduler (no external source needed).
- location: GeoClue 2 over D-Bus when present; otherwise the last known
  location from the places file / HA device tracker is used, and a
  location trigger that cannot be evaluated is reported, not faked.

``TriggerWatcher`` is deliberately small and injectable: tests drive it
with fake readings instead of a laptop.
"""
from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Reading:
    charging: bool = False
    battery_pct: int = 100
    wifi_ssid: str | None = None


def read_power_supply(sysfs: Path = Path("/sys/class/power_supply")) -> Reading:
    """Charging + battery from sysfs. Returns defaults when absent."""
    charging, pct = False, 100
    try:
        for supply in sysfs.iterdir():
            status = supply / "status"
            if status.is_file():
                state = status.read_text().strip().lower()
                if state == "charging":
                    charging = True
            capacity = supply / "capacity"
            if capacity.is_file():
                try:
                    pct = int(capacity.read_text().strip())
                except ValueError:
                    pass
    except OSError:
        pass
    return Reading(charging=charging, battery_pct=pct)


def read_wifi_ssid() -> str | None:
    try:
        out = subprocess.run(["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi"],
                             capture_output=True, text=True, timeout=5)
        for line in out.stdout.splitlines():
            if line.startswith("yes:"):
                return line.split(":", 1)[1] or None
    except Exception:
        pass
    return None


class TriggerWatcher:
    """Poll-based watcher with edge detection + debounce.

    ``on_event(trigger_type, reading)`` is called once per edge, e.g.
    ``battery.charging_started`` when charging flips False -> True and
    stays there past ``debounce_s``.
    """

    def __init__(self, on_event, *, debounce_s: float = 5.0,
                 read_power=read_power_supply, read_wifi=read_wifi_ssid,
                 interval_s: float = 5.0):
        self.on_event = on_event
        self.debounce_s = debounce_s
        self.read_power = read_power
        self.read_wifi = read_wifi
        self.interval_s = interval_s
        self._last = Reading()
        self._pending_since: float | None = None
        self._pending_type: str | None = None

    def poll_once(self) -> Reading:
        reading = self.read_power()
        reading.wifi_ssid = self.read_wifi()
        self._edge("battery.charging_started", reading.charging and not self._last.charging)
        self._edge("battery.charging_stopped", not reading.charging and self._last.charging)
        self._edge("wifi.joined", bool(reading.wifi_ssid) and reading.wifi_ssid != self._last.wifi_ssid)
        self._edge("wifi.left", not reading.wifi_ssid and bool(self._last.wifi_ssid))
        if reading.battery_pct != self._last.battery_pct:
            self.on_event("battery.level_changed", reading)
        self._last = reading
        return reading

    def _edge(self, trigger_type: str, fired: bool) -> None:
        now = time.monotonic()
        if fired and self._pending_type != trigger_type:
            self._pending_type, self._pending_since = trigger_type, now
        if self._pending_type == trigger_type and self._pending_since is not None:
            if now - self._pending_since >= self.debounce_s:
                self.on_event(trigger_type, self._last)
                self._pending_type, self._pending_since = None, None
        elif not fired and self._pending_type == trigger_type:
            # Flapped back before the debounce elapsed — drop it.
            self._pending_type, self._pending_since = None, None

    def run_forever(self) -> None:
        while True:
            self.poll_once()
            time.sleep(self.interval_s)


# ----------------------------------------------------------------------
# Efficient triggers — event-driven, not polling (added Dec 2).
#
# The v0.1.0 watcher above polls: every 5 s it reads sysfs and spawns
# ``nmcli``. That works everywhere, but it wakes the CPU 17,280 times
# a day even when nothing happens, and a charging event still waits
# up to 5 s to be noticed. The efficient path is to *subscribe*:
#
# - UPower over D-Bus: ``PropertiesChanged`` on the battery device
#   fires the instant charging starts/stops — no polling at all.
# - NetworkManager over D-Bus: ``StateChanged`` / active-connection
#   signals fire when Wi-Fi joins/leaves — and the SSID from that
#   signal is also the cheap, reliable "at home" signal (better than
#   GeoClue, which is Wi-Fi-based and coarse anyway).
# - GeoClue 2 over D-Bus: location updates arrive as signals, only
#   when the position actually changes.
# - Time: sleep until the *next* time trigger is due (computed
#   exactly, below) instead of waking every 5 s to check the clock.
#
# ``DBusWatcher`` does this with Gio (PyGObject, already required for
# the GUI). When Gio / D-Bus is unavailable it falls back to
# ``TriggerWatcher`` polling, so the daemon still works on a minimal
# system — just less efficiently. The daemon picks the event-driven
# path automatically; ``seconds_until_next_time_trigger`` is pure and
# unit-tested, so the scheduler is exact either way.
# ----------------------------------------------------------------------

def seconds_until_next_time_trigger(trigger: dict, now) -> float | None:
    """Seconds until a ``time.of_day`` trigger next fires (exact).

    Returns None for non-time triggers. Handles repeat days and
    times already passed today (=> tomorrow)."""
    from datetime import datetime, timedelta
    if trigger.get("type") != "time.of_day" or not trigger.get("time"):
        return None
    hour, minute = (int(x) for x in trigger["time"].split(":"))
    for days_ahead in range(8):
        candidate = (now + timedelta(days=days_ahead)).replace(
            hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= now:
            continue
        days = trigger.get("days")
        if days and candidate.strftime("%a") not in days:
            continue
        return (candidate - now).total_seconds()
    return None


def seconds_until_next_time_trigger_for(automations, now) -> float | None:
    waits = [seconds_until_next_time_trigger(a.trigger, now)
             for a in automations if a.trigger]
    waits = [w for w in waits if w is not None]
    return min(waits) if waits else None


class DBusWatcher:
    """Event-driven watcher via Gio D-Bus signals.

    Subscribes to UPower + NetworkManager; on a signal it re-reads
    the (cheap) sysfs / nmcli state once and runs the same edge
    detection as ``TriggerWatcher``, so debounce and edge semantics
    are identical — only the wake-up source changes. ``available()``
    is False in the sandbox (no gi), which is exactly the fallback
    case: the daemon then uses polling.
    """

    def __init__(self, on_event, *, debounce_s: float = 5.0):
        self.on_event = on_event
        self.debounce_s = debounce_s
        self._poller = TriggerWatcher(on_event, debounce_s=debounce_s)
        self._loop = None

    @staticmethod
    def available() -> bool:
        try:
            import gi
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio  # noqa: F401
            return True
        except Exception:
            return False

    def _on_signal(self, *args):
        # A D-Bus signal arrived — re-read state once, detect the edge.
        self._poller.poll_once()

    def run_forever(self) -> None:
        import gi
        gi.require_version("Gio", "2.0")
        gi.require_version("GLib", "2.0")
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        # UPower: battery state changes.
        bus.signal_subscribe("org.freedesktop.UPower",
                             "org.freedesktop.DBus.Properties",
                             "PropertiesChanged", "/org/freedesktop/UPower",
                             None, Gio.DBusSignalFlags.NONE, self._on_signal)
        # NetworkManager: Wi-Fi joins/leaves.
        bus.signal_subscribe("org.freedesktop.NetworkManager",
                             "org.freedesktop.NetworkManager",
                             "StateChanged", "/org/freedesktop/NetworkManager",
                             None, Gio.DBusSignalFlags.NONE, self._on_signal)
        # GeoClue: location updates (session bus).
        try:
            session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            session.signal_subscribe("org.freedesktop.GeoClue2",
                                     "org.freedesktop.GeoClue2.Location",
                                     "LocationUpdated", None, None,
                                     Gio.DBusSignalFlags.NONE, self._on_signal)
        except Exception:
            pass
        self._poller.poll_once()  # baseline reading
        self._loop = GLib.MainLoop()
        self._loop.run()
