#!/bin/bash
# Starts videoteca at login (LaunchAgent org.videoteca.start, made by the Mac installer).
#   1. Docker Desktop open and its engine answering
#   2. the library folder present (an external disk can mount late)
#   3. HOST_LAN_IP refreshed (the router may have given this Mac a new address)
#   4. setup-init, then docker compose up -d, with retries
# Output goes to ~/Library/Application Support/videoteca/logs/start.log (set in the plist).
set -u
APP="$HOME/Library/Application Support/videoteca"
cd "$APP" || exit 1
say() { printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }
env_value() { grep -E "^$1=" .env | head -1 | cut -d= -f2-; }
docker_bin() {
  for d in /usr/local/bin/docker /opt/homebrew/bin/docker "$HOME/.docker/bin/docker" /Applications/Docker.app/Contents/Resources/bin/docker; do
    [ -x "$d" ] && { echo "$d"; return 0; }
  done
  return 1
}
warn() {
  say "ERROR: $*"
  osascript -e "display notification \"$*\" with title \"videoteca\"" >/dev/null 2>&1
  exit 1
}

say "==== start ===="
D="$(docker_bin)" || warn "Docker isn't installed."
if ! "$D" info >/dev/null 2>&1; then
  open -ga Docker
  for _ in $(seq 1 120); do "$D" info >/dev/null 2>&1 && break; sleep 5; done
  "$D" info >/dev/null 2>&1 || warn "Docker didn't start. Open Docker from Applications."
fi
say "docker engine up"

data="$(env_value HOST_DATA_ROOT)"
for _ in $(seq 1 120); do [ -d "$data" ] && break; sleep 5; done
[ -d "$data" ] || warn "The videoteca folder ($data) isn't there. Is the disk connected?"

ifc="$(route -n get default 2>/dev/null | awk '/interface:/ {print $2}')"
ip="$( [ -n "$ifc" ] && ipconfig getifaddr "$ifc" 2>/dev/null)"
if [ -n "$ip" ] && [ "$ip" != "$(env_value HOST_LAN_IP)" ]; then
  VAL="$ip" awk 'BEGIN { v = ENVIRON["VAL"] } /^HOST_LAN_IP=/ { print "HOST_LAN_IP=" v; next } { print }' .env > .env.tmp && mv .env.tmp .env
  say "HOST_LAN_IP -> $ip"
fi

"$D" compose --profile init run --rm setup-init
for attempt in 1 2 3 4; do
  say "docker compose up -d (attempt $attempt)"
  "$D" compose up -d && { say "ok"; exit 0; }
  sleep 30
done
warn "videoteca couldn't start. See logs/start.log."
