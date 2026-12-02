"""Home Assistant provider — provider #1 (design doc p.9).

Connect once with the HA address + a long-lived access token. The token
lives in the system keyring (Secret Service) via ``keyring`` when it is
installed, otherwise in the ``FLOWS_HA_TOKEN`` environment variable for
headless / test use. It is NEVER written to an automation file, a log,
or a shared export — exports strip the connection entirely and a shared
automation says "pick your desk entity" on import.

Actions use service calls over REST (``/api/services/<domain>/<service>``);
the entity picker / state conditions use the WebSocket API when
``websocket-client`` is available, falling back to REST ``/api/states``.
"""
from __future__ import annotations

import json
import os
import urllib.request
import urllib.error

KEYRING_SERVICE = "flows-home-assistant"


def resolve_token() -> str | None:
    """Token from keyring first, env var second. Returns None if unset."""
    try:
        import keyring  # type: ignore
        token = keyring.get_password(KEYRING_SERVICE, "long-lived-token")
        if token:
            return token
    except Exception:
        pass
    return os.environ.get("FLOWS_HA_TOKEN") or None


def store_token(token: str) -> bool:
    """Store in the system keyring. False when keyring is unavailable."""
    try:
        import keyring  # type: ignore
        keyring.set_password(KEYRING_SERVICE, "long-lived-token", token)
        return True
    except Exception:
        return False


class HAError(RuntimeError):
    pass


class HAClient:
    def __init__(self, base_url: str, token: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.token = token if token is not None else resolve_token()

    def _request(self, method: str, path: str, payload: dict | None = None):
        if not self.token:
            raise HAError(
                "Home Assistant is not connected — set it up in Flows "
                "settings (address + long-lived token), or FLOWS_HA_TOKEN.")
        req = urllib.request.Request(
            f"{self.base_url}{path}", method=method,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"Authorization": f"Bearer {self.token}",
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = resp.read().decode()
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as exc:
            raise HAError(f"Home Assistant returned HTTP {exc.code} for {path}") from exc
        except urllib.error.URLError as exc:
            raise HAError(
                f"Home Assistant at {self.base_url} is unreachable: {exc.reason}. "
                "Runs fail visibly with this reason — never silently.") from exc

    # -- actions ------------------------------------------------------
    def call_service(self, domain: str, service: str, entity_id: str,
                     service_data: dict | None = None) -> dict:
        payload = {"entity_id": entity_id}
        if service_data:
            payload.update(service_data)
        return self._request("POST", f"/api/services/{domain}/{service}", payload)

    def turn_on(self, entity_id: str, data: dict | None = None) -> dict:
        domain = entity_id.split(".", 1)[0]
        service_data = {}
        if data:
            if "brightness_pct" in data:
                service_data["brightness_pct"] = data["brightness_pct"]
            if "color_name" in data:
                service_data["color_name"] = data["color_name"]
            if "color_temp_kelvin" in data:
                service_data["color_temp_kelvin"] = data["color_temp_kelvin"]
        return self.call_service(domain, "turn_on", entity_id, service_data)

    def turn_off(self, entity_id: str) -> dict:
        return self.call_service(entity_id.split(".", 1)[0], "turn_off", entity_id)

    def toggle(self, entity_id: str) -> dict:
        return self.call_service(entity_id.split(".", 1)[0], "toggle", entity_id)

    def activate_scene(self, entity_id: str) -> dict:
        return self.call_service("scene", "turn_on", entity_id)

    def run_script(self, entity_id: str) -> dict:
        return self.call_service("script", "turn_on", entity_id)

    # -- state / picker ----------------------------------------------
    def get_state(self, entity_id: str) -> str | None:
        states = self._request("GET", "/api/states")
        for state in states:
            if state.get("entity_id") == entity_id:
                return state.get("state")
        return None

    def list_entities(self, domain: str | None = None) -> list[dict]:
        states = self._request("GET", "/api/states")
        out = []
        for state in states:
            if domain and not state.get("entity_id", "").startswith(domain + "."):
                continue
            attrs = state.get("attributes", {})
            out.append({"entity_id": state["entity_id"],
                        "state": state.get("state"),
                        "name": attrs.get("friendly_name") or state["entity_id"]})
        return sorted(out, key=lambda e: e["name"].lower())
