"""Cliente mínimo de YouTube Music (sin cuenta): canciones, artistas con foto, discografías.

YouTube Music separa lo que YouTube mezcla. Cada elemento trae un ``musicVideoType``:
``ATV`` es la pista de audio oficial (una *canción*), ``OMV`` el videoclip oficial y ``UGC`` un video
subido por cualquiera. La lista de "siguientes" (``RDAMVM<id>``) también puede contener videoclips:
se filtran y, si no queda audio, se busca la misma grabación en el catálogo de canciones.
"""
from __future__ import annotations

import json
import re
import urllib.request

BASE = "https://music.youtube.com/youtubei/v1/"
CLIENT_VERSION = "1.20250101.01.00"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36")
FILTER_SONGS = "EgWKAQIIAWoKEAkQBRAKEAMQBA%3D%3D"
FILTER_ARTISTS = "EgWKAQIgAWoKEAkQChAFEAMQBA%3D%3D"
FILTER_VIDEOS = "EgWKAQIQAWoKEAkQBRAKEAMQBA%3D%3D"
FILTER_ALBUMS = "EgWKAQIYAWoKEAkQBRAKEAMQBA%3D%3D"
FILTER_PLAYLISTS = "EgeKAQQoAEABahIQBRAJEAMQEBAKEA4QBBAVEBE%3D"
DURATION = re.compile(r"^\d{1,2}(?::\d{2}){1,2}$")
YEAR = re.compile(r"^(?:19|20)\d{2}$")
SEPARATOR = "•"
# En la búsqueda sin filtro, la línea de detalle empieza con el tipo («Canción • Artista • 7 M reproducciones»).
TYPE_LABELS = {"canción", "cancion", "vídeo", "video", "song", "álbum", "album", "sencillo", "single", "ep", "artista", "artist"}
VIEWS_SUFFIXES = ("reproducciones", "visualizaciones", "views", "plays")


def post(endpoint: str, body: dict, opener=urllib.request.urlopen, timeout: float = 15) -> dict:
    payload = dict(body, context={"client": {"clientName": "WEB_REMIX", "clientVersion": CLIENT_VERSION, "hl": "es", "gl": "CL"}})
    request = urllib.request.Request(
        BASE + endpoint + "?prettyPrint=false", data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Origin": "https://music.youtube.com", "Referer": "https://music.youtube.com/",
                 "User-Agent": USER_AGENT, "X-YouTube-Client-Name": "67", "X-YouTube-Client-Version": CLIENT_VERSION})
    with opener(request, timeout=timeout) as response:
        return json.load(response)


def walk(node, key):
    """Todos los valores de ``key`` en cualquier nivel (la respuesta cambia de anidación según la pantalla)."""
    if isinstance(node, dict):
        for name, value in node.items():
            if name == key:
                yield value
            yield from walk(value, key)
    elif isinstance(node, list):
        for item in node:
            yield from walk(item, key)


def first(node, key, default=None):
    return next(walk(node, key), default)


def runs(text_node) -> list[dict]:
    return list((text_node or {}).get("runs") or [])


def text_of(text_node) -> str:
    return "".join(run.get("text", "") for run in runs(text_node))


def segments(text_node) -> list[list[dict]]:
    """Las partes de una línea "Artista • Álbum • 3:45", cada una con sus tramos (que pueden traer un enlace)."""
    parts, current = [], []
    for run in runs(text_node):
        if run.get("text", "").strip() == SEPARATOR:
            parts.append(current)
            current = []
        else:
            current.append(run)
    if current:
        parts.append(current)
    return parts


def seconds(text) -> int:
    if not isinstance(text, str) or not DURATION.match(text.strip()):
        return 0
    total = 0
    for part in text.strip().split(":"):
        total = total * 60 + int(part)
    return total


_SIZE = re.compile(r"=w\d+-h\d+")


def resize_photo(url: str, size: int) -> str:
    """Pide a YouTube la foto cuadrada del tamaño justo (las de artista vienen como banner de 1200x500)."""
    return _SIZE.sub(f"=w{size}-h{size}", url, count=1) if url else url


def best_thumbnail(node) -> str:
    thumbs = first(node, "thumbnails", []) or []
    return thumbs[-1].get("url", "") if thumbs else ""


def kind_of(node) -> str:
    """song (pista de audio oficial), video (clip oficial o subido por alguien) o vacío si no se sabe."""
    video_type = first(node, "musicVideoType", "") or ""
    if video_type == "MUSIC_VIDEO_TYPE_ATV":
        return "song"
    return "video" if video_type in ("MUSIC_VIDEO_TYPE_OMV", "MUSIC_VIDEO_TYPE_UGC") else ""


def make_track(video_id, title, artist, album, duration, thumbnail, kind) -> dict | None:
    if not video_id or not title:
        return None
    return {"id": video_id, "title": title, "subtitle": " · ".join(part for part in (artist, album) if part), "artist": artist or "",
            "album": album or "", "duration": duration or 0,
            "thumbnail": thumbnail or f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
            "url": f"https://www.youtube.com/watch?v={video_id}", "kind": kind}


def _joined(parts: list[list[dict]]) -> str:
    return " ".join(text for text in ("".join(run.get("text", "") for run in part).strip() for part in parts) if text)


def track_from_row(row: dict, album="", artist="", thumbnail="") -> dict | None:
    """Una fila de lista (búsqueda, página del artista, álbum o playlist)."""
    flex = [c.get("musicResponsiveListItemFlexColumnRenderer", {}).get("text") for c in row.get("flexColumns", [])]
    video_id = (row.get("playlistItemData") or {}).get("videoId") or first(row, "videoId")
    title = text_of(flex[0]) if flex else ""
    found_artist, found_album, duration = "", "", 0
    for index, column in enumerate(flex[1:], start=1):
        parts = segments(column)
        for position, part in enumerate(parts):
            text = "".join(run.get("text", "") for run in part).strip()
            browse = first(part, "browseId", "") or ""
            if not text:
                continue
            # Solo el primer tramo de la línea de detalle puede ser la etiqueta de tipo, y siempre trae más datos detrás.
            if index == 1 and position == 0 and len(parts) > 1 and text.casefold() in TYPE_LABELS:
                continue
            if DURATION.match(text):
                duration = duration or seconds(text)
            elif browse.startswith("MPRE"):
                found_album = found_album or text
            elif browse.startswith("UC"):
                found_artist = (found_artist + ", " if found_artist else "") + text
            elif index == 1 and not found_artist and not text.endswith(VIEWS_SUFFIXES):
                found_artist = text
    for column in row.get("fixedColumns", []):
        duration = duration or seconds(text_of(column.get("musicResponsiveListItemFixedColumnRenderer", {}).get("text")))
    return make_track(video_id, title, found_artist or artist, found_album or album, duration,
                      best_thumbnail(row.get("thumbnail")) or thumbnail, kind_of(row))


def track_from_panel(item: dict) -> dict | None:
    """Un elemento de la lista de "siguientes" (``playlistPanelVideoRenderer``)."""
    parts = segments(item.get("longBylineText"))
    artist = _joined(parts[:1])
    album = ""
    for part in parts[1:]:
        text = "".join(run.get("text", "") for run in part).strip()
        if text and not YEAR.match(text):
            album = album or text
    return make_track(item.get("videoId"), text_of(item.get("title")), artist, album, seconds(text_of(item.get("lengthText"))),
                      best_thumbnail(item.get("thumbnail")), kind_of(item))


def playable_video_source(video_id: str, kind: str = "", api=post) -> str:
    """Devuelve el videoclip correspondiente, o vacío si solo existe la pista con portada fija."""
    if kind == "video":
        return video_id
    data = api("next", {"videoId": video_id, "playlistId": "RDAMVM" + video_id})
    for item in walk(data, "playlistPanelVideoRenderer"):
        if item.get("videoId") != video_id:
            continue
        details = {key: value for key, value in item.items() if key != "counterpart"}
        if kind != "song" and kind_of(details) != "song":
            return video_id
        counterpart = item.get("counterpart") or {}
        clip = first(counterpart, "videoId", "")
        if clip and clip != video_id and kind_of(counterpart) != "song":
            return clip
        seed = track_from_panel(item)
        if seed is None:
            return ""
        for candidate in search_videos(f"{seed['artist']} {seed['title']}".strip(), api=api)[:8]:
            if candidate["id"] == video_id or not (_same_recording(candidate, seed) or _named_in(candidate, seed)):
                continue
            length, found = seed["duration"], candidate["duration"]
            if not length or not found or abs(length - found) <= max(20, length * .15):
                return candidate["id"]
        return ""
    return "" if kind == "song" else video_id


def related(video_id: str, count: int = 25, api=post) -> list[dict]:
    """Canciones parecidas a una (la radio de YouTube Music); solo pistas de audio, sin la propia semilla."""
    if count <= 0:
        return []
    data = api("next", {"videoId": video_id, "playlistId": "RDAMVM" + video_id})
    tracks = _radio_tracks(data, {video_id}, count)
    if tracks:
        return tracks
    # A videoclip seed may return nothing but videoclips. Resolve its audio
    # counterpart once instead of retrying the identical, unusable radio.
    for item in walk(data, "playlistPanelVideoRenderer"):
        seed = track_from_panel(item)
        if not seed or seed["id"] != video_id or not seed["title"]:
            continue
        audio = _audio_counterpart(seed, api)
        if audio:
            radio = api("next", {"videoId": audio["id"], "playlistId": "RDAMVM" + audio["id"]})
            tracks = _radio_tracks(radio, {video_id, audio["id"]}, count)
            if tracks:
                return tracks
        break
    # Último recurso: los videos musicales de la propia radio, para que la cola nunca quede parada.
    return _radio_tracks(data, {video_id}, count, kinds=("video",))


ARTIST_SEPARATOR = re.compile(r",|&|\s(?:y|and|x|feat\.?|ft\.?)\s")


def _artist_names(artist: str) -> list[str]:
    """«Rosa Walton y Hallie Coggins» → ["rosa walton", "hallie coggins"]."""
    return [name for name in (normalize(part) for part in ARTIST_SEPARATOR.split(str(artist or "").casefold())) if name]


def _named_in(seed: dict, candidate: dict) -> bool:
    """La canción del catálogo cuyo título y algún artista aparecen en el título o canal del video."""
    haystack = f" {normalize(seed['title'])} {normalize(seed['artist'])} "
    title = normalize(candidate["title"])
    return bool(title) and f" {title} " in haystack and any(f" {name} " in haystack for name in _artist_names(candidate["artist"]))


def _audio_counterpart(seed: dict, api=post) -> dict | None:
    """La pista de audio de un video: la misma grabación exacta o, si el título del video trae más texto
    («Serie | "Canción" by Artista | Music Video»), una canción que aparezca nombrada en él. Máximo dos búsquedas."""
    queries = [seed["artist"] + " " + seed["title"]] if seed["artist"] else []
    queries.append(seed["title"])
    for query in queries:
        for candidate in search_songs(query, api=api)[:8]:
            if candidate["id"] != seed["id"] and (_same_recording(seed, candidate) or _named_in(seed, candidate)):
                return candidate
    return None


def _same_recording(seed: dict, candidate: dict) -> bool:
    def normalize(value):
        return re.sub(r"[^\w]+", " ", value.casefold()).strip()
    for field in ("title", "artist"):
        wanted, actual = normalize(seed[field]), normalize(candidate[field])
        if not actual or f" {actual} " not in f" {wanted} ":
            return False
    return True


def _radio_tracks(data: dict, excluded: set[str], count: int, kinds=("song", "")) -> list[dict]:
    tracks, seen = [], set(excluded)
    for item in walk(data, "playlistPanelVideoRenderer"):
        track = track_from_panel(item)
        if track and track["id"] not in seen and track["kind"] in kinds:
            seen.add(track["id"])
            tracks.append(track)
    return tracks[:count]


def search_songs(query: str, api=post) -> list[dict]:
    data = api("search", {"query": query, "params": FILTER_SONGS})
    return [t for t in (track_from_row(r) for r in walk(data, "musicResponsiveListItemRenderer")) if t and t["kind"] in ("song", "")]


def search_all(query: str, api=post) -> list[dict]:
    """Búsqueda sin filtro de YouTube Music: resultado destacado, artistas, álbumes, playlists, canciones y videos."""
    data = api("search", {"query": query})
    return _collect_all_items(data)


def search_videos(query: str, api=post) -> list[dict]:
    """Videoclips y videos musicales del catálogo de YouTube Music (no gameplays ni vlogs de YouTube)."""
    data = api("search", {"query": query, "params": FILTER_VIDEOS})
    return [t for t in (track_from_row(r) for r in walk(data, "musicResponsiveListItemRenderer")) if t and t["kind"] != "song"]


def _row_flex(row: dict) -> list:
    return [c.get("musicResponsiveListItemFlexColumnRenderer", {}).get("text") for c in row.get("flexColumns", [])]


def _artist_from_row(row: dict) -> dict | None:
    flex = _row_flex(row)
    nav = row.get("navigationEndpoint") or {}
    browse = first(nav, "browseId", "") or ""
    page_type = first(nav, "pageType", "") or ""
    if not flex or not browse.startswith("UC") or page_type == "MUSIC_PAGE_TYPE_USER_CHANNEL":
        return None
    name = text_of(flex[0]).strip()
    if not name:
        return None
    subtitle = text_of(flex[1]).strip() if len(flex) > 1 else ""
    photo = resize_photo(best_thumbnail(row.get("thumbnail")), 226)
    return {
        "id": f"artist:{browse}",
        "kind": "artist",
        "name": name,
        "title": name,
        "subtitle": subtitle or "Artista",
        "artist": name,
        "browse_id": browse,
        "browseId": browse,
        "photo": photo,
        "thumbnail": photo,
        "duration": 0,
    }


def _album_from_row(row: dict) -> dict | None:
    flex = _row_flex(row)
    nav = row.get("navigationEndpoint") or {}
    browse = first(nav, "browseId", "") or ""
    page_type = first(nav, "pageType", "") or ""
    if not flex or not (browse.startswith("MPRE") or page_type == "MUSIC_PAGE_TYPE_ALBUM"):
        return None
    title = text_of(flex[0]).strip()
    if not title:
        return None
    parts = ["".join(r.get("text", "") for r in seg).strip() for seg in (segments(flex[1]) if len(flex) > 1 else [])]
    parts = [p for p in parts if p]
    album_type = parts[0] if parts and parts[0].casefold() in ("álbum", "album", "sencillo", "single", "ep") else "Álbum"
    year = next((p for p in parts if YEAR.match(p)), "")
    artist = next((p for p in parts if p != album_type and p != year), "")
    subtitle = " · ".join(p for p in (album_type, artist, year) if p)
    thumb = best_thumbnail(row.get("thumbnail"))
    return {
        "id": f"album:{browse}",
        "kind": "album",
        "album_type": album_type,
        "title": title,
        "subtitle": subtitle,
        "artist": artist,
        "year": year,
        "browse_id": browse,
        "browseId": browse,
        "thumbnail": thumb,
        "duration": 0,
    }


def _playlist_from_row(row: dict) -> dict | None:
    flex = _row_flex(row)
    nav = row.get("navigationEndpoint") or {}
    browse = first(nav, "browseId", "") or ""
    page_type = first(nav, "pageType", "") or ""
    if not flex or not (browse.startswith("VL") or page_type == "MUSIC_PAGE_TYPE_PLAYLIST"):
        return None
    title = text_of(flex[0]).strip()
    if not title:
        return None
    parts = ["".join(r.get("text", "") for r in seg).strip() for seg in (segments(flex[1]) if len(flex) > 1 else [])]
    parts = [p for p in parts if p and p.casefold() not in ("lista de reproducción", "playlist", "lista")]
    creator = parts[0] if parts else ""
    extra = parts[1] if len(parts) > 1 else ""
    subtitle = " · ".join(p for p in ("Playlist", creator, extra) if p)
    thumb = best_thumbnail(row.get("thumbnail"))
    return {
        "id": f"playlist:{browse}",
        "kind": "playlist",
        "title": title,
        "subtitle": subtitle,
        "artist": creator,
        "browse_id": browse,
        "browseId": browse,
        "thumbnail": thumb,
        "duration": 0,
    }


def _any_from_row(row: dict) -> dict | None:
    nav = row.get("navigationEndpoint") or {}
    browse = first(nav, "browseId", "") or ""
    page_type = first(nav, "pageType", "") or ""
    if page_type == "MUSIC_PAGE_TYPE_USER_CHANNEL" or browse.startswith("MPSP"):
        return None
    if page_type == "MUSIC_PAGE_TYPE_ARTIST" or browse.startswith("UC"):
        return _artist_from_row(row)
    if page_type == "MUSIC_PAGE_TYPE_ALBUM" or browse.startswith("MPRE"):
        return _album_from_row(row)
    if page_type == "MUSIC_PAGE_TYPE_PLAYLIST" or browse.startswith("VL"):
        return _playlist_from_row(row)
    # Descarta episodios de pódcast que no son canciones ni videos musicales.
    flex = _row_flex(row)
    if len(flex) > 1:
        first_seg = "".join(r.get("text", "") for r in (segments(flex[1])[0] if segments(flex[1]) else [])).strip().casefold()
        if first_seg in ("episodio", "episode", "pódcast", "podcast"):
            return None
    return track_from_row(row)


def _top_card_items(card: dict) -> list[dict]:
    items = []
    title = text_of(card.get("title")).strip()
    subtitle = text_of(card.get("subtitle")).strip()
    tap = card.get("onTap") or {}
    browse = first(tap, "browseId", "") or ""
    page_type = first(tap, "pageType", "") or ""
    video_id = first(tap, "videoId", "") or ""
    thumb = best_thumbnail(card.get("thumbnail"))
    if title:
        if page_type == "MUSIC_PAGE_TYPE_ARTIST" or browse.startswith("UC"):
            photo = resize_photo(thumb, 226)
            items.append({
                "id": f"artist:{browse}",
                "kind": "artist",
                "name": title,
                "title": title,
                "subtitle": subtitle or "Artista",
                "artist": title,
                "browse_id": browse,
                "browseId": browse,
                "photo": photo,
                "thumbnail": photo,
                "duration": 0,
            })
        elif page_type == "MUSIC_PAGE_TYPE_ALBUM" or browse.startswith("MPRE"):
            items.append({
                "id": f"album:{browse}",
                "kind": "album",
                "album_type": "Álbum",
                "title": title,
                "subtitle": subtitle or "Álbum",
                "artist": "",
                "year": "",
                "browse_id": browse,
                "browseId": browse,
                "thumbnail": thumb,
                "duration": 0,
            })
        elif page_type == "MUSIC_PAGE_TYPE_PLAYLIST" or browse.startswith("VL"):
            items.append({
                "id": f"playlist:{browse}",
                "kind": "playlist",
                "title": title,
                "subtitle": subtitle or "Playlist",
                "artist": "",
                "browse_id": browse,
                "browseId": browse,
                "thumbnail": thumb,
                "duration": 0,
            })
        elif video_id:
            items.append(make_track(video_id, title, subtitle, "", 0, thumb, kind_of(tap) or "song"))
    for entry in card.get("contents", []):
        row = entry.get("musicResponsiveListItemRenderer") if isinstance(entry, dict) else None
        if row:
            parsed = _any_from_row(row)
            if parsed:
                items.append(parsed)
    return items


def _collect_all_items(data: dict) -> list[dict]:
    items, seen = [], set()
    def add(item):
        if item and item.get("id") and item["id"] not in seen:
            seen.add(item["id"])
            items.append(item)
    for card in walk(data, "musicCardShelfRenderer"):
        for item in _top_card_items(card):
            add(item)
    for row in walk(data, "musicResponsiveListItemRenderer"):
        add(_any_from_row(row))
    return items


def search_artists(query: str, api=post) -> list[dict]:
    data = api("search", {"query": query, "params": FILTER_ARTISTS})
    return [a for a in (_artist_from_row(r) for r in walk(data, "musicResponsiveListItemRenderer")) if a]


def search_albums(query: str, api=post) -> list[dict]:
    data = api("search", {"query": query, "params": FILTER_ALBUMS})
    return [a for a in (_album_from_row(r) for r in walk(data, "musicResponsiveListItemRenderer")) if a]


def search_playlists(query: str, api=post) -> list[dict]:
    data = api("search", {"query": query, "params": FILTER_PLAYLISTS})
    return [p for p in (_playlist_from_row(r) for r in walk(data, "musicResponsiveListItemRenderer")) if p]


SEARCH_FILTERS = {
    "songs": FILTER_SONGS,
    "videos": FILTER_VIDEOS,
    "albums": FILTER_ALBUMS,
    "artists": FILTER_ARTISTS,
    "playlists": FILTER_PLAYLISTS,
}


def _search_token(data: dict) -> str:
    """Token para pedir la página siguiente de una búsqueda; vacío cuando ya no hay más."""
    for node in walk(data, "nextContinuationData"):
        if node.get("continuation"):
            return node["continuation"]
    for node in walk(data, "continuationCommand"):
        if node.get("token"):
            return node["token"]
    return ""


def search_page(query: str, kind: str = "songs", continuation: str = "", api=post) -> dict:
    """Devuelve una página y el cursor opaco de la siguiente."""
    if kind == "all":
        # La vista mixta de YouTube Music solo muestra una muestra de cada filtro.
        # Después de esa vista, alternamos los filtros que todavía tienen resultados.
        pending = json.loads(continuation) if continuation else dict.fromkeys(SEARCH_FILTERS, "")
        items = [] if continuation else search_all(query, api)
        if not items:
            for category in list(pending):
                if category not in SEARCH_FILTERS:
                    raise ValueError("Filtro inválido en el cursor")
                token = pending.pop(category)
                page = search_page(query, category, token, api)
                if page["continuation"] and page["continuation"] != token:
                    pending[category] = page["continuation"]
                items = page["items"]
                if items:
                    break
        return {"items": items, "continuation": json.dumps(pending, separators=(",", ":")) if pending else ""}
    if continuation:
        data = api("search", {"continuation": continuation})
    else:
        body = {"query": query}
        params = SEARCH_FILTERS.get(kind)
        if params:
            body["params"] = params
        data = api("search", body)
    if kind == "artists":
        items = [a for a in (_artist_from_row(row) for row in walk(data, "musicResponsiveListItemRenderer")) if a]
    elif kind == "albums":
        items = [a for a in (_album_from_row(row) for row in walk(data, "musicResponsiveListItemRenderer")) if a]
    elif kind == "playlists":
        items = [p for p in (_playlist_from_row(row) for row in walk(data, "musicResponsiveListItemRenderer")) if p]
    else:
        items = [t for t in (track_from_row(row) for row in walk(data, "musicResponsiveListItemRenderer")) if t]
        if kind == "songs":
            items = [t for t in items if t["kind"] in ("song", "")]
        elif kind == "videos":
            items = [t for t in items if t["kind"] != "song"]
    return {"items": items, "continuation": _search_token(data)}


def normalize(text: str) -> str:
    return re.sub(r"[^\w]+", " ", str(text or "").casefold()).strip()


def best_artist(name: str, candidates: list[dict]) -> dict | None:
    """El artista con ese nombre exacto (ignorando mayúsculas y signos); si no, el primer resultado."""
    wanted = normalize(name)
    for candidate in candidates:
        if normalize(candidate["name"]) == wanted:
            return candidate
    return candidates[0] if candidates else None


def find_artist(name: str, api=post) -> dict | None:
    return best_artist(name, search_artists(name, api))


def _album_item(item: dict, kind: str) -> dict | None:
    browse = first(item.get("navigationEndpoint", {}), "browseId", "") or ""
    if not browse.startswith("MPRE"):
        return None
    subtitle = [run.get("text", "") for run in runs(item.get("subtitle")) if run.get("text", "").strip() != SEPARATOR]
    year = next((text for text in subtitle if YEAR.match(text.strip())), "")
    return {"browse_id": browse, "title": text_of(item.get("title")), "year": year, "kind": kind,
            "thumbnail": best_thumbnail(item.get("thumbnailRenderer") or item.get("thumbnail"))}


def artist_page(browse_id: str, api=post) -> dict:
    """Foto, canciones más escuchadas y discografía de un artista."""
    data = api("browse", {"browseId": browse_id})
    header = first(data, "musicImmersiveHeaderRenderer") or first(data, "musicVisualHeaderRenderer") or {}
    page = {"browse_id": browse_id, "name": text_of(header.get("title")), "photo": resize_photo(best_thumbnail(header.get("thumbnail")), 544),
            "subscribers": text_of(first(header, "subscriberCountText")), "top_songs": [], "songs_playlist": "", "albums": [], "singles": []}
    for section in walk(data, "sectionListRenderer"):
        for block in section.get("contents", []):
            shelf = block.get("musicShelfRenderer")
            if shelf and not page["top_songs"]:
                page["songs_playlist"] = first(shelf.get("bottomEndpoint", {}), "browseId", "") or ""
                for item in shelf.get("contents", []):
                    track = track_from_row(item.get("musicResponsiveListItemRenderer", {}), artist=page["name"])
                    if track:
                        page["top_songs"].append(track)
            carousel = block.get("musicCarouselShelfRenderer")
            if carousel:
                title = text_of((carousel.get("header") or {}).get("musicCarouselShelfBasicHeaderRenderer", {}).get("title")).casefold()
                kind = "single" if ("single" in title or "sencillo" in title or re.search(r"\bep\b", title)) else \
                    "album" if ("álbum" in title or "album" in title) else ""
                for item in carousel.get("contents", []):
                    album = _album_item(item.get("musicTwoRowItemRenderer", {}), kind) if kind else None
                    if album:
                        page["singles" if kind == "single" else "albums"].append(album)
    return page


def _continuation(items: list) -> str:
    for item in items:
        token = first(item.get("continuationItemRenderer", {}), "token") if isinstance(item, dict) else None
        if token:
            return token
    return ""


def playlist_tracks(browse_id: str, limit: int = 300, api=post, artist="") -> list[dict]:
    """Todas las canciones de una lista (p. ej. "todas las canciones" de un artista), con paginación."""
    data = api("browse", {"browseId": browse_id})
    return _playlist_tracks(data, limit, api, artist)


def _playlist_tracks(data: dict, limit: int, api, artist="", thumbnail="") -> list[dict]:
    tracks, seen, tokens = [], set(), set()
    items = []
    for shelf in walk(data, "musicPlaylistShelfRenderer"):
        items = shelf.get("contents", [])
        break
    while True:
        for item in items:
            track = track_from_row(item.get("musicResponsiveListItemRenderer", {}), artist=artist, thumbnail=thumbnail) if isinstance(item, dict) else None
            if track and track["id"] not in seen:
                seen.add(track["id"])
                tracks.append(track)
        token = _continuation(items)
        if not token or token in tokens or len(tracks) >= limit:
            break
        tokens.add(token)
        more = api("browse", {"continuation": token})
        items = first(more, "continuationItems", []) or []
        if not items:
            break
    return tracks[:limit]


def playlist_page(browse_id: str, limit: int = 200, api=post) -> dict:
    """Título, autor, portada y canciones de una playlist pública de YouTube Music."""
    target = browse_id if browse_id.startswith("VL") else ("VL" + browse_id if browse_id.startswith(("PL", "RD", "OL")) else browse_id)
    data = api("browse", {"browseId": target})
    header = first(data, "musicResponsiveHeaderRenderer") or first(data, "musicDetailHeaderRenderer") or {}
    subtitle = [run.get("text", "") for run in runs(header.get("subtitle")) if run.get("text", "").strip() != SEPARATOR]
    year = next((text for text in subtitle if YEAR.match(text.strip())), "")
    artist = text_of(first(header, "straplineTextOne")) or next(
        (text for text in subtitle if text.strip().casefold() not in ("lista de reproducción", "playlist") and not YEAR.match(text.strip())), ""
    )
    title, cover = text_of(header.get("title")), best_thumbnail(header.get("thumbnail"))
    tracks = _playlist_tracks(data, limit, api, thumbnail=cover)
    return {"browse_id": target, "title": title, "year": year, "artist": artist, "thumbnail": cover, "kind": "playlist", "tracks": tracks}


def album_page(browse_id: str, api=post) -> dict:
    """Título, año, portada y canciones de un álbum."""
    data = api("browse", {"browseId": browse_id})
    header = first(data, "musicResponsiveHeaderRenderer") or first(data, "musicDetailHeaderRenderer") or {}
    subtitle = [run.get("text", "") for run in runs(header.get("subtitle")) if run.get("text", "").strip() != SEPARATOR]
    year = next((text for text in subtitle if YEAR.match(text.strip())), "")
    artist = text_of(first(header, "straplineTextOne")) or (subtitle[1] if len(subtitle) > 1 and not YEAR.match(subtitle[1]) else "")
    title, cover = text_of(header.get("title")), best_thumbnail(header.get("thumbnail"))
    tracks = []
    for shelf in walk(data, "musicShelfRenderer"):
        for item in shelf.get("contents", []):
            track = track_from_row(item.get("musicResponsiveListItemRenderer", {}), album=title, artist=artist, thumbnail=cover)
            if track:
                tracks.append(track)
    return {"browse_id": browse_id, "title": title, "year": year, "artist": artist, "thumbnail": cover, "tracks": tracks}


def lyrics_browse_id(data: dict) -> str:
    """Identificador ``MPLYt_…`` de la pestaña de letra en una respuesta ``next``, o vacío si no está disponible."""
    for tab in walk(data, "tabRenderer"):
        if tab.get("unselectable"):
            continue
        endpoint = tab.get("endpoint") or {}
        browse_id = first(endpoint, "browseId", "") or ""
        page_type = first(endpoint, "pageType", "") or ""
        if browse_id.startswith("MPLYt") or page_type == "MUSIC_PAGE_TYPE_TRACK_LYRICS":
            return browse_id
    return ""


def lyrics(video_id: str, api=post) -> dict:
    """Letra oficial de YouTube Music para ``video_id`` (o su pista de audio equivalente)."""
    if not video_id:
        return {"text": "", "source": ""}
    data = api("next", {"videoId": video_id})
    browse_id = lyrics_browse_id(data)
    if not browse_id:
        for item in walk(data, "playlistPanelVideoRenderer"):
            seed = track_from_panel(item)
            if not seed or seed["id"] != video_id or not seed["title"]:
                continue
            audio = _audio_counterpart(seed, api)
            if audio:
                browse_id = lyrics_browse_id(api("next", {"videoId": audio["id"]}))
            break
    if not browse_id:
        return {"text": "", "source": ""}
    page = api("browse", {"browseId": browse_id})
    for shelf in walk(page, "musicDescriptionShelfRenderer"):
        text = text_of(shelf.get("description")).strip()
        if text:
            return {"text": text, "source": text_of(shelf.get("footer")).strip()}
    return {"text": "", "source": ""}

