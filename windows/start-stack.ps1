# Starts videoteca when you sign in to Windows, in the order that doesn't break anything:
#   1. the WSL distro behind HOST_CONFIG_ROOT_WIN is Running (if Docker creates the containers
#      first, the /config mounts on \\wsl.localhost\... come up empty -- docs/TROUBLESHOOTING.md)
#   2. Docker Desktop + engine answering
#   3. scripts/preflight.sh (inside WSL)
#   4. docker compose up -d, with retries
#   5. if the ports can't be reached from Windows, restart Docker Desktop
# Triggered by the scheduled task that 07-autostart.ps1 registers. Can also be run by hand:
#   powershell -ExecutionPolicy Bypass -File windows\start-stack.ps1
# Log: logs\autostart.log at the repo root (ignored by git).

$ErrorActionPreference = 'Continue'
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$LogDir = Join-Path $RepoRoot 'logs'
New-Item -ItemType Directory -Force $LogDir | Out-Null
$LogFile = Join-Path $LogDir 'autostart.log'
if ((Test-Path $LogFile) -and (Get-Item $LogFile).Length -gt 1MB) {
    Move-Item -Force $LogFile "$LogFile.1"
}

function Log([string]$msg) {
    $line = "{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg
    Add-Content -Path $LogFile -Value $line -Encoding utf8
    Write-Host $line
}

function Get-EnvValue([string]$name) {
    $m = Select-String -Path (Join-Path $RepoRoot '.env') -Pattern "^\s*$name\s*=(.*)$" | Select-Object -First 1
    if ($m) { return $m.Matches[0].Groups[1].Value.Trim().Trim('"').Trim("'") }
    return $null
}

function Wait-Until([scriptblock]$cond, [int]$timeoutSec, [int]$stepSec = 5) {
    $t = 0
    while ($t -lt $timeoutSec) {
        if (& $cond) { return $true }
        Start-Sleep $stepSec
        $t += $stepSec
    }
    return (& $cond)
}

# Runs wsl.exe with a timeout. Seen in practice: if WSL gets stuck (e.g. a `wsl --shutdown`
# while Docker Desktop is starting), any `wsl -d ... -- cmd` hangs forever and the task sat
# "Running" without progressing or logging anything.
function Invoke-Wsl([string]$argLine, [int]$timeoutSec = 60) {
    $tmp = [IO.Path]::GetTempFileName()
    $p = Start-Process wsl.exe -ArgumentList $argLine -NoNewWindow -PassThru `
        -RedirectStandardOutput $tmp -RedirectStandardError "$tmp.err"
    $null = $p.Handle   # without this, on PS 5.1 $p.ExitCode is empty after exit
    if (-not $p.WaitForExit($timeoutSec * 1000)) {
        try { $p.Kill() } catch {}
        Remove-Item $tmp, "$tmp.err" -ErrorAction SilentlyContinue
        return @{ Code = -1; Out = @("TIMEOUT after ${timeoutSec}s: wsl $argLine") }
    }
    $out = @(Get-Content $tmp) + @(Get-Content "$tmp.err")
    Remove-Item $tmp, "$tmp.err" -ErrorAction SilentlyContinue
    return @{ Code = $p.ExitCode; Out = $out }
}

function Docker-Ok { docker info *> $null; return ($LASTEXITCODE -eq 0) }

function Health([string]$name) {
    $h = docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' $name 2>$null
    if ($LASTEXITCODE -ne 0) { return 'missing' }
    return "$h".Trim()
}

Log "==== start-stack: begin ===="

# ---- 1. WSL distro -------------------------------------------------------------------------
$Distro = 'Ubuntu'
$cfgWin = Get-EnvValue 'HOST_CONFIG_ROOT_WIN'
if ($cfgWin -and $cfgWin -match '^\\\\wsl(\.localhost|\$)\\([^\\]+)\\') { $Distro = $Matches[2] }
Log "WSL distro: $Distro"
$ok = Wait-Until { (Invoke-Wsl "-d $Distro -- true" 30).Code -eq 0 } 120 5
# wsl --shutdown only if Docker Desktop is NOT open: shutting the VM down underneath Docker
# Desktop breaks its port forwarding (containers healthy, but every published port drops the
# connection from Windows/LAN) until a `docker desktop restart`. Seen in practice.
if (-not $ok -and -not (Get-Process 'Docker Desktop' -ErrorAction SilentlyContinue)) {
    Log "WARNING: distro $Distro not answering after 120s -- wsl --shutdown and one retry"
    Invoke-Wsl "--shutdown" 60 | Out-Null
    Start-Sleep 10
    $ok = Wait-Until { (Invoke-Wsl "-d $Distro -- true" 30).Code -eq 0 } 120 5
}
if (-not $ok) { Log "ERROR: distro $Distro did not start -- aborting"; exit 1 }
# Wait until the config UNC path really resolves (not an empty folder) before touching Docker.
# Checked as root from inside the distro: the Windows user can't read e.g. /root/... through
# the UNC path (Docker Desktop can), so Get-ChildItem would falsely report "empty".
if ($cfgWin -and $cfgWin -match '^\\\\wsl(\.localhost|\$)\\[^\\]+(\\.*)$') {
    $cfgLinux = $Matches[2] -replace '\\', '/'
    $ok = Wait-Until { $r = Invoke-Wsl "-d $Distro -u root -- ls -A $cfgLinux" 30; ($r.Code -eq 0) -and ($r.Out.Count -gt 0) } 60 3
    if (-not $ok) { Log "ERROR: $cfgWin shows no content -- aborting so nothing starts with a blank /config"; exit 1 }
}
Log "OK: $Distro Running and config root visible"

# ---- 2. Docker Desktop ---------------------------------------------------------------------
if (-not (Docker-Ok)) {
    $dd = @(
        "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe",
        "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $dd) { Log "ERROR: Docker Desktop.exe not found -- aborting"; exit 1 }
    Log "starting Docker Desktop: $dd"
    Start-Process $dd
    if (-not (Wait-Until { Docker-Ok } 300 5)) { Log "ERROR: Docker engine did not answer within 300s -- aborting"; exit 1 }
}
Log "OK: Docker engine answering"

# ---- 3. Preflight --------------------------------------------------------------------------
$wslRepo = ((Invoke-Wsl "-d $Distro -- wslpath -a $($RepoRoot -replace '\\', '/')" 30).Out | Select-Object -First 1)
$pf = Invoke-Wsl "-d $Distro --cd $wslRepo -- bash ./scripts/preflight.sh" 300
$pfCode = $pf.Code
$pf.Out | ForEach-Object { Log "  preflight| $_" }
if ($pfCode -ne 0) { Log "ERROR: preflight failed (exit $pfCode) -- aborting"; exit 1 }

# ---- 4. compose up with retries ------------------------------------------------------------
# A service that is slow to become healthy can leave its dependents with "dependency failed
# to start" the first time; a second up starts them.
for ($attempt = 1; $attempt -le 4; $attempt++) {
    Log "docker compose up -d (attempt $attempt)"
    $out = docker compose up -d 2>&1
    $code = $LASTEXITCODE
    $out | Select-Object -Last 5 | ForEach-Object { Log "  compose| $_" }
    if ($code -eq 0) { break }
    Start-Sleep 30
}
if ($code -ne 0) { Log "WARNING: compose up still failing after $($attempt - 1) attempts -- check logs\autostart.log" }

# ---- 5. Docker Desktop port forwarding -----------------------------------------------------
# Healthy containers don't guarantee the ports are reachable from Windows. Any HTTP answer
# from Jellyfin (even a 503 while it starts) proves forwarding works; "connection
# closed/refused" with the container running = broken forwarding -> docker desktop restart.
$jfPort = Get-EnvValue 'JELLYFIN_PORT'; if (-not $jfPort) { $jfPort = '8096' }
function Port-Ok {
    try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 8 "http://127.0.0.1:$jfPort/health" | Out-Null; return $true }
    catch { return [bool]$_.Exception.Response }
}
if (-not (Wait-Until { Port-Ok } 300 10)) {
    $old = (Get-Process 'Docker Desktop' -ErrorAction SilentlyContinue | Sort-Object StartTime | Select-Object -First 1).StartTime
    Log "WARNING: Jellyfin not answering on 127.0.0.1:$jfPort (port forwarding broken?) -- docker desktop restart"
    docker desktop restart *> $null
    # The restart is asynchronous: the old engine keeps answering for a while. Wait for a new
    # Docker Desktop process and for the engine to answer.
    Wait-Until { $n = Get-Process 'Docker Desktop' -ErrorAction SilentlyContinue | Where-Object { $_.StartTime -gt $old }; $n -and (Docker-Ok) } 300 5 | Out-Null
    $out = docker compose up -d 2>&1
    $out | Select-Object -Last 3 | ForEach-Object { Log "  compose| $_" }
    if (Wait-Until { Port-Ok } 300 10) { Log "OK: port forwarding recovered" }
    else { Log "ERROR: Jellyfin still not answering on 127.0.0.1:$jfPort after restarting Docker Desktop" }
} else { Log "OK: Jellyfin answering on 127.0.0.1:$jfPort" }

# ---- Summary -------------------------------------------------------------------------------
Start-Sleep 30
$bad = @()
foreach ($line in (docker compose ps -a --format '{{.Name}}|{{.State}}|{{.Health}}' 2>$null)) {
    $n, $st, $h = $line.Split('|')
    if ($st -ne 'running' -or ($h -and $h -ne 'healthy')) { $bad += "$n ($st $h)".Trim() }
}
if ($bad.Count -eq 0) { Log "OK: everything running/healthy" }
else { Log ("pending (may still be starting): " + ($bad -join ', ')) }
Log "==== start-stack: end ===="
