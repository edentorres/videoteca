# Registers the "videoteca autostart" scheduled task: when the current user signs in, it runs
# windows\start-stack.ps1 (WSL -> Docker Desktop -> preflight -> compose up).
# Removes Docker Desktop from Windows startup (Run key) so it can't start containers before
# the WSL distro is Running -- start-stack.ps1 opens it in the right order.
# Docker Desktop needs a signed-in user session: to start without touching anything when the
# PC powers on, enable automatic sign-in in Windows (netplwiz / Sysinternals Autologon).
# Safe to run again: it replaces the task. To uninstall:
#   Unregister-ScheduledTask -TaskName 'videoteca autostart' -Confirm:$false

$TaskName = 'videoteca autostart'
$Script = Join-Path $PSScriptRoot 'start-stack.ps1'
$User = "$env:USERDOMAIN\$env:USERNAME"

$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Script`"" `
    -WorkingDirectory (Split-Path -Parent $PSScriptRoot)
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $User
$trigger.Delay = 'PT30S'   # let the network and desktop finish starting
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Force | Out-Null
Write-Host "Task '$TaskName' registered (runs when $User signs in)."

$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
if (Get-ItemProperty -Path $run -Name 'Docker Desktop' -ErrorAction SilentlyContinue) {
    Remove-ItemProperty -Path $run -Name 'Docker Desktop'
    Write-Host "Docker Desktop removed from Windows startup (start-stack.ps1 opens it in order)."
}
Write-Host "Try it now without rebooting: Start-ScheduledTask -TaskName '$TaskName' ; log in logs\autostart.log"
