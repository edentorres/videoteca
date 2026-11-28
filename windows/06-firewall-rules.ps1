# Opens videoteca's ports in the Windows firewall for your home network (TV, phone).
# Run as Administrator. Safe to run again. Reads the ports from .env (with defaults).

$repoRoot = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $repoRoot ".env"

function Get-EnvPort {
    param([string]$Name, [int]$Default)
    if (Test-Path $envFile) {
        $line = Get-Content $envFile | Where-Object { $_ -match "^$Name=" } | Select-Object -First 1
        if ($line) {
            $value = ($line -replace "^$Name=", "").Trim()
            if ($value -match '^\d+$') { return [int]$value }
        }
    }
    return $Default
}

if (-not (Test-Path $envFile)) {
    Write-Host "WARNING: $envFile not found -- using the .env.example defaults." -ForegroundColor Yellow
}

$tcpPorts = @(
    (Get-EnvPort "JELLYFIN_PORT" 8096),
    (Get-EnvPort "CALIBRE_WEB_PORT" 8083),
    (Get-EnvPort "AUDIOBOOKSHELF_PORT" 13378)
)

# Private profile and local subnet only: on public Wi-Fi (Public profile) nothing is exposed.
foreach ($port in ($tcpPorts | Select-Object -Unique)) {
    $name = "videoteca-tcp-$port"
    if (Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue) {
        Set-NetFirewallRule -DisplayName $name -Profile Private -RemoteAddress LocalSubnet
        Write-Host "Rule updated (Private/LocalSubnet): TCP $port"
    } else {
        New-NetFirewallRule -DisplayName $name -Direction Inbound -Protocol TCP -LocalPort $port `
            -Action Allow -Profile Private -RemoteAddress LocalSubnet | Out-Null
        Write-Host "Rule created (Private/LocalSubnet): TCP $port"
    }
}

Write-Host ""
Write-Host "Note: Docker Desktop creates its own 'com.docker.backend.exe' rules (Public profile) that"
Write-Host "bypass the rules above on public networks. Review them with:"
Write-Host "  Get-NetFirewallRule -DisplayName com.docker.backend.exe | Format-Table Profile,Enabled"
Write-Host "and disable them if this machine ever leaves home."
