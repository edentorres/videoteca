# Enables WSL2 and installs Ubuntu as the default distro.
# Requires a reboot when it finishes. The reboot is not triggered automatically, so you can
# finish whatever else you have open first.

wsl --install -d Ubuntu --no-launch

Write-Host "WSL2 + Ubuntu installed. Reboot the PC before running 02."
Write-Host "Reboot with: Restart-Computer -Force"
