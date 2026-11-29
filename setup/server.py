"""videoteca first-run wizard and home page.

Serves http://localhost:8099 (bound to 127.0.0.1 on the host by compose.installer.yaml).
On first run it asks for a name and a password, then sets up Jellyfin, Calibre-Web
(Bookflix) and Audiobookshelf with that one account, through their own APIs:

  Jellyfin        startup wizard, Movies + Shows libraries, hourly scan, API key, theme
  Calibre-Web     empty Calibre library, admin renamed to you, uploads on
  Audiobookshelf  root user, Audiobooks library, hourly scan

After that, the same page is the home page: links to the three apps, the addresses for
your TV and phone, the folders to put things in, and a "check for new files" button.

Stdlib only. Runs on the Python bundled with calibre (`calibre-debug server.py`), because it
also needs `calibredb` to create the empty ebook library.

Safety: setup requests must be JSON with the X-Videoteca header (a web page on another site
can't send that without a CORS preflight, which this server never approves) and must come
to localhost; passwords are never logged or written to disk outside the Docker volume.
"""
from __future__ import annotations

import html
import http.cookiejar
import json
import os
import re
import runpy
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
STATE_DIR = os.environ.get("STATE_DIR", "/state")
STATE_FILE = os.path.join(STATE_DIR, "state.json")
SECRETS_FILE = os.path.join(STATE_DIR, "secrets.json")  # inside the Docker volume only
HOST_ENV = os.environ.get("HOST_ENV", "/host.env")
BOOKS = os.environ.get("BOOKS_DIR", "/books")
CALIBREDB = os.environ.get("CALIBREDB", "/opt/calibre/calibredb")
THEME_SCRIPT = os.environ.get("THEME_SCRIPT", "/media-ops/jellyfin_netflix_theme.py")

JELLYFIN = os.environ.get("JELLYFIN_URL", "http://jellyfin:8096")
CALIBRE_WEB = os.environ.get("CALIBRE_WEB_URL", "http://calibre-web:8083")
ABS = os.environ.get("AUDIOBOOKSHELF_URL", "http://audiobookshelf:80")
PUID = int(os.environ.get("PUID", "1000"))
PGID = int(os.environ.get("PGID", "1000"))

JF_AUTH = 'MediaBrowser Client="videoteca setup", Device="setup", DeviceId="videoteca-setup", Version="1.0"'
HOUR_TICKS = 36_000_000_000  # Jellyfin IntervalTrigger unit: 100 ns

STEPS = ["wait", "jellyfin", "books", "audiobooks", "finish"]
_lock = threading.Lock()


def log(msg: str) -> None:
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


# ---------------------------------------------------------------- state

def load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def set_state(**kw) -> dict:
    with _lock:
        st = load(STATE_FILE)
        st.update(kw)
        save(STATE_FILE, st)
        return st


def set_step(step: str, status: str, note: str = "") -> None:
    with _lock:
        st = load(STATE_FILE)
        st.setdefault("steps", {})[step] = {"status": status, "note": note}
        save(STATE_FILE, st)


# ---------------------------------------------------------------- http helpers

class HTTPError(Exception):
    def __init__(self, code: int, body: str, url: str):
        super().__init__(f"HTTP {code} from {url}: {body[:300]}")
        self.code = code
        self.body = body


def request(method: str, url: str, body=None, headers=None, opener=None, form=False, timeout=60, retry=True):
    headers = dict(headers or {})
    data = None
    if body is not None:
        if form:
            data = urllib.parse.urlencode(body, doseq=True).encode()
            headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        else:
            data = json.dumps(body).encode()
            headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    # Apps restart themselves now and then (Jellyfin once on its very first start, Calibre-Web
    # after some settings). A refused connection means the request never arrived, so it's safe
    # to retry even a POST.
    give_up = time.time() + 180
    while True:
        try:
            with (opener or urllib.request.build_opener()).open(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as e:
            raise HTTPError(e.code, e.read().decode("utf-8", "replace"), url) from None
        except urllib.error.URLError as e:
            if not retry or not isinstance(e.reason, ConnectionRefusedError) or time.time() > give_up:
                raise
            time.sleep(5)
    if raw and raw.lstrip()[:1] in "{[":
        try:
            return json.loads(raw)
        except ValueError:
            pass
    return raw


def reachable(url: str) -> bool:
    try:
        request("GET", url, timeout=8, retry=False)
        return True
    except Exception:
        return False


def wait_for(url: str, seconds: int) -> None:
    end = time.time() + seconds
    while time.time() < end:
        if reachable(url):
            return
        time.sleep(5)
    raise RuntimeError(f"{url} didn't answer within {seconds // 60} minutes")


# ---------------------------------------------------------------- locale

def parse_locale(loc: str) -> tuple[str, str, str]:
    """'es-AR' -> ('es', 'AR', 'es-AR'); 'en' -> ('en', 'US', 'en-US')."""
    m = re.match(r"^([a-zA-Z]{2,3})(?:[-_]([a-zA-Z]{2}))?", loc or "en")
    lang = (m.group(1) if m else "en").lower()
    country = (m.group(2) or "").upper() if m else ""
    if not country:
        country = {"en": "US", "es": "ES", "pt": "BR", "fr": "FR", "de": "DE", "it": "IT"}.get(lang, "US")
    return lang, country, f"{lang}-{country}"


# ---------------------------------------------------------------- .env on the host

def write_host_env(values: dict) -> None:
    """Set KEY=value lines in the mounted .env, in place (a bind-mounted file can't be renamed)."""
    try:
        with open(HOST_ENV, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except OSError as e:
        log(f"warning: can't read {HOST_ENV} ({e}); the Jellyfin API key stays only in the volume")
        return
    for key, val in values.items():
        for i, line in enumerate(lines):
            if line.startswith(key + "="):
                lines[i] = f"{key}={val}"
                break
        else:
            lines.append(f"{key}={val}")
    with open(HOST_ENV, "r+", encoding="utf-8") as f:
        f.seek(0)
        f.write("\n".join(lines))
        f.truncate()


# ---------------------------------------------------------------- Jellyfin

def jf_token_headers(token: str) -> dict:
    return {"X-Emby-Authorization": f'{JF_AUTH}, Token="{token}"'}


def jf_login(name: str, password: str) -> str:
    r = request("POST", f"{JELLYFIN}/Users/AuthenticateByName", {"Username": name, "Pw": password},
                headers={"X-Emby-Authorization": JF_AUTH})
    return r["AccessToken"]


def setup_jellyfin(name: str, password: str, locale: str) -> dict:
    lang, country, culture = parse_locale(locale)
    info = request("GET", f"{JELLYFIN}/System/Info/Public")
    if not info.get("StartupWizardCompleted"):
        request("POST", f"{JELLYFIN}/Startup/Configuration",
                {"UICulture": culture, "MetadataCountryCode": country, "PreferredMetadataLanguage": lang})
        request("GET", f"{JELLYFIN}/Startup/User")  # Jellyfin creates the first user on this read
        request("POST", f"{JELLYFIN}/Startup/User", {"Name": name, "Password": password})
        # Remote access here means "from outside your home network"; your TV and phone at
        # home still work. No automatic port mapping on the router.
        request("POST", f"{JELLYFIN}/Startup/RemoteAccess",
                {"EnableRemoteAccess": False, "EnableAutomaticPortMapping": False})
        request("POST", f"{JELLYFIN}/Startup/Complete")
        log("jellyfin: first user created")
    try:
        token = jf_login(name, password)
    except HTTPError as e:
        if e.code == 401:
            raise RuntimeError("Jellyfin was already set up with another name or password. "
                               "Use the same ones, or reset Jellyfin (see docs/TROUBLESHOOTING.md).") from None
        raise
    h = jf_token_headers(token)

    have = {f.get("Name") for f in request("GET", f"{JELLYFIN}/Library/VirtualFolders", headers=h) or []}
    for lib_name, ctype, path in (("Movies", "movies", "/media/movies"), ("Shows", "tvshows", "/media/series")):
        if lib_name in have:
            continue
        opts = {"LibraryOptions": {
            "EnableRealtimeMonitor": True,
            "PreferredMetadataLanguage": lang,
            "MetadataCountryCode": country,
            "PathInfos": [{"Path": path}],
        }}
        q = urllib.parse.urlencode({"name": lib_name, "collectionType": ctype, "refreshLibrary": "false"})
        request("POST", f"{JELLYFIN}/Library/VirtualFolders?{q}", opts, headers=h)
        log(f"jellyfin: library {lib_name} -> {path}")

    # New files dropped into a Windows/Mac folder don't always reach the container as file
    # events, so scan every hour as well (cheap when nothing changed).
    for task in request("GET", f"{JELLYFIN}/ScheduledTasks?isHidden=false", headers=h) or []:
        if task.get("Key") == "RefreshLibrary":
            triggers = [t for t in task.get("Triggers", []) if t.get("Type") != "IntervalTrigger"]
            triggers.append({"Type": "IntervalTrigger", "IntervalTicks": HOUR_TICKS})
            request("POST", f"{JELLYFIN}/ScheduledTasks/{task['Id']}/Triggers", triggers, headers=h)
            log("jellyfin: library scan every hour")

    keys = request("GET", f"{JELLYFIN}/Auth/Keys", headers=h).get("Items", [])
    key = next((k["AccessToken"] for k in keys if k.get("AppName") == "videoteca"), None)
    if not key:
        request("POST", f"{JELLYFIN}/Auth/Keys?app=videoteca", headers=h)
        keys = request("GET", f"{JELLYFIN}/Auth/Keys", headers=h).get("Items", [])
        key = next(k["AccessToken"] for k in keys if k.get("AppName") == "videoteca")
    write_host_env({"JELLYFIN_API_KEY": key, "JELLYFIN_USERNAME": name})

    note = ""
    if os.path.exists(THEME_SCRIPT):
        env_backup = dict(os.environ)
        os.environ.update({"JELLYFIN_URL": JELLYFIN, "JELLYFIN_API_KEY": key,
                           "JELLYFIN_METADATA_LANGUAGE": lang, "JELLYFIN_METADATA_COUNTRY": country})
        try:
            runpy.run_path(THEME_SCRIPT, run_name="videoteca_theme")["main"]()
            log("jellyfin: videoteca theme applied")
        except Exception as e:  # the theme is nice to have; the library works without it
            note = "theme"
            log(f"jellyfin: theme not applied: {e}")
        finally:
            os.environ.clear()
            os.environ.update(env_backup)
    return {"jellyfin_key": key, "note": note}


def jellyfin_rescan(key: str) -> None:
    request("POST", f"{JELLYFIN}/Library/Refresh", headers={"X-Emby-Token": key})


# ---------------------------------------------------------------- Calibre-Web (Bookflix)

class Form:
    """The first <form> on a page that has field `marker`: its fields as Calibre-Web would send them."""

    INPUT = re.compile(r"<(input|select|textarea)\b([^>]*)>(.*?)(?=<(?:input|select|textarea|/form)\b)", re.S | re.I)
    ATTR = re.compile(r'([\w-]+)\s*=\s*"([^"]*)"|([\w-]+)\s*=\s*\'([^\']*)\'|\b([\w-]+)\b(?!\s*=)', re.S)

    def __init__(self, page: str, marker: str):
        forms = re.findall(r"<form\b.*?</form>", page, re.S | re.I)
        body = next((f for f in forms if f'name="{marker}"' in f), None)
        if body is None:
            raise RuntimeError(f"Calibre-Web page has no form with field {marker!r}")
        self.fields: list[tuple[str, str]] = []
        for tag, attrs, rest in self.INPUT.findall(body):
            a = {}
            for k1, v1, k2, v2, flag in self.ATTR.findall(attrs):
                if k1:
                    a[k1.lower()] = html.unescape(v1)
                elif k2:
                    a[k2.lower()] = html.unescape(v2)
                elif flag:
                    a[flag.lower()] = ""
            name = a.get("name")
            if not name:
                continue
            tag = tag.lower()
            if tag == "select":
                opts = re.findall(r'<option\b([^>]*)>', rest, re.I)
                val = None
                for o in opts:
                    if re.search(r"\bselected\b", o, re.I):
                        m = re.search(r'value\s*=\s*"([^"]*)"', o)
                        val = html.unescape(m.group(1)) if m else ""
                        break
                if val is None and opts:
                    m = re.search(r'value\s*=\s*"([^"]*)"', opts[0])
                    val = html.unescape(m.group(1)) if m else ""
                if "multiple" in a:
                    continue
                self.fields.append((name, val or ""))
            elif tag == "textarea":
                self.fields.append((name, html.unescape(rest.split("</textarea>")[0])))
            else:
                typ = a.get("type", "text").lower()
                if typ in ("submit", "button", "file", "image", "reset"):
                    continue
                if typ in ("checkbox", "radio"):
                    if "checked" in a:
                        self.fields.append((name, a.get("value", "on")))
                    continue
                self.fields.append((name, a.get("value", "")))

    def has(self, name: str) -> bool:
        return any(k == name for k, _ in self.fields)

    def get(self, name: str, default: str = "") -> str:
        return next((v for k, v in self.fields if k == name), default)

    def set(self, name: str, value) -> None:
        self.fields = [(k, v) for k, v in self.fields if k != name]
        if value is not None and value is not False:
            self.fields.append((name, "on" if value is True else str(value)))


def cw_session():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def cw_login(op, user: str, password: str) -> bool:
    page = request("GET", f"{CALIBRE_WEB}/login", opener=op)
    f = Form(page, "username")
    f.set("username", user)
    f.set("password", password)
    f.set("remember_me", True)
    after = request("POST", f"{CALIBRE_WEB}/login", f.fields, opener=op, form=True)
    return 'name="username"' not in after or "/logout" in after


def init_calibre_library() -> None:
    if os.path.exists(os.path.join(BOOKS, "metadata.db")):
        return
    # calibredb creates an empty library the first time it opens a folder without one.
    subprocess.run([CALIBREDB, "list", "--with-library", BOOKS, "--limit", "1"],
                   check=True, capture_output=True, timeout=300)
    for root, dirs, files in os.walk(BOOKS):
        for n in dirs + files:
            try:
                os.chown(os.path.join(root, n), PUID, PGID)
            except OSError:
                pass
    try:
        os.chown(BOOKS, PUID, PGID)
    except OSError:
        pass
    log("books: empty Calibre library created")


def setup_calibre_web(name: str, password: str, locale: str) -> dict:
    lang = parse_locale(locale)[0]
    init_calibre_library()
    op = cw_session()
    if not cw_login(op, "admin", "admin123"):
        if cw_login(op, name, password):
            log("books: already set up with this account")
            return {}
        raise RuntimeError("Calibre-Web was already set up with another name or password.")

    # 1. Point Calibre-Web at the library.
    page = request("GET", f"{CALIBRE_WEB}/admin/dbconfig", opener=op)
    f = Form(page, "config_calibre_dir")
    f.set("config_calibre_dir", "/books")
    request("POST", f"{CALIBRE_WEB}/admin/dbconfig", f.fields, opener=op, form=True)
    log("books: library folder set")

    # 2. Uploads on (that's how ebooks get in from the browser), simple passwords allowed.
    page = request("GET", f"{CALIBRE_WEB}/admin/config", opener=op)
    f = Form(page, "config_port")
    f.set("config_uploading", True)
    if f.has("config_password_policy") or "config_password_policy" in page:
        f.set("config_password_policy", None)
    # The page's own JS saves this form to /admin/ajaxconfig (GET-only /admin/config).
    r = request("POST", f"{CALIBRE_WEB}/admin/ajaxconfig", f.fields, opener=op, form=True)
    bad = [x.get("message") for x in (r.get("result") or []) if x.get("type") == "danger"] if isinstance(r, dict) else []
    if bad:
        raise RuntimeError("Calibre-Web settings: " + "; ".join(bad))
    if isinstance(r, dict) and r.get("reboot"):
        # Re-sending some fields as-is (an empty string where it stored None) is enough
        # for Calibre-Web to restart itself. Harmless: wait until it answers again.
        time.sleep(5)
        wait_for(f"{CALIBRE_WEB}/login", 300)
        op = cw_session()
        if not cw_login(op, "admin", "admin123"):
            raise RuntimeError("Calibre-Web didn't come back after saving its settings.")
    log("books: uploads on")

    # 3. The default admin becomes you.
    page = request("GET", f"{CALIBRE_WEB}/admin/user/1", opener=op)
    f = Form(page, "name")
    f.set("name", name)
    f.set("password", password)
    if not f.get("email"):
        f.set("email", re.sub(r"[^a-z0-9]+", ".", name.lower()).strip(".") + "@example.com")
    if f.has("locale") or "name=\"locale\"" in page:
        f.set("locale", "es" if lang == "es" else "en")
    for role in ("upload_role", "download_role", "edit_role", "viewer_role", "edit_shelf_role", "admin_role"):
        if f'name="{role}"' in page:
            f.set(role, True)
    after = request("POST", f"{CALIBRE_WEB}/admin/user/1", f.fields, opener=op, form=True)
    m = re.search(r'class="alert[^"]*alert-danger[^"]*"[^>]*>(.*?)</div>', after, re.S)
    if m:
        raise RuntimeError("Calibre-Web: " + re.sub(r"<[^>]+>|\s+", " ", m.group(1)).strip())
    if not cw_login(cw_session(), name, password):
        raise RuntimeError("Calibre-Web didn't accept the new name and password.")
    log("books: account renamed and password set")
    return {}


# ---------------------------------------------------------------- Audiobookshelf

def abs_login(name: str, password: str) -> str:
    r = request("POST", f"{ABS}/login", {"username": name, "password": password})
    user = r.get("user", {})
    return user.get("accessToken") or user.get("token")


def setup_audiobookshelf(name: str, password: str, locale: str) -> dict:
    lang = parse_locale(locale)[0]
    status = request("GET", f"{ABS}/status")
    if not status.get("isInit"):
        request("POST", f"{ABS}/init", {"newRoot": {"username": name, "password": password}})
        log("audiobooks: first user created")
    try:
        token = abs_login(name, password)
    except HTTPError as e:
        if e.code == 401:
            raise RuntimeError("Audiobookshelf was already set up with another name or password.") from None
        raise
    h = {"Authorization": f"Bearer {token}"}
    libs = request("GET", f"{ABS}/api/libraries", headers=h).get("libraries", [])
    lib = next((l for l in libs if l.get("name") == "Audiobooks"), None)
    if not lib:
        lib = request("POST", f"{ABS}/api/libraries", {
            "name": "Audiobooks", "folders": [{"fullPath": "/audiobooks"}], "mediaType": "book",
            "settings": {"autoScanCronExpression": "0 * * * *"},
        }, headers=h)
        log("audiobooks: library -> /audiobooks, scanned every hour")
    if lang != "en":
        try:
            request("PATCH", f"{ABS}/api/settings", {"language": lang}, headers=h)
        except Exception as e:
            log(f"audiobooks: language not set: {e}")
    return {"abs_library": lib.get("id")}


def abs_rescan(name: str, password: str, lib_id: str) -> None:
    token = abs_login(name, password)
    request("POST", f"{ABS}/api/libraries/{lib_id}/scan", headers={"Authorization": f"Bearer {token}"})


# ---------------------------------------------------------------- the run

def run_setup(name: str, password: str, locale: str) -> None:
    secrets = {"name": name, "password": password, "locale": locale}
    try:
        set_step("wait", "running")
        wait_for(f"{JELLYFIN}/health", 900)
        wait_for(f"{CALIBRE_WEB}/login", 1200)
        wait_for(f"{ABS}/healthcheck", 900)
        set_step("wait", "done")

        for step, fn in (("jellyfin", setup_jellyfin), ("books", setup_calibre_web),
                         ("audiobooks", setup_audiobookshelf)):
            set_step(step, "running")
            out = fn(name, password, locale)
            secrets.update({k: v for k, v in out.items() if k != "note"})
            set_step(step, "done", out.get("note", ""))

        set_step("finish", "running")
        save(SECRETS_FILE, secrets)
        set_step("finish", "done")
        set_state(configured=True, running=False, error="", user=name, locale=locale,
                  configured_at=time.strftime("%Y-%m-%d %H:%M"))
        log("setup finished")
    except Exception as e:
        traceback.print_exc()
        st = load(STATE_FILE)
        for s, v in st.get("steps", {}).items():
            if v.get("status") == "running":
                set_step(s, "failed")
        set_state(running=False, error=str(e))


def app_status() -> dict:
    return {
        "jellyfin": reachable(f"{JELLYFIN}/health"),
        "books": reachable(f"{CALIBRE_WEB}/login"),
        "audiobooks": reachable(f"{ABS}/healthcheck"),
    }


# ---------------------------------------------------------------- web server

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}


class Handler(BaseHTTPRequestHandler):
    server_version = "videoteca-setup"

    def log_message(self, fmt, *args):  # keep docker logs to what matters
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, data) -> None:
        self._send(code, json.dumps(data).encode(), "application/json")

    def _local_host(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("localhost", "127.0.0.1", "::1")

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/state":
            st = load(STATE_FILE)
            self._json(200, {
                "configured": bool(st.get("configured")), "running": bool(st.get("running")),
                "error": st.get("error", ""), "steps": st.get("steps", {}), "order": STEPS,
                "user": st.get("user", ""),
                "apps": app_status() if "apps" in self.path else None,
                "ports": {"jellyfin": os.environ.get("JELLYFIN_PORT", "8096"),
                          "books": os.environ.get("CALIBRE_WEB_PORT", "8083"),
                          "audiobooks": os.environ.get("AUDIOBOOKSHELF_PORT", "13378")},
                "lan_ip": os.environ.get("HOST_LAN_IP", ""),
                "data_root": os.environ.get("HOST_DATA_ROOT_SHOWN", ""),
            })
            return
        if path in ("/", "/index.html"):
            path = "/index.html"
        full = os.path.normpath(os.path.join(WEB, path.lstrip("/")))
        if not full.startswith(WEB + os.sep) or not os.path.isfile(full):
            self._send(404, b"not found", "text/plain")
            return
        with open(full, "rb") as f:
            self._send(200, f.read(), TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if (not self._local_host() or self.headers.get("X-Videoteca") != "1"
                or not (self.headers.get("Content-Type") or "").startswith("application/json")):
            self._json(403, {"error": "forbidden"})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(n, 10_000)) or b"{}")
        except ValueError:
            self._json(400, {"error": "bad json"})
            return

        if path == "/api/setup":
            name = str(body.get("name", "")).strip()
            password = str(body.get("password", ""))
            locale = str(body.get("locale", "en"))[:20]
            if not re.fullmatch(r"[\w .'-]{1,40}", name, re.U):
                self._json(400, {"error": "name"})
                return
            if len(password) < 6 or len(password) > 128:
                self._json(400, {"error": "password"})
                return
            with _lock:
                st = load(STATE_FILE)
                if st.get("configured") or st.get("running"):
                    self._json(409, {"error": "already"})
                    return
                st.update(running=True, error="", steps={})
                save(STATE_FILE, st)
            threading.Thread(target=run_setup, args=(name, password, locale), daemon=True).start()
            self._json(202, {"ok": True})
            return

        if path == "/api/rescan":
            st, sec = load(STATE_FILE), load(SECRETS_FILE)
            if not st.get("configured"):
                self._json(409, {"error": "not configured"})
                return
            done = []
            try:
                jellyfin_rescan(sec["jellyfin_key"])
                done.append("jellyfin")
            except Exception as e:
                log(f"rescan jellyfin: {e}")
            try:
                abs_rescan(sec["name"], sec["password"], sec["abs_library"])
                done.append("audiobooks")
            except Exception as e:
                log(f"rescan audiobooks: {e}")
            self._json(200, {"done": done})
            return

        self._json(404, {"error": "not found"})


def main() -> int:
    os.makedirs(STATE_DIR, exist_ok=True)
    st = load(STATE_FILE)
    if st.get("running"):  # the container restarted mid-setup: let the person try again
        set_state(running=False, error="Setup was interrupted. Press the button to try again.")
    sec = load(SECRETS_FILE)
    if st.get("configured") and sec.get("jellyfin_key"):
        # A reinstall can bring a fresh .env while the settings volume is already set up:
        # put the Jellyfin key back so media-ops gets it on the next `docker compose up -d`.
        try:
            with open(HOST_ENV, encoding="utf-8") as f:
                has_key = re.search(r"(?m)^JELLYFIN_API_KEY[=]\S+", f.read())
            if not has_key:
                write_host_env({"JELLYFIN_API_KEY": sec["jellyfin_key"], "JELLYFIN_USERNAME": sec.get("name", "")})
                log("restored JELLYFIN_API_KEY in .env")
        except OSError:
            pass
    port = int(os.environ.get("LISTEN_PORT", "8099"))
    log(f"videoteca setup listening on :{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
