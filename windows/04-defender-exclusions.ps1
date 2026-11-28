# Excludes the Docker/WSL2 folders and your library from Windows Defender's real-time scan --
# otherwise bind-mount I/O (Jellyfin and Calibre scans) crawls.
# Run as Administrator. Safe to run again. Reads HOST_DATA_ROOT_WIN/HOST_CONFIG_ROOT_WIN from
# .env (no hardcoded paths).

$repoRoot = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $repoRoot ".env"

function Get-EnvValue {
    param([string]$Name)
    if (Test-Path $envFile) {
        $line = Get-Content $envFile | Where-Object { $_ -match "^$Name=" } | Select-Object -First 1
        if ($line) { return ($line -replace "^$Name=", "").Trim() }
    }
    return ""
}

$dataRootWin = Get-EnvValue "HOST_DATA_ROOT_WIN"
$configRootWin = Get-EnvValue "HOST_CONFIG_ROOT_WIN"

$paths = @(
    "$env:LOCALAPPDATA\Docker",
    "$env:ProgramData\DockerDesktop",
    "\\wsl.localhost",
    "$env:USERPROFILE\AppData\Local\Packages\CanonicalGroupLimited.Ubuntu*"
)

if ($dataRootWin) {
    $paths += $dataRootWin
} else {
    Write-Host "WARNING: HOST_DATA_ROOT_WIN is empty or missing in $envFile -- couldn't exclude" -ForegroundColor Yellow
    Write-Host "the data disk automatically. Set it in .env and run this again." -ForegroundColor Yellow
}

if ($configRootWin -and $configRootWin -ne $dataRootWin) {
    $paths += $configRootWin
}

foreach ($p in $paths) {
    Add-MpPreference -ExclusionPath $p
    Write-Host "Excluded: $p"
}

Add-MpPreference -ExclusionProcess "com.docker.backend.exe"
Add-MpPreference -ExclusionProcess "wslhost.exe"

Write-Host "Defender exclusions applied."
