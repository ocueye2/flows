"""Run engine: check conditions once, run actions in order, trace it.

Model copied from Home Assistant (design doc p.3): When / And if / Then.
The trigger gets one look — it is not re-checked later. Conditions are
checked once, at the trigger moment. A failed condition stops the run
silently (recorded as "Skipped — <reason>", shown in the Automation
list, so debugging the common case needs no log-diving).

Every run produces a RunTrace: per-block pass / skip / fail + reason,
shown in the editor with green / grey / red highlighting.
"""
from __future__ import annotations

import math
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime

from .ha import HAClient, HAError
from .model import Automation
from .places import PlaceStore


@dataclass
class BlockResult:
    label: str
    status: str  # passed | skipped | failed
    detail: str = ""


@dataclass
class RunTrace:
    automation_id: str
    started_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    outcome: str = "ran"  # ran | skipped | failed
    blocks: list[BlockResult] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"automation_id": self.automation_id, "started_at": self.started_at,
                "outcome": self.outcome,
                "blocks": [{"label": b.label, "status": b.status, "detail": b.detail}
                           for b in self.blocks]}


class Context:
    """Everything conditions / actions may need to read, injected so the
    engine is testable without a laptop, GeoClue, or a real HA server."""

    def __init__(self, *, now: datetime | None = None, charging: bool = False,
                 battery_pct: int = 100, wifi_ssid: str | None = None,
                 latitude: float | None = None, longitude: float | None = None,
                 ha: HAClient | None = None, places: PlaceStore | None = None,
                 running_apps: set[str] | None = None,
                 providers: list | None = None):
        self.now = now or datetime.now()
        self.charging = charging
        self.battery_pct = battery_pct
        self.wifi_ssid = wifi_ssid
        self.latitude = latitude
        self.longitude = longitude
        self.ha = ha
        self.places = places or PlaceStore.load()
        self.running_apps = running_apps or set()
        self.providers = providers or []
        self.variables: dict = {}

    def provider_for(self, action_type: str):
        for provider in self.providers:
            if action_type in provider.action_types():
                return provider
        return None

    def is_at(self, place_name: str) -> bool:
        place = self.places.get(place_name)
        if place is None or self.latitude is None or self.longitude is None:
            return False
        # Haversine distance; GeoClue over Wi-Fi is coarse, so the
        # 150 m default radius (design doc p.11) is honest about it.
        r = 6371000.0
        dlat = math.radians(place.latitude - self.latitude)
        dlon = math.radians(place.longitude - self.longitude)
        a = (math.sin(dlat / 2) ** 2
             + math.cos(math.radians(self.latitude))
             * math.cos(math.radians(place.latitude)) * math.sin(dlon / 2) ** 2)
        return 2 * r * math.asin(math.sqrt(a)) <= place.radius_m


def _time_in_window(now: datetime, start: str, end: str) -> bool:
    def mins(value: str) -> int:
        h, m = value.split(":")
        return int(h) * 60 + int(m)
    cur, lo, hi = now.hour * 60 + now.minute, mins(start), mins(end)
    return lo <= cur < hi if lo <= hi else cur >= lo or cur < hi


def check_condition(cond: dict, ctx: Context) -> tuple[bool, str]:
    """Return (passed, reason-if-failed)."""
    t = cond.get("type")
    if t == "location.is_at":
        ok = ctx.is_at(cond.get("place", ""))
        return ok, "" if ok else f"Location is not {cond.get('place')}"
    if t == "location.is_not_at":
        ok = not ctx.is_at(cond.get("place", ""))
        return ok, "" if ok else f"Location is {cond.get('place')}"
    if t == "time.between":
        ok = _time_in_window(ctx.now, cond["from"], cond["to"])
        return ok, "" if ok else "Outside time window"
    if t == "time.after":
        ok = _time_in_window(ctx.now, cond["time"], "23:59")
        return ok, "" if ok else f"Before {cond['time']}"
    if t == "time.before":
        ok = _time_in_window(ctx.now, "00:00", cond["time"])
        return ok, "" if ok else f"After {cond['time']}"
    if t == "day.is_one_of":
        ok = ctx.now.strftime("%a") in cond.get("days", [])
        return ok, "" if ok else "Not a scheduled day"
    if t == "battery.above":
        ok = ctx.battery_pct >= int(cond.get("percent", 0))
        return ok, "" if ok else f"Battery {ctx.battery_pct}%"
    if t == "battery.below":
        ok = ctx.battery_pct < int(cond.get("percent", 100))
        return ok, "" if ok else f"Battery {ctx.battery_pct}%"
    if t == "battery.is_charging":
        return ctx.charging, "" if ctx.charging else "Not charging"
    if t == "network.is":
        ok = ctx.wifi_ssid == cond.get("ssid")
        return ok, "" if ok else f"Not on {cond.get('ssid')}"
    if t == "network.is_not":
        ok = ctx.wifi_ssid != cond.get("ssid")
        return ok, "" if ok else f"On {cond.get('ssid')}"
    if t == "app.is_running":
        ok = cond.get("app") in ctx.running_apps
        return ok, "" if ok else f"{cond.get('app')} is not running"
    if t == "homeassistant.state_is":
        if ctx.ha is None:
            return False, "Home Assistant not connected"
        state = ctx.ha.get_state(cond["entity"])
        ok = state == cond.get("state")
        return ok, "" if ok else f"{cond['entity']} is {state}"
    if t == "group.all":
        for sub in cond.get("conditions", []):
            ok, reason = check_condition(sub, ctx)
            if not ok:
                return False, reason
        return True, ""
    if t == "group.any":
        reasons = []
        for sub in cond.get("conditions", []):
            ok, reason = check_condition(sub, ctx)
            if ok:
                return True, ""
            reasons.append(reason)
        return False, "; ".join(reasons)
    if t == "group.not":
        sub = cond.get("condition", {})
        ok, _ = check_condition(sub, ctx)
        return (not ok), "" if not ok else "Condition held"
    return False, f"Unknown condition {t!r}"


def _notify(text: str) -> None:
    try:
        subprocess.run(["notify-send", "Flows", text], check=False,
                       timeout=5, capture_output=True)
    except Exception:
        print(f"Flows: {text}")


def run_action(action: dict, ctx: Context) -> BlockResult:
    t = action.get("type", "")
    label = action.get("label") or t
    try:
        if t == "homeassistant.turn_on":
            if ctx.ha is None:
                return BlockResult(label, "failed", "Home Assistant not connected")
            ctx.ha.turn_on(action["entity"], action.get("data"))
            return BlockResult(label, "passed", action["entity"])
        if t == "homeassistant.turn_off":
            if ctx.ha is None:
                return BlockResult(label, "failed", "Home Assistant not connected")
            ctx.ha.turn_off(action["entity"])
            return BlockResult(label, "passed", action["entity"])
        if t == "homeassistant.toggle":
            if ctx.ha is None:
                return BlockResult(label, "failed", "Home Assistant not connected")
            ctx.ha.toggle(action["entity"])
            return BlockResult(label, "passed", action["entity"])
        if t == "homeassistant.call_service":
            if ctx.ha is None:
                return BlockResult(label, "failed", "Home Assistant not connected")
            domain, service = action["service"].split("/", 1)
            ctx.ha.call_service(domain, service, action["entity"], action.get("data"))
            return BlockResult(label, "passed", action["service"])
        if t == "homeassistant.activate_scene":
            if ctx.ha is None:
                return BlockResult(label, "failed", "Home Assistant not connected")
            ctx.ha.activate_scene(action["entity"])
            return BlockResult(label, "passed", action["entity"])
        if t == "homeassistant.run_script":
            if ctx.ha is None:
                return BlockResult(label, "failed", "Home Assistant not connected")
            ctx.ha.run_script(action["entity"])
            return BlockResult(label, "passed", action["entity"])
        if t == "system.notify":
            _notify(action.get("text", ""))
            return BlockResult(label, "passed")
        if t == "system.open_url":
            subprocess.Popen(["xdg-open", action["url"]])
            return BlockResult(label, "passed", action["url"])
        if t == "system.open_app":
            subprocess.Popen(action["command"].split())
            return BlockResult(label, "passed", action["command"])
        if t == "system.lock_screen":
            subprocess.run(["loginctl", "lock-session"], check=False, timeout=5)
            return BlockResult(label, "passed")
        if t == "logic.wait":
            time.sleep(float(action.get("seconds", 1)))
            return BlockResult(label, "passed")
        if t == "logic.set_variable":
            ctx.variables[action["name"]] = action.get("value")
            return BlockResult(label, "passed")
        if t == "logic.stop":
            return BlockResult(label, "passed", "stopped here")
        if t == "scripting.run_shell":
            # Labelled dangerous in the UI; runs exactly what it says.
            result = subprocess.run(action["command"], shell=True, timeout=60,
                                    capture_output=True, text=True)
            if result.returncode != 0:
                return BlockResult(label, "failed",
                                   result.stderr.strip()[:200] or f"exit {result.returncode}")
            return BlockResult(label, "passed")
        # Add-on providers (see providers.py): a namespaced action type
        # like "webhook.post" is dispatched to the add-on that declared
        # it. Built-ins above win; unknown types fail visibly.
        provider = ctx.provider_for(t)
        if provider is not None:
            from .providers import call_handler
            return call_handler(provider, action, ctx)
        return BlockResult(label, "failed", f"Action {t!r} not implemented in v1")
    except HAError as exc:
        return BlockResult(label, "failed", str(exc))
    except Exception as exc:  # keep one bad action from killing the trace
        return BlockResult(label, "failed", str(exc))


def run_automation(automation: Automation, ctx: Context) -> RunTrace:
    """Run once: conditions, then actions in order. Never raises."""
    trace = RunTrace(automation_id=automation.id)
    for cond in automation.conditions:
        ok, reason = check_condition(cond, ctx)
        trace.blocks.append(BlockResult(f"if {cond.get('type')}",
                                        "passed" if ok else "skipped", reason))
        if not ok:
            trace.outcome = "skipped"
            return trace
    for action in automation.actions:
        result = run_action(action, ctx)
        trace.blocks.append(result)
        if result.status == "failed":
            trace.outcome = "failed"
            return trace
        if action.get("type") == "logic.stop":
            break
    trace.outcome = "ran"
    return trace
