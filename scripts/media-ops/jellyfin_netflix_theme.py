#!/usr/bin/env python3
"""
Idempotente: aplica vía API lo que docs/JELLYFIN_NETFLIX_UI.md describe como pasos manuales
(metadata en idioma original + tema visual Netflix) -- para que sobreviva a una instalación
nueva sin repetir los clicks a mano. Lee/compara antes de escribir; si ya está todo aplicado,
no hace ninguna llamada de escritura.

No instala plugins (Media Bar / Home Screen Sections / File Transformation / Plugin Pages) --
eso requiere elegir versión de plugin compatible con el targetAbi del server instalado, que es
justo el tipo de cosa que se rompe en silencio si se automatiza a ciegas (ver
docs/JELLYFIN_NETFLIX_UI.md, sección de troubleshooting). Si faltan, este script lo avisa y
deja el link al repo para instalarlos a mano una vez.

Uso:
    JELLYFIN_URL=http://localhost:8096 JELLYFIN_API_KEY=$JELLYFIN_API_KEY python3 jellyfin_netflix_theme.py [--dry-run]
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

JELLYFIN_URL = os.environ.get("JELLYFIN_URL", "http://jellyfin:8096").rstrip("/")
JELLYFIN_API_KEY = os.environ.get("JELLYFIN_API_KEY", "")
METADATA_LANGUAGE = os.environ.get("JELLYFIN_METADATA_LANGUAGE", "en")
METADATA_COUNTRY = os.environ.get("JELLYFIN_METADATA_COUNTRY", "US")
# Tema propio estilo Apple TV, inline (sin CDN de terceros que pueda cambiar o caerse).
# JELLYFIN_THEME_CSS_URL sigue funcionando para volver a un tema remoto (ej. NetFin:
# https://cdn.jsdelivr.net/gh/ya0903/NetFin@main/netfin.css) -- tiene prioridad si está seteada.
THEME_CSS_URL = os.environ.get("JELLYFIN_THEME_CSS_URL", "")
THEME_CSS_FILE = os.environ.get(
    "JELLYFIN_THEME_CSS_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "jellyfin-apple.css")
)
# Orden de la home (plugin Home Screen Sections). Lo que no está en la lista se desactiva:
# sin esto todas las secciones quedan con OrderIndex=999 (orden arbitrario) y se repiten
# "A continuación" / "Seguir viendo" / "Seguir viendo / A continuación".
HOME_SECTIONS_ORDER = [
    "ContinueWatchingNextUp", "RecentlyAddedMovies", "RecentlyAddedShows", "BecauseYouWatched",
    "MyList", "Genre", "WatchAgain", "MyMedia",
]


def theme_css() -> str:
    if THEME_CSS_URL:
        return f'@import url("{THEME_CSS_URL}");'
    with open(THEME_CSS_FILE, encoding="utf-8") as f:
        return f.read()
PLUGIN_REPO_NAME = os.environ.get("JELLYFIN_PLUGIN_REPO_NAME", "IAmParadox27 Plugins")
PLUGIN_REPO_URL = os.environ.get(
    "JELLYFIN_PLUGIN_REPO_URL", "https://www.iamparadox.dev/jellyfin/plugins/manifest.json"
)
EXPECTED_PLUGINS = ["Media Bar", "Home Screen Sections", "File Transformation", "Plugin Pages"]

DRY_RUN = "--dry-run" in sys.argv


def log(msg: str) -> None:
    print(msg, flush=True)


def api(method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
    url = f"{JELLYFIN_URL}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("X-Emby-Token", JELLYFIN_API_KEY)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def get_json(path: str):
    status, body = api("GET", path)
    if status >= 300:
        raise RuntimeError(f"GET {path} -> HTTP {status}: {body[:300]!r}")
    return json.loads(body) if body else None


def post(path: str, body: dict, what: str) -> None:
    if DRY_RUN:
        log(f"would-post {what}")
        return
    status, resp_body = api("POST", path, body)
    if status >= 300:
        raise RuntimeError(f"POST {path} ({what}) -> HTTP {status}: {resp_body[:300]!r}")
    log(f"set   {what}")


def sync_server_metadata_language(cfg: dict) -> None:
    if cfg.get("PreferredMetadataLanguage") == METADATA_LANGUAGE and cfg.get(
        "MetadataCountryCode"
    ) == METADATA_COUNTRY:
        log("ok    server: metadata language/country ya está en " + METADATA_LANGUAGE)
        return
    cfg["PreferredMetadataLanguage"] = METADATA_LANGUAGE
    cfg["MetadataCountryCode"] = METADATA_COUNTRY
    post("/System/Configuration", cfg, "server: metadata language/country")


def sync_plugin_repository(cfg: dict) -> None:
    repos = cfg.setdefault("PluginRepositories", [])
    if any(r.get("Url") == PLUGIN_REPO_URL for r in repos):
        log(f"ok    server: repo de plugins '{PLUGIN_REPO_NAME}' ya registrado")
        return
    repos.append({"Name": PLUGIN_REPO_NAME, "Url": PLUGIN_REPO_URL, "Enabled": True})
    post("/System/Configuration", cfg, f"server: agregado repo de plugins '{PLUGIN_REPO_NAME}'")


def sync_libraries() -> None:
    folders = get_json("/Library/VirtualFolders") or []
    for folder in folders:
        name = folder.get("Name")
        item_id = folder.get("ItemId")
        opts = folder.get("LibraryOptions", {})
        needs_update = (
            not opts.get("EnableInternetProviders")
            or opts.get("PreferredMetadataLanguage") != METADATA_LANGUAGE
            or opts.get("MetadataCountryCode") != METADATA_COUNTRY
        )
        if not needs_update:
            log(f"ok    library '{name}': internet providers + idioma ya están correctos")
            continue
        opts["EnableInternetProviders"] = True
        opts["PreferredMetadataLanguage"] = METADATA_LANGUAGE
        opts["MetadataCountryCode"] = METADATA_COUNTRY
        post(
            f"/Library/VirtualFolders/LibraryOptions?id={item_id}",
            {"Id": item_id, "LibraryOptions": opts},
            f"library '{name}': EnableInternetProviders=true, idioma={METADATA_LANGUAGE}",
        )


def sync_branding(css: str) -> None:
    branding = get_json("/Branding/Configuration") or {}
    if (branding.get("CustomCss") or "") == css:
        log("ok    branding: CustomCss ya tiene el tema")
        return
    branding["CustomCss"] = css
    # Reading is /Branding/Configuration; writing is the named config endpoint (Jellyfin
    # 10.11 answers 405 to a POST on the read path).
    post("/System/Configuration/branding", branding, "branding: CustomCss con el tema (pantalla de login)")


def sync_user_display_prefs(css: str) -> None:
    users = get_json("/Users") or []
    for user in users:
        user_id = user.get("Id")
        name = user.get("Name")
        prefs = get_json(f"/DisplayPreferences/usersettings?userId={user_id}&client=emby") or {}
        custom = prefs.setdefault("CustomPrefs", {})
        # enableBackdrops: el tema depende del backdrop detrás de cada ficha (default del
        # cliente: apagado -> fichas sobre negro liso).
        if custom.get("customCss") == css and custom.get("enableBackdrops") == "true":
            log(f"ok    usuario '{name}': customCss + backdrops ya aplicados")
            continue
        custom["customCss"] = css
        custom["enableBackdrops"] = "true"
        post(
            f"/DisplayPreferences/usersettings?userId={user_id}&client=emby",
            prefs,
            f"usuario '{name}': customCss + backdrops (esto es lo que realmente pinta la app, no solo el login)",
        )


def sync_home_sections() -> None:
    plugin = next((p for p in (get_json("/Plugins") or []) if p.get("Name") == "Home Screen Sections"), None)
    if not plugin:
        return
    path = f"/Plugins/{plugin['Id']}/Configuration"
    cfg = get_json(path) or {}
    changed = False
    for s in cfg.get("SectionSettings") or []:
        sid = s.get("SectionId")
        want_enabled = sid in HOME_SECTIONS_ORDER
        want_order = HOME_SECTIONS_ORDER.index(sid) + 1 if want_enabled else s.get("OrderIndex", 999)
        if s.get("Enabled") != want_enabled or s.get("OrderIndex") != want_order:
            s["Enabled"], s["OrderIndex"] = want_enabled, want_order
            changed = True
    if not changed:
        log("ok    home: secciones ya ordenadas")
        return
    post(path, cfg, "home: orden de secciones (el plugin cachea 24h: reiniciar Jellyfin para verlo ya)")


def sync_media_bar() -> None:
    # Trailers del hero = iframes de YouTube (~2-4 MB de JS + 2 embeds) que traban el hilo
    # principal y demoraban ~5s las filas de la home; en iPhone/iPad es lo que más pesa.
    plugin = next((p for p in (get_json("/Plugins") or []) if p.get("Name") == "Media Bar"), None)
    if not plugin:
        return
    path = f"/Plugins/{plugin['Id']}/Configuration"
    cfg = get_json(path) or {}
    web = cfg.setdefault("WebConfig", {})
    if web.get("EnableTrailers") is False:
        log("ok    media bar: trailers de YouTube ya apagados")
        return
    web["EnableTrailers"] = False
    post(path, cfg, "media bar: trailers de YouTube apagados (carga de la home)")


def check_plugins() -> None:
    installed = {p.get("Name") for p in (get_json("/Plugins") or [])}
    missing = [p for p in EXPECTED_PLUGINS if p not in installed]
    if missing:
        log(
            "aviso plugins faltantes (instalar a mano una vez desde Dashboard > Complementos, "
            f"repo '{PLUGIN_REPO_NAME}'): {', '.join(missing)}"
        )
    else:
        log("ok    plugins: Media Bar / Home Screen Sections / File Transformation / Plugin Pages instalados")


def main() -> int:
    if not JELLYFIN_API_KEY:
        log("JELLYFIN_API_KEY vacío -- generá una en Jellyfin (Dashboard > API Keys) y pegala en .env.")
        return 1

    cfg = get_json("/System/Configuration") or {}
    sync_server_metadata_language(cfg)
    # Re-leer por si sync_server_metadata_language ya escribió (evita pisar con el cfg viejo).
    cfg = get_json("/System/Configuration") or {}
    sync_plugin_repository(cfg)

    sync_libraries()
    css = theme_css()
    sync_branding(css)
    sync_user_display_prefs(css)
    sync_home_sections()
    sync_media_bar()
    check_plugins()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
