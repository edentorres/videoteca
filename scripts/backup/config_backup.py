#!/usr/bin/env python3
"""Nightly backup of the stack's app config to the data disk.

What it saves: everything under HOST_CONFIG_ROOT (the WSL distro that holds
every app's /config: Jellyfin
users + watch history, Calibre-Web read status, Audiobookshelf progress,
media-ops state...) plus the Calibre library's metadata.db. Before this, the
only copy of all that lived inside one WSL vhdx.

What it skips (regenerable, most of the size): Jellyfin image metadata /
cache / transcodes / extracted subtitles,
app logs (logs/, logs.db), and the apps' own
backup zips (redundant with this archive).

SQLite files are copied with sqlite3's online backup API -- a consistent
snapshot with the apps still running, never a raw copy of a live DB + -wal.
Every copied DB gets `PRAGMA quick_check` and the result goes in the
manifest. Each connection is opened, copied and closed immediately: on this
Docker Desktop bind mount a long-held read connection is enough to make
Calibre-Web throw "database is locked" (seen 2026-11-01).

Retention: newest BACKUP_KEEP_DAILY days + newest-per-ISO-week for
BACKUP_KEEP_WEEKLY weeks. Only files matching this script's own naming
pattern are ever deleted.

Usage: config_backup.py           -> loop, runs daily at BACKUP_HOUR (and on
                                     start if the newest archive is >24 h old)
       config_backup.py --once    -> one backup now, exit code 0/1
"""
import datetime as dt
import errno
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import time
import urllib.request

SRC = os.environ.get("BACKUP_SRC", "/src")
DEST = os.environ.get("BACKUP_DEST", "/backups")
HOUR = int(os.environ.get("BACKUP_HOUR", "4"))
KEEP_DAILY = int(os.environ.get("BACKUP_KEEP_DAILY", "7"))
KEEP_WEEKLY = int(os.environ.get("BACKUP_KEEP_WEEKLY", "4"))
# Extra standalone SQLite files: "src_path=archive_name;src2=name2"
EXTRA_DBS = [p.split("=", 1) for p in os.environ.get("BACKUP_EXTRA_DBS", "").split(";") if "=" in p]
STATUS_FILE = os.environ.get("BACKUP_STATUS_FILE", "/tmp/config_backup_status.json")

# Relative to SRC, fnmatch against the path and every parent directory.
EXCLUDE = [
    "config/jellyfin/cache", "config/jellyfin/data/metadata", "config/jellyfin/data/transcodes",
    "config/jellyfin/log", "config/jellyfin/data/data/transcodes",
    # 3 GB of subtitles/attachments Jellyfin extracts from the media files -- a cache it
    # rebuilds on demand (the first test run grew to 900 MB+ compressed with it).
    "config/jellyfin/data/data/subtitles", "config/jellyfin/data/data/attachments",
    "*/MediaCover", "*/logs", "*/log", "*/Backups", "*/logs.db*",
    "*/__pycache__", "*.pid", "*/.cache",
]
SQLITE_SIDECARS = ("-wal", "-shm", "-journal")
NAME_RE = re.compile(r"^config-(\d{8})-(\d{6})\.tar\.gz$")


def log(msg):
    print("[{}] [config-backup] {}".format(dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg), flush=True)


def notify(title, message):
    url, topic = os.environ.get("NTFY_URL", "").strip(), os.environ.get("NTFY_TOPIC", "").strip()
    if not url or not topic:
        return
    req = urllib.request.Request("{}/{}".format(url.rstrip("/"), topic), data=message.encode(),
                                 headers={"Title": title, "Priority": "high", "Tags": "warning"})
    token = os.environ.get("NTFY_TOKEN", "").strip()
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        urllib.request.urlopen(req, timeout=15)
    except Exception as exc:  # alerting must never break the backup
        log("ntfy failed: {}".format(exc))


def excluded(rel):
    parts = rel.split("/")
    prefixes = ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]
    return any(fnmatch.fnmatch(p, pat) for p in prefixes for pat in EXCLUDE)


def is_sqlite(path):
    try:
        with open(path, "rb") as fh:
            return fh.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False


def snapshot_sqlite(src_path, tmpdir):
    """Online-backup src_path into tmpdir; returns (copy_path, quick_check)."""
    dst_path = os.path.join(tmpdir, "snap.db")
    last_exc = None
    for attempt in range(5):
        if os.path.exists(dst_path):
            os.remove(dst_path)
        try:
            src = sqlite3.connect("file:{}?mode=ro".format(src_path), uri=True, timeout=30)
            try:
                dst = sqlite3.connect(dst_path)
                try:
                    src.backup(dst)
                finally:
                    dst.close()
            finally:
                src.close()
            check = sqlite3.connect(dst_path)
            try:
                result = check.execute("PRAGMA quick_check").fetchone()[0]
            finally:
                check.close()
            return dst_path, result
        except sqlite3.OperationalError as exc:  # "database is locked" -> back off and retry
            last_exc = exc
            time.sleep(5 * (attempt + 1))
    raise last_exc


TRANSIENT_ERRNOS = {errno.ENOMEM, errno.EIO, errno.EAGAIN}


def copy_local(path, tmpdir):
    """Copy a source file to container-local disk, retrying transient errors.

    Reads from /src go through Docker Desktop's file sharing, which threw
    ENOMEM mid-read on the first real run (2026-11-01). Feeding tarfile
    straight from the share meant a failed read left a half-written member
    and a corrupt .tar.gz -- a local copy means the tar only ever sees
    complete files."""
    local = os.path.join(tmpdir, "file.bin")
    for attempt in range(5):
        try:
            shutil.copy2(path, local)
            return local
        except OSError as exc:
            if exc.errno not in TRANSIENT_ERRNOS or attempt == 4:
                raise
            time.sleep(2 * (attempt + 1))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_archive(path):
    """Read every member end to end: catches truncated/corrupt gzip streams."""
    count = 0
    with tarfile.open(path, "r:gz") as tar:
        for member in tar:
            if member.isfile():
                fh = tar.extractfile(member)
                while fh.read(1 << 20):
                    pass
            count += 1
    return count


def publish(local_archive, final):
    """Copy the verified archive to DEST and prove the copy is byte-identical.

    The first run wrote straight to the D: share and produced a .tar.gz that
    gzip -t rejected ("invalid block type") -- so the write is never trusted:
    it is read back and compared by SHA-256, and retried on mismatch."""
    want = sha256(local_archive)
    partial = final + ".partial"
    for attempt in range(3):
        shutil.copyfile(local_archive, partial)
        if sha256(partial) == want:
            os.replace(partial, final)
            return want
        log("published copy checksum mismatch (attempt {}), retrying".format(attempt + 1))
        time.sleep(10)
    os.remove(partial)
    raise RuntimeError("copy to {} kept failing checksum verification".format(DEST))


def run_backup():
    started = time.time()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    final = os.path.join(DEST, "config-{}.tar.gz".format(stamp))
    manifest = {"started": stamp, "files": 0, "bytes_in": 0, "databases": {}, "errors": []}

    workdir = tempfile.mkdtemp(prefix="config-backup-", dir=os.environ.get("BACKUP_WORK_DIR", "/tmp"))
    local_archive = os.path.join(workdir, "archive.tar.gz")
    try:
        _build_archive(local_archive, workdir, manifest, started)
        manifest["verified_members"] = verify_archive(local_archive)
        manifest["sha256"] = publish(local_archive, final)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    with open(final.replace(".tar.gz", ".manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    manifest["archive"] = os.path.basename(final)
    manifest["archive_bytes"] = os.path.getsize(final)
    return manifest


def _build_archive(archive_path, workdir, manifest, started):
    tmpdir = os.path.join(workdir, "scratch")
    os.makedirs(tmpdir)
    with tarfile.open(archive_path, "w:gz", compresslevel=6) as tar:
        def add_db(src_path, arcname):
            try:
                copy, check = snapshot_sqlite(src_path, tmpdir)
                tar.add(copy, arcname=arcname)
                manifest["databases"][arcname] = {"bytes": os.path.getsize(copy), "quick_check": check}
                manifest["bytes_in"] += os.path.getsize(copy)
                if check != "ok":
                    manifest["errors"].append("{}: quick_check={}".format(arcname, check))
            except Exception as exc:
                manifest["errors"].append("{}: {}".format(arcname, exc))

        for root, dirs, files in os.walk(SRC):
            rel_root = os.path.relpath(root, SRC).replace(os.sep, "/")
            rel_root = "" if rel_root == "." else rel_root
            dirs[:] = sorted(d for d in dirs if not excluded("/".join(filter(None, [rel_root, d]))))
            names = set(files)
            for name in sorted(files):
                rel = "/".join(filter(None, [rel_root, name]))
                path = os.path.join(root, name)
                if excluded(rel) or not os.path.isfile(path) or os.path.islink(path):
                    continue
                # -wal/-shm/-journal are folded into the snapshot of their DB
                if name.endswith(SQLITE_SIDECARS) and name.rsplit("-", 1)[0] in names:
                    continue
                if is_sqlite(path):
                    add_db(path, rel)
                else:
                    try:
                        local = copy_local(path, tmpdir)
                        tar.add(local, arcname=rel, recursive=False)
                        manifest["bytes_in"] += os.path.getsize(local)
                        os.remove(local)
                    except OSError as exc:  # vanished / rotated mid-walk, or kept failing
                        manifest["errors"].append("{}: {}".format(rel, exc))
                manifest["files"] += 1

        for src_path, arcname in EXTRA_DBS:
            add_db(src_path.strip(), "extra/" + arcname.strip())
            manifest["files"] += 1

        manifest["seconds"] = round(time.time() - started, 1)
        data = json.dumps(manifest, indent=2).encode()
        info = tarfile.TarInfo("MANIFEST.json")
        info.size, info.mtime = len(data), int(time.time())
        tar.addfile(info, io.BytesIO(data))


def prune():
    backups = []
    for name in os.listdir(DEST):
        m = NAME_RE.match(name)
        if m:
            backups.append((dt.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S"), name))
    backups.sort(reverse=True)
    keep, days, weeks = set(), [], []
    for when, name in backups:  # newest first
        day, week = when.date(), when.isocalendar()[:2]
        if day not in days and len(days) < KEEP_DAILY:
            days.append(day)
            keep.add(name)
        if week not in weeks and len(weeks) < KEEP_WEEKLY:
            weeks.append(week)
            keep.add(name)
    for _, name in backups:
        if name not in keep:
            for victim in (name, name.replace(".tar.gz", ".manifest.json")):
                path = os.path.join(DEST, victim)
                if os.path.exists(path):
                    os.remove(path)
            log("pruned {}".format(name))
    # Leftovers from a crash mid-write
    for name in os.listdir(DEST):
        if name.endswith(".tar.gz.partial") and time.time() - os.path.getmtime(os.path.join(DEST, name)) > 6 * 3600:
            os.remove(os.path.join(DEST, name))


def newest_age_hours():
    stamps = [os.path.getmtime(os.path.join(DEST, n)) for n in os.listdir(DEST) if NAME_RE.match(n)]
    return (time.time() - max(stamps)) / 3600 if stamps else None


def write_status(ok, detail):
    with open(STATUS_FILE, "w", encoding="utf-8") as fh:
        json.dump({"ok": ok, "at": time.time(), "detail": detail}, fh)


def once():
    log("backup starting: {} -> {}".format(SRC, DEST))
    try:
        result = run_backup()
        prune()
    except Exception as exc:
        log("backup FAILED: {}".format(exc))
        write_status(False, str(exc))
        notify("Backup de config FALLÓ", str(exc))
        return False
    summary = "{} — {} archivos, {} DBs, {:.0f} MB → {:.0f} MB en {}s".format(
        result["archive"], result["files"], len(result["databases"]), result["bytes_in"] / 1e6,
        result["archive_bytes"] / 1e6, result["seconds"])
    if result["errors"]:
        log("backup finished WITH ERRORS: {} | {}".format(summary, "; ".join(result["errors"][:10])))
        write_status(False, result["errors"][:10])
        notify("Backup de config con errores", "\n".join(result["errors"][:10]))
        return False
    log("backup ok: " + summary)
    write_status(True, summary)
    return True


def seconds_until_next_run():
    now = dt.datetime.now()
    target = now.replace(hour=HOUR, minute=0, second=0, microsecond=0)
    if target <= now:
        target += dt.timedelta(days=1)
    return (target - now).total_seconds()


def main():
    os.makedirs(DEST, exist_ok=True)
    if "--once" in sys.argv:
        sys.exit(0 if once() else 1)
    age = newest_age_hours()
    if age is None or age > 24:
        once()
    else:
        write_status(True, "newest archive is {:.1f} h old".format(age))
    while True:
        wait = seconds_until_next_run()
        log("next backup in {:.1f} h".format(wait / 3600))
        time.sleep(wait)
        once()


if __name__ == "__main__":
    main()
