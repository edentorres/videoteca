#!/usr/bin/env python3
"""Sync Hardcover ratings and page counts into calibre custom columns.

Writes go through `calibredb set_custom` into the `hardcover_rating` /
`hardcover_ratings_count` / `hardcover_pages` custom columns (created once
via `calibredb add_custom_column`), which calibre-web's detail.html template
and the "Mejor valorados" home row read directly -- sorting a top-rated row
needs every book's rating available up front, so this has to be a synced
column, not a live per-request fetch. `hardcover_pages` rides along on the
same per-book lookup since it comes from the same Hardcover `books` record.

Matching, in order of preference, mirrors the live per-book lookup this
replaced:
  1. the book's "hardcover" identifier (numeric Hardcover book id), if the
     book already carries one (Calibre metadata plugins can write it).
  2. the book's ISBN, against Hardcover's edition table.
  3. exact title match, ordered by ratings_count desc (Hardcover's public API
     rejects `_ilike`/fuzzy filters), picking the first candidate whose
     contributor list contains one of the book's authors.

A failure for one book (network error, no match) just skips that book for
this pass; whatever value is already in the custom column stays untouched.
"""
import argparse
import json
import os
import re
import subprocess
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

LIBRARY_PATH = Path(os.getenv("CALIBRE_LIBRARY_PATH", "/books"))
POLL_HOURS = float(os.getenv("HARDCOVER_SYNC_POLL_HOURS", "24"))
REQUEST_DELAY_SECONDS = float(os.getenv("HARDCOVER_SYNC_REQUEST_DELAY_SECONDS", "0.5"))
REQUEST_TIMEOUT_SECONDS = 20
MAX_BOOKS_PER_RUN = int(os.getenv("HARDCOVER_SYNC_MAX_BOOKS_PER_RUN", "0"))
DRY_RUN = os.getenv("HARDCOVER_SYNC_DRY_RUN", "false").lower() == "true"
CALIBREDB_BIN = os.getenv("CALIBREDB_BIN", "calibredb")

HARDCOVER_API_URL = "https://api.hardcover.app/v1/graphql"
HARDCOVER_API_KEY = os.getenv("HARDCOVER_API_KEY", "")

OPF_NS = {"opf": "http://www.idpf.org/2007/opf", "dc": "http://purl.org/dc/elements/1.1/"}


def log(message):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [hardcover-rating-sync] {message}", flush=True)


def normalize(text):
    if not text:
        return ""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", folded.lower()).strip()


def clean_isbn(value):
    return re.sub(r"[^0-9Xx]", "", value or "").upper()


def parse_opf(opf_path):
    tree = ET.parse(opf_path)
    metadata = tree.getroot().find("opf:metadata", OPF_NS)
    if metadata is None:
        return "", "", [], opf_path.parent.name

    isbn = ""
    hc_id = ""
    for ident in metadata.findall("dc:identifier", OPF_NS):
        scheme = ident.attrib.get("{http://www.idpf.org/2007/opf}scheme", "").strip().lower()
        value = (ident.text or "").strip()
        if scheme == "isbn" and value and not isbn:
            isbn = clean_isbn(value)
        elif scheme == "hardcover" and value and not hc_id:
            hc_id = value

    authors = [node.text.strip() for node in metadata.findall("dc:creator", OPF_NS) if node.text]
    title_node = metadata.find("dc:title", OPF_NS)
    title = title_node.text.strip() if title_node is not None and title_node.text else opf_path.parent.name
    return isbn, hc_id, authors, title


def list_books(library_path, ids=None):
    id_set = set(ids) if ids else None
    books = []
    for opf_path in sorted(library_path.glob("*/*/metadata.opf")):
        if opf_path.parent.name.startswith("."):
            continue
        m = re.search(r"\((\d+)\)$", opf_path.parent.name)
        if not m:
            continue
        book_id = int(m.group(1))
        if id_set is not None and book_id not in id_set:
            continue
        try:
            isbn, hc_id, authors, title = parse_opf(opf_path)
        except Exception as exc:
            log(f"skip invalid opf {opf_path}: {exc}")
            continue
        books.append({"id": book_id, "isbn": isbn, "hc_id": hc_id, "authors": authors, "title": title})
    return books


def _query_hardcover(query, variables):
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        HARDCOVER_API_URL,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {HARDCOVER_API_KEY}",
            "User-Agent": "calibre-hardcover-rating-sync/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("errors"):
        raise RuntimeError(str(data["errors"]))
    return data.get("data") or {}


def by_hardcover_id(hc_id):
    query = "query($id: Int!) { books(where: {id: {_eq: $id}}, limit: 1) { rating ratings_count pages } }"
    return _query_hardcover(query, {"id": int(hc_id)}).get("books") or []


def by_isbn(isbn):
    query = """
    query($isbn: String!) {
      books(where: {editions: {isbn_13: {_eq: $isbn}}}, limit: 1) { rating ratings_count pages }
    }
    """
    return _query_hardcover(query, {"isbn": isbn}).get("books") or []


def by_title(title):
    query = """
    query($title: String!) {
      books(where: {title: {_eq: $title}}, order_by: {ratings_count: desc}, limit: 5) {
        rating
        ratings_count
        pages
        contributions { author { name } }
      }
    }
    """
    return _query_hardcover(query, {"title": title}).get("books") or []


def pick_by_author(candidates, authors):
    author_norms = [normalize(a) for a in authors if a]
    for candidate in candidates:
        for contribution in candidate.get("contributions") or []:
            contributor = normalize((contribution.get("author") or {}).get("name", ""))
            if any(a and (a in contributor or contributor in a) for a in author_norms):
                return candidate
    for candidate in candidates:
        if candidate.get("rating") is not None:
            return candidate
    return None


def fetch_rating(book):
    if book["hc_id"] and book["hc_id"].isdigit():
        found = by_hardcover_id(book["hc_id"])
        if found and found[0].get("rating") is not None:
            return found[0]
    if book["isbn"]:
        found = by_isbn(book["isbn"])
        if found and found[0].get("rating") is not None:
            return found[0]
    if book["title"]:
        candidates = by_title(book["title"])
        picked = pick_by_author(candidates, book["authors"])
        if picked and picked.get("rating") is not None:
            return picked
    return None


def set_custom(book_id, column, value):
    cmd = [CALIBREDB_BIN, "set_custom", f"--library-path={LIBRARY_PATH}", column, str(book_id), str(value)]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        log(f"calibredb set_custom {column} failed for book {book_id}: {result.stderr.strip()}")
        return False
    return True


def sync_once(limit=0, ids=None, dry_run=False):
    books = list_books(LIBRARY_PATH, ids=ids)
    if limit > 0:
        books = books[:limit]

    updated = 0
    skipped = 0
    log(f"scan start books={len(books)} library={LIBRARY_PATH}")
    for index, book in enumerate(books, start=1):
        label = f"{index}/{len(books)}"
        try:
            result = fetch_rating(book)
        except Exception as exc:
            skipped += 1
            log(f"{label} skip {book['title']} -> {exc}")
            time.sleep(REQUEST_DELAY_SECONDS)
            continue

        if not result:
            skipped += 1
            log(f"{label} skip {book['title']} -> no match")
            time.sleep(REQUEST_DELAY_SECONDS)
            continue

        rating = round(float(result["rating"]), 2)
        ratings_count = int(result.get("ratings_count") or 0)
        pages = int(result.get("pages") or 0)

        if dry_run:
            log(f"{label} dry-run {book['title']} -> {rating} ({ratings_count}) pages={pages}")
            updated += 1
        else:
            ok = set_custom(book["id"], "hardcover_rating", rating)
            ok = set_custom(book["id"], "hardcover_ratings_count", ratings_count) and ok
            if pages > 0:
                ok = set_custom(book["id"], "hardcover_pages", pages) and ok
            if ok:
                updated += 1
                log(f"{label} updated {book['title']} -> {rating} ({ratings_count}) pages={pages}")
            else:
                skipped += 1

        time.sleep(REQUEST_DELAY_SECONDS)

    log(f"scan done updated={updated} skipped={skipped}")


def build_parser():
    parser = argparse.ArgumentParser(description="Sync Hardcover ratings into calibre custom columns.")
    parser.add_argument("--once", action="store_true", help="Run a single pass and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Log results without writing to calibre.")
    parser.add_argument("--limit", type=int, default=0, help="Process only the first N books.")
    parser.add_argument("--ids", type=str, default="", help="Comma-separated calibre book IDs to process (default: all).")
    return parser


def main():
    if not HARDCOVER_API_KEY:
        log("HARDCOVER_API_KEY not set, nothing to do")
        return

    args = build_parser().parse_args()
    once = args.once or os.getenv("HARDCOVER_SYNC_ONCE", "false").lower() == "true"
    dry_run = args.dry_run or DRY_RUN
    limit = args.limit or MAX_BOOKS_PER_RUN
    ids = [int(x.strip()) for x in args.ids.split(",") if x.strip().isdigit()] if args.ids else None

    if once:
        sync_once(limit=limit, ids=ids, dry_run=dry_run)
        return

    log(f"starting poll={POLL_HOURS}h library={LIBRARY_PATH} delay={REQUEST_DELAY_SECONDS}s dry_run={dry_run}")
    while True:
        try:
            sync_once(limit=limit, ids=ids, dry_run=dry_run)
        except Exception as exc:
            log(f"unexpected error: {exc}")
        time.sleep(max(POLL_HOURS, 0.1) * 3600)


if __name__ == "__main__":
    main()
