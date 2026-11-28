#!/usr/bin/env bash
# Stops the machine from sleeping or hibernating -- it's a 24/7 server.
# Only needed on desktop/laptop installs (servers usually never sleep). Safe to run again.
# Undo: sudo systemctl unmask sleep.target suspend.target hibernate.target hybrid-sleep.target
set -euo pipefail

if ! command -v systemctl >/dev/null 2>&1 || [ ! -d /run/systemd/system ]; then
  echo "This system doesn't use systemd; turn off sleep in your desktop's power settings instead."
  exit 0
fi

SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"

$SUDO systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
echo "Sleep, suspend and hibernate are disabled."
echo
echo "On a laptop used as a server, closing the lid can still suspend it. To ignore the lid, add"
echo "  HandleLidSwitch=ignore"
echo "  HandleLidSwitchExternalPower=ignore"
echo "under [Login] in /etc/systemd/logind.conf, then reboot."
echo
echo "Recommended: in your router, give this machine a fixed IP (DHCP reservation), so your TV"
echo "and phone always find it at the same address."
