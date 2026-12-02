"""One human-readable JSON file per automation — trigger included.

This is the deliberate fix for Apple Shortcuts' split format, where an
exported shortcut holds the actions but its trigger lives separately in
the app database. Here trigger, conditions and actions live in one file
under ``~/.local/share/flows/automations/`` (see ``places.py`` for why
places live in a separate file: sharing an automation must never share
where you live).

Schema (v1, stable key order, no timestamps inside the logic)::

    {
      "id": "desk-on-when-i-sit-down",
      "name": "Desk On When I Sit Down",
      "color": "pink", "icon": "desk-lamp",
      "run_mode": "immediately",          # or "ask"
      "trigger": {"type": "battery.charging_started", "debounce_s": 5},
      "conditions": [
        {"type": "location.is_at", "place": "home"},
        {"type": "time.between", "from": "07:00", "to": "23:00"},
      ],
      "actions": [
        {"type": "homeassistant.turn_on", "entity": "light.desk",
         "data": {"brightness_pct": 100}},
        {"type": "system.notify", "text": "Desk is on"},
      ],
    }

Shortcuts (no trigger) are the same file with ``trigger`` omitted / null.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

VALID_COLORS = {
    "red", "orange", "yellow", "green", "teal", "blue", "purple", "pink",
    "gray", "brown",
}
VALID_RUN_MODES = {"immediately", "ask"}

# Trigger types shipped in v1 (see design doc, p.7). Types not in this
# set are rejected on load so a typo fails loudly instead of silently
# never firing.
VALID_TRIGGERS = {
    "time.of_day",
    "battery.charging_started", "battery.charging_stopped",
    "battery.reached", "battery.below",
    "location.arrived", "location.left",
    "wifi.joined", "wifi.left",
    "app.opened", "app.closed",
    "bluetooth.connected", "bluetooth.disconnected",
    "file.changed",
    "manual",  # tap / keybind / CLI — a shortcut, not an automation
    "homeassistant.state_changed",
}
VALID_CONDITIONS = {
    "location.is_at", "location.is_not_at",
    "time.between", "time.after", "time.before",
    "day.is_one_of",
    "battery.above", "battery.below", "battery.is_charging",
    "network.is", "network.is_not",
    "app.is_running",
    "homeassistant.state_is",
    "group.all", "group.any", "group.not",
}
VALID_ACTIONS = {
    "homeassistant.turn_on", "homeassistant.turn_off",
    "homeassistant.toggle", "homeassistant.call_service",
    "homeassistant.activate_scene", "homeassistant.run_script",
    "system.notify", "system.open_app", "system.open_url",
    "system.open_file", "system.set_volume", "system.lock_screen",
    "system.do_not_disturb",
    "files.move", "files.copy", "web.get_contents", "web.json_field",
    "logic.if", "logic.wait", "logic.repeat", "logic.set_variable",
    "logic.stop", "logic.run_shortcut",
    "scripting.run_shell",
}


def _slug(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return value or "untitled"


@dataclass
class Automation:
    id: str
    name: str
    color: str = "blue"
    icon: str = "bolt"
    run_mode: str = "immediately"  # immediately | ask
    trigger: dict | None = None
    conditions: list[dict] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)
    enabled: bool = True

    def __post_init__(self) -> None:
        if not self.id:
            self.id = _slug(self.name)
        if self.color not in VALID_COLORS:
            raise ValueError(f"unknown color {self.color!r}")
        if self.run_mode not in VALID_RUN_MODES:
            raise ValueError(f"unknown run_mode {self.run_mode!r}")
        if self.trigger is not None and self.trigger.get("type") not in VALID_TRIGGERS:
            raise ValueError(f"unknown trigger {self.trigger.get('type')!r}")
        for cond in self.conditions:
            if cond.get("type") not in VALID_CONDITIONS:
                raise ValueError(f"unknown condition {cond.get('type')!r}")
        for action in self.actions:
            t = action.get("type", "")
            if t in VALID_ACTIONS:
                continue
            # Add-on actions (providers.py) are namespaced types like
            # "webhook.post" that no built-in declares. They pass
            # validation here and are dispatched at run time; a type
            # with a built-in prefix (homeassistant./system./...) that
            # is not a known built-in is still a typo and fails loudly.
            if "." in t and not t.split(".", 1)[0] in {
                    "homeassistant", "system", "files", "web", "logic", "scripting"}:
                continue
            raise ValueError(f"unknown action {t!r}")

    @property
    def is_automation(self) -> bool:
        return self.trigger is not None

    @property
    def has_shell(self) -> bool:
        """Shell actions are labelled dangerous in the UI (design doc p.10)."""
        return any(a.get("type") == "scripting.run_shell" for a in self.actions)

    def sentence(self) -> str:
        """Plain-words summary, as shown at the top of the editor."""
        if not self.trigger:
            return f"Run {self.name} when tapped"
        t = _describe_trigger(self.trigger)
        if self.conditions:
            c = " and ".join(_describe_condition(x) for x in self.conditions)
            return f"When {t}, if {c}, then run {len(self.actions)} action(s)"
        return f"When {t}, then run {len(self.actions)} action(s)"

    def to_dict(self) -> dict:
        data: dict = {
            "id": self.id, "name": self.name, "color": self.color,
            "icon": self.icon, "run_mode": self.run_mode,
            "trigger": self.trigger, "conditions": self.conditions,
            "actions": self.actions,
        }
        if not self.enabled:
            data["enabled"] = False
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Automation":
        return cls(
            id=data.get("id") or _slug(data.get("name", "")),
            name=data["name"], color=data.get("color", "blue"),
            icon=data.get("icon", "bolt"),
            run_mode=data.get("run_mode", "immediately"),
            trigger=data.get("trigger"),
            conditions=list(data.get("conditions") or []),
            actions=list(data.get("actions") or []),
            enabled=data.get("enabled", True),
        )

    @classmethod
    def load(cls, path: str | Path) -> "Automation":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Stable key order + indent: git diffs show the real change.
        path.write_text(
            json.dumps(self.to_dict(), indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )


def _describe_trigger(trigger: dict) -> str:
    t = trigger.get("type", "")
    pretty = {
        "time.of_day": f"it is {trigger.get('time', '?')}",
        "battery.charging_started": "charging starts",
        "battery.charging_stopped": "charging stops",
        "battery.reached": f"battery reaches {trigger.get('percent', '?')}%",
        "battery.below": f"battery falls below {trigger.get('percent', '?')}%",
        "location.arrived": f"you arrive at {trigger.get('place', '?')}",
        "location.left": f"you leave {trigger.get('place', '?')}",
        "wifi.joined": f"you join Wi-Fi {trigger.get('ssid', '?')}",
        "wifi.left": f"you leave Wi-Fi {trigger.get('ssid', '?')}",
        "app.opened": f"{trigger.get('app', '?')} opens",
        "app.closed": f"{trigger.get('app', '?')} closes",
        "bluetooth.connected": f"{trigger.get('device', '?')} connects",
        "bluetooth.disconnected": f"{trigger.get('device', '?')} disconnects",
        "file.changed": f"{trigger.get('path', '?')} changes",
        "manual": "you tap it",
        "homeassistant.state_changed": f"{trigger.get('entity', '?')} changes",
    }
    return pretty.get(t, t)


def _describe_condition(cond: dict) -> str:
    t = cond.get("type", "")
    pretty = {
        "location.is_at": f"location is {cond.get('place', '?')}",
        "location.is_not_at": f"location is not {cond.get('place', '?')}",
        "time.between": f"time is between {cond.get('from', '?')} and {cond.get('to', '?')}",
        "battery.is_charging": "charging",
        "network.is": f"network is {cond.get('ssid', '?')}",
        "homeassistant.state_is": f"{cond.get('entity', '?')} is {cond.get('state', '?')}",
    }
    return pretty.get(t, t)


def default_data_dir() -> Path:
    return Path.home() / ".local" / "share" / "flows"


def load_all(data_dir: str | Path | None = None) -> list[Automation]:
    """Load every automation file, skipping (not crashing on) bad ones."""
    directory = Path(data_dir) if data_dir else default_data_dir() / "automations"
    if not directory.is_dir():
        return []
    out: list[Automation] = []
    for path in sorted(directory.glob("*.json")):
        try:
            out.append(Automation.load(path))
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            # A broken file must not take down the daemon; the UI
            # surfaces it via history instead. Keep the reason visible.
            print(f"flows: skipping {path.name}: {exc}")
    return out
