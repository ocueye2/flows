"""Add-on providers — the plug-in API (design doc p.9, Phase 3 brought
forward at the user's request).

An add-on is a folder with a ``flows-addon.json`` manifest declaring
its triggers / conditions / actions, plus a Python entrypoint that
implements them. The editor builds its forms from the manifest, so a
new provider needs no editor changes — that was the design promise,
and this module is what makes it true.

Manifest shape::

    {
      "name": "webhook-notify", "version": "0.1.0",
      "description": "POST a JSON webhook",
      "entrypoint": "provider.py",
      "actions": [
        {"type": "webhook.post", "label": "Post webhook",
         "description": "POST JSON to a URL",
         "params": [{"name": "url", "type": "url", "required": true},
                    {"name": "body", "type": "text"}],
         "dangerous": false}
      ],
      "triggers": [], "conditions": []
    }

Entrypoint contract: the module defines ``HANDLERS``, a dict mapping
action type -> callable ``handler(action, ctx)`` returning either a
``BlockResult``, a ``(status, detail)`` tuple, or a plain string
(detail, status "passed"). A ``register(registry)`` function is also
accepted for providers that need setup.

Trust: add-ons run arbitrary Python in the daemon's process. Flows
never auto-installs one — install is an explicit user command
(``flows addon install owner/repo``), the manifest is shown before
install, add-ons with ``dangerous: true`` actions (shell, network
exfiltration, file deletion) are badged in the Library, and an
imported automation using an add-on action asks before first run.
No auto-update: an installed add-on stays at its pinned commit until
the user runs ``flows addon update <name>``.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .engine import BlockResult

MANIFEST = "flows-addon.json"


@dataclass
class Provider:
    name: str
    version: str
    description: str = ""
    source: str = ""  # e.g. "github:ocueye2/flows-webhook-notify@abc123"
    path: Path = Path(".")
    actions: list[dict] = field(default_factory=list)
    triggers: list[dict] = field(default_factory=list)
    conditions: list[dict] = field(default_factory=list)
    handlers: dict = field(default_factory=dict)

    @property
    def dangerous(self) -> bool:
        return any(a.get("dangerous") for a in self.actions)

    def action_types(self) -> list[str]:
        return [a["type"] for a in self.actions if "type" in a]


def validate_manifest(data: dict) -> list[str]:
    """Return a list of problems; empty means valid."""
    problems = []
    if not data.get("name"):
        problems.append("manifest needs a name")
    if not data.get("entrypoint"):
        problems.append("manifest needs an entrypoint python file")
    if not isinstance(data.get("actions", []), list):
        problems.append("actions must be a list")
    seen = set()
    for action in data.get("actions", []) + data.get("triggers", []) + data.get("conditions", []):
        t = action.get("type")
        if not t:
            problems.append(f"declared item without a type: {action}")
        elif t in seen:
            problems.append(f"duplicate type {t!r}")
        else:
            seen.add(t)
        if t and "." not in t:
            problems.append(f"type {t!r} should be namespaced like 'webhook.post'")
    return problems


def load_provider(directory: str | Path) -> Provider:
    directory = Path(directory)
    manifest_path = directory / MANIFEST
    if not manifest_path.is_file():
        raise ValueError(f"{directory}: no {MANIFEST}")
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems = validate_manifest(data)
    if problems:
        raise ValueError(f"{directory}: invalid manifest: {'; '.join(problems)}")
    entrypoint = directory / data["entrypoint"]
    if not entrypoint.is_file():
        raise ValueError(f"{directory}: entrypoint {data['entrypoint']} missing")
    # Import the add-on module in isolation, under its own name.
    module_name = f"flows_addon_{data['name'].replace('-', '_')}"
    spec = importlib.util.spec_from_file_location(module_name, entrypoint)
    if spec is None or spec.loader is None:
        raise ValueError(f"{directory}: cannot load {data['entrypoint']}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    handlers = dict(getattr(module, "HANDLERS", {}))
    if hasattr(module, "register"):
        module.register(handlers)
    source_path = directory / ".flows-addon-source.json"
    source = ""
    if source_path.is_file():
        try:
            source = json.loads(source_path.read_text()).get("source", "")
        except Exception:
            pass
    return Provider(name=data["name"], version=str(data.get("version", "0")),
                    description=data.get("description", ""), source=source,
                    path=directory, actions=list(data.get("actions", [])),
                    triggers=list(data.get("triggers", [])),
                    conditions=list(data.get("conditions", [])),
                    handlers=handlers)


def load_providers(addons_dir: str | Path | None = None) -> list[Provider]:
    """Load every installed add-on, skipping (not crashing on) bad ones."""
    from .model import default_data_dir
    directory = Path(addons_dir) if addons_dir else default_data_dir() / "addons"
    if not directory.is_dir():
        return []
    providers: list[Provider] = []
    for sub in sorted(directory.iterdir()):
        if not sub.is_dir() or not (sub / MANIFEST).is_file():
            continue
        try:
            providers.append(load_provider(sub))
        except Exception as exc:
            print(f"flows: skipping add-on {sub.name}: {exc}")
    return providers


def call_handler(provider: Provider, action: dict, ctx) -> BlockResult:
    handler = provider.handlers.get(action.get("type", ""))
    if handler is None:
        return BlockResult(action.get("type", "?"), "failed",
                           f"add-on {provider.name} has no handler for {action.get('type')!r}")
    label = action.get("label") or action.get("type", "")
    try:
        result = handler(action, ctx)
    except Exception as exc:
        return BlockResult(label, "failed", str(exc))
    if isinstance(result, BlockResult):
        return result
    if isinstance(result, tuple) and len(result) == 2:
        return BlockResult(label, result[0], result[1] or "")
    if isinstance(result, str):
        return BlockResult(label, "passed", result)
    return BlockResult(label, "passed")
