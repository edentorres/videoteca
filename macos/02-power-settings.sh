#!/usr/bin/env bash
# Keeps the Mac awake while it's plugged in -- it's a 24/7 server. The screen can still turn
# off; only system sleep and disk sleep are disabled, and only on the power adapter, so a
# MacBook on battery behaves as usual.
# Your current settings are saved to logs/pmset-before.txt so you can undo this.
set -euo pipefail

if [ "$(uname -s)" != "Darwin" ]; then echo "This script is for macOS." >&2; exit 1; fi
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$HERE/logs"
pmset -g custom > "$HERE/logs/pmset-before.txt"

sudo pmset -c sleep 0        # never sleep on the power adapter
sudo pmset -c disksleep 0    # keep disks spinning (an external library disk included)
sudo pmset -c womp 1         # wake for network access
sudo pmset -a autorestart 1 2>/dev/null || true   # restart after a power cut (where supported)

echo "Done. While plugged in, this Mac won't sleep and its disks won't spin down."
echo "Previous settings saved to logs/pmset-before.txt."
echo "Undo: set back the values listed in logs/pmset-before.txt, e.g. sudo pmset -c sleep <value> disksleep <value>"
echo
echo "A MacBook with its lid closed still sleeps unless an external display is connected."
echo "Recommended: in your router, give this Mac a fixed IP (DHCP reservation), so your TV and"
echo "phone always find it at the same address."
