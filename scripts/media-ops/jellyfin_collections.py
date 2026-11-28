#!/usr/bin/env python3
"""
Colecciones de Jellyfin por reglas (genero / keywords de TMDb / rating), mantenidas solas.

Por que: Moonfin (Samsung TV) muestra cualquier coleccion como fila del home, pero una
coleccion de Jellyfin es una lista fija. Este job la recalcula cada hora contra la libreria
actual: agrega lo nuevo que matchea, saca lo que ya no esta (ej. lo que borro
watched_movie_cleaner) o dejo de matchear. Alternativa a los plugins SmartLists/Moonbase
sin instalar codigo de terceros en el servidor.

Reglas: jellyfin_collections.json (al lado de este script; ver su "_doc"). Una pelicula
entra si cumple TODAS las condiciones presentes, salvo any_tags y title_regex, que entre
si son OR (o tiene uno de esos keywords, o el titulo matchea).

Solo toca colecciones que creo el mismo (ids en el state file). Una coleccion hecha a mano
con el mismo nombre se deja quieta y se avisa en el log.

Env: JELLYFIN_URL, JELLYFIN_API_KEY, JELLYFIN_COLLECTIONS_ACT (default true; false = solo
loguea), JELLYFIN_COLLECTIONS_RULES (path del json).
State: ~/.local/state/media-ops/jellyfin_collections_state.json  {nombre: collection_id}
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

URL = os.environ.get("JELLYFIN_URL", "http://jellyfin:8096").rstrip("/")
KEY = os.environ.get("JELLYFIN_API_KEY", "")
ACT = os.environ.get("JELLYFIN_COLLECTIONS_ACT", "true").strip().lower() in {"1", "true", "yes"}
RULES = Path(os.environ.get("JELLYFIN_COLLECTIONS_RULES", str(Path(__file__).with_name("jellyfin_collections.json"))))
STATE_DIR = Path(os.environ.get("JELLYFIN_COLLECTIONS_STATE_DIR", str(Path.home() / ".local" / "state" / "media-ops")))
STATE_FILE = STATE_DIR / "jellyfin_collections_state.json"
DEFAULT_MIN_ITEMS = 5
CHUNK = 50  # ids por request (limite practico de largo de URL)

# Algunas peliculas quedaron con metadata en espanol de un idioma de libreria anterior.
GENRE_ALIASES = {
    "terror": "horror", "acción": "action", "accion": "action", "comedia": "comedy",
    "aventura": "adventure", "fantasía": "fantasy", "fantasia": "fantasy",
    "ciencia ficción": "science fiction", "ciencia ficcion": "science fiction",
    "suspense": "thriller", "crimen": "crime", "misterio": "mystery", "animación": "animation",
    "animacion": "animation", "familia": "family", "documental": "documentary",
    "romance": "romance", "historia": "history", "música": "music", "musica": "music",
    "bélica": "war", "belica": "war",
}


def api(path: str, method: str = "GET") -> Any:
    req = urllib.request.Request(URL + path, method=method, headers={"X-Emby-Token": KEY})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
    return json.loads(raw) if raw.strip() else None


def norm_genre(g: str) -> str:
    g = g.strip().lower()
    return GENRE_ALIASES.get(g, g)


def movies() -> list[dict[str, Any]]:
    data = api("/Items?IncludeItemTypes=Movie&Recursive=true&Fields=Genres,Tags,ProductionYear"
               "&EnableImages=false&SortBy=SortName")
    out = []
    for it in data["Items"]:
        out.append({"id": it["Id"], "name": it["Name"],
                    "genres": {norm_genre(g) for g in it.get("Genres") or []},
                    "tags": {t.strip().lower() for t in it.get("Tags") or []},
                    "rating": it.get("CommunityRating"), "year": it.get("ProductionYear")})
    return out


def matches(rule: dict[str, Any], m: dict[str, Any]) -> bool:
    lower = lambda xs: {norm_genre(x) for x in xs}
    if rule.get("any_genres") and not (lower(rule["any_genres"]) & m["genres"]):
        return False
    if rule.get("all_genres") and not lower(rule["all_genres"]) <= m["genres"]:
        return False
    if rule.get("exclude_genres") and lower(rule["exclude_genres"]) & m["genres"]:
        return False
    if rule.get("exclude_tags") and {t.lower() for t in rule["exclude_tags"]} & m["tags"]:
        return False
    if rule.get("min_rating") is not None and (m["rating"] or 0) < rule["min_rating"]:
        return False
    if rule.get("min_year") and (m["year"] or 0) < rule["min_year"]:
        return False
    if rule.get("max_year") and (m["year"] or 9999) > rule["max_year"]:
        return False
    tag_rule, title_rule = rule.get("any_tags"), rule.get("title_regex")
    if tag_rule or title_rule:
        by_tag = bool(tag_rule) and bool({t.lower() for t in tag_rule} & m["tags"])
        by_title = bool(title_rule) and re.search(title_rule, m["name"]) is not None
        if not (by_tag or by_title):
            return False
    return True


_UID: str | None = None


def admin_uid() -> str:
    """Sin userId, /Items no devuelve los hijos de una BoxSet (0 items) ni lista de forma
    confiable las recien creadas -- visto 2026-11-03: la 2da corrida las creyo borradas."""
    global _UID
    if _UID is None:
        _UID = next(u["Id"] for u in api("/Users") if u["Policy"]["IsAdministrator"])
    return _UID


def collections_by_name() -> dict[str, list[str]]:
    data = api(f"/Items?IncludeItemTypes=BoxSet&Recursive=true&EnableImages=false&userId={admin_uid()}")
    out: dict[str, list[str]] = {}
    for it in data["Items"]:
        out.setdefault(it["Name"], []).append(it["Id"])
    return out


def exists(cid: str) -> bool:
    try:
        api(f"/Items/{cid}?userId={admin_uid()}")
        return True
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 404):
            return False
        raise


def members(cid: str) -> set[str]:
    data = api(f"/Items?ParentId={cid}&EnableImages=false&userId={admin_uid()}")
    return {it["Id"] for it in data["Items"]}


def chunked(ids: list[str]):
    for i in range(0, len(ids), CHUNK):
        yield ",".join(ids[i:i + CHUNK])


def load_state() -> dict[str, str]:
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def save_state(state: dict[str, str]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1))


def main() -> int:
    if not KEY:
        print("jellyfin_collections skipped=no_api_key")
        return 0
    rules = json.loads(RULES.read_text(encoding="utf-8"))["collections"]
    library = movies()
    existing = collections_by_name()
    state = load_state()
    alive = {i for ids in existing.values() for i in ids}
    # borradas a mano -> se recrean; se confirma con un GET antes de olvidarlas
    state = {n: cid for n, cid in state.items() if cid in alive or exists(cid)}
    wanted_names = set()

    for rule in rules:
        name = rule["name"]
        want = [m["id"] for m in library if matches(rule, m)]
        min_items = rule.get("min_items", DEFAULT_MIN_ITEMS)
        cid = state.get(name)
        if cid is None and name in existing:
            print(f"collection={name!r} skip=existe_una_coleccion_manual_con_ese_nombre")
            continue
        if len(want) < min_items:
            print(f"collection={name!r} matches={len(want)} < min_items={min_items} -> no se publica")
            continue
        wanted_names.add(name)
        if cid is None:
            print(f"collection={name!r} create items={len(want)} act={ACT}")
            if ACT:
                first, rest = want[:CHUNK], want[CHUNK:]
                q = urllib.parse.urlencode({"Name": name, "Ids": ",".join(first)})
                cid = api(f"/Collections?{q}", "POST")["Id"]
                for ids in chunked(rest):
                    api(f"/Collections/{cid}/Items?Ids={ids}", "POST")
                state[name] = cid
            continue
        have = members(cid)
        add = [i for i in want if i not in have]
        drop = sorted(have - set(want))
        print(f"collection={name!r} items={len(want)} add={len(add)} remove={len(drop)} act={ACT}")
        if ACT:
            for ids in chunked(add):
                api(f"/Collections/{cid}/Items?Ids={ids}", "POST")
            for ids in chunked(drop):
                api(f"/Collections/{cid}/Items?Ids={ids}", "DELETE")

    for name in sorted(set(state) - wanted_names):
        rule_gone = name not in {r["name"] for r in rules}
        print(f"collection={name!r} delete reason={'regla_eliminada' if rule_gone else 'min_items'} act={ACT}")
        if ACT:
            api(f"/Items/{state[name]}", "DELETE")
            del state[name]

    if ACT:
        save_state(state)
    print(f"jellyfin_collections act={ACT} movies={len(library)} managed={len(state)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
