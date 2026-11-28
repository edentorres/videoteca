# Installs Docker Desktop silently via winget, using the WSL2 backend (not Hyper-V, which
# Windows 11 Home doesn't have anyway).
# Run AFTER the reboot that follows 01-enable-wsl2.ps1.

$ErrorActionPreference = "Stop"

winget install -e --id Docker.DockerDesktop --accept-package-agreements --accept-source-agreements --silent

Write-Host "Docker Desktop installed. Open it once by hand: it shows its terms and a sign-in"
Write-Host "screen that can't be automated (you can continue without an account). Then check"
Write-Host "that 'docker version' works from inside WSL2."
