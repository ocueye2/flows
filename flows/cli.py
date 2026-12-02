"""``flows`` command line — the escape hatch and the test bench.

Usage:
    flows list                 list automations + their one-line sentence
    flows run <id>             run one automation now (with live context)
    flows validate             load every automation file, report bad ones
    flows daemon               run flowsd in the foreground
    flows gui                  open the GTK app (same as running ``flows``)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .daemon import Daemon
from .engine import Context, run_automation
from .ha import HAClient
from .model import default_data_dir, load_all
from .places import PlaceStore
from .triggers import read_power_supply, read_wifi_ssid


def _ha_client() -> HAClient | None:
    import os
    url = os.environ.get("FLOWS_HA_URL")
    return HAClient(url) if url else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="flows", description="Shortcuts for Linux")
    parser.add_argument("--version", action="version", version=f"flows {__version__}")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("list", help="list automations")
    run_p = sub.add_parser("run", help="run one automation now")
    run_p.add_argument("automation_id")
    sub.add_parser("validate", help="load every automation file, report bad ones")
    sub.add_parser("daemon", help="run flowsd in the foreground")
    sub.add_parser("gui", help="open the GTK app")
    addon_p = sub.add_parser("addon", help="install / list / remove add-ons from GitHub")
    addon_sub = addon_p.add_subparsers(dest="addon_command")
    install_p = addon_sub.add_parser("install", help="install an add-on: owner/repo[@ref][/path]")
    install_p.add_argument("spec", nargs="?", help="owner/repo[@ref][/path], or omit with --local")
    install_p.add_argument("--local", help="install from a local folder instead of GitHub")
    addon_sub.add_parser("list", help="list installed add-ons")
    remove_p = addon_sub.add_parser("remove", help="remove an installed add-on")
    remove_p.add_argument("name")
    update_p = addon_sub.add_parser("update", help="re-install an add-on from its pinned GitHub repo")
    update_p.add_argument("name")
    args = parser.parse_args(argv)

    data_dir = default_data_dir()
    if args.command in (None, "gui"):
        from .app import main as gui_main
        return gui_main()

    if args.command == "list":
        automations = load_all(data_dir / "automations")
        if not automations:
            print(f"No automations yet — put JSON files in {data_dir / 'automations'}")
            print("or add a Gallery starter. Example: examples/automations/")
            return 0
        for a in automations:
            flag = " [disabled]" if not a.enabled else ""
            shell = " [shell]" if a.has_shell else ""
            print(f"{a.id:40} {a.sentence()}{flag}{shell}")
        return 0

    if args.command == "validate":
        directory = data_dir / "automations"
        files = sorted(directory.glob("*.json")) if directory.is_dir() else []
        bad = 0
        for path in files:
            try:
                from .model import Automation
                Automation.load(path)
                print(f"OK   {path.name}")
            except Exception as exc:
                bad += 1
                print(f"FAIL {path.name}: {exc}")
        print(f"{len(files) - bad}/{len(files)} valid")
        return 1 if bad else 0

    if args.command == "run":
        automations = {a.id: a for a in load_all(data_dir / "automations")}
        automation = automations.get(args.automation_id)
        if automation is None:
            print(f"no automation {args.automation_id!r}", file=sys.stderr)
            return 1
        reading = read_power_supply()
        ctx = Context(charging=reading.charging, battery_pct=reading.battery_pct,
                      wifi_ssid=read_wifi_ssid(), ha=_ha_client(),
                      places=PlaceStore.load(data_dir / "places.json"))
        trace = run_automation(automation, ctx)
        print(f"{automation.name}: {trace.outcome}")
        for block in trace.blocks:
            print(f"  [{block.status}] {block.label} {block.detail}")
        return 0 if trace.outcome == "ran" else 1

    if args.command == "daemon":
        Daemon().run()
        return 0

    if args.command == "addon":
        from .addons import (AddonError, install_from_github, install_local,
                             list_installed, remove)
        try:
            if args.addon_command == "install":
                if args.local:
                    dest = install_local(args.local)
                elif args.spec:
                    print(f"Installing {args.spec} from GitHub…")
                    dest = install_from_github(args.spec)
                else:
                    print("usage: flows addon install owner/repo  OR  flows addon install --local ./my-addon",
                          file=sys.stderr)
                    return 1
                print(f"Installed to {dest}")
                return 0
            if args.addon_command == "list":
                installed = list_installed()
                if not installed:
                    print("No add-ons installed — try: flows addon install owner/repo")
                    print("Example: flows addon install ocueye2/flows-webhook-notify")
                    return 0
                for a in installed:
                    flag = " [dangerous]" if a["dangerous"] else ""
                    print(f"{a['name']} {a['version']}{flag} — {a['description']}")
                    print(f"  {a['source']} — actions: {', '.join(a['actions']) or 'none'}")
                return 0
            if args.addon_command == "remove":
                removed = remove(args.name)
                print("Removed." if removed else f"No add-on named {args.name!r}")
                return 0
            if args.addon_command == "update":
                installed = {a["name"]: a for a in list_installed()}
                info = installed.get(args.name)
                if not info or not info["source"].startswith("github:"):
                    print(f"{args.name!r} was not installed from GitHub — cannot update it")
                    return 1
                repo = info["source"][len("github:"):].rsplit("@", 1)[0]
                dest = install_from_github(repo)
                print(f"Updated to {dest}")
                return 0
        except AddonError as exc:
            print(f"flows addon: {exc}", file=sys.stderr)
            return 1
        parser.parse_args(["addon", "--help"])
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
