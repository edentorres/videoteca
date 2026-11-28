# Sets the PC to never sleep or hibernate -- it's a 24/7 server.
# Also turns off Fast Startup, which can leave NTFS data disks flagged "dirty" and cause
# reconnection problems after a restart.
# Run as Administrator.

powercfg /change standby-timeout-ac 0
powercfg /change standby-timeout-dc 0
powercfg /change hibernate-timeout-ac 0
powercfg /change hibernate-timeout-dc 0
powercfg /change monitor-timeout-ac 0
powercfg /h off

# Fast Startup (hiberboot)
Set-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power" `
    -Name "HiberbootEnabled" -Value 0

# High performance power plan, to avoid any throttling.
powercfg /setactive SCHEME_MIN

Write-Host "Sleep/hibernate off, Fast Startup off, High performance plan active."
Write-Host "Recommended: in your router, give this PC a fixed IP (DHCP reservation), so your TV"
Write-Host "and phone always find it at the same address."
