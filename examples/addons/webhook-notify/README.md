# webhook-notify — example Flows add-on

POST a JSON webhook from an automation:

```json
{"type": "webhook.post", "url": "https://example.com/hook",
 "body": "{\"text\": \"Desk is on\"}"}
```

## Publish it as your own add-on

1. Copy this folder to a new GitHub repo (root of the repo, or a
   subfolder — `flows addon install owner/repo/path` works too).
2. Anyone installs it with `flows addon install owner/repo`.
3. Flows pins the commit it installed; `flows addon update webhook-notify`
   pulls the latest.

## Start your own add-on from this one

- Rename `name` in `flows-addon.json` and the action `type`
  (keep it namespaced, e.g. `discord.send`, `spotify.play`).
- Implement the handler in `provider.py` — it gets `(action, ctx)`,
  where `ctx` has the run context (time, charging, Wi-Fi, HA client,
  variables). Return `("passed", detail)` or `("failed", reason)`.
- Declare the action's params in the manifest — the editor builds
  its form from them, no editor changes needed.
- Mark `dangerous: true` if the action sends data somewhere, deletes
  files, or runs shell commands — Flows badges it in the Library.
