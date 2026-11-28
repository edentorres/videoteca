#!/usr/bin/env bash
# Checks that .env has the minimum needed to start. Never prints secret values, only
# whether they are missing.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"

if [ ! -f .env ]; then
  echo "No .env yet -- run ./scripts/setup.sh first."
  exit 1
fi

# Read .env the way Docker Compose does (NAME=value, the rest of the line is the value,
# optional surrounding quotes) instead of sourcing it as shell: paths with spaces, & or |
# are normal (e.g. "/Volumes/My Disk") and must not be executed.
while IFS= read -r line || [ -n "$line" ]; do
  line="${line%$'\r'}"
  case "$line" in ''|'#'*) continue ;; esac
  key="${line%%=*}"
  val="${line#*=}"
  case "$key" in *[!A-Za-z0-9_]*|[0-9]*|'') continue ;; esac
  case "$val" in \"*\") val="${val#\"}"; val="${val%\"}" ;; \'*\') val="${val#\'}"; val="${val%\'}" ;; esac
  export "$key=$val"
done < .env

missing=()
warn=()

require() {
  local var="$1"
  local value="${!var:-}"
  if [ -z "$value" ]; then
    missing+=("$var")
  fi
}

require HOST_DATA_ROOT
require HOST_CONFIG_ROOT
require PUID
require PGID
require TZ

for var in HOST_DATA_ROOT HOST_CONFIG_ROOT; do
  value="${!var:-}"
  case "$value" in
    /*) : ;;
    "") : ;;
    *)
      warn+=("$var='$value' is not an absolute path -- see the comment in .env.example (compose includes resolve relative paths in unexpected ways)")
      ;;
  esac
done

if [ "${HOST_CONFIG_ROOT:-}" = "/absolute/path/to/videoteca-appdata" ]; then
  missing+=("HOST_CONFIG_ROOT still has the .env.example placeholder -- set a real path (the /config mounts fail on purpose, via create_host_path:false, if the path doesn't exist)")
fi

known_profiles="automation fix-metadata"
for p in ${COMPOSE_PROFILES//,/ }; do
  found=0
  for k in $known_profiles; do
    [ "$p" = "$k" ] && found=1
  done
  [ "$found" = 0 ] && warn+=("unknown profile in COMPOSE_PROFILES: '$p' (valid: $known_profiles)")
done

if [ "${#missing[@]}" -gt 0 ]; then
  echo "Required variables missing from .env:"
  printf '  - %s\n' "${missing[@]}"
fi

if [ "${#warn[@]}" -gt 0 ]; then
  echo "Warnings (startup isn't blocked, but something won't work):"
  printf '  - %s\n' "${warn[@]}"
fi

if [ "${#missing[@]}" -gt 0 ]; then
  exit 1
fi

echo "OK -- .env has the minimum needed to start."
exit 0
