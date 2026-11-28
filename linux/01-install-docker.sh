#!/usr/bin/env bash
# Installs Docker Engine + the Docker Compose v2 plugin from Docker's official repository
# (https://docs.docker.com/engine/install/). Distro packages are often too old: videoteca
# needs Compose >= 2.20.
# Supports Ubuntu, Debian and their derivatives (Linux Mint, Pop!_OS, Raspberry Pi OS 64-bit...)
# and Fedora. Safe to run again.
set -euo pipefail

if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  echo "Docker and Compose v2 are already installed:"
  docker --version; docker compose version
  exit 0
fi

SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"

# shellcheck disable=SC1091
. /etc/os-release
base=""
case "${ID:-}" in
  ubuntu|debian|fedora) base="$ID" ;;
  raspbian) base="debian" ;;
  *)
    case " ${ID_LIKE:-} " in
      *" ubuntu "*) base="ubuntu" ;;
      *" debian "*) base="debian" ;;
      *" fedora "*) base="fedora" ;;
    esac ;;
esac

case "$base" in
  ubuntu|debian)
    # Derivatives (e.g. Linux Mint) report their own codename; Docker's repo needs the
    # Ubuntu/Debian one they are built on.
    codename="${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}"
    if [ "$base" = "debian" ] && [ -n "${DEBIAN_CODENAME:-}" ]; then codename="$DEBIAN_CODENAME"; fi
    if [ -z "$codename" ]; then
      echo "Couldn't detect your $base release codename. Follow https://docs.docker.com/engine/install/$base/" >&2
      exit 1
    fi
    echo "== Installing Docker from Docker's repository ($base $codename) =="
    $SUDO apt-get update
    $SUDO apt-get install -y ca-certificates curl
    $SUDO install -m 0755 -d /etc/apt/keyrings
    $SUDO curl -fsSL "https://download.docker.com/linux/$base/gpg" -o /etc/apt/keyrings/docker.asc
    $SUDO chmod a+r /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/$base $codename stable" \
      | $SUDO tee /etc/apt/sources.list.d/docker.list >/dev/null
    $SUDO apt-get update
    $SUDO apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    ;;
  fedora)
    echo "== Installing Docker from Docker's repository (Fedora) =="
    $SUDO dnf -y install dnf-plugins-core
    repo="https://download.docker.com/linux/fedora/docker-ce.repo"
    $SUDO dnf config-manager addrepo --from-repofile="$repo" 2>/dev/null \
      || $SUDO dnf config-manager --add-repo "$repo"
    $SUDO dnf -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    ;;
  *)
    echo "Your distribution (${PRETTY_NAME:-unknown}) isn't handled by this script." >&2
    echo "Install Docker Engine and the Compose v2 plugin following https://docs.docker.com/engine/install/" >&2
    exit 1 ;;
esac

if command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
  $SUDO systemctl enable --now docker
fi

# Let your user run docker without sudo (the installer and autostart need it).
target_user="${SUDO_USER:-$(id -un)}"
if [ "$target_user" != "root" ]; then
  $SUDO groupadd -f docker
  $SUDO usermod -aG docker "$target_user"
  echo
  echo "Added '$target_user' to the 'docker' group. Log out and back in (or reboot) for it to apply."
fi

echo
docker --version
docker compose version
echo "Docker is installed. Next: ./linux/02-power-settings.sh (optional) and ./scripts/install.sh"
