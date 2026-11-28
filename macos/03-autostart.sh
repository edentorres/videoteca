#!/usr/bin/env bash
# Starts videoteca when you log in, with a LaunchAgent ("com.videoteca.autostart") that runs
# macos/start-stack.sh: Docker Desktop -> wait for your library disk -> preflight -> compose up.
# Waiting for the disk matters if your library is on an external drive: otherwise the apps
# could start before macOS has mounted it.
# Safe to run again. Uninstall:
#   launchctl bootout gui/$(id -u)/com.videoteca.autostart
#   rm ~/Library/LaunchAgents/com.videoteca.autostart.plist
set -euo pipefail

if [ "$(uname -s)" != "Darwin" ]; then echo "This script is for macOS." >&2; exit 1; fi
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
label="com.videoteca.autostart"
plist="$HOME/Library/LaunchAgents/$label.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$HERE/logs"

cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key>
  <array><string>/bin/bash</string><string>$HERE/macos/start-stack.sh</string></array>
  <key>RunAtLoad</key><true/>
  <key>WorkingDirectory</key><string>$HERE</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/usr/local/bin:/opt/homebrew/bin:$HOME/.docker/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>StandardOutPath</key><string>$HERE/logs/autostart.out</string>
  <key>StandardErrorPath</key><string>$HERE/logs/autostart.out</string>
</dict>
</plist>
PLIST
plutil -lint "$plist" >/dev/null

launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$plist"
echo "LaunchAgent '$label' installed: videoteca starts every time you log in."
echo "Log: logs/autostart.log"
echo
echo "Two things macOS may ask you once:"
echo "  - 'bash would like to access files on a removable volume' (if your library is on an"
echo "    external disk): click Allow."
echo "  - 'Do you want the application Docker to accept incoming network connections?': click"
echo "    Allow, so your TV and phone can reach the apps."
echo "To start without anyone logging in after a power cut, turn on automatic login in"
echo "System Settings > Users & Groups (not available with FileVault on)."
