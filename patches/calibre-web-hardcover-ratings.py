# -*- coding: utf-8 -*-
"""Hardcover top-rated books row, plus small Bookflix home-page AJAX stats.

Ratings live in the `hardcover_rating` / `hardcover_ratings_count` calibre
custom columns, kept in sync by
scripts/media/calibre_hardcover_rating_sync.py. Sorting a "top rated" row
needs every book's rating available up front, which is why this reads a
synced column instead of hitting the Hardcover API live per request.

The read-progress endpoint below has nothing to do with Hardcover — it's
bolted onto this blueprint (rather than a new file) because it's already
registered and mounted, and a one-route stat doesn't justify wiring another
patch file into compose/books.yaml + main.py.
"""
import unicodedata

from sqlalchemy import and_, func
from sqlalchemy.orm import selectinload

from flask import Blueprint, jsonify, request, Response

from . import calibre_db, db, ub, logger
from .cw_login import current_user
from .usermanagement import login_required_if_no_ano

log = logger.create()

hardcover = Blueprint('hardcover', __name__)


# ── "Tenemos el audiolibro" badge ─────────────────────────────────────────
# The audiobook library (layout: <Author>/<Title>/) is mounted
# read-only at AUDIOBOOKS_DIR. A Calibre book "has audio" when some author's
# surname + the title before any ':'/'(' subtitle match a folder there.
# Rescanned at most every 5 min (~350 dirs, a few ms).
import os as _aos
import re as _are
import time as _atime

_AUDIOBOOKS_DIR = _aos.environ.get("AUDIOBOOKS_DIR", "/audiobooks")
_audio_index = {"at": 0.0, "keys": frozenset()}


def _audio_norm(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", (s or "").lower())
                if not unicodedata.combining(c))
    s = s.replace("'", "").replace("’", "")
    return " ".join(_are.sub(r"[^a-z0-9]+", " ", s).split())


def _audio_title(t):
    return _audio_norm(_are.split(r"\s*[:(\[]", t or "", maxsplit=1)[0])


def _audio_surname(name):
    # Calibre may store "Last, First"; folders are "First Last".
    name = name or ""
    if "," in name:
        name = name.split(",", 1)[0]
    else:
        name = name.split(" ")[-1] if name.strip() else ""
    return _audio_norm(name).split(" ")[-1] if _audio_norm(name) else ""


def _audio_keys():
    now = _atime.time()
    if now - _audio_index["at"] < 300:
        return _audio_index["keys"]
    keys = set()
    try:
        for author in _aos.listdir(_AUDIOBOOKS_DIR):
            adir = _aos.path.join(_AUDIOBOOKS_DIR, author)
            if not _aos.path.isdir(adir):
                continue
            sur = _audio_surname(author)
            for title in _aos.listdir(adir):
                if _aos.path.isdir(_aos.path.join(adir, title)):
                    keys.add((sur, _audio_title(title)))
    except OSError as e:
        log.debug("audiobook index: %s", e)
        keys = set(_audio_index["keys"])  # keep the last good index
    _audio_index.update(at=now, keys=frozenset(keys))
    return _audio_index["keys"]


def _has_audio(book, keys=None):
    keys = _audio_keys() if keys is None else keys
    if not keys:
        return False
    t = _audio_title(book.title)
    if not t:
        return False
    # Folders can't hold ':' so "Land: A Novel" lands as "Land A Novel":
    # accept a folder title that starts with the Calibre title at a word boundary.
    for a in book.authors:
        sur = _audio_surname(a.name.replace("|", ","))
        if (sur, t) in keys:
            return True
        if any(k[0] == sur and k[1].startswith(t + " ") for k in keys):
            return True
    return False


def _cover_version(book):
    """Cache-busting token for /cover/<id>/<res>?c=<v>. Same idea as
    Calibre-Web's own `last_modified` template filter; the cover refresh
    service bumps books.last_modified whenever it swaps a cover."""
    try:
        return int(book.last_modified.timestamp())
    except Exception:
        return 0


_THUMB_RES = {"sm": 1, "md": 2, "lg": 4}
_thumb_regen_queued = {}


@hardcover.before_app_request
def _fresh_cover_thumbnails():
    """Never serve a thumbnail older than its book's cover.

    Calibre-Web only regenerates stale thumbnails in its nightly task, so a
    cover fixed during the day (calibre-cover-refresh, or by hand) kept
    showing the old image until the next morning. When the cached thumbnail
    predates book.last_modified, serve the full cover for now (no-cache, so
    it isn't stored under the new ?c= version) and queue Calibre-Web's own
    per-book regeneration; the next request gets the fresh thumbnail.
    """
    parts = request.path.split("/")
    if len(parts) != 4 or parts[1] != "cover" or parts[3] not in _THUMB_RES or not parts[2].isdigit():
        return None
    try:
        from . import helper
        from .constants import THUMBNAIL_TYPE_COVER
        book = calibre_db.get_filtered_book(int(parts[2]), allow_show_archived=True)
        if not book or not book.has_cover or not book.last_modified:
            return None
        thumb = (ub.session.query(ub.Thumbnail)
                 .filter(ub.Thumbnail.type == THUMBNAIL_TYPE_COVER,
                         ub.Thumbnail.entity_id == book.id,
                         ub.Thumbnail.resolution == _THUMB_RES[parts[3]])
                 .first())
        if not thumb or not thumb.generated_at:
            return None
        if book.last_modified.replace(tzinfo=None) <= thumb.generated_at.replace(tzinfo=None):
            return None
        now = _time.time()
        if now - _thumb_regen_queued.get(book.id, 0) > 300:
            _thumb_regen_queued[book.id] = now
            helper.replace_cover_thumbnail_cache(book.id)
            log.info("stale cover thumbnails for book %s: regeneration queued", book.id)
        resp = helper.get_book_cover(book.id, None)
        resp.headers["Cache-Control"] = "no-cache"
        resp.headers["X-Bookflix-Cover"] = "stale-thumb-fallback"
        return resp
    except Exception as exc:  # never break covers over this
        log.error("fresh-thumbnail check failed for %s: %s", request.path, exc)
        return None


@hardcover.after_app_request
def _cache_versioned_covers(response):
    """Calibre-Web sends covers with Cache-Control: no-cache, so the phone
    re-requests every thumbnail on every page (service workers — and with
    them the SW cover cache — are off over plain-HTTP LAN access). A cover
    URL carrying ?c=<last_modified> changes whenever the cover does, so it
    is safe to cache for good."""
    if (request.path.startswith("/cover/") and request.args.get("c")
            and response.status_code == 200
            and "X-Bookflix-Cover" not in response.headers):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif (request.path.startswith("/static/") and response.status_code in (200, 304)
            and not request.path.endswith("/sw.js")):
        # Calibre-Web sends every static file with no-cache, so each app launch
        # re-validated ~15 files one by one before first paint. Our patched
        # assets carry ?v=N (bumped on change) and are immutable; stock
        # Calibre-Web assets only change with an image upgrade, so a week.
        response.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if request.args.get("v")
                                             else "public, max-age=604800")
    return response


def _rating_column_ids():
    cols = {
        row.label: row.id
        for row in calibre_db.session.query(db.CustomColumns)
        .filter(db.CustomColumns.label.in_(["hardcover_rating", "hardcover_ratings_count"]))
        .all()
    }
    return cols.get("hardcover_rating"), cols.get("hardcover_ratings_count")


@hardcover.route("/hardcover/top")
@login_required_if_no_ano
def top_rated():
    limit = min(int(request.args.get("limit", 20)), 60)
    rating_col_id, count_col_id = _rating_column_ids()
    if not rating_col_id or not count_col_id:
        # Custom columns not created yet (calibredb add_custom_column) or no
        # book synced so far — empty row, nothing to sort.
        return jsonify({"rows": []})

    rating_cls = db.cc_classes[rating_col_id]
    count_cls = db.cc_classes[count_col_id]

    query = (
        calibre_db.session.query(db.Books, rating_cls.value, count_cls.value, ub.ReadBook.read_status)
        .select_from(db.Books)
        .join(rating_cls, rating_cls.book == db.Books.id)
        .outerjoin(count_cls, count_cls.book == db.Books.id)
        .outerjoin(ub.ReadBook, and_(ub.ReadBook.book_id == db.Books.id,
                                     ub.ReadBook.user_id == int(current_user.id)))
        .filter(calibre_db.common_filters(allow_show_archived=True))
        .options(selectinload(db.Books.authors))
        .order_by(rating_cls.value.desc())
        .limit(limit)
    )

    rows = [
        {
            "id": book.id,
            "title": book.title,
            "authors": [{"name": a.name} for a in book.authors],
            "rating": rating_value,
            "ratings_count": count_value or 0,
            "read_status": read_status == ub.ReadBook.STATUS_FINISHED,
            "audio": _has_audio(book),
            "v": _cover_version(book),
        }
        for book, rating_value, count_value, read_status in query.all()
    ]
    return jsonify({"rows": rows})


@hardcover.route("/library/rows")
@login_required_if_no_ano
def home_rows():
    """Lightweight book list for the Bookflix home carousels.

    /ajax/listbooks serializes every relationship of every book lazily and
    costs ~0.17 s/book on this stack while blocking the single gevent worker
    (60 books = ~14 s of a frozen Calibre-Web). The carousels only need id,
    title, authors and read status: one query with authors batch-loaded.
    """
    limit = min(int(request.args.get("limit", 20)), 60)
    sort = request.args.get("sort", "timestamp")
    unread = request.args.get("unread") == "1"

    query = (
        calibre_db.session.query(db.Books, ub.ReadBook.read_status)
        .select_from(db.Books)
        .outerjoin(ub.ReadBook, and_(ub.ReadBook.book_id == db.Books.id,
                                     ub.ReadBook.user_id == int(current_user.id)))
        .filter(calibre_db.common_filters(allow_show_archived=True))
        .options(selectinload(db.Books.authors))
    )
    if unread:
        query = query.filter(func.coalesce(ub.ReadBook.read_status, 0) != ub.ReadBook.STATUS_FINISHED)
    query = query.order_by(func.random() if sort == "random" else db.Books.timestamp.desc())

    rows = [
        {
            "id": book.id,
            "title": book.title,
            "authors": [{"name": a.name} for a in book.authors],
            "read_status": read_status == ub.ReadBook.STATUS_FINISHED,
            "audio": _has_audio(book),
            "v": _cover_version(book),
        }
        for book, read_status in query.limit(limit).all()
    ]
    return jsonify({"rows": rows})


@hardcover.route("/library/series")
@login_required_if_no_ano
def home_series():
    """Series for the COLECCIONES carousel: id, name, book count and the
    lowest-index book (its cover stands in for the series). Replaces the
    /opds/series fetch (404 here) whose fallback pulled 300 books through
    /ajax/listbooks (~50 s with Calibre-Web frozen) on every home load."""
    limit = min(int(request.args.get("limit", 10)), 40)
    books_in_series = (
        calibre_db.session.query(db.Series.id, db.Series.name, db.Books.id, db.Books.series_index)
        .join(db.books_series_link, db.books_series_link.c.series == db.Series.id)
        .join(db.Books, db.books_series_link.c.book == db.Books.id)
        .filter(calibre_db.common_filters(allow_show_archived=True))
        .all()
    )
    series = {}
    for series_id, name, book_id, index in books_in_series:
        s = series.setdefault(series_id, {"id": series_id, "title": name, "count": 0,
                                          "book_id": book_id, "_index": index})
        s["count"] += 1
        if (index or 0) < (s["_index"] or 0):
            s["book_id"], s["_index"] = book_id, index
    rows = sorted(series.values(), key=lambda s: (-s["count"], s["title"]))[:limit]
    for s in rows:
        s.pop("_index")
    return jsonify({"rows": rows})


@hardcover.route("/library/read-progress")
@login_required_if_no_ano
def read_progress():
    total = calibre_db.session.query(db.Books).filter(
        calibre_db.common_filters(allow_show_archived=True)).count()

    read = (
        calibre_db.session.query(db.Books)
        .join(ub.ReadBook, and_(ub.ReadBook.book_id == db.Books.id,
                                 ub.ReadBook.user_id == int(current_user.id)))
        .filter(ub.ReadBook.read_status == ub.ReadBook.STATUS_FINISHED)
        .filter(calibre_db.common_filters(allow_show_archived=True))
        .count()
    )

    percent = round((read / total) * 100) if total else 0
    return jsonify({"total": total, "read": read, "percent": percent})


def _fold(s):
    """Lowercase + strip accents, so 'garcia' finds 'García'."""
    return "".join(c for c in unicodedata.normalize("NFKD", (s or "").lower())
                   if not unicodedata.combining(c))


def _read_books_query():
    return (
        calibre_db.session.query(db.Books, ub.ReadBook.read_status)
        .select_from(db.Books)
        .outerjoin(ub.ReadBook, and_(ub.ReadBook.book_id == db.Books.id,
                                     ub.ReadBook.user_id == int(current_user.id)))
        .filter(calibre_db.common_filters(allow_show_archived=True))
        .options(selectinload(db.Books.authors), selectinload(db.Books.series))
    )


def _book_json(book, read_status):
    return {
        "id": book.id,
        "title": book.title,
        "authors": [{"name": a.name} for a in book.authors],
        "series": book.series[0].name if book.series else None,
        "series_index": book.series_index if book.series else None,
        "read_status": read_status == ub.ReadBook.STATUS_FINISHED,
        "audio": _has_audio(book),
        "v": _cover_version(book),
    }


# Instant search for the Bookflix search sheet. The whole library is a few
# hundred books, so matching happens in Python over one lightweight query:
# accent-insensitive (SQLite's LIKE isn't) and every word must hit the
# title, an author or the series. ~10 ms here vs a full /search page render.
@hardcover.route("/library/search")
@login_required_if_no_ano
def instant_search():
    words = _fold(request.args.get("q", "")).split()
    limit = min(int(request.args.get("limit", 24)), 60)
    if not words:
        return jsonify({"books": [], "authors": [], "series": []})

    books, authors, series = [], {}, {}
    for book, read_status in _read_books_query().order_by(db.Books.timestamp.desc()).all():
        title = _fold(book.title)
        names = [(a.id, a.name, _fold(a.name)) for a in book.authors]
        ser = book.series[0] if book.series else None
        hay = " ".join([title] + [n for _, _, n in names] + ([_fold(ser.name)] if ser else []))
        if not all(w in hay for w in words):
            continue
        # title hits rank above author/series-only hits
        score = (0 if all(w in title for w in words) else 1, 0 if title.startswith(words[0]) else 1)
        books.append((score, book, read_status))
        for aid, name, folded in names:
            if all(w in folded for w in words):
                a = authors.setdefault(aid, {"id": aid, "name": name.replace("|", ","), "count": 0})
                a["count"] += 1
        if ser and all(w in _fold(ser.name) for w in words):
            s = series.setdefault(ser.id, {"id": ser.id, "name": ser.name, "count": 0, "book_id": book.id})
            s["count"] += 1
    books.sort(key=lambda t: t[0])
    return jsonify({
        "total": len(books),
        "books": [_book_json(b, rs) for _, b, rs in books[:limit]],
        "authors": sorted(authors.values(), key=lambda a: -a["count"])[:6],
        "series": sorted(series.values(), key=lambda s: -s["count"])[:6],
    })


# "Más de la saga" / "Más de <autor>" rows on the book page.
@hardcover.route("/library/related")
@login_required_if_no_ano
def related_books():
    book_id = int(request.args.get("book_id", 0))
    book = calibre_db.session.query(db.Books).filter(db.Books.id == book_id).first()
    if not book:
        return jsonify({"series": None, "authors": []})

    out = {"series": None, "authors": []}
    if book.series:
        ser = book.series[0]
        rows = (_read_books_query()
                .join(db.books_series_link, db.books_series_link.c.book == db.Books.id)
                .filter(db.books_series_link.c.series == ser.id)
                .order_by(db.Books.series_index).all())
        if len(rows) > 1:
            out["series"] = {"id": ser.id, "name": ser.name, "current": book.id,
                             "books": [_book_json(b, rs) for b, rs in rows]}

    in_series = {b["id"] for b in (out["series"] or {}).get("books", [])}
    for author in book.authors[:2]:
        rows = (_read_books_query()
                .join(db.books_authors_link, db.books_authors_link.c.book == db.Books.id)
                .filter(db.books_authors_link.c.author == author.id)
                .filter(db.Books.id != book.id)
                .order_by(db.Books.pubdate.desc()).limit(20).all())
        books = [_book_json(b, rs) for b, rs in rows if b.id not in in_series]
        if books:
            out["authors"].append({"id": author.id, "name": author.name.replace("|", ","), "books": books})
    return jsonify(out)


# Web app manifest: makes "Add to Home Screen" install Bookflix as a proper
# standalone app (name, icon, dark splash) instead of relying only on the
# legacy apple-mobile-web-app-* meta tags.
@hardcover.route("/manifest.webmanifest")
def web_manifest():
    import json
    body = {
        "name": "Bookflix", "short_name": "Bookflix", "start_url": "/", "scope": "/",
        "display": "standalone", "background_color": "#111111", "theme_color": "#111111",
        "icons": [{"src": "/static/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"}],
    }
    return Response(json.dumps(body), mimetype="application/manifest+json")


# Every title in the library for the "Copiar todos los títulos" button.
# /ajax/listbooks serialises each book in full (~0.17 s/book) and blocks the
# single gevent worker for a minute on a ~300-book library; this is one
# column-only query.
@hardcover.route("/library/titles")
@login_required_if_no_ano
def all_titles():
    titles = [
        t for (t,) in calibre_db.session.query(db.Books.title)
        .filter(calibre_db.common_filters(allow_show_archived=True))
        .order_by(db.Books.sort)
        if t
    ]
    return jsonify({"titles": titles})


# ── Bookflix library explorer ─────────────────────────────────────────────
# One JSON with every book and its facets; the explorer filters/sorts all of
# it client-side, so every chip tap is instant (no page reload) and can be
# animated. ~375 books ≈ 60 KB uncompressed.
#
# Genres/moods come from Hardcover via read-sync's taste cache (refreshed
# daily). `genres_top`/`moods_top` are the vote-ranked dominant tags; older
# caches only have the full sets, which are noisier but still usable.
# Raw Hardcover genres are folded into a handful of Spanish buckets that are
# actually useful to browse a personal library by.
import json as _json
import os as _os
import time as _time

_TASTE_CACHE = _os.environ.get("READ_SYNC_CACHE", "/config/read_sync_taste.json")

_GENRE_BUCKETS = [
    ("romance", ("romance", "contemporary romance", "romantic comedy", "love stories", "romantic suspense",
                 "romcom", "rom-com", "new adult")),
    ("thriller", ("thriller", "thrillers", "thriller & suspense", "suspense", "mystery/thriller",
                  "psychological", "psychological thriller", "psychological fiction", "domestic thriller")),
    ("misterio", ("mystery", "mystery & detective", "crime", "murder", "detective", "whodunit", "cozy mystery")),
    ("literaria", ("literary fiction", "literary", "literature & fiction", "literature", "classics",
                   "contemporary fiction", "women's fiction", "family life", "domestic fiction",
                   "ficción", "novela literaria", "relatos", "short stories")),
    ("juvenil", ("young adult", "young adult fiction", "juvenile fiction", "teen", "coming of age")),
    ("terror", ("horror", "gothic", "ghost stories")),
    ("lgbtq", ("lgbtq", "lgbt", "lgbtq+", "queer", "gay", "lesbian")),
    ("fantasia", ("fantasy", "paranormal", "magical realism", "science fiction & fantasy", "romantasy",
                  "urban fantasy", "fairy tales")),
    ("scifi", ("science fiction", "dystopian", "dystopia", "speculative fiction")),
    ("historica", ("historical fiction", "historical")),
    ("noficcion", ("biography", "memoir", "history", "juvenile nonfiction", "nonfiction", "non-fiction",
                   "self help", "self-help", "biography & memoir", "biography & autobiography", "essays")),
    ("manualidades", ("crafts", "embroidery", "crochet", "sewing", "knitting", "calligraphy",
                      "crafts & hobbies", "needlework")),
]
_GENRE_OF = {raw: key for key, raws in _GENRE_BUCKETS for raw in raws}

_MOOD_BUCKETS = {
    "emotional": "emotivo", "sad": "emotivo", "moving": "emotivo",
    "dark": "oscuro",
    "tense": "tenso", "suspenseful": "tenso", "gripping": "tenso", "fast-paced": "tenso",
    "funny": "divertido", "lighthearted": "divertido",
    "hopeful": "esperanzador", "inspiring": "esperanzador",
    "reflective": "reflexivo", "challenging": "reflexivo",
    "relaxing": "relajante",
    "mysterious": "intrigante", "adventurous": "intrigante",
}

_catalog_cache = {"key": None, "body": None}


def _taste_library():
    try:
        st = _os.stat(_TASTE_CACHE)
        with open(_TASTE_CACHE, encoding="utf-8") as fh:
            return st.st_mtime, _json.load(fh).get("library") or {}
    except (OSError, ValueError):
        return 0, {}


def _custom_values(label):
    col = calibre_db.session.query(db.CustomColumns).filter(db.CustomColumns.label == label).first()
    if not col or col.id not in db.cc_classes:
        return {}
    cls = db.cc_classes[col.id]
    return dict(calibre_db.session.query(cls.book, cls.value).all())


@hardcover.route("/library/catalog")
@login_required_if_no_ano
def library_catalog():
    books = (
        calibre_db.session.query(db.Books)
        .filter(calibre_db.common_filters(allow_show_archived=True))
        .options(selectinload(db.Books.authors), selectinload(db.Books.series),
                 selectinload(db.Books.languages), selectinload(db.Books.tags),
                 selectinload(db.Books.identifiers))
        .all()
    )
    # Read = finished by anyone in the household. The phone browses as the
    # anonymous Guest, whose own read list is always empty, so per-user status
    # made "Sin leer"/"Leídos" silently do nothing there.
    read_ids = {b for (b,) in ub.session.query(ub.ReadBook.book_id)
                .filter(ub.ReadBook.read_status == ub.ReadBook.STATUS_FINISHED)}
    taste_mtime, taste = _taste_library()
    audio_keys = _audio_keys()

    key = (len(books), max((_cover_version(b) for b in books), default=0),
           hash(frozenset(read_ids)), taste_mtime, hash(audio_keys))
    if _catalog_cache["key"] == key:
        body = _catalog_cache["body"]
    else:
        ratings = _custom_values("hardcover_rating")
        counts = _custom_values("hardcover_ratings_count")
        pages = _custom_values("hardcover_pages")

        first_in_series = {}
        for b in books:
            if b.series:
                sid = b.series[0].id
                if sid not in first_in_series or (b.series_index or 0) < first_in_series[sid][0]:
                    first_in_series[sid] = (b.series_index or 0, b.id)
        first_ids = {bid for _, bid in first_in_series.values()}

        out = []
        for b in books:
            ref = next((i.val.strip().lower() for i in b.identifiers
                        if (i.type or "").lower() == "hardcover" and i.val), None)
            feats = taste.get(ref) or {} if ref else {}
            raw_genres = feats.get("genres_top") or feats.get("genres") or []
            raw_genres = list(raw_genres) + [t.name.strip().lower() for t in b.tags]
            genres = sorted({_GENRE_OF[g] for g in raw_genres if g in _GENRE_OF})
            # Only vote-dominant moods: the full lists tag nearly every book "emotional".
            raw_moods = feats.get("moods_top") or []
            moods = sorted({_MOOD_BUCKETS[m] for m in raw_moods if m in _MOOD_BUCKETS})
            pub = b.pubdate.year if b.pubdate and b.pubdate.year > 101 else None
            out.append({
                "id": b.id,
                "t": b.title,
                "a": [a.name.replace("|", ",") for a in b.authors],
                "s": b.series[0].name if b.series else None,
                "i": b.series_index if b.series else None,
                "f": 1 if (not b.series or b.id in first_ids) else 0,
                "l": b.languages[0].lang_code if b.languages else None,
                "r": round(ratings[b.id], 2) if ratings.get(b.id) else None,
                "rc": counts.get(b.id) or 0,
                "p": pages.get(b.id) or None,
                "ts": int(b.timestamp.timestamp()) if b.timestamp else 0,
                "y": pub,
                "rd": 1 if b.id in read_ids else 0,
                "au": 1 if _has_audio(b, audio_keys) else 0,
                "g": genres,
                "m": moods,
                "v": _cover_version(b),
            })
        # Deterministic (no timestamp): the explorer caches this text on the
        # phone and only re-renders when it actually changed.
        body = _json.dumps({"books": out}, separators=(",", ":"))
        _catalog_cache.update(key=key, body=body)

    resp = Response(body, mimetype="application/json")
    resp.headers["Cache-Control"] = "no-cache"
    return resp
