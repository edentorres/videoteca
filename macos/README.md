# videoteca on a Mac

Runs on Apple silicon (M1 and later) and Intel Macs, with Docker Desktop. Every image
videoteca uses has an Apple silicon (arm64) build. Docker Desktop supports the current macOS
and the two previous versions
([Docker docs](https://docs.docker.com/desktop/setup/install/mac-install/)), so a very old
Mac may not qualify.

> **Status:** the Mac scripts are new and haven't been run end to end on a real Mac yet. If
> you try them, please open an issue with how it went.

## 1. Get the code

Open **Terminal** (Applications > Utilities) and run:

```sh
git clone https://github.com/edentorres/videoteca.git
cd videoteca
```

(If macOS offers to install the "command line developer tools" for `git`, accept.)

## 2. Prepare the Mac (once)

```sh
./macos/01-install-docker.sh    # Docker Desktop (via Homebrew if you have it)
./macos/02-power-settings.sh    # don't sleep while plugged in (asks for your password)
```

The first time Docker Desktop opens it shows its terms and a sign-in screen. Read and accept
the terms if you agree; you can continue without an account.

## 3. Install

```sh
./scripts/install.sh   # first run: asks a few questions and writes .env
./scripts/install.sh   # second run: checks everything, starts the apps, prints the addresses
```

Folders: keep the library in your home folder (e.g. `/Users/you/videoteca-data`) or on an
external disk under `/Volumes/<Disk name>/...`. Spaces in names are fine.

## 4. Start at login (optional)

```sh
./macos/03-autostart.sh
```

Installs a LaunchAgent that, every time you log in, opens Docker Desktop, **waits for your
library disk** (an external drive can mount a few seconds late), runs the checks and starts
the apps. Log in `logs/autostart.log`.

macOS may ask you two things once:

- "bash would like to access files on a removable volume": click **Allow** if your library
  is on an external disk.
- "Do you want the application Docker to accept incoming network connections?": click
  **Allow**, so your TV and phone can reach the apps.

## Things specific to the Mac

- **Laptops:** a MacBook with the lid closed sleeps unless it has an external display
  connected. Leave it open, or use a desktop Mac.
- **After a power cut** nothing starts until someone logs in. Automatic login (System
  Settings > Users & Groups) fixes that, but it isn't available with FileVault on.
- **External disks:** format them APFS or Mac OS Extended, keep them plugged in, and don't
  eject them while the apps are running.
