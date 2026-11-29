# videoteca installer for Windows: the part that runs after the setup .exe copied the files.
# Runs as the signed-in user (no admin). The few things that need admin (WSL, Docker Desktop,
# firewall, power) go through admin-steps.ps1 in ONE elevation prompt.
#
#   install.ps1 -DataRoot "C:\Users\me\Videoteca" -Tasks "autostart,lan"
#   install.ps1 -Resume          (after a restart or sign-out; reads installer-state.json)
#
# Steps: check the PC -> (admin) WSL + Docker Desktop -> restart if Windows asks -> start
# Docker -> write .env -> pull images -> start -> open the setup page -> wait for it ->
# restart media-ops with the new Jellyfin key -> done.
# Log: <app>\logs\install.log. Kept ASCII-only: Windows PowerShell 5.1 misreads UTF-8 .ps1
# files without a BOM; translated text lives in strings.json.
param(
  [string]$DataRoot = "",
  [string]$Tasks = "autostart,lan",
  [switch]$Resume,
  [string]$ExtraComposeFile = "",  # tests only: an extra compose file added to COMPOSE_FILE
  [switch]$NoUi,                   # tests only: no windows, answer "yes", log to the console
  [string]$ShortcutRoot = ""        # tests only: put Desktop/Start menu/Startup shortcuts under this folder
)

$ErrorActionPreference = "Stop"
$App = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$StateFile = Join-Path $App "installer-state.json"
$EnvFile = Join-Path $App ".env"
$LogDir = Join-Path $App "logs"
New-Item -ItemType Directory -Force $LogDir | Out-Null
$Log = Join-Path $LogDir "install.log"
. (Join-Path $PSScriptRoot "find-docker.ps1")
$DockerExe = Find-DockerExe
$DockerDesktop = Find-DockerDesktop $DockerExe
$ImagesGB = "2"   # compressed download of the pinned images (2.2 GB measured 2026-11-29); see installer/README.md

# ------------------------------------------------------------------ text + log
$Lang = "en"
if ((Get-UICulture).TwoLetterISOLanguageName -eq "es") { $Lang = "es" }
$AllStrings = Get-Content (Join-Path $PSScriptRoot "strings.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$S = $AllStrings.$Lang
function T([string]$key, [hashtable]$vars = @{}) {
  $s = $S.$key
  if (-not $s) { $s = $AllStrings.en.$key }
  foreach ($k in $vars.Keys) { $s = $s.Replace("{$k}", [string]$vars[$k]) }
  return $s
}
function Log([string]$msg) {
  $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
  Add-Content -Path $Log -Value $line -Encoding UTF8
  if ($NoUi) { Write-Host $line }
  if ($script:DetailsBox) { $script:DetailsBox.AppendText($line + "`r`n") }
}

# ------------------------------------------------------------------ window
$script:Form = $null; $script:Label = $null; $script:Bar = $null; $script:Button = $null; $script:DetailsBox = $null
function Ui-Init {
  if ($NoUi) { return }
  Add-Type -AssemblyName System.Windows.Forms, System.Drawing
  [System.Windows.Forms.Application]::EnableVisualStyles()
  $f = New-Object System.Windows.Forms.Form
  $f.Text = T "title"; $f.Width = 620; $f.Height = 300; $f.StartPosition = "CenterScreen"
  $f.FormBorderStyle = "FixedDialog"; $f.MaximizeBox = $false
  $f.Font = New-Object System.Drawing.Font("Segoe UI", 11)
  $ico = Join-Path $PSScriptRoot "videoteca.ico"
  if (Test-Path $ico) { $f.Icon = New-Object System.Drawing.Icon($ico) }
  $l = New-Object System.Windows.Forms.Label
  $l.Left = 24; $l.Top = 20; $l.Width = 560; $l.Height = 110; $l.Text = T "checking"
  $b = New-Object System.Windows.Forms.ProgressBar
  $b.Left = 24; $b.Top = 140; $b.Width = 560; $b.Height = 18; $b.Style = "Marquee"
  $btn = New-Object System.Windows.Forms.Button
  $btn.Left = 404; $btn.Top = 190; $btn.Width = 180; $btn.Height = 40; $btn.Visible = $false
  $lnk = New-Object System.Windows.Forms.LinkLabel
  $lnk.Left = 24; $lnk.Top = 200; $lnk.Width = 200; $lnk.Text = T "details"
  $tb = New-Object System.Windows.Forms.TextBox
  $tb.Multiline = $true; $tb.ScrollBars = "Vertical"; $tb.ReadOnly = $true
  $tb.Left = 24; $tb.Top = 250; $tb.Width = 560; $tb.Height = 200; $tb.Font = New-Object System.Drawing.Font("Consolas", 9)
  $lnk.Add_LinkClicked({ $script:Form.Height = 520 })
  $f.Controls.AddRange(@($l, $b, $btn, $lnk, $tb))
  $f.Add_FormClosing({ param($s, $e) if (-not $script:CanClose) { $e.Cancel = $true } })
  $script:Form = $f; $script:Label = $l; $script:Bar = $b; $script:Button = $btn; $script:DetailsBox = $tb
  $f.Show(); Ui-Pump
}
$script:CanClose = $false
function Ui-Pump { if ($script:Form) { [System.Windows.Forms.Application]::DoEvents() } }
function Ui-Status([string]$text, [int]$pct = -1) {
  Log $text
  if (-not $script:Form) { return }
  $script:Label.Text = $text
  if ($pct -ge 0) { $script:Bar.Style = "Continuous"; $script:Bar.Value = [Math]::Min(100, $pct) } else { $script:Bar.Style = "Marquee" }
  Ui-Pump
}
function Ui-Wait([int]$ms) { $end = (Get-Date).AddMilliseconds($ms); while ((Get-Date) -lt $end) { Ui-Pump; Start-Sleep -Milliseconds 100 } }
function Ask([string]$text, [string]$title = "videoteca") {
  Log "ASK: $text"
  if ($NoUi) { return $true }
  $r = [System.Windows.Forms.MessageBox]::Show($script:Form, $text, $title, "YesNo", "Question")
  return ($r -eq "Yes")
}
function Fail([string]$text) {
  Log "FAILED: $text"
  if (-not $NoUi) {
    $script:Bar.Style = "Continuous"; $script:Bar.Value = 0
    $script:Label.Text = $text; $script:Label.ForeColor = [System.Drawing.Color]::DarkRed
    $script:CanClose = $true
    $script:Button.Text = T "close"; $script:Button.Visible = $true
    $script:Button.Add_Click({ $script:Form.Close() })
    $script:Form.Height = 520
    while ($script:Form.Visible) { Ui-Pump; Start-Sleep -Milliseconds 100 }
  }
  exit 1
}

# Runs a program without freezing the window; returns @{ Code; Out }.
function Run([string]$exe, [string[]]$argv, [int]$timeoutSec = 0, [string]$cwd = $App) {
  $o = [IO.Path]::GetTempFileName(); $e = [IO.Path]::GetTempFileName()
  $quoted = $argv | ForEach-Object { if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ } }
  Log ("run: " + (Split-Path $exe -Leaf) + " " + ($quoted -join " "))
  $p = Start-Process -FilePath $exe -ArgumentList $quoted -WorkingDirectory $cwd -NoNewWindow -PassThru `
       -RedirectStandardOutput $o -RedirectStandardError $e
  $null = $p.Handle   # PowerShell 5.1: without this, ExitCode can come back empty
  $start = Get-Date
  while (-not $p.HasExited) {
    Ui-Pump; Start-Sleep -Milliseconds 200
    if ($timeoutSec -gt 0 -and ((Get-Date) - $start).TotalSeconds -gt $timeoutSec) {
      try { $p.Kill() } catch {}
      break
    }
  }
  $p.WaitForExit()
  $out = ((Get-Content $o -Raw -ErrorAction SilentlyContinue) + (Get-Content $e -Raw -ErrorAction SilentlyContinue))
  Remove-Item $o, $e -Force -ErrorAction SilentlyContinue
  if ($out) { Add-Content -Path $Log -Value $out.TrimEnd() -Encoding UTF8 }
  $code = $p.ExitCode; if ($null -eq $code) { $code = -1 }
  return @{ Code = $code; Out = [string]$out }
}

# ------------------------------------------------------------------ state
function Load-State { if (Test-Path $StateFile) { return (Get-Content $StateFile -Raw | ConvertFrom-Json) } return $null }
function Save-State($st) { $st | ConvertTo-Json | Set-Content -Path $StateFile -Encoding UTF8 }

function Set-RunOnce {
  $cmd = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "' + $PSCommandPath + '" -Resume'
  Set-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce" -Name "videoteca-install" -Value $cmd
  Log "will continue after sign-in (RunOnce)"
}

# ------------------------------------------------------------------ checks
function Check-Pc {
  Ui-Status (T "checking")
  $build = [Environment]::OSVersion.Version.Build
  if ($build -lt 19045) { Fail (T "errWindows") }
  $cs = Get-CimInstance Win32_ComputerSystem
  $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
  Log ("windows build $build; hypervisor=$($cs.HypervisorPresent); vt-firmware=$($cpu.VirtualizationFirmwareEnabled)")
  if (-not $cs.HypervisorPresent -and -not $cpu.VirtualizationFirmwareEnabled) { Fail (T "errVirt" @{ url = (T "helpUrl") }) }
  $gb = [Math]::Round($cs.TotalPhysicalMemory / 1GB)
  if ($gb -lt 8 -and -not (Ask (T "warnRam" @{ gb = $gb }))) { exit 1 }
  $sys = Get-PSDrive -Name ($env:SystemDrive.TrimEnd(":"))
  $need = 15
  if (($sys.Free / 1GB) -lt $need) { Fail (T "errDisk" @{ drive = $env:SystemDrive; need = $need }) }
}

function Need-Wsl {
  $r = Run "wsl.exe" @("--status") 60
  return ($r.Code -ne 0)
}

function Get-DockerInstaller {
  $arch = "amd64"; if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { $arch = "arm64" }
  $url = "https://desktop.docker.com/win/main/$arch/Docker%20Desktop%20Installer.exe"
  $dest = Join-Path $env:TEMP "videoteca-DockerDesktopInstaller.exe"
  Log "downloading $url"
  $job = $null
  try {
    Import-Module BitsTransfer -ErrorAction Stop
    $job = Start-BitsTransfer -Source $url -Destination $dest -Asynchronous -DisplayName "videoteca: Docker Desktop" -Priority Foreground
    while ($job.JobState -in @("Queued", "Connecting", "Transferring", "TransientError")) {
      $pct = 0; if ($job.BytesTotal -gt 0 -and $job.BytesTotal -lt [long]::MaxValue) { $pct = [int](100 * $job.BytesTransferred / $job.BytesTotal) }
      Ui-Status (T "downloadingDocker" @{ pct = $pct }) $pct
      Ui-Wait 1000
    }
    if ($job.JobState -ne "Transferred") { throw "BITS: $($job.JobState)" }
    Complete-BitsTransfer $job
  } catch {
    Log "BITS didn't work ($_); downloading directly"
    if ($job) { try { Remove-BitsTransfer $job } catch {} }
    Ui-Status (T "downloadingDocker" @{ pct = "..." })
    $ProgressPreference = "SilentlyContinue"
    Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
  }
  $sig = Get-AuthenticodeSignature $dest
  Log ("signature: $($sig.Status) $($sig.SignerCertificate.Subject)")
  if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "O=Docker Inc") {
    Remove-Item $dest -Force -ErrorAction SilentlyContinue
    Fail (T "dockerSignature")
  }
  return $dest
}

# ------------------------------------------------------------------ ports, LAN, time zone
function Port-Busy([int]$p) { return [bool](Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue) }
function Pick-Port([int]$p) { foreach ($c in @($p, ($p + 10000), ($p + 20000))) { if (-not (Port-Busy $c)) { return $c } } return $p + 30000 }

function Get-LanIp {
  $c = Get-NetIPConfiguration -ErrorAction SilentlyContinue | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq "Up" } | Select-Object -First 1
  if ($c) { return $c.IPv4Address.IPAddress | Select-Object -First 1 }
  return ""
}

function Get-IanaTz {
  $map = @{
    "Argentina Standard Time" = "America/Argentina/Buenos_Aires"; "Eastern Standard Time" = "America/New_York"
    "Central Standard Time" = "America/Chicago"; "Mountain Standard Time" = "America/Denver"
    "Pacific Standard Time" = "America/Los_Angeles"; "Alaskan Standard Time" = "America/Anchorage"
    "Hawaiian Standard Time" = "Pacific/Honolulu"; "US Mountain Standard Time" = "America/Phoenix"
    "Central Standard Time (Mexico)" = "America/Mexico_City"; "SA Pacific Standard Time" = "America/Bogota"
    "Pacific SA Standard Time" = "America/Santiago"; "SA Western Standard Time" = "America/La_Paz"
    "E. South America Standard Time" = "America/Sao_Paulo"; "Montevideo Standard Time" = "America/Montevideo"
    "Paraguay Standard Time" = "America/Asuncion"; "Venezuela Standard Time" = "America/Caracas"
    "Peru Standard Time" = "America/Lima"; "Romance Standard Time" = "Europe/Madrid"
    "W. Europe Standard Time" = "Europe/Berlin"; "GMT Standard Time" = "Europe/London"
    "Canary Standard Time" = "Atlantic/Canary"; "AUS Eastern Standard Time" = "Australia/Sydney"
  }
  $id = [TimeZoneInfo]::Local.Id
  if ($map.ContainsKey($id)) { return $map[$id] }
  $h = [TimeZoneInfo]::Local.BaseUtcOffset.TotalHours
  if ($h -eq [Math]::Floor($h)) {
    if ($h -eq 0) { return "Etc/UTC" }
    $sign = "+"; if ($h -gt 0) { $sign = "-" }   # Etc/GMT signs are inverted on purpose
    return "Etc/GMT$sign$([Math]::Abs($h))"
  }
  return "Etc/UTC"
}

# ------------------------------------------------------------------ .env
function Set-EnvLine([string]$text, [string]$key, [string]$val) {
  $pattern = "(?m)^" + [regex]::Escape($key) + "=.*$"
  if ([regex]::IsMatch($text, $pattern)) { return [regex]::Replace($text, $pattern, ($key + "=" + $val).Replace('$', '$$')) }
  return $text.TrimEnd() + "`n$key=$val`n"
}
function Get-EnvValue([string]$key) {
  if (-not (Test-Path $EnvFile)) { return "" }
  $m = Select-String -Path $EnvFile -Pattern ("^" + [regex]::Escape($key) + "=(.*)$") | Select-Object -First 1
  if ($m) { return $m.Matches[0].Groups[1].Value }
  return ""
}
function Write-EnvFile([string]$data, [bool]$lan, [hashtable]$ports) {
  $fwd = $data.Replace("\", "/")
  $appdata = (Join-Path $App "appdata").Replace("\", "/")
  New-Item -ItemType Directory -Force (Join-Path $App "appdata") | Out-Null
  if (Test-Path $EnvFile) { $text = Get-Content $EnvFile -Raw -Encoding UTF8 } else { $text = Get-Content (Join-Path $App ".env.example") -Raw -Encoding UTF8 }
  $text = $text -replace "`r`n", "`n"
  $files = "compose.yaml;compose.installer.yaml"
  if ($ExtraComposeFile) { $files += ";" + $ExtraComposeFile.Replace("\", "/") }
  $bind = "127.0.0.1"; if ($lan) { $bind = "0.0.0.0" }
  $vals = [ordered]@{
    HOST_DATA_ROOT = $fwd; HOST_CONFIG_ROOT = $appdata; TZ = (Get-IanaTz); BIND_IP = $bind
    COMPOSE_PATH_SEPARATOR = ";"; COMPOSE_FILE = $files; HOST_LAN_IP = (Get-LanIp)
  }
  foreach ($k in $ports.Keys) { $vals[$k] = [string]$ports[$k] }
  if ($text -notmatch "(?m)^# 9\. INSTALLER") { $text = $text.TrimEnd() + "`n`n# 9. INSTALLER (written by the Windows installer)`n" }
  foreach ($k in $vals.Keys) { $text = Set-EnvLine $text $k $vals[$k] }
  [IO.File]::WriteAllText($EnvFile, $text, (New-Object Text.UTF8Encoding($false)))
  Log "wrote .env (data: $fwd, bind: $bind, lan ip: $($vals.HOST_LAN_IP))"
}

# ------------------------------------------------------------------ docker
function Docker([string[]]$argv, [int]$timeout = 0) { return (Run $DockerExe $argv $timeout) }

function Start-DockerEngine {
  $r = Docker @("info", "--format", "{{.ServerVersion}}") 60
  if ($r.Code -eq 0) { Log "docker engine $($r.Out.Trim())"; return }
  Ui-Status (T "dockerFirstRun")
  if (-not (Get-Process "Docker Desktop" -ErrorAction SilentlyContinue)) { Start-Process $DockerDesktop }
  $end = (Get-Date).AddMinutes(15)
  while ((Get-Date) -lt $end) {
    Ui-Wait 5000
    $r = Docker @("info", "--format", "{{.ServerVersion}}") 60
    if ($r.Code -eq 0) { Log "docker engine $($r.Out.Trim())"; return }
    if ($r.Out -match "Access is denied|access denied|permission denied") {
      Set-RunOnce
      if (Ask (T "relogText")) { Run "shutdown.exe" @("/l") | Out-Null }
      exit 0
    }
  }
  Fail (T "errDocker")
}

function Compose([string[]]$argv, [int]$timeout = 0) { return (Docker (@("compose") + $argv) $timeout) }

# ------------------------------------------------------------------ shortcuts
function New-Shortcut([string]$path, [string]$target, [string]$arguments = "", [string]$icon = "") {
  $sh = New-Object -ComObject WScript.Shell
  $lnk = $sh.CreateShortcut($path)
  $lnk.TargetPath = $target
  if ($arguments) { $lnk.Arguments = $arguments; $lnk.WindowStyle = 7 }
  if ($icon) { $lnk.IconLocation = $icon }
  $lnk.WorkingDirectory = $App
  $lnk.Save()
}
function Make-Shortcuts([string]$data, [int]$setupPort, [bool]$autostart) {
  $ico = Join-Path $PSScriptRoot "videoteca.ico"
  $desk = [Environment]::GetFolderPath("Desktop"); $programs = [Environment]::GetFolderPath("Programs"); $startupDir = [Environment]::GetFolderPath("Startup")
  if ($ShortcutRoot) { $desk = Join-Path $ShortcutRoot "Desktop"; $programs = Join-Path $ShortcutRoot "Programs"; $startupDir = Join-Path $ShortcutRoot "Startup"; New-Item -ItemType Directory -Force $desk, $startupDir | Out-Null }
  $menu = Join-Path $programs "videoteca"
  New-Item -ItemType Directory -Force $menu | Out-Null
  $url = "http://localhost:$setupPort/"
  foreach ($dir in @($desk, $menu)) {
    $u = Join-Path $dir ((T "shortcutHome") + ".url")
    [IO.File]::WriteAllText($u, "[InternetShortcut]`r`nURL=$url`r`nIconFile=$ico`r`nIconIndex=0`r`n")
    New-Shortcut (Join-Path $dir ((T "shortcutMovies") + ".lnk")) (Join-Path $data "media\movies")
    New-Shortcut (Join-Path $dir ((T "shortcutShows") + ".lnk")) (Join-Path $data "media\series")
    New-Shortcut (Join-Path $dir ((T "shortcutAudiobooks") + ".lnk")) (Join-Path $data "media\books\audiobooks")
  }
  $ps = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
  $startArgs = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $PSScriptRoot "start-videoteca.ps1") + '"'
  New-Shortcut (Join-Path $menu ((T "shortcutStart") + ".lnk")) $ps $startArgs $ico
  $startup = Join-Path $startupDir "videoteca.lnk"
  if ($autostart) { New-Shortcut $startup $ps $startArgs $ico } elseif (Test-Path $startup) { Remove-Item $startup -Force }
  Log "shortcuts created (desktop, Start menu$(if ($autostart) { ', startup' }))"
}

# ------------------------------------------------------------------ main
Ui-Init
Log "==== install.ps1 (resume=$Resume) app=$App ===="

$st = Load-State
if ($Resume -and $st) {
  $DataRoot = $st.DataRoot; $Tasks = $st.Tasks; $ExtraComposeFile = $st.ExtraComposeFile
} else {
  if (-not $DataRoot) { $DataRoot = Join-Path $env:USERPROFILE "Videoteca" }
  $st = [pscustomobject]@{ DataRoot = $DataRoot; Tasks = $Tasks; ExtraComposeFile = $ExtraComposeFile; AdminDone = $false }
  Save-State $st
}
$TaskList = $Tasks.Split(",") | ForEach-Object { $_.Trim() } | Where-Object { $_ }
$wantLan = $TaskList -contains "lan"; $wantAwake = $TaskList -contains "awake"; $wantAuto = $TaskList -contains "autostart"

Check-Pc

# Ports: keep the ones in .env (a reinstall must not move them); otherwise pick free ones.
$ports = [ordered]@{}
$defaults = [ordered]@{ JELLYFIN_PORT = 8096; CALIBRE_WEB_PORT = 8083; AUDIOBOOKSHELF_PORT = 13378; CALIBRE_PORT = 8181; CALIBRE_HTTPS_PORT = 8084; SETUP_PORT = 8099 }
foreach ($k in $defaults.Keys) {
  $v = Get-EnvValue $k
  if ($v) { $ports[$k] = [int]$v } else { $ports[$k] = Pick-Port $defaults[$k] }
}
Log ("ports: " + (($ports.Keys | ForEach-Object { "$_=$($ports[$_])" }) -join " "))

# Admin part, once.
if (-not $st.AdminDone) {
  $needWsl = Need-Wsl
  $needDocker = -not $DockerExe
  Log "needs: wsl=$needWsl docker=$needDocker lan=$wantLan awake=$wantAwake"
  if ($needWsl -or $needDocker -or $wantLan -or $wantAwake) {
    if ($NoUi) { Fail "test mode: would download Docker and/or ask Windows for admin rights; stopping instead" }
    $installer = ""
    if ($needDocker) { $installer = Get-DockerInstaller }
    Ui-Status (T "adminAsk")
    $result = Join-Path $env:TEMP "videoteca-admin-result.json"
    Remove-Item $result -Force -ErrorAction SilentlyContinue
    $lanPorts = ""
    if ($wantLan) { $lanPorts = (@($ports.JELLYFIN_PORT, $ports.CALIBRE_WEB_PORT, $ports.AUDIOBOOKSHELF_PORT) -join ",") }
    $argv = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ('"' + (Join-Path $PSScriptRoot "admin-steps.ps1") + '"'),
              "-ResultFile", ('"' + $result + '"'), "-User", ('"' + "$env:USERDOMAIN\$env:USERNAME" + '"'))
    if ($needWsl) { $argv += "-InstallWsl" }
    if ($installer) { $argv += @("-DockerInstaller", ('"' + $installer + '"')) }
    if ($lanPorts) { $argv += @("-LanPorts", $lanPorts) }
    if ($wantAwake) { $argv += "-Awake" }
    try {
      $p = Start-Process powershell.exe -ArgumentList $argv -Verb RunAs -PassThru -WindowStyle Hidden
    } catch {
      Fail (T "adminDenied")
    }
    while (-not $p.HasExited) { Ui-Wait 500 }
    $res = $null; if (Test-Path $result) { $res = Get-Content $result -Raw | ConvertFrom-Json }
    if (-not $res) { Fail (T "adminFailed" @{ err = "no result (exit $($p.ExitCode))" }) }
    foreach ($line in $res.Log) { Log "admin: $line" }
    if ($res.Errors.Count -gt 0) { Fail (T "adminFailed" @{ err = ($res.Errors -join "; ") }) }
    if ($installer) { Remove-Item $installer -Force -ErrorAction SilentlyContinue }
    $st.AdminDone = $true; Save-State $st
    if ($res.RebootNeeded) {
      Set-RunOnce
      if (Ask (T "rebootText") (T "rebootTitle")) { Run "shutdown.exe" @("/r", "/t", "5") | Out-Null }
      else { Ui-Status (T "rebootLater"); Ui-Wait 6000 }
      exit 0
    }
  } else {
    $st.AdminDone = $true; Save-State $st
  }
}

if (-not $DockerExe) { $DockerExe = Find-DockerExe; $DockerDesktop = Find-DockerDesktop $DockerExe }
if (-not $DockerExe) { Fail (T "errDocker") }
Ui-Status (T "startingDocker")
Start-DockerEngine

Ui-Status (T "writingSettings")
foreach ($sub in @("media\movies", "media\series", "media\books\ebooks", "media\books\audiobooks", "backups\config")) {
  New-Item -ItemType Directory -Force (Join-Path $DataRoot $sub) | Out-Null
}
Write-EnvFile $DataRoot $wantLan $ports

Ui-Status (T "downloadingApps" @{ gb = $ImagesGB })
$r = Compose @("pull", "--quiet")
if ($r.Code -ne 0) { $r = Compose @("pull", "--quiet") }   # one retry: registries hiccup
if ($r.Code -ne 0) { Fail (T "errCompose" @{ err = ($r.Out.Trim() -split "`n" | Select-Object -Last 3) -join " " }) }

Ui-Status (T "starting")
$r = Compose @("--profile", "init", "run", "--rm", "setup-init")
if ($r.Code -ne 0) { Fail (T "errCompose" @{ err = ($r.Out.Trim() -split "`n" | Select-Object -Last 3) -join " " }) }
$r = Compose @("up", "-d")
if ($r.Code -ne 0) {
  Ui-Wait 20000   # a dependency may just be slow the first time; a second up fixes it
  $r = Compose @("up", "-d")
  if ($r.Code -ne 0) { Fail (T "errCompose" @{ err = ($r.Out.Trim() -split "`n" | Select-Object -Last 3) -join " " }) }
}

$setupUrl = "http://localhost:$($ports.SETUP_PORT)/"
$ok = $false
for ($i = 0; $i -lt 60 -and -not $ok; $i++) {
  try { $ok = ((Invoke-WebRequest "$($setupUrl)api/state" -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200) } catch { Ui-Wait 5000 }
}
if (-not $ok) { Fail (T "errCompose" @{ err = "the setup page didn't answer" }) }

Make-Shortcuts $DataRoot $ports.SETUP_PORT $wantAuto
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce" -Name "videoteca-install" -ErrorAction SilentlyContinue

if (-not $NoUi) { Start-Process $setupUrl }
Ui-Status (T "openWizard")
if ($script:Button) {
  $script:Button.Text = T "openWizardAgain"; $script:Button.Visible = $true
  $script:Button.Add_Click({ Start-Process $setupUrl })
}
$configured = $false; $waitStart = Get-Date
while (-not $configured) {
  try { $configured = ((Invoke-RestMethod "$($setupUrl)api/state" -TimeoutSec 5).configured -eq $true) } catch {}
  if (-not $configured) {
    if ($NoUi -and $env:VIDEOTECA_TEST_NO_WAIT) { Log "test: not waiting for the wizard"; exit 0 }
    if ($NoUi -and ((Get-Date) - $waitStart).TotalMinutes -gt 20) { Fail "test: the wizard didn't finish within 20 minutes" }
    if ($script:Form -and -not $script:Form.Visible) { exit 0 }
    Ui-Wait 3000
  }
}
# The wizard wrote JELLYFIN_API_KEY into .env: start media-ops with it.
Compose @("up", "-d") | Out-Null
Log "wizard finished; stack restarted with the Jellyfin key"
$script:CanClose = $true
if ($script:Form) {
  $script:Bar.Style = "Continuous"; $script:Bar.Value = 100
  $script:Label.Text = T "done"
  $script:Button.Text = T "doneOpen"
  while ($script:Form.Visible) { Ui-Pump; Start-Sleep -Milliseconds 100 }
} else { Log (T "done") }
exit 0
