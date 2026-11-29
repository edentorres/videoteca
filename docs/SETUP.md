# Install and first run

This is the manual install. For the double-click installers (Windows, Mac) see
[installer/README.md](../installer/README.md).

## 1. Prepare the machine

- **Windows 11:** run the scripts in [windows/README.md](../windows/README.md) in order. Open
  Docker Desktop once by hand to accept its terms.
- **Mac:** [macos/README.md](../macos/README.md): Docker Desktop and power settings.
- **Linux:** [linux/README.md](../linux/README.md): Docker Engine + Compose from Docker's
  repository, and optional no-sleep.

Whatever you use, `docker compose version` must report 2.20 or later.

## 2. Organize your library

videoteca expects this layout inside `HOST_DATA_ROOT` (the wizard creates it empty):

```
videoteca-data/
├── media/
│   ├── movies/         Movie (Year)/Movie (Year).mkv
│   ├── series/         Show/Season 01/Show - S01E01.mkv
│   └── books/
│       ├── ebooks/     Calibre library (metadata.db + Author/Title folders)
│       └── audiobooks/ Author/Title/*.m4b|*.mp3
└── backups/config/     automatic settings backups
```

If you already have a Calibre library, point `media/books/ebooks` at it (or copy it there).

## 3. Install

```sh
./scripts/install.sh
```

The first time, it runs the wizard (`scripts/setup.sh`), which asks for paths, user, time zone,
and optional extras (Hardcover, Letterboxd). Then:

1. `preflight.sh`: Compose version, a valid `.env`, absolute paths, a config that renders,
   images pinned to exact versions.
2. `docker compose up -d`.
3. It waits until everything is `running` and `healthy`.
4. It prints the addresses.

## 4. First login in each app

| App | Address | First step |
|---|---|---|
| Jellyfin | http://localhost:8096 | Wizard: admin user, language, add the libraries `/media/movies` and `/media/series` |
| Calibre-Web | http://localhost:8083 | Log in as `admin` / `admin123` (Calibre-Web's default) → **change it right away** → database location: `/books` |
| Audiobookshelf | http://localhost:13378 | Create the root user → library at `/audiobooks` |

From your phone or TV, replace `localhost` with the PC's IP address on your network.

## 5. Turn on the automations

1. In Jellyfin: **Dashboard → API Keys → +**. Copy the key.
2. Paste it into `.env`, on the `JELLYFIN_API_KEY` line.
3. `docker compose up -d media-ops`
4. Jellyfin theme (once):
   `docker exec media-ops python /app/jellyfin_netflix_theme.py`

Genre/theme collections are created on their own every hour. Edit
`scripts/media-ops/jellyfin_collections.json` to change the rules.

## 6. Recommended clients

- **TV:** Moonfin (Samsung/LG/Android TV) or the official Jellyfin app.
- **Phone:** Jellyfin, or Finamp for music.
- **Ebooks:** the browser (Bookflix can be installed as a web app) or any OPDS reader.
- **Audiobooks:** the Audiobookshelf app (iOS/Android).

## `.env` variables

They are all commented in [.env.example](../.env.example). Only the paths, `PUID`/`PGID` and
`TZ` are required; everything else is optional or has a default.
