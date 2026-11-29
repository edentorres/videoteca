#!/bin/bash
# videoteca installer for macOS: the steps. "Install videoteca.app" (an AppleScript applet,
# see installer.applescript) shows the dialogs and the progress bar, and calls this script
# once per step:
#
#   install.sh t <key>                      translated text (strings.sh)
#   install.sh check                        macOS, memory, disk
#   install.sh need-docker                  prints yes/no
#   install.sh get-docker                   downloads Docker.dmg, mounts it, checks the signature
#   install.sh docker-admin <user> [awake]  (run as root by the applet) installs Docker; awake: no sleep on power
#   install.sh awake-admin                  (root) no sleep while plugged in
#   install.sh start-docker                 opens Docker Desktop, waits for the engine
#   install.sh prepare <payload> <data> <tasks>   copies the app files, folders, .env
#   install.sh pull | up | wait-setup | shortcuts <tasks> | configured | final-up
#
# Exit 0 = ok. On failure the last line of stdout is the message to show.
# bash 3.2 (the one macOS ships). Log: ~/Library/Application Support/videoteca/logs/install.log
set -u

APP="$HOME/Library/Application Support/videoteca"
LOG_DIR="$APP/logs"
mkdir -p "$LOG_DIR" 2>/dev/null
LOG="$LOG_DIR/install.log"
HERE="$(cd "$(dirname "$0")" && pwd)"
DMG_MOUNT="/Volumes/Docker"

export LANGCODE="en"   # read by strings.sh
case "$(defaults read -g AppleLanguages 2>/dev/null | sed -n 2p | tr -d ' ",')" in es*) LANGCODE="es" ;; esac
# shellcheck source=strings.sh
. "$HERE/strings.sh"

log() { printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"; }
fail() { log "FAILED: $*"; echo "$*"; echo "$*" >&2; exit 1; }   # stderr: what AppleScript shows

docker_bin() {
  for d in /usr/local/bin/docker /opt/homebrew/bin/docker "$HOME/.docker/bin/docker" \
           /Applications/Docker.app/Contents/Resources/bin/docker; do
    [ -x "$d" ] && { echo "$d"; return 0; }
  done
  return 1
}

# `docker compose`, or the standalone binary Docker Desktop also ships.
compose() {
  local d; d="$(docker_bin)" || return 1
  if "$d" compose version >/dev/null 2>&1; then
    (cd "$APP" && "$d" compose "$@")
  else
    (cd "$APP" && /Applications/Docker.app/Contents/Resources/bin/docker-compose "$@")
  fi
}

env_value() { grep -E "^$1=" "$APP/.env" 2>/dev/null | head -1 | cut -d= -f2-; }
set_env() {  # value through the environment, so / & \ | and spaces are written as-is
  VAL="$2" awk -v k="$1" 'BEGIN { v = ENVIRON["VAL"]; done = 0 }
    index($0, k "=") == 1 { print k "=" v; done = 1; next } { print }
    END { if (!done) print k "=" v }' "$APP/.env" > "$APP/.env.tmp" && mv "$APP/.env.tmp" "$APP/.env"
}

port_busy() { [ -n "$(lsof -nP -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null)" ]; }
pick_port() {
  local p
  for p in "$1" $(( $1 + 10000 )) $(( $1 + 20000 )); do port_busy "$p" || { echo "$p"; return; }; done
  echo $(( $1 + 30000 ))
}

lan_ip() {
  local ifc; ifc="$(route -n get default 2>/dev/null | awk '/interface:/ {print $2}')"
  [ -n "$ifc" ] && ipconfig getifaddr "$ifc" 2>/dev/null
}

cmd="${1:-}"; shift || true
case "$cmd" in
  t) t "$1" ;;

  check)
    log "==== check ===="
    major="$(sw_vers -productVersion | cut -d. -f1)"
    log "macOS $(sw_vers -productVersion), $(uname -m)"
    [ "$major" -ge 13 ] || fail "$(t errMacos)"
    mem_gb=$(( $(sysctl -n hw.memsize) / 1073741824 ))
    free_gb=$(( $(df -k "$HOME" | awk 'NR==2 {print $4}') / 1048576 ))
    log "memory ${mem_gb} GB, free disk ${free_gb} GB"
    [ "$free_gb" -ge 15 ] || fail "$(t errDisk)"
    [ "$mem_gb" -ge 8 ] || echo "lowram"
    ;;

  need-docker)
    if [ -d /Applications/Docker.app ] || docker_bin >/dev/null; then echo no; else echo yes; fi ;;

  get-docker)
    arch="amd64"; [ "$(uname -m)" = "arm64" ] && arch="arm64"
    dmg="${TMPDIR:-/tmp}/videoteca-Docker.dmg"
    log "downloading Docker.dmg ($arch)"
    curl -fL --retry 3 -o "$dmg" "https://desktop.docker.com/mac/main/$arch/Docker.dmg" >> "$LOG" 2>&1 \
      || fail "$(t errDocker)"
    [ -d "$DMG_MOUNT" ] && hdiutil detach "$DMG_MOUNT" -quiet >/dev/null 2>&1
    hdiutil attach "$dmg" -nobrowse -quiet >> "$LOG" 2>&1 || fail "$(t errDocker)"
    # Only install a Docker.app signed by Docker, Inc. and accepted by Gatekeeper.
    sig="$(codesign -dv --verbose=2 "$DMG_MOUNT/Docker.app" 2>&1)"
    log "signature: $(echo "$sig" | grep -E '^Authority=' | head -1)"
    if ! codesign --verify --deep --strict "$DMG_MOUNT/Docker.app" >> "$LOG" 2>&1 \
       || ! echo "$sig" | grep -q "Authority=Developer ID Application: Docker Inc" \
       || ! spctl --assess --type execute "$DMG_MOUNT/Docker.app" >> "$LOG" 2>&1; then
      hdiutil detach "$DMG_MOUNT" -quiet >/dev/null 2>&1; rm -f "$dmg"
      fail "$(t errDockerSig)"
    fi
    echo ok ;;

  docker-admin)  # root, via "do shell script ... with administrator privileges"
    user="$1"
    # The person accepted Docker's terms in the installer's first dialog.
    "$DMG_MOUNT/Docker.app/Contents/MacOS/install" --accept-license --user="$user" >> "$LOG" 2>&1
    code=$?
    hdiutil detach "$DMG_MOUNT" -quiet >/dev/null 2>&1
    rm -f "${TMPDIR:-/tmp}/videoteca-Docker.dmg"
    [ "${2:-}" = "awake" ] && pmset -c sleep 0 >> "$LOG" 2>&1
    chown "$user" "$LOG" 2>/dev/null
    [ "$code" -eq 0 ] || fail "$(t errDocker) (install exit $code)"
    echo ok ;;

  awake-admin)
    pmset -c sleep 0 >> "$LOG" 2>&1 && log "power: no sleep while plugged in"
    chown "${SUDO_USER:-$(stat -f %Su "$HOME")}" "$LOG" 2>/dev/null
    echo ok ;;

  start-docker)
    d="$(docker_bin)" || true
    if [ -n "$d" ] && "$d" info >/dev/null 2>&1; then echo ok; exit 0; fi
    open -ga Docker || open -a /Applications/Docker.app
    for _ in $(seq 1 180); do
      d="$(docker_bin)" && "$d" info >/dev/null 2>&1 && { log "docker engine up"; echo ok; exit 0; }
      sleep 5
    done
    fail "$(t errDocker)" ;;

  prepare)
    payload="$1"; data="$2"; tasks="$3"
    log "==== prepare: data=$data tasks=$tasks ===="
    mkdir -p "$APP"
    # App files: replaced on every install (an update), .env and logs kept.
    for item in compose.yaml compose.installer.yaml compose patches scripts setup .env.example LICENSE README.md installer; do
      rm -rf "${APP:?}/$item"
      cp -R "$payload/$item" "$APP/$item" 2>> "$LOG" || fail "copy $item"
    done
    for sub in media/movies media/series media/books/ebooks media/books/audiobooks backups/config; do
      mkdir -p "$data/$sub" || fail "$(t errCompose) $data"
    done
    mkdir -p "$APP/appdata"
    [ -f "$APP/.env" ] || cp "$APP/.env.example" "$APP/.env"
    grep -q '^# 9\. INSTALLER' "$APP/.env" || printf '\n# 9. INSTALLER (written by the Mac installer)\n' >> "$APP/.env"
    bind="127.0.0.1"; case ",$tasks," in *,lan,*) bind="0.0.0.0" ;; esac
    tz="$(readlink /etc/localtime 2>/dev/null | sed 's|.*/zoneinfo/||')"; [ -n "$tz" ] || tz="Etc/UTC"
    set_env HOST_DATA_ROOT "$data"
    set_env HOST_CONFIG_ROOT "$APP/appdata"
    set_env PUID "$(id -u)"
    set_env PGID "$(id -g)"
    set_env TZ "$tz"
    set_env BIND_IP "$bind"
    set_env COMPOSE_PATH_SEPARATOR ":"
    set_env COMPOSE_FILE "compose.yaml:compose.installer.yaml${VIDEOTECA_EXTRA_COMPOSE:+:$VIDEOTECA_EXTRA_COMPOSE}"
    set_env HOST_LAN_IP "$(lan_ip)"
    # Ports: keep the ones already in .env (a reinstall must not move them).
    for kv in JELLYFIN_PORT=8096 CALIBRE_WEB_PORT=8083 AUDIOBOOKSHELF_PORT=13378 CALIBRE_PORT=8181 CALIBRE_HTTPS_PORT=8084 SETUP_PORT=8099; do
      k="${kv%%=*}"; def="${kv#*=}"
      grep -q "^# installer-port $k" "$APP/.env" && continue
      set_env "$k" "$(pick_port "$def")"
      printf '# installer-port %s\n' "$k" >> "$APP/.env"
    done
    log "wrote .env (data: $data, bind: $bind, tz: $tz)"
    echo ok ;;

  pull)
    compose pull --quiet >> "$LOG" 2>&1 || compose pull --quiet >> "$LOG" 2>&1 || fail "$(t errCompose) $LOG"
    echo ok ;;

  up)
    compose --profile init run --rm setup-init >> "$LOG" 2>&1 || fail "$(t errCompose) $LOG"
    compose up -d >> "$LOG" 2>&1 || { sleep 20; compose up -d >> "$LOG" 2>&1; } || fail "$(t errCompose) $LOG"
    echo ok ;;

  wait-setup)
    port="$(env_value SETUP_PORT)"
    for _ in $(seq 1 60); do
      curl -fsS -o /dev/null "http://localhost:$port/api/state" && { echo ok; exit 0; }
      sleep 5
    done
    fail "$(t errCompose) $LOG" ;;

  shortcuts)
    tasks="$1"; data="$(env_value HOST_DATA_ROOT)"; port="$(env_value SETUP_PORT)"
    desk="${VIDEOTECA_DESKTOP:-$HOME/Desktop}"
    mkdir -p "$desk"
    cat > "$desk/videoteca.webloc" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>URL</key><string>http://localhost:$port/</string></dict></plist>
EOF
    ln -sfn "$data/media/movies" "$desk/$(t shortcutMovies)"
    ln -sfn "$data/media/series" "$desk/$(t shortcutShows)"
    ln -sfn "$data/media/books/audiobooks" "$desk/$(t shortcutAudiobooks)"
    agents="${VIDEOTECA_LAUNCHAGENTS:-$HOME/Library/LaunchAgents}"
    plist="$agents/org.videoteca.start.plist"
    case ",$tasks," in
      *,autostart,*)
        mkdir -p "$agents"
        cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>org.videoteca.start</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$APP/installer/macos/start-videoteca.sh</string></array>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$LOG_DIR/start.log</string>
  <key>StandardErrorPath</key><string>$LOG_DIR/start.log</string>
</dict></plist>
EOF
        log "autostart: $plist" ;;
      *) rm -f "$plist" ;;
    esac
    echo ok ;;

  configured)
    port="$(env_value SETUP_PORT)"
    curl -fsS "http://localhost:$port/api/state" 2>/dev/null | grep -q '"configured": true' && echo yes || echo no ;;

  final-up)
    compose up -d >> "$LOG" 2>&1
    log "wizard finished; stack restarted with the Jellyfin key"
    echo ok ;;

  *) echo "usage: install.sh <step> (see the top of this file)"; exit 2 ;;
esac
