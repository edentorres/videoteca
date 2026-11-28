# -*- coding: utf-8 -*-
"""Marks library books as read in Calibre-Web from Hardcover and Goodreads.

Goodreads has no usable API anymore (closed to new keys since 2020, the
shelf RSS feed 404s and shelf pages require login), so it comes in two ways:

  * Hardcover (automatic): the user's "Read" shelf, pulled with the same
    HARDCOVER_API_KEY the rating sync uses -- it's a per-user token, so `me`
    is the key's owner. Runs in the background every READ_SYNC_HOURS and on
    demand from the Bookflix home page. Goodreads history reaches it via
    Hardcover's Goodreads import.
  * Goodreads CSV (manual): the "Export Library" file, uploaded from the
    Bookflix home page.

Status is written to Calibre-Web's own per-user `book_read_link` table (the
same place the "mark as read" toggle writes), so the read badge, the home
read-progress bar and the Read/Unread filters all pick it up. Only ever marks
books as read -- never un-marks, so a manual toggle in Calibre-Web always
survives a sync.

Matching against metadata.db, in order: hardcover slug/id identifier, the
goodreads identifier, any ISBN, then normalized title + an author surname
(series suffixes and subtitles stripped).
"""
import csv
import io
import json
import math
import os
import re
import sqlite3
import threading
import time
import unicodedata

import requests
from flask import Blueprint, jsonify, request
from sqlalchemy import and_
from sqlalchemy.orm import selectinload

from . import calibre_db, config, constants, db, logger, ub
from .cw_login import current_user
from .usermanagement import user_login_required

log = logger.create()

read_sync = Blueprint('read_sync', __name__)

HARDCOVER_URL = "https://api.hardcover.app/v1/graphql"
HARDCOVER_STATUS_READ = 3
HARDCOVER_PLATFORM_GOODREADS = 1
HARDCOVER_PAGE_SIZE = 100
HARDCOVER_QUERY = """
query ReadShelf($offset: Int!, $limit: Int!) {
  me {
    user_books(where: {status_id: {_eq: %d}}, order_by: {id: asc},
               offset: $offset, limit: $limit) {
      book {
        id
        slug
        title
        contributions { author { name } }
        editions(limit: 60) { isbn_10 isbn_13 }
        book_mappings(where: {platform_id: {_eq: %d}}) { external_id }
      }
    }
  }
}
""" % (HARDCOVER_STATUS_READ, HARDCOVER_PLATFORM_GOODREADS)

_sync_lock = threading.Lock()


# ── normalization ───────────────────────────────────────────────────────────

def _ascii(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def _norm_title(title):
    t = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", title or "")  # "(Off-Campus #3)"
    t = re.split(r"[:—–]", t)[0]                               # subtitle
    return re.sub(r"[^a-z0-9]", "", _ascii(t))


def _surname(name):
    name = (name or "").replace("|", ",")
    if "," in name:  # "Lowry, Lois" (Goodreads "Author l-f", calibre author_sort)
        name = name.split(",")[0]
    words = re.findall(r"[a-z0-9]+", _ascii(name))
    return words[-1] if words else ""


def _clean_isbn(value):
    return re.sub(r"[^0-9xX]", "", value or "").lower()


# ── library index ───────────────────────────────────────────────────────────

class _Library:
    """Read-only snapshot of metadata.db identifiers/titles/authors."""

    def __init__(self):
        path = os.path.join(config.config_calibre_dir, "metadata.db")
        con = sqlite3.connect("file:{}?mode=ro".format(path), uri=True)
        try:
            self.by_id = {}
            for book, typ, val in con.execute("SELECT book, type, val FROM identifiers"):
                typ = (typ or "").lower()
                val = _clean_isbn(val) if typ == "isbn" else (val or "").strip().lower()
                if val:
                    self.by_id.setdefault((typ, val), book)
            surnames = {}
            for book, name in con.execute(
                    "SELECT l.book, a.name FROM books_authors_link l JOIN authors a ON a.id = l.author"):
                surnames.setdefault(book, set()).add(_surname(name))
            self.by_title = {}
            for book, title in con.execute("SELECT id, title FROM books"):
                self.by_title.setdefault(_norm_title(title), []).append((book, surnames.get(book, set())))
        finally:
            con.close()

    def match(self, keys, title, authors):
        for key in keys:
            book = self.by_id.get(key)
            if book:
                return book, key[0]
        wanted = {_surname(a) for a in authors if a} - {""}
        if not wanted:  # title alone is too loose to mark something read
            return None, None
        for book, have in self.by_title.get(_norm_title(title), []):
            if wanted & have:
                return book, "title"
        return None, None


# ── marking ─────────────────────────────────────────────────────────────────

def _mark_read(user_id, book_ids):
    """Set STATUS_FINISHED for book_ids; returns (newly_marked, already_read)."""
    session = ub.init_db_thread()
    newly, already = 0, 0
    try:
        existing = {
            rb.book_id: rb
            for rb in session.query(ub.ReadBook).filter(and_(ub.ReadBook.user_id == user_id,
                                                             ub.ReadBook.book_id.in_(list(book_ids))))
        }
        for book_id in book_ids:
            rb = existing.get(book_id)
            if rb and rb.read_status == ub.ReadBook.STATUS_FINISHED:
                already += 1
                continue
            if not rb:
                rb = ub.ReadBook(user_id=user_id, book_id=book_id)
                session.add(rb)
            rb.read_status = ub.ReadBook.STATUS_FINISHED
            # Same bookkeeping as helper.edit_book_read_status, so Kobo sync
            # never meets a read entry without a reading state.
            if not rb.kobo_reading_state:
                state = ub.KoboReadingState(user_id=user_id, book_id=book_id)
                state.current_bookmark = ub.KoboBookmark()
                state.statistics = ub.KoboStatistics()
                rb.kobo_reading_state = state
            newly += 1
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return newly, already


def _apply(source, user_id, items):
    """items: iterable of (keys, title, authors). Matches and marks them read."""
    library = _Library()
    matched, unmatched = {}, []
    total = 0
    for keys, title, authors in items:
        total += 1
        book, how = library.match(keys, title, authors)
        if book:
            matched.setdefault(book, how)
        else:
            unmatched.append(title)
    newly, already = _mark_read(user_id, matched) if matched else (0, 0)
    result = {
        "source": source,
        "read_in_source": total,
        "matched": len(matched),
        "newly_marked": newly,
        "already_read": already,
        "not_in_library": len(unmatched),
    }
    log.info("read-sync %s for user %s: %s", source, user_id, result)
    return result


# ── sources ─────────────────────────────────────────────────────────────────

def _hardcover_items():
    key = os.environ.get("HARDCOVER_API_KEY", "").strip()
    if not key:
        raise RuntimeError("HARDCOVER_API_KEY no está configurada en calibre-web")
    if not key.lower().startswith("bearer "):
        key = "Bearer " + key
    headers = {"Authorization": key, "Content-Type": "application/json",
               "User-Agent": "media-stack calibre-web read-sync"}
    offset = 0
    while True:
        resp = requests.post(HARDCOVER_URL, headers=headers, timeout=60, json={
            "query": HARDCOVER_QUERY,
            "variables": {"offset": offset, "limit": HARDCOVER_PAGE_SIZE},
        })
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("errors"):
            raise RuntimeError("Hardcover: {}".format(payload["errors"][0].get("message")))
        me = (payload.get("data") or {}).get("me") or []
        page = me[0]["user_books"] if me else []
        for user_book in page:
            book = user_book["book"]
            keys = [("hardcover", (book.get("slug") or "").lower()), ("hardcover", str(book["id"]))]
            keys += [("goodreads", str(m["external_id"]).lower()) for m in book.get("book_mappings") or []]
            keys += [("isbn", _clean_isbn(i)) for e in book.get("editions") or []
                     for i in (e.get("isbn_13"), e.get("isbn_10")) if i]
            authors = [c["author"]["name"] for c in book.get("contributions") or [] if c.get("author")]
            yield keys, book.get("title") or "", authors
        if len(page) < HARDCOVER_PAGE_SIZE:
            return
        offset += HARDCOVER_PAGE_SIZE


def _goodreads_csv_items(text):
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "Exclusive Shelf" not in reader.fieldnames:
        raise ValueError("No parece un export de Goodreads (falta la columna 'Exclusive Shelf')")
    for row in reader:
        if (row.get("Exclusive Shelf") or "").strip().lower() != "read":
            continue
        keys = [("goodreads", (row.get("Book Id") or "").strip().lower())]
        keys += [("isbn", _clean_isbn(row.get(col))) for col in ("ISBN13", "ISBN") if _clean_isbn(row.get(col))]
        authors = [row.get("Author") or ""]
        authors += [a for a in (row.get("Additional Authors") or "").split(",") if a.strip()]
        yield keys, row.get("Title") or "", authors


# ── "Porque leíste …" recommendations ───────────────────────────────────────
#
# Seeds: books on the Hardcover Read shelf the user rated >= 4, most recently
# read first. Candidates: library books with a hardcover identifier that the
# current Calibre-Web user hasn't read. Score = same author bonus + shared
# Hardcover genres/moods weighted by IDF over the library, so "Fiction" (on
# everything) counts for almost nothing and "Divorce" counts a lot.
#
# Hardcover data (seeds + every library book's tags) is cached in /config and
# refreshed together with the background sync, so the home page never waits
# on Hardcover except on the very first request.

TASTE_CACHE_PATH = os.environ.get("READ_SYNC_CACHE", "/config/read_sync_taste.json")
TASTE_MIN_RATING = 4
SAME_AUTHOR_BONUS = 4.0
MOOD_WEIGHT = 0.5
MIN_SCORE = 3.0
MIN_ROW_BOOKS = 4
_taste_lock = threading.Lock()

_SEEDS_QUERY = """
query Seeds($min: numeric!) {
  me {
    user_books(where: {status_id: {_eq: %d}, rating: {_gte: $min}},
               order_by: [{last_read_date: desc_nulls_last}, {id: desc}], limit: 60) {
      rating
      last_read_date
      book { id slug title contributions { author { name } } cached_tags }
    }
  }
}
""" % HARDCOVER_STATUS_READ

_BOOKS_QUERY = """
query LibraryBooks($slugs: [String!], $ids: [Int!]) {
  books(where: {_or: [{slug: {_in: $slugs}}, {id: {_in: $ids}}]}) {
    id slug contributions { author { name } } cached_tags
  }
}
"""


def _hardcover_post(query, variables):
    key = os.environ.get("HARDCOVER_API_KEY", "").strip()
    if not key:
        raise RuntimeError("HARDCOVER_API_KEY no está configurada en calibre-web")
    if not key.lower().startswith("bearer "):
        key = "Bearer " + key
    resp = requests.post(HARDCOVER_URL, timeout=60, json={"query": query, "variables": variables},
                         headers={"Authorization": key, "Content-Type": "application/json",
                                  "User-Agent": "media-stack calibre-web read-sync"})
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("errors"):
        raise RuntimeError("Hardcover: {}".format(payload["errors"][0].get("message")))
    return payload["data"]


def _features(book):
    tags = book.get("cached_tags") or {}
    if isinstance(tags, str):
        tags = json.loads(tags)

    def names(category):
        return sorted({(t.get("tag") or "").strip().lower() for t in tags.get(category) or []} - {""})

    def top(category, keep, share):
        # Ranked by votes, for Bookflix filters: a book is "funny" only if that
        # is one of its dominant moods, not because one reader tagged it so.
        ranked = sorted((t for t in tags.get(category) or [] if (t.get("tag") or "").strip()),
                        key=lambda t: -(t.get("count") or 0))
        if not ranked:
            return []
        floor = max(1, (ranked[0].get("count") or 0) * share)
        return [t["tag"].strip().lower() for t in ranked[:keep] if (t.get("count") or 0) >= floor]

    # Full normalized name, not surname: both sides come from Hardcover so the
    # spelling matches, and surnames alone conflate Kiley Reid with Taylor
    # Jenkins Reid.
    return {
        "authors": sorted({re.sub(r"[^a-z0-9]", "", _ascii(c["author"]["name"]))
                           for c in book.get("contributions") or [] if c.get("author")} - {""}),
        "genres": names("Genre"),
        "moods": names("Mood"),
        "genres_top": top("Genre", 4, 0.25),
        "moods_top": top("Mood", 3, 0.5),
    }


def _library_hardcover_refs():
    """{calibre book id: hardcover identifier value} straight from metadata.db."""
    path = os.path.join(config.config_calibre_dir, "metadata.db")
    con = sqlite3.connect("file:{}?mode=ro".format(path), uri=True)
    try:
        return {book: (val or "").strip().lower()
                for book, val in con.execute("SELECT book, val FROM identifiers WHERE lower(type) = 'hardcover'")
                if (val or "").strip()}
    finally:
        con.close()


def _refresh_taste_cache():
    seeds = []
    for user_book in _hardcover_post(_SEEDS_QUERY, {"min": TASTE_MIN_RATING})["me"][0]["user_books"]:
        book = user_book["book"]
        seeds.append(dict(_features(book), title=book.get("title") or "", rating=user_book.get("rating"),
                          slug=(book.get("slug") or "").lower(), hc_id=book["id"]))

    refs = sorted(set(_library_hardcover_refs().values()))
    library = {}
    for start in range(0, len(refs), 100):
        chunk = refs[start:start + 100]
        data = _hardcover_post(_BOOKS_QUERY, {
            "slugs": [r for r in chunk if not r.isdigit()],
            "ids": [int(r) for r in chunk if r.isdigit()],
        })
        for book in data["books"]:
            feats = _features(book)
            library[(book.get("slug") or "").lower()] = feats
            library[str(book["id"])] = feats
        time.sleep(0.3)

    cache = {"fetched_at": time.time(), "seeds": seeds, "library": library}
    tmp = TASTE_CACHE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cache, fh)
    os.replace(tmp, TASTE_CACHE_PATH)
    log.info("read-sync taste cache: %d seeds, %d library books", len(seeds), len(library) // 2)
    return cache


def _load_taste_cache():
    try:
        with open(TASTE_CACHE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        pass
    with _taste_lock:  # first request ever: build it now
        return _refresh_taste_cache()


def _recommend(user_id, rows_wanted, limit):
    cache = _load_taste_cache()
    refs = _library_hardcover_refs()
    read_ids = {rb.book_id for rb in ub.session.query(ub.ReadBook.book_id).filter(
        and_(ub.ReadBook.user_id == user_id, ub.ReadBook.read_status == ub.ReadBook.STATUS_FINISHED))}

    feats_by_book = {book: cache["library"].get(ref) for book, ref in refs.items()}
    feats_by_book = {b: f for b, f in feats_by_book.items() if f}
    n = max(len(feats_by_book), 1)
    df = {}
    for f in feats_by_book.values():
        for key in ["g:" + g for g in f["genres"]] + ["m:" + m for m in f["moods"]]:
            df[key] = df.get(key, 0) + 1
    idf = {k: math.log(n / v) for k, v in df.items()}

    candidates = {b: f for b, f in feats_by_book.items() if b not in read_ids}
    used, rows = set(), []
    for seed in cache["seeds"]:
        if len(rows) >= rows_wanted:
            break
        seed_refs = {seed["slug"], str(seed["hc_id"])}
        scored = []
        for book, f in candidates.items():
            if book in used or refs.get(book) in seed_refs:
                continue
            same_author = bool(set(seed["authors"]) & set(f["authors"]))
            genres = set(seed["genres"]) & set(f["genres"])
            moods = set(seed["moods"]) & set(f["moods"])
            score = (SAME_AUTHOR_BONUS if same_author else 0) \
                + sum(idf.get("g:" + g, 0) for g in genres) \
                + MOOD_WEIGHT * sum(idf.get("m:" + m, 0) for m in moods)
            if score >= MIN_SCORE:
                shared = sorted(genres, key=lambda g: -idf.get("g:" + g, 0))[:3] \
                    + sorted(moods, key=lambda m: -idf.get("m:" + m, 0))[:2]
                why = "Mismo autor" if same_author else "En común: " + ", ".join(shared)
                scored.append((score, book, why))
        scored.sort(reverse=True)
        picked = scored[:limit]
        if len(picked) < MIN_ROW_BOOKS:
            continue
        used.update(book for _, book, _ in picked)
        rows.append({"seed": {"title": seed["title"], "rating": seed["rating"]},
                     "books": [{"id": book, "why": why} for _, book, why in picked]})
    return rows


@read_sync.route("/library/because-you-read")
@user_login_required
def because_you_read():
    if current_user.is_anonymous:  # anon browsing lets Guest through user_login_required
        return jsonify({"rows": []})
    rows_wanted = min(int(request.args.get("rows", 2)), 4)
    limit = min(int(request.args.get("limit", 14)), 30)
    try:
        rows = _recommend(int(current_user.id), rows_wanted, limit)
    except Exception as exc:
        log.error("read-sync recommendations failed: %s", exc)
        return jsonify({"rows": [], "error": str(exc)})
    ids = {b["id"] for row in rows for b in row["books"]}
    if ids:
        books = {book.id: book for book in calibre_db.session.query(db.Books)
                 .options(selectinload(db.Books.authors))
                 .filter(db.Books.id.in_(ids))
                 .filter(calibre_db.common_filters(allow_show_archived=True))}
        for row in rows:
            row["books"] = [dict(b, title=books[b["id"]].title, read_status=False,
                                 authors=[{"name": a.name} for a in books[b["id"]].authors])
                            for b in row["books"] if b["id"] in books]
    return jsonify({"rows": rows})


# ── background job ──────────────────────────────────────────────────────────

def _background_user_id():
    """READ_SYNC_USER if set, else the first admin account."""
    session = ub.init_db_thread()
    try:
        name = os.environ.get("READ_SYNC_USER", "").strip()
        query = session.query(ub.User)
        if name:
            user = query.filter(ub.User.name == name).first()
        else:
            user = (query.filter(ub.User.role.op("&")(constants.ROLE_ADMIN) == constants.ROLE_ADMIN)
                    .order_by(ub.User.id).first())
        return user.id if user else None
    finally:
        session.close()


def _background_loop():
    hours = float(os.environ.get("READ_SYNC_HOURS", "24") or 24)
    time.sleep(90)  # let calibre-web finish booting / connect metadata.db
    while True:
        try:
            user_id = _background_user_id()
            if user_id is None:
                log.warning("read-sync: no user found (READ_SYNC_USER=%r)", os.environ.get("READ_SYNC_USER"))
            else:
                with _sync_lock:
                    _apply("hardcover", user_id, _hardcover_items())
        except Exception as exc:
            log.error("read-sync hardcover background run failed: %s", exc)
        try:
            with _taste_lock:
                _refresh_taste_cache()
        except Exception as exc:
            log.error("read-sync taste cache refresh failed: %s", exc)
        time.sleep(max(hours, 1) * 3600)


@read_sync.record_once
def _start_background(_state):
    if not os.environ.get("HARDCOVER_API_KEY", "").strip():
        log.info("read-sync: HARDCOVER_API_KEY not set, background Hardcover sync disabled")
        return
    threading.Thread(target=_background_loop, name="read-sync", daemon=True).start()


# ── endpoints (Bookflix home page) ──────────────────────────────────────────

@read_sync.route("/library/read-sync/hardcover", methods=["POST"])
@user_login_required
def sync_hardcover():
    if current_user.is_anonymous:
        return jsonify({"error": "Iniciá sesión para sincronizar"}), 403
    if not _sync_lock.acquire(blocking=False):
        return jsonify({"error": "Ya hay una sincronización en curso"}), 409
    try:
        return jsonify(_apply("hardcover", int(current_user.id), _hardcover_items()))
    except Exception as exc:
        log.error("read-sync hardcover failed: %s", exc)
        return jsonify({"error": str(exc)}), 502
    finally:
        _sync_lock.release()


@read_sync.route("/library/read-sync/goodreads", methods=["POST"])
@user_login_required
def import_goodreads():
    if current_user.is_anonymous:
        return jsonify({"error": "Iniciá sesión para importar"}), 403
    upload = request.files.get("file")
    if not upload:
        return jsonify({"error": "Falta el archivo CSV"}), 400
    try:
        text = upload.read().decode("utf-8-sig")
        with _sync_lock:
            return jsonify(_apply("goodreads", int(current_user.id), list(_goodreads_csv_items(text))))
    except (UnicodeDecodeError, ValueError, csv.Error) as exc:
        return jsonify({"error": str(exc)}), 400
