#!/usr/bin/env python3
"""
Letterboxd sync — appends newly watched movies to a CSV for Letterboxd import.

Runs every hour via media_ops_runner.py. Reads Jellyfin DB for movies marked
as Played since the last sync. Appends to
~/.config/media-ops/letterboxd_export.csv in Letterboxd import format.

Letterboxd import format (Settings → Import → Import from other services):
  Title,Year,WatchedDate,Rating10,Rewatch
  The Godfather,1972,2026-05-03,,

State: ~/.config/media-ops/letterboxd_sync_state.json
"""
import csv
import json
import logging
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

_notifier_path = "/jellybook-scripts"
if os.path.isdir(_notifier_path) and _notifier_path not in sys.path:
    sys.path.insert(0, _notifier_path)

try:
    from media_ops_notify import send_ntfy
except ImportError:
    def send_ntfy(*args, **kwargs):
        return False

JELLYFIN_DB_PATH = os.environ.get(
    "JELLYFIN_DB_PATH",
    "/jellyfin-data/data/data/jellyfin.db",
)
# Empty/unset -> resolved from the Jellyfin DB (see resolve_user_id). A hardcoded
# default ID from an older install matched nobody, so every run found 0 movies.
JELLYFIN_USER_ID = os.environ.get("JELLYFIN_USER_ID", "").strip()
JELLYFIN_USERNAME = os.environ.get("JELLYFIN_USERNAME", "").strip()

CONFIG_DIR = Path(os.environ.get("MEDIA_OPS_CONFIG_DIR", str(Path.home() / ".config/media-ops")))
STATE_FILE = CONFIG_DIR / "letterboxd_sync_state.json"
EXPORT_FILE = CONFIG_DIR / "letterboxd_export.csv"
MOVIE_TYPE = "MediaBrowser.Controller.Entities.Movies.Movie"

CSV_HEADERS = ["Title", "Year", "WatchedDate", "Rating10", "Rewatch"]


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except Exception:
            pass
    return {"last_sync": "1970-01-01T00:00:00+00:00", "synced_item_ids": []}


def save_state(state: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2))


def ensure_csv_header() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not EXPORT_FILE.exists():
        with open(EXPORT_FILE, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(CSV_HEADERS)


def resolve_user_id(conn) -> str:
    """JELLYFIN_USER_ID if set; else the user named JELLYFIN_USERNAME; else the only user."""
    if JELLYFIN_USER_ID:
        return JELLYFIN_USER_ID
    users = conn.execute("SELECT Id, Username FROM Users").fetchall()
    if JELLYFIN_USERNAME:
        users = [u for u in users if str(u[1]).lower() == JELLYFIN_USERNAME.lower()]
    if len(users) != 1:
        raise RuntimeError(
            f"cannot pick a Jellyfin user ({len(users)} candidates); set JELLYFIN_USER_ID or JELLYFIN_USERNAME"
        )
    return users[0][0]


def to_db_timestamp(iso: str) -> str:
    """Jellyfin stores LastPlayedDate as 'YYYY-MM-DD HH:MM:SS.fffffff' (UTC). Comparing
    that string against an ISO 'YYYY-MM-DDTHH:MM' value breaks on same-day plays
    (' ' sorts before 'T'), so convert the cutoff to the DB's format first."""
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    if dt.tzinfo:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def get_newly_watched(since_iso: str) -> list:
    sql = """
        SELECT b.Id, b.Name, b.ProductionYear, u.LastPlayedDate
        FROM UserData u
        JOIN BaseItems b ON u.ItemId = b.Id
        WHERE u.UserId = ?
          AND u.Played = 1
          AND b.Type = ?
          AND b.Path IS NOT NULL
          AND COALESCE(u.LastPlayedDate, '') > ?
        ORDER BY u.LastPlayedDate ASC
    """
    # Read-only: never create an empty DB at a wrong path or write to Jellyfin's DB.
    conn = sqlite3.connect(f"file:{JELLYFIN_DB_PATH}?mode=ro", uri=True)
    try:
        user_id = resolve_user_id(conn)
        return conn.execute(sql, (user_id, MOVIE_TYPE, to_db_timestamp(since_iso))).fetchall()
    finally:
        conn.close()


def format_watch_date(dt_str: str) -> str:
    if not dt_str:
        return ""
    try:
        dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return ""


def main() -> int:
    state = load_state()
    since = state.get("last_sync", "1970-01-01T00:00:00+00:00")
    synced_ids = set(state.get("synced_item_ids", []))

    log.info("letterboxd_sync: checking for watched since %s", since)

    try:
        rows = get_newly_watched(since)
    except Exception as exc:
        log.error("Failed to read Jellyfin DB: %s", exc)
        return 1

    new_rows = [(item_id, title, year, last_played)
                for item_id, title, year, last_played in rows
                if str(item_id) not in synced_ids]

    if not new_rows:
        log.info("No new watched movies since last sync.")
        return 0

    ensure_csv_header()
    now_iso = datetime.now(timezone.utc).isoformat()
    appended = []
    seen_title_year: set[tuple] = set()  # dedup within this run

    with open(EXPORT_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        for item_id, title, year, last_played in new_rows:
            dedup_key = (str(title).lower().strip(), str(year))
            if dedup_key in seen_title_year:
                log.warning("Skipping duplicate entry: %s (%s)", title, year)
                synced_ids.add(str(item_id))
                continue
            seen_title_year.add(dedup_key)
            watch_date = format_watch_date(last_played)
            writer.writerow([title, year or "", watch_date, "", ""])
            appended.append(f"{title} ({year})")
            synced_ids.add(str(item_id))
            log.info("Appended: %s (%s) watched %s", title, year, watch_date)

    state["last_sync"] = now_iso
    state["synced_item_ids"] = list(synced_ids)
    save_state(state)

    msg = (
        "\n".join(f"  · {m}" for m in appended[:10])
        + (f"\n  … y {len(appended) - 10} más" if len(appended) > 10 else "")
        + "\n\nLetterboxd → Settings → Import → Import from other services"
    )
    log.info(msg)
    send_ntfy(f"Letterboxd: {len(appended)} película{'s' if len(appended) != 1 else ''} para importar", msg, tags="bookmark,film_strip", priority="default")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
