# Run by the uninstaller. Stops videoteca and removes what the installer added outside its
# own folder (shortcuts, autostart, firewall rule).
# KEEPS: your library folder and the app settings (Docker volume "videoteca-appdata"), so a
# reinstall picks up where you left off. To delete those too, see installer/README.md.
param([string]$ShortcutRoot = "")   # tests only: where the test install put its shortcuts
$ErrorActionPreference = "Continue"
$App = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
. (Join-Path $PSScriptRoot "find-docker.ps1")
$Docker = Find-DockerExe
if ($Docker -and (Test-Path (Join-Path $App ".env"))) {
  Push-Location $App
  & $Docker compose down *> $null    # never -v: that would delete the settings volume
  Pop-Location
}
function Folder([string]$n) { if ($ShortcutRoot) { return (Join-Path $ShortcutRoot $n) }; return [Environment]::GetFolderPath($n) }
$desk = Folder "Desktop"
Get-ChildItem $desk -Filter "videoteca*" -ErrorAction SilentlyContinue | Where-Object { $_.Extension -in ".lnk", ".url" } | Remove-Item -Force
Remove-Item (Join-Path (Folder "Programs") "videoteca") -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path (Folder "Startup") "videoteca.lnk") -Force -ErrorAction SilentlyContinue
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce" -Name "videoteca-install" -ErrorAction SilentlyContinue
if (Get-NetFirewallRule -DisplayName "videoteca (home network)" -ErrorAction SilentlyContinue) {
  try {
    Start-Process powershell.exe -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList @(
      "-NoProfile", "-Command", "Get-NetFirewallRule -DisplayName 'videoteca (home network)' | Remove-NetFirewallRule")
  } catch { }  # declined: the rule stays, harmless (only opens ports nothing listens on)
}
