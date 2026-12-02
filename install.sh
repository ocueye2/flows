#!/bin/sh
# Install Flows (Phase 1 MVP) for the current user — no root needed.
#   ./install.sh
# Then: flows list, flows daemon, or: systemctl --user enable --now flowsd
set -e
cd "$(dirname "$0")"
python3 -m pip install --user --break-system-packages . 2>/dev/null \
  || python3 -m pip install --user .
mkdir -p ~/.local/share/flows/automations ~/.config/systemd/user
cp -n examples/automations/desk-on-when-i-sit-down.json \
  ~/.local/share/flows/automations/ 2>/dev/null || true
cp systemd/flowsd.service ~/.config/systemd/user/
cp flows.desktop ~/.local/share/applications/ 2>/dev/null || true
systemctl --user daemon-reload 2>/dev/null || true
echo "Installed. Try: flows list"
echo "Start the daemon: systemctl --user enable --now flowsd"
echo "Home Assistant: set FLOWS_HA_URL and store a long-lived token"
echo "  in your keyring (Flows settings in the GUI), or FLOWS_HA_TOKEN."
