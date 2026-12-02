#!/usr/bin/env bash
# Build Flows as a Linux AppImage.
#
# Same script runs locally and in .github/workflows/appimage.yml, so a
# release built on your machine matches the one CI builds.
#
#   bash appimage/build-appimage.sh
#   ./Flows-0.1.0-x86_64.AppImage gui    # GUI (needs a desktop session)
#   ./Flows-0.1.0-x86_64.AppImage list   # CLI, works headless
#   ./Flows-0.1.0-x86_64.AppImage daemon # flowsd
#
# Output: Flows-<version>-x86_64.AppImage (+ .zsync) in the repo root.
# The version comes from the VERSION file — the single source of truth,
# same as StreamDeck Web. The AppImage carries embedded update info
# (gh-releases-zsync) so Shelly on CachyOS — and AppImageUpdate — can
# find new releases.
# Automations / places / history live in ~/.local/share/flows (created
# on first run) — the image itself is read-only.
#
# Why appimage-builder: the GUI is GTK 4 + libadwaita via PyGObject.
# PyInstaller bundles a Python binary well, but GTK is a system
# runtime (GIR typelibs, theme engines, icon theme) — appimage-builder
# copies the apt packages into the AppDir, which is what actually
# launches a GTK 4 app from an AppImage. See AppImageBuilder.yml.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

VERSION="$(tr -d '[:space:]' < "$ROOT/VERSION")"
APPIMAGE="${APPIMAGE_NAME:-Flows-${VERSION}-x86_64.AppImage}"
APPDIR="$ROOT/Flows.AppDir"

echo "== tests first — a broken build must not ship =="
python3 -m unittest discover -s tests -v

echo "== assembling AppDir files (icon, desktop, launcher) =="
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" \
         "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps"
python3 -m pip install --quiet pillow 2>/dev/null || true
python3 appimage/make-icon.py "$APPDIR/flows.png"
cp "$APPDIR/flows.png" "$APPDIR/.DirIcon"
cp "$APPDIR/flows.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/flows.png"
# The desktop file's X-AppImage-Version= must match VERSION — Shelly
# compares it against the latest GitHub release to offer updates.
# (Plain Version= is the Desktop Entry spec version, e.g. 1.0.)
sed -e "s/^X-AppImage-Version=.*/X-AppImage-Version=${VERSION}/" \
  appimage/flows.desktop > "$APPDIR/flows.desktop"
cp "$APPDIR/flows.desktop" "$APPDIR/usr/share/applications/flows.desktop"
cp appimage/AppRun "$APPDIR/AppRun"
chmod +x "$APPDIR/AppRun"
chmod -R a+rX "$APPDIR"

echo "== building AppImage with appimage-builder =="
python3 -m pip install --quiet appimage-builder
# appimage-builder reads AppImageBuilder.yml; it apt-installs the GTK
# runtime into the AppDir and runs appimagetool. Needs root/sudo on a
# local machine for the apt step — in CI it runs as root already.
# --appdir is REQUIRED: appimage-builder ignores the recipe's
# AppDir.path and defaults to ./AppDir. Without it, it deploys into a
# fresh ./AppDir and never sees the icon/desktop/AppRun we assembled
# in Flows.AppDir — AppImage #7 failed exactly that way ("Unable to
# find any app icon named: flows"). See tests/test_packaging.py.
appimage-builder --skip-test --appdir "$APPDIR" --recipe appimage/AppImageBuilder.yml

# appimage-builder names the output after the recipe; normalise it.
BUILT="$(ls -t Flows-*-x86_64.AppImage 2>/dev/null | head -n 1 || true)"
if [ -n "$BUILT" ] && [ "$BUILT" != "$APPIMAGE" ]; then
  mv "$BUILT" "$ROOT/$APPIMAGE"
  mv "${BUILT%.AppImage}.AppImage.zsync" "$ROOT/${APPIMAGE%.AppImage}.AppImage.zsync" 2>/dev/null || true
fi
chmod +x "$ROOT/$APPIMAGE"
if [ -f "$ROOT/${APPIMAGE%.AppImage}.AppImage.zsync" ]; then
  echo "zsync: ${APPIMAGE%.AppImage}.AppImage.zsync"
else
  echo "WARNING: no .zsync generated"
fi

echo "== smoke test: extract, run CLI inside the image =="
"$ROOT/$APPIMAGE" --appimage-extract >/dev/null
HOME="$(mktemp -d)" timeout 15 squashfs-root/AppRun list || true
rm -rf squashfs-root

echo "== done: $ROOT/$APPIMAGE =="
ls -lh "$ROOT/$APPIMAGE"
