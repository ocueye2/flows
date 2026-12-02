# Add-ons — import one from GitHub

Flows ships with Home Assistant + system + shell actions built in.
Everything else is an add-on: a GitHub repo with a manifest and a
Python file. No editor changes needed — the editor builds its forms
from the manifest.

## Install

```sh
flows addon install ocueye2/flows-webhook-notify
flows addon install ocueye2/flows-addons/discord-notify   # subfolder
flows addon install ocueye2/flows-webhook-notify@v0.2.0   # pin a tag/branch
flows addon list
flows addon update webhook-notify
flows addon remove webhook-notify
```

Install is explicit, never automatic. Flows shows the manifest
before installing, pins the exact commit it installed (no silent
auto-update), and badges add-ons with dangerous actions in the
Library. An imported automation that uses an add-on action asks
before its first run.

Private repos work with `GITHUB_TOKEN` set (classic token with repo
read, or a fine-grained token for that repo).

## Write your own

Copy `examples/addons/webhook-notify/` — that's the whole template:

```
my-addon/
  flows-addon.json   # name, version, entrypoint, declared actions
  provider.py        # HANDLERS = {"my.action": handler}
  README.md
```

Handler contract: `handler(action, ctx)` returns `("passed", detail)`,
`("failed", reason)`, a `BlockResult`, or a plain string. `ctx` gives
you the run context: `ctx.now`, `ctx.charging`, `ctx.battery_pct`,
`ctx.wifi_ssid`, `ctx.ha` (Home Assistant client), `ctx.variables`.

Action types must be namespaced (`webhook.post`, `discord.send`) —
built-in prefixes (`homeassistant.*`, `system.*`, …) are reserved,
so a typo in a built-in still fails loudly instead of silently
becoming an add-on.

Developing locally without pushing: `flows addon install --local ./my-addon`
(or copy it straight into `~/.local/share/flows/addons/` and restart
flowsd — the daemon loads add-ons at startup).

## Safety

Add-ons run Python in the daemon's process, so treat installing one
like installing software: only from a repo / author you trust, and
check what its actions do. Flows refuses tarballs with path-traversal
members or symlinks, validates the manifest before installing, and
loads the entrypoint once at install time so a broken add-on fails
there — not at 7 AM when your automation fires.
