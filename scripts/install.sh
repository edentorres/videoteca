#!/usr/bin/env bash
# One-command installer: chains everything docs/SETUP.md would otherwise have you do by hand --
# the wizard (if needed), preflight, starting the stack, waiting until it's healthy, and
# showing you where to go. Safe to run again at any time (never overwrites an existing .env,
# never restarts anything that is already healthy).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"

if [ ! -f .env ]; then
  echo "== No .env yet -- starting the wizard =="
  ./scripts/setup.sh
  echo
  echo "Review .env (paths and optional settings), then run ./scripts/install.sh again."
  exit 0
fi

echo "== 1/5: preflight =="
./scripts/preflight.sh

echo
echo "== 2/5: starting the stack =="
docker compose up -d

echo
echo "== 3/5: waiting for services to be 'running' (up to 180s) =="
services="$(docker compose config --services)"
deadline=$((SECONDS + 180))
pending=""
while [ "$SECONDS" -lt "$deadline" ]; do
  running="$(docker compose ps --status running --services 2>/dev/null || true)"
  pending=""
  for s in $services; do
    if ! printf '%s\n' "$running" | grep -qx "$s"; then
      pending="$pending $s"
    fi
  done
  [ -z "$pending" ] && break
  sleep 3
done
if [ -n "$pending" ]; then
  echo "WARNING: not 'running' yet (they may just be slow to start):" >&2
  echo "  $pending" >&2
else
  echo "OK -- all active services are 'running'."
fi

echo
echo "== 3b/5: waiting for services with a healthcheck to be 'healthy' (up to 120s) =="
# 'running' doesn't mean the web UI/API answers yet -- an app can be running and still
# initializing its database. Only waits for active services that declare a healthcheck in
# compose; the rest (no healthcheck) are left out of this check.
active_services="$(docker compose ps --services 2>/dev/null || true)"
deadline=$((SECONDS + 120))
unhealthy=""
while [ "$SECONDS" -lt "$deadline" ]; do
  unhealthy=""
  for s in $active_services; do
    health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$s" 2>/dev/null || true)"
    if [ -n "$health" ] && [ "$health" != "healthy" ]; then
      unhealthy="$unhealthy $s"
    fi
  done
  [ -z "$unhealthy" ] && break
  sleep 3
done
if [ -n "$unhealthy" ]; then
  echo "WARNING: not 'healthy' yet (they may just be slow, or something is wrong):" >&2
  echo "  $unhealthy" >&2
  echo "  Check with: docker compose logs -f <service>" >&2
else
  echo "OK -- all services with a healthcheck are 'healthy'."
fi

echo
echo "== 4/5: Jellyfin API key =="
jf_key_var="JELLYFIN_API_KEY"
if ! grep -qE "^${jf_key_var}=.+" .env; then
  echo "JELLYFIN_API_KEY is not set yet: in Jellyfin go to Dashboard > API Keys, create one,"
  echo "paste it into .env and run: docker compose up -d media-ops"
else
  echo "OK -- JELLYFIN_API_KEY is set."
fi

echo
echo "== 5/5: your services =="
bind_ip="$(grep -E '^BIND_IP=' .env | cut -d= -f2- || true)"
bind_ip="${bind_ip:-0.0.0.0}"
[ "$bind_ip" = "0.0.0.0" ] && bind_ip="localhost"

port_of() { grep -E "^${1}=" .env | head -1 | cut -d= -f2-; }

print_row() {
  local svc="$1" label="$2" portvar="$3"
  if printf '%s\n' "$services" | grep -qx "$svc"; then
    local port
    port="$(port_of "$portvar")"
    [ -n "$port" ] && printf '  %-28s http://%s:%s\n' "$label" "$bind_ip" "$port"
  fi
}

echo "Apps:"
print_row "audiobookshelf" "Audiobookshelf" "AUDIOBOOKSHELF_PORT"
print_row "calibre-web" "Calibre-Web" "CALIBRE_WEB_PORT"
print_row "calibre" "Calibre" "CALIBRE_PORT"
print_row "jellyfin" "Jellyfin" "JELLYFIN_PORT"
echo
echo "First login: each app asks you to create its admin user (see docs/SETUP.md)."
