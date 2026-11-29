# Starts videoteca after sign-in (Startup folder shortcut made by the installer), or from
# "Start videoteca" in the Start menu. No window unless something goes wrong.
#   1. Docker Desktop open and its engine answering
#   2. the library folder present (an external disk can show up late)
#   3. HOST_LAN_IP refreshed (the router may have given this PC a new address)
#   4. setup-init, then docker compose up -d, with retries
# Log: <app>\logs\start.log
$ErrorActionPreference = "Continue"
$App = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $App
New-Item -ItemType Directory -Force (Join-Path $App "logs") | Out-Null
$Log = Join-Path $App "logs\start.log"
. (Join-Path $PSScriptRoot "find-docker.ps1")
$Docker = Find-DockerExe
$DockerDesktop = Find-DockerDesktop $Docker
function Log([string]$m) { Add-Content -Path $Log -Value ("{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $m) -Encoding UTF8 }
function Say([string]$m) {
  Log "ERROR: $m"
  Add-Type -AssemblyName System.Windows.Forms
  [System.Windows.Forms.MessageBox]::Show($m, "videoteca", "OK", "Warning") | Out-Null
  exit 1
}
function Engine-Up { & $Docker info --format "{{.ServerVersion}}" *> $null; return ($LASTEXITCODE -eq 0) }
function Env-Value([string]$k) {
  $m = Select-String -Path (Join-Path $App ".env") -Pattern ("^" + [regex]::Escape($k) + "=(.*)$") | Select-Object -First 1
  if ($m) { return $m.Matches[0].Groups[1].Value } return ""
}

Log "==== start ===="
if (-not (Engine-Up)) {
  if (-not (Get-Process "Docker Desktop" -ErrorAction SilentlyContinue)) { Start-Process $DockerDesktop }
  $end = (Get-Date).AddMinutes(10)
  while (-not (Engine-Up)) {
    if ((Get-Date) -gt $end) { Say "Docker didn't start. Open Docker Desktop from the Start menu, then 'Start videoteca'." }
    Start-Sleep 5
  }
}
Log "docker engine up"

$data = Env-Value "HOST_DATA_ROOT"
$end = (Get-Date).AddMinutes(10)
while ($data -and -not (Test-Path $data)) {
  if ((Get-Date) -gt $end) { Say "The videoteca folder ($data) isn't there. If it's on an external disk, connect it and use 'Start videoteca'." }
  Start-Sleep 5
}

$ip = (Get-NetIPConfiguration -ErrorAction SilentlyContinue | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq "Up" } | Select-Object -First 1).IPv4Address.IPAddress | Select-Object -First 1
if ($ip -and $ip -ne (Env-Value "HOST_LAN_IP")) {
  $text = [IO.File]::ReadAllText((Join-Path $App ".env"))
  $text = [regex]::Replace($text, "(?m)^HOST_LAN_IP=.*$", "HOST_LAN_IP=$ip")
  [IO.File]::WriteAllText((Join-Path $App ".env"), $text, (New-Object Text.UTF8Encoding($false)))
  Log "HOST_LAN_IP -> $ip"
}

& $Docker compose --profile init run --rm setup-init 2>&1 | ForEach-Object { "$_" } | Add-Content -Path $Log -Encoding UTF8
for ($i = 1; $i -le 4; $i++) {
  Log "docker compose up -d (attempt $i)"
  & $Docker compose up -d 2>&1 | ForEach-Object { "$_" } | Add-Content -Path $Log -Encoding UTF8
  if ($LASTEXITCODE -eq 0) { Log "ok"; exit 0 }
  Start-Sleep 30
}
Say "videoteca couldn't start. Details: $Log"
