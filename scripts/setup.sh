#!/usr/bin/env bash
# Interactive wizard: builds .env from .env.example. Runs on macOS/Linux/WSL2.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"

if [ -f .env ] && [ "${1:-}" != "--force" ]; then
  echo ".env already exists -- not overwriting it, so your secrets are safe."
  echo "To really start over from scratch: ./scripts/setup.sh --force"
  exit 1
fi

cp .env.example .env

prompt() {
  local var="$1" label="$2" default="$3"
  local value
  read -r -p "$label [$default]: " value
  value="${value:-$default}"
  # Escape & and / so sed doesn't choke on paths.
  local escaped
  escaped=$(printf '%s' "$value" | sed -e 's/[&/\]/\&/g')
  sed -i.bak "s|^${var}=.*|${var}=${escaped}|" .env
  rm -f .env.bak
}

echo "== videoteca setup =="
echo "This builds your .env. Paths, user and time zone are required to start; everything"
echo "else has a sensible default or is filled in after the first start (see docs/SETUP.md)."
echo

default_data_root="$HERE/data"
prompt HOST_DATA_ROOT "Where your library (movies, shows, books) and backups live, absolute path" "$default_data_root"
prompt HOST_CONFIG_ROOT "Where each app's settings/databases live, absolute path (can be inside the one above)" "$default_data_root/appdata"

if command -v id >/dev/null 2>&1; then
  detected_puid="$(id -u)"
  detected_pgid="$(id -g)"
else
  detected_puid=1000
  detected_pgid=1000
fi
prompt PUID "PUID (user that owns the files)" "$detected_puid"
prompt PGID "PGID (group that owns the files)" "$detected_pgid"
prompt TZ "Time zone (tz database name, e.g. America/New_York)" "${TZ:-Etc/UTC}"

echo
echo
echo "-- Optional (press Enter to skip; you can fill these in later) --"
prompt HARDCOVER_API_KEY "Hardcover API key (book ratings and covers)" ""
prompt LETTERBOXD_USERNAME "Letterboxd username" ""

echo "Each app asks you to create its admin user on first login, in its own web page."

echo
data_root="$(grep '^HOST_DATA_ROOT=' .env | cut -d= -f2-)"
config_root="$(grep '^HOST_CONFIG_ROOT=' .env | cut -d= -f2-)"
# The mounts use create_host_path: false -- the folders must exist beforehand.
mkdir -p "$data_root"/media/{movies,series} "$data_root"/media/books/{ebooks,audiobooks} "$data_root"/backups/config
mkdir -p "$config_root"/config/{jellyfin,calibre,calibre-web,audiobookshelf,media-ops} "$config_root"/metadata/audiobookshelf "$config_root"/state/media-ops

echo
echo "Done. .env written to $HERE/.env"
echo
echo "On Windows/WSL2: fill in HOST_DATA_ROOT_WIN and HOST_CONFIG_ROOT_WIN in .env by hand"
echo "(same disks, native Windows format -- see the comment in .env.example). On"
echo "macOS/Linux leave them empty."
echo
echo "Check before starting: ./scripts/validate-env.sh"
echo "Start:                 ./scripts/install.sh"
echo
echo "IMPORTANT -- two-phase setup (see docs/SETUP.md):"
echo "  1. Start the stack and create your user in Jellyfin (http://localhost:8096)."
echo "  2. Create an API key in Jellyfin, paste it into .env (JELLYFIN_API_KEY), then: docker compose up -d media-ops"
