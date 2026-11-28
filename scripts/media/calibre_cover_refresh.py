#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import posixpath
import re
import shutil
import struct
import subprocess
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path


LIBRARY_PATH = Path(os.getenv("CALIBRE_LIBRARY_PATH", "/books"))
POLL_MINUTES = int(os.getenv("CALIBRE_COVER_REFRESH_MINUTES", "360"))
MIN_WIDTH = int(os.getenv("CALIBRE_COVER_MIN_WIDTH", "500"))
MIN_HEIGHT = int(os.getenv("CALIBRE_COVER_MIN_HEIGHT", "750"))
MAX_BOOKS_PER_RUN = int(os.getenv("CALIBRE_COVER_MAX_BOOKS_PER_RUN", "0"))
FORCE_ALL = os.getenv("CALIBRE_COVER_FORCE_ALL", "false").lower() == "true"
DRY_RUN = os.getenv("CALIBRE_COVER_DRY_RUN", "false").lower() == "true"
REQUEST_DELAY_SECONDS = float(os.getenv("CALIBRE_COVER_REQUEST_DELAY_SECONDS", "0.4"))
FETCH_METADATA_TIMEOUT_SECONDS = int(os.getenv("CALIBRE_FETCH_TIMEOUT_SECONDS", "20"))
# When true, skip any book that already has a cover meeting the minimum dimensions.
# Intended as a second-pass mode after Calibre GUI batch download.
SMALL_COVERS_ONLY = os.getenv("CALIBRE_COVER_SMALL_ONLY", "false").lower() == "true"
STATE_FILE_NAME = ".cover-refresh.json"

GOOGLE_API = "https://www.googleapis.com/books/v1/volumes"
OPENLIBRARY_COVERS = "https://covers.openlibrary.org/b/isbn/{isbn}-L.jpg?default=false"
GOODREADS_ISBN_URL = "https://www.goodreads.com/book/isbn/{isbn}"
HARDCOVER_API_URL = "https://api.hardcover.app/v1/graphql"
HARDCOVER_API_KEY = os.getenv("HARDCOVER_API_KEY", "")
AMAZON_CDN_URLS = [
    "https://images-na.ssl-images-amazon.com/images/P/{asin}.01.LZZZZZZZ.jpg",
    "https://m.media-amazon.com/images/P/{asin}.01.LZZZZZZZ.jpg",
]
GOOGLE_BACKOFF_UNTIL = 0.0
# Google Books returns valid-dimension JPEG placeholders (~9103B) for unavailable covers.
# Real cover images always have bpp >= 0.05; placeholders are far below this threshold.
MIN_COVER_BPP = 0.05
FETCH_METADATA_BIN = (
    None
    if os.getenv("CALIBRE_SKIP_PLUGINS", "false").lower() == "true"
    else shutil.which("fetch-ebook-metadata")
)

LANG3_TO_2 = {
    "eng": "en",
    "spa": "es",
    "fre": "fr",
    "fra": "fr",
    "ger": "de",
    "deu": "de",
    "ita": "it",
    "por": "pt",
    "nld": "nl",
    "dut": "nl",
    "ces": "cs",
    "cze": "cs",
    "pol": "pl",
    "swe": "sv",
    "nor": "no",
    "dan": "da",
    "fin": "fi",
    "ron": "ro",
    "rum": "ro",
    "hun": "hu",
    "tur": "tr",
    "jpn": "ja",
    "kor": "ko",
}

MOVIE_TIE_IN_PATTERNS = [
    "major motion picture",
    "now a motion picture",
    "soon to be a major motion picture",
    "motion picture tie-in",
    "movie tie-in",
    "tv tie-in",
    "netflix",
    "apple tv",
    "prime video",
    "hulu original",
    "film tie-in",
    "series tie-in",
]

# Words that are unambiguously non-English and signal a foreign-edition cover.
# Keys are the expected book language; values are sets of words that indicate a mismatch.
_FOREIGN_SIGNAL_WORDS: dict[str, frozenset] = {
    "en": frozenset([
        # Dutch
        "hij", "zij", "haar", "spannende", "moordenaar", "vermissing",
        "meisje", "survivalkamp", "lezer", "vriend", "toekomst", "liefde",
        "ontdekt", "ontdekking", "beschrijft", "roman", "verhaal", "spanning",
        # German
        "und", "der", "die", "das", "ist", "mit", "sich", "wird",
        "einem", "seinen", "ihren", "einer", "nach", "über", "des",
        # French (common French words not used in English)
        "les", "des", "dans", "qui", "une", "sur", "avec",
        # Spanish (for en-language books)
        "del", "los", "las", "una", "por", "que",
    ]),
    "es": frozenset([
        # Dutch / German signal for Spanish books
        "hij", "zij", "spannende", "moordenaar", "vermissing",
        "und", "der", "die", "das",
    ]),
}

# Minimum score a candidate must reach before we bother downloading its image.
MIN_CANDIDATE_SCORE = 50


def log(message):
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] [calibre-cover-refresh] {message}", flush=True)


def normalize(text):
    if not text:
        return ""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", folded.lower()).strip()


def bool_arg(value):
    return str(value).lower() in {"1", "true", "yes", "on"}


def metadata_digest(book):
    payload = json.dumps(
        {
            "title": book["title"],
            "authors": book["authors"],
            "language": book["language"],
            "publisher": book["publisher"],
            "isbn": book["isbn"],
            "date": book["date"],
        },
        ensure_ascii=True,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def read_state(book_dir):
    path = book_dir / STATE_FILE_NAME
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_state(book_dir, payload):
    path = book_dir / STATE_FILE_NAME
    text = json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8")


def image_size(path):
    try:
        with open(path, "rb") as fh:
            header = fh.read(32)
            if header.startswith(b"\x89PNG\r\n\x1a\n") and len(header) >= 24:
                width, height = struct.unpack(">II", header[16:24])
                return width, height
            if header[:3] == b"GIF" and len(header) >= 10:
                width, height = struct.unpack("<HH", header[6:10])
                return width, height
            if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
                return webp_size(fh, header)
        return jpeg_size(path)
    except Exception:
        return None, None


def webp_size(fh, header):
    chunk = header[12:16]
    if chunk == b"VP8X":
        fh.seek(24)
        raw = fh.read(6)
        if len(raw) == 6:
            width = 1 + int.from_bytes(raw[0:3], "little")
            height = 1 + int.from_bytes(raw[3:6], "little")
            return width, height
    elif chunk == b"VP8 " and len(header) >= 30:
        if header[23:26] == b"\x9d\x01\x2a":
            w = struct.unpack("<H", header[26:28])[0] & 0x3FFF
            h = struct.unpack("<H", header[28:30])[0] & 0x3FFF
            if w and h:
                return w, h
    elif chunk == b"VP8L" and len(header) >= 25 and header[20:21] == b"\x2f":
        bits = int.from_bytes(header[21:25], "little")
        w = (bits & 0x3FFF) + 1
        h = ((bits >> 14) & 0x3FFF) + 1
        return w, h
    return None, None


def jpeg_size(path):
    with open(path, "rb") as fh:
        if fh.read(2) != b"\xff\xd8":
            return None, None
        while True:
            marker = fh.read(1)
            if not marker:
                return None, None
            while marker == b"\xff":
                marker = fh.read(1)
            if not marker:
                return None, None
            code = marker[0]
            if 0xD0 <= code <= 0xD9:
                continue
            length_data = fh.read(2)
            if len(length_data) != 2:
                return None, None
            length = struct.unpack(">H", length_data)[0]
            if length < 2:
                return None, None
            if code in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
                data = fh.read(5)
                if len(data) != 5:
                    return None, None
                height, width = struct.unpack(">HH", data[1:5])
                return width, height
            fh.seek(length - 2, os.SEEK_CUR)


def cover_stats(path):
    if not path.exists():
        return {"exists": False, "width": 0, "height": 0, "bytes": 0, "placeholder": False}
    size = path.stat().st_size
    width, height = image_size(path)
    w, h = width or 0, height or 0
    bpp = size / (w * h) if w and h else 1.0
    return {
        "exists": True,
        "width": w,
        "height": h,
        "bytes": size,
        "placeholder": bpp < MIN_COVER_BPP,
    }


def parse_opf(opf_path):
    ns = {
        "opf": "http://www.idpf.org/2007/opf",
        "dc": "http://purl.org/dc/elements/1.1/",
    }
    tree = ET.parse(opf_path)
    root = tree.getroot()
    metadata = root.find("opf:metadata", ns)
    if metadata is None:
        raise ValueError(f"Missing metadata in {opf_path}")

    identifiers = {}
    for ident in metadata.findall("dc:identifier", ns):
        scheme = ident.attrib.get("{http://www.idpf.org/2007/opf}scheme", "").strip().lower()
        value = (ident.text or "").strip()
        if scheme and value:
            identifiers[scheme] = value

    authors = [node.text.strip() for node in metadata.findall("dc:creator", ns) if node.text]
    language = ""
    lang_node = metadata.find("dc:language", ns)
    if lang_node is not None and lang_node.text:
        language = lang_node.text.strip().lower()

    publisher = ""
    publisher_node = metadata.find("dc:publisher", ns)
    if publisher_node is not None and publisher_node.text:
        publisher = publisher_node.text.strip()

    date_value = ""
    date_node = metadata.find("dc:date", ns)
    if date_node is not None and date_node.text:
        date_value = date_node.text.strip()

    title_node = metadata.find("dc:title", ns)
    title = title_node.text.strip() if title_node is not None and title_node.text else opf_path.parent.name
    return {
        "title": title,
        "authors": authors,
        "language": language,
        "language2": LANG3_TO_2.get(language, language[:2] if language else ""),
        "publisher": publisher,
        "date": date_value,
        "isbn": clean_isbn(identifiers.get("isbn", "")),
        "identifiers": identifiers,
    }


def parse_opf_string(opf_text):
    ns = {
        "opf": "http://www.idpf.org/2007/opf",
        "dc": "http://purl.org/dc/elements/1.1/",
    }
    root = ET.fromstring(opf_text)
    metadata = root.find("opf:metadata", ns)
    if metadata is None:
        return {}

    authors = [node.text.strip() for node in metadata.findall("dc:creator", ns) if node.text]
    title_node = metadata.find("dc:title", ns)
    publisher_node = metadata.find("dc:publisher", ns)
    language_node = metadata.find("dc:language", ns)
    description_node = metadata.find("dc:description", ns)
    return {
        "title": title_node.text.strip() if title_node is not None and title_node.text else "",
        "authors": authors,
        "publisher": publisher_node.text.strip() if publisher_node is not None and publisher_node.text else "",
        "language": language_node.text.strip().lower() if language_node is not None and language_node.text else "",
        "description": description_node.text.strip() if description_node is not None and description_node.text else "",
    }


def clean_isbn(value):
    cleaned = re.sub(r"[^0-9Xx]", "", value or "")
    return cleaned.upper()


def list_books(library_path, ids=None):
    id_set = set(ids) if ids else None
    books = []
    for opf_path in sorted(library_path.glob("*/*/metadata.opf")):
        if opf_path.parent.name.startswith("."):
            continue
        if id_set is not None:
            m = re.search(r"\((\d+)\)$", opf_path.parent.name)
            if not m or int(m.group(1)) not in id_set:
                continue
        try:
            data = parse_opf(opf_path)
        except Exception as exc:
            log(f"skip invalid opf {opf_path}: {exc}")
            continue
        data["opf_path"] = opf_path
        data["book_dir"] = opf_path.parent
        data["cover_path"] = opf_path.parent / "cover.jpg"
        stats = cover_stats(data["cover_path"])
        data["current_cover_stats"] = stats
        books.append(data)
    books.sort(
        key=lambda book: (
            book["current_cover_stats"]["width"] * book["current_cover_stats"]["height"],
            book["current_cover_stats"]["width"],
            book["current_cover_stats"]["height"],
            normalize(book["title"]),
        )
    )
    return books


def http_get_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "jellybook-cover-refresh/1.0"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def http_get_bytes(url):
    request = urllib.request.Request(url, headers={"User-Agent": "jellybook-cover-refresh/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def overlap_score(left, right):
    left_tokens = set(normalize(left).split())
    right_tokens = set(normalize(right).split())
    if not left_tokens or not right_tokens:
        return 0
    shared = len(left_tokens & right_tokens)
    return min(shared * 6, 24)


def movie_tie_in_penalty(text):
    normalized = normalize(text)
    for pattern in MOVIE_TIE_IN_PATTERNS:
        if pattern in normalized:
            return 120
    return 0


def foreign_subtitle_penalty(subtitle, book_lang2):
    """Return a penalty when the subtitle is clearly in a different language than the book."""
    if not subtitle or not book_lang2:
        return 0
    signal_words = _FOREIGN_SIGNAL_WORDS.get(book_lang2, frozenset())
    if not signal_words:
        return 0
    words = set(re.sub(r"[^a-z\s]", "", subtitle.lower()).split())
    hits = len(words & signal_words)
    if hits >= 2:
        return 300
    return 0


def google_candidates(book):
    global GOOGLE_BACKOFF_UNTIL
    if time.time() < GOOGLE_BACKOFF_UNTIL:
        return []

    queries = []
    if book["isbn"]:
        queries.append(("isbn", f"isbn:{book['isbn']}"))
    title = book["title"]
    author = book["authors"][0] if book["authors"] else ""
    if title and author:
        queries.append(("title-author", f'intitle:"{title}" inauthor:"{author}"'))
    elif title:
        queries.append(("title", f'intitle:"{title}"'))

    candidates = []
    for query_kind, query in queries:
        params = {"q": query, "maxResults": "10", "projection": "full", "printType": "books"}
        if book["language2"]:
            params["langRestrict"] = book["language2"]
        url = GOOGLE_API + "?" + urllib.parse.urlencode(params)
        try:
            payload = http_get_json(url)
        except urllib.error.HTTPError as exc:
            log(f"google http error for {book['title']}: {exc.code}")
            if exc.code == 429:
                GOOGLE_BACKOFF_UNTIL = time.time() + 1800
            continue
        except Exception as exc:
            log(f"google request failed for {book['title']}: {exc}")
            continue

        for item in payload.get("items", []):
            volume = item.get("volumeInfo", {})
            image_links = volume.get("imageLinks") or {}
            image_url = (
                image_links.get("extraLarge")
                or image_links.get("large")
                or image_links.get("medium")
                or image_links.get("small")
                or image_links.get("thumbnail")
                or image_links.get("smallThumbnail")
            )
            if not image_url:
                continue
            image_url = image_url.replace("http://", "https://")
            # Upgrade Google Books thumbnails (zoom=1) to full resolution (zoom=0)
            if "books.google.com/books/content" in image_url:
                image_url = re.sub(r"([?&])zoom=\d+", r"\1zoom=0", image_url)
            candidates.append(score_google_candidate(book, query_kind, volume, image_url))
        if candidates:
            break
        time.sleep(REQUEST_DELAY_SECONDS)
    return candidates


def preferred_plugins(book):
    if book["language2"] and book["language2"] != "en":
        return ["Open Library", "Google", "Google Images", "Big Book Search", "Edelweiss", "Amazon.com"]
    return ["Google", "Google Images", "Big Book Search", "Edelweiss", "Amazon.com", "Open Library"]


def calibre_candidates(book):
    if not FETCH_METADATA_BIN:
        return []

    candidates = []
    for plugin in preferred_plugins(book):
        fd, temp_name = tempfile.mkstemp(dir=book["book_dir"], suffix=".jpg")
        os.close(fd)
        temp_path = Path(temp_name)
        cmd = [
            FETCH_METADATA_BIN,
            "-t",
            book["title"],
            "-c",
            str(temp_path),
            "-o",
            "--timeout",
            str(FETCH_METADATA_TIMEOUT_SECONDS),
            "--allowed-plugin",
            plugin,
        ]
        if book["authors"]:
            cmd.extend(["-a", " & ".join(book["authors"])])
        if book["isbn"]:
            cmd.extend(["-i", book["isbn"]])

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=FETCH_METADATA_TIMEOUT_SECONDS + 10,
            )
        except Exception as exc:
            temp_path.unlink(missing_ok=True)
            log(f"calibre metadata failed {plugin} for {book['title']}: {exc}")
            continue

        stats = cover_stats(temp_path)
        if not stats["exists"] or stats["bytes"] == 0:
            temp_path.unlink(missing_ok=True)
            continue

        metadata = {}
        if result.stdout.strip().startswith("<?xml"):
            try:
                metadata = parse_opf_string(result.stdout)
            except Exception:
                metadata = {}

        candidate = score_calibre_candidate(book, plugin, metadata, temp_path, stats)
        candidates.append(candidate)
        time.sleep(REQUEST_DELAY_SECONDS)
    return candidates


def score_calibre_candidate(book, plugin, metadata, temp_path, stats):
    title = metadata.get("title", book["title"])
    authors = metadata.get("authors", [])
    publisher = metadata.get("publisher", "")
    language = metadata.get("language", "")
    description = metadata.get("description", "")
    tie_in_penalty = movie_tie_in_penalty(" ".join([title, description, publisher, plugin]))

    score = 0
    score += 40 if normalize(book["title"]) == normalize(title) else 0
    score += 20 if normalize(book["title"]) in normalize(title) or normalize(title) in normalize(book["title"]) else 0
    score += 18 if any(normalize(author) in normalize(" ".join(authors)) for author in book["authors"]) else 0
    score += 28 if book["language2"] and language.startswith(book["language2"]) else 0
    score -= 300 if book["language2"] and language and not language.startswith(book["language2"]) else 0
    score += overlap_score(book["publisher"], publisher)
    score += 24 if plugin == "Google" else 0
    score += 12 if plugin == "Open Library" and book["language2"] and book["language2"] != "en" else 0
    score -= tie_in_penalty

    return {
        "source": f"calibre:{plugin}",
        "plugin": plugin,
        "score": score,
        "language": language,
        "title": title,
        "publisher": publisher,
        "note": plugin,
        "movie_tie_in": tie_in_penalty > 0,
        "bytes": stats["bytes"],
        "width": stats["width"],
        "height": stats["height"],
        "temp_path": temp_path,
    }


def score_google_candidate(book, query_kind, volume, image_url):
    title = volume.get("title", "")
    subtitle = volume.get("subtitle", "")
    description = volume.get("description", "")
    publisher = volume.get("publisher", "")
    language = (volume.get("language", "") or "").lower()
    authors = volume.get("authors") or []
    identifiers = volume.get("industryIdentifiers") or []
    isbn_match = False
    for ident in identifiers:
        candidate_isbn = clean_isbn(ident.get("identifier", ""))
        if book["isbn"] and candidate_isbn == book["isbn"]:
            isbn_match = True
            break

    subtitle_penalty = foreign_subtitle_penalty(subtitle, book["language2"])

    score = 0
    score += 180 if isbn_match else 0
    score += 50 if query_kind == "isbn" and isbn_match else 0
    score += 40 if normalize(book["title"]) == normalize(title) else 0
    score += 20 if normalize(book["title"]) in normalize(title) or normalize(title) in normalize(book["title"]) else 0
    score += 18 if any(normalize(author) in normalize(" ".join(authors)) for author in book["authors"]) else 0
    score += 30 if book["language2"] and language == book["language2"] else 0
    score -= 300 if book["language2"] and language and language != book["language2"] else 0
    score += overlap_score(book["publisher"], publisher)
    tie_in_penalty = movie_tie_in_penalty(" ".join([title, subtitle, description, publisher]))
    score -= tie_in_penalty
    score -= subtitle_penalty

    return {
        "source": "google",
        "url": image_url,
        "score": score,
        "language": language,
        "title": title,
        "publisher": publisher,
        "note": subtitle,
        "movie_tie_in": tie_in_penalty > 0,
    }


def openlibrary_candidates(book):
    if not book["isbn"]:
        return []
    return [
        {
            "source": "openlibrary",
            "url": OPENLIBRARY_COVERS.format(isbn=book["isbn"]),
            "score": 110 if book["language2"] and book["language2"] != "en" else 90,
            "language": book["language2"],
            "title": book["title"],
            "publisher": book["publisher"],
            "note": "fallback",
            "movie_tie_in": False,
        }
    ]


def goodreads_candidates(book):
    if not book["isbn"]:
        return []
    url = GOODREADS_ISBN_URL.format(isbn=book["isbn"])
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            html = r.read().decode("utf-8", errors="replace")
    except Exception as exc:
        log(f"  goodreads fetch failed for {book['title']}: {exc}")
        return []
    m = re.search(r'og:image[^>]*content=["\']([^"\']+)["\']', html)
    if not m:
        m = re.search(r'"image":\s*"([^"]+\.jpg[^"]*)"', html)
    if not m:
        return []
    img_url = m.group(1).replace("\\u0026", "&")
    url_path = img_url.split("?")[0]
    if not url_path.lower().endswith((".jpg", ".jpeg", ".png")):
        return []
    return [{
        "source": "goodreads",
        "url": img_url,
        "score": 140,
        "language": book["language2"],
        "title": book["title"],
        "publisher": book["publisher"],
        "note": "",
        "movie_tie_in": False,
    }]


def hardcover_candidates(book):
    if not HARDCOVER_API_KEY:
        return []
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {HARDCOVER_API_KEY}",
        "User-Agent": "jellybook-cover-refresh/1.0",
    }
    img_url = None
    # Try by ISBN first (returns canonical book, not edition-specific)
    if book["isbn"]:
        query = """
        query($isbn: String!) {
          books(where: {editions: {isbn_13: {_eq: $isbn}}}, limit: 1) {
            title
            image { url }
          }
        }
        """
        payload = json.dumps({"query": query, "variables": {"isbn": book["isbn"]}}).encode("utf-8")
        try:
            req = urllib.request.Request(HARDCOVER_API_URL, data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read().decode("utf-8"))
            books = data.get("data", {}).get("books", [])
            if books and books[0].get("image") and books[0]["image"].get("url"):
                img_url = books[0]["image"]["url"]
        except Exception as exc:
            log(f"  hardcover isbn lookup failed for {book['title']}: {exc}")

    # Fallback: search by title + author
    if not img_url and book["title"] and book["authors"]:
        author = book["authors"][0]
        query = """
        query($title: String!, $author: String!) {
          books(
            where: {
              title: {_ilike: $title}
              contributions: {author: {name: {_ilike: $author}}}
            }
            limit: 1
          ) {
            title
            image { url }
          }
        }
        """
        payload = json.dumps({"query": query, "variables": {"title": book["title"], "author": author}}).encode("utf-8")
        try:
            req = urllib.request.Request(HARDCOVER_API_URL, data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read().decode("utf-8"))
            books = data.get("data", {}).get("books", [])
            if books and books[0].get("image") and books[0]["image"].get("url"):
                img_url = books[0]["image"]["url"]
        except Exception as exc:
            log(f"  hardcover title lookup failed for {book['title']}: {exc}")

    if not img_url:
        return []
    if not img_url.lower().startswith("http"):
        img_url = "https:" + img_url
    return [{
        "source": "hardcover",
        "url": img_url,
        "score": 230,
        "language": book["language2"],
        "title": book["title"],
        "publisher": book["publisher"],
        "note": "",
        "movie_tie_in": False,
    }]


def isbn13_to_isbn10(isbn13):
    """Convert a 978-prefixed ISBN-13 to ISBN-10."""
    if not isbn13 or len(isbn13) != 13 or not isbn13.startswith("978"):
        return ""
    digits = isbn13[3:12]
    if not digits.isdigit():
        return ""
    total = sum((10 - i) * int(d) for i, d in enumerate(digits))
    check = (11 - (total % 11)) % 11
    return digits + ("X" if check == 10 else str(check))


def amazon_candidates(book):
    isbn = book["isbn"]
    if not isbn:
        return []
    asin = isbn13_to_isbn10(isbn) if len(isbn) == 13 else (isbn if len(isbn) == 10 else "")
    if not asin:
        return []
    candidates = []
    for i, url_template in enumerate(AMAZON_CDN_URLS):
        candidates.append({
            "source": "amazon",
            "url": url_template.format(asin=asin),
            "score": 220 - i,
            "language": book["language2"],
            "title": book["title"],
            "publisher": book["publisher"],
            "note": f"asin={asin}",
            "movie_tie_in": False,
        })
    return candidates


def _extract_epub_cover(epub_path):
    """Return raw cover image bytes extracted from an epub file, or None."""
    with zipfile.ZipFile(epub_path) as z:
        names = z.namelist()
        for opf_name in (n for n in names if n.endswith(".opf")):
            opf_text = z.read(opf_name).decode("utf-8", errors="replace")
            cover_href = None
            m = re.search(r'id=["\']cover["\'][^>]*href=["\']([^"\']+)["\']', opf_text, re.IGNORECASE)
            if not m:
                m = re.search(r'href=["\']([^"\']+)["\'][^>]*id=["\']cover["\']', opf_text, re.IGNORECASE)
            if not m:
                m2 = re.search(r'<meta[^>]+name=["\']cover["\'][^>]+content=["\']([^"\']+)["\']', opf_text, re.IGNORECASE)
                if m2:
                    cid = re.escape(m2.group(1))
                    m = re.search(rf'id=["\']{cid}["\'][^>]*href=["\']([^"\']+)["\']', opf_text, re.IGNORECASE)
            if m:
                href = m.group(1).lstrip("/")
                opf_dir = opf_name.rsplit("/", 1)[0] + "/" if "/" in opf_name else ""
                cover_href = posixpath.normpath(opf_dir + href)
                if cover_href in names:
                    return z.read(cover_href)
        images = sorted(
            [(n, z.getinfo(n).file_size) for n in names
             if n.lower().endswith((".jpg", ".jpeg", ".png"))],
            key=lambda x: ("cover" not in x[0].lower(), -x[1]),
        )
        if images:
            return z.read(images[0][0])
    return None


def epub_candidates(book):
    epub_files = list(book["book_dir"].glob("*.epub"))
    if not epub_files:
        return []
    try:
        data = _extract_epub_cover(epub_files[0])
    except Exception as exc:
        log(f"  epub extraction failed for {book['book_dir'].name}: {exc}")
        return []
    if not data or len(data) < 1000:
        return []
    fd, temp_name = tempfile.mkstemp(dir=book["book_dir"], suffix=".jpg")
    os.close(fd)
    temp_path = Path(temp_name)
    temp_path.write_bytes(data)
    try:
        stats = cover_stats(temp_path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        return []
    if stats.get("placeholder") or stats["bytes"] < 1000:
        temp_path.unlink(missing_ok=True)
        return []
    return [{
        "source": "epub",
        "score": 100,
        "language": book["language2"],
        "title": book["title"],
        "publisher": book["publisher"],
        "note": epub_files[0].name,
        "movie_tie_in": False,
        "bytes": stats["bytes"],
        "width": stats["width"],
        "height": stats["height"],
        "temp_path": temp_path,
    }]


def download_candidate(candidate, book_dir):
    try:
        payload = http_get_bytes(candidate["url"])
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            log(f"download failed {candidate['source']} for {book_dir.name}: http {exc.code}")
        return None
    except Exception as exc:
        log(f"download failed {candidate['source']} for {book_dir.name}: {exc}")
        return None

    suffix = ".img"
    with tempfile.NamedTemporaryFile(delete=False, dir=book_dir, suffix=suffix) as tmp:
        tmp.write(payload)
        temp_path = Path(tmp.name)

    width, height = image_size(temp_path)
    size = len(payload)
    w, h = width or 0, height or 0
    bpp = size / (w * h) if w and h else 0
    if w < 200 or h < 300:
        temp_path.unlink(missing_ok=True)
        log(f"rejected tiny image from {candidate['source']} for {book_dir.name}: {size}B {w}x{h}")
        return None
    if bpp > 0 and bpp < MIN_COVER_BPP:
        temp_path.unlink(missing_ok=True)
        log(f"rejected placeholder cover from {candidate['source']} for {book_dir.name}: {size}B {w}x{h} bpp={bpp:.4f}")
        return None
    candidate["bytes"] = size
    candidate["width"] = w
    candidate["height"] = h
    candidate["temp_path"] = temp_path
    return candidate


def choose_best_candidate(book):
    calibre_cands = calibre_candidates(book)
    # If calibre found images but ALL are below the minimum, still try the fallback
    # sources — the calibre plugin may have fetched the same tiny cover that's already
    # in the library.  Only skip fallbacks when calibre produced an adequate image.
    calibre_adequate = any(
        c.get("width", 0) >= MIN_WIDTH and c.get("height", 0) >= MIN_HEIGHT
        for c in calibre_cands
    )
    if calibre_adequate:
        raw_candidates = calibre_cands
    else:
        # When calibre found images but none were adequate, supplement with external API
        # sources.  Exclude epub here — the epub cover is often the same tiny image the
        # calibre plugin also returned, or a publisher promo page.  Only include epub
        # when calibre found NOTHING at all (raw API fallback).
        api_fallbacks = (
            hardcover_candidates(book)
            + amazon_candidates(book)
            + goodreads_candidates(book)
            + openlibrary_candidates(book)
        )
        epub_fallbacks = epub_candidates(book) if not calibre_cands else []
        raw_candidates = calibre_cands + api_fallbacks + epub_fallbacks

    raw_candidates.sort(key=lambda item: item["score"], reverse=True)

    # best_fallback: largest below-min candidate seen so far; returned only if nothing
    # adequate is found.  API sources are preferred over epub — if an API gave us even a
    # below-min image, we return that rather than an adequate epub (which may be a promo
    # page or wrong-edition cover).
    best_fallback = None
    best_fallback_is_api = False

    for i, candidate in enumerate(raw_candidates):
        if candidate["score"] < MIN_CANDIDATE_SCORE:
            log(f"  skipping low-score candidate ({candidate['score']}) from {candidate.get('source','?')} for {book['book_dir'].name}")
            for leftover in raw_candidates[i:]:
                if "temp_path" in leftover:
                    leftover["temp_path"].unlink(missing_ok=True)
            break
        if "temp_path" in candidate:
            item = candidate
        else:
            item = download_candidate(candidate, book["book_dir"])
            time.sleep(REQUEST_DELAY_SECONDS)
            if not item:
                continue

        is_epub = item.get("source") == "epub"

        if item["width"] >= MIN_WIDTH and item["height"] >= MIN_HEIGHT:
            # Adequate image: return immediately — unless it's the epub and we already
            # have a better (API-sourced) fallback, in which case keep searching.
            if is_epub and best_fallback_is_api:
                item["temp_path"].unlink(missing_ok=True)
                continue
            if best_fallback:
                best_fallback["temp_path"].unlink(missing_ok=True)
            return item

        # Below minimum — keep as best fallback if largest seen so far
        item_pixels = item["width"] * item["height"]
        fallback_pixels = (best_fallback["width"] * best_fallback["height"]) if best_fallback else 0
        if item_pixels > fallback_pixels:
            if best_fallback:
                best_fallback["temp_path"].unlink(missing_ok=True)
            best_fallback = item
            best_fallback_is_api = not is_epub
        else:
            item["temp_path"].unlink(missing_ok=True)

    return best_fallback


def should_skip(book, current_stats, force):
    state = read_state(book["book_dir"])
    # Pinned books are never touched, even with --force.
    if state.get("pinned"):
        return True
    if force:
        return False
    # In small-covers-only mode, skip immediately if the cover already meets the minimum
    # AND is not a detected placeholder (e.g. Google's 9103B "no preview" images).
    if SMALL_COVERS_ONLY and current_stats["exists"] and not current_stats.get("placeholder"):
        if current_stats["width"] >= MIN_WIDTH and current_stats["height"] >= MIN_HEIGHT:
            return True
    digest = metadata_digest(book)
    if state.get("metadata_digest") != digest:
        return False
    if not current_stats["exists"]:
        return False
    if current_stats["width"] < MIN_WIDTH or current_stats["height"] < MIN_HEIGHT:
        return False
    return state.get("status") == "ok"


def should_replace(current_stats, candidate_stats, force):
    if force:
        return True
    if not current_stats["exists"]:
        return True
    if candidate_stats.get("movie_tie_in"):
        return False
    current_pixels = current_stats["width"] * current_stats["height"]
    candidate_pixels = candidate_stats["width"] * candidate_stats["height"]
    if candidate_pixels <= 0:
        return False

    current_below_min = current_stats["width"] < MIN_WIDTH or current_stats["height"] < MIN_HEIGHT
    candidate_below_min = candidate_stats["width"] < MIN_WIDTH or candidate_stats["height"] < MIN_HEIGHT

    if current_below_min:
        if not candidate_below_min:
            return True
        if (
            candidate_stats["width"] >= current_stats["width"]
            and candidate_stats["height"] >= current_stats["height"]
            and candidate_pixels >= int(max(current_pixels, 1) * 1.35)
        ):
            return True
        if candidate_pixels >= int(max(current_pixels, 1) * 1.75):
            return True
        return False

    if candidate_pixels >= int(current_pixels * 1.15):
        return True
    if candidate_stats["bytes"] >= int(current_stats["bytes"] * 1.25):
        return True
    return False


def replace_cover(cover_path, temp_path, dry_run):
    if dry_run:
        temp_path.unlink(missing_ok=True)
        return
    os.replace(temp_path, cover_path)
    os.chmod(cover_path, 0o644)
    touch_last_modified(cover_path.parent)


def touch_last_modified(book_dir):
    """Bump books.last_modified so Calibre-Web regenerates its cached cover
    thumbnails (it only re-renders a thumbnail whose book.last_modified is
    newer than the thumbnail). Without this, /cover/<id>/md keeps serving the
    old, wrong cover after a swap. One short write, connection closed right
    away (long-held metadata.db handles lock out calibredb/Calibre-Web)."""
    m = re.search(r"\((\d+)\)$", book_dir.name)
    db_path = LIBRARY_PATH / "metadata.db"
    if not m or not db_path.exists():
        return
    import sqlite3
    try:
        conn = sqlite3.connect(str(db_path), timeout=10)
        try:
            # metadata.db defines title_sort()/uuid4() triggers on books updates
            conn.create_function("title_sort", 1, lambda s: s)
            conn.create_function("uuid4", 0, lambda: "")
            conn.execute("UPDATE books SET last_modified=? WHERE id=?",
                         (datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f+00:00"), int(m.group(1))))
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        log(f"  last_modified bump failed for {book_dir.name}: {exc}")


def embed_cover_in_epub(book_dir, cover_path, dry_run):
    epub_files = list(book_dir.glob("*.epub"))
    if not epub_files:
        return
    epub_path = epub_files[0]
    if dry_run:
        log(f"  dry-run: would embed cover into {epub_path.name}")
        return
    try:
        subprocess.run(
            ["ebook-meta", str(epub_path), "--cover", str(cover_path)],
            check=True,
            capture_output=True,
            timeout=30,
        )
        log(f"  embedded cover into {epub_path.name}")
    except Exception as exc:
        log(f"  cover embed failed for {epub_path.name}: {exc}")


def process_book(book, force=False, dry_run=False):
    current = cover_stats(book["cover_path"])
    if should_skip(book, current, force):
        return "skip", f"already processed ({current['width']}x{current['height']})"

    candidate = choose_best_candidate(book)
    if not candidate:
        write_state(
            book["book_dir"],
            {
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "metadata_digest": metadata_digest(book),
                "status": "no_candidate",
            },
        )
        return "skip", "no suitable candidate found"

    decision = should_replace(current, candidate, force)
    if decision:
        replace_cover(book["cover_path"], candidate["temp_path"], dry_run)
        embed_cover_in_epub(book["book_dir"], book["cover_path"], dry_run)
        write_state(
            book["book_dir"],
            {
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "metadata_digest": metadata_digest(book),
                "status": "ok",
                "source": candidate["source"],
                "score": candidate["score"],
                "width": candidate["width"],
                "height": candidate["height"],
                "bytes": candidate["bytes"],
                "note": candidate.get("note", ""),
            },
        )
        return "updated", f"{candidate['source']} {candidate['width']}x{candidate['height']}"

    candidate["temp_path"].unlink(missing_ok=True)
    write_state(
        book["book_dir"],
        {
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "metadata_digest": metadata_digest(book),
            "status": "ok",
            "source": "kept-current",
            "width": current["width"],
            "height": current["height"],
            "bytes": current["bytes"],
        },
    )
    return "skip", f"current cover kept ({current['width']}x{current['height']})"


def refresh_once(force=False, dry_run=False, limit=0, ids=None):
    books = list_books(LIBRARY_PATH, ids=ids)
    if limit > 0:
        books = books[:limit]

    updated = 0
    skipped = 0
    log(f"scan start books={len(books)} library={LIBRARY_PATH}")
    for index, book in enumerate(books, start=1):
        status, detail = process_book(book, force=force, dry_run=dry_run)
        if status == "updated":
            updated += 1
        else:
            skipped += 1
        log(f"{index}/{len(books)} {status} {book['title']} -> {detail}")
    log(f"scan done updated={updated} skipped={skipped}")


def build_parser():
    parser = argparse.ArgumentParser(description="Refresh calibre cover.jpg files using external metadata sources.")
    parser.add_argument("--once", action="store_true", help="Run a single scan and exit.")
    parser.add_argument("--force", action="store_true", help="Replace covers even if current cover looks good.")
    parser.add_argument("--dry-run", action="store_true", help="Log decisions without replacing files.")
    parser.add_argument("--limit", type=int, default=0, help="Process only the first N books.")
    parser.add_argument("--ids", type=str, default="", help="Comma-separated calibre book IDs to process (default: all).")
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    once = args.once or bool_arg(os.getenv("CALIBRE_COVER_ONCE", "false"))
    force = args.force or FORCE_ALL
    dry_run = args.dry_run or DRY_RUN
    limit = args.limit or MAX_BOOKS_PER_RUN
    ids = [int(x.strip()) for x in args.ids.split(",") if x.strip().isdigit()] if args.ids else None

    if once:
        refresh_once(force=force, dry_run=dry_run, limit=limit, ids=ids)
        return

    log(
        "starting "
        f"poll={POLL_MINUTES}m library={LIBRARY_PATH} min={MIN_WIDTH}x{MIN_HEIGHT} "
        f"force={force} dry_run={dry_run} limit={limit or 'all'} small_only={SMALL_COVERS_ONLY}"
    )
    while True:
        try:
            refresh_once(force=force, dry_run=dry_run, limit=limit, ids=ids)
        except Exception as exc:
            log(f"unexpected error: {exc}")
        time.sleep(max(POLL_MINUTES, 1) * 60)


if __name__ == "__main__":
    main()
