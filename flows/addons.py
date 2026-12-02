"""Install add-ons from GitHub — ``flows addon install owner/repo``.

An add-on repo is a normal public (or private, with ``GITHUB_TOKEN``)
GitHub repo whose root — or a subfolder — holds a ``flows-addon.json``
manifest + entrypoint (see ``providers.py``). Install:

1. Resolve the repo's default branch via the GitHub API.
2. Download the tarball from codeload.github.com (no git needed).
3. Extract it safely (no path traversal, no symlinks escaping the
   temp dir), find the manifest, validate it.
4. Copy it into ``~/.local/share/flows/addons/<name>/`` and pin the
   source: repo + branch + commit SHA in ``.flows-addon-source.json``.
   No auto-update — the pinned commit stays until ``flows addon update``.

Also supports ``--local <path>`` for developing an add-on without
pushing it first. Private repos need ``GITHUB_TOKEN`` (a classic token
with repo read, or a fine-grained token for that repo).
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import tarfile
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

from .providers import MANIFEST, load_provider, validate_manifest

SPEC_RE = re.compile(
    r"^(?:https://github\.com/)?(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+)"
    r"(?:/(?P<subpath>[\w./-]+?))?(?:@(?P<ref>[\w./-]+))?$")


class AddonError(RuntimeError):
    pass


def parse_spec(spec: str) -> dict:
    spec = spec.strip().rstrip("/")
    match = SPEC_RE.match(spec)
    if not match:
        raise AddonError(
            f"cannot parse add-on spec {spec!r} — use owner/repo, "
            "owner/repo@branch, owner/repo/path, or a github.com URL")
    return match.groupdict()


def _github_request(url: str):
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "flows-addon-installer"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise AddonError(f"GitHub repo not found (404): {url}") from exc
        if exc.code in (401, 403):
            raise AddonError(
                "GitHub refused the request (401/403) — for a private repo "
                "set GITHUB_TOKEN; for a public repo you may be rate-limited") from exc
        raise AddonError(f"GitHub request failed: HTTP {exc.code}") from exc


def _default_branch(owner: str, repo: str) -> str:
    data = json.loads(_github_request(f"https://api.github.com/repos/{owner}/{repo}"))
    return data.get("default_branch", "main")


def _safe_extract(tar: tarfile.TarFile, dest: Path) -> str:
    """Extract, refusing members that escape dest. Returns top dir name."""
    members = tar.getmembers()
    for member in members:
        target = (dest / member.name).resolve()
        if not str(target).startswith(str(dest.resolve())):
            raise AddonError(f"tarball member escapes the install dir: {member.name}")
        if member.issym() or member.islnk():
            raise AddonError(f"tarball contains a link, refusing: {member.name}")
    tar.extractall(dest)
    top = members[0].name.split("/")[0] if members else ""
    return top


def install_from_github(spec: str, addons_dir: str | Path | None = None) -> Path:
    from .model import default_data_dir
    parts = parse_spec(spec)
    owner, repo = parts["owner"], parts["repo"]
    ref = parts["ref"] or _default_branch(owner, repo)
    subpath = (parts["subpath"] or "").strip("/")
    addons_dir = Path(addons_dir) if addons_dir else default_data_dir() / "addons"
    addons_dir.mkdir(parents=True, exist_ok=True)

    tarball = _github_request(f"https://codeload.github.com/{owner}/{repo}/tar.gz/refs/heads/{ref}")
    tmp = addons_dir.parent / f".addon-install-{owner}-{repo}"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(tarball), mode="r:gz") as tar:
            top = _safe_extract(tar, tmp)
        source_dir = tmp / top
        if subpath:
            source_dir = source_dir / subpath
        manifest_path = source_dir / MANIFEST
        if not manifest_path.is_file():
            raise AddonError(
                f"no {MANIFEST} in {owner}/{repo}"
                + (f" at /{subpath}" if subpath else " at the repo root")
                + " — is this an add-on repo? See docs/ADDONS.md")
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        problems = validate_manifest(data)
        if problems:
            raise AddonError(f"invalid add-on manifest: {'; '.join(problems)}")
        # Commit SHA is in the tarball's top dir name: repo-<sha>.
        sha = top.rsplit("-", 1)[-1] if "-" in top else ref
        dest = addons_dir / data["name"]
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(source_dir, dest)
        (dest / ".flows-addon-source.json").write_text(json.dumps({
            "source": f"github:{owner}/{repo}@{sha}",
            "repo": f"{owner}/{repo}", "ref": ref, "sha": sha,
            "installed_at": datetime.now(timezone.utc).isoformat(),
        }, indent=2) + "\n", encoding="utf-8")
        # Load it once now so a broken entrypoint fails at install time.
        load_provider(dest)
        return dest
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def install_local(path: str | Path, addons_dir: str | Path | None = None) -> Path:
    from .model import default_data_dir
    source = Path(path)
    manifest_path = source / MANIFEST
    if not manifest_path.is_file():
        raise AddonError(f"{source}: no {MANIFEST}")
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems = validate_manifest(data)
    if problems:
        raise AddonError(f"invalid add-on manifest: {'; '.join(problems)}")
    addons_dir = Path(addons_dir) if addons_dir else default_data_dir() / "addons"
    dest = addons_dir / data["name"]
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest)
    (dest / ".flows-addon-source.json").write_text(json.dumps({
        "source": f"local:{source}", "installed_at": datetime.now(timezone.utc).isoformat(),
    }, indent=2) + "\n", encoding="utf-8")
    load_provider(dest)
    return dest


def list_installed(addons_dir: str | Path | None = None) -> list[dict]:
    from .model import default_data_dir
    directory = Path(addons_dir) if addons_dir else default_data_dir() / "addons"
    out = []
    if not directory.is_dir():
        return out
    for sub in sorted(directory.iterdir()):
        if not sub.is_dir() or not (sub / MANIFEST).is_file():
            continue
        try:
            provider = load_provider(sub)
            out.append({"name": provider.name, "version": provider.version,
                        "description": provider.description, "source": provider.source,
                        "actions": provider.action_types(),
                        "dangerous": provider.dangerous})
        except Exception as exc:
            out.append({"name": sub.name, "version": "?", "description": f"BROKEN: {exc}",
                        "source": "", "actions": [], "dangerous": True})
    return out


def remove(name: str, addons_dir: str | Path | None = None) -> bool:
    from .model import default_data_dir
    directory = Path(addons_dir) if addons_dir else default_data_dir() / "addons"
    dest = directory / name
    if not dest.is_dir():
        return False
    shutil.rmtree(dest)
    return True
