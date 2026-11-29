# Installers

Double-click installers for Windows and Mac, for people who have never opened a terminal.
They install Docker Desktop if it's missing, start videoteca with the "installer mode"
compose override, and open a browser wizard (`setup/`) where the person picks a name and
password. The wizard configures Jellyfin, Calibre-Web and Audiobookshelf through their own
APIs.

User-facing help: `site/help.html` (published at /videoteca/help.html).

## What gets installed where

| | Windows | Mac |
|---|---|---|
| App files + `.env` | `%LOCALAPPDATA%\Programs\videoteca` | `~/Library/Application Support/videoteca` |
| Library (movies, shows, books) | `%USERPROFILE%\Videoteca` (choosable) | `~/Videoteca` (choosable) |
| App settings (accounts, history) | Docker volume `videoteca-appdata` | same |
| Autostart (optional) | Startup folder shortcut → `start-videoteca.ps1` | LaunchAgent `org.videoteca.start` → `start-videoteca.sh` |
| Logs | `logs\install.log`, `logs\start.log` in the app folder | same, under `logs/` |

App settings live in a Docker named volume, not a folder on the host, because SQLite
databases on Windows/Mac bind mounts are slow and can corrupt, and to avoid the
mount-before-the-distro-is-ready race described in CLAUDE.md rule 11.
`compose.installer.yaml` swaps each `/config` bind mount for a `volume.subpath` of that
volume and adds the `setup` (wizard) and `setup-init` services. `.env` selects it with
`COMPOSE_FILE`.

## How the Windows installer works

`videoteca.iss` (Inno Setup 6) installs per user, without admin rights, and runs
`install.ps1`, which shows a small progress window:

1. Checks the PC: Windows 10 22H2+, virtualization on, 15 GB free, warns under 8 GB RAM.
2. Picks free ports (8096, else 18096, else 28096…) and keeps them on reinstall.
3. If needed, one elevated step (`admin-steps.ps1`, a single UAC prompt): WSL, Docker
   Desktop (downloaded from docker.com, Authenticode signature must be valid and from
   Docker Inc), `docker-users` group, a firewall rule limited to the local subnet on
   Private networks (only if TV/phone access was chosen), and "don't sleep on AC"
   (optional). If Windows needs a restart or sign-out, it resumes from `RunOnce`.
4. Starts Docker Desktop, writes `.env`, pulls the images (~2.2 GB measured), starts the
   stack, creates the shortcuts, opens the wizard, waits for it, restarts once so
   media-ops gets the Jellyfin API key.

Uninstall (Settings › Apps) runs `uninstall.ps1`: `docker compose down` (never `-v`),
removes shortcuts/autostart and the firewall rule.

## How the Mac installer works

`Install videoteca.app` is an AppleScript applet (`installer.applescript`) with the repo
files in `Contents/Resources/payload`. It shows the dialogs and a progress bar and calls
`install.sh <step>` for each step. Docker Desktop is downloaded for the Mac's architecture,
its code signature must be "Developer ID Application: Docker Inc" and pass Gatekeeper, then
it's installed with Docker's own `install --accept-license --user=<you>` (one password
prompt). Uninstall: `installer/macos/uninstall.sh`.

## Building

`.github/workflows/installers.yml` builds both on every push that touches these files and
keeps them as workflow artifacts. Pushing a tag `vX.Y.Z` also creates a GitHub Release
with `videoteca-setup-windows.exe` and `videoteca-mac.dmg` attached.

Locally on Windows: run `python installer/make_icon.py` if the icon changed, copy the
paths listed in `installer/payload.txt` into `installer/windows/payload/`, then
`ISCC.exe installer\windows\videoteca.iss`.

## Testing without touching a real setup

`install.ps1` has test-only switches: `-NoUi`, `-ExtraComposeFile` (an override that
renames the project, network, volume and containers), `-ShortcutRoot` (shortcuts go to a
scratch folder instead of the real Desktop/Start menu/Startup), and
`VIDEOTECA_TEST_NO_WAIT=1` (don't wait for the wizard). With `-NoUi` it refuses to do
anything that would need admin rights. `uninstall.ps1` also takes `-ShortcutRoot`.
The Mac steps can be exercised the same way: `install.sh prepare|shortcuts` with `HOME`,
`VIDEOTECA_DESKTOP` and `VIDEOTECA_LAUNCHAGENTS` pointed at scratch folders (see the
workflow's smoke test).

## Not signed (yet)

Both installers are unsigned, so people see a warning the first time:
Windows SmartScreen ("More info › Run anyway") and macOS Gatekeeper ("Open Anyway" in
Privacy & Security). `help.html` walks through both. Removing the warnings costs money:

- **Mac:** Apple Developer Program, US$99/year, then sign with a Developer ID and notarize.
- **Windows:** a code-signing certificate (or Azure Trusted Signing). SmartScreen
  reputation builds over time even with a standard certificate.

## Removing everything

Uninstall, then `docker volume rm videoteca-appdata` (accounts, watch history, settings:
not recoverable). The library folder is never touched; delete it yourself if wanted.
