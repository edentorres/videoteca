#!/usr/bin/env bash
# Starts videoteca at boot with a systemd service ("videoteca.service"):
#   Docker running -> your library/config disks mounted -> preflight -> docker compose up -d
# Waiting for the mounts matters if your library is on a second or external disk: the
# service waits for it instead of starting the apps against a missing folder.
# Safe to run again (it rewrites the service). Uninstall:
#   sudo systemctl disable --now videoteca && sudo rm /etc/systemd/system/videoteca.service
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"

if ! command -v systemctl >/dev/null 2>&1 || [ ! -d /run/systemd/system ]; then
  echo "This system doesn't use systemd. Docker's restart policies still bring the apps back"
  echo "when Docker starts; just make sure Docker itself starts at boot." >&2
  exit 1
fi
if [ ! -f .env ]; then
  echo "No .env yet -- run ./scripts/install.sh first." >&2
  exit 1
fi

SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"
run_as="${SUDO_USER:-$(id -un)}"
docker_bin="$(command -v docker)"
data_root="$(grep -E '^HOST_DATA_ROOT=' .env | cut -d= -f2-)"
config_root="$(grep -E '^HOST_CONFIG_ROOT=' .env | cut -d= -f2-)"

# systemd splits RequiresMountsFor= on spaces; escape them so "/mnt/My Disk" stays one path.
sp='\x20'
mounts="${data_root// /$sp} ${config_root// /$sp}"

unit="$(mktemp)"
cat > "$unit" <<UNIT
[Unit]
Description=videoteca home media server (docker compose)
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target
RequiresMountsFor=$mounts

[Service]
Type=oneshot
RemainAfterExit=yes
User=$run_as
WorkingDirectory=$HERE
ExecStartPre=/usr/bin/env bash "$HERE/scripts/preflight.sh"
# A slow service can leave its dependents with "dependency failed to start" the first
# time; a second up starts them.
ExecStart=/bin/sh -c '$docker_bin compose up -d || (sleep 30; $docker_bin compose up -d)'
ExecStop=$docker_bin compose stop
TimeoutStartSec=900

[Install]
WantedBy=multi-user.target
UNIT

$SUDO install -m 0644 "$unit" /etc/systemd/system/videoteca.service
rm -f "$unit"
$SUDO systemctl enable docker
$SUDO systemctl daemon-reload
$SUDO systemctl enable videoteca.service
echo "videoteca.service installed and enabled (runs as $run_as from $HERE)."
echo "Start it now:  sudo systemctl start videoteca"
echo "Status / logs: systemctl status videoteca ; journalctl -u videoteca"
