# Flows — Design Doc v0.1 (summary)

Full 12-page design doc: `linux-shortcuts-design-doc.pdf` (design-doc
artifact, Dec 2, 2026). This file is the short version that ships in
the repo, so the design travels with the code.

## Goal

Shortcuts for Linux: tap together triggers and actions — no YAML, no
shell script, no systemd unit by hand. Looks very similar to Apple
Shortcuts on purpose: Library tiles, Gallery starters, Automation
list, Editor as stacked sentence-blocks.

## Hero example

When this laptop **starts charging** *and* I am **at home**, turn on
my desk in Home Assistant.

## Model (copied from Home Assistant)

**When** (trigger, one look) / **And if** (conditions, checked once at
that instant) / **Then** (actions, in order).

## What not to copy from Apple

Shortcuts keeps triggers in a separate database from the exported
shortcut file, so a shared shortcut silently loses its trigger. Here
trigger + conditions + actions live in one JSON file.

## Plumbing (Phase 1)

- App: GTK 4 + libadwaita, Python / PyGObject. Runs under Hyprland /
  Wayland; nothing depends on GNOME Shell.
- Daemon: `flowsd`, systemd user service, owns triggers, talks to the
  app over D-Bus. Subscribes to UPower / GeoClue 2 / NetworkManager /
  BlueZ; sysfs + `nmcli` fallbacks.
- Home Assistant: WebSocket for states/picker, REST for service
  calls. Long-lived token in the system keyring, never in files.
- One JSON file per automation under
  `~/.local/share/flows/automations/`; places in a separate
  `places.json` so sharing never shares where you live.

## Build order

1. MVP (this release): Library + Editor, daemon, time / charging /
   Wi-Fi triggers, location + time conditions, HA turn on/off +
   notification + shell, run trace, JSON files.
2. Breadth: remaining v1 triggers/actions, If / Repeat / variables,
   keybinds, Run Shortcut, import/export.
3. Sharing: Gallery, one-file sharing with setup questions, plug-in API.

## Open questions

Name (Flows is a placeholder; Relay / Taproot / Shortcuts for Linux
are alternatives), packaging (Flatpak first, but the daemon needs a
deliberate sandbox story — a native package may be the honest MVP),
"at home" = location, Wi-Fi, or both (starter offers both; default
Wi-Fi at home, location elsewhere).
