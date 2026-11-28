#!/usr/bin/env bash
# Checks before starting the stack: Compose version, a valid .env, a config that renders
# without errors, and no absolute paths from another machine pasted in by accident.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"

echo "== 0. WSL distro behind HOST_CONFIG_ROOT_WIN (if any) =="
# If HOST_CONFIG_ROOT_WIN points to \\wsl.localhost\<Distro>\..., Docker Desktop can create
# the /config bind mounts BEFORE that distro has finished starting. When that happens,
# Windows resolves the path as an empty folder instead of failing, and the service starts
# with a "blank" config (it looks like the service was reset, with no visible error).
# See docs/TROUBLESHOOTING.md ("An app starts without my library"). Make sure the distro is
# Running before touching compose.
if [ -f .env ]; then
  host_config_root_win="$(grep -E '^HOST_CONFIG_ROOT_WIN=' .env | head -1 | cut -d= -f2- || true)"
else
  host_config_root_win=""
fi

wsl_distro=""
case "$host_config_root_win" in
  '\\wsl.localhost\'*) tmp="${host_config_root_win#\\\\wsl.localhost\\}"; wsl_distro="${tmp%%\\*}" ;;
  '\\wsl$\'*)          tmp="${host_config_root_win#\\\\wsl\$\\}"; wsl_distro="${tmp%%\\*}" ;;
esac

if [ -n "$wsl_distro" ] && command -v wsl.exe >/dev/null 2>&1; then
  wsl_state() {
    wsl.exe -l -v 2>/dev/null | iconv -f UTF-16LE -t UTF-8 2>/dev/null \
      | awk -v d="$wsl_distro" '$0 ~ ("[* ] *" d " ") {print $(NF-1)}'
  }
  state="$(wsl_state)"
  if [ "$state" != "Running" ]; then
    echo "Distro '$wsl_distro' is '${state:-unknown}' -- starting it before continuing..."
    wsl.exe -d "$wsl_distro" -u root -- true
    sleep 2
    state="$(wsl_state)"
    if [ "$state" != "Running" ]; then
      echo "Couldn't confirm that '$wsl_distro' is Running (wsl -l -v). Start it by hand" >&2
      echo "(wsl -d $wsl_distro) and run preflight again before 'docker compose up' --" >&2
      echo "otherwise the services with /config there will mount an empty folder." >&2
      exit 1
    fi
  fi
  echo "OK -- '$wsl_distro' is Running."
else
  echo "OK -- HOST_CONFIG_ROOT_WIN doesn't use a WSL distro (or wsl.exe isn't available), nothing to check."
fi

echo
echo "== 1. Docker Compose version (needs >= 2.20 for 'include:') =="
if ! docker compose version >/dev/null 2>&1; then
  echo "docker compose not found. Install Docker Desktop or the compose plugin." >&2
  exit 1
fi
docker compose version
if ! docker info >/dev/null 2>&1; then
  case "$(uname -s)" in
    Darwin) hint="Open Docker Desktop (Applications > Docker) and wait until it says it's running." ;;
    Linux)  hint="Start it with: sudo systemctl start docker (and check you're in the 'docker' group: id -nG)." ;;
    *)      hint="Start Docker Desktop." ;;
  esac
  echo "The Docker engine isn't answering. $hint" >&2
  exit 1
fi

echo
echo "== 2. .env =="
./scripts/validate-env.sh

echo
echo "== 3. Rendering the compose config =="
if ! docker compose config > /tmp/videoteca-preflight-config.yaml 2>/tmp/videoteca-preflight-config.err; then
  echo "docker compose config failed:" >&2
  cat /tmp/videoteca-preflight-config.err >&2
  exit 1
fi
echo "OK -- $(grep -c 'container_name:' /tmp/videoteca-preflight-config.yaml) services rendered"

echo
echo "== 4. Looking for paths from another machine =="
# A /Users/<name>/ or /home/<name>/ path for someone other than you usually means a .env
# copied from another machine.
me="$(id -un 2>/dev/null || echo "")"
foreign="$(grep -oE '/(Users|home)/[A-Za-z0-9._-]+/' /tmp/videoteca-preflight-config.yaml 2>/dev/null \
  | sort -u | grep -vE "^/(Users|home)/${me}/\$" || true)"
if [ -n "$foreign" ]; then
  echo "WARNING: found paths in another user's home folder:" >&2
  echo "$foreign" | sed 's/^/  /' >&2
  echo "Make sure HOST_DATA_ROOT and HOST_CONFIG_ROOT point where you want on this machine." >&2
else
  echo "OK"
fi

rm -f /tmp/videoteca-preflight-config.yaml /tmp/videoteca-preflight-config.err

echo
echo "== 5. Images without a pinned version =="
# compose/*.yaml pins every image by digest (image:tag@sha256:...) because several services
# (calibre-web, audiobookshelf, jellyfin) have files from patches/ bind-mounted over paths
# inside their code -- a loose :latest/:main can pull a version whose internal layout no
# longer matches the patch, silently.
unpinned="$(grep -nE "image:[[:space:]]*[^[:space:]]+:(latest|main)\"?[[:space:]]*$" compose/*.yaml || true)"
if [ -n "$unpinned" ]; then
  echo "WARNING: image(s) not pinned by digest -- add @sha256:... (docker image inspect" >&2
  echo "<image> --format='{{index .RepoDigests 0}}' against the one you already run):" >&2
  echo "$unpinned" >&2
else
  echo "OK -- every image is pinned by digest."
fi

echo
echo "All set. You can run: docker compose up -d"
