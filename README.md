# Flows — Shortcuts for Linux

Apple Shortcuts, rebuilt for a Linux desktop: tap together triggers and
actions — no YAML, no shell script, no systemd unit by hand.

> **When this laptop starts charging *and* I am at home, turn on my desk
> in Home Assistant.**

That's the hero example. It ships in `examples/automations/` and the
Gallery, and it's the test in `tests/test_engine.py`.

## What it looks like

Shortcuts' face, Home Assistant's model, Linux's plumbing:

- **Library** — your shortcuts as coloured rounded tiles. Tap to run.
- **Automation** — one row per automation: its *When…* sentence, an
  on/off switch, and its last run (`Ran` / `Skipped — Location`).
- **Gallery** — curated starters. Adding one asks only its setup
  questions (*Which place is Home? Which HA entity is your desk?*).
- **Editor** — a vertical stack of sentence-blocks: **When / And if /
  Then**, with blue tappable parameters inside the sentence, drag to
  reorder, and a Run button + trace (green passed / grey skipped /
  red failed).

## Phase 1 MVP — what's in v0.1.0

- Library + Editor model, daemon (`flowsd`, systemd user service),
  time / charging / Wi-Fi triggers, location + time conditions,
  Home Assistant turn on/off + notification + shell actions,
  run trace, one JSON file per automation (trigger included — unlike
  Shortcuts, where the trigger lives separately in the app database
  and a shared shortcut silently loses it).
- Triggers subscribe over D-Bus where available (UPower, GeoClue 2,
  NetworkManager, BlueZ) with sysfs / `nmcli` fallbacks so the engine
  works — and is testable — without them.
- HA token lives in the system keyring (or `FLOWS_HA_TOKEN` for
  headless use), never in an automation file, a log, or an export.

## Install

```sh
./install.sh
flows list
systemctl --user enable --now flowsd
```

### AppImage (no install)

Every push to `main` builds `Flows-<version>-x86_64.AppImage` in
GitHub Actions (Artifacts), and version tags attach it to the
[Release](https://github.com/ocueye2/flows/releases). Download it,
make it executable, and run it — no install, no root:

```sh
chmod +x Flows-*-x86_64.AppImage
./Flows-*-x86_64.AppImage         # opens the UI (no arguments needed)
./Flows-*-x86_64.AppImage list    # CLI, works headless
./Flows-*-x86_64.AppImage daemon  # flowsd
```

Double-clicking the AppImage on the desktop opens the UI the same
way — launching with no arguments always opens it, just like
`flows gui`. (`flows` with no arguments does the same after
`./install.sh`.)

It bundles the GTK 4 / libadwaita runtime via appimage-builder
(`appimage/AppImageBuilder.yml`) — PyInstaller alone can't bundle a
GTK 4 app, so the build script uses appimage-builder instead, same
script locally and in CI: `bash appimage/build-appimage.sh`.
Releasing: bump `VERSION` (the single source of truth), push, tag
`vX.Y.Z` — the tag build attaches the AppImage + `.zsync` to the
release, with embedded update info so Shelly / AppImageUpdate can
find new releases. Automations live in `~/.local/share/flows`, not
in the image, so updating the AppImage never wipes them.

> Not yet verified: the AppImage build itself has only been checked
> for syntax / recipe validity here — it runs in GitHub Actions on
> ubuntu-22.04, and the first green run there is the real verification.
> The engine tests (10/10) do pass locally.

GUI needs GTK 4 + libadwaita (PyGObject). Debian/Ubuntu:
`sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adwaita-1`.
The CLI and daemon work without it.

Home Assistant: set `FLOWS_HA_URL` (e.g. your HA address) and store a
long-lived token in the keyring via the GUI settings, or
`FLOWS_HA_TOKEN` for testing.

## Try the hero example (no HA needed to test the logic)

```sh
python3 -m unittest discover -s tests -v
```

That runs the charging + at-home → desk-on path with a fake HA
client, plus the cafe case (plugging in away from home skips, does
nothing) and the 2 AM case (outside the time window, skips).

To run it for real, copy the example into your automations dir,
set your Home place in `~/.local/share/flows/places.json`, and pick
your real desk entity in the GUI — `light.desk` in the example is an
illustrative shape, not a real entity.

```sh
flows run desk-on-when-i-sit-down
```

## Add-ons — import one from GitHub

```sh
flows addon install ocueye2/flows-webhook-notify
flows addon install ocueye2/flows-addons/discord-notify
flows addon list
flows addon update webhook-notify
```

An add-on is a GitHub repo with a `flows-addon.json` manifest
declaring its actions + a Python entrypoint implementing them. The
editor builds its forms from the manifest, so a new provider needs
no editor changes. Install is explicit and pinned to a commit — no
auto-update, no auto-install. See `docs/ADDONS.md`, and copy
`examples/addons/webhook-notify/` to start your own.

## Triggers, efficiently

Don't poll — subscribe. `flowsd` uses D-Bus signals when Gio is
available (UPower for charging, NetworkManager for Wi-Fi,
GeoClue for location — zero wake-ups when idle, instant when
something happens), sleeps until the exact next time trigger is
due, and falls back to 5 s polling only where D-Bus isn't there.
See `docs/TRIGGERS.md`. For "at home", Wi-Fi SSID beats location:
cheaper, more reliable, no location permission needed.

## One file per automation

`~/.local/share/flows/automations/desk-on-when-i-sit-down.json`:

```json
{
  "id": "desk-on-when-i-sit-down",
  "name": "Desk On When I Sit Down",
  "color": "pink", "icon": "desk-lamp",
  "run_mode": "immediately",
  "trigger": {"type": "battery.charging_started", "debounce_s": 5},
  "conditions": [
    {"type": "location.is_at", "place": "home"},
    {"type": "time.between", "from": "07:00", "to": "23:00"}
  ],
  "actions": [
    {"type": "homeassistant.turn_on", "entity": "light.desk",
     "data": {"brightness_pct": 100}},
    {"type": "system.notify", "text": "Desk is on"}
  ]
}
```

Places live in a separate `places.json`, so sharing an automation
never shares where you live. Import asks setup questions for anything
machine-specific.

## Edge cases, designed in

- Already charging when you arrive home does **not** fire this
  automation — the trigger is the plug-in moment. The Gallery starter
  `arriving-home.json` is the swapped version: *when I arrive at Home,
  and if charging, then turn on Desk*.
- A flaky cable is debounced 5 s. A failed HA call fails visibly with
  the reason — never silently.

## Design doc

`docs/DESIGN.md` is the v0.1 design doc this was built from (the full
12-page PDF is in the original design-doc artifact). Open questions
there — name (Flows is the placeholder), packaging (Flatpak vs native
package, because the daemon needs a deliberate sandbox story) — are
still open.

## Non-goals for v1

No cloud account, sync, or hosted gallery. No phone app. Location
means *this machine's* location (GeoClue, usually Wi-Fi based —
coarse, and honest about it). No node-and-wire mode.
