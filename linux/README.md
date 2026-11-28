# videoteca on Linux

Works on any 64-bit Linux that runs Docker (x86-64 or ARM64, Raspberry Pi 4/5 included:
every image videoteca uses has an arm64 build). The scripts below handle Ubuntu, Debian and
their derivatives (Linux Mint, Pop!_OS, Raspberry Pi OS 64-bit) and Fedora.

## 1. Get the code

```sh
git clone https://github.com/edentorres/videoteca.git
cd videoteca
```

## 2. Prepare the machine (once)

```sh
./linux/01-install-docker.sh    # Docker Engine + Compose v2 from Docker's official repository
# log out and back in, so your user can run docker without sudo
./linux/02-power-settings.sh    # optional on desktops/laptops: never sleep
```

Already have Docker? You only need Compose **2.20 or later** (`docker compose version`).

## 3. Install

```sh
./scripts/install.sh   # first run: asks a few questions and writes .env
./scripts/install.sh   # second run: checks everything, starts the apps, prints the addresses
```

## 4. Start at boot

```sh
./linux/03-autostart.sh
```

Installs `videoteca.service` (systemd). At boot it waits for Docker **and for the disks
your library and settings live on** (`RequiresMountsFor=`), runs the checks, and starts the
apps, retrying once if a slow service holds the others up.

```sh
systemctl status videoteca      # did it start?
journalctl -u videoteca         # its log
```

## Things specific to Linux

- **Second disk:** mount it permanently through `/etc/fstab` (by UUID), so it's there at
  every boot. The service waits for it instead of starting the apps against an empty folder.
- **Firewall:** Docker publishes ports with its own firewall rules, which bypass `ufw`
  ([Docker docs](https://docs.docker.com/engine/network/packet-filtering-firewalls/)), so a
  `ufw` rule won't hide the apps. To keep them on this machine only, set `BIND_IP=127.0.0.1`
  in `.env`. By default they're reachable from your home network, which is what your TV
  and phone need; don't forward these ports on your router.
- **Permissions:** `PUID`/`PGID` in `.env` must own the library folders (`id -u`, `id -g`).
