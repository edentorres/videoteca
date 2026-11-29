# The only part of the videoteca installer that runs as Administrator (one UAC prompt).
# Started by install.ps1; writes what happened to -ResultFile as JSON:
#   { "RebootNeeded": bool, "Errors": [..], "Log": [..] }
param(
  [Parameter(Mandatory = $true)][string]$ResultFile,
  [string]$User = "",
  [switch]$InstallWsl,
  [string]$DockerInstaller = "",
  [string]$LanPorts = "",
  [switch]$Awake
)
$ErrorActionPreference = "Stop"
$out = [ordered]@{ RebootNeeded = $false; Errors = @(); Log = @() }
function Note([string]$m) { $script:out.Log += $m }
function Save { $script:out | ConvertTo-Json | Set-Content -Path $ResultFile -Encoding UTF8 }

try {
  if ($InstallWsl) {
    # Turns on the Windows features WSL2 needs and installs WSL itself. No Linux distro:
    # Docker Desktop brings its own.
    $o = & wsl.exe --install --no-distribution 2>&1 | Out-String
    $o = $o -replace "`0", ""
    Note "wsl --install: exit $LASTEXITCODE $($o.Trim())"
    if ($LASTEXITCODE -ne 0) { $out.Errors += "WSL install failed (exit $LASTEXITCODE)" }
    $out.RebootNeeded = $true   # the features only turn on after a restart
  }

  if ($DockerInstaller) {
    # --accept-license: the person accepted Docker's terms on the installer's Docker page.
    $p = Start-Process -FilePath $DockerInstaller -ArgumentList @("install", "--quiet", "--accept-license", "--backend=wsl-2") -Wait -PassThru
    Note "Docker Desktop installer: exit $($p.ExitCode)"
    if ($p.ExitCode -eq 3010) { $out.RebootNeeded = $true }
    elseif ($p.ExitCode -ne 0) { $out.Errors += "Docker Desktop installer exit $($p.ExitCode)" }
  }

  if ($User -and (Get-LocalGroup -Name "docker-users" -ErrorAction SilentlyContinue)) {
    $members = Get-LocalGroupMember -Group "docker-users" -ErrorAction SilentlyContinue | ForEach-Object { $_.Name }
    if ($members -notcontains $User) {
      try { Add-LocalGroupMember -Group "docker-users" -Member $User; Note "added $User to docker-users" }
      catch { Note "docker-users: $_" }
    }
  }

  if ($LanPorts) {
    $ports = $LanPorts.Split(",") | ForEach-Object { [int]$_ }
    Get-NetFirewallRule -DisplayName "videoteca (home network)" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName "videoteca (home network)" -Direction Inbound -Action Allow -Protocol TCP `
      -LocalPort $ports -Profile Private -RemoteAddress LocalSubnet | Out-Null
    Note "firewall: TCP $($ports -join ',') open to the local network (Private profile only)"
    # Windows often marks a new Wi-Fi as Public, which would block the TV and phone.
    # The person ticked "let my TV and phone use videoteca", i.e. this is their home network.
    foreach ($prof in (Get-NetConnectionProfile -ErrorAction SilentlyContinue)) {
      if ($prof.NetworkCategory -eq "Public" -and $prof.IPv4Connectivity -ne "Disconnected") {
        Set-NetConnectionProfile -InterfaceIndex $prof.InterfaceIndex -NetworkCategory Private
        Note "network '$($prof.Name)' set to Private (home network)"
      }
    }
  }

  if ($Awake) {
    # Plugged in: never sleep or hibernate. On battery, Windows keeps its own settings.
    & powercfg.exe /change standby-timeout-ac 0
    & powercfg.exe /change hibernate-timeout-ac 0
    Note "power: no sleep while plugged in"
  }
} catch {
  $out.Errors += "$_"
}
Save
