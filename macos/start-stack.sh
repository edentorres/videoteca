#!/usr/bin/env bash
# Starts videoteca on a Mac in the order that doesn't break anything:
#   1. Docker Desktop open and its engine answering
#   2. HOST_DATA_ROOT and HOST_CONFIG_ROOT present (an external disk can mount late)
#   3. scripts/preflight.sh
#   4. docker compose up -d, with retries
# Run by the LaunchAgent that 03-autostart.sh installs; can also be run by hand.
# Log: logs/autostart.log at the repo root (ignored by git).
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"
mkdir -p logs
LOG="logs/autostart.log"
log() { printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "$LOG"; }
env_value() { grep -E "^$1=" .env 2>/dev/null | head -1 | cut -d= -f2-; }

wait_until() {  # wait_until <seconds> <command...>
  local limit="$1"; shift
  local t=0
  until "$@" >/dev/null 2>&1; do
    [ "$t" -ge "$limit" ] && return 1
    sleep 5; t=$((t + 5))
  done
}

log "==== start-stack: begin ===="

if ! docker info >/dev/null 2>&1; then
  log "opening Docker Desktop"
  open -ga Docker
  if ! wait_until 300 docker info; then log "ERROR: Docker engine didn't answer within 300s -- aborting"; exit 1; fi
fi
log "OK: Docker engine answering"

for var in HOST_DATA_ROOT HOST_CONFIG_ROOT; do
  dir="$(env_value "$var")"
  if [ -n "$dir" ] && ! wait_until 600 test -d "$dir"; then
    log "ERROR: $var ($dir) isn't available after 10 min -- is the disk connected? Aborting so nothing starts against a missing folder."
    exit 1
  fi
done
log "OK: library and config folders present"

if ! bash scripts/preflight.sh >>"$LOG" 2>&1; then log "ERROR: preflight failed (details above) -- aborting"; exit 1; fi

code=1
for attempt in 1 2 3 4; do
  log "docker compose up -d (attempt $attempt)"
  if docker compose up -d >>"$LOG" 2>&1; then code=0; break; fi
  sleep 30
done
[ "$code" -ne 0 ] && log "WARNING: compose up still failing after 4 attempts -- see $LOG"

sleep 30
bad="$(docker compose ps -a --format '{{.Name}} {{.State}} {{.Health}}' 2>/dev/null \
  | awk '$2 != "running" || ($3 != "" && $3 != "healthy")')"
if [ -z "$bad" ]; then log "OK: everything running/healthy"; else log "pending (may still be starting): $(echo "$bad" | tr '\n' ';')"; fi
log "==== start-stack: end ===="
