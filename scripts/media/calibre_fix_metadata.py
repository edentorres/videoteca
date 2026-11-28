#!/usr/bin/env python3
"""
Identifies books with missing ISBN, unknown language, or no description and fixes them.

Usage:
  python calibre_fix_metadata.py                     # report only (dry run)
  python calibre_fix_metadata.py --apply             # apply suggested fixes
  python calibre_fix_metadata.py --export-ids        # print calibre GUI search string
  python calibre_fix_metadata.py --apply --limit 20  # apply first 20 fixes only
  python calibre_fix_metadata.py --no-descriptions   # skip description fetching
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path


LIBRARY_PATH = os.getenv("CALIBRE_LIBRARY_PATH", "/books")
REQUEST_DELAY = float(os.getenv("CALIBRE_FIX_REQUEST_DELAY", "0.5"))
FETCH_TIMEOUT = int(os.getenv("CALIBRE_FETCH_TIMEOUT_SECONDS", "20"))

CALIBREDB_BIN = shutil.which("calibredb") or "calibredb"
FETCH_METADATA_BIN = shutil.which("fetch-ebook-metadata")

PLACEHOLDER_LANGS = {"", "und", "zxx", "unknown", "none"}

# Plugins ordered by metadata quality; Google is most reliable for ISBN/language.
METADATA_PLUGINS = ["Google", "Open Library", "Big Book Search"]


def log(msg):
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] [fix-metadata] {msg}", flush=True)


def run_calibredb(*args):
    cmd = [CALIBREDB_BIN, "--with-library", LIBRARY_PATH, *args]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return result.returncode, result.stdout, result.stderr


def list_all_books():
    rc, out, err = run_calibredb(
        "list", "--for-machine",
        "--fields", "id,title,authors,isbn,languages,publisher,comments",
    )
    if rc != 0:
        log(f"calibredb list failed: {err.strip()}")
        return []
    try:
        return json.loads(out)
    except Exception as exc:
        log(f"Failed to parse calibredb output: {exc}")
        return []


def authors_list(book):
    raw = book.get("authors") or ""
    if isinstance(raw, list):
        return raw
    return [a.strip() for a in raw.split(",") if a.strip()]


def isbn_missing(book):
    v = (book.get("isbn") or "").strip().lower()
    return not v or v in ("none", "null", "0")


def language_value(book):
    raw = book.get("languages") or ""
    if isinstance(raw, list):
        raw = raw[0] if raw else ""
    return raw.strip().lower()


def language_missing(book):
    return language_value(book) in PLACEHOLDER_LANGS


def description_missing(book):
    v = re.sub(r"<[^>]+>", "", (book.get("comments") or "")).strip()
    return not v or v.lower() in ("none", "null")


def fetch_description_google(isbn, title, authors):
    """Fetch description from Google Books REST API. Returns plain text or ''."""
    try:
        if isbn:
            q = f"isbn:{isbn}"
        else:
            parts = [f"intitle:{urllib.parse.quote(title[:60])}"]
            if authors:
                parts.append(f"inauthor:{urllib.parse.quote(authors[0][:40])}")
            q = "+".join(parts)
        url = (
            "https://www.googleapis.com/books/v1/volumes"
            f"?q={q}&maxResults=1&fields=items(volumeInfo/description)"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "calibre-fix-metadata/1.0"})
        with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as resp:
            data = json.loads(resp.read().decode())
        desc = (data.get("items") or [{}])[0].get("volumeInfo", {}).get("description", "")
        return desc.strip()
    except Exception as exc:
        log(f"  Google Books API error: {exc}")
        return ""


def fetch_metadata(title, authors, isbn=""):
    if not FETCH_METADATA_BIN:
        return {}
    author_str = " & ".join(authors) if authors else ""
    results = {}
    for plugin in METADATA_PLUGINS:
        cmd = [
            FETCH_METADATA_BIN,
            "-t", title,
            "-o",
            "--timeout", str(FETCH_TIMEOUT),
            "--allowed-plugin", plugin,
        ]
        if author_str:
            cmd += ["-a", author_str]
        if isbn:
            cmd += ["-i", isbn]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=FETCH_TIMEOUT + 10)
        except Exception as exc:
            log(f"  fetch-ebook-metadata [{plugin}] error: {exc}")
            continue

        if not r.stdout.strip().startswith("<?xml"):
            continue

        parsed = _parse_opf(r.stdout)
        if parsed.get("isbn") and not results.get("isbn"):
            results["isbn"] = parsed["isbn"]
        if parsed.get("language") and parsed["language"] not in PLACEHOLDER_LANGS and not results.get("language"):
            results["language"] = parsed["language"]
        if parsed.get("description") and not results.get("description"):
            results["description"] = parsed["description"]

        if results.get("isbn") and results.get("language") and results.get("description"):
            break
        time.sleep(REQUEST_DELAY)

    return results


def _parse_opf(opf_text):
    ns = {
        "opf": "http://www.idpf.org/2007/opf",
        "dc": "http://purl.org/dc/elements/1.1/",
    }
    try:
        root = ET.fromstring(opf_text)
    except ET.ParseError:
        return {}
    metadata = root.find("opf:metadata", ns)
    if metadata is None:
        return {}

    identifiers = {}
    for ident in metadata.findall("dc:identifier", ns):
        scheme = ident.attrib.get("{http://www.idpf.org/2007/opf}scheme", "").strip().lower()
        value = (ident.text or "").strip()
        if scheme and value:
            identifiers[scheme] = value

    lang_node = metadata.find("dc:language", ns)
    language = lang_node.text.strip().lower() if lang_node is not None and lang_node.text else ""

    raw_isbn = identifiers.get("isbn", "")
    cleaned_isbn = re.sub(r"[^0-9Xx]", "", raw_isbn).upper()

    desc_node = metadata.find("dc:description", ns)
    description = desc_node.text.strip() if desc_node is not None and desc_node.text else ""

    return {"isbn": cleaned_isbn, "language": language, "description": description}


def get_book_identifiers(book_id):
    rc, out, _ = run_calibredb(
        "list", "--for-machine", "--fields", "identifiers",
        "--search", f"id:={book_id}",
    )
    if rc != 0:
        return {}
    try:
        rows = json.loads(out)
        return dict(rows[0].get("identifiers") or {}) if rows else {}
    except Exception:
        return {}


def set_isbn(book_id, isbn):
    """Merge new ISBN into existing identifiers without clobbering other keys."""
    existing = get_book_identifiers(book_id)
    existing["isbn"] = isbn
    # calibredb identifiers format: key:value,key:value,...
    # Values with commas would break the parser; skip those.
    parts = [f"{k}:{v}" for k, v in existing.items() if "," not in str(v)]
    rc, _, err = run_calibredb(
        "set_metadata", str(book_id),
        "--field", f"identifiers:{','.join(parts)}",
    )
    if rc != 0:
        log(f"  calibredb set_metadata failed for id={book_id} identifiers: {err.strip()}")
    return rc == 0


def set_language(book_id, language):
    rc, _, err = run_calibredb("set_metadata", str(book_id), "--field", f"languages:{language}")
    if rc != 0:
        log(f"  calibredb set_metadata failed for id={book_id} languages={language}: {err.strip()}")
    return rc == 0


def set_description(book_id, description):
    rc, _, err = run_calibredb("set_metadata", str(book_id), "--field", f"comments:{description}")
    if rc != 0:
        log(f"  calibredb set_metadata failed for id={book_id} comments: {err.strip()}")
    return rc == 0


def analyze(books, limit=0, fetch_descriptions=True):
    needs_isbn_or_lang = lambda b: isbn_missing(b) or language_missing(b)
    needs_desc = lambda b: fetch_descriptions and description_missing(b)
    targets = [b for b in books if needs_isbn_or_lang(b) or needs_desc(b)]
    if limit > 0:
        targets = targets[:limit]

    log(f"Found {len(targets)} books needing attention (of {len(books)} total)")
    results = []

    for idx, book in enumerate(targets, 1):
        book_id = book["id"]
        title = book.get("title") or "?"
        authors = authors_list(book)
        current_isbn = (book.get("isbn") or "").strip()
        current_lang = language_value(book)

        issues = []
        if isbn_missing(book):
            issues.append("missing_isbn")
        if language_missing(book):
            issues.append("missing_language")
        if needs_desc(book):
            issues.append("missing_description")

        log(f"[{idx}/{len(targets)}] '{title}' (id={book_id}) issues={issues}")

        # fetch-ebook-metadata covers ISBN, language, and sometimes description
        meta = {}
        if needs_isbn_or_lang(book) or (needs_desc(book) and FETCH_METADATA_BIN):
            meta = fetch_metadata(title, authors, isbn=current_isbn)
            time.sleep(REQUEST_DELAY)

        # Google Books REST fallback for descriptions not found via OPF
        description = meta.get("description", "")
        if "missing_description" in issues and not description:
            description = fetch_description_google(current_isbn, title, authors)
            if description:
                log(f"  Got description from Google Books ({len(description)} chars)")
            time.sleep(REQUEST_DELAY)

        suggestions = {}
        if "missing_isbn" in issues and meta.get("isbn"):
            suggestions["isbn"] = meta["isbn"]
        if "missing_language" in issues and meta.get("language") and meta["language"] not in PLACEHOLDER_LANGS:
            suggestions["languages"] = meta["language"]
        if "missing_description" in issues and description:
            suggestions["comments"] = description

        results.append({
            "id": book_id,
            "title": title,
            "authors": authors,
            "current_isbn": current_isbn,
            "current_language": current_lang,
            "issues": issues,
            "suggestions": suggestions,
        })

    return results


def apply_fixes(results, dry_run=False):
    applied = 0
    for item in results:
        suggestions = item.get("suggestions") or {}
        if not suggestions:
            continue
        book_id = item["id"]
        title = item["title"]
        for field, value in suggestions.items():
            prefix = "[DRY RUN] " if dry_run else ""
            log(f"{prefix}Set {field}={value!r} on '{title}' (id={book_id})")
            if not dry_run:
                if field == "isbn":
                    ok = set_isbn(book_id, value)
                elif field == "comments":
                    ok = set_description(book_id, value)
                else:
                    ok = set_language(book_id, value)
                if ok:
                    applied += 1
            else:
                applied += 1
    return applied


def calibre_search_string(results):
    ids = [str(item["id"]) for item in results]
    return " or ".join(f"id:={bid}" for bid in ids) if ids else ""


def main():
    parser = argparse.ArgumentParser(description="Fix missing ISBN/language/description in Calibre library.")
    parser.add_argument("--apply", action="store_true", help="Apply suggested fixes (default: dry run)")
    parser.add_argument("--limit", type=int, default=0, help="Process at most N problematic books")
    parser.add_argument("--export-ids", action="store_true", help="Print calibre GUI search string for all problematic books")
    parser.add_argument("--no-descriptions", action="store_true", help="Skip fetching missing descriptions")
    args = parser.parse_args()

    fetch_descriptions = not args.no_descriptions
    log(f"library={LIBRARY_PATH}  apply={args.apply}  limit={args.limit or 'all'}  descriptions={fetch_descriptions}")

    books = list_all_books()
    if not books:
        log("No books found. Check CALIBRE_LIBRARY_PATH and that calibredb is accessible.")
        return

    results = analyze(books, limit=args.limit, fetch_descriptions=fetch_descriptions)

    fixable = sum(1 for r in results if r["suggestions"])
    needs_manual = len(results) - fixable

    log("\n--- Summary ---")
    log(f"Problematic: {len(results)} | Auto-fixable: {fixable} | Needs manual: {needs_manual}")
    for item in results:
        status = "AUTO" if item["suggestions"] else "MANUAL"
        log(f"  [{status}] id={item['id']} '{item['title']}'  issues={item['issues']}  suggestions={item['suggestions']}")

    if args.apply:
        applied = apply_fixes(results, dry_run=False)
        log(f"\nApplied {applied} field update(s).")
    else:
        _ = apply_fixes(results, dry_run=True)
        log("\nDry run — use --apply to write changes.")

    if args.export_ids:
        search = calibre_search_string(results)
        if search:
            print(f"\nCalibre GUI search string (paste in the search box):\n{search}")
        else:
            print("\nNo problematic books found.")

    report_path = Path(LIBRARY_PATH) / ".fix-metadata-report.json"
    report_path.write_text(
        json.dumps(results, ensure_ascii=True, indent=2) + "\n",
        encoding="utf-8",
    )
    log(f"Full report written to {report_path}")


if __name__ == "__main__":
    main()
