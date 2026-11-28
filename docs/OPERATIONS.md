# Day-to-day operation

## Automatic tasks (`media-ops` container, `automation` profile)

| Task | Every | What it does |
|---|---|---|
| `jellyfin-collections` | 1 h | Maintains genre/theme collections (rules in `scripts/media-ops/jellyfin_collections.json`) for the home-screen rows |
| `letterboxd-sync` | 1 h | Appends the movies you marked as watched to `config/media-ops/letterboxd_export.csv` |

To import into Letterboxd: **Settings → Import & Export → Import from other services**, then
upload the CSV.

The Calibre services run on their own:

- `calibre-cover-refresh` (every 6 h): replaces small or low-resolution covers.
- `calibre-hardcover-rating-sync` (every 24 h): pulls Hardcover ratings into Calibre for
  Bookflix's "Top rated" row.
- `calibre-fix-metadata` (manual, `fix-metadata` profile):
  `docker compose --profile fix-metadata run --rm calibre-fix-metadata`.

## Backups

`config-backup` (always running) makes a daily backup at `BACKUP_HOUR` (4 AM by default) of
all your settings (`HOST_CONFIG_ROOT`) plus Calibre's `metadata.db`, to
`${HOST_DATA_ROOT}/backups/config/config-YYYYmmdd-HHMMSS.tar.gz`, with a `.manifest.json` next
to it. Retention: 7 daily + 4 weekly.

- SQLite databases are copied with SQLite's online backup API (nothing is stopped) and checked
  with `PRAGMA quick_check`.
- Anything that can be regenerated is skipped (Jellyfin's cache and images, logs).
- The archive is built and verified on local disk before being copied, and the copy is
  compared by SHA-256.
- `docker ps` shows it as `unhealthy` if the last backup failed or is more than 26 h old.
- **Your media files are not included:** back up `media/` yourself.

Run one by hand: `docker exec config-backup python -u /app/config_backup.py --once`

### Restoring

One app at a time, with its container **stopped**:

```sh
B=/mnt/d/videoteca-data/backups/config/config-YYYYmmdd-HHMMSS.tar.gz
gzip -t "$B"
mkdir -p /tmp/restore && tar -xzf "$B" -C /tmp/restore
docker stop jellyfin
cp -a "$HOST_CONFIG_ROOT/config/jellyfin" "$HOST_CONFIG_ROOT/config/jellyfin.before-restore"
rsync -a /tmp/restore/config/jellyfin/ "$HOST_CONFIG_ROOT/config/jellyfin/"
find "$HOST_CONFIG_ROOT/config/jellyfin" -name '*.db-wal' -o -name '*.db-shm' | xargs rm -f
docker start jellyfin
```

Old `-wal`/`-shm` files are deleted because the backup copy already contains everything, and
a write-ahead log from a different copy corrupts it. `extra/calibre-library-metadata.db` goes
to `media/books/ebooks/metadata.db` (with `calibre` and `calibre-web` stopped).

## Updating images

Images are pinned by digest (`image:tag@sha256:...`) because Calibre-Web, Audiobookshelf and
Jellyfin have files from `patches/` mounted on top of their code: a new version can change
that code and silently break the patch. To update one:

```sh
docker pull <image>:<tag>
docker image inspect <image>:<tag> --format='{{index .RepoDigests 0}}'
# paste the new digest into the image: line of the matching compose/*.yaml
docker compose up -d
```

The first time a digest changes, Compose may recreate every container. That's fine; if any
of them ends up with "dependency failed to start", a second `docker compose up -d` starts it.

## Logs

```sh
docker compose logs -f media-ops | grep letterboxd-sync
docker compose logs --tail 100 calibre-web
```
