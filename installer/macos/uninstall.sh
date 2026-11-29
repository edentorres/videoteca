#!/bin/bash
# Removes videoteca from this Mac: stops it, removes the autostart, the desktop shortcuts
# and the app files.
# KEEPS: your library folder and the app settings (Docker volume "videoteca-appdata"), so a
# reinstall picks up where you left off. To delete those too, see installer/README.md.
set -u
APP="$HOME/Library/Application Support/videoteca"
for d in /usr/local/bin/docker /opt/homebrew/bin/docker "$HOME/.docker/bin/docker" /Applications/Docker.app/Contents/Resources/bin/docker; do
  [ -x "$d" ] && { D="$d"; break; }
done
if [ -n "${D:-}" ] && [ -f "$APP/.env" ]; then
  (cd "$APP" && "$D" compose down)   # never -v: that would delete the settings volume
fi
launchctl bootout "gui/$(id -u)/org.videoteca.start" 2>/dev/null
rm -f "$HOME/Library/LaunchAgents/org.videoteca.start.plist"
rm -f "$HOME/Desktop/videoteca.webloc"
find "$HOME/Desktop" -maxdepth 1 -type l -name 'videoteca - *' -delete
# App files go; .env stays (ports + the Jellyfin key), so a reinstall reconnects to the settings.
for item in compose.yaml compose.installer.yaml compose patches scripts setup .env.example LICENSE README.md installer appdata; do rm -rf "${APP:?}/$item"; done
echo "videoteca removed. Your library folder and settings were kept."
