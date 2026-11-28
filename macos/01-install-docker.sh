#!/usr/bin/env bash
# Installs Docker Desktop for Mac (Apple silicon or Intel) and waits until it's running.
# Uses Homebrew if you have it; otherwise opens Docker's download page.
# Docker Desktop supports the current macOS and the two previous versions.
set -euo pipefail

if [ "$(uname -s)" != "Darwin" ]; then echo "This script is for macOS." >&2; exit 1; fi

if [ ! -d /Applications/Docker.app ]; then
  if command -v brew >/dev/null 2>&1; then
    echo "== Installing Docker Desktop with Homebrew =="
    brew install --cask docker-desktop 2>/dev/null || brew install --cask docker
  else
    echo "Homebrew isn't installed, so download Docker Desktop yourself:"
    echo "  https://www.docker.com/products/docker-desktop/"
    echo "(pick 'Apple silicon' or 'Intel chip' -- check in Apple menu > About This Mac)."
    open "https://www.docker.com/products/docker-desktop/" 2>/dev/null || true
    echo "Install it, open it once, then run this script again."
    exit 1
  fi
fi

if ! docker info >/dev/null 2>&1; then
  echo "== Opening Docker Desktop =="
  open -a Docker
  echo "The first time, Docker Desktop shows its terms and a sign-in screen. Read and accept the"
  echo "terms if you agree; you can continue without an account. Waiting for the engine..."
  for _ in $(seq 1 120); do
    docker info >/dev/null 2>&1 && break
    sleep 5
  done
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker Desktop isn't answering yet. Finish its first-run screens and run this again." >&2
  exit 1
fi
docker --version
docker compose version
echo "Docker is ready. Next: ./macos/02-power-settings.sh and ./scripts/install.sh"
