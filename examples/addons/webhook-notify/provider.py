"""Example add-on: webhook.post.

This is the whole add-on — a manifest (flows-addon.json) + this file.
Publish it by pushing this folder to a GitHub repo, e.g.
``ocueye2/flows-webhook-notify``, and anyone can install it with::

    flows addon install ocueye2/flows-webhook-notify

Handler contract: ``handler(action, ctx)`` returns ("passed", detail),
("failed", reason), a BlockResult, or a plain string (passed + detail).
"""
import json
import urllib.request
import urllib.error


def post_webhook(action, ctx):
    url = action.get("url")
    if not url:
        return ("failed", "webhook.post needs a url")
    body = action.get("body") or action.get("text") or ""
    try:
        payload = json.loads(body) if body.strip().startswith("{") else {"text": body}
    except json.JSONDecodeError:
        payload = {"text": body}
    req = urllib.request.Request(
        url, method="POST", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return ("passed", f"HTTP {resp.status}")
    except urllib.error.HTTPError as exc:
        return ("failed", f"webhook returned HTTP {exc.code}")
    except urllib.error.URLError as exc:
        return ("failed", f"webhook unreachable: {exc.reason}")


HANDLERS = {"webhook.post": post_webhook}
