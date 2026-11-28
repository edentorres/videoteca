#!/usr/bin/env bash
# Interactive wizard: builds .env from .env.example. Runs on macOS, Linux and WSL2.
# Kept compatible with the bash 3.2 that ships with macOS.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"

if [ -f .env ] && [ "${1:-}" != "--force" ]; then
  echo ".env already exists -- not overwriting it, so your secrets are safe."
  echo "To really start over from scratch: ./scripts/setup.sh --force"
  exit 1
fi

cp .env.example .env

# Replace the VAR= line in .env. The value goes through the environment, not through a
# regex, so paths with / & \ | or spaces are written exactly as typed.
set_env() {
  VAL="$2" awk -v k="$1" 'BEGIN { v = ENVIRON["VAL"] }
    index($0, k "=") == 1 { print k "=" v; next } { print }' .env > .env.tmp
  mv .env.tmp .env
}

prompt() {
  local var="$1" label="$2" default="$3"
  local value
  read -r -p "$label [$default]: " value || true
  value="${value:-$default}"
  set_env "$var" "$value"
}

detect_tz() {
  if [ -n "${TZ:-}" ]; then echo "$TZ"; return; fi
  if command -v timedatectl >/dev/null 2>&1; then
    local t; t="$(timedatectl show -p Timezone --value 2>/dev/null || true)"
    if [ -n "$t" ]; then echo "$t"; return; fi
  fi
  if [ -L /etc/localtime ]; then
    readlink /etc/localtime | sed 's|.*/zoneinfo/||'
    return
  fi
  echo "Etc/UTC"
}

os="linux"
case "$(uname -s)" in
  Darwin) os="macos" ;;
  Linux) grep -qi microsoft /proc/version 2>/dev/null && os="wsl" ;;
esac

echo "== videoteca setup =="
echo "This builds your .env. Paths, user and time zone are required to start; everything"
echo "else has a sensible default or is filled in after the first start (see docs/SETUP.md)."
echo

default_data_root="$HERE/data"
prompt HOST_DATA_ROOT "Where your library (movies, shows, books) and backups live, absolute path" "$default_data_root"
prompt HOST_CONFIG_ROOT "Where each app's settings/databases live, absolute path (can be inside the one above)" "$default_data_root/appdata"
prompt PUID "PUID (user that owns the files)" "$(id -u 2>/dev/null || echo 1000)"
prompt PGID "PGID (group that owns the files)" "$(id -g 2>/dev/null || echo 1000)"
prompt TZ "Time zone (tz database name, e.g. America/New_York)" "$(detect_tz)"

echo
echo "-- Optional (press Enter to skip; you can fill these in later) --"
prompt HARDCOVER_API_KEY "Hardcover API key (book ratings and covers)" ""
prompt LETTERBOXD_USERNAME "Letterboxd username" ""

echo "Each app asks you to create its admin user on first login, in its own web page."

echo
data_root="$(grep '^HOST_DATA_ROOT=' .env | cut -d= -f2-)"
config_root="$(grep '^HOST_CONFIG_ROOT=' .env | cut -d= -f2-)"
# The mounts use create_host_path: false -- the folders must exist beforehand.
mkdir -p "$data_root"/media/movies "$data_root"/media/series \
         "$data_root"/media/books/ebooks "$data_root"/media/books/audiobooks "$data_root"/backups/config
for d in jellyfin calibre calibre-web audiobookshelf media-ops; do mkdir -p "$config_root/config/$d"; done
mkdir -p "$config_root"/metadata/audiobookshelf "$config_root"/state/media-ops

echo
echo "Done. .env written to $HERE/.env"
echo
case "$os" in
  wsl)
    echo "On Windows/WSL2: fill in HOST_DATA_ROOT_WIN and HOST_CONFIG_ROOT_WIN in .env by hand"
    echo "(same disks, native Windows format -- see the comment in .env.example)." ;;
  macos)
    echo "On a Mac: see macos/README.md to keep the Mac awake and start videoteca at login." ;;
  linux)
    echo "On Linux: see linux/README.md to start videoteca automatically at boot." ;;
esac
echo
echo "Check before starting: ./scripts/validate-env.sh"
echo "Start:                 ./scripts/install.sh"
echo
echo "IMPORTANT -- two-phase setup (see docs/SETUP.md):"
echo "  1. Start the stack and create your user in Jellyfin (http://localhost:8096)."
echo "  2. Create an API key in Jellyfin, paste it into .env (JELLYFIN_API_KEY), then: docker compose up -d media-ops"
