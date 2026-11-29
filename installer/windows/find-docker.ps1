# Docker Desktop installs per machine (Program Files) or, in newer versions, per user
# (%LOCALAPPDATA%\Programs\DockerDesktop). Returns docker.exe, or "" if not installed.
function Find-DockerExe {
  $c = @((Join-Path $env:ProgramFiles "Docker\Docker\resources\bin\docker.exe"),
         (Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\resources\bin\docker.exe"))
  $cmd = Get-Command docker.exe -ErrorAction SilentlyContinue
  if ($cmd) { $c = @($cmd.Source) + $c }
  foreach ($p in $c) { if ($p -and (Test-Path $p)) { return $p } }
  return ""
}
function Find-DockerDesktop([string]$dockerExe) {
  if ($dockerExe) {
    $d = Join-Path (Split-Path (Split-Path (Split-Path $dockerExe))) "Docker Desktop.exe"
    if (Test-Path $d) { return $d }
  }
  return (Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe")
}
