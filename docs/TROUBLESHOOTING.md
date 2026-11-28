# Known problems

## An app starts without my library (asks for the setup wizard, no users) and there are no errors

If `HOST_CONFIG_ROOT_WIN` points to `\\wsl.localhost\<Distro>\...`, that WSL2 distro must be
`Running` **before** `docker compose up`. If Docker creates the containers while the distro
is still starting, Windows resolves the path as an empty folder instead of failing: the app
boots "blank", with nothing unusual in the logs. Your data is still safe inside the distro.

```sh
wsl -l -v                  # check the distro is Running
docker restart <service>   # re-resolves the correct mount
```

`preflight.sh` and the automatic startup (`windows/start-stack.ps1`) already start the distro
first. The `/config` mounts use `create_host_path: false` so that, if the path doesn't exist,
the container fails with a clear error instead of starting empty.

## `docker compose` from WSL fails with `\\wsl.localhost\...` paths

With `HOST_CONFIG_ROOT_WIN` in UNC format, run `docker compose` from **PowerShell** in the
repo folder, not from inside WSL: only the Windows side of Docker Desktop understands the UNC
path.

## Everything says `healthy` but no page opens

Docker Desktop's port forwarding sometimes breaks (typically after `wsl --shutdown`). Fix:
`docker desktop restart` (it's asynchronous, so wait for the engine to answer again), then
`docker compose up -d`. `start-stack.ps1` detects this and does it for you.

## "bind source path does not exist"

A folder under `HOST_DATA_ROOT` or `HOST_CONFIG_ROOT` is missing (or it's on an external disk
that isn't connected). This is on purpose: create the folder (or connect the disk) and run
`docker compose up -d` again. The wizard creates the full layout.

## Permission denied when writing to `config/` or `media/`

`PUID`/`PGID` in `.env` must match the real owner of the folders:

```sh
id -u; id -g
ls -ln "$HOST_DATA_ROOT"
```

## Calibre-Web says "database is locked"

Something is holding `metadata.db` open for a long time (your own script, or desktop Calibre
on the same library). Close it. Never edit the database of a running app with `sqlite3`:
stop the container first.

## Calibre-Web thumbnails are hundreds of KB each

The thumbnail cache must live in `/config/cache` (`CACHE_DIRECTORY`, already set). If you ever
recreated the container with the cache inside the image, clear it from **Admin → Configuration
→ Refresh thumbnail cache**.

## Mac: the apps don't see my external disk

Docker Desktop only reaches folders it shares; `/Users` and `/Volumes` are shared by default
(Docker Desktop > Settings > Resources > File sharing). Check the disk is mounted
(`ls /Volumes`) before starting, and if macOS asked whether bash or Docker may access a
removable volume, allow it (System Settings > Privacy & Security > Files and Folders).

## Linux: "permission denied while trying to connect to the Docker daemon"

Your user isn't in the `docker` group yet, or you haven't logged out since joining it:
`sudo usermod -aG docker "$USER"`, then log out and back in. Check with `id -nG`.

## Linux: the apps started with an empty library after a reboot

The disk wasn't mounted yet. Mount it through `/etc/fstab` and use `linux/03-autostart.sh`,
whose service waits for the library and config folders before starting anything.

## The stack won't start / `docker compose config` fails

Run `./scripts/preflight.sh`. The most common cause is a relative `HOST_DATA_ROOT`: it must be
absolute, because Compose `include:` resolves relative paths against `compose/`.
