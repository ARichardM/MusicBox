"""Resolución resistente de audio de YouTube: clientes alternativos y validación del enlace."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import re
import threading
import time
import urllib.error
import urllib.request
import tempfile
import uuid
from pathlib import Path

try:
    import httpx as _httpx
except Exception:  # pragma: no cover - entorno sin httpx usa urllib
    _httpx = None

_http_client_lock = threading.Lock()
_http_client = None
_probe_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="yt-probe")


def _pooled_client():
    global _http_client
    if _httpx is None:
        return None
    if _http_client is None:
        with _http_client_lock:
            if _http_client is None:
                _http_client = _httpx.Client(
                    timeout=7.0,
                    follow_redirects=True,
                    limits=_httpx.Limits(max_connections=32, max_keepalive_connections=16, keepalive_expiry=5.0),
                )
    return _http_client

# None (cliente por defecto de yt-dlp) va primero: sigue los cambios anti-bot/PO-token de YouTube
# igual que las descargas y entrega audio directo (m4a) en ~1,5 s. Los clientes fijos quedan como respaldo.
CLIENT_SETS = (None, "android", "web,android", "android_vr,android", "ios,web")
AUDIO_FORMAT = ("bestaudio[ext=m4a][protocol^=http]/bestaudio[protocol^=http]/"
                "best[ext=mp4][protocol^=http]/best[protocol^=http]")
# Video: un solo archivo con imagen y sonido, porque el reproductor no puede unir pistas separadas.
VIDEO_FORMAT = ("best[ext=mp4][height<=720][protocol^=http]/best[ext=mp4][protocol^=http]/"
                "best[protocol^=http]")

_VISIONOS_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7_3) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/26.0 Safari/605.1.15"
)
_VIDEO_ID_RE = re.compile(r"(?:[?&]v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})\b")
_VISITOR_RE = re.compile(r'"(Cg[a-zA-Z0-9_%-]{20,})"')
_visitor_lock = threading.Lock()
_visitor_cache: tuple[float, str] = (0.0, "")
_VISITOR_TTL = 1800.0


def _extract_video_id(url: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url or ""):
        return url
    match = _VIDEO_ID_RE.search(url or "")
    return match.group(1) if match else ""


def _get_visitor_data(opener=urllib.request.urlopen, force_refresh: bool = False) -> str:
    global _visitor_cache
    now = time.monotonic()
    with _visitor_lock:
        if not force_refresh and _visitor_cache[1] and (now - _visitor_cache[0]) < _VISITOR_TTL:
            return _visitor_cache[1]
    client = _pooled_client() if opener is urllib.request.urlopen else None
    if client is not None:
        resp = client.get("https://www.youtube.com/sw.js_data", headers={"User-Agent": _VISIONOS_UA}, timeout=6.0)
        raw = resp.text
    else:
        req = urllib.request.Request("https://www.youtube.com/sw.js_data", headers={"User-Agent": _VISIONOS_UA})
        with opener(req, timeout=6) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
    match = _VISITOR_RE.search(raw)
    visitor = match.group(1) if match else ""
    if visitor:
        with _visitor_lock:
            _visitor_cache = (time.monotonic(), visitor)
    return visitor


def warm_visitor_data() -> str:
    """Precarga visitorData en segundo plano al iniciar el backend para evitar esperas en la primera canción."""
    try:
        return _get_visitor_data()
    except Exception:
        return ""


def resolve_fast_audio(url: str, opener=urllib.request.urlopen) -> dict | None:
    """Resuelve audio directo vía InnerTube VISIONOS (~150 ms, sin base.js ni yt-dlp)."""
    video_id = _extract_video_id(url)
    if not video_id:
        return None
    for attempt in range(2):
        try:
            visitor = _get_visitor_data(opener, force_refresh=(attempt > 0))
            if not visitor:
                return None
            payload = json.dumps({
                "videoId": video_id,
                "context": {
                    "client": {
                        "clientName": "VISIONOS",
                        "clientVersion": "1.02",
                        "deviceMake": "Apple",
                        "deviceModel": "RealityDevice17,1",
                        "userAgent": _VISIONOS_UA,
                        "osName": "visionOS",
                        "osVersion": "26.5.23O471",
                        "visitorData": visitor,
                        "hl": "es",
                        "gl": "CL",
                    }
                },
                "contentCheckOk": True,
                "racyCheckOk": True,
            }).encode("utf-8")
            player_headers = {
                "Content-Type": "application/json",
                "User-Agent": _VISIONOS_UA,
                "X-YouTube-Client-Name": "101",
                "X-YouTube-Client-Version": "1.02",
                "X-Goog-Visitor-Id": visitor,
            }
            client = _pooled_client() if opener is urllib.request.urlopen else None
            if client is not None:
                resp = client.post(
                    "https://www.youtube.com/youtubei/v1/player?prettyPrint=false",
                    content=payload,
                    headers=player_headers,
                    timeout=7.0,
                )
                data = resp.json()
            else:
                req = urllib.request.Request(
                    "https://www.youtube.com/youtubei/v1/player?prettyPrint=false",
                    data=payload,
                    headers=player_headers,
                )
                with opener(req, timeout=7) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            status = (data.get("playabilityStatus") or {}).get("status", "")
            if status == "LOGIN_REQUIRED" and attempt == 0:
                continue
            if status != "OK":
                return None
            adaptive = (data.get("streamingData") or {}).get("adaptiveFormats") or []
            audio_fmts = [f for f in adaptive if str(f.get("mimeType", "")).startswith("audio/") and f.get("url")]
            if not audio_fmts:
                return None
            audio_fmts.sort(key=lambda f: (0 if "mp4" in f.get("mimeType", "") else 1, -(int(f.get("bitrate") or 0))))
            best = audio_fmts[0]
            stream_url = best["url"]
            headers = {"User-Agent": _VISIONOS_UA}
            size = int(best.get("contentLength") or 0) or None
            ok, resolved_url = _probe_stream(stream_url, headers, opener, size)
            if not ok:
                if attempt == 0:
                    continue
                return None
            stream_url = resolved_url or stream_url
            details = data.get("videoDetails") or {}
            duration = float(details.get("lengthSeconds") or 0) or (float(best.get("approxDurationMs") or 0) / 1000.0)
            if size and duration > 30 and size < duration * 3000:
                return None
            return {
                "id": video_id,
                "url": stream_url,
                "http_headers": headers,
                "filesize": size,
                "duration": duration,
                "title": details.get("title") or "",
                "uploader": details.get("author") or "",
                "ext": "m4a" if "mp4" in best.get("mimeType", "") else "webm",
                "format_id": str(best.get("itag") or ""),
                "protocol": "https",
            }
        except Exception:
            if attempt == 0:
                continue
            return None
    return None


def _options(client: str | None, **extra) -> dict:
    options = {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 12,
               "retries": 2, "extractor_retries": 2, **extra}
    if client:
        options["extractor_args"] = {"youtube": {"player_client": client.split(",")}}
    return options


# Algunos enlaces (p. ej. android_vr) responden al inicio del archivo pero dan 403 a cualquier rango más allá de ~1 MB.
FAR_PROBE_OFFSET = 1_500_000


def _range_probe(url: str, headers: dict | None, first: int, opener) -> tuple[bool, str]:
    req_headers = {**(headers or {}), "Range": f"bytes={first}-{first + 1}"}
    client = _pooled_client() if opener is urllib.request.urlopen else None
    if client is not None:
        try:
            with client.stream("GET", url, headers=req_headers, timeout=7.0) as response:
                ok = response.status_code in (200, 206) or (response.status_code == 416 and first > 0)
                return ok, str(response.url) if ok else ""
        except Exception:
            return False, ""
    request = urllib.request.Request(url, headers=req_headers)
    try:
        with opener(request, timeout=7) as response:
            ok = getattr(response, "status", 200) in (200, 206)
            return ok, url if ok else ""
    except urllib.error.HTTPError as exc:
        return exc.code == 416 and first > 0, ""  # el archivo es más corto que la prueba: no hay nada que rechazar
    except Exception:
        return False, ""


def _range_responds(url: str, headers: dict | None, first: int, opener) -> bool:
    ok, _ = _range_probe(url, headers, first, opener)
    return ok


def _probe_stream(url: str, headers: dict | None, opener=urllib.request.urlopen, size: int | None = None) -> tuple[bool, str]:
    """Valida inicio y tramo lejano reutilizando el socket keep-alive (el inicio siempre va primero para no disparar 403 en CDN)."""
    head_ok, final_url = _range_probe(url, headers, 0, opener)
    if not head_ok:
        return False, ""
    target = final_url or url
    far = size - 2 if size and size > 2 else FAR_PROBE_OFFSET
    if far <= 0:
        return True, target
    far_ok, _ = _range_probe(target, headers, far, opener)
    return far_ok, target if far_ok else ""


def stream_is_reachable(url: str, headers: dict | None, opener=urllib.request.urlopen, size: int | None = None) -> bool:
    """Pide el primer byte con Range, como lo haría el reproductor, y un tramo lejano para descartar enlaces truncados."""
    ok, _ = _probe_stream(url, headers, opener, size)
    return ok


# El cliente que funcionó la última vez se prueba primero: así no se repite en cada canción el que suele fallar
# (p. ej. android_vr), que añadía unos 2 segundos antes de empezar a sonar.
_preferred_client: str | None = None


def _client_order() -> tuple:
    if _preferred_client in CLIENT_SETS:
        return (_preferred_client, *(client for client in CLIENT_SETS if client != _preferred_client))
    return CLIENT_SETS



def resolve_stream(url: str, extractor, opener=urllib.request.urlopen, video: bool = False) -> dict:
    """Devuelve la información de audio/video con un enlace validado.

    Para audio intenta primero la vía directa InnerTube VISIONOS (~150 ms) cuando se invoca
    con el extractor real ``_extract_info``; si no aplica o falla, recorre los clientes de yt-dlp.
    """
    if not video and opener is urllib.request.urlopen and getattr(extractor, "__name__", "") == "_extract_info":
        fast = resolve_fast_audio(url, opener)
        if fast and fast.get("url"):
            return fast
    last_error: Exception | None = None
    for client in _client_order():
        try:
            info = extractor(_options(client, format=VIDEO_FORMAT if video else AUDIO_FORMAT), url)
            stream = (info or {}).get("url", "")
            if video and stream and (info.get("vcodec") == "none" or info.get("acodec") == "none"):
                continue
            if stream:
                ok, resolved_url = _probe_stream(stream, info.get("http_headers"), opener,
                                                 info.get("filesize") or info.get("filesize_approx"))
                if ok:
                    if resolved_url and resolved_url != stream:
                        info = dict(info, url=resolved_url)
                    global _preferred_client
                    _preferred_client = client
                    return info
        except Exception as exc:  # cada cliente puede fallar de forma distinta
            last_error = exc
    if last_error:
        raise last_error
    raise RuntimeError("YouTube no devolvió un enlace reproducible")


def search(query: str, extractor, count: int = 12) -> list:
    """Busca videos reintentando con otros clientes si el primero falla o no devuelve nada."""
    last_error: Exception | None = None
    for client in (None, "web,android", "ios,web"):
        try:
            data = extractor(_options(client, extract_flat=True, skip_download=True, socket_timeout=8,
                                      playlistend=count), f"ytsearch{count}:{query}")
            entries = [entry for entry in (data or {}).get("entries") or [] if entry]
            if entries:
                return entries
        except Exception as exc:
            last_error = exc
    if last_error:
        raise last_error
    return []


def related(video_id: str, extractor, count: int = 15) -> list:
    """Canciones relacionadas: la lista Mix de YouTube (``RD<id>``) que arranca en ese video."""
    last_error: Exception | None = None
    url = f"https://www.youtube.com/watch?v={video_id}&list=RD{video_id}"
    for client in (None, "web,android", "ios,web"):
        try:
            data = extractor(_options(client, noplaylist=False, extract_flat=True, skip_download=True,
                                      socket_timeout=8, playlistend=count + 1), url)
            entries = [entry for entry in (data or {}).get("entries") or []
                       if entry and entry.get("id") != video_id]
            if entries:
                return entries[:count]
        except Exception as exc:
            last_error = exc
    if last_error:
        raise last_error
    return []


def download_to_cache(url: str, folder: Path, extractor_download) -> str:
    """Último recurso: descarga el audio completo y devuelve la ruta del archivo local."""
    folder.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for client in CLIENT_SETS:
        try:
            # Never reuse a truncated fallback or race another playback of this video.
            # Publish a complete, private cache file only after the download succeeds.
            with tempfile.TemporaryDirectory(prefix="stream-", dir=folder) as temporary:
                options = _options(client, format="bestaudio[ext=m4a]/bestaudio/best",
                                   outtmpl=str(Path(temporary) / "%(id)s.%(ext)s"),
                                   overwrites=True, continuedl=False)
                downloaded = Path(extractor_download(options, url))
                if not downloaded.is_file() or downloaded.stat().st_size == 0:
                    raise RuntimeError("No se pudo descargar el audio")
                target = folder / (uuid.uuid4().hex + downloaded.suffix)
                downloaded.replace(target)
                return str(target)
        except Exception as exc:
            last_error = exc
    raise last_error or RuntimeError("No se pudo descargar el audio")


def resolve_or_cache(url: str, extractor, extractor_download, folder: Path, opener=urllib.request.urlopen):
    """Primero el enlace directo (rápido); solo si ninguna herramienta lo logra, descarga el audio.

    Devuelve ``("url", info)`` o ``("file", ruta)``. Así el oyente nunca se queda sin música aunque yt-dlp no consiga un
    enlace reproducible, y mientras todo funciona nada de esto se usa.
    """
    try:
        return "url", resolve_stream(url, extractor, opener)
    except Exception:
        return "file", download_to_cache(url, folder, extractor_download)
