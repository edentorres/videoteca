# Windows bootstrap for videoteca

PowerShell scripts that get a Windows 11 PC (a mini PC works great) ready to run videoteca
with Docker Desktop + WSL2. Run them **once**, in order, as Administrator.

1. `01-enable-wsl2.ps1`: installs WSL2 + Ubuntu. Requires a reboot when it finishes.
2. `02-install-docker-desktop.ps1`: installs Docker Desktop (silently, via winget). Run it
   after the reboot from step 1.
3. `03-init-disk.ps1`: **optional, read it before running**: formats a disk for the library.
   Check the disk number with `Get-Disk` and set `$DiskNumber` in the script before running
   it. If you already have a disk with your files, skip this step.
4. `04-defender-exclusions.ps1`: excludes the Docker/WSL2/library folders from the antivirus
   (otherwise Jellyfin and Calibre scans crawl).
5. `05-power-settings.ps1`: never sleep or hibernate (it's a 24/7 server).
6. `06-firewall-rules.ps1`: opens Jellyfin, Calibre-Web and Audiobookshelf to your home
   network (Private profile, local subnet only).
7. `07-autostart.ps1`: registers the "videoteca autostart" scheduled task (at sign-in, no
   Administrator needed), which runs `start-stack.ps1`: WSL distro running → Docker Desktop →
   preflight → `docker compose up -d` with retries → port check. It removes Docker Desktop
   from Windows startup so it can't start containers before the distro. Log in
   `logs/autostart.log`. Docker Desktop needs a signed-in session: to start without touching
   anything, enable automatic sign-in in Windows.

## The one manual step

On its first start, Docker Desktop shows its Terms of Service and a "Sign in / Continue
without account" screen that **cannot be accepted by a script**. Open it once by hand, read
and accept the terms if you agree, choose "continue without signing in", and then carry on.

## After the scripts

```powershell
wsl
```

Inside the WSL2 distro:

```sh
git clone https://github.com/edentorres/videoteca.git
cd videoteca
./scripts/install-hooks.sh   # optional: blocks commits that contain secrets
./scripts/install.sh         # wizard (if needed) + preflight + up -d + wait
```

`HOST_DATA_ROOT`/`HOST_CONFIG_ROOT` in `.env` are paths as seen from WSL2 (for example
`/mnt/d/videoteca-data` if your disk is `D:`). Also fill in `HOST_DATA_ROOT_WIN`/
`HOST_CONFIG_ROOT_WIN` with the same locations in Windows format (`D:\videoteca-data` or
`\\wsl.localhost\Ubuntu\...`). If you use the WSL2 UNC path, run `docker compose` from
PowerShell (see docs/TROUBLESHOOTING.md); `preflight.sh` makes sure the distro is `Running`
before starting anything.
