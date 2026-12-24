"""Nueva interfaz de escritorio MusicBox (PySide6/QML).

La lógica pesada continúa en los módulos Python existentes. Esta entrada puede
convivir con la interfaz Tkinter mientras se migran sus herramientas una a una.
"""

from __future__ import annotations

import csv
import io
import os
import json
from pathlib import Path
import subprocess
import sys
import threading
from urllib.parse import parse_qs, quote, urlsplit
import animated_artwork
from crossfade import Crossfade
import waveform
import hashlib
import math
import random
from concurrent.futures import ThreadPoolExecutor
import re
import unicodedata
import platform
import time
import uuid
from collections import OrderedDict
from copy import deepcopy

from PySide6.QtCore import QFile, QIODevice, QObject, Property, QSaveFile, QSettings, QStandardPaths, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QFileDialog
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer

import descargador_gui as download_backend
import i18n
import updater
import youtube_streams
from app_paths import CODE_DIR, DATA_ROOT, DEFAULT_DOWNLOAD_DIR, worker_command
from historial import DownloadHistory
from musicbox_cloud import FirebaseDesktopClient
import connect_controller
from click_stats import ClickStats, song_key
import ytmusic
from recommendations import PER_SEED, WEEKLY_SIZE, Recommender, mix_week, normalize_title, pick_autoplay, playlist_seeds
import track_identity as identity
import playlist_sync
import stream_prefetch
import musicbox_link
from version import __version__
from downloads_controller import DownloadsController
import playlist_import
from alternatives_controller import AlternativesController
from related_controller import RelatedController
from lyrics_controller import LyricsController
from playlist_import_controller import PlaylistImportController
from importer_controller import ImporterImageProvider


ROOT = DATA_ROOT
MEDIA_EXTENSIONS = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".mp4", ".mkv", ".webm"}
COVER_DIR = ROOT / "datos" / "portadas"
STREAM_CACHE_DIR = ROOT / "datos" / "cache_streams"


def _first(value, default=""):
    if isinstance(value, (list, tuple)):
        value = value[0] if value else default
    return str(value or default)


def media_info(path):
    """Return normalized tags and an extracted embedded cover for QML."""
    result = {"title": path.stem, "artist": i18n.tr("Artista desconocido"), "album": "", "duration": 0,
              "thumbnail": "", "subtitle": path.suffix[1:].upper(), "path": str(path),
              "downloaded": True}
    try:
        from mutagen import File
        audio = File(path, easy=False)
        if audio is None:
            return result
        result["duration"] = round(getattr(getattr(audio, "info", None), "length", 0) or 0)
        tags = audio.tags or {}
        def tag(*names):
            for name in names:
                value = tags.get(name)
                if value is not None:
                    return _first(getattr(value, "text", value))
            return ""
        result["title"] = tag("TIT2", "title", "\xa9nam") or result["title"]
        result["artist"] = tag("TPE1", "artist", "\xa9ART") or result["artist"]
        result["album"] = tag("TALB", "album", "\xa9alb")
        picture = next((frame for key, frame in tags.items() if str(key).startswith("APIC")), None)
        data = getattr(picture, "data", None)
        mime = getattr(picture, "mime", "image/jpeg")
        if data is None and getattr(audio, "pictures", None):
            data = audio.pictures[0].data; mime = audio.pictures[0].mime
        if data is None:
            covers = tags.get("covr")
            if covers: data = bytes(covers[0]); mime = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
        if data:
            COVER_DIR.mkdir(parents=True, exist_ok=True)
            ext = ".png" if "png" in mime else ".jpg"
            cover = COVER_DIR / (hashlib.sha1(str(path).encode("utf-8")).hexdigest() + ext)
            if not cover.exists(): cover.write_bytes(data)
            result["thumbnail"] = QUrl.fromLocalFile(str(cover)).toString()
        result["subtitle"] = " · ".join(filter(None, (result["artist"], result["album"], path.suffix[1:].upper())))
    except Exception:
        pass
    return result


class MusicBoxBridge(QObject):
    searchResultsChanged = Signal()
    searchFilterChanged = Signal()
    libraryChanged = Signal()
    foldersChanged = Signal()
    historyChanged = Signal()
    busyChanged = Signal()
    statusChanged = Signal()
    accentColorChanged = Signal()
    darkModeChanged = Signal()
    downloadStateChanged = Signal()
    downloadFilesChanged = Signal()
    downloadLogChanged = Signal()
    playerChanged = Signal()
    connectChanged = Signal()
    _waveReady = Signal(str, object)
    sidebarChanged = Signal()
    sidebarPlaylistsChanged = Signal()
    sidePlayerWidthChanged = Signal()
    authChanged = Signal()
    linkChanged = Signal()
    discoveryChanged = Signal()
    animatedArtworkReady = Signal(str, str)

    @Slot(str, str, str, str, int)
    def requestAnimatedArtwork(self, key, title, artist, album, duration):
        if not self._settings.value("animatedArtwork", True, bool): return
        if artist == i18n.tr("Artista desconocido"):
            return
        if album in ("YouTube", i18n.tr("Álbum desconocido")):
            album = ""

        def worker():
            try:
                url = animated_artwork.resolve(title, artist, album, duration)
            except (OSError, ValueError):
                url = ""
            try:
                self.animatedArtworkReady.emit(key, url)
            except RuntimeError:
                pass  # The window may close while the artwork lookup is running.

        threading.Thread(target=worker, daemon=True, name="animated-artwork").start()
    forYouChanged = Signal()
    homeLoadingChanged = Signal()
    playlistLinkDetected = Signal(str)
    videoModeChanged = Signal()
    artistChanged = Signal()
    mixChanged = Signal()
    artistPhotosChanged = Signal()
    _artistAvatarReady = Signal(str, object)
    _artistReady = Signal(object, int)
    _artistSongsReady = Signal(object, int)
    _albumReady = Signal(object, int)
    _forYouReady = Signal(object, int)
    playlistSuggestionsChanged = Signal()
    _playlistSuggestionsReady = Signal(object, int, str)
    downloadingIdsChanged = Signal()
    downloadItemProgressChanged = Signal()
    autoDownloadChanged = Signal()
    playlistsChanged = Signal()
    devicesChanged = Signal()
    noticeChanged = Signal()
    downloadPrefsChanged = Signal()
    languageChanged = Signal()
    libraryFoldersChanged = Signal()
    libraryRefreshChanged = Signal()
    updateChanged = Signal()
    _updateEvent = Signal(object)
    _searchFinished = Signal(object, str, int)
    _searchPageFinished = Signal(object, str, str, int)
    _downloadEvent = Signal(object)
    _streamReady = Signal(object, str)
    _videoChecked = Signal(str, object)
    _prefetchReady = Signal(str, str)
    _autoplayReady = Signal(str, list, int)
    autoplayChanged = Signal()
    _authResult = Signal(object, str)
    _linkResult = Signal(object, int)
    _remotePlaylists = Signal(object)
    _cloudSaveFailed = Signal(object)
    _libraryScanReady = Signal(object)
    _devicesPolled = Signal(object, bool)
    _deviceRevoked = Signal(str, bool)

    def __init__(self, settings=None, load_startup=True):
        super().__init__()
        self._search_results = []
        self._search_artists = []
        self._search_query = ""
        self._search_continuation = ""   # token de la página siguiente (scroll infinito)
        self._search_loading_more = False
        self._search_tokens = {}
        self._library = []
        self._library_all = []
        self._folders = []
        self._library_query = ""
        self._library_artist = ""
        self._library_artists = []
        self._queue_artist = ""
        self._library_filter = "songs"
        self._library_folder = ""
        self._history = []
        self._busy = False
        self._settings = settings if settings is not None else QSettings("MusicBox", "Desktop")
        self._library_sort, self._library_sort_ascending = self._read_library_sort()
        self._applying_preferences = False
        self._language_setting = self._settings.value("language", "auto", str)
        if self._language_setting not in i18n.LANGUAGES: self._language_setting = "auto"
        i18n.set_language(self._language_setting)
        self._engine = None
        self._status = i18n.tr("Todo listo")
        self._recent_paths = list(self._settings.value("recentPlayed", [], list) or [])
        self._recent_queries = list(self._settings.value("recentQueries", [], list) or [])
        self._device_id = self._settings.value("deviceId", "", str) or uuid.uuid4().hex
        self._settings.setValue("deviceId", self._device_id)
        try:
            self._legacy_counts = json.loads(self._settings.value("playCounts", "{}", str) or "{}")
            self._clicks_stats = ClickStats(self._device_id, json.loads(self._settings.value("clickStats", "{}", str) or "{}"))
        except (TypeError, ValueError):
            self._legacy_counts = {}
            self._clicks_stats = ClickStats(self._device_id)
        self._recorded_source = ""
        self._cloud = FirebaseDesktopClient(self._settings.value("firebaseRefreshToken", "", str))
        self._connect = connect_controller.ConnectController(
            self._cloud,
            self._device_id,
            self._connect_local_state,
            self._execute_connect_command,
            notice_fn=lambda msg, kind="info": self._show_notice(msg, kind=kind),
            tr_fn=i18n.tr,
            parent=self,
        )
        self._connect.stateChanged.connect(self._on_connect_changed)
        self._connect.progressTick.connect(self.playerChanged.emit)
        self._user = {}
        self._auth_busy = bool(self._cloud.refresh_token)
        self._auth_error = ""
        self._cloud_snapshot = {}
        self._dark_mode = self._settings.value("darkMode", True, bool)
        saved_accent = self._settings.value("accentColor", "blue", str)
        self._accent_color = saved_accent if saved_accent in ("blue", "orange") else "blue"
        self._sidebar_expanded = self._settings.value("sidebarExpanded", True, bool)
        try:
            saved_side_w = int(self._settings.value("sidePlayerWidth", 0) or 0)
        except (TypeError, ValueError):
            saved_side_w = 0
        self._side_player_width = saved_side_w if 320 <= saved_side_w <= 560 else 0
        self.playlistsChanged.connect(self.sidebarPlaylistsChanged.emit)
        self.discoveryChanged.connect(self.sidebarPlaylistsChanged.emit)
        self._search_generation = 0
        self._pending_search_query = ""
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(450)
        self._search_timer.timeout.connect(lambda: self.search(self._pending_search_query))
        self._download_running = False
        self._download_progress = 0.0
        self._download_indeterminate = False
        self._download_status = i18n.tr("Todo listo para empezar")
        self._download_detail = i18n.tr("El progreso de cada archivo aparecerá aquí.")
        self._download_files = []
        self._download_log_lines = []
        self._download_badge = "idle"
        self._download_percent_text = "—"
        self._download_completed = 0
        self._download_error_count = 0
        self._download_had_summary = False
        self._download_from_page = False
        self._download_failed = False
        self._download_process = None
        self._download_cancelled = False
        self._downloading_ids = set()
        self._download_item_progress = {}  # id de YouTube → avance 0..1 de esa canción
        self.downloadingIdsChanged.connect(self._prune_item_progress)
        self._audio = QAudioOutput(self)
        self._audio.setVolume(float(self._settings.value("volume", 0.8)))
        self._audio.setMuted(self._settings.value("muted", False, bool))
        self._media_devices = QMediaDevices(self)
        self._last_output_id = None
        self._media_devices.audioOutputsChanged.connect(self._follow_system_audio_output)
        self._follow_system_audio_output()
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._audio)
        self._stream_resolving = False
        self._pending_seek = 0
        self._play_when_ready = False
        self._playback_failures = set()
        self._player.seekableChanged.connect(lambda _: self._resume_recovered_track())
        self._queue = []
        self._queue_index = -1
        self._playback_origin = ("", "")
        self._repeat_mode = int(self._settings.value("repeatMode", 0))
        self._shuffle = str(self._settings.value("shuffleOn", "false")).lower() == "true"
        self._queue_original = []
        self._current = {}
        self._favorites = set(self._settings.value("favorites", [], list) or [])
        try:
            self._online_favorites_meta = json.loads(self._settings.value("onlineFavoritesMeta", "{}", str) or "{}")
        except (ValueError, TypeError):
            self._online_favorites_meta = {}
        self._library_playlist = ""
        try:
            self._playlists = json.loads(self._settings.value("playlistsData", "{}", str) or "{}")
        except (ValueError, TypeError):
            self._playlists = {}
        if "Favoritos" not in self._playlists:
            self._playlists["Favoritos"] = []
        self._entry_added_at = playlist_sync.entry_dates(self._playlists, json.loads(self._settings.value("entryAddedAt", "{}", str) or "{}"))
        self._activity = json.loads(self._settings.value("accountActivity", "{}", str) or "{}")
        if not self._activity:
            self._activity = {"queries": {query: len(self._recent_queries) - index for index, query in enumerate(self._recent_queries)}}
        self._playlist_order = self._settings.value("playlistOrder", [], list) or []
        self._pinned_playlists = set(self._settings.value("pinnedPlaylists", [], list) or [])
        try:
            self._online_tracks = json.loads(self._settings.value("onlineTracksData", "{}", str) or "{}")
        except (ValueError, TypeError):
            self._online_tracks = {}
        self._online_tracks = identity.normalize_online_tracks(self._online_tracks)
        try:
            linked = json.loads(self._settings.value("linkedLocalIds", "{}", str) or "{}")
        except (ValueError, TypeError):
            linked = {}
        self._linked_ids = {str(k): str(v) for k, v in linked.items()} if isinstance(linked, dict) else {}
        self._path_ids = {}
        self._auto_attempted = set()
        self._auto_batches = {}
        self._auto_ready = set()
        self._active_download_id = ''
        self._library_scanned = False
        self._library_scan_running = False
        self._library_scan_pending = False
        self._library_scan_generation = 0
        # Esqueleto del Inicio: solo cuando no hay nada que mostrar todavía (primer inicio de sesión o primer arranque).
        self._home_loading = False
        self._home_ready = set()
        self._playlist_importer = PlaylistImportController(self, parent=self)
        # Modo video (selector MP3 / MP4): el flujo en línea trae imagen además de audio. Los videos que no ofrecen un
        # MP4 con sonido se recuerdan para no volver a intentarlo.
        self._video_mode = False
        self._video_local = None  # Local song being watched through its YouTube video.
        self._no_video = set()
        self._video_check_url = ""
        self._checking_videos = set()
        self._videoChecked.connect(self._apply_video_check)
        self.playerChanged.connect(self._check_current_video)
        self._player.hasVideoChanged.connect(self.videoModeChanged)
        self._alternatives = AlternativesController(self, parent=self)
        self._related = RelatedController(self, parent=self)
        self._lyrics = LyricsController(self, parent=self)
        self._connect.progressTick.connect(self._lyrics._sync_position)
        self._auto_download_playlists = set(self._settings.value("autoDownloadPlaylists", [], list) or [])
        try:
            self._playlist_descriptions = json.loads(self._settings.value("playlistDescriptions", "{}", str) or "{}")
        except (ValueError, TypeError):
            self._playlist_descriptions = {}
        self._notice = {}
        self._cache_fallback_tried = set()
        self._notice_retry = None
        self._download_queue = []
        self._update = {}
        self._update_state = "idle"
        self._update_check = "idle"   # idle, checking, uptodate, failed; «available» se deduce del estado
        self._update_progress = 0.0
        self._update_error = ""
        self._update_cancelled = False
        self._merge_favorites_sources()
        self._save_playlists()
        self._settings.setValue("favorites", list(self._favorites))
        self._player.positionChanged.connect(lambda _: self.playerChanged.emit())
        self._player.durationChanged.connect(lambda _: self.playerChanged.emit())
        self._player.playbackStateChanged.connect(self._playback_state_changed)
        self._playback_session_timer = QTimer(self)
        self._playback_session_timer.setInterval(5000)
        self._playback_session_timer.timeout.connect(self._save_playback_session)
        self._playback_session_timer.start()
        self._listening_sample = None
        self._listening_started = False
        self._listening_elapsed = 0
        self._last_listening_save = 0.0
        self._listening_timer = QTimer(self)
        self._listening_timer.setInterval(1000)
        self._listening_timer.timeout.connect(self._sample_listening)
        self._listening_timer.start()
        self._player.mediaStatusChanged.connect(self._media_status)
        self._searchFinished.connect(self._apply_search)
        self._searchPageFinished.connect(self._apply_search_page)
        self._artist_open = self._album_open = self._mix_open = False
        self._artist, self._album, self._artist_all = {}, {}, []
        self._mix, self._mix_saved = {}, False
        self._artist_loading = self._album_loading = self._artist_all_loading = self._artist_all_loaded = False
        self._artist_error = ""
        self._artist_gen = self._album_gen = 0
        self._online_queue, self._online_index = [], -1
        self._online_original = []
        self._online_generation = 0
        self._stream_generation = 0
        self._stream_cache = {}
        # Audio completo de la canción online actual y la siguiente: evita esperas y cortes.
        self._prefetched, self._prefetching = OrderedDict(), set()
        self._prefetch_timer = QTimer(self)
        self._prefetch_timer.setSingleShot(True)
        self._prefetch_timer.setInterval(2500)
        self._prefetch_timer.timeout.connect(self._prefetch_upcoming)
        self._prefetchReady.connect(self._store_prefetch)
        self._online_waiting = False
        try:
            self._artist_directory = dict(json.loads(self._settings.value("artistDirectory", "{}", str) or "{}"))
        except (TypeError, ValueError):
            self._artist_directory = {}
        self._artist_avatar_pending = set()
        self._artist_avatar_retry = {}
        self._artist_avatar_slots = threading.Semaphore(2)
        self._artistAvatarReady.connect(self._apply_artist_avatar)
        self._artistReady.connect(self._apply_artist)
        self._artistSongsReady.connect(self._apply_artist_songs)
        self._albumReady.connect(self._apply_album)
        self._for_you = {"songs": [], "artists": [], "mode": ""}
        self._for_you_retries = 0
        self._for_you_loading = False
        self._for_you_generation = 0
        self._playlist_sugg = {"playlist": "", "songs": [], "loading": False}
        self._playlist_sugg_generation = 0
        self._playlist_sugg_collapsed = False
        self._recommender = Recommender(
            self._related_songs,
            lambda query: youtube_streams.search(query, self._extract_info, 12))
        try:
            self._recommender.restore(json.loads(self._settings.value("forYouCache", "{}", str) or "{}"))
        except (TypeError, ValueError):
            pass
        try:
            self._recommender.restore_playlists(json.loads(self._settings.value("playlistSuggestionsCache", "{}", str) or "{}"))
        except (TypeError, ValueError):
            pass
        self._playlist_sugg_collapsed = self._settings.value("playlistSuggestionsCollapsed", False, bool)
        self._forYouReady.connect(self._apply_for_you)
        self._playlistSuggestionsReady.connect(self._apply_playlist_suggestions)
        self._downloadEvent.connect(self._handle_download_event)
        self._refresh_after_download = QTimer(self)
        self._refresh_after_download.setSingleShot(True)
        self._refresh_after_download.setInterval(900)
        self._refresh_after_download.timeout.connect(self.refresh)
        self._streamReady.connect(self._play_stream)
        self._autoplayReady.connect(self._apply_autoplay)
        self._autoplay_tried, self._autoplay_loading = "", False
        self._updateEvent.connect(self._handle_update_event)
        self._player.errorOccurred.connect(self._player_error)
        self._waves, self._waves_pending = {}, set()
        self._file_checks = {}
        self._waveReady.connect(self._apply_wave)
        self._crossfade = Crossfade(self)
        self._authResult.connect(self._apply_auth_result)
        self._linkResult.connect(self._apply_link_result)
        self._link_state, self._link_qr, self._link_code, self._link_url, self._link_error = "", "", "", "", ""
        self._link_busy, self._link_stop, self._link_token, self._link_generation = False, None, "", 0
        self._link_remaining = 0
        self._link_expires_at = 0.0
        self._link_started_at = 0.0
        self._link_auto_retries = 0
        self._link_countdown = QTimer(self)
        self._link_countdown.setInterval(1000)
        self._link_countdown.timeout.connect(self._tick_link_countdown)
        self._remotePlaylists.connect(self._apply_remote_playlists)
        self._cloudSaveFailed.connect(self._on_cloud_save_failed)
        self._libraryScanReady.connect(self._apply_library_scan)
        self._sync_base = {}
        self._sync_base_section = {}
        self._cloud_dirty = False
        self._cloud_sync_generation = 0
        self._cloud_session = 0
        self._cloud_save_request = None
        self._cloud_read_request = 0
        self._cloud_sync_lock = threading.Lock()
        self._cloud_retry_timer = QTimer(self)
        self._cloud_retry_timer.setSingleShot(True)
        self._cloud_retry_timer.setInterval(8000)
        self._cloud_retry_timer.timeout.connect(self._retry_cloud_save)
        self._devicesPolled.connect(self._apply_polled_devices)
        self._deviceRevoked.connect(self._device_revoked)
        self._device_timer = QTimer(self)
        self._device_timer.setInterval(10000)
        self._device_timer.timeout.connect(self._poll_devices)
        self._device_timer.start()
        if load_startup:
            threading.Thread(target=stream_prefetch.prune_cache, args=(STREAM_CACHE_DIR,), daemon=True).start()
            self._restore_playback_session()
            self._restore_library_cache()
            self._restore_for_you_cache()
            self._home_loading = not self._library_all and not self._recent_paths and not self._for_you["songs"]
            if self._home_loading:
                # Nunca se queda el esqueleto para siempre: sin red o sin música, a los 12 s se retira.
                QTimer.singleShot(12000, self._finish_home_loading)
            self.refresh()
            if self._cloud.refresh_token:
                threading.Thread(target=self._restore_session, daemon=True).start()
            QTimer.singleShot(4000, self.checkForUpdate)
            QTimer.singleShot(400 if not self._for_you["songs"] else 1800, lambda: self.refreshForYou(False))

    @Property("QVariantList", notify=searchResultsChanged)
    def searchResults(self):
        return self._search_results

    @Property("QVariantList", notify=searchResultsChanged)
    def searchArtists(self):
        return self._search_artists

    @Property(bool, notify=searchResultsChanged)
    def searchHasMore(self):
        return bool(self._search_continuation)

    @Property(bool, notify=searchResultsChanged)
    def searchLoadingMore(self):
        return self._search_loading_more

    SEARCH_FILTERS = ("all", "songs", "videos", "albums", "artists", "playlists")

    @Property(str, notify=searchFilterChanged)
    def searchFilter(self):
        value = self._settings.value("searchFilter", "songs", str)
        return value if value in self.SEARCH_FILTERS else "songs"

    @Slot(str)
    def setSearchFilter(self, value):
        """Todos, Canciones, Videos, Álbumes, Artistas o Playlists; repite la búsqueda en curso con el filtro nuevo."""
        if value not in self.SEARCH_FILTERS or value == self.searchFilter:
            return
        self._settings.setValue("searchFilter", value)
        self.searchFilterChanged.emit()
        if self._search_query:
            self.search(self._search_query, False)

    def _search_catalog(self, query, kind):
        """Busca en el catálogo de YouTube Music; si no responde, cae a la búsqueda normal de YouTube."""
        return self._search_catalog_page(query, kind)[0]

    def _search_catalog_page(self, query, kind):
        """Como _search_catalog, pero devuelve también el token de la página siguiente."""
        try:
            if kind == "artists":
                return [{"kind": "artist", "name": artist["name"], "browseId": artist["browse_id"], "photo": artist["photo"]}
                        for artist in ytmusic.search_artists(query)[:24]], ""
            page = ytmusic.search_page(query, kind if kind in self.SEARCH_FILTERS else "songs")
            if page["items"] or kind in ("albums", "playlists"):
                return page["items"], page["continuation"]
        except Exception:
            if kind in ("artists", "albums", "playlists"):
                raise
        results = []
        for item in youtube_streams.search(query, self._extract_info, 12):
            video_id = item.get("id") or ""
            results.append({
                "id": video_id,
                "title": item.get("title") or i18n.tr("Sin título"),
                "subtitle": item.get("channel") or item.get("uploader") or "YouTube",
                "thumbnail": f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
                "url": item.get("webpage_url") or f"https://www.youtube.com/watch?v={video_id}",
            })
        return results, ""

    def _save_clicks(self):
        self._settings.setValue("clickStats", json.dumps(self._clicks_stats.export(), ensure_ascii=False, separators=(",", ":")))

    @Slot()
    def flushListening(self):
        self._sample_listening()
        if hasattr(self, "_crossfade"): self._crossfade.cancel()
        if getattr(self, "_connect", None): self._connect.stop(mark_offline=True)
        self._save_playback_session()
        self._save_clicks()
        self._settings.sync()

    @staticmethod
    def _session_track(track):
        item = dict(track or {})
        item.pop("_stream_generation", None)
        item.pop("_retry_attempt", None)
        return item

    def _save_playback_session(self):
        """Guarda la pista, su cola y la posición sin provocar reproducción automática."""
        if not self._current:
            return
        online = self._online_queue_active()
        queue = self._online_queue if online else self._queue
        index = self._online_index if online else self._queue_index
        position = max(int(self._player.position()), int(getattr(self, "_pending_seek", 0)))
        state = {
            "current": self._session_track(self._current),
            "queue": [self._session_track(row) for row in queue],
            "index": index,
            "position": position,
            "online": online,
            "queueArtist": self._queue_artist,
            "origin": list(getattr(self, "_playback_origin", ("", ""))),
        }
        self._settings.setValue("playbackSession", json.dumps(state, ensure_ascii=False, separators=(",", ":")))

    def _restore_playback_session(self):
        try:
            state = json.loads(self._settings.value("playbackSession", "{}", str) or "{}")
            current = self._session_track(state.get("current"))
            queue = [self._session_track(row) for row in state.get("queue", []) if isinstance(row, dict)]
            position = max(0, int(state.get("position", 0)))
        except (TypeError, ValueError, json.JSONDecodeError):
            return
        if not current:
            return
        path = current.get("path", "")
        if path and not Path(path).is_file():
            return
        queue = [row for row in queue if not row.get("path") or Path(row["path"]).is_file()]
        key = current.get("path") or current.get("url")
        if not any((row.get("path") or row.get("url")) == key for row in queue):
            queue.insert(0, current)
        index = next((i for i, row in enumerate(queue)
                      if (row.get("path") or row.get("url")) == key), 0)
        self._current = current
        self._queue_artist = str(state.get("queueArtist", ""))
        origin = state.get("origin")
        if isinstance(origin, list) and len(origin) == 2 and all(isinstance(value, str) for value in origin):
            self._playback_origin = tuple(origin)
        self._pending_seek = position
        self._play_when_ready = False
        if state.get("online") and current.get("url") and not path:
            self._online_queue, self._online_index = queue, index
        else:
            self._queue, self._queue_index = queue, index
            if path:
                self._player.setSource(QUrl.fromLocalFile(path))
        self.playerChanged.emit()

    # --- Artistas: foto, canciones más escuchadas, todas sus canciones y discografía ---

    @Property(bool, notify=artistChanged)
    def artistOpen(self): return self._artist_open

    @Property(str, notify=artistChanged)
    def artistName(self): return self._artist.get("name", "")

    @Property(str, notify=artistChanged)
    def artistPhoto(self): return self._artist.get("photo", "")

    @Property(str, notify=artistChanged)
    def artistSubscribers(self): return self._artist.get("subscribers", "")

    @Property(str, notify=artistChanged)
    def artistError(self): return self._artist_error

    @Property(bool, notify=artistChanged)
    def artistLoading(self): return self._artist_loading

    @Property("QVariantList", notify=artistChanged)
    def artistTopSongs(self): return self._artist.get("top_songs", [])

    @Property("QVariantList", notify=artistChanged)
    def artistAlbums(self): return self._artist.get("albums", [])

    @Property("QVariantList", notify=artistChanged)
    def artistSingles(self): return self._artist.get("singles", [])

    @Property("QVariantList", notify=artistChanged)
    def artistAllSongs(self): return self._artist_all

    @Property(bool, notify=artistChanged)
    def artistCanLoadAll(self): return bool(self._artist.get("songs_playlist")) and not self._artist_all_loaded

    @Property(bool, notify=artistChanged)
    def artistAllLoading(self): return self._artist_all_loading

    @Property(bool, notify=artistChanged)
    def albumOpen(self): return self._album_open

    @Property(bool, notify=artistChanged)
    def albumLoading(self): return self._album_loading

    @Property(str, notify=artistChanged)
    def albumTitle(self): return self._album.get("title", "")

    @Property(str, notify=artistChanged)
    def albumYear(self): return self._album.get("year", "")

    @Property(str, notify=artistChanged)
    def albumArtist(self): return self._album.get("artist", "")

    @Property(str, notify=artistChanged)
    def albumThumbnail(self): return self._album.get("thumbnail", "")

    @Property(str, notify=artistChanged)
    def albumKind(self): return self._album.get("kind", "album")

    @Property("QVariantList", notify=artistChanged)
    def albumTracks(self): return self._album.get("tracks", [])

    def _decorate_tracks(self, tracks):
        """Marca descargadas y favoritas, igual que los resultados de búsqueda."""
        for item in tracks:
            video_id = item.get("id", "")
            self._mark_local(item, video_id)
            item["favorite"] = bool(f"youtube:{video_id}" in self._favorites or item.get("url", "") in self._favorites)
        return tracks

    @Slot(str, str)
    def openArtist(self, browse_id, name):
        self._artist_gen += 1
        generation = self._artist_gen
        self._artist_open = True
        self._artist = {"name": name or "", "browse_id": browse_id or ""}
        self._artist_all, self._artist_all_loaded, self._artist_all_loading = [], False, False
        self._artist_loading, self._artist_error = True, ""
        self._album_open, self._album = False, {}
        self.artistChanged.emit()

        def worker():
            try:
                target = browse_id
                if not target:
                    found = ytmusic.find_artist(name)
                    target = found["browse_id"] if found else ""
                page = ytmusic.artist_page(target) if target else {}
                self._artistReady.emit(page, generation)
            except Exception as exc:
                self._artistReady.emit({"error": str(exc).splitlines()[-1] if str(exc) else "error"}, generation)

        threading.Thread(target=worker, daemon=True).start()

    @Slot(object, int)
    def _apply_artist(self, page, generation):
        if generation != self._artist_gen:
            return
        self._artist_loading = False
        if page.get("error") or not page.get("name"):
            self._artist_error = i18n.tr("No se pudo cargar este artista. Revisa tu conexión.")
        else:
            self._decorate_tracks(page.get("top_songs", []))
            self._artist = page
        self.artistChanged.emit()

    @Slot()
    def closeArtist(self):
        self._artist_gen += 1
        self._artist_open = self._album_open = self._mix_open = False
        self._artist, self._album, self._artist_all = {}, {}, []
        self._mix, self._mix_saved = {}, False
        self._artist_all_loaded = self._artist_all_loading = self._artist_loading = False
        self.artistChanged.emit()

    @Slot()
    def loadAllArtistSongs(self):
        playlist = self._artist.get("songs_playlist")
        if not playlist or self._artist_all_loading or self._artist_all_loaded:
            return
        generation = self._artist_gen
        self._artist_all_loading = True
        self.artistChanged.emit()
        name = self._artist.get("name", "")

        def worker():
            try:
                tracks = ytmusic.playlist_tracks(playlist, limit=300, artist=name)
            except Exception:
                tracks = []
            self._artistSongsReady.emit(tracks, generation)

        threading.Thread(target=worker, daemon=True).start()

    @Slot(object, int)
    def _apply_artist_songs(self, tracks, generation):
        if generation != self._artist_gen:
            return
        self._artist_all = self._decorate_tracks(tracks)
        self._artist_all_loading = False
        self._artist_all_loaded = bool(tracks)
        self.artistChanged.emit()

    @Slot(str)
    def openAlbum(self, browse_id):
        if not browse_id:
            return
        self._album_gen += 1
        generation = self._album_gen
        self._album_open, self._album_loading, self._album = True, True, {"kind": "album"}
        self.artistChanged.emit()

        def worker():
            try:
                page = ytmusic.album_page(browse_id)
                page.setdefault("kind", "album")
            except Exception:
                page = {}
            self._albumReady.emit(page, generation)

        threading.Thread(target=worker, daemon=True).start()

    @Slot(str)
    @Slot(str, str, str, str)
    def openOnlinePlaylist(self, browse_id, title="", subtitle="", thumbnail=""):
        if not browse_id:
            return
        self._album_gen += 1
        generation = self._album_gen
        self._album_open, self._album_loading = True, True
        self._album = {"browse_id": browse_id, "title": title, "artist": subtitle, "year": "", "thumbnail": thumbnail, "kind": "playlist", "tracks": []}
        self.artistChanged.emit()

        def worker():
            try:
                page = ytmusic.playlist_page(browse_id)
                if not page.get("title") and title:
                    page["title"] = title
                if not page.get("thumbnail") and thumbnail:
                    page["thumbnail"] = thumbnail
                if not page.get("artist") and subtitle:
                    page["artist"] = subtitle
                page["kind"] = "playlist"
            except Exception:
                page = {}
            self._albumReady.emit(page, generation)

        threading.Thread(target=worker, daemon=True).start()

    @Slot(object, int)
    def _apply_album(self, page, generation):
        if generation != self._album_gen:
            return
        self._album_loading = False
        if page.get("tracks"):
            self._decorate_tracks(page["tracks"])
            self._album = page
        else:
            self._album_open = False
            self._show_notice(i18n.tr("No se pudo cargar este álbum."), None)
        self.artistChanged.emit()

    @Slot()
    def closeAlbum(self):
        self._album_gen += 1
        self._album_open, self._album_loading, self._album = False, False, {}
        self.artistChanged.emit()

    @Property(bool, notify=autoplayChanged)
    def autoplay(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_autoplay()
        return self._settings.value("autoplay", True, bool)

    @Slot(bool)
    def setAutoplay(self, enabled):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.set_remote_autoplay(bool(enabled))
            self.autoplayChanged.emit()
            return
        self._settings.setValue("autoplay", bool(enabled))
        self._preference_changed("autoplay")
        if not enabled:
            self._autoplay_error = ""
            self._online_waiting = False
        self.autoplayChanged.emit()
        self.playerChanged.emit()
        if getattr(self, "_connect", None):
            self._connect.schedule_publish(200)
        if enabled and self._current:
            self._maybe_autoplay(self._current)

    def _maybe_autoplay(self, item):
        """Al sonar lo último de la cola online, busca canciones parecidas y las deja a continuación."""
        if getattr(self, "_queue_artist", "") and not any(getattr(self, "_playback_origin", ("", ""))):
            return
        video_id = item.get("id") or self._path_ids.get(item.get("path", ""), "")
        if not self.autoplay or not video_id or self._autoplay_loading:
            return
        if video_id == self._autoplay_tried and (not getattr(self, "_autoplay_error", "") or getattr(self, "_autoplay_attempts", 0) >= 3):
            return
        collection = bool(getattr(self, "_playback_origin", ("", ""))[0] or getattr(self, "_playback_origin", ("", ""))[1])
        queue = self._queue if collection else self._online_queue
        index = self._queue_index if collection else self._online_index
        if queue and index < len(queue) - 1:
            return
        if not collection and (not queue or not 0 <= index < len(queue) or queue[index].get("id") != video_id):
            self._online_queue, self._online_index = [dict(item)], 0
        self._autoplay_collection = collection
        if video_id != self._autoplay_tried:
            self._autoplay_attempts = 0
        self._autoplay_attempts = getattr(self, "_autoplay_attempts", 0) + 1
        self._autoplay_error = ""
        self._autoplay_tried, self._autoplay_loading = video_id, True
        self.playerChanged.emit()
        generation = self._online_generation
        snapshot = [dict(row) for row in queue] if collection else []

        def work():
            try:
                if snapshot:
                    ids = [row.get("id") or self._path_ids.get(row.get("path", ""), "") for row in snapshot]
                    seeds = playlist_seeds(ids, lambda seed: self._clicks_stats.count(song_key("", seed)))
                    tracks = self._recommender.for_playlist(seeds, set(ids), [row.get("title", "") for row in snapshot], fresh=True).get("songs", [])
                else:
                    tracks = self._related_songs(video_id)
            except Exception:
                tracks = []
            self._autoplayReady.emit(video_id, tracks or [], generation)
        threading.Thread(target=work, daemon=True).start()

    @Slot(str, list, int)
    def _apply_autoplay(self, video_id, tracks, generation):
        if generation != self._online_generation:
            return
        self._autoplay_loading = False
        collection = getattr(self, "_autoplay_collection", False)
        queue = self._queue if collection else self._online_queue
        if not self.autoplay or not queue:
            return
        current_id = self._current.get("id") or self._path_ids.get(self._current.get("path", ""), "")
        if current_id != video_id and not collection and queue[-1].get("id") != video_id:
            self._maybe_autoplay(self._current)
            return
        more = pick_autoplay(tracks, [track.get("id") or self._path_ids.get(track.get("path", ""), "") for track in queue])
        queue.extend(more)
        if more and hasattr(self, "_prefetch_timer") and not self._stream_resolving:
            self._prefetch_timer.start()
        self._autoplay_error = "" if more else i18n.tr("No se pudieron agregar canciones similares. Toca para reintentar.")
        self.playerChanged.emit()
        if not more and getattr(self, "_autoplay_attempts", 0) < 3:
            QTimer.singleShot(1500, lambda: self._maybe_autoplay(self._current)
                              if generation == self._online_generation and self._current.get("id") == video_id else None)
            return
        if self._online_waiting:
            self._online_waiting = False
            if not getattr(self, "_play_when_ready", True):
                return
            if (self._current.get("path") or self._current.get("url")) in getattr(self, "_playback_failures", set()):
                self._continue_after_failure()
            else:
                self.skip(1) if collection else self._advance_online(1)

    def _reset_online_queue(self):
        self._online_generation += 1
        self._online_queue, self._online_index, self._online_original = [], -1, []
        self._autoplay_tried, self._autoplay_loading, self._online_waiting = "", False, False
        self._autoplay_attempts, self._autoplay_error = 0, ""

    @Property(str, notify=playerChanged)
    def autoplayError(self): return getattr(self, "_autoplay_error", "")

    @Property(bool, notify=playerChanged)
    def autoplayLoading(self): return self._autoplay_loading

    @Slot()
    def retryAutoplay(self):
        if self._autoplay_loading: return
        self._autoplay_tried, self._autoplay_attempts, self._autoplay_error = "", 0, ""
        self._maybe_autoplay(self._current)

    def _online_queue_active(self):
        return bool(self._online_queue and self._current.get("url") and not self._current.get("path"))

    def _advance_online(self, step):
        """Pasa a la siguiente (o anterior) canción de la lista online en curso. True si había una."""
        queue = self._online_queue
        if not queue or not 0 <= self._online_index < len(queue) or self._current.get("id") != queue[self._online_index].get("id"):
            return False
        target = self._online_index + step
        if self._repeat_mode == 1:
            target %= len(queue)
        if 0 <= target < len(queue):
            self._online_index = target
            self._play_online(queue[target])
        elif step > 0 and self._autoplay_loading:
            self._online_waiting = True
        return True

    @Slot("QVariantList", int)
    def playOnlineList(self, tracks, index):
        """Reproduce una lista de canciones de YouTube Music desde ``index`` y sigue con las demás."""
        queue = [dict(track) for track in (tracks or []) if track.get("url")]
        if not queue or not 0 <= index < len(queue):
            return
        connect = getattr(self, "_connect", None)
        if connect and connect.is_controlling_remote():
            if connect.play_track_on_remote(queue[index], queue, index, "search", ""):
                return
        if connect:
            connect.claim_local_playback()
        self._playback_origin = ("", "")
        self._queue_artist = ""
        self._video_local = None
        self._playback_failures = set()
        self._reset_online_queue()
        self._online_queue, self._online_index = queue, index
        self._play_online(queue[index])

    @Property("QVariantList", notify=forYouChanged)
    def forYou(self):
        return self._for_you["songs"]

    @Property("QVariantList", notify=forYouChanged)
    def forYouArtists(self):
        return self._for_you["artists"]

    @Property(str, notify=forYouChanged)
    def forYouMode(self):
        return self._for_you.get("mode", "")

    @Property(bool, notify=forYouChanged)
    def forYouLoading(self):
        return self._for_you_loading

    def _weekly_mix_key(self):
        return "weeklyMix/" + (self._user.get("uid") or "guest")

    def _weekly_mix_snapshot(self):
        try:
            return json.loads(self._settings.value(self._weekly_mix_key(), "{}", str) or "{}")
        except (ValueError, TypeError):
            return {}

    def _weekly_mix_tracks(self, tracks):
        owned_ids = set(self._path_ids.values()) | self._playlist_video_ids()
        owned_ids.update(self._playlist_video_id(key) for key in self._favorites)
        saved = [row for keys in self._playlists.values() for key in keys
                 if (row := self._online_tracks.get(identity.entry_for(self._playlist_video_id(key))))]
        excluded = {normalize_title(row.get("title", "")) for row in [*self._library_all, *saved]}
        return [row for row in tracks if row.get("id") not in owned_ids
                and normalize_title(row.get("title", "")) not in excluded]

    @Property("QVariantList", notify=discoveryChanged)
    def homeMixes(self):
        snapshot = self._weekly_mix_snapshot()
        weekly = self._weekly_mix_tracks(snapshot.get("tracks", [])) if snapshot.get("week") == mix_week(time.time()) else []
        mixes = [{"key": "weekly", "eyebrow": i18n.tr("Hecho para ti"), "title": i18n.tr("Tu mix semanal"),
                  "description": i18n.tr("Descubrimientos nuevos cada lunes"), "tracks": weekly, "canSave": True}]
        if self._for_you.get("owner") == self._weekly_mix_key():
            mixes.extend(dict(mix, eyebrow=i18n.tr("Mixes rápidos"),
                              title=i18n.tr("Mix de %1").replace("%1", mix.get("artist") or mix["seed"]),
                              description=i18n.tr("%1 y artistas similares").replace("%1", mix["artist"])
                              if mix.get("artist") else i18n.tr("Canciones parecidas"),
                              tracks=self._decorate_tracks([dict(row) for row in mix["tracks"]]),
                              canSave=True)
                         for mix in self._for_you.get("mixes", []))
        favorites = self._resolve_playlist_keys(list(dict.fromkeys([*self._playlists.get("Favoritos", []), *sorted(self._favorites)])))
        candidates = {self._id_of(row) or row.get("path"): row
                      for row in [*self.recentPlayed, *self._online_tracks.values(), *self._library_all]}
        played = [(self._clicks(self._row_keys(row)), row) for row in candidates.values()]
        top = [row for count, row in sorted(played, key=lambda item: -item[0]) if count > 0][:30]
        mixes.extend([{"key": "most-played", "eyebrow": i18n.tr("Vuelve a escuchar"), "title": i18n.tr("Tus más escuchadas"),
                       "description": i18n.tr("Lo que más reproduces"), "tracks": top, "canSave": True},
                      {"key": "favorites", "eyebrow": i18n.tr("Vuelve a escuchar"), "title": i18n.tr("Favoritos"),
                       "description": i18n.tr("Las canciones que marcaste"), "tracks": favorites, "canSave": False}])
        return [mix for mix in mixes if mix["tracks"]]

    @Property(bool, notify=mixChanged)
    def mixOpen(self): return getattr(self, "_mix_open", False)

    @Property(str, notify=mixChanged)
    def mixKey(self): return getattr(self, "_mix", {}).get("key", "")

    @Property(str, notify=mixChanged)
    def mixEyebrow(self): return getattr(self, "_mix", {}).get("eyebrow", "")

    @Property(str, notify=mixChanged)
    def mixTitle(self): return getattr(self, "_mix", {}).get("title", "")

    @Property(str, notify=mixChanged)
    def mixDescription(self): return getattr(self, "_mix", {}).get("description", "")

    @Property("QVariantList", notify=mixChanged)
    def mixTracks(self): return getattr(self, "_mix", {}).get("tracks", [])

    @Property(bool, notify=mixChanged)
    def mixCanSave(self): return bool(getattr(self, "_mix", {}).get("canSave", False))

    @Property(bool, notify=mixChanged)
    def mixSaved(self): return bool(getattr(self, "_mix_saved", False))

    @Slot(str)
    def openHomeMix(self, key):
        found = next((mix for mix in self.homeMixes if mix["key"] == key), None)
        if not found or not found.get("tracks"):
            return
        self._artist_open = self._album_open = False
        self._mix = dict(found, tracks=self._decorate_tracks([dict(row) for row in found["tracks"]]))
        self._mix_open = True
        self._mix_saved = False
        self.artistChanged.emit()
        self.mixChanged.emit()

    @Slot()
    def closeMix(self):
        if not getattr(self, "_mix_open", False):
            return
        self._mix_open = False
        self._mix = {}
        self._mix_saved = False
        self.mixChanged.emit()

    @Slot(str)
    def playHomeMix(self, key):
        self.playHomeMixFrom(key, 0, False)

    @Slot(str, int, bool)
    def playHomeMixFrom(self, key, index=0, shuffle=False):
        found = next((mix for mix in self.homeMixes if mix["key"] == key), None)
        if not found and getattr(self, "_mix_open", False) and self._mix.get("key") == key:
            found = self._mix
        tracks = (found or {}).get("tracks") or []
        queue = [row for row in tracks if row.get("path") or row.get("url")]
        if not queue:
            return
        title = (found or {}).get("title", "")
        idx = max(0, min(int(index), len(queue) - 1))
        if shuffle and len(queue) > 1:
            idx = random.randrange(len(queue))
        if self._connect and self._connect.is_controlling_remote():
            remote = [self._connect_track_dict(row) for row in queue]
            if self._connect.play_track_on_remote(remote[idx], remote, idx, "search", title):
                return
        if self._connect:
            self._connect.claim_local_playback()
        self._playback_failures = set()
        self._playback_origin = ("playlist", title) if title else ("", "")
        self._queue_artist = ""
        if shuffle:
            self._shuffle = True
            self._queue_original = list(queue)
            picked = queue[idx]
            rest = [row for i, row in enumerate(queue) if i != idx]
            random.shuffle(rest)
            self._queue, self._queue_index = [picked, *rest], 0
            self.playerChanged.emit()
        else:
            self._queue, self._queue_index = queue, idx
        self._start_queue_track(self._queue[self._queue_index])

    @Slot(str)
    def saveHomeMixAsPlaylist(self, key):
        found = next((mix for mix in self.homeMixes if mix["key"] == key), None)
        if not found and getattr(self, "_mix_open", False) and self._mix.get("key") == key:
            found = self._mix
        if not found or found.get("key") == "favorites":
            return
        tracks = [row for row in (found.get("tracks") or []) if row.get("path") or row.get("id") or row.get("url")]
        if not tracks:
            return
        base_name = (found.get("title") or i18n.tr("Mix")).strip()
        name = base_name
        suffix = 2
        existing_lower = {k.lower() for k in self._playlists}
        while name.lower() in existing_lower or name == "Favoritos":
            name = f"{base_name} ({suffix})"
            suffix += 1
        entries = []
        now_ms = int(time.time() * 1000)
        dates = {}
        for idx, row in enumerate(tracks):
            vid = self._id_of(row)
            if row.get("path") and os.path.isfile(row["path"]):
                entry_key = row["path"]
            elif vid:
                entry_key = f"youtube:{vid}"
                self._online_tracks[entry_key] = dict(row, id=vid, url=row.get("url") or self._watch_url(vid))
            else:
                continue
            if entry_key not in entries:
                entries.append(entry_key)
                dates[entry_key] = now_ms + idx
        if not entries:
            return
        self._playlist_order = self._ordered_playlist_names() + [name]
        self._playlists[name] = entries
        if hasattr(self, "_playlist_dates"):
            self._playlist_dates[name] = dates
        if found.get("description") and hasattr(self, "_playlist_descriptions"):
            self._playlist_descriptions[name] = found["description"]
        self._save_playlists()
        self.playlistsChanged.emit()
        self._schedule_cloud_save()
        if getattr(self, "_mix_open", False) and self._mix.get("key") == key:
            self._mix_saved = True
            self.mixChanged.emit()
        self._show_notice(i18n.tr("Playlist «{name}» guardada", name=name), kind="info")

    @Property(bool, notify=homeLoadingChanged)
    def homeLoading(self):
        return self._home_loading

    @Property(bool, notify=videoModeChanged)
    def videoMode(self):
        return self._video_mode

    @Property(bool, notify=videoModeChanged)
    def videoAvailable(self):
        current = self._current or {}
        if current.get("path"):
            if self._player.hasVideo():
                return True
            # A downloaded song with a known YouTube id can still show its video (streamed, like on Android).
            video_id = self._local_video_id(current)
            if not video_id or video_id in self._no_video:
                return False
            cached = self._stream_cache.get(self._stream_key(self._watch_url(video_id), True))
            return bool(cached and time.monotonic() - cached[0] < 600)
        url, video_id = current.get("url"), current.get("id")
        if not url or not video_id or video_id in self._no_video:
            return False
        cached = self._stream_cache.get(self._stream_key(url, True))
        return bool((self._video_mode and self._player.hasVideo())
                    or (cached and time.monotonic() - cached[0] < 600))

    def _local_video_id(self, item):
        video_id = (identity.bare_id(item.get("id")) or item.get("id")
                    or identity.bare_id(item.get("playlistKey"))
                    or self._path_ids.get(item.get("path", ""), "")
                    or self._linked_ids.get(item.get("path", ""), ""))
        return video_id if re.fullmatch(r"[A-Za-z0-9_-]{11}", str(video_id or "")) else ""

    @staticmethod
    def _watch_url(video_id):
        return "https://www.youtube.com/watch?v=" + video_id

    @Slot()
    def _check_current_video(self):
        item = dict(self._current or {})
        if item.get("path"):
            local_id = self._local_video_id(item)
            url = self._watch_url(local_id) if local_id and not self._player.hasVideo() else ""
            if local_id:
                item = {"id": local_id, "url": url, "kind": ""}
        else:
            url = item.get("url") or ""
        if self._stream_resolving and not self._video_mode:
            return
        if url == self._video_check_url:
            return
        self._video_check_url = url
        self.videoModeChanged.emit()
        video_id = item.get("id") or ""
        if not url or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id) or self.videoAvailable or video_id in self._no_video:
            return
        if url in self._checking_videos or self._video_mode:
            return
        self._checking_videos.add(url)

        def check():
            try:
                result = self._resolve_video(item)
            except Exception:
                result = None
            try:
                self._videoChecked.emit(url, result)
            except RuntimeError:
                pass  # La ventana se cerró mientras se comprobaba el video.

        threading.Thread(target=check, daemon=True, name="musicbox-video-check").start()

    def _resolve_video(self, item):
        source_id = ytmusic.playable_video_source(item["id"], item.get("kind") or "")
        if not source_id:
            return None
        source = "https://www.youtube.com/watch?v=" + source_id
        return youtube_streams.resolve_stream(source, self._extract_info, video=True)

    @Slot(str, object)
    def _apply_video_check(self, url, info):
        self._checking_videos.discard(url)
        if info and info.get("url"):
            self._stream_cache[self._stream_key(url, True)] = (time.monotonic(), info["url"], {})
        if url == self._video_check_url:
            self.videoModeChanged.emit()

    def _wants_video(self, item):
        return bool(self._video_mode and item.get("url") and not item.get("path")
                    and item.get("id") not in self._no_video)

    @staticmethod
    def _stream_key(url, video):
        return f"{url}#video" if video else url

    def _stream_ready_for(self, item):
        """Streaming ya resuelto: el reproductor arranca sin esperar la red, lo que permite el crossfade."""
        url = (item or {}).get("url") or ""
        if not url or item.get("path"):
            return False
        cached = self._stream_cache.get(self._stream_key(url, False))
        return bool(cached and time.monotonic() - cached[0] < 600)

    def _drop_stream_cache(self, url):
        self._stream_cache.pop(url, None)
        self._stream_cache.pop(self._stream_key(url, True), None)

    @Slot(bool)
    def setVideoMode(self, value):
        """Activa o desactiva la imagen. En línea cambia el flujo y sigue desde el mismo segundo, en pausa o sonando."""
        value = bool(value)
        if value == self._video_mode:
            return
        if value and not self.videoAvailable:
            return
        current = dict(self._current or {})
        if value and current.get("path") and not self._player.hasVideo():
            # Downloaded song: keep it as the queue entry and stream its video from the same second.
            video_id = self._local_video_id(current)
            if not video_id:
                return
            was_playing = self.playing or bool(getattr(self, "_play_when_ready", True))
            position = int(self._player.position())
            self._video_local = current
            self._video_mode = True
            if getattr(self, '_video_output', None) is not None:
                self._player.setVideoOutput(self._video_output)
            online = {key: current[key] for key in ("title", "artist", "album", "thumbnail", "duration") if current.get(key)}
            online.update({"id": video_id, "url": self._watch_url(video_id), "kind": ""})
            self._pending_seek = position
            self._play_online(online, recovering=True, autoplay=False)
            self._play_when_ready = was_playing
            self.videoModeChanged.emit()
            return
        if not value and self._video_local is not None:
            local, self._video_local = self._video_local, None
            was_playing = self.playing or bool(getattr(self, "_play_when_ready", True))
            position = int(self._player.position())
            self._video_mode = False
            self._start_local_track(local)
            self._pending_seek = position
            self._play_when_ready = was_playing
            self.videoModeChanged.emit()
            return
        self._video_mode = value
        if value and getattr(self, '_video_output', None) is not None:
            self._player.setVideoOutput(self._video_output)
        if current.get("url") and not current.get("path"):
            was_playing = self.playing or bool(getattr(self, "_play_when_ready", True))
            self._pending_seek = max(int(self._player.position()), int(self._pending_seek))
            self._play_online(current, recovering=True, autoplay=False)
            self._play_when_ready = was_playing
        self.videoModeChanged.emit()

    @Slot(QObject)
    def attachVideoOutput(self, output):
        """Conecta la superficie de video de la interfaz al reproductor."""
        self._video_output = output
        self._player.setVideoOutput(output)

    @Property(QObject, constant=True)
    def alternatives(self):
        """«Ver alternativas»: otras versiones de una canción para escucharlas y reemplazar la actual."""
        return self._alternatives

    @Property(QObject, constant=True)
    def related(self):
        """«Canciones similares»: la radio de YouTube Music a partir de una canción."""
        return self._related

    @Property(QObject, constant=True)
    def lyrics(self):
        """Letra de la canción actual: sincronizada (LRC) o completa, con salto al tocar un verso."""
        return self._lyrics

    @Property(QObject, constant=True)
    def playlistImporter(self):
        """Importar una playlist completa desde un enlace de Spotify, YouTube, Deezer, Apple Music o SoundCloud."""
        return self._playlist_importer

    def _mark_home_ready(self, part):
        """El esqueleto se retira cuando las recomendaciones y la biblioteca ya resolvieron (con o sin resultados)."""
        if not self._home_loading:
            return
        self._home_ready.add(part)
        if {"forYou", "library"} <= self._home_ready:
            self._finish_home_loading()

    def _finish_home_loading(self):
        if self._home_loading:
            self._home_loading = False
            self.homeLoadingChanged.emit()

    def _related_songs(self, video_id):
        """Canciones parecidas de YouTube Music (solo audio oficial); si falla, la lista Mix de YouTube."""
        try:
            tracks = ytmusic.related(video_id, PER_SEED)
            if tracks:
                return tracks
        except Exception:
            pass
        return youtube_streams.related(video_id, self._extract_info, PER_SEED)

    def _resolve_artist(self, name):
        """Foto e id de YouTube Music de un artista; los aciertos se recuerdan para no repetir la consulta."""
        key = ytmusic.normalize(name)
        cached = self._artist_directory.get(key)
        if cached and cached.get("photo"):
            return dict(cached)
        try:
            found = ytmusic.find_artist(name)
        except Exception:
            found = None
        entry = {"name": found["name"] if found else name, "browseId": found["browse_id"] if found else "",
                 "photo": found["photo"] if found else ""}
        if found:
            self._artist_directory[key] = entry
        return entry

    @Property("QVariantMap", notify=artistPhotosChanged)
    def artistPhotos(self):
        directory = getattr(self, "_artist_directory", {})
        return {name: directory.get(ytmusic.normalize(name), {}).get("photo", "")
                for name in getattr(self, "_library_artists", [])}

    @Slot(str)
    def requestArtistPhoto(self, name):
        key = ytmusic.normalize(name)
        if not key:
            return
        if self._artist_directory.get(key, {}).get("photo"):
            self.artistPhotosChanged.emit()
            return
        if key in self._artist_avatar_pending or self._artist_avatar_retry.get(key, 0) > time.monotonic():
            return
        self._artist_avatar_pending.add(key)
        def work():
            with self._artist_avatar_slots:
                try:
                    entry = self._resolve_artist(name)
                except Exception:
                    entry = {"name": name, "photo": ""}
            try:
                self._artistAvatarReady.emit(name, entry)
            except RuntimeError:
                pass  # La ventana pudo cerrarse mientras terminaba la consulta.
        threading.Thread(target=work, daemon=True, name="artist-avatar").start()

    @Slot(str, object)
    def _apply_artist_avatar(self, name, entry):
        key = ytmusic.normalize(name)
        self._artist_avatar_pending.discard(key)
        if entry.get("photo"):
            self._artist_directory[key] = dict(entry)
            self._artist_avatar_retry.pop(key, None)
            self._settings.setValue("artistDirectory", json.dumps(self._artist_directory, ensure_ascii=False))
        else:
            self._artist_avatar_retry[key] = time.monotonic() + 60
        self.artistPhotosChanged.emit()

    def _restore_for_you_cache(self):
        """Pinta recomendaciones y mixes guardados desde el primer cuadro al abrir la app (sin parpadeo)."""
        cached = self._recommender.last_known()
        if not cached:
            return
        owned = self._playlist_video_ids()
        songs = []
        for item in cached.get("songs", []):
            item = dict(item)
            video_id = item.get("id", "")
            if video_id in owned:
                continue
            self._mark_local(item, video_id)
            item["favorite"] = bool(f"youtube:{video_id}" in self._favorites or item.get("url", "") in self._favorites)
            songs.append(item)
        artists = []
        for entry in cached.get("artists", []):
            if isinstance(entry, dict):
                artists.append(dict(entry))
            else:
                key = ytmusic.normalize(entry)
                known = self._artist_directory.get(key)
                artists.append(dict(known) if known else {"name": str(entry), "browseId": "", "photo": ""})
        self._for_you = {
            "songs": songs,
            "artists": artists,
            "mode": cached.get("mode", ""),
            "owner": self._weekly_mix_key(),
            "mixes": cached.get("mixes", []),
        }

    @Slot()
    @Slot(bool)
    def refreshForYou(self, fresh=True):
        """Recalcula "Para ti". Con fresh=False reutiliza caché vigente al arrancar; con True fuerza actualización."""
        self._for_you_generation += 1
        generation = self._for_you_generation
        self._for_you_loading = True
        self.forYouChanged.emit()
        known_ids = set(self._path_ids.values()) | self._playlist_video_ids()
        known_titles = [row.get("title", "") for row in self._library_all]
        queries = list(self._recent_queries)
        owner = self._weekly_mix_key()

        def worker():
            try:
                outcome = dict(self._recommender.compute(self._clicks_stats, known_ids, known_titles, queries, fresh=bool(fresh)))
                outcome["owner"] = owner
                names = list(outcome.get("artists", []))
                if len(names) > 1:
                    with ThreadPoolExecutor(max_workers=min(4, len(names))) as pool:
                        outcome["artists"] = list(pool.map(self._resolve_artist, names))
                else:
                    outcome["artists"] = [self._resolve_artist(name) for name in names]
            except Exception:
                outcome = {"songs": [], "artists": [], "mode": "offline"}
            try:
                self._forYouReady.emit(outcome, generation)
            except RuntimeError:
                pass  # La ventana pudo cerrarse mientras terminaba la consulta.

        threading.Thread(target=worker, daemon=True).start()

    def _playlist_video_ids(self) -> set:
        """Ids de YouTube de todas las canciones que ya están en alguna playlist."""
        ids = set()
        for entries in self._playlists.values():
            for entry in entries:
                if isinstance(entry, str) and entry.startswith("youtube:"):
                    ids.add(entry[len("youtube:"):])
        return ids

    @Slot(object, int)
    def _apply_for_you(self, outcome, generation):
        if generation != self._for_you_generation:
            return
        self._for_you_loading = False
        # Después de aplicar el resultado, para que el contenido real ya esté listo cuando el esqueleto se funda.
        QTimer.singleShot(0, lambda: self._mark_home_ready("forYou"))
        if outcome.get("mode") == "offline" and self._for_you["songs"]:
            self.forYouChanged.emit()
            return
        songs = []
        owned = self._playlist_video_ids()
        for item in outcome.get("songs", []):
            item = dict(item)
            video_id = item.get("id", "")
            if video_id in owned:
                continue  # ya está en una playlist: no se recomienda
            self._mark_local(item, video_id)
            item["favorite"] = bool(f"youtube:{video_id}" in self._favorites or item.get("url", "") in self._favorites)
            songs.append(item)
        self._for_you = {"songs": songs, "artists": list(outcome.get("artists", [])), "mode": outcome.get("mode", ""),
                         "owner": outcome.get("owner"), "mixes": outcome.get("mixes", [])}
        week = mix_week(time.time())
        if outcome.get("owner") == self._weekly_mix_key() and self._weekly_mix_snapshot().get("week") != week:
            history = {normalize_title(row.get("title", "")) for row in self.recentPlayed}
            pool = [row for row in self._weekly_mix_tracks(outcome.get("weekly_pool", []))
                    if normalize_title(row.get("title", "")) not in history]
            if pool:
                start = week * 13 % len(pool)
                tracks = (pool[start:] + pool[:start])[:WEEKLY_SIZE]
                self._settings.setValue(self._weekly_mix_key(), json.dumps({"week": week, "tracks": tracks}, ensure_ascii=False))
        self.discoveryChanged.emit()
        # Un resultado casi vacío suele ser una respuesta incompleta de la red (p. ej. justo tras iniciar sesión): se reintenta solo.
        if len(songs) < 6 and outcome.get("mode") != "offline" and self._for_you_retries < 2:
            self._for_you_retries += 1
            QTimer.singleShot(3500, self.refreshForYou)
        self._settings.setValue("artistDirectory", json.dumps(self._artist_directory, ensure_ascii=False, separators=(",", ":")))
        self.forYouChanged.emit()
        self._settings.setValue("forYouCache", json.dumps(self._recommender.snapshot(), ensure_ascii=False,
                                                         separators=(",", ":")))

    @Property("QVariantList", notify=playlistSuggestionsChanged)
    def playlistSuggestions(self): return self._playlist_sugg["songs"]

    @Property(str, notify=playlistSuggestionsChanged)
    def playlistSuggestionsPlaylist(self): return self._playlist_sugg["playlist"]

    @Property(bool, notify=playlistSuggestionsChanged)
    def playlistSuggestionsLoading(self): return self._playlist_sugg["loading"]

    @Property(bool, notify=playlistSuggestionsChanged)
    def playlistSuggestionsCollapsed(self): return self._playlist_sugg_collapsed

    @Slot(bool)
    def setPlaylistSuggestionsCollapsed(self, value):
        self._playlist_sugg_collapsed = bool(value)
        self._settings.setValue("playlistSuggestionsCollapsed", self._playlist_sugg_collapsed)
        self.playlistSuggestionsChanged.emit()

    @staticmethod
    def _run_in_thread(work):
        threading.Thread(target=work, daemon=True, name="playlist-suggestions").start()

    @Slot(str, bool)
    def loadPlaylistSuggestions(self, name, fresh):
        """Pide canciones parecidas a las de la playlist ``name``; ``fresh`` ignora la caché vigente."""
        name = name.strip()
        self._playlist_sugg_generation += 1
        generation = self._playlist_sugg_generation
        keys = list(self._playlists.get(name, [])) if name else []
        ids = [identity.bare_id(key) or self._path_ids.get(key, "") for key in keys]
        seeds = playlist_seeds(ids, lambda video_id: self._clicks_stats.count(song_key("", video_id)))
        known_titles = [row.get("title", "") for row in self._library_all if row.get("path") in keys]
        known_titles += [self._online_tracks.get(key, {}).get("title", "") for key in keys]
        known_ids = {video_id for video_id in ids if video_id}
        self._playlist_sugg = {"playlist": name, "songs": [], "loading": bool(seeds)}
        self.playlistSuggestionsChanged.emit()
        if not seeds:
            return

        def worker():
            try:
                outcome = self._recommender.for_playlist(seeds, known_ids, known_titles, fresh=fresh)
            except Exception:
                outcome = {"songs": [], "mode": "offline"}
            try:
                self._playlistSuggestionsReady.emit(outcome, generation, name)
            except RuntimeError:
                pass  # La ventana pudo cerrarse mientras terminaba la consulta.

        self._run_in_thread(worker)

    @Slot(object, int, str)
    def _apply_playlist_suggestions(self, outcome, generation, name):
        if generation != self._playlist_sugg_generation or name != self._playlist_sugg["playlist"]:
            return
        songs = []
        for item in outcome.get("songs", []):
            item = dict(item)
            video_id = item.get("id", "")
            self._mark_local(item, video_id)
            item["favorite"] = self._is_fav(item)
            item["web"] = True
            songs.append(item)
        self._playlist_sugg = {"playlist": name, "songs": songs, "loading": False}
        self.playlistSuggestionsChanged.emit()
        self._settings.setValue("playlistSuggestionsCache", json.dumps(
            self._recommender.snapshot_playlists(), ensure_ascii=False, separators=(",", ":")))

    @Slot("QVariantMap")
    def addSuggestionToPlaylist(self, track):
        """Agrega una sugerencia a la playlist abierta y la quita del carrusel."""
        name = self._library_playlist
        item = dict(track or {})
        if not name or not item.get("id"):
            return
        self.addTrackToPlaylist(name, item)
        self._playlist_sugg["songs"] = [song for song in self._playlist_sugg["songs"] if song.get("id") != item["id"]]
        self.playlistSuggestionsChanged.emit()

    def _migrate_legacy_clicks(self, rows):
        """Pasa los contadores antiguos (por ruta de archivo) a la clave común entre plataformas."""
        changed = False
        for row in rows:
            legacy = int(self._legacy_counts.get(row.get("path", ""), 0) or 0)
            if legacy:
                changed |= self._clicks_stats.import_legacy(song_key(row.get("title", "")), legacy, row.get("title", ""))
        if changed:
            self._save_clicks()

    def _playlist_entry_key(self, entry, by_path):
        row = by_path.get(entry)
        if row is not None:
            return song_key(row.get("title", ""), self._path_ids.get(entry, ""))
        if entry.startswith("youtube:"):
            return song_key("", entry.split("youtube:", 1)[1])
        meta = self._online_tracks.get(entry)
        return song_key(meta.get("title", ""), meta.get("id", "")) if meta else ""

    def _row_keys(self, row):
        """Claves de clics de una canción: por ID de YouTube y, para lo anterior, por título."""
        title_key = song_key(row.get("title", ""))
        vid = self._id_of(row)
        return {song_key(row.get("title", ""), vid), title_key} if vid else {title_key}

    def _clicks(self, keys):
        return sum(self._clicks_stats.count(key) for key in set(keys) if key)

    @Property("QVariantList", notify=libraryChanged)
    def library(self):
        return [dict(row, clicks=self._clicks(self._row_keys(row))) for row in self._library]

    @Property("QStringList", notify=libraryChanged)
    def libraryArtists(self): return self._library_artists

    @Property(str, notify=libraryChanged)
    def libraryArtist(self): return self._library_artist

    _library_sort, _library_sort_ascending = "default", True
    _SORT_MODES = ("default", "title", "artist", "recent", "plays", "duration")

    def _read_library_sort(self):
        mode, _, direction = str(self._settings.value("librarySort", "default:1", str) or "").partition(":")
        return (mode if mode in self._SORT_MODES else "default"), direction != "0"

    @Property(str, notify=libraryChanged)
    def librarySort(self): return self._library_sort

    @Property(bool, notify=libraryChanged)
    def librarySortAscending(self): return self._library_sort_ascending

    @Slot(str, bool)
    def setLibrarySort(self, mode, ascending):
        self._library_sort = mode if mode in self._SORT_MODES else "default"
        self._library_sort_ascending = bool(ascending)
        self._settings.setValue("librarySort", f"{self._library_sort}:{1 if ascending else 0}")
        self._apply_library_view()
        self._preference_changed("librarySort")

    def _sorted_rows(self, rows):
        """Ordena como Android: cada modo tiene un sentido natural y el segundo toque lo invierte."""
        mode = self._library_sort
        if mode == "default":
            ordered = list(rows)
        else:
            def sort_text(value):
                return "".join(char for char in unicodedata.normalize("NFD", value.strip().lower())
                               if not unicodedata.category(char).startswith("M"))
            def title(row): return sort_text(row.get("title") or "")
            shared_view = bool(self._library_playlist or getattr(self, "_user", {}).get("uid") and not self._library_folder)
            def tie(row): return self._canonical_key(row) if shared_view else ""
            def plays(row):
                vid = self._id_of(row)
                return self._clicks(["yt:" + vid] if vid else self._row_keys(row))
            if mode == "artist": key = lambda row: (sort_text(self._track_artist(row)), title(row), tie(row))
            elif mode == "duration": key = lambda row: (row.get("duration") or 0, title(row), tie(row))
            elif mode == "plays": key = lambda row: (-plays(row), title(row), tie(row))
            elif mode == "recent":
                position = {id(row): index for index, row in enumerate(rows)}
                if self._library_playlist:
                    dates = self._membership_dates(self._library_playlist)
                    key = lambda row: (-dates.get(self._canonical_key(row), position[id(row)] + 1), self._canonical_key(row))
                else:
                    shared = {}
                    for name in self._playlists:
                        for entry, stamp in self._membership_dates(name, include_file_links=False).items():
                            shared[entry] = min(shared.get(entry, stamp), stamp)
                    def key(row):
                        entry = self._canonical_key(row)
                        stamp = shared.get(entry, row.get("dateAdded", 0))
                        return (-stamp, entry) if stamp else (0, position[id(row)])
            else: key = lambda row: (title(row), tie(row))
            ordered = sorted(rows, key=key)
        return ordered if self._library_sort_ascending else ordered[::-1]

    @staticmethod
    def _track_artist(row):
        # Las playlists antiguas de escritorio guardaban «artista · álbum» como canal.
        return (row.get("artist") or (row.get("channel") or row.get("subtitle") or "").split(" · ", 1)[0]).strip()

    @Slot(str)
    def setLibraryArtist(self, value):
        self._library_artist = value.strip() if self._library_playlist else ""
        self._apply_library_view()

    @Property(int, notify=discoveryChanged)
    def totalClicks(self):
        return self._clicks_stats.total()

    @Property(int, notify=discoveryChanged)
    def playedSongs(self):
        return self._clicks_stats.played_songs()

    @Property("QVariantList", notify=foldersChanged)
    def folders(self):
        roots = self._library_roots()
        clicks = {}
        for row in self._library_all:
            name = self._folder_of(row.get("path", ""), roots)
            if name is not None:
                clicks.setdefault(name, set()).update(self._row_keys(row))
        return [dict(folder, clicks=self._clicks(clicks.get(folder.get("name"), ()))) for folder in self._folders]

    def _entry_thumbnail(self, entry, by_path, id_rows):
        """Portada de una entrada de playlist: archivo local, datos online guardados o miniatura de YouTube."""
        vid = identity.bare_id(entry) or self._path_ids.get(entry, "")
        row = by_path.get(entry) or id_rows.get(vid)
        if row and row.get("thumbnail"):
            return row["thumbnail"]
        meta = self._online_tracks.get(identity.entry_for(vid)) or self._online_tracks.get(entry) or {}
        if meta.get("thumbnail"):
            return meta["thumbnail"]
        return f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg" if vid else ""

    @Property("QVariantList", notify=playlistsChanged)
    def playlists(self):
        result = []
        by_path_clicks = {row.get("path"): row for row in self._library_all}
        id_rows = {vid: by_path_clicks[path] for path, vid in self._path_ids.items() if path in by_path_clicks}
        for name in self._ordered_playlist_names():
            keys = self._visible_playlist_keys(self._playlists[name], by_path_clicks, id_rows)
            thumb = ""
            for k in keys:
                thumb = self._entry_thumbnail(k, by_path_clicks, id_rows)
                if thumb: break
            result.append({
                "name": name,
                "count": len(keys),
                "subtitle": i18n.tr("{n} canciones" if len(keys) != 1 else "{n} canción", n=len(keys)),
                "description": self._playlist_descriptions.get(name, ""),
                "clicks": self._clicks(self._playlist_entry_key(k, by_path_clicks) for k in keys),
                "thumbnail": thumb,
                "isFavorites": name == "Favoritos",
                "pinned": name in getattr(self, "_pinned_playlists", set()),
                "autoDownload": name in self._auto_download_playlists or self.isAutoDownload(f"playlist:{name}")
            })
        return result

    def _ordered_playlist_names(self):
        names = list(dict.fromkeys(name for name in getattr(self, "_playlist_order", []) if name in self._playlists))
        names.extend(name for name in sorted(self._playlists, key=str.casefold) if name not in names)
        return names

    @Property("QVariantList", notify=playlistsChanged)
    def visiblePlaylists(self):
        return [row for row in self.playlists if not row["isFavorites"] or row["count"] > 0]

    @Property("QVariantList", notify=playlistsChanged)
    def pinnedPlaylists(self):
        return [row for row in self.visiblePlaylists if row["pinned"]]

    @Property("QVariantList", notify=sidebarPlaylistsChanged)
    def sidebarPlaylists(self):
        rows = list(self.visiblePlaylists)
        ms_by_name = {
            row.get("title", ""): int(row.get("ms", 0) or 0)
            for row in self._clicks_stats.listening_rows(playlists=True)
        }
        return sorted(
            rows,
            key=lambda r: (
                -(int(r.get("clicks", 0) or 0)),
                -ms_by_name.get(r.get("name", ""), 0),
                -(int(r.get("count", 0) or 0)),
            ),
        )

    @Property(int, notify=sidePlayerWidthChanged)
    def sidePlayerWidth(self):
        return self._side_player_width

    @Slot(int)
    def setSidePlayerWidth(self, width):
        try:
            val = int(width)
        except (TypeError, ValueError):
            val = 0
        next_val = 0 if val <= 0 else max(320, min(560, val))
        if next_val == self._side_player_width:
            return
        self._side_player_width = next_val
        self._settings.setValue("sidePlayerWidth", next_val)
        self.sidePlayerWidthChanged.emit()

    @Slot(str, bool)
    def setPlaylistPinned(self, name, pinned):
        if name not in self._playlists: return
        if pinned: self._pinned_playlists.add(name)
        else: self._pinned_playlists.discard(name)
        self._save_playlists()
        self.playlistsChanged.emit()
        self._schedule_cloud_save()

    @Slot(str, str)
    def movePlaylist(self, name, target):
        names = self._ordered_playlist_names()
        if name == target or name not in names or target not in names: return
        position = names.index(target)
        names.remove(name); names.insert(position, name)
        self._playlist_order = names
        self._save_playlists()
        self.playlistsChanged.emit()
        self._schedule_cloud_save()

    def _visible_playlist_keys(self, keys, by_path, id_rows):
        """Cuenta las mismas entradas que la vista puede resolver, sin borrar referencias guardadas."""
        visible, seen = [], set()
        for key in keys:
            vid = self._playlist_video_id(key)
            canonical = identity.entry_for(vid) or key
            if canonical in seen:
                continue
            if (key in by_path or vid in id_rows or vid
                    or self._online_tracks.get(key)):
                seen.add(canonical)
                visible.append(key)
        return visible

    def _playlist_video_id(self, key):
        return (identity.portable_id(key, self._online_tracks) or self._path_ids.get(key, "")
                or identity.id_from_path(key))

    def _membership_dates(self, name, include_file_links=True):
        dates = getattr(self, "_entry_added_at", {}).get(name, {})
        result = {}
        for index, entry in enumerate(self._playlists.get(name, []), 1):
            vid = self._playlist_video_id(entry) if include_file_links else identity.portable_id(entry, self._online_tracks)
            key = identity.entry_for(vid) or entry
            stamp = dates.get(entry) or index
            result[key] = min(result.get(key, stamp), stamp)
        return result

    @Property("QVariantList", notify=historyChanged)
    def history(self):
        return self._history

    @Property("QVariantList", notify=discoveryChanged)
    def recentQueries(self): return self._recent_queries

    @Property("QVariantList", notify=discoveryChanged)
    def recentPlayed(self):
        by_path = {row.get("path"): row for row in self._library_all}
        portable = list(getattr(self, "_activity", {}).get("played", {}).values())
        seen = {row.get("id") for row in portable}
        return (portable + [by_path[path] for path in self._recent_paths if path in by_path and self._id_of(by_path[path]) not in seen])[:10]

    @Property("QVariantList", notify=discoveryChanged)
    def topPlayed(self):
        def clicks(row): return self._clicks(self._row_keys(row))
        rows = [dict(row, clicks=clicks(row)) for row in self._library_all if clicks(row) > 0]
        return sorted(rows, key=lambda row: (-clicks(row), row.get("title", "").casefold()))[:5]

    @Property("QVariantList", notify=discoveryChanged)
    def topClicks(self):
        return [{"title": title, "clicks": clicks} for _key, title, clicks in self._clicks_stats.top(3)]

    @Property("QVariantMap", notify=discoveryChanged)
    def statistics(self):
        songs = self._clicks_stats.listening_rows()
        metadata = {}
        for row in list(self._online_tracks.values()) + self._library_all:
            for key in self._row_keys(row):
                metadata[key] = row
        for row in songs:
            meta = metadata.get(row["key"], {})
            for field in ("title", "artist", "thumbnail"):
                if meta.get(field): row[field] = meta[field]
            if not row.get("thumbnail") and row["key"].startswith("yt:"):
                row["thumbnail"] = "https://i.ytimg.com/vi/" + row["key"][3:] + "/mqdefault.jpg"
        playlists = self._clicks_stats.listening_rows(playlists=True)
        covers = {row["name"]: row["thumbnail"] for row in self.playlists}
        for row in playlists:
            if covers.get(row["title"]): row["thumbnail"] = covers[row["title"]]
        return {"songs": songs, "playlists": playlists, "ms": sum(row.get("ms", 0) for row in songs), "plays": self._clicks_stats.total()}

    def _sample_listening(self):
        import time
        now = time.monotonic()
        current = dict(self._current)
        playing = self._player.playbackState() == QMediaPlayer.PlayingState
        key = song_key(current.get("title", ""), current.get("id") or self._path_ids.get(current.get("path", ""), ""))
        position = self._player.position()
        previous = self._listening_sample
        playlist = getattr(self, "_playback_origin", ("", ""))[0]
        if previous and previous[0] == key:
            playlist = previous[5]
        elif playlist:
            by_path = {row.get("path"): row for row in self._library_all}
            members = {self._playlist_entry_key(entry, by_path) for entry in self._playlists.get(playlist, [])}
            if not self._row_keys(current).intersection(members): playlist = ""
        if previous and previous[0] == key and previous[3]:
            wall = (now - previous[1]) * 1000
            delta = position - previous[2]
            if delta > 0 and wall > 0 and abs(delta - wall) < 1200:
                self._listening_elapsed = getattr(self, "_listening_elapsed", 0) + min(delta, wall)
                qualified = not self._listening_started and self._listening_elapsed >= 30_000
                self._clicks_stats.record_listening(key, current.get("title", ""), current.get("artist", ""), current.get("thumbnail", ""), millis=min(delta, wall), start=qualified, playlist=playlist)
                if qualified:
                    self._listening_started = True
                    self._clicks_stats.record(key, current.get("title", ""))
                    vid = self._id_of(current)
                    if vid:
                        activity = getattr(self, "_activity", {})
                        played = dict(activity.get("played", {}))
                        played[vid] = {"at": int(time.time() * 1000), "id": vid,
                                       **{field: current.get(field, "") for field in ("title", "artist", "thumbnail", "duration")}}
                        self._apply_account_activity(dict(activity, played=played))
                    path = current.get("path", "")
                    if path:
                        self._recent_paths = [path] + [entry for entry in self._recent_paths if entry != path][:49]
                        self._settings.setValue("recentPlayed", self._recent_paths)
                    self.libraryChanged.emit()
                    self.foldersChanged.emit()
                    self.playlistsChanged.emit()
                if qualified or now - self._last_listening_save >= 5 or not playing:
                    self._settings.setValue("clickStats", json.dumps(self._clicks_stats.export(), ensure_ascii=False, separators=(",", ":")))
                    self._last_listening_save = now
                    self.discoveryChanged.emit()
                    self._schedule_cloud_save()
        self._listening_sample = (key, now, position, playing, current, playlist) if current else None

    @Property("QVariantList", notify=discoveryChanged)
    def topCollections(self):
        result = []
        grouped = {}
        roots = self._library_roots()
        for row in self._library_all:
            name = self._folder_of(row.get("path", ""), roots) if row.get("fromFolder") else None
            if name is None:
                continue
            grouped.setdefault(name, []).append(row)
        for name, rows in grouped.items():
            plays = self._clicks(key for row in rows for key in self._row_keys(row))
            if plays:
                result.append({"name": name, "plays": plays, "subtitle": i18n.tr("Carpeta · {n} reproducciones", n=plays),
                               "thumbnail": next((row.get("thumbnail", "") for row in rows if row.get("thumbnail")), "")})
        return sorted(result, key=lambda row: (-row["plays"], row["name"].casefold()))[:6]

    @Property(bool, notify=busyChanged)
    def busy(self):
        return self._busy

    @Property(str, notify=statusChanged)
    def status(self):
        return self._status

    @Property(bool, notify=darkModeChanged)
    def darkMode(self):
        return self._dark_mode

    @Property(bool, notify=sidebarChanged)
    def sidebarExpanded(self): return self._sidebar_expanded

    @Property(bool, notify=downloadStateChanged)
    def downloadRunning(self): return self._download_running

    @Property(float, notify=downloadStateChanged)
    def downloadProgress(self): return self._download_progress

    @Property(bool, notify=downloadStateChanged)
    def downloadIndeterminate(self): return self._download_indeterminate

    @Property(str, notify=downloadStateChanged)
    def downloadStatus(self): return self._download_status

    @Property(str, notify=downloadStateChanged)
    def downloadDetail(self): return self._download_detail

    @Property("QVariantList", notify=downloadFilesChanged)
    def downloadFiles(self): return self._download_files

    @Property(str, notify=downloadLogChanged)
    def downloadLog(self): return "\n".join(line["text"] for line in self._download_log_lines)

    @Property("QVariantList", notify=downloadLogChanged)
    def downloadLogLines(self): return self._download_log_lines

    @Property(str, notify=downloadStateChanged)
    def downloadBadge(self): return self._download_badge

    @Property(str, notify=downloadStateChanged)
    def downloadPercentText(self): return self._download_percent_text

    @Property(int, notify=downloadStateChanged)
    def downloadCompleted(self): return self._download_completed

    @Property(int, notify=downloadStateChanged)
    def downloadErrorCount(self): return self._download_error_count

    @Property(bool, notify=downloadStateChanged)
    def downloadFailed(self): return self._download_failed

    @Property("QVariantMap", notify=playerChanged)
    def currentTrack(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_track()
        # En plena mezcla, título y portada cambian a mitad; hasta entonces se muestra la canción que sale.
        return self._crossfade.held or self._current

    @Property("QVariantList", notify=playerChanged)
    def queue(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_queue()
        return self._online_queue if self._online_queue_active() else self._queue

    @Property(int, notify=playerChanged)
    def queueIndex(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_queue_index()
        return self._online_index if self._online_queue_active() else self._queue_index

    @Property("QVariantList", notify=playerChanged)
    def sideUpcoming(self):
        q = self.queue or []
        if not q:
            return []
        idx = self.queueIndex
        cur_idx = idx if 0 <= idx < len(q) else -1
        rep = self.repeatMode
        limit = 30
        entries = []
        if rep == 2:
            if cur_idx >= 0:
                entries.append({**q[cur_idx], "queueIndex": cur_idx, "repeating": True})
            for i in range(cur_idx + 1, len(q)):
                if len(entries) >= limit:
                    break
                entries.append({**q[i], "queueIndex": i, "repeating": False})
            return entries
        for i in range(cur_idx + 1, len(q)):
            if len(entries) >= limit:
                break
            entries.append({**q[i], "queueIndex": i, "repeating": False})
        if rep == 1 and len(entries) < limit:
            wrap_end = cur_idx if cur_idx >= 0 else 0
            for i in range(0, wrap_end):
                if len(entries) >= limit:
                    break
                entries.append({**q[i], "queueIndex": i, "repeating": False})
            if not entries and cur_idx >= 0:
                entries.append({**q[cur_idx], "queueIndex": cur_idx, "repeating": True})
        return entries

    @Property(int, notify=playerChanged)
    def repeatMode(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_repeat()
        return self._repeat_mode

    @Property(bool, notify=playerChanged)
    def shuffleOn(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_shuffle()
        return self._shuffle

    @Property(bool, notify=playerChanged)
    def playing(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_playing()
        return self._player.playbackState() == QMediaPlayer.PlayingState

    @Property(bool, notify=playerChanged)
    def playerLoading(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_loading()
        status = self._player.mediaStatus()
        return self._stream_resolving or status == QMediaPlayer.LoadingMedia or (
            self.playing and status in (QMediaPlayer.StalledMedia, QMediaPlayer.BufferingMedia))

    @Slot()
    def _follow_system_audio_output(self):
        # Qt captures the default device when QAudioOutput is constructed. Refresh it
        # on system changes without replacing the player, volume or playback position.
        available = {bytes(device.id()) for device in self._media_devices.audioOutputs()}
        if self._last_output_id is not None and self._last_output_id not in available:
            # Pause before switching to speakers, and cancel any pending autoplay/recovery.
            self.pausePlayer()
        device = self._media_devices.defaultAudioOutput()
        self._last_output_id = bytes(device.id()) if not device.isNull() else None
        if not device.isNull() and device != self._audio.device():
            self._audio.setDevice(device)

    @Property(int, notify=playerChanged)
    def playerPosition(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_position_ms()
        # En plena mezcla la barra y los tiempos siguen a la canción que sale hasta que termina.
        outgoing = self._crossfade.outgoing
        return outgoing.position() if outgoing is not None else self._player.position()

    @Property(int, notify=playerChanged)
    def playerDuration(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_duration_ms()
        outgoing = self._crossfade.outgoing
        return outgoing.duration() if outgoing is not None else self._player.duration()

    # ---- MusicBox Connect (control y cambio de dispositivo) ----

    def _on_connect_changed(self):
        self.connectChanged.emit()
        self.autoplayChanged.emit()
        self.playerChanged.emit()
        if getattr(self, "_lyrics", None):
            self._lyrics._sync_position()

    @Property("QVariantList", notify=connectChanged)
    def connectDevices(self):
        return self._connect.ui_devices() if getattr(self, "_connect", None) else []

    @Property(bool, notify=connectChanged)
    def connectRemoteActive(self):
        return bool(getattr(self, "_connect", None) and self._connect.is_controlling_remote())

    @Property(str, notify=connectChanged)
    def connectDeviceName(self):
        remote = self._connect.controlled_device() if getattr(self, "_connect", None) else None
        if remote:
            return str(remote.get("name") or "")
        return self._connect.device_name if getattr(self, "_connect", None) else ""

    @Property(str, notify=connectChanged)
    def connectDevicePlatform(self):
        remote = self._connect.controlled_device() if getattr(self, "_connect", None) else None
        return str(remote.get("platform") or connect_controller.PLATFORM_WINDOWS) if remote else connect_controller.PLATFORM_WINDOWS

    @Property(str, notify=connectChanged)
    def connectDeviceIcon(self):
        remote = self._connect.controlled_device() if getattr(self, "_connect", None) else None
        if remote:
            return connect_controller.platform_icon(remote.get("platform", ""))
        return "icons/devices.svg"

    @Property(int, notify=connectChanged)
    def connectOtherCount(self):
        return self._connect.other_online_count() if getattr(self, "_connect", None) else 0

    @Slot(str)
    def selectConnectDevice(self, device_id):
        if getattr(self, "_connect", None):
            self._connect.select_device(device_id, self.pausePlayer, self._start_transferred_playback)

    @Slot()
    def refreshConnect(self):
        if getattr(self, "_connect", None):
            self._connect.refresh_now()

    def _connect_track_dict(self, item):
        if not isinstance(item, dict) or not item:
            return item
        vid = self._local_video_id(item)
        if vid and not item.get("video_id"):
            enriched = dict(item)
            enriched["video_id"] = vid
            return enriched
        return item

    def _connect_local_state(self):
        track_payload = connect_controller.track_to_connect_payload(
            self._connect_track_dict(self._current), fallback_duration_ms=self._player.duration())
        active_queue = self._online_queue if self._online_queue_active() else self._queue
        active_idx = self._online_index if self._online_queue_active() else self._queue_index
        q_len = len(active_queue or [])
        cur_idx = active_idx if 0 <= active_idx < q_len else 0
        start = 0 if q_len <= connect_controller.MAX_SHARED_QUEUE else max(0, cur_idx - 10)
        portable_queue = []
        mapped_idx = 0
        if q_len > 0:
            indices = []
            used = set()
            for i in range(start, q_len):
                if len(indices) >= connect_controller.MAX_SHARED_QUEUE:
                    break
                indices.append(i)
                used.add(i)
            if int(self._repeat_mode) == 1 and len(indices) < connect_controller.MAX_SHARED_QUEUE:
                for i in range(0, q_len):
                    if len(indices) >= connect_controller.MAX_SHARED_QUEUE:
                        break
                    if i not in used:
                        indices.append(i)
                        used.add(i)
            for orig_i in indices:
                item = connect_controller.track_to_connect_payload(self._connect_track_dict(active_queue[orig_i]))
                if item:
                    if orig_i == cur_idx:
                        mapped_idx = len(portable_queue)
                    portable_queue.append(item)
        origin_playlist, origin_folder = getattr(self, "_playback_origin", ("", ""))
        if origin_playlist:
            s_type, s_name = "playlist", origin_playlist
        elif origin_folder:
            s_type, s_name = "folder", origin_folder
        elif getattr(self, "_queue_artist", ""):
            s_type, s_name = "artist", self._queue_artist
        elif self._online_queue_active():
            s_type, s_name = "search", ""
        else:
            s_type, s_name = "songs", ""
        return {
            "playing": self._player.playbackState() == QMediaPlayer.PlayingState,
            "loading": self._stream_resolving or self._player.mediaStatus() == QMediaPlayer.LoadingMedia,
            "positionMs": max(0, int(self._player.position())),
            "durationMs": max(0, int(self._player.duration())),
            "volume": float(self._audio.volume()),
            "muted": bool(self._audio.isMuted()),
            "shuffle": bool(self._shuffle),
            "repeat": int(self._repeat_mode),
            "autoplay": bool(self._settings.value("autoplay", True, bool)),
            "sourceType": s_type,
            "sourceName": s_name,
            "track": track_payload,
            "queue": portable_queue,
            "queueIndex": mapped_idx,
            "queueOffset": start,
            "queueTotal": q_len,
        }

    def _resolve_local_track_by_video_id(self, video_id):
        if not video_id:
            return None
        for row in (getattr(self, "_all_library", None) or self._library or []):
            if row.get("path") and (self._local_video_id(row) == video_id or connect_controller.extract_video_id(row) == video_id) and Path(row["path"]).is_file():
                return dict(row)
        return None

    def _start_transferred_playback(self, data):
        track_data = data.get("track")
        if not isinstance(track_data, dict):
            return
        converted = connect_controller.connect_payload_to_track(track_data)
        if not converted:
            return
        local_match = self._resolve_local_track_by_video_id(converted.get("video_id"))
        primary = local_match or converted
        raw_queue = data.get("queue") or [track_data]
        resolved_queue = []
        seen_vids = set()
        target_index = 0
        source_type = str(data.get("sourceType") or "").strip().lower()
        source_name = str(data.get("sourceName") or "").strip()
        for q_item in raw_queue:
            q_conv = connect_controller.connect_payload_to_track(q_item)
            if not q_conv:
                continue
            vid = q_conv.get("video_id") or ""
            q_local = self._resolve_local_track_by_video_id(vid)
            entry = q_local or q_conv
            if vid and vid == converted.get("video_id"):
                target_index = len(resolved_queue)
            if vid:
                seen_vids.add(vid)
            resolved_queue.append(entry)
        if source_type == "playlist" and source_name and source_name in getattr(self, "_playlists", {}):
            pl_tracks = self._resolved_playlist(source_name) if hasattr(self, "_resolved_playlist") else []
            if len(pl_tracks) > len(resolved_queue):
                first_vid = connect_controller.extract_video_id(resolved_queue[0]) if resolved_queue else ""
                second_vid = connect_controller.extract_video_id(resolved_queue[1]) if len(resolved_queue) > 1 else ""
                vids_pl = [self._local_video_id(r) or connect_controller.extract_video_id(r) for r in pl_tracks]
                p0 = vids_pl.index(first_vid) if first_vid and first_vid in vids_pl else -1
                p1 = vids_pl.index(second_vid) if second_vid and second_vid in vids_pl else -1
                ordered_pl = list(reversed(pl_tracks)) if (p0 >= 0 and p1 >= 0 and p1 < p0) else pl_tracks
                for row_pl in ordered_pl:
                    vid_pl = self._local_video_id(row_pl) or connect_controller.extract_video_id(row_pl)
                    if vid_pl and vid_pl in seen_vids:
                        continue
                    if vid_pl:
                        seen_vids.add(vid_pl)
                    resolved_queue.append(dict(row_pl))
        if not resolved_queue:
            resolved_queue = [primary]
            target_index = 0
        pos_ms = max(0, int(data.get("positionMs") or 0))
        want_playing = bool(data.get("playing", True))
        self._connect.claim_local_playback()
        self._playback_failures = set()
        self._reset_online_queue()
        if source_type == "playlist" and source_name:
            self._playback_origin = (source_name, "")
            self._queue_artist = ""
        elif source_type == "folder" and source_name:
            self._playback_origin = ("", source_name)
            self._queue_artist = ""
        elif source_type == "artist" and source_name:
            self._playback_origin = ("", "")
            self._queue_artist = source_name
        else:
            self._playback_origin = ("", "")
            self._queue_artist = ""
        if data.get("shuffle") is not None:
            want_shuf = bool(data.get("shuffle"))
            self._shuffle = want_shuf
            self._settings.setValue("shuffleOn", "true" if want_shuf else "false")
        if primary.get("path"):
            self._queue = resolved_queue
            self._queue_index = target_index
            if data.get("shuffle") is True and len(self._queue) > 1:
                self._shuffle_queue(current_index=target_index)
                primary = self._queue[self._queue_index]
            self._start_local_track(primary)
            if pos_ms > 0:
                self._pending_seek = pos_ms
                self._player.setPosition(pos_ms)
            if not want_playing:
                self._play_when_ready = False
                self._player.pause()
        else:
            self._online_queue = resolved_queue
            self._online_index = target_index
            if data.get("shuffle") is True and len(self._online_queue) > 1:
                self._online_original = list(self._online_queue)
                cur_item = self._online_queue[target_index]
                rest = self._online_queue[:target_index] + self._online_queue[target_index + 1:]
                random.shuffle(rest)
                self._online_queue = [cur_item] + rest
                self._online_index = 0
            self._play_online(primary)
            if pos_ms > 0:
                self._pending_seek = pos_ms
            if not want_playing:
                self._play_when_ready = False
                self._player.pause()
        self.playerChanged.emit()

    def _apply_local_shuffle(self, want_shuffle: bool):
        want = bool(want_shuffle)
        if want == self._shuffle:
            return
        self._shuffle = want
        self._settings.setValue("shuffleOn", "true" if self._shuffle else "false")
        if self._online_queue_active():
            current_id = self._current.get("id")
            if self._shuffle:
                self._online_original = list(self._online_queue)
                current = self._online_queue[self._online_index]
                rest = self._online_queue[:self._online_index] + self._online_queue[self._online_index + 1:]
                random.shuffle(rest)
                self._online_queue = [current] + rest
            else:
                by_id = {row.get("id"): row for row in self._online_queue}
                ordered = [by_id.pop(row.get("id")) for row in self._online_original if row.get("id") in by_id]
                self._online_queue = ordered + list(by_id.values())
                self._online_original = []
            self._online_index = next((i for i, row in enumerate(self._online_queue) if row.get("id") == current_id), 0)
        elif self._queue:
            self._shuffle_queue() if self._shuffle else self._restore_queue_order()
        self.playerChanged.emit()

    def _execute_connect_command(self, cmd):
        action = str(cmd.get("action") or "")
        if action == "play":
            self._connect.claim_local_playback()
            if self._current:
                self._play_when_ready = True
                if self._player.source().isEmpty():
                    self._retry_queued_track(dict(self._current))
                else:
                    self._player.play()
        elif action in ("pause", "stop_transfer"):
            self.pausePlayer()
        elif action == "toggle":
            if self._player.playbackState() == QMediaPlayer.PlayingState:
                self.pausePlayer()
            elif self._current:
                self._connect.claim_local_playback()
                self._play_when_ready = True
                self._player.play()
        elif action == "next":
            if hasattr(self, "_crossfade"): self._crossfade.cancel()
            if not self._advance_online(1) and self._queue:
                self._queue_index = (self._queue_index + 1) % len(self._queue)
                self._start_queue_track(self._queue[self._queue_index])
        elif action == "prev":
            if hasattr(self, "_crossfade"): self._crossfade.cancel()
            if not self._advance_online(-1) and self._queue:
                self._queue_index = (self._queue_index - 1) % len(self._queue)
                self._start_queue_track(self._queue[self._queue_index])
        elif action == "seek":
            self._player.setPosition(max(0, int(cmd.get("value") or cmd.get("positionMs") or 0)))
        elif action == "volume":
            val = max(0.0, min(1.0, float(cmd.get("value", 1.0))))
            self._audio.setVolume(val)
            if val > 0 and self._audio.isMuted():
                self._audio.setMuted(False)
            self._settings.setValue("volume", self._audio.volume())
            self._settings.setValue("muted", self._audio.isMuted())
            self.playerChanged.emit()
        elif action == "mute":
            self._audio.setMuted(bool(cmd.get("value")))
            self._settings.setValue("muted", self._audio.isMuted())
            self.playerChanged.emit()
        elif action == "shuffle":
            self._connect.claim_local_playback()
            val = cmd.get("value")
            if val is not None:
                self._apply_local_shuffle(bool(val))
            else:
                self._apply_local_shuffle(not self._shuffle)
        elif action == "repeat":
            self._repeat_mode = int(cmd.get("value") if cmd.get("value") is not None else (self._repeat_mode + 1) % 3) % 3
            self._settings.setValue("repeatMode", self._repeat_mode)
            self.playerChanged.emit()
        elif action == "play_queue_index":
            self._connect.claim_local_playback()
            target_idx = int(cmd.get("value") if cmd.get("value") is not None else cmd.get("queueIndex", -1))
            active_q = self._online_queue if self._online_queue_active() else self._queue
            track_hint = cmd.get("track") if isinstance(cmd.get("track"), dict) else None
            hint_vid = str(track_hint.get("videoId") or "") if track_hint else ""
            chosen = target_idx if 0 <= target_idx < len(active_q) else -1
            if chosen >= 0 and hint_vid:
                row_vid = self._local_video_id(active_q[chosen]) or connect_controller.extract_video_id(active_q[chosen])
                if row_vid and row_vid != hint_vid:
                    alt = next((i for i, r in enumerate(active_q)
                                if (self._local_video_id(r) or connect_controller.extract_video_id(r)) == hint_vid), -1)
                    if alt >= 0:
                        chosen = alt
            elif chosen < 0 and hint_vid:
                chosen = next((i for i, r in enumerate(active_q)
                               if (self._local_video_id(r) or connect_controller.extract_video_id(r)) == hint_vid), -1)
            if chosen >= 0:
                if self._online_queue_active():
                    self._online_index = chosen
                    self._play_online(self._online_queue[chosen])
                else:
                    self._queue_index = chosen
                    self._start_queue_track(self._queue[chosen])
            elif track_hint:
                self._start_transferred_playback({"track": track_hint, "queue": [track_hint], "queueIndex": 0, "playing": True})
        elif action in ("enqueue_next", "enqueue_end"):
            track_hint = cmd.get("track") if isinstance(cmd.get("track"), dict) else None
            conv = connect_controller.connect_payload_to_track(track_hint)
            if conv:
                entry = self._resolve_local_track_by_video_id(conv.get("video_id")) or conv
                after_current = (action == "enqueue_next")
                if self._online_queue_active():
                    pos = self._online_index + 1 if after_current else len(self._online_queue)
                    self._online_queue.insert(max(0, min(pos, len(self._online_queue))), entry)
                elif self._queue:
                    pos = self._queue_current_index() + 1 if after_current else len(self._queue)
                    self._queue.insert(max(0, min(pos, len(self._queue))), entry)
                    self._queue_index = self._queue_current_index()
                else:
                    if entry.get("path"):
                        self._queue = [entry]
                        self._queue_index = 0
                    else:
                        self._online_queue = [entry]
                        self._online_index = 0
                self.playerChanged.emit()
        elif action == "move_queue":
            src = int(cmd.get("fromIndex", -1))
            dst = int(cmd.get("toIndex", -1))
            from_vid = str(cmd.get("fromVideoId") or "")
            to_vid = str(cmd.get("toVideoId") or "")
            active_q = self._online_queue if self._online_queue_active() else self._queue
            if from_vid and (not (0 <= src < len(active_q)) or (self._local_video_id(active_q[src]) or connect_controller.extract_video_id(active_q[src])) != from_vid):
                f = next((i for i, r in enumerate(active_q) if (self._local_video_id(r) or connect_controller.extract_video_id(r)) == from_vid), -1)
                if f >= 0:
                    src = f
            if to_vid and not (0 <= dst < len(active_q)):
                t = next((i for i, r in enumerate(active_q) if (self._local_video_id(r) or connect_controller.extract_video_id(r)) == to_vid), -1)
                if t >= 0:
                    dst = t
            if self._online_queue_active():
                if 0 <= src < len(self._online_queue) and 0 <= dst < len(self._online_queue) and src != dst:
                    cur = self._online_queue[self._online_index]
                    self._online_queue.insert(dst, self._online_queue.pop(src))
                    self._online_index = self._online_queue.index(cur)
                    self.playerChanged.emit()
            elif 0 <= src < len(self._queue) and 0 <= dst < len(self._queue) and src != dst:
                self._queue.insert(dst, self._queue.pop(src))
                self._queue_index = self._queue_current_index()
                self.playerChanged.emit()
        elif action == "remove_queue":
            idx = int(cmd.get("value", -1))
            track_hint = cmd.get("track") if isinstance(cmd.get("track"), dict) else None
            hint_vid = str(track_hint.get("videoId") or "") if track_hint else ""
            active_q = self._online_queue if self._online_queue_active() else self._queue
            if hint_vid and (not (0 <= idx < len(active_q)) or (self._local_video_id(active_q[idx]) or connect_controller.extract_video_id(active_q[idx])) != hint_vid):
                f = next((i for i, r in enumerate(active_q) if (self._local_video_id(r) or connect_controller.extract_video_id(r)) == hint_vid), -1)
                if f >= 0:
                    idx = f
            if self._online_queue_active():
                if 0 <= idx < len(self._online_queue) and idx != self._online_index:
                    cur = self._online_queue[self._online_index]
                    del self._online_queue[idx]
                    self._online_index = self._online_queue.index(cur)
                    self.playerChanged.emit()
            elif 0 <= idx < len(self._queue) and idx != self._queue_index:
                del self._queue[idx]
                self._queue_index = self._queue_current_index()
                self.playerChanged.emit()
        elif action == "clear_queue":
            if self._online_queue_active():
                cur = self._online_queue[self._online_index]
                self._reset_online_queue()
                self._online_queue, self._online_index = [cur], 0
            elif 0 <= self._queue_index < len(self._queue):
                self._queue = [self._queue[self._queue_index]]
                self._queue_index = 0
            else:
                self._queue = []
                self._queue_index = -1
            self.playerChanged.emit()
        elif action == "autoplay":
            enabled = bool(cmd.get("value"))
            self._settings.setValue("autoplay", enabled)
            self._preference_changed("autoplay")
            self.autoplayChanged.emit()
            self.playerChanged.emit()
        elif action in ("play_track", "transfer_here"):
            self._start_transferred_playback(cmd)

    # ---- relieve de volumen y límites audibles (barra del crossfade) ----
    FILE_CHECK_SECONDS = 5

    def _is_file_cached(self, path) -> bool:
        """``Path.is_file`` con memoria corta: QML lee las ondas en cada avance y cada consulta al disco pasa por el
        antivirus; con decenas por segundo el hilo de la interfaz quedaba ocupado y la ventana dejaba de responder."""
        now = time.monotonic()
        hit = self._file_checks.get(path)
        if hit and now - hit[1] < self.FILE_CHECK_SECONDS:
            return hit[0]
        if len(self._file_checks) > 512:
            self._file_checks.clear()
        exists = Path(path).is_file()
        self._file_checks[path] = (exists, now)
        return exists

    def _wave_path(self, item) -> str:
        if not item:
            return ""
        path = item.get("path") or ""
        if path and self._is_file_cached(path):
            return path
        cached = self._prefetched.get(item.get("url", ""), "")
        return cached if cached and self._is_file_cached(cached) else ""

    def _wave_of(self, item):
        path = self._wave_path(item)
        return self._waves.get(path) if path else None

    def _request_wave(self, item):
        """Mide en segundo plano una canción cuyo audio ya está en disco; avisa a la interfaz al terminar."""
        path = self._wave_path(item)
        if not path or path in self._waves or path in self._waves_pending:
            return
        self._waves_pending.add(path)

        def worker():
            try:
                folder = Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "waveforms"
                envelope = waveform.load_or_analyse(path, folder, download_backend.find_ffmpeg())
            except Exception:
                envelope = None
            self._waveReady.emit(path, envelope or {})

        threading.Thread(target=worker, daemon=True).start()

    @Slot(str, object)
    def _apply_wave(self, path, envelope):
        self._waves_pending.discard(path)
        self._waves[path] = envelope or {}
        self.playerChanged.emit()

    def _warm_waves(self):
        """La canción actual y la siguiente: así el relieve y los límites audibles están listos antes de la mezcla."""
        if not self.crossfadeSeconds:
            return
        online = self._online_queue_active()
        queue, index = (self._online_queue, self._online_index) if online else (self._queue, self._queue_index)
        for target in (index, index + 1):
            if 0 <= target < len(queue):
                self._request_wave(queue[target])

    def _remote_local_match(self, remote_track):
        if not isinstance(remote_track, dict) or not remote_track:
            return None
        vid = connect_controller.extract_video_id(remote_track)
        return self._resolve_local_track_by_video_id(vid) if vid else None

    def crossfade_end_ms(self, item=None) -> int:
        """Instante (ms) en que la canción deja de sonar de verdad; la duración si no se sabe."""
        if item is None and getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            duration = self._connect.remote_duration_ms()
            if duration <= 0:
                return 0
            local_match = self._remote_local_match(self._connect.remote_track())
            envelope = self._wave_of(local_match) if local_match else None
            if envelope:
                env_dur = float(envelope.get("durationMs") or 0)
                audible_end = float(envelope.get("audibleEndMs") or 0)
                if audible_end > duration / 4 and (env_dur <= 0 or abs(env_dur - duration) <= max(5000.0, duration * 0.08)):
                    return int(min(duration, audible_end))
            return duration
        duration = self._player.duration()
        envelope = self._wave_of(item if item is not None else self._current)
        if envelope and duration > 0:
            env_dur = float(envelope.get("durationMs") or 0)
            audible_end = float(envelope.get("audibleEndMs") or 0)
            if audible_end > duration / 4 and (env_dur <= 0 or abs(env_dur - duration) <= max(5000.0, duration * 0.08)):
                return int(min(duration, audible_end))
        return duration

    @Property("QVariantMap", notify=playerChanged)
    def currentWave(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            local_match = self._remote_local_match(self._connect.remote_track())
            if local_match and self.crossfadeSeconds:
                self._request_wave(local_match)
            return (self._wave_of(local_match) if local_match else None) or {}
        self._warm_waves()
        return self._wave_of(self._crossfade.outgoing_track or self._current) or {}

    @Property("QVariantMap", notify=playerChanged)
    def nextWave(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            local_next = self._remote_local_match(self._connect.remote_next_track())
            if local_next and self.crossfadeSeconds:
                self._request_wave(local_next)
            return (self._wave_of(local_next) if local_next else None) or {}
        online = self._online_queue_active()
        queue, index = (self._online_queue, self._online_index) if online else (self._queue, self._queue_index)
        if self._crossfade.outgoing is not None:
            return self._wave_of(self._current) or {}
        target = index + 1
        if target >= len(queue) and self._repeat_mode == 1:
            target = 0
        return (self._wave_of(queue[target]) if 0 <= target < len(queue) else None) or {}

    @Property(bool, notify=playerChanged)
    def mixing(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return False
        return self._crossfade.outgoing is not None

    @Property(int, notify=playerChanged)
    def crossfadeZoneMs(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            seconds = self.crossfadeSeconds
            if not seconds or self._connect.remote_repeat() == 2 or not self._connect.remote_has_next():
                return 0
            return seconds * 1000 if self.crossfade_end_ms() >= seconds * 2000 else 0
        if self._crossfade.outgoing is not None:
            return self._crossfade.zone_ms
        seconds = self.crossfadeSeconds
        if not seconds or self.videoMode or self._repeat_mode == 2:
            return 0
        online = self._online_queue_active()
        queue, index = (self._online_queue, self._online_index) if online else (self._queue, self._queue_index)
        if len(queue) < 2 or (index + 1 >= len(queue) and self._repeat_mode != 1):
            return 0
        return seconds * 1000 if self.crossfade_end_ms() >= seconds * 2000 else 0

    @Property(int, notify=playerChanged)
    def crossfadeEndMs(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self.crossfade_end_ms()
        return self._crossfade.end_ms if self._crossfade.outgoing is not None else self.crossfade_end_ms()

    # ---- pantalla abierta: al reabrir la app queda donde se dejó (junto con la canción y su minuto) ----
    @Slot(int, str, str, str)
    def saveView(self, page, library_filter, playlist, folder):
        self._settings.setValue("sessionView", json.dumps({"page": page, "filter": library_filter, "playlist": playlist, "folder": folder},
                                                          ensure_ascii=False, separators=(",", ":")))

    @Property("QVariantMap", constant=True)
    def sessionView(self):
        try:
            data = json.loads(self._settings.value("sessionView", "{}", str) or "{}")
            return data if isinstance(data, dict) else {}
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}

    @Property(bool, notify=playerChanged)
    def zoomMp3(self): return str(self._settings.value("zoomMp3", "false")).lower() == "true"

    @Slot(bool)
    def setZoomMp3(self, value):
        """El zoom de la portada se recuerda: al volver a abrir el reproductor grande queda como se dejó."""
        self._settings.setValue("zoomMp3", bool(value))
        self._preference_changed("zoomMp3")

    @Property(bool, notify=playerChanged)
    def lyricsShown(self): return str(self._settings.value("lyricsShown", "true")).lower() != "false"

    @Slot(bool)
    def setLyricsShown(self, value):
        """Si el usuario muestra u oculta la letra, su preferencia se conserva entre canciones."""
        value = bool(value)
        self._settings.setValue("lyricsShown", value)
        self._preference_changed("lyricsShown")
        self.playerChanged.emit()

    @Property(bool, notify=playerChanged)
    def crossfadeBar(self): return str(self._settings.value("crossfadeBar", "true")).lower() != "false"

    @Slot(bool)
    def setCrossfadeBar(self, value):
        self._settings.setValue("crossfadeBar", bool(value))
        self._preference_changed("crossfadeBar")
        self.playerChanged.emit()

    @Property(float, notify=playerChanged)
    def volume(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_volume()
        fade = getattr(self, "_crossfade", None)
        return fade.volume if fade and fade.outgoing is not None else self._audio.volume()

    @Property(int, notify=playerChanged)
    def crossfadeSeconds(self):
        return max(0, min(12, int(self._settings.value("crossfadeSeconds", 0))))

    @Slot(int)
    def setCrossfadeSeconds(self, value):
        self._crossfade.cancel()
        if value > 0:
            self._settings.setValue("crossfadeLastSeconds", max(1, min(12, value)))
        self._settings.setValue("crossfadeSeconds", max(0, min(12, value)))
        self._preference_changed("crossfadeSeconds")
        self.playerChanged.emit()
        self._show_notice(i18n.tr("Crossfade activado · {n} s", n=value) if value else i18n.tr("Crossfade desactivado"), kind="info")

    @Slot(bool)
    def setCrossfadeEnabled(self, enabled):
        self.setCrossfadeSeconds(int(self._settings.value("crossfadeLastSeconds", 5)) if enabled else 0)

    @Property(bool, notify=playerChanged)
    def muted(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            return self._connect.remote_muted()
        return self._audio.isMuted()

    @Property(bool, notify=playerChanged)
    def currentFavorite(self):
        track = self.currentTrack
        if not track: return False
        return self._is_fav(track)

    # ---- Carpetas de música de este equipo (no se sincronizan: cada dispositivo tiene las suyas) ----
    def _library_roots(self):
        raw = self._settings.value("libraryFoldersJson", "", str)
        if raw:
            try:
                return [Path(item) for item in json.loads(raw) if isinstance(item, str) and item]
            except (ValueError, TypeError):
                pass
        return [ROOT / "Descargas"]

    def _save_library_roots(self, roots):
        unique = []
        for root in roots:
            if str(root) not in unique: unique.append(str(root))
        self._settings.setValue("libraryFoldersJson", json.dumps(unique))
        self._preference_changed("windowsFolders")
        self.libraryFoldersChanged.emit()
        self.refresh()

    def _folder_of(self, file_path, roots=None):
        """Nombre de la colección de un archivo: la subcarpeta de primer nivel, o la carpeta raíz."""
        parent = Path(file_path).parent
        for root in (roots if roots is not None else self._library_roots()):
            try:
                relative = parent.relative_to(root)
            except ValueError:
                continue
            return root.name or str(root) if str(relative) == "." else relative.parts[0]
        return None

    def _download_dir(self):
        for root in self._library_roots():
            if root.is_dir(): return root
        return ROOT / "Descargas"

    @Property("QVariantList", notify=libraryFoldersChanged)
    def libraryFolders(self):
        return [{"path": str(root), "name": root.name or str(root), "exists": root.is_dir()}
                for root in self._library_roots()]

    @Slot()
    def addLibraryFolder(self):
        start = str(self._download_dir())
        selected = QFileDialog.getExistingDirectory(None, i18n.tr("Agregar carpeta"), start)
        if selected:
            self._save_library_roots(self._library_roots() + [Path(selected)])

    @Slot(str)
    def removeLibraryFolder(self, path):
        self._save_library_roots([root for root in self._library_roots() if str(root) != path])

    @Slot()
    def resetLibraryFolders(self):
        self._settings.remove("libraryFoldersJson")
        self._preference_changed("windowsFolders")
        self.libraryFoldersChanged.emit()
        self.refresh()

    @Property(str, notify=libraryFoldersChanged)
    def defaultDownloadFolder(self): return str(self._download_dir())

    @Property("QVariantList", notify=downloadingIdsChanged)
    def downloadingIds(self): return list(self._downloading_ids)

    @Property("QVariantMap", notify=downloadItemProgressChanged)
    def downloadItemProgress(self):
        """Avance real de cada canción en descarga; las que esperan turno valen 0."""
        return dict(self._download_item_progress)

    @Property(str, notify=downloadStateChanged)
    def activeDownloadId(self):
        return self._active_download_id

    @Slot(str, result='QVariantMap')
    def autoDownloadStatus(self, section):
        name = 'Favoritos' if section == 'favorites' else section.removeprefix('playlist:')
        ids = self._auto_batches.get(name, set())
        if not ids:
            return {}
        pending = ids & self._downloading_ids
        ready = ids & self._auto_ready
        progress = (len(ready) + sum(self._download_item_progress.get(vid, 0) for vid in pending)) / len(ids)
        phase = 'running' if pending else ('complete' if len(ready) == len(ids) else 'failed')
        return dict(phase=phase, progress=progress, done=len(ready), total=len(ids))

    @Slot()
    def _prune_item_progress(self):
        stale = [vid for vid in self._download_item_progress if vid not in self._downloading_ids]
        for vid in stale:
            del self._download_item_progress[vid]
        self.downloadItemProgressChanged.emit()

    def _track_item_progress(self, event):
        vid = event.get("id") or ""
        if vid not in self._downloading_ids:
            return
        total, downloaded = event.get("total"), event.get("downloaded", 0)
        if event.get("status") == "finished":
            value = 1.0  # Descargada: falta la conversión a MP3.
        elif total:
            value = min(1.0, max(0.0, downloaded / total))
        else:
            if vid in self._download_item_progress:
                del self._download_item_progress[vid]
                self.downloadItemProgressChanged.emit()
            return
        if value != self._download_item_progress.get(vid):
            self._download_item_progress[vid] = value
            self.downloadItemProgressChanged.emit()

    @Slot(str, result=bool)
    def isAutoDownload(self, section):
        if section == "favorites":
            return "Favoritos" in self._auto_download_playlists
        if section.startswith("playlist:"):
            name = section.split("playlist:", 1)[1]
            return name in self._auto_download_playlists
        return False

    @Slot(str, bool)
    def setAutoDownload(self, section, enabled):
        name = "Favoritos" if section == "favorites" else (section.split("playlist:", 1)[1] if section.startswith("playlist:") else "")
        if name:
            if enabled:
                self._auto_download_playlists.add(name)
                self._auto_attempted.difference_update(self._auto_batches.get(name, set()))
                self._auto_batches.pop(name, None)
            else:
                self._auto_download_playlists.discard(name)
            self._save_playlists()
            self.playlistsChanged.emit()
        self.autoDownloadChanged.emit()
        self._schedule_cloud_save()
        if enabled:
            self._reconcile_auto_downloads()

    def _save_playlists(self):
        ordered = [key for key in self._playlists.get("Favoritos", []) if key in self._favorites]
        self._playlists["Favoritos"] = ordered + [key for key in sorted(self._favorites) if key not in ordered]
        previous = self._settings.value("playlistsData", "{}", str)
        try:
            before = json.loads(previous or "{}")
            if before and before != self._playlists:
                backups = json.loads(self._settings.value("playlistBackups", "[]", str) or "[]")
                backups.append({"at": int(time.time() * 1000), "playlists": before,
                                "onlineTracks": json.loads(self._settings.value("onlineTracksData", "{}", str) or "{}")})
                self._settings.setValue("playlistBackups", json.dumps(backups[-10:]))
        except (TypeError, ValueError, AttributeError):
            pass
        try:
            previous_lists = json.loads(previous or "{}")
        except (TypeError, ValueError):
            previous_lists = {}
        self._entry_added_at = playlist_sync.entry_dates(self._playlists, getattr(self, "_entry_added_at", {}), previous_lists, int(time.time() * 1000))
        self._settings.setValue("entryAddedAt", json.dumps(self._entry_added_at))
        self._settings.setValue("playlistsData", json.dumps(self._playlists))
        self._settings.setValue("onlineTracksData", json.dumps(self._online_tracks))
        self._settings.setValue("autoDownloadPlaylists", list(self._auto_download_playlists))
        self._settings.setValue("playlistDescriptions", json.dumps(self._playlist_descriptions))
        self._settings.setValue("playlistOrder", self._ordered_playlist_names())
        self._settings.setValue("pinnedPlaylists", sorted(getattr(self, "_pinned_playlists", set()) & self._playlists.keys()))

    def _id_of(self, item):
        return item.get("id") or self._path_ids.get(item.get("path", ""), "")

    def _track_keys(self, item):
        vid = self._id_of(item)
        return {key for key in (item.get("path", ""), identity.entry_for(vid), item.get("url", "")) if key}

    def _is_fav(self, item):
        return bool(self._track_keys(item) & self._favorites)

    def _canonical_key(self, item):
        vid = self._id_of(item)
        return identity.entry_for(vid) or item.get("path", "") or item.get("url", "")

    def _remember_online(self, item):
        """Guarda los datos de una canción de YouTube para que cualquier dispositivo pueda mostrarla."""
        vid = self._id_of(item)
        if not vid or identity.entry_for(vid) in self._online_tracks:
            return
        self._online_tracks.update(identity.normalize_online_tracks({vid: {
            "title": item.get("title", ""), "channel": item.get("artist") or item.get("channel") or item.get("subtitle") or "YouTube",
            "duration": item.get("duration", 0), "thumbnail": item.get("thumbnail", ""), "url": item.get("url", "")}}))

    def _unify_playlists(self):
        """Une cada canción con su ID de YouTube: sin repetidos aunque exista el archivo y la entrada online."""
        rows = self._library_all
        self._path_ids = identity.match_local_ids(rows, self._online_tracks, known=self._linked_ids)
        rows_by_path = {row.get("path", ""): row for row in rows if row.get("path")}
        for entries in self._playlists.values():
            for entry in entries:
                vid = self._path_ids.get(entry) or identity.id_from_path(entry)
                if vid and identity.entry_for(vid) not in self._online_tracks:
                    row = rows_by_path.get(entry)
                    if row:
                        self._remember_online(dict(row, id=vid))
        unified, changed = identity.canonicalize(self._playlists, self._path_ids, self._online_tracks)
        if changed:
            self._entry_added_at = {
                name: {**getattr(self, "_entry_added_at", {}).get(name, {}), **self._membership_dates(name)}
                for name in unified
            }
            self._playlists = unified
            self._favorites = set(unified.get("Favoritos", []))
            self._save_playlists()
            self._settings.setValue("favorites", list(self._favorites))
            self._schedule_cloud_save()
        self._library_all = [dict(row, favorite=self._is_fav(row)) for row in rows]

    def _local_row_for(self, video_id):
        """Archivo local de la biblioteca que corresponde a una canción de YouTube, o None."""
        if not video_id:
            return None
        linked_ids = getattr(self, "_linked_ids", {})
        path_ids = getattr(self, "_path_ids", {})
        for row in getattr(self, "_library_all", ()):
            path = row.get("path", "")
            linked = linked_ids.get(path) or path_ids.get(path) or identity.id_from_path(path)
            if linked == video_id and path and Path(path).is_file():
                return row
        for path, linked in linked_ids.items():
            if linked == video_id and Path(path).is_file():
                return {"path": path, "fromFolder": True}
        return None

    def _mark_local(self, item, video_id):
        """Marca de origen de una canción online: descargada por MusicBox o enlazada desde una carpeta."""
        row = self._local_row_for(video_id)
        item["downloaded"] = row is not None
        item["fromFolder"] = bool(row and row.get("fromFolder"))

    def _missing_tracks(self, playlist_names):
        """Canciones de YouTube de las playlists dadas que aún no están descargadas ni en descarga."""
        missing, seen = [], set()
        for name in playlist_names:
            for entry in self._playlists.get(name, []):
                vid = self._playlist_video_id(entry)
                meta = self._online_tracks.get(identity.entry_for(vid))
                if not vid or not meta or vid in seen:
                    continue
                seen.add(vid)
                if vid in self._downloading_ids or self._local_row_for(vid):
                    continue
                missing.append(meta)
        return missing

    def _reconcile_auto_downloads(self):
        """La descarga automática vigila las playlists: lo que falte se descarga aunque se haya agregado desde otro dispositivo."""
        if not self._library_scanned or not self._auto_download_playlists:
            return
        tracks = [meta for meta in self._missing_tracks(sorted(self._auto_download_playlists))
                  if meta["id"] not in self._auto_attempted]
        if not tracks:
            return
        ids = {track["id"] for track in tracks}
        self._auto_attempted.update(ids)
        self._auto_ready.difference_update(ids)
        for name in self._auto_download_playlists:
            matches = ids & {self._playlist_video_id(entry) for entry in self._playlists.get(name, [])}
            if matches:
                previous = self._auto_batches.get(name, set())
                self._auto_batches[name] = (previous if previous & self._downloading_ids else set()) | matches
        self._queue_online_downloads(tracks)

    def _merge_favorites_sources(self):
        """Migra datos antiguos y mantiene Favoritos como una única colección."""
        merged = list(self._playlists.get("Favoritos", []))
        merged.extend(key for key in self._favorites if key not in merged)
        self._playlists["Favoritos"] = merged
        self._favorites = set(merged)

    @Slot(str)
    def createPlaylist(self, name):
        name = name.strip()
        if not name or name == "Favoritos": return
        if name not in self._playlists:
            self._playlist_order = self._ordered_playlist_names() + [name]
            self._playlists[name] = []
            self._save_playlists()
            self.playlistsChanged.emit()
            self._schedule_cloud_save()

    @Slot(str)
    def exportPlaylist(self, name):
        rows = []
        for track in self._resolved_playlist(name):
            title = (track.get("title") or "").strip()
            if not title or title == i18n.tr("Canción online"):
                continue
            artist = self._track_artist(track)
            if artist in {"YouTube", "Artista desconocido", "Unknown artist"}:
                artist = ""
            album = (track.get("album") or "").strip()
            if album in {"YouTube", "Álbum desconocido", "Unknown album"}:
                album = ""
            rows.append((title, artist, album))
        if not rows:
            self._show_notice(i18n.tr("La playlist no tiene canciones para compartir."), kind="info")
            return

        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)[:48].strip(" .")
        dialog = QFileDialog(None, i18n.tr("Compartir playlist (CSV)"))
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter(i18n.tr("Archivos CSV") + " (*.csv)")
        dialog.setDefaultSuffix("csv")
        downloads = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        if downloads:
            dialog.setDirectory(downloads)
        dialog.selectFile(f"MusicBox - {stem}.csv")
        if not dialog.exec():
            return

        content = io.StringIO(newline="")
        writer = csv.writer(content)
        writer.writerow(("title", "artist", "album"))
        writer.writerows(rows)
        payload = content.getvalue().encode("utf-8")
        output = QSaveFile(dialog.selectedFiles()[0])
        if not output.open(QIODevice.OpenModeFlag.WriteOnly) or output.write(payload) != len(payload) or not output.commit():
            self._show_notice(i18n.tr("No se pudo guardar la playlist."))
            return
        self._show_notice(i18n.tr("CSV guardado. Impórtalo con Soundiiz o TuneMyMusic."), kind="info")

    @Slot(str)
    def deletePlaylist(self, name):
        name = name.strip()
        if not name or name == "Favoritos": return
        if name in self._playlists:
            del self._playlists[name]
            self._auto_download_playlists.discard(name)
            self._playlist_descriptions.pop(name, None)
            self._playlist_order = [value for value in getattr(self, "_playlist_order", []) if value != name]
            getattr(self, "_pinned_playlists", set()).discard(name)
            self._settings.remove(f"autoDownload/playlist:{name}")
            self._save_playlists()
            self.playlistsChanged.emit()
            if self._library_playlist == name:
                self._library_playlist = ""
                self._apply_library_view()
            self._schedule_cloud_save()

    @Slot(str, str, str, result=bool)
    def updatePlaylistDetails(self, old_name, new_name, description):
        old_name, new_name = old_name.strip(), new_name.strip()
        if old_name not in self._playlists: return False
        if old_name == "Favoritos": new_name = old_name
        if not new_name or (new_name == "Favoritos" and old_name != "Favoritos"): return False
        if new_name != old_name and new_name in self._playlists: return False
        if new_name != old_name:
            self._playlist_order = [new_name if name == old_name else name for name in self._ordered_playlist_names()]
            if old_name in getattr(self, "_pinned_playlists", set()):
                self._pinned_playlists.remove(old_name); self._pinned_playlists.add(new_name)
            self._playlists[new_name] = self._playlists.pop(old_name)
            dates = getattr(self, "_entry_added_at", {})
            if old_name in dates: dates[new_name] = dates.pop(old_name)
            if old_name in self._auto_download_playlists:
                self._auto_download_playlists.remove(old_name); self._auto_download_playlists.add(new_name)
            previous_description = self._playlist_descriptions.pop(old_name, "")
            if previous_description:
                self._playlist_descriptions[new_name] = previous_description
            if self._library_playlist == old_name: self._library_playlist = new_name
        description = description.strip()
        if description: self._playlist_descriptions[new_name] = description
        else: self._playlist_descriptions.pop(new_name, None)
        self._save_playlists(); self.playlistsChanged.emit(); self._apply_library_view(); self._schedule_cloud_save()
        return True

    @Slot(str, "QVariantMap")
    def addTrackToPlaylist(self, playlist_name, track):
        playlist_name = playlist_name.strip()
        if not playlist_name: return
        item = dict(track or {})
        vid = self._id_of(item)
        path = item.get("path", "")
        key = self._canonical_key(item)
        if not key: return
        self._playlists.setdefault(playlist_name, [])
        added = key not in self._playlists[playlist_name]
        if added:
            self._playlists[playlist_name].append(key)
            if playlist_name == "Favoritos":
                self._favorites.add(key)
        if vid:
            self._remember_online(item)
        self._save_playlists()
        if playlist_name == "Favoritos":
            self._settings.setValue("favorites", list(self._favorites))
            self._settings.setValue("onlineFavoritesMeta", json.dumps(self._online_favorites_meta))
        self.playlistsChanged.emit()
        if added and playlist_name in self._auto_download_playlists:
            self._reconcile_auto_downloads()
        if self._library_playlist == playlist_name:
            self._apply_library_view()
        self._schedule_cloud_save()
        self._show_notice(i18n.tr("Agregada a «{name}»" if added else "Ya estaba en «{name}»", name=playlist_name), kind="info")

    @Slot("QVariantMap", result=str)
    def trackVideoId(self, track):
        return str(self._id_of(dict(track or {})) or "")

    @Slot(str, str, "QVariantMap", result=bool)
    def moveTrackToPlaylist(self, source, destination, track):
        if source == destination or source not in self._playlists or destination not in self._playlists:
            return False
        item = dict(track or {})
        entry = item.get("playlistKey") or self._canonical_key(item)
        if not entry:
            return False
        video_id = self._playlist_video_id(entry) or self._id_of(item)
        key = identity.entry_for(video_id) or entry
        def matches(candidate):
            return candidate == entry or (identity.entry_for(self._playlist_video_id(candidate)) or candidate) == key

        remaining = [candidate for candidate in self._playlists[source] if not matches(candidate)]
        if remaining == self._playlists[source]:
            return False
        previous = (self._playlists, self._favorites, self._online_tracks,
                    dict(self._online_favorites_meta), self._entry_added_at)
        backups = self._settings.value("playlistBackups")
        target = self._playlists[destination]
        added = not any(matches(candidate) for candidate in target)
        self._playlists = {
            **self._playlists, source: remaining, destination: [*target, key] if added else target,
        }
        self._favorites = set(self._playlists.get("Favoritos", []))
        self._online_tracks = dict(self._online_tracks)
        if video_id:
            self._remember_online(dict(item, id=video_id))
        favorites_changed = "Favoritos" in (source, destination)
        if source == "Favoritos":
            for candidate in previous[0][source]:
                if matches(candidate):
                    self._online_favorites_meta.pop(candidate, None)
        self._save_playlists()
        if favorites_changed:
            self._settings.setValue("favorites", list(self._favorites))
            self._settings.setValue("onlineFavoritesMeta", json.dumps(self._online_favorites_meta))
        self._settings.sync()
        if self._settings.status() != QSettings.Status.NoError:
            (self._playlists, self._favorites, self._online_tracks,
             self._online_favorites_meta, self._entry_added_at) = previous
            self._save_playlists()
            if backups is None:
                self._settings.remove("playlistBackups")
            else:
                self._settings.setValue("playlistBackups", backups)
            if favorites_changed:
                self._settings.setValue("favorites", list(self._favorites))
                self._settings.setValue("onlineFavoritesMeta", json.dumps(self._online_favorites_meta))
            self._settings.sync()
            return False

        self.playlistsChanged.emit()
        if favorites_changed or self._library_playlist in (source, destination):
            self._apply_library_view()
        if favorites_changed:
            self.playerChanged.emit()
        self._schedule_cloud_save()
        if added and destination in self._auto_download_playlists:
            self._reconcile_auto_downloads()
        self._show_notice(i18n.tr("Movida a «{name}»", name=destination), kind="info")
        return True

    @Slot("QVariantMap", result="QVariantList")
    def trackInfo(self, track):
        item = dict(track or {})
        rows = []
        def add(label, value):
            if value not in (None, "", []):
                rows.append({"label": i18n.tr(label), "value": str(value)})
        add("Título", item.get("title"))
        add("Artista", item.get("artist") or item.get("subtitle"))
        add("Álbum", item.get("album"))
        duration = item.get("duration")
        if isinstance(duration, (int, float)) and duration > 0:
            duration = f"{int(duration) // 60}:{int(duration) % 60:02d}"
        add("Duración", duration)
        path = item.get("path", "")
        add("Archivo", path)
        if path:
            try:
                add("Tamaño", f"{Path(path).stat().st_size / (1024 * 1024):.2f} MB")
            except OSError:
                pass
        vid = self._id_of(item)
        add("Enlace", f"https://www.youtube.com/watch?v={vid}" if vid else item.get("url"))
        keys = {key for key in (item.get("playlistKey"), path, self._canonical_key(item)) if key}
        add("Playlists", ", ".join(name for name, entries in self._playlists.items() if keys.intersection(entries)))
        return rows

    def _queues(self):
        return [queue for queue in (self._online_queue, self._queue) if queue]

    @Slot("QVariantMap", result=bool)
    def isTrackReplaceable(self, track):
        """¿La canción está en alguna playlist o en la cola? Si no, no hay nada que reemplazar."""
        keys = self._track_keys(dict(track or {}))
        if not keys:
            return False
        if any(entry in keys for entries in self._playlists.values() for entry in entries):
            return True
        return any(self._track_keys(entry) & keys for queue in self._queues() for entry in queue)

    @Slot("QVariantMap", "QVariantMap", result=int)
    def replaceTrack(self, old, new):
        """Cambia una canción por otra versión en todas las playlists (misma posición) y en la cola.

        No borra ningún archivo. Devuelve cuántos lugares cambió.
        """
        old, new = dict(old or {}), dict(new or {})
        new_key = self._canonical_key(new)
        if not new_key or not new.get("id"):
            return 0
        old_keys = self._track_keys(old) - {new_key}
        if not old_keys:
            return 0
        changed = 0
        for entries in self._playlists.values():
            present = new_key in entries
            index = 0
            while index < len(entries):
                if entries[index] in old_keys:
                    changed += 1
                    if present:  # la playlist ya tenía la versión nueva: solo se quita la anterior
                        entries.pop(index)
                        continue
                    entries[index] = new_key
                    present = True
                index += 1
        self._remember_online(new)
        if changed:
            self._favorites = set(self._playlists.get("Favoritos", []))
            self._settings.setValue("favorites", list(self._favorites))
            self._save_playlists()
            self.playlistsChanged.emit()
            self._apply_library_view()
            self._schedule_cloud_save()
        active = self._online_queue if self._online_queue_active() else self._queue
        current_index = self._online_index if active is self._online_queue else self._queue_index
        restart = None
        for queue in (self._online_queue, self._queue, self._online_original):
            for position, entry in enumerate(queue):
                if self._track_keys(entry) & old_keys:
                    queue[position] = dict(new)
                    changed += 1
                    if queue is active and position == current_index:
                        restart = queue[position]
        if restart is not None:
            self._play_online(restart)  # lo que sonaba pasa a la versión elegida, sin perder la cola
        elif changed:
            self.playerChanged.emit()
        if changed:
            self._show_notice(i18n.tr("Reemplazada por «{title}»", title=new.get("title", "")), kind="info")
        return changed

    @Slot(str, "QVariantList", result=int)
    def addTracksToPlaylist(self, playlist_name, tracks):
        """Agrega varias canciones de YouTube de una vez: se guarda y se avisa una sola vez. Devuelve cuántas eran nuevas."""
        playlist_name = (playlist_name or "").strip()
        if not playlist_name:
            return 0
        entries = self._playlists.setdefault(playlist_name, [])
        added = 0
        for track in tracks or []:
            item = dict(track or {})
            key = self._canonical_key(item)
            if not key or key in entries:
                continue
            entries.append(key)
            added += 1
            if playlist_name == "Favoritos":
                self._favorites.add(key)
            if self._id_of(item):
                self._remember_online(item)
        if not added:
            return 0
        self._save_playlists()
        if playlist_name == "Favoritos":
            self._settings.setValue("favorites", list(self._favorites))
            self._settings.setValue("onlineFavoritesMeta", json.dumps(self._online_favorites_meta))
        self.playlistsChanged.emit()
        if playlist_name in self._auto_download_playlists:
            self._reconcile_auto_downloads()
        if self._library_playlist == playlist_name:
            self._apply_library_view()
        self._schedule_cloud_save()
        return added

    @Slot(str, "QVariantList", bool, str, result=int)
    def linkLocalSongs(self, playlist_name, items, add_folder, folder):
        """Une archivos locales con su canción de YouTube y los agrega a una playlist. Devuelve cuántos agregó."""
        name = playlist_name.strip()
        if not name or not items:
            return 0
        playlist = self._playlists.setdefault(name, [])
        added = 0
        for item in items:
            video_id = identity.bare_id(item.get("id")) or str(item.get("id", ""))
            path = str(item.get("path", ""))
            if not video_id or not path:
                continue
            self._linked_ids[path] = video_id
            self._remember_online(dict(item, id=video_id))
            key = identity.entry_for(video_id)
            if key not in playlist:
                playlist.append(key)
                added += 1
            if name == "Favoritos":
                self._favorites.add(key)
        self._settings.setValue("linkedLocalIds", json.dumps(self._linked_ids))
        if name == "Favoritos":
            self._settings.setValue("favorites", list(self._favorites))
        self._save_playlists()
        self.playlistsChanged.emit()
        self._schedule_cloud_save()
        self._show_notice(i18n.tr("Se agregaron {n} canciones a «{name}»", n=added, name=name), kind="info")
        if add_folder and folder:
            self._save_library_roots(self._library_roots() + [Path(folder)])  # vuelve a leer la biblioteca
        else:
            self.refresh()
        return added

    @Slot(str, result=bool)
    def isInLibrary(self, folder):
        """¿La carpeta ya está dentro de las que MusicBox lee?"""
        try:
            target = Path(folder).resolve()
            return any(target == root.resolve() or root.resolve() in target.parents for root in self._library_roots())
        except OSError:
            return False

    @Slot("QVariantMap", result=bool)
    def deleteTrack(self, track):
        """Elimina el archivo (a la Papelera de reciclaje) y la canción de todas las playlists."""
        path = str((track or {}).get("path", ""))
        if not path or not Path(path).is_file():
            return False
        current = self._current.get("path") == path
        released = current and callable(getattr(self._player, "setSource", None))
        position = self._player.position() if released and callable(getattr(self._player, "position", None)) else 0
        was_playing = bool(self._player.playbackState() == QMediaPlayer.PlayingState) if released else False
        if released:
            self._player.stop()
            self._player.setSource(QUrl())
            QApplication.processEvents()
            QTimer.singleShot(0, lambda: self._finish_track_deletion(path, position, was_playing, 0))
            return True
        if not QFile.moveToTrash(path):
            self._show_notice(i18n.tr("No se pudo eliminar el archivo. Comprueba que no esté en uso."))
            return False
        self._forget_track(path)
        self._show_notice(i18n.tr("Canción eliminada"), kind="info")
        return True

    def _finish_track_deletion(self, path, position, was_playing, attempt):
        """Espera sin bloquear a que el backend multimedia de Windows libere la fuente."""
        if not Path(path).is_file() or QFile.moveToTrash(path):
            self._forget_track(path)
            self._show_notice(i18n.tr("Canción eliminada"), kind="info")
            return
        if attempt < 75:
            QTimer.singleShot(40, lambda: self._finish_track_deletion(path, position, was_playing, attempt + 1))
            return
        if self._current.get("path") == path:
            self._pending_seek = position
            self._play_when_ready = was_playing
            self._player.setSource(QUrl.fromLocalFile(path))
        self._show_notice(i18n.tr("No se pudo eliminar el archivo. Comprueba que no esté en uso."))

    def _forget_track(self, path):
        """Quita de la app todo rastro de un archivo que ya no existe."""
        video_id = self._path_ids.get(path, "")
        keys = {path} | ({identity.entry_for(video_id)} if video_id else set())
        if self._current.get("path") == path:
            self._player.stop()
            self._current = {}
        self._queue = [row for row in self._queue if row.get("path") != path]
        self._queue_index = min(max(self._queue_index, 0), len(self._queue) - 1) if self._queue else -1
        self._recent_paths = [entry for entry in self._recent_paths if entry != path]
        self._settings.setValue("recentPlayed", self._recent_paths)
        self._linked_ids.pop(path, None)
        self._settings.setValue("linkedLocalIds", json.dumps(self._linked_ids))
        for name in list(self._playlists):
            self._playlists[name] = [key for key in self._playlists[name] if key not in keys]
        self._favorites -= keys
        for key in keys:
            self._online_favorites_meta.pop(key, None)
        self._settings.setValue("favorites", list(self._favorites))
        self._settings.setValue("onlineFavoritesMeta", json.dumps(self._online_favorites_meta))
        self._save_playlists()
        self.playlistsChanged.emit()
        self._schedule_cloud_save()
        self.refresh()

    @Slot(result=int)
    def locateCurrentTrack(self):
        """Reveal the playing song in its source collection, independently of the current view."""
        if not self._current:
            return -1
        playlist, folder = getattr(self, "_playback_origin", ("", ""))
        self._library_playlist = playlist if playlist in self._playlists else ""
        self._library_folder = folder if folder and any(row["name"] == folder for row in self._folders) else ""
        self._library_filter = "playlists" if self._library_playlist else ("folders" if self._library_folder else "songs")
        self._library_artist = ""
        self._library_query = ""
        self._apply_library_view()
        path = self._current.get("path", "")
        video_id = self._current.get("id", "")
        return next((index for index, row in enumerate(self._library)
                     if (path and row.get("path") == path) or (video_id and row.get("id") == video_id)), -1)

    def _playback_source(self):
        """What the queue that is playing came from, as (kind, name): playlist, folder, artist, songs or search."""
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            s_type = self._connect.remote_source_type().lower()
            s_name = self._connect.remote_source_name()
            kind_map = {
                "playlist": "Playlist",
                "folder": "Carpeta",
                "album": "Álbum",
                "artist": "Artista",
                "history": "Historial",
                "songs": "Canciones",
                "search": "Búsqueda de YouTube",
            }
            return kind_map.get(s_type, "Playlist" if s_name else "Canciones"), s_name
        playlist, folder = getattr(self, "_playback_origin", ("", ""))
        if playlist:
            return "Playlist", playlist
        if folder:
            return "Carpeta", folder
        if getattr(self, "_queue_artist", ""):
            return "Artista", self._queue_artist
        queue, index, current = self._online_queue, self._online_index, self._current or {}
        if queue and 0 <= index < len(queue) and queue[index].get("url") and queue[index].get("url") == current.get("url"):
            return "Búsqueda de YouTube", ""
        return "Canciones", ""

    @Property(str, notify=playerChanged)
    def playbackSourceKind(self):
        return self._playback_source()[0]

    @Property(str, notify=playerChanged)
    def playbackSourceName(self):
        return self._playback_source()[1]

    @Slot(str)
    def switchPlaybackPlaylist(self, name):
        """Cambia desde el reproductor expandido a otra playlist y empieza a reproducirla."""
        name = (name or "").strip()
        if not name or name not in self._playlists:
            return
        self._library_playlist = name
        self._library_folder = ""
        self._library_artist = ""
        self._library_query = ""
        self._library_filter = "playlists"
        self._apply_library_view()
        if self._library_playlist != self._playlist_sugg["playlist"]:
            self.loadPlaylistSuggestions(self._library_playlist, False)
        if self._library:
            first = random.choice(self._library) if self._shuffle else self._library[0]
            self.playLibraryTrack(first)
        else:
            self._playback_origin = (name, "")
            self.playerChanged.emit()

    @Slot(int)
    def stepPlaybackPlaylist(self, direction):
        """Salta a la playlist anterior o siguiente desde el selector del reproductor."""
        playlists = [row["name"] for row in self.visiblePlaylists]
        if not playlists:
            return
        current = getattr(self, "_playback_origin", ("", ""))[0] or self._library_playlist
        step = 1 if direction >= 0 else -1
        if current in playlists:
            target = playlists[(playlists.index(current) + step) % len(playlists)]
        else:
            target = playlists[0 if step > 0 else -1]
        self.switchPlaybackPlaylist(target)

    @Property("QVariantMap", notify=libraryChanged)
    def libraryLocation(self):
        return {"filter": self._library_filter, "playlist": self._library_playlist, "folder": self._library_folder}

    @Slot(str, str)
    def removeTrackFromPlaylist(self, playlist_name, track_key):
        playlist_name = playlist_name.strip()
        if playlist_name in self._playlists and track_key in self._playlists[playlist_name]:
            self._playlists[playlist_name].remove(track_key)
            if playlist_name == "Favoritos":
                self._favorites.discard(track_key)
                self._online_favorites_meta.pop(track_key, None)
            self._save_playlists()
            if playlist_name == "Favoritos":
                self._settings.setValue("favorites", list(self._favorites))
                self._settings.setValue("onlineFavoritesMeta", json.dumps(self._online_favorites_meta))
            self.playlistsChanged.emit()
            if self._library_playlist == playlist_name:
                self._apply_library_view()
            self._schedule_cloud_save()

    @Slot(str)
    def setLibraryPlaylist(self, value):
        if self._library_playlist != value.strip():
            self._library_artist = ""
        self._library_playlist = value.strip()
        if self._library_playlist:
            self._library_folder = ""
        self._apply_library_view()
        if self._library_playlist != self._playlist_sugg["playlist"]:
            self.loadPlaylistSuggestions(self._library_playlist, False)

    @Slot(str)
    def downloadAllInPlaylist(self, name):
        self._queue_online_downloads(self._missing_tracks([name.strip()]))

    @Slot()
    def downloadAllInFavorites(self):
        self._queue_online_downloads(self._missing_tracks(["Favoritos"]))

    @Slot("QVariantMap")
    def downloadOnlineTrack(self, track):
        self._queue_online_downloads([dict(track or {})])

    def _queue_online_downloads(self, tracks):
        urls = []
        ids = set()
        for item in tracks:
            video_id = item.get("id", "")
            url = item.get("url") or (self._watch_url(video_id) if video_id else "")
            if not url or video_id and video_id in self._downloading_ids | ids:
                continue
            urls.append(url)
            if video_id:
                ids.add(video_id)
        if not urls:
            return
        self._downloading_ids.update(ids)
        self.downloadingIdsChanged.emit()
        prefs = self.downloadPrefs
        fmt = prefs["autoFormat"]
        self.startDownload("\n".join(urls), False, "", fmt,
                           prefs["quality_mp4" if fmt == "MP4" else "quality_mp3"],
                           self.defaultDownloadFolder, "")

    @Property(bool, notify=authChanged)
    def authenticated(self): return bool(self._user)

    @Property(bool, notify=authChanged)
    def authBusy(self): return self._auth_busy

    @Property(str, notify=authChanged)
    def authError(self): return self._auth_error

    @Property("QVariantMap", notify=authChanged)
    def user(self): return self._user

    @Property("QVariantList", notify=devicesChanged)
    def devices(self):
        devices = self._cloud_snapshot.get("devices", {})
        if not isinstance(devices, dict): return []
        rows = []
        for device_id, value in devices.items():
            item = dict(value or {})
            item["id"] = device_id
            item["current"] = device_id == self._device_id
            seen = int(item.get("lastSeen", 0) or 0)
            item["lastSeenText"] = time.strftime("%d/%m/%Y %H:%M", time.localtime(seen / 1000)) if seen else i18n.tr("Sin actividad reciente")
            rows.append(item)
        return sorted(rows, key=lambda row: (not row["current"], -int(row.get("lastSeen", 0) or 0)))

    @Slot()
    def signInGoogle(self):
        if self._auth_busy or self.authenticated:
            return
        self._auth_busy = True
        self._auth_error = ""
        if self._link_state:
            self.cancelLinkLogin()
        self.authChanged.emit()
        def worker():
            try:
                user = self._cloud.sign_in()
                state = self._cloud.load_state()
                self._authResult.emit({"user": user, "state": state, "fresh": True,
                                       "refresh": self._cloud.refresh_token}, "")
            except Exception as exc:
                self._authResult.emit({}, str(exc))
        threading.Thread(target=worker, daemon=True).start()

    # --- Inicio de sesión por QR: el teléfono aprueba y este equipo recibe la sesión ---

    @Property(str, notify=linkChanged)
    def linkState(self): return self._link_state

    @Property(str, notify=linkChanged)
    def linkQr(self): return self._link_qr

    @Property(str, notify=linkChanged)
    def linkCode(self): return self._link_code

    @Property(str, notify=linkChanged)
    def linkUrl(self): return self._link_url

    @Property(str, notify=linkChanged)
    def linkError(self): return self._link_error

    @Property(int, notify=linkChanged)
    def linkRemaining(self): return self._link_remaining

    @Property(bool, constant=True)
    def cloudConfigured(self): return bool(getattr(self._cloud, "configured", False))

    def _expire_link(self):
        self._link_countdown.stop()
        self._link_expires_at = 0.0
        self._link_remaining = 0
        if self._link_stop is not None:
            self._link_stop.set()
        self._link_busy = False
        elapsed = time.monotonic() - self._link_started_at
        if (not self.authenticated and not self._auth_busy and self.cloudConfigured
                and elapsed >= 5 and self._link_auto_retries < 3):
            self._link_auto_retries += 1
            self._start_link_attempt()
        else:
            self._link_generation += 1
            self._set_link(state="expired", error=i18n.tr("El código caducó. Genera uno nuevo."))

    def _tick_link_countdown(self):
        if self._link_state != "waiting" or self._link_expires_at <= 0:
            self._link_countdown.stop()
            return
        remaining = max(0, math.ceil(self._link_expires_at - time.monotonic()))
        if remaining != self._link_remaining:
            self._link_remaining = remaining
            self.linkChanged.emit()
        if remaining <= 0:
            self._expire_link()

    def _set_link(self, **values):
        for key, value in values.items():
            setattr(self, "_link_" + key, value)
        self.linkChanged.emit()

    @Slot()
    def startLinkLogin(self):
        if self._link_busy or self._auth_busy or self.authenticated:
            return
        self._link_auto_retries = 0
        self._start_link_attempt()

    def _start_link_attempt(self):
        self._link_busy = True
        self._link_generation += 1
        generation = self._link_generation
        stop = self._link_stop = threading.Event()
        self._link_token = ""
        self._link_countdown.stop()
        self._link_expires_at = 0.0
        self._link_remaining = 0
        self._set_link(state="starting", qr="", code="", url="", error="")

        def worker():
            try:
                info = musicbox_link.start()
                code, token = info.get("code"), info.get("poll_token")
                if not code or not token:
                    raise ValueError(i18n.tr("No se pudo iniciar sesión con el teléfono."))
                if stop.is_set():
                    musicbox_link.cancel(code, token)
                    return
                ttl = int(info.get("expires_in", 120))
                self._linkResult.emit({"state": "waiting", "info": info,
                                       "started_at": time.monotonic(), "ttl": ttl}, generation)
                result = musicbox_link.wait(code, token, stop=stop, timeout=max(0, ttl))
            except Exception as exc:
                message = str(exc).splitlines()[-1] if str(exc) else ""
                result = {"state": "error", "message": message}
            if not stop.is_set():
                self._linkResult.emit(result, generation)

        threading.Thread(target=worker, daemon=True, name="musicbox-link").start()

    @Slot()
    def cancelLinkLogin(self):
        if self._link_state == "approved":
            return
        self._link_generation += 1
        self._link_countdown.stop()
        self._link_expires_at = 0.0
        self._link_remaining = 0
        if self._link_stop is not None:
            self._link_stop.set()
        code, token = self._link_code, self._link_token
        self._link_token = ""
        self._link_busy = False
        self._set_link(state="", qr="", code="", url="", error="")
        if code and token:
            threading.Thread(target=musicbox_link.cancel, args=(code, token), daemon=True).start()

    @Slot(object, int)
    def _apply_link_result(self, result, generation):
        if generation != self._link_generation:
            return
        state = (result or {}).get("state", "")
        if state == "waiting":
            info = result.get("info") or {}
            svg = str(info.get("qr_svg") or "")
            qr_src = ("data:image/svg+xml;utf8," + quote(svg)) if svg else info.get("qr", "")
            self._link_token = info.get("poll_token", "")
            self._link_started_at = result["started_at"]
            self._link_expires_at = self._link_started_at + result["ttl"]
            self._link_remaining = max(0, math.ceil(self._link_expires_at - time.monotonic()))
            if not self._link_remaining:
                self._expire_link()
                return
            self._link_countdown.start()
            self._set_link(state="waiting", qr=qr_src, code=info.get("code", ""),
                           url=info.get("link", ""), error="")
            return
        if state == "approved":
            self._link_countdown.stop()
            self._finish_link_login((result or {}).get("session") or {}, generation)
            return
        if state == "expired":
            self._expire_link()
            return
        self._link_countdown.stop()
        self._link_expires_at = 0.0
        self._link_remaining = 0
        self._link_busy = False
        if self._link_stop is not None:
            self._link_stop.set()
        if state in ("done", "cancelled"):
            self._set_link(state="", qr="", code="", url="", error="")
        else:
            self._set_link(state="error", error=(result or {}).get("message")
                           or i18n.tr("No se pudo iniciar sesión con el teléfono."))

    def _finish_link_login(self, session, generation):
        token = session.get("google_id_token", "")
        if not token:
            self._link_busy = False
            self._set_link(state="error", error=i18n.tr("La aprobación llegó incompleta."))
            return
        self._auth_busy = True
        self.authChanged.emit()
        self._set_link(state="approved")

        def worker():
            try:
                user = self._cloud.sign_in_with_id_token(token)
                if not user:
                    raise RuntimeError(i18n.tr("El inicio de sesión no es válido."))
                state = self._cloud.load_state()
                self._authResult.emit({"user": user, "state": state, "fresh": True,
                                       "refresh": self._cloud.refresh_token}, "")
                self._linkResult.emit({"state": "done"}, generation)
            except Exception as exc:
                self._authResult.emit({}, str(exc))
                self._linkResult.emit({"state": "error", "message": str(exc)}, generation)

        threading.Thread(target=worker, daemon=True, name="musicbox-link-session").start()

    def _signed_in_at(self):
        value = int(self._settings.value("signedInAt", 0) or 0)
        if not value:
            value = int(time.time() * 1000)
            self._settings.setValue("signedInAt", value)
        return value

    def _is_revoked(self):
        """True si otro dispositivo cerró la sesión guardada en este."""
        try:
            marks = self._cloud.load_revocations()
        except Exception:
            return False
        return marks.get(self._cloud.revocation_field(self._device_id), 0) > self._signed_in_at()

    def _restore_session(self):
        try:
            user = self._cloud.restore()
            if not user:
                self._authResult.emit({}, "")
                return
            revoked = self._is_revoked()
            state = {} if revoked else self._cloud.load_state()
            self._authResult.emit({"user": user, "state": state, "revoked": revoked,
                                   "refresh": self._cloud.refresh_token}, "")
        except Exception as exc:
            self._authResult.emit({}, str(exc))

    @Slot(object, str)
    def _apply_auth_result(self, result, error):
        self._auth_busy = False
        self._auth_error = error
        if result and result.get("revoked"):
            self._sign_out_locally(i18n.tr("Tu sesión se cerró desde otro dispositivo."))
            return
        if result and result.get("fresh"):
            self._settings.setValue("signedInAt", int(time.time() * 1000))
        if result:
            self._cloud_session += 1
            self._cloud_save_request = None
            self._user = dict(result.get("user") or {})
            uid = self._user.get("uid", "")
            owner = self._settings.value("lastFirebaseUid", "", str)
            if owner and owner != uid:
                self._playlists, self._online_tracks, self._entry_added_at = {"Favoritos": []}, {}, {}
                self._favorites, self._pinned_playlists, self._auto_download_playlists = set(), set(), set()
                self._playlist_descriptions, self._playlist_order, self._activity = {}, [], {}
            self._settings.setValue("firebaseRefreshToken", result.get("refresh", ""))
            state = result.get("state") or {}
            self._cloud_snapshot = dict(state)
            self._sync_base = {"remote": self._section_hash(state.get("playlists")), "local": None}
            self._sync_base_section = deepcopy(state.get("playlists") or {})
            self._cloud_dirty = False
            if self._settings.value("lastFirebaseUid", "", str) == uid:
                try:
                    saved_base = json.loads(self._settings.value("playlistSyncBase/" + uid, "null", str) or "null")
                    if isinstance(saved_base, dict) and isinstance(state.get("playlists"), dict):
                        state = dict(state, playlists=playlist_sync.merge_playlists(
                            saved_base, self._cloud_state().get("playlists"), state["playlists"],
                            path_ids=self._path_ids))
                except (TypeError, ValueError):
                    pass
            self._settings.setValue("playlistSyncBase/" + uid, json.dumps(self._sync_base_section))
            devices = self._cloud_snapshot.get("devices")
            if not isinstance(devices, dict): devices = {}
            devices[self._device_id] = {"name": platform.node() or "Este PC", "platform": "Windows", "lastSeen": int(time.time() * 1000)}
            self._cloud_snapshot["devices"] = devices
            self.devicesChanged.emit()
            if self._settings.value("lastFirebaseUid", "", str) != uid:
                self._activity = {}
            self._apply_account_activity(state.get("activity", {}))
            self._apply_preferences(state)
            if "activity" not in state and isinstance(state.get("recentQueries"), list):
                queries=state["recentQueries"]
                self._apply_account_activity({"queries": {query: len(queries)-i for i,query in enumerate(queries) if isinstance(query,str)}})
            if self._clicks_stats.merge(state.get("clicks")):
                self._save_clicks()
            local_key = "favorites/" + uid
            local_account_favorites = self._settings.value(local_key, [], list) or []
            if "favorites" in state:
                self._favorites = set(state.get("favorites") or [])
            elif local_account_favorites:
                self._favorites = set(local_account_favorites)
            elif self._settings.value("lastFirebaseUid", "", str) in ("", uid):
                self._favorites = set(self._favorites)
            else:
                self._favorites = set()
            if "playlists" in state and isinstance(state["playlists"], dict):
                p_data = state["playlists"]
                self._entry_added_at = playlist_sync.entry_dates(p_data.get("playlists", {}), p_data.get("entryAddedAt"))
                if "playlists" in p_data and isinstance(p_data["playlists"], dict):
                    self._playlists = dict(p_data["playlists"])
                    if "Favoritos" not in self._playlists:
                        self._playlists["Favoritos"] = []
                if "onlineTracks" in p_data and isinstance(p_data["onlineTracks"], dict):
                    self._online_tracks = identity.normalize_online_tracks(p_data["onlineTracks"])
                if "autoDownload" in p_data and isinstance(p_data["autoDownload"], list):
                    self._auto_download_playlists = set(p_data["autoDownload"])
                if "descriptions" in p_data and isinstance(p_data["descriptions"], dict):
                    self._playlist_descriptions = dict(p_data["descriptions"])
                self._playlist_order = p_data.get("playlistOrder", []) if isinstance(p_data.get("playlistOrder"), list) else []
                self._pinned_playlists = set(p_data.get("pinnedPlaylists", [])) if isinstance(p_data.get("pinnedPlaylists"), list) else set()
                if isinstance(p_data.get("playlists"), dict) and "Favoritos" in p_data["playlists"]:
                    # Quitar un favorito en otro dispositivo no debe resucitar por una copia antigua.
                    self._favorites = set(self._playlists["Favoritos"])
                else:
                    self._merge_favorites_sources()
                self._save_playlists()
                self.playlistsChanged.emit()
            self._settings.setValue("lastFirebaseUid", uid)
            self._settings.setValue(local_key, list(self._favorites))
            self._settings.setValue("favorites", list(self._favorites))
            self._apply_library_view()
            self.discoveryChanged.emit()
            self.playerChanged.emit()
            self._sync_base["local"] = self._section_hash(self._cloud_state().get("playlists"))
            self._schedule_cloud_save()
            if getattr(self, "_connect", None): self._connect.start()
        else:
            if getattr(self, "_connect", None): self._connect.stop(mark_offline=False)
            self._user = {}
            if not error:
                self._settings.remove("firebaseRefreshToken")
        self.authChanged.emit()

    @Slot()
    def signOut(self):
        self._sign_out_locally("")

    def _sign_out_locally(self, message):
        self._cloud_session += 1
        self._cloud_save_request = None
        self._cloud_retry_timer.stop()
        self._device_poll_busy = False
        if getattr(self, "_connect", None): self._connect.stop(mark_offline=True)
        self._settings.remove("firebaseRefreshToken")
        self._settings.remove("signedInAt")
        self._cloud.refresh_token = ""
        self._cloud.id_token = ""
        self._cloud.user = {}
        self._user = {}
        self._cloud_snapshot = {}
        self._auth_error = message
        self.authChanged.emit()
        self.devicesChanged.emit()

    def _poll_devices(self):
        """Actualiza la lista de dispositivos y comprueba si cerraron esta sesión."""
        if not self._user or self._auth_busy or getattr(self, "_device_poll_busy", False):
            return
        self._device_poll_busy = True
        request = self._cloud_read_ticket()
        def worker():
            try:
                revoked = self._is_revoked()
                state = {} if revoked else self._cloud.load_state()
            except Exception:
                state, revoked = None, False
            self._devicesPolled.emit(dict(request, state=state), revoked)
        threading.Thread(target=worker, daemon=True).start()

    def _cloud_read_ticket(self):
        self._cloud_read_request += 1
        return {"uid": self._user.get("uid"), "session": self._cloud_session,
                "generation": self._cloud_sync_generation, "read": self._cloud_read_request,
                "duringSave": self._cloud_save_request is not None}

    def _same_cloud_session(self, request):
        return (bool(self._user) and request.get("uid") == self._user.get("uid")
                and request.get("session", self._cloud_session) == self._cloud_session)

    def _current_cloud_read(self, request):
        return (self._same_cloud_session(request) and not request.get("duringSave")
                and self._cloud_save_request is None
                and request["generation"] == self._cloud_sync_generation
                and request.get("read", self._cloud_read_request) == self._cloud_read_request)

    @Slot(object, bool)
    def _apply_polled_devices(self, result, revoked):
        if not self._same_cloud_session(result):
            return
        self._device_poll_busy = False
        if result.get("state") is None: return
        if revoked:
            self._sign_out_locally(i18n.tr("Tu sesión se cerró desde otro dispositivo."))
            return
        state = result["state"]
        current = self._current_cloud_read(result)
        if current:
            self._apply_preferences(state)
        self._apply_account_activity(state.get("activity", {}))
        if self._clicks_stats.merge(state.get("clicks")):
            self._save_clicks()
        if current and isinstance(state.get("playlists"), dict) and state["playlists"] != self._sync_base_section:
            self._apply_remote_playlists({"syncedPlaylists": state["playlists"], "uid": self._user["uid"]})
        elif current and (self._cloud_dirty or (self._sync_base_section
                                                 and self._cloud_state().get("playlists") != self._sync_base_section)):
            self._schedule_cloud_save()
        devices = state.get("devices")
        if isinstance(devices, dict) and devices:
            current = (self._cloud_snapshot.get("devices") or {}).get(self._device_id)
            devices = dict(devices)
            if current: devices[self._device_id] = current
            self._cloud_snapshot["devices"] = devices
            self.devicesChanged.emit()

    @Slot(str)
    def disconnectDevice(self, device_id):
        """Cierra la sesión guardada en otro dispositivo."""
        if not self._user or not device_id or device_id == self._device_id:
            return
        devices = dict(self._cloud_snapshot.get("devices") or {})
        devices.pop(device_id, None)
        self._cloud_snapshot["devices"] = devices
        self.devicesChanged.emit()
        def worker():
            try:
                self._cloud.revoke_device(device_id, time.time() * 1000)
                self._deviceRevoked.emit(device_id, True)
            except Exception:
                self._deviceRevoked.emit(device_id, False)
        threading.Thread(target=worker, daemon=True).start()

    @Slot(str, bool)
    def _device_revoked(self, device_id, success):
        if success:
            return
        self._show_notice(i18n.tr("No se pudo desconectar el dispositivo. Revisa tu conexión."))
        self._poll_devices()

    def _cloud_state(self):
        library = [{key: item.get(key, "") for key in
                    ("title", "artist", "album", "duration", "thumbnail")}
                   for item in self._library_all]
        playlists_export = {
            "playlists": self._playlists,
            "onlineTracks": identity.export_online_tracks(self._online_tracks),
            "entryAddedAt": getattr(self, "_entry_added_at", {}),
            "autoDownload": list(self._auto_download_playlists),
            "descriptions": self._playlist_descriptions,
            "playlistOrder": self._ordered_playlist_names(),
            "pinnedPlaylists": sorted(getattr(self, "_pinned_playlists", set()) & self._playlists.keys()),
        }
        state = dict(self._cloud_snapshot)
        devices = dict(state["devices"]) if isinstance(state.get("devices"), dict) else {}
        devices[self._device_id] = {"name": platform.node() or "Este PC", "platform": "Windows", "lastSeen": int(time.time() * 1000)}
        state.update({"schema": 1, "darkMode": self._dark_mode,
                      "favorites": sorted(self._favorites), "library": library,
                      "playlists": playlists_export, "devices": devices,
                      "clicks": self._clicks_stats.export(), "activity": getattr(self, "_activity", {})})
        return state

    @staticmethod
    def _section_hash(section):
        return hashlib.sha1(json.dumps(section, sort_keys=True, ensure_ascii=False, default=list).encode("utf-8")).hexdigest()

    def _retry_cloud_save(self):
        if self._user and self._cloud_dirty:
            self._schedule_cloud_save()

    @Slot(object)
    def _on_cloud_save_failed(self, request):
        if request != self._cloud_save_request or not self._same_cloud_session(request):
            return
        self._cloud_save_request = None
        self._cloud_dirty = True
        if not self._cloud_retry_timer.isActive():
            self._cloud_retry_timer.start()

    def _schedule_cloud_save(self):
        if not self._user:
            return
        self._cloud_dirty = True
        self._cloud_sync_generation += 1
        if self._cloud_save_request is not None:
            return
        self._cloud_retry_timer.stop()
        request = self._cloud_save_request = {
            "uid": self._user.get("uid"), "session": self._cloud_session,
            "generation": self._cloud_sync_generation,
        }
        state = deepcopy(self._cloud_state())
        changed_prefs = self._pending_prefs()
        local_prefs = self._all_preferences()
        baseline = deepcopy(self._sync_base_section)
        path_ids = dict(self._path_ids)

        def worker():
            with self._cloud_sync_lock:
                if not self._same_cloud_session(request):
                    return
                try:
                    def update(remote):
                        if not self._same_cloud_session(request):
                            raise RuntimeError("La sesión cambió durante la sincronización")
                        merged = dict(remote)
                        for key in ("schema", "darkMode"):
                            merged[key] = state[key]
                        merged["activity"] = playlist_sync.merge_activity(remote.get("activity"), state.get("activity"))
                        preferences = dict(remote.get("preferences") or {})
                        for key, value in local_prefs.items():
                            if key in changed_prefs or key not in preferences:
                                preferences[key] = value
                        merged["preferences"] = preferences
                        merged["darkMode"] = preferences["darkMode"]
                        merged["playlists"] = playlist_sync.merge_playlists(
                            baseline, state.get("playlists"), remote.get("playlists"), path_ids=path_ids)
                        merged["favorites"] = merged["playlists"].get("playlists", {}).get("Favoritos", [])
                        self._clicks_stats.merge(remote.get("clicks"))
                        merged["clicks"] = self._clicks_stats.export()
                        devices = dict(remote.get("devices") or {})
                        devices[self._device_id] = state["devices"][self._device_id]
                        merged["devices"] = devices
                        playlist_sync.append_audit(merged, remote.get("playlists"), merged["playlists"],
                                                   self._device_id, "Windows", int(time.time() * 1000))
                        return merged

                    synced = self._cloud.update_state(update)
                    self._remotePlaylists.emit({"syncedPlaylists": synced["playlists"],
                                               "localSnapshot": state["playlists"], "request": request,
                                               "uid": request["uid"], "sentPrefs": changed_prefs,
                                               "activity": synced.get("activity", {})})
                except Exception:
                    # Se conserva la copia local y se reintenta automáticamente tras unos segundos.
                    self._cloudSaveFailed.emit(request)
        threading.Thread(target=worker, daemon=True).start()

    @Slot(object)
    def _apply_remote_playlists(self, data):
        if not isinstance(data, dict):
            return
        incoming = data.get("syncedPlaylists", data)
        if "uid" in data and data["uid"] != self._user.get("uid"):
            return
        request = data.get("request")
        if request is not None and (request != self._cloud_save_request or not self._same_cloud_session(request)):
            return
        if "activity" in data:
            self._apply_account_activity(data["activity"])
        if data.get("sentPrefs"):
            pending = self._pending_prefs()
            for key, value in data["sentPrefs"].items():
                if pending.get(key) == value: pending.pop(key)
            self._settings.setValue("pendingPrefs/" + self._user["uid"], json.dumps(pending))
        current = self._cloud_state().get("playlists", {})
        baseline = data.get("localSnapshot", self._sync_base_section)
        self._sync_base_section = deepcopy(incoming)
        if self._user.get("uid"):
            self._settings.setValue("playlistSyncBase/" + self._user["uid"], json.dumps(incoming))
        prev_cloud_view = (
            deepcopy(self._playlists),
            list(self._playlist_order),
            dict(self._playlist_descriptions),
            set(self._pinned_playlists),
            set(self._auto_download_playlists),
            set(self._favorites),
            dict(self._online_tracks),
        )
        data = playlist_sync.merge_playlists(baseline, current, incoming, path_ids=self._path_ids)
        if isinstance(data.get("entryAddedAt"), dict): self._entry_added_at = data["entryAddedAt"]
        if isinstance(data.get("playlists"), dict):
            self._playlists = dict(data["playlists"])
            self._playlists.setdefault("Favoritos", [])
            self._favorites = set(self._playlists["Favoritos"])
        if isinstance(data.get("onlineTracks"), dict):
            self._online_tracks = identity.normalize_online_tracks(data["onlineTracks"])
        if isinstance(data.get("autoDownload"), list):
            self._auto_download_playlists = set(data["autoDownload"])
        if isinstance(data.get("descriptions"), dict):
            self._playlist_descriptions = dict(data["descriptions"])
        if isinstance(data.get("playlistOrder"), list): self._playlist_order = list(data["playlistOrder"])
        if isinstance(data.get("pinnedPlaylists"), list): self._pinned_playlists = set(data["pinnedPlaylists"])
        self._save_playlists()
        self._settings.setValue("favorites", list(self._favorites))
        self._sync_base["local"] = self._section_hash(self._cloud_state().get("playlists"))
        self._save_clicks()
        self._unify_playlists()
        next_cloud_view = (
            self._playlists,
            self._playlist_order,
            self._playlist_descriptions,
            self._pinned_playlists,
            self._auto_download_playlists,
            self._favorites,
            self._online_tracks,
        )
        if next_cloud_view != prev_cloud_view:
            self.playlistsChanged.emit()
            self._apply_library_view()
            self.discoveryChanged.emit()
            self.playerChanged.emit()
            self._reconcile_auto_downloads()
        # La siguiente escritura toma su copia solo después de incorporar esta
        # confirmación, incluidas las adiciones hechas desde otros dispositivos.
        pending = request is not None and request["generation"] != self._cloud_sync_generation
        if request is not None:
            self._cloud_save_request = None
        if pending or data != incoming:
            self._schedule_cloud_save()
        else:
            self._cloud_dirty = False

    @Property(str, notify=accentColorChanged)
    def accentColor(self):
        return self._accent_color

    @Slot(str)
    def setAccentColor(self, value):
        if value not in ("blue", "orange") or value == self._accent_color:
            return
        self._accent_color = value
        self._settings.setValue("accentColor", value)
        self.accentColorChanged.emit()
        self._preference_changed("accentColor")

    @Slot()
    def toggleTheme(self):
        self._dark_mode = not self._dark_mode
        self._settings.setValue("darkMode", self._dark_mode)
        self.darkModeChanged.emit()
        self._preference_changed("darkMode")

    @Slot()
    def toggleSidebar(self):
        self._sidebar_expanded = not self._sidebar_expanded
        self._settings.setValue("sidebarExpanded", self._sidebar_expanded)
        self.sidebarChanged.emit()

    @Property(str, notify=languageChanged)
    def language(self): return self._language_setting

    @Slot(str)
    def setLanguage(self, value):
        if value not in i18n.LANGUAGES or value == self._language_setting: return
        self._language_setting = value
        self._settings.setValue("language", value)
        i18n.set_language(value)
        self._set_status(i18n.tr("Todo listo"))
        if self._engine is not None: self._engine.retranslate()
        self.languageChanged.emit()
        self._preference_changed("language")
        self.refresh()

    _download_choices = {"autoFormat": ("MP3", "MP4"),
                         "quality_mp3": ("192 kbps", "128 kbps", "256 kbps", "320 kbps"),
                         "quality_mp4": ("1080p", "720p", "480p", "360p", "Mejor disponible")}

    @Property("QVariantMap", notify=downloadPrefsChanged)
    def downloadPrefs(self):
        return {key: self._settings.value(key, choices[0], str) for key, choices in self._download_choices.items()}

    @Slot(str, str)
    def setDownloadPref(self, key, value):
        if value not in self._download_choices.get(key, ()) or self.downloadPrefs[key] == value:
            return
        self._settings.setValue(key, value)
        self.downloadPrefsChanged.emit()
        self._preference_changed(key)

    def _pending_prefs(self):
        uid = self._user.get("uid", "")
        return json.loads(self._settings.value("pendingPrefs/" + uid, "{}", str))

    def _preference_changed(self, key):
        if getattr(self, "_applying_preferences", False) or not getattr(self, "_user", {}).get("uid"):
            return
        pending = self._pending_prefs()
        pending[key] = time.time_ns()
        self._settings.setValue("pendingPrefs/" + self._user["uid"], json.dumps(pending))
        self._schedule_cloud_save()

    def _apply_account_activity(self, incoming):
        activity = playlist_sync.merge_activity(getattr(self, "_activity", {}), incoming)
        if activity == getattr(self, "_activity", {}): return
        self._activity = activity
        self._settings.setValue("accountActivity", json.dumps(self._activity, ensure_ascii=False))
        self._recent_queries = list(self._activity.get("queries", {}))
        self._settings.setValue("recentQueries", self._recent_queries)
        self.discoveryChanged.emit()

    def _all_preferences(self):
        return dict(self.downloadPrefs, darkMode=self._dark_mode, accentColor=self.accentColor, language=self.language,
                    autoplay=self.autoplay, crossfadeSeconds=self.crossfadeSeconds, crossfadeBar=self.crossfadeBar,
                    lyricsShown=self.lyricsShown, zoomMp3=self.zoomMp3,
                    librarySort=self._library_sort + (":1" if self._library_sort_ascending else ":0"),
                    animatedArtwork=self._settings.value("animatedArtwork", True, bool))

    def _apply_preferences(self, state):
        prefs = dict(state.get("preferences") or {})
        if "darkMode" in state: prefs.setdefault("darkMode", state["darkMode"])
        pending = self._pending_prefs()
        self._applying_preferences = True
        try:
            for key, value in prefs.items():
                if key in pending: continue
                if key in self._download_choices:
                    self.setDownloadPref(key, value)
                elif key == "accentColor":
                    self.setAccentColor(value)
                elif key == "language":
                    self.setLanguage(value)
                elif key == "darkMode" and isinstance(value, bool) and self._dark_mode != value:
                    self.toggleTheme()
                elif key == "librarySort" and isinstance(value, str):
                    mode, _, direction = value.partition(":")
                    if (mode, direction != "0") != (self._library_sort, self._library_sort_ascending):
                        self.setLibrarySort(mode, direction != "0")
                elif key in ("autoplay", "crossfadeBar", "lyricsShown", "zoomMp3") and isinstance(value, bool):
                    setter = {"autoplay": self.setAutoplay, "crossfadeBar": self.setCrossfadeBar,
                              "lyricsShown": self.setLyricsShown, "zoomMp3": self.setZoomMp3}[key]
                    if self._all_preferences()[key] != value: setter(value)
                elif key == "crossfadeSeconds" and isinstance(value, (int, float)) and 0 <= value <= 12:
                    if self.crossfadeSeconds != value:
                        self._crossfade.cancel()
                        self._settings.setValue(key, int(value)); self.playerChanged.emit()
                elif key == "animatedArtwork" and isinstance(value, bool):
                    self._settings.setValue(key, value)
        finally:
            self._applying_preferences = False

    def attach_engine(self, engine):
        self._engine = engine

    @Property("QVariantMap", notify=noticeChanged)
    def notice(self): return self._notice

    NOTICE_INFO_MS, NOTICE_ERROR_MS, NOTICE_RETRY_MS = 4500, 7000, 9000
    NOTICE_RESUME_MS, NOTICE_MAX_MS = 2500, 20000

    def _notice_timers(self):
        if getattr(self, "_notice_timer", None) is None:
            self._notice_timer = QTimer(self)
            self._notice_timer.setSingleShot(True)
            self._notice_timer.timeout.connect(self.dismissNotice)
            # Tope absoluto: aunque el puntero quede «pegado» encima, el aviso termina por irse.
            self._notice_limit = QTimer(self)
            self._notice_limit.setSingleShot(True)
            self._notice_limit.timeout.connect(self.dismissNotice)
        return self._notice_timer, self._notice_limit

    def _show_notice(self, text, retry=None, kind="error"):
        self._notice_retry = retry
        self._notice = {"text": text, "kind": kind, "retry": retry is not None, "id": time.monotonic_ns()}
        timer, limit = self._notice_timers()
        timer.start(self.NOTICE_RETRY_MS if retry is not None else
                    self.NOTICE_INFO_MS if kind == "info" else self.NOTICE_ERROR_MS)
        limit.start(self.NOTICE_MAX_MS)
        self.noticeChanged.emit()

    @Slot(bool)
    def holdNotice(self, hovered):
        """Pasar el puntero pausa el cierre; al salir, el aviso se va poco después."""
        if not self._notice:
            return
        timer, _limit = self._notice_timers()
        if hovered:
            timer.stop()
        else:
            timer.start(self.NOTICE_RESUME_MS)

    @Slot()
    def dismissNotice(self):
        if getattr(self, "_notice_timer", None) is not None:
            self._notice_timer.stop()
            self._notice_limit.stop()
        if self._notice:
            self._notice = {}
            self._notice_retry = None
            self.noticeChanged.emit()

    @Slot()
    def retryNotice(self):
        retry = self._notice_retry
        self.dismissNotice()
        if retry: retry()

    @Property(str, constant=True)
    def appVersion(self): return __version__

    @Property("QVariantMap", notify=updateChanged)
    def update(self): return self._update

    @Property(str, notify=updateChanged)
    def updateState(self): return self._update_state

    @Property(float, notify=updateChanged)
    def updateProgress(self): return self._update_progress

    @Property(str, notify=updateChanged)
    def updateError(self): return self._update_error

    @Slot()
    def checkForUpdate(self):
        if self._update_state in ("downloading", "installing"): return
        def worker():
            try:
                info = updater.check_for_update(__version__)
            except Exception:
                return
            if info and info["version"] != self._settings.value("skippedUpdate", "", str):
                self._updateEvent.emit({"event": "available", "info": info})
        threading.Thread(target=worker, daemon=True).start()

    @Property(str, notify=updateChanged)
    def updateCheck(self):
        """Estado de la comprobación manual del perfil: idle, checking, uptodate, available o failed."""
        if self._update_state in ("available", "downloading", "installing", "error"):
            return "available"
        return self._update_check

    @Slot()
    def checkUpdatesNow(self):
        """Comprobación manual desde el perfil; muestra siempre el resultado y no respeta «omitir»."""
        if self._update_state in ("downloading", "installing") or self._update_check == "checking":
            return
        self._update_check = "checking"
        self.updateChanged.emit()

        def worker():
            started = time.monotonic()
            try:
                info = updater.check_for_update(__version__)
                event = {"event": "checked", "result": "available", "info": info} if info else {"event": "checked", "result": "uptodate"}
            except Exception:
                event = {"event": "checked", "result": "failed"}
            # Un mínimo de tiempo para que el estado «buscando» se alcance a ver.
            time.sleep(max(0.0, 0.7 - (time.monotonic() - started)))
            self._updateEvent.emit(event)
        threading.Thread(target=worker, daemon=True).start()

    @Slot()
    def skipUpdate(self):
        if self._update.get("version"):
            self._settings.setValue("skippedUpdate", self._update["version"])
        self.dismissUpdate()

    @Slot()
    def dismissUpdate(self):
        if self._update_state == "downloading":
            self._update_cancelled = True
        self._update = {}
        self._update_state = "idle"
        self._update_check = "idle"
        self._update_error = ""
        self.updateChanged.emit()

    @Slot()
    def installUpdate(self):
        if not self._update or self._update_state in ("downloading", "installing"): return
        if not getattr(sys, "frozen", False):
            QDesktopServices.openUrl(QUrl(self._update.get("pageUrl") or updater.LATEST_URL))
            return
        info = dict(self._update)
        self._update_cancelled = False
        self._update_state = "downloading"
        self._update_progress = 0.0
        self._update_error = ""
        self.updateChanged.emit()
        def worker():
            try:
                folder = Path(os.environ.get("TEMP", str(ROOT))) / "MusicBoxUpdate"
                path = updater.download_installer(
                    info, folder,
                    lambda done, total: self._updateEvent.emit({"event": "progress", "value": done / total if total else 0.0}),
                    lambda: self._update_cancelled)
                self._updateEvent.emit({"event": "ready", "path": str(path)})
            except InterruptedError:
                pass
            except Exception as exc:
                self._updateEvent.emit({"event": "error", "text": str(exc) or i18n.tr("No se pudo descargar la actualización.")})
        threading.Thread(target=worker, daemon=True).start()

    @Slot(object)
    def _handle_update_event(self, event):
        kind = event.get("event")
        if kind == "checked":
            result = event.get("result")
            if result == "available" and self._update_state in ("idle", "error", "available"):
                self._update = event["info"]
                self._update_state = "available"
                self._update_check = "available"
            else:
                self._update_check = result if result in ("uptodate", "failed") else "idle"
        elif kind == "available":
            if self._update_state in ("idle", "error"):
                self._update = event["info"]
                self._update_state = "available"
        elif kind == "progress":
            if self._update_state == "downloading": self._update_progress = float(event.get("value", 0))
        elif kind == "error":
            if self._update_state == "downloading":
                self._update_state = "error"
                self._update_error = event.get("text", "")
        elif kind == "ready":
            if self._update_state != "downloading": return
            self._update_state = "installing"
            self._update_progress = 1.0
            self.updateChanged.emit()
            subprocess.Popen([event["path"], "/SILENT", "/SUPPRESSMSGBOXES", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"],
                             creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
            QTimer.singleShot(600, QApplication.quit)
        self.updateChanged.emit()

    def _player_error(self, error, message=""):
        if error == QMediaPlayer.NoError or self._stream_resolving or self._player.source().isEmpty():
            return
        if self.videoMode:
            self._no_video.add(self._current.get("id", ""))
            self.setVideoMode(False)
            self._show_notice(i18n.tr("No se pudo cargar el vídeo. Volvimos al audio."))
            return
        self._recover_playback(message)

    def _recover_playback(self, message):
        track = dict(self._current)
        if not track:
            return
        position = max(self._player.position(), self._pending_seek)
        self._stream_resolving = True  # Ignore duplicate errors from the discarded source.
        self._player.stop()
        self._player.setSource(QUrl())
        generation = self._stream_generation
        low_msg = str(message or "").lower()
        permanent_unavailable = any(token in low_msg for token in (
            "private video", "video unavailable", "has been removed", "terminated", "copyright", "no longer available"
        ))
        if track.get("url") and not track.get("path"):
            self._drop_stream_cache(track["url"])
            if self._player.source().isLocalFile():  # La copia precargada falló: no volver a usarla.
                self._forget_prefetch(track["url"])
            attempt = track.get("_retry_attempt", 0)
            if attempt < 2 and not permanent_unavailable:
                track["_retry_attempt"] = attempt + 1
                self._pending_seek = position
                def retry():
                    if generation != self._stream_generation:
                        return
                    if attempt == 0:
                        self._play_online(track, recovering=True)
                    else:
                        self._current = track
                        self._play_from_cache(track)
                QTimer.singleShot(250, retry)
                self.playerChanged.emit()
                return
        self._stream_resolving = False
        self._pending_seek = 0
        self._playback_failures.add(track.get("path") or track.get("url"))
        notice = (i18n.tr("Canción no disponible en YouTube (privada o eliminada): ") + track.get("title", "")
                  if permanent_unavailable else i18n.tr("No se pudo reproducir esta canción. ") + track.get("title", ""))
        self._show_notice(notice, None if permanent_unavailable else (lambda: self._retry_queued_track(track)))
        self.playerChanged.emit()
        self._continue_after_failure()

    def _continue_after_failure(self):
        if not self._play_when_ready:
            return
        online = self._online_queue_active()
        queue = self._online_queue if online else self._queue
        current = self._online_index if online else self._queue_index
        indices = list(range(current + 1, len(queue)))
        if self._repeat_mode == 1:
            indices += list(range(max(0, current)))
        for index in indices:
            item = queue[index]
            if (item.get("path") or item.get("url")) in self._playback_failures:
                continue
            if online:
                self._online_index = index
            else:
                self._queue_index = index
            generation = self._stream_generation
            start = self._play_online if online else self._start_queue_track
            QTimer.singleShot(0, lambda item=dict(item): start(item)
                              if generation == self._stream_generation and self._play_when_ready else None)
            return
        if online and self._autoplay_loading:
            self._online_waiting = True
        else:
            self._play_when_ready = False

    def _retry_queued_track(self, track):
        key = track.get("path") or track.get("url")
        online = self._online_queue_active()
        queue = self._online_queue if online else self._queue
        index = next((i for i, item in enumerate(queue) if (item.get("path") or item.get("url")) == key), -1)
        if index < 0:
            return
        self._playback_failures.clear()
        if online:
            self._online_index = index
        else:
            self._queue_index = index
        item = dict(queue[index])
        item.pop("_retry_attempt", None)
        self._drop_stream_cache(item.get("url"))
        self._play_online(item) if online else self._start_queue_track(item)

    def _resume_recovered_track(self):
        if (getattr(self, "_pending_seek", 0) > 0 and not self._stream_resolving
                and self._player.mediaStatus() in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferingMedia, QMediaPlayer.BufferedMedia)
                and self._player.isSeekable()):
            position, self._pending_seek = self._pending_seek, 0
            self._player.setPosition(position)

    def _set_busy(self, value):
        if self._busy != value:
            self._busy = value
            self.busyChanged.emit()

    def _set_status(self, value):
        if self._status != value:
            self._status = value
            self.statusChanged.emit()

    @Slot()
    def refreshLibrary(self):
        if self._library_scan_running:
            return
        self._library_refresh_requested = True
        self.refresh()

    @Property(bool, notify=libraryRefreshChanged)
    def libraryRefreshing(self):
        return self._library_scan_running

    @Slot()
    def refresh(self):
        """Scan in the background; keep the cached library visible while it runs."""
        if self._library_scan_running:
            self._library_scan_pending = True
            return
        self._library_scan_running = True
        self.libraryRefreshChanged.emit()
        self._library_scan_generation += 1
        generation = self._library_scan_generation
        refresh_cloud = bool(getattr(self, "_library_refresh_requested", False) and self._user.get("uid"))
        request = self._cloud_read_ticket() if refresh_cloud else None

        def worker():
            try:
                result = {"generation": generation, "files": self._scan_library_files()}
                if request is not None:
                    result["remote"] = self._cloud.load_state()
                    result["request"] = request
            except Exception:
                result = {"generation": generation, "error": True}
            self._libraryScanReady.emit(result)

        threading.Thread(target=worker, daemon=True).start()

    def _scan_library_files(self):
        found = {}
        for root in self._library_roots():
            if not root.is_dir(): continue
            for path in root.rglob("*"):
                if path.is_file() and path.suffix.lower() in MEDIA_EXTENSIONS:
                    found.setdefault(str(path), path)
        files = []
        for path in sorted(found.values(), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
            info = media_info(path)
            info["dateAdded"] = int(path.stat().st_mtime * 1000) if path.exists() else 0
            info["favorite"] = str(path) in self._favorites
            files.append(info)
        # Archivos que MusicBox descargó muestran la marca de descarga; el resto viene de una carpeta de música.
        download_roots = []
        for root in (DEFAULT_DOWNLOAD_DIR, self._download_dir()):
            try:
                download_roots.append(Path(root).expanduser().resolve())
            except OSError:
                pass
        for item in files:
            try:
                location = Path(item["path"]).resolve()
                item["fromFolder"] = not any(location == root or root in location.parents for root in download_roots)
            except OSError:
                item["fromFolder"] = False
            if item["path"] in self._linked_ids:
                item["fromFolder"] = True  # importada desde una carpeta del usuario
        return files

    @Slot(object)
    def _apply_library_scan(self, result):
        if not isinstance(result, dict) or result.get("generation") != self._library_scan_generation:
            return
        self._library_scan_running = False
        self.libraryRefreshChanged.emit()
        if not result.get("error"):
            remote = result.get("remote", {}).get("playlists")
            if isinstance(remote, dict) and self._current_cloud_read(result["request"]):
                self._apply_remote_playlists({"syncedPlaylists": remote, "uid": result["request"]["uid"]})
            self._apply_library_files(result.get("files") or [], persist_cache=True)
        if getattr(self, "_library_refresh_requested", False):
            self._library_refresh_requested = False
            message = "No se pudo actualizar la biblioteca." if result.get("error") else "Biblioteca actualizada"
            self._show_notice(i18n.tr(message))
        if self._library_scan_pending:
            self._library_scan_pending = False
            self.refresh()

    def _restore_library_cache(self):
        try:
            rows = json.loads(self._settings.value("libraryMetadataCache", "[]", str) or "[]")
        except (TypeError, ValueError):
            rows = []
        if not isinstance(rows, list):
            return
        # Missing files disappear on the background pass; filtering here avoids visibly stale rows.
        rows = [row for row in rows if isinstance(row, dict) and row.get("path") and Path(row["path"]).is_file()]
        if rows:
            self._apply_library_files(rows, persist_cache=False)

    def _apply_library_files(self, files, persist_cache=False):
        self._library_all = list(files)
        if persist_cache:
            self._settings.setValue("libraryMetadataCache", json.dumps(self._library_all, ensure_ascii=False, separators=(",", ":")))
        self._library_scanned = True
        QTimer.singleShot(0, lambda: self._mark_home_ready("library"))
        self._unify_playlists()
        files = self._library_all
        self._migrate_legacy_clicks(files)
        grouped = {}
        roots = self._library_roots()
        for item in files:
            if not item.get("fromFolder"):
                continue  # descargadas por MusicBox: no son una carpeta del usuario
            folder = self._folder_of(item["path"], roots)
            if folder is not None:
                grouped.setdefault(folder, []).append(item)
        self._folders = [{"name": name, "count": len(items),
                          "subtitle": i18n.tr("{n} canciones" if len(items) != 1 else "{n} canción", n=len(items)),
                          "thumbnail": next((row["thumbnail"] for row in items if row.get("thumbnail")), "")}
                         for name, items in sorted(grouped.items(), key=lambda pair: pair[0].casefold())]
        self.foldersChanged.emit()
        self.playlistsChanged.emit()
        self._apply_library_view()
        if self._search_results:
            for item in self._search_results:
                vid = item.get("id", "")
                self._mark_local(item, vid)
                item["favorite"] = bool(f"youtube:{vid}" in self._favorites or item.get("url", "") in self._favorites)
            self.searchResultsChanged.emit()
        self.discoveryChanged.emit()
        self._reconcile_auto_downloads()
        rows, _ = DownloadHistory().page(limit=40)
        self._history = [{
            "title": row.get("title", ""),
            "subtitle": " · ".join(filter(None, (row.get("artist", ""), row.get("format", "")))),
            "path": row.get("filename", ""),
        } for row in rows]
        self.historyChanged.emit()

    def _resolved_playlist(self, name):
        return self._resolve_playlist_keys(self._playlists.get(name, []))

    def _resolve_playlist_keys(self, keys):
        resolved = []
        by_path = {row.get("path"): row for row in self._library_all}
        id_rows = {vid: by_path[path] for path, vid in self._path_ids.items() if path in by_path}
        for k in self._visible_playlist_keys(keys, by_path, id_rows):
            vid = self._playlist_video_id(k)
            row = by_path.get(k) or id_rows.get(vid)
            meta = self._online_tracks.get(identity.entry_for(vid))
            if row is not None:
                item = dict(row)
                if vid and (meta or identity.portable_id(k, self._online_tracks)):
                    item.update(title=(meta or {}).get("title") or vid, artist=self._track_artist(meta or {}) or "YouTube",
                                duration=(meta or {}).get("duration") or 0)
                item["playlistKey"] = k
                resolved.append(item)
                continue
            if meta:
                meta = dict(meta)
                meta["title"] = meta.get("title") or vid
                self._mark_local(meta, vid)
                meta["favorite"] = self._is_fav(meta)
                meta["web"] = True
                meta["playlistKey"] = k
                resolved.append(meta)
            elif vid:
                resolved.append({
                    "id": vid,
                    "title": vid,
                    "artist": "YouTube",
                    "subtitle": "YouTube",
                    "url": f"https://www.youtube.com/watch?v={vid}",
                    "thumbnail": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
                    "web": True,
                    "downloaded": False,
                    "playlistKey": k
                })
        return resolved

    def _apply_library_view(self):
        rows = list(self._library_all)
        if self._library_playlist:
            rows = self._resolved_playlist(self._library_playlist)
        elif self._library_folder:
            roots = self._library_roots()
            rows = [row for row in rows if self._folder_of(row["path"], roots) == self._library_folder]
        else:
            signed_in = bool(getattr(self, "_user", {}).get("uid"))
            entries = [key for name in sorted(self._playlists) for key in self._playlists[name]
                       if not signed_in or identity.portable_id(key, self._online_tracks)]
            saved = self._resolve_playlist_keys(entries)
            if signed_in:
                rows = saved
            else:
                merged = {}
                for row in [*rows, *saved]:
                    merged.setdefault(self._canonical_key(row), row)
                rows = list(merged.values())
        artists = {}
        for row in rows if self._library_playlist else []:
            artist = self._track_artist(row)
            if artist:
                artists.setdefault(artist.casefold(), artist)
        self._library_artists = sorted(artists.values(), key=str.casefold)
        artist = getattr(self, "_library_artist", "").casefold()
        if not self._library_playlist:
            self._library_artist = ""
        elif artist:
            rows = [row for row in rows if self._track_artist(row).casefold() == artist]
        # El escaneo ya entrega el orden más reciente primero.
        query = self._library_query.casefold().strip()
        if query:
            rows = [row for row in rows if query in " ".join((row.get("title", ""), row.get("artist", ""),
                                                               row.get("album", ""))).casefold()]
        self._library = self._sorted_rows(rows)
        self.libraryChanged.emit()
        self.artistPhotosChanged.emit()

    @Slot(str)
    def setLibraryQuery(self, value):
        self._library_query = " ".join(value.split())
        self._apply_library_view()

    @Slot(str)
    def setLibraryFilter(self, value):
        self._library_filter = value if value in {"songs", "playlists", "folders"} else "songs"
        # Las pestañas abren la raíz de cada vista, sin filtros de la anterior.
        self._library_folder = ""
        self._library_playlist = ""
        self._library_artist = ""
        self._library_query = ""
        self._apply_library_view()

    @Slot(str)
    def setLibraryFolder(self, value):
        target = value.strip()
        if self._library_folder != target:
            self._library_artist = ""
        self._library_folder = target
        if self._library_folder:
            self._library_playlist = ""
        self._apply_library_view()

    @Slot()
    def clearRecentQueries(self):
        self._recent_queries = []
        activity = getattr(self, "_activity", {})
        self._apply_account_activity(dict(activity, queries={}, queriesClearedAt=int(time.time() * 1000)))
        self._settings.setValue("recentQueries", [])
        self._schedule_cloud_save()
        self.discoveryChanged.emit()
        self._schedule_cloud_save()

    @Slot(str)
    def scheduleSearch(self, query):
        self._search_timer.stop()
        self._search_generation += 1  # Invalidate results already queued on the GUI thread too.
        query = " ".join(query.split())
        self._pending_search_query = query
        if not query:
            self.clearSearch()
        elif len(query) >= 2 and not query.lower().startswith(("http://", "https://", "www.", "youtu.be/", "youtube.com/")):
            self._set_busy(True)
            self._search_timer.start()
        else:
            self._set_busy(False)

    @Slot(str)
    @Slot(str, bool)
    def search(self, query, remember=True):
        self._search_timer.stop()
        query = " ".join(query.split())
        if not query:
            self.clearSearch()
            return
        link = playlist_import.find(query)
        if link is not None:
            # Un enlace de playlist no se busca: se ofrece importarla completa.
            self.playlistLinkDetected.emit(link.url)
            return
        self._search_query = query
        if remember:
            self._recent_queries = [entry for entry in self._recent_queries if entry.casefold() != query.casefold()]
            self._recent_queries.insert(0, query)
            activity = getattr(self, "_activity", {})
            self._apply_account_activity(dict(activity, queries={**activity.get("queries", {}), query: int(time.time() * 1000)}))
            self._recent_queries = self._recent_queries[:8]
            self._settings.setValue("recentQueries", self._recent_queries)
            self.discoveryChanged.emit()
            self._schedule_cloud_save()
        self._search_generation += 1
        generation = self._search_generation
        kind = self.searchFilter
        self._search_continuation = ""
        self._search_loading_more = False
        self._set_busy(True)
        self._set_status(i18n.tr("Buscando en YouTube Music…"))

        def worker():
            results, error = [], ""
            try:
                results, token = self._search_catalog_page(query, kind)
                self._search_tokens[generation] = token
            except Exception as exc:
                error = str(exc).splitlines()[-1] if str(exc) else i18n.tr("No se pudo completar la búsqueda")
            if generation == self._search_generation:
                self._searchFinished.emit(results, error, generation)

        threading.Thread(target=worker, daemon=True).start()

    @Slot(object, str, int)
    def _apply_search(self, results, error, generation):
        if generation != self._search_generation:
            return
        if self.searchFilter == "artists":
            artists = [item for item in results if item.get("kind") == "artist"]
            results = [item for item in results if item.get("kind") != "artist"]
        else:
            artists = []
        for item in results:
            if item.get("kind") in ("artist", "album", "playlist"):
                continue
            vid = item.get("id", "")
            self._mark_local(item, vid)
            item["favorite"] = bool(f"youtube:{vid}" in self._favorites or item.get("url", "") in self._favorites)
        self._search_results = results
        self._search_artists = artists
        self._search_continuation = self._search_tokens.pop(generation, "")
        self.searchResultsChanged.emit()
        self._set_busy(False)
        self._set_status(error or i18n.tr("{n} resultados", n=len(results) + len(artists)))
        if error:
            query = self._recent_queries[0] if self._recent_queries else ""
            self._show_notice(i18n.tr("No se pudo completar la búsqueda. ") + error, (lambda: self.search(query)) if query else None)

    @Slot()
    def loadMoreSearch(self):
        """Scroll infinito: pide la página siguiente de la búsqueda con su token (una sola a la vez)."""
        if self._search_loading_more or not self._search_continuation or self._busy or not self._search_query:
            return
        generation, token = self._search_generation, self._search_continuation
        query, kind = self._search_query, self.searchFilter
        self._search_loading_more = True
        self.searchResultsChanged.emit()

        def worker():
            items, next_token, error = [], "", ""
            try:
                page = ytmusic.search_page(query, kind, token)
                items, next_token = page["items"], page["continuation"]
            except Exception as exc:
                error = str(exc).splitlines()[-1] if str(exc) else i18n.tr("No se pudo completar la búsqueda")
            if generation == self._search_generation:
                self._searchPageFinished.emit(items, next_token, error, generation)

        threading.Thread(target=worker, daemon=True, name="musicbox-search-page").start()

    @Slot(object, str, str, int)
    def _apply_search_page(self, items, next_token, error, generation):
        if generation != self._search_generation:
            return  # llegó tarde: ya hay otra búsqueda
        self._search_loading_more = False
        if error:
            self._set_status(i18n.tr("No se pudieron cargar más resultados."))
            self.searchResultsChanged.emit()  # el token se conserva: se reintenta al volver al final
            return
        known = {item.get("id") for item in self._search_results}
        fresh = []
        for item in items:
            vid = item.get("id", "")
            if not vid or vid in known:
                continue
            known.add(vid)
            if item.get("kind") not in ("artist", "album", "playlist"):
                self._mark_local(item, vid)
                item["favorite"] = bool(f"youtube:{vid}" in self._favorites or item.get("url", "") in self._favorites)
            fresh.append(item)
        self._search_results = self._search_results + fresh
        self._search_continuation = next_token if next_token != self._search_continuation else ""
        self.searchResultsChanged.emit()
        if not fresh and self._search_continuation:
            QTimer.singleShot(0, lambda: self.loadMoreSearch() if generation == self._search_generation else None)

    @Slot()
    def clearSearch(self):
        self._search_timer.stop()
        self._pending_search_query = ""
        self._search_generation += 1
        self._search_results = []
        self._search_artists = []
        self._search_query = ""
        self._search_continuation = ""
        self._search_loading_more = False
        self.searchResultsChanged.emit()
        self._set_busy(False)
        self._set_status(i18n.tr("Todo listo"))

    @Slot(result=str)
    def chooseDownloadFolder(self):
        selected = QFileDialog.getExistingDirectory(None, "Carpeta de descargas", str(self._download_dir()))
        return selected or ""

    @Slot(result=str)
    def chooseCookieFile(self):
        selected, _ = QFileDialog.getOpenFileName(None, "Cookies en formato Netscape", str(ROOT),
                                                   "Archivo de cookies (*.txt);;Todos los archivos (*)")
        return selected or ""

    @Slot(result=str)
    def clipboardText(self):
        return QApplication.clipboard().text().strip()

    @Slot(str, result=bool)
    def isPlaylistInput(self, value):
        lines = [line.strip() for line in value.splitlines() if line.strip()]
        if not lines:
            return False
        try:
            return all((part.hostname or "").lower() in
                       ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com")
                       and part.path.rstrip("/") == "/playlist" and "list" in parse_qs(part.query)
                       for part in map(urlsplit, lines))
        except ValueError:
            return False

    @Slot(str)
    def openFolder(self, value):
        try:
            folder = Path(value.strip() or self._download_dir()).expanduser().resolve()
            folder.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        except OSError as exc:
            self._download_status = i18n.tr("No se pudo abrir la carpeta")
            self._download_detail = str(exc)
            self.downloadStateChanged.emit()

    def _prepare_download(self, raw_urls, playlist, items, media_format, quality, destination, cookies):
        """Valida los datos y devuelve (configuración, mensaje de error)."""
        if quality == "Best available": quality = "Mejor disponible"
        try:
            urls = download_backend.parse_urls(raw_urls, playlist)
            selected_items = download_backend.validate_items(items) if playlist else ""
            if not destination.strip():
                raise ValueError(i18n.tr("Elige una carpeta de destino."))
            target = Path(destination.strip()).expanduser().resolve()
            target.mkdir(parents=True, exist_ok=True)
            ffmpeg = download_backend.find_ffmpeg()
            if not ffmpeg:
                raise ValueError(i18n.tr("No se encontró FFmpeg. Coloca ffmpeg.exe junto al programa o en PATH."))
            cookie_path = cookies.strip()
            if cookie_path and not Path(cookie_path).is_file():
                raise ValueError(i18n.tr("El archivo de cookies no existe."))
            return dict(urls=urls, playlist=playlist, items=selected_items, destination=str(target),
                        ffmpeg=ffmpeg, format=media_format, quality=quality, cookies=cookie_path,
                        history_path=str(DownloadHistory().path)), ""
        except (ValueError, OSError) as exc:
            return None, str(exc)

    @Slot(str, bool, str, str, str, str, str)
    def startDownload(self, raw_urls, playlist, items, media_format, quality, destination, cookies):
        """Descarga rápida (botón + y descargas automáticas): se pone en cola si ya hay una en curso."""
        if self._download_running:
            entry = (raw_urls, media_format, quality, destination, cookies)
            if not playlist and raw_urls.strip() and entry not in self._download_queue:
                self._download_queue.append(entry)
            return
        config, error = self._prepare_download(raw_urls, playlist, items, media_format, quality,
                                               destination or str(DEFAULT_DOWNLOAD_DIR), cookies)
        if error:
            self._download_status = i18n.tr("Revisa los datos")
            self._download_detail = error
            self.downloadStateChanged.emit()
            self._downloading_ids.clear()
            self.downloadingIdsChanged.emit()
            self._show_notice(error)
            return
        config["keep_filenames"] = True
        self._begin_download(config, from_page=False)

    @Slot(str, bool, str, str, str, str, str, result=str)
    def startDownloadFromPage(self, raw_urls, playlist, items, media_format, quality, destination, cookies):
        """Descarga iniciada desde la página de Descargas. Devuelve el error de validación, o vacío."""
        if self._download_running:
            return ""
        config, error = self._prepare_download(raw_urls, playlist, items, media_format, quality, destination, cookies)
        if error:
            return error
        self._begin_download(config, from_page=True)
        return ""

    def _begin_download(self, config, from_page):
        self._download_running = True
        self._download_from_page = from_page
        self._download_cancelled = False
        self._download_failed = False
        self._download_progress = 0
        self._download_indeterminate = True
        self._download_percent_text = "…"
        self._download_badge = "preparing"
        self._download_status = i18n.tr("Analizando enlaces…")
        self._download_detail = i18n.tr("Buscando los formatos disponibles.")
        self._download_files = []
        self._download_completed = 0
        self._download_error_count = 0
        self._download_had_summary = False
        self._download_log_lines = []
        self._append_download_log(i18n.tr("Destino: {t}\nFormato: {f} · {q}", t=config["destination"],
                                          f=config["format"], q=config["quality"]))
        self.downloadStateChanged.emit(); self.downloadFilesChanged.emit()
        threading.Thread(target=self._download_worker, args=(config,), daemon=True).start()

    def _download_worker(self, config):
        process = None
        try:
            flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
            process = subprocess.Popen(worker_command("--worker"),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, **flags)
            self._download_process = process
            process.stdin.write(json.dumps(config) + "\n"); process.stdin.close()
            if self._download_cancelled:
                download_backend.stop_process(process)
            for line in process.stdout:
                try:
                    event = json.loads(line)
                    if not isinstance(event, dict) or "event" not in event: raise ValueError
                except (ValueError, TypeError):
                    event = {"event": "log", "text": line.strip(), "level": "info"}
                self._downloadEvent.emit(event)
            process.wait()
        except Exception as exc:
            if not self._download_cancelled: self._downloadEvent.emit({"event": "log", "level": "error", "text": str(exc)})
        finally:
            self._download_process = None
            self._downloadEvent.emit({"event": "done", "cancelled": self._download_cancelled})

    @Slot(object)
    def _handle_download_event(self, event):
        kind = event.get("event")
        cancelling = self._download_cancelled
        if kind == "log":
            level = event.get("level", "info")
            if level == "error": self._download_error_count += 1
            self._append_download_log(event.get("text", ""), level)
        elif kind == "link" and not cancelling:
            link = urlsplit(event.get("url") or "")
            self._active_download_id = (link.path.strip("/") if link.hostname == "youtu.be"
                                        else parse_qs(link.query).get("v", [""])[0])
            self._download_status = i18n.tr("Analizando enlace {i} de {n}…", i=event.get("index"), n=event.get("count"))
            self._download_detail = i18n.tr("Consultando la información del enlace.")
            self._download_badge = "preparing"; self._download_percent_text = "…"
            self._download_indeterminate = True
        elif kind == "progress" and not cancelling:
            self._track_item_progress(event)
            total, downloaded = event.get("total"), event.get("downloaded", 0)
            if event.get("status") == "finished":
                self._download_status = i18n.tr("Preparando el archivo final…")
                self._download_detail = i18n.tr("Terminando la conversión o unión de pistas.")
                self._download_badge = "processing"; self._download_percent_text = "…"
                self._download_indeterminate = True
            else:
                self._download_status = event.get("title") or i18n.tr("Descargando…")
                self._download_badge = "downloading"
                if total:
                    self._download_progress = min(1.0, downloaded / total)
                    self._download_indeterminate = False
                    self._download_percent_text = f"{self._download_progress * 100:.0f}%"
                else:
                    self._download_indeterminate = True; self._download_percent_text = "…"
                parts = [f"{download_backend.human_bytes(downloaded)} / "
                         f"{download_backend.human_bytes(total) if total else '?'}"]
                if event.get("speed"): parts.append(download_backend.human_bytes(event["speed"]) + "/s")
                if event.get("eta") is not None:
                    eta = max(0, int(event["eta"]))
                    parts.append(i18n.tr("{m}:{s} restantes", m=eta // 60, s=f"{eta % 60:02d}"))
                if event.get("index"):
                    parts.append(i18n.tr("Archivo {i} de {n}", i=event["index"], n=event.get("count") or "?"))
                self._download_detail = " · ".join(parts)
        elif kind == "processing" and not cancelling:
            self._download_status = event.get("text", i18n.tr("Procesando archivo…"))
            self._download_badge = "processing"; self._download_percent_text = "…"
            self._download_indeterminate = True
        elif kind == "ready":
            filename = event.get("filename", "")
            self._download_completed = int(event.get("completed", self._download_completed + 1))
            path = Path(filename)
            self._download_files.append({"title": path.name, "subtitle": i18n.tr("Listo"), "path": filename,
                                         "format": path.suffix.lstrip(".").upper()})
            self.downloadFilesChanged.emit()
            self._append_download_log(i18n.tr("Listo: ") + filename, "ready")
            match = re.search(r"\[([A-Za-z0-9_-]{11})\]$", path.stem)
            if match:
                vid = match[1]
                if vid in self._auto_attempted:
                    self._auto_ready.add(vid)
                self._downloading_ids.discard(vid)
                self.downloadingIdsChanged.emit()
            timer = getattr(self, "_refresh_after_download", None)
            if timer is not None and not timer.isActive():
                timer.start()
        elif kind == "link_done":
            if self._active_download_id in self._downloading_ids:
                self._downloading_ids.discard(self._active_download_id)
                self.downloadingIdsChanged.emit()
            self._active_download_id = ""
        elif kind == "summary":
            self._download_completed = int(event.get("completed", 0))
            self._download_error_count = int(event.get("errors", 0))
            self._download_had_summary = True
        elif kind == "done":
            self._download_running = False; self._download_indeterminate = False
            self._active_download_id = ""
            cancelled = bool(event.get("cancelled"))
            if cancelled: self._download_queue.clear()
            queued = self._download_queue.pop(0) if self._download_queue else None
            if queued is None:
                self._downloading_ids.clear()
                self.downloadingIdsChanged.emit()
            self._download_failed = False
            if cancelled:
                self._download_status = i18n.tr("Descarga cancelada")
                self._download_detail = i18n.tr("Los archivos completos están guardados. Puedes volver a intentarlo.")
                self._download_percent_text = "—"; self._download_progress = 0
                self._download_badge = "cancelled"
            elif self._download_error_count or not self._download_had_summary:
                self._download_status = i18n.tr("El proceso terminó con errores · revisa el registro")
                self._download_detail = i18n.tr("Los archivos completados están guardados en la carpeta de destino.")
                self._download_percent_text = "—"; self._download_progress = 0
                self._download_badge = "errors"; self._download_failed = True
                if not self._download_from_page:
                    self._show_notice(i18n.tr("No se pudo completar la descarga. Revisa tu conexión e inténtalo otra vez."))
            else:
                self._download_status = i18n.tr("¡Descargas terminadas!")
                self._download_detail = i18n.tr("Abre un archivo con doble clic o visita la carpeta de destino.")
                self._download_percent_text = "100%"; self._download_progress = 1.0
                self._download_badge = "completed"
            self._append_download_log(self._download_status)
            self.refresh()
            if queued:
                self.downloadStateChanged.emit()
                self.startDownload(queued[0], False, "", queued[1], queued[2], queued[3], queued[4])
                return
        self.downloadStateChanged.emit()

    def _append_download_log(self, text, level="info"):
        if not text: return
        for line in str(text).splitlines() or [""]:
            self._download_log_lines.append({"text": line, "level": level})
        if len(self._download_log_lines) > 1200:
            self._download_log_lines = self._download_log_lines[-1000:]
        self.downloadLogChanged.emit()

    @Slot()
    def cancelDownload(self):
        if not self._download_running or self._download_cancelled: return
        self._download_cancelled = True
        self._download_status = i18n.tr("Cancelando la descarga…")
        self._download_badge = "cancelling"
        self.downloadStateChanged.emit()
        process = self._download_process
        if process is not None: threading.Thread(target=download_backend.stop_process, args=(process,), daemon=True).start()

    @Slot(str, str)
    def setDownloadMessage(self, status, detail):
        """Mensaje del panel de progreso cuando no hay una descarga en curso."""
        self._download_status, self._download_detail = status, detail
        self.downloadStateChanged.emit()

    @Slot(str, str)
    def appendDownloadLog(self, text, level="info"):
        self._append_download_log(text, level)

    @Slot()
    def pausePlayer(self):
        self._crossfade.cancel()
        self._play_when_ready = False
        if self._player.playbackState() == QMediaPlayer.PlayingState:
            self._player.pause()

    @Slot()
    def clearDownloadLog(self):
        self._download_log_lines = []; self.downloadLogChanged.emit()

    @Slot()
    def resetDownloadView(self):
        """Vuelve el panel de progreso a su estado de espera (no toca archivos ni historial)."""
        if self._download_running: return
        self._download_badge = "idle"
        self._download_percent_text = "—"
        self._download_progress = 0
        self._download_failed = False
        self._download_status = i18n.tr("Todo listo para empezar")
        self._download_detail = i18n.tr("El progreso de cada archivo aparecerá aquí.")
        self.downloadStateChanged.emit()

    @Slot("QVariantMap")
    def playTrack(self, track):
        item = dict(track or {})
        path = item.get("path", "")
        if not path or not Path(path).is_file(): return
        self._playback_origin = (self._library_playlist, self._library_folder)
        self._playback_failures = set()
        self._queue_artist = ""
        self._queue = list(self._library)
        self._queue_index = next((i for i, row in enumerate(self._queue) if row.get("path") == path), -1)
        if self._shuffle:
            self._shuffle_queue()
        self._start_local_track(item)

    @Slot("QVariantMap")
    def playLibraryTrack(self, track):
        """La cola es una copia de la vista (playlist, carpeta o artista) y admite canciones locales y online."""
        item = dict(track or {})
        key = item.get("path") or item.get("url")
        index = next((i for i, row in enumerate(self._library)
                      if (row.get("path") or row.get("url")) == key), -1)
        connect = getattr(self, "_connect", None)
        if connect and connect.is_controlling_remote():
            src_type = "playlist" if self._library_playlist else ("folder" if self._library_folder else "songs")
            src_name = self._library_playlist or self._library_folder or ""
            q = [self._connect_track_dict(r) for r in (list(self._library) if index >= 0 else [item])]
            if connect.play_track_on_remote(self._connect_track_dict(item), q, max(0, index), src_type, src_name):
                return
        if connect:
            connect.claim_local_playback()
        if index < 0:
            self.playOnline(track) if track.get("web") else self.playTrack(track)
            return
        self._playback_failures = set()
        self._playback_origin = (self._library_playlist, self._library_folder)
        self._reset_online_queue()
        self._queue_artist = self._library_artist
        self._queue, self._queue_index = list(self._library), index
        if self._shuffle:
            self._shuffle_queue(index)
        self._start_queue_track(item)

    def _start_queue_track(self, item):
        if item.get("path"):
            self._start_local_track(dict(item))
        else:
            # Keep the playlist queue; radio is appended only when this queue reaches its end.
            self._reset_online_queue()
            self._play_online(dict(item), autoplay=False)
            self._maybe_autoplay(item)

    def _start_local_track(self, item):
        if hasattr(self, "_crossfade"): self._crossfade.cancel()
        if self._video_local is not None and self._video_local.get("path") != item.get("path"):
            self._video_local, self._video_mode = None, False  # A different song: back to audio mode.
        self._sample_listening()
        self._listening_sample = None
        self._listening_started = False
        self._listening_elapsed = 0
        self._reset_online_queue()
        self._stream_generation += 1
        self._stream_resolving = False
        self._pending_seek = 0
        self._play_when_ready = True
        path = item.get("path", "")
        self._current = item
        self._recorded_source = ""
        self._player.setSource(QUrl.fromLocalFile(path))
        self._player.play(); self.playerChanged.emit()
        self._prefetch_timer.start()
        self._maybe_autoplay(item)

    def _playback_state_changed(self, state):
        if state == QMediaPlayer.PlayingState and not getattr(self, "_play_when_ready", True):
            self._player.pause()
            return
        if hasattr(self, "_listening_timer"):
            self._sample_listening()
        if getattr(self, "_connect", None):
            if state == QMediaPlayer.PlayingState:
                self._connect.claim_local_playback()
            self._connect.schedule_publish(120)
        self.playerChanged.emit()

    @Slot("QVariantMap")
    def playOnline(self, track):
        self.playOnlineList([track], 0)

    def _play_online(self, track, recovering=False, autoplay=True):
        if hasattr(self, "_crossfade"): self._crossfade.cancel()
        self._sample_listening()
        if not recovering:
            self._listening_sample = None
            self._listening_started = False
            self._listening_elapsed = 0
        item = dict(track or {})
        url = item.get("url", "")
        if not url: return
        if not recovering:
            item.pop("_retry_attempt", None)
            self._pending_seek = 0
            self._play_when_ready = True
        self._stream_generation += 1
        item["_stream_generation"] = self._stream_generation
        self._online_waiting = False
        self._stream_resolving = True
        self._player.stop()
        self._player.setSource(QUrl())
        self._current = item
        if not recovering:
            self._recorded_source = ""
        self._current.setdefault("artist", item.get("subtitle", "YouTube"))
        self._current.setdefault("album", "Streaming")
        # Al recuperar un corte solo sigue con autoplay si ya se estaba escuchando una cola online.
        if autoplay and (not recovering or self._online_queue):
            self._maybe_autoplay(item)
        self._set_status(i18n.tr("Preparando reproducción…"))
        self.playerChanged.emit()
        video = self._wants_video(item)
        # La copia precargada es solo audio: con video se pide el flujo con imagen.
        prefetched = None if video else self._prefetched.get(url)
        if prefetched and Path(prefetched).is_file():
            self._prefetched.move_to_end(url)
            self._streamReady.emit(item, prefetched)
            return
        cached = self._stream_cache.get(self._stream_key(url, video))
        if cached and time.monotonic() - cached[0] < 600:
            item.update(cached[2])
            self._streamReady.emit(item, cached[1])
            return
        def resolve():
            stream, error, use_video = "", "", video
            try:
                try:
                    # El audio usa la llamada de siempre; solo el video añade su opción.
                    info = self._resolve_video(item) if use_video else youtube_streams.resolve_stream(url, self._extract_info)
                    if use_video and not (info or {}).get("url"):
                        raise RuntimeError("No hay videoclip para esta pista")
                except Exception:
                    if not use_video:
                        raise
                    # Sin MP4 con sonido para este video: se vuelve al audio y la interfaz lo refleja.
                    item["_video_unavailable"] = True
                    use_video = False
                    info = youtube_streams.resolve_stream(url, self._extract_info)
                stream = info.get("url", "")
                if not use_video:
                    item.update(title=info.get("track") or info.get("title") or item.get("title"),
                                artist=info.get("artist") or info.get("uploader") or item.get("artist"),
                                album=info.get("album") or "Streaming")
                if stream:
                    self._stream_cache[self._stream_key(url, use_video)] = (time.monotonic(), stream, {
                        "title": item.get("title", ""), "artist": item.get("artist", ""),
                        "album": item.get("album", "Streaming")})
            except Exception as exc:
                error = str(exc).splitlines()[-1]
            try:
                self._streamReady.emit(item, stream or error)
            except RuntimeError:
                pass  # The window can close while the resolver is waiting on the network.
        threading.Thread(target=resolve, daemon=True).start()

    @staticmethod
    def _extract_info(options, url):
        import yt_dlp
        with yt_dlp.YoutubeDL(options) as ydl:
            return ydl.extract_info(url, download=False)

    @staticmethod
    def _download_audio(options, url):
        import yt_dlp
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
            return ydl.prepare_filename(info)

    def _play_from_cache(self, track):
        """Si el reproductor rechaza el enlace remoto, descarga el audio y lo reproduce localmente."""
        url = track.get("url", "")
        self._stream_resolving = True
        self.playerChanged.emit()
        self._set_status(i18n.tr("Preparando reproducción…"))
        def work():
            source = ""
            try:
                source = youtube_streams.download_to_cache(url, STREAM_CACHE_DIR, self._download_audio)
            except Exception as exc:
                source = str(exc).splitlines()[-1] if str(exc) else ""
            self._streamReady.emit(track, source)
        threading.Thread(target=work, daemon=True).start()

    @Slot(object, str)
    def _play_stream(self, track, source):
        if track.get("_stream_generation") != self._stream_generation:
            return
        if track.pop("_video_unavailable", False):
            self._no_video.add(track.get("id", ""))
            if self._video_local is not None:
                self.setVideoMode(False)
                return
            self._video_mode = False
            self.videoModeChanged.emit()
        self._stream_resolving = False
        if Path(source).is_file():
            self._current = dict(track)
            self._player.setSource(QUrl.fromLocalFile(source))
            if self._play_when_ready: self._player.play()
            self._set_status(i18n.tr("Reproduciendo"))
            self.playerChanged.emit()
            self._prefetch_timer.start()
            return
        if not source.startswith(("http://", "https://")):
            self._current = dict(track)
            self._recover_playback(source)
            return
        self._current = dict(track)
        self._player.setSource(QUrl(source))
        if self._play_when_ready: self._player.play()
        self._set_status(i18n.tr("Reproduciendo"))
        self.playerChanged.emit()
        self._prefetch_timer.start()

    def _prefetch_targets(self):
        online = self._online_queue_active()
        queue, index = (self._online_queue, self._online_index) if online else (self._queue, self._queue_index)
        return stream_prefetch.upcoming_streams(self._current, queue, index, self._repeat_mode)

    @Slot()
    def _prefetch_upcoming(self):
        if self._stream_resolving:
            return
        for url in self._prefetch_targets():
            path = self._prefetched.get(url)
            if path and Path(path).is_file():
                self._prefetched.move_to_end(url)
            elif url not in self._prefetching:
                self._prefetching.add(url)
                threading.Thread(target=self._prefetch_worker, args=(url,), daemon=True).start()

    def _prefetch_worker(self, url):
        """Deja el enlace resuelto al instante y, aparte, intenta la copia local para atascos."""
        try:
            info = youtube_streams.resolve_fast_audio(url)
        except Exception:
            info = None
        if info and info.get("url"):
            self._stream_cache[self._stream_key(url, False)] = (time.monotonic(), info["url"], {
                "title": info.get("title") or "", "artist": info.get("uploader") or "", "album": "Streaming"})
        path = ""
        try:
            path = youtube_streams.download_to_cache(url, STREAM_CACHE_DIR, self._download_audio)
        except Exception:
            path = ""
        try:
            self._prefetchReady.emit(url, path)
        except RuntimeError:
            pass  # The window can close before a prefetch completes.

    @Slot(str, str)
    def _store_prefetch(self, url, path):
        self._prefetching.discard(url)
        if not path:
            return
        self._prefetched[url] = path
        self._prefetched.move_to_end(url)
        keep = set(self._prefetch_targets())
        while len(self._prefetched) > stream_prefetch.PREFETCH_LIMIT:
            old = next((key for key in self._prefetched if key not in keep), None)
            if old is None:
                break
            self._forget_prefetch(old)
        self._use_prefetched_copy()

    def _forget_prefetch(self, url):
        path = self._prefetched.pop(url, None)
        if path and QUrl.fromLocalFile(path) != self._player.source():
            try:
                Path(path).unlink()
            except OSError:
                pass  # Abierto todavía: la limpieza por antigüedad lo quitará.

    def _use_prefetched_copy(self):
        """Si el stream de la canción actual se atascó, sigue desde la copia local en el mismo punto."""
        url = self._current.get("url", "")
        path = self._prefetched.get(url)
        if (not path or self._current.get("path") or self._stream_resolving or not Path(path).is_file()
                or self._player.source().isLocalFile() or self._player.source().isEmpty()
                or self._player.mediaStatus() != QMediaPlayer.StalledMedia):
            return False
        self._pending_seek = max(self._player.position(), self._pending_seek)
        self._player.setSource(QUrl.fromLocalFile(path))
        if self._play_when_ready: self._player.play()
        return True

    @Slot()
    def togglePlayback(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.toggle_remote_playback()
            return
        self._crossfade.cancel()
        if not self._current: return
        self._play_when_ready = not self.playing
        if self.playing: self._player.pause()
        elif self._player.source().isEmpty(): self._retry_queued_track(dict(self._current))
        else: self._player.play()
        if getattr(self, "_connect", None): self._connect.schedule_publish(120)

    @Slot(int)
    def seek(self, milliseconds):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.seek_remote(milliseconds)
            return
        if hasattr(self, "_crossfade"): self._crossfade.cancel()
        self._sample_listening()
        self._listening_sample = None
        self._player.setPosition(max(0, milliseconds))
        if getattr(self, "_connect", None): self._connect.schedule_publish(180)

    @Slot(float)
    def setVolume(self, value):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.set_remote_volume(value)
            return
        self._crossfade.cancel()
        self._audio.setVolume(max(0.0, min(1.0, value)))
        if value > 0 and self._audio.isMuted(): self._audio.setMuted(False)
        self._settings.setValue("volume", self._audio.volume())
        self._settings.setValue("muted", self._audio.isMuted()); self.playerChanged.emit()
        if getattr(self, "_connect", None): self._connect.schedule_publish(250)

    @Slot()
    def toggleMute(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.toggle_remote_mute()
            return
        self._crossfade.cancel()
        self._audio.setMuted(not self._audio.isMuted())
        self._settings.setValue("muted", self._audio.isMuted())
        self.playerChanged.emit()
        if getattr(self, "_connect", None): self._connect.schedule_publish(180)

    @Slot(int)
    def skip(self, direction):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.skip_remote(direction)
            return
        if hasattr(self, "_crossfade"): self._crossfade.cancel()
        if self._advance_online(1 if direction >= 0 else -1): return
        if not self._queue: return
        self._queue_index = (self._queue_index + (1 if direction >= 0 else -1)) % len(self._queue)
        self._start_queue_track(self._queue[self._queue_index])

    @Slot()
    def shuffleVisible(self):
        if not self._library: return
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            pool = [self._connect_track_dict(r) for r in self._library]
            start_idx = random.randrange(len(pool))
            src_type = "playlist" if self._library_playlist else ("folder" if self._library_folder else "songs")
            src_name = self._library_playlist or self._library_folder or ""
            if self._connect.play_track_on_remote(pool[start_idx], pool, start_idx, src_type, src_name, shuffle=True):
                return
        self._reset_online_queue()
        self._shuffle = True
        self._settings.setValue("shuffleOn", "true")
        self._queue_artist = self._library_artist
        self._queue = list(self._library)
        self._queue_original = list(self._queue)
        random.shuffle(self._queue)
        self._queue_index = 0
        self._start_queue_track(self._queue[0])

    def _shuffle_queue(self, current_index=None):
        """Mezcla la cola dejando la canción actual primera; recuerda el orden para poder volver."""
        self._queue_original = list(self._queue)
        current = self._queue_current_index() if current_index is None else current_index
        first = [self._queue[current]] if 0 <= current < len(self._queue) else []
        rest = [row for index, row in enumerate(self._queue) if index != current]
        random.shuffle(rest)
        self._queue = first + rest
        self._queue_index = 0 if first else -1

    def _restore_queue_order(self):
        paths = {row.get("path") or row.get("url") for row in self._queue}
        ordered = [row for row in self._queue_original if (row.get("path") or row.get("url")) in paths]
        known = {row.get("path") or row.get("url") for row in ordered}
        self._queue = ordered + [row for row in self._queue if (row.get("path") or row.get("url")) not in known]
        self._queue_original = []
        self._queue_index = self._queue_current_index() if self._queue else -1

    @Slot()
    def toggleShuffle(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.toggle_remote_shuffle()
            return
        self._shuffle = not self._shuffle
        self._settings.setValue("shuffleOn", "true" if self._shuffle else "false")
        if self._online_queue_active():
            current_id = self._current.get("id")
            if self._shuffle:
                self._online_original = list(self._online_queue)
                current = self._online_queue[self._online_index]
                rest = self._online_queue[:self._online_index] + self._online_queue[self._online_index + 1:]
                random.shuffle(rest)
                self._online_queue = [current] + rest
            else:
                by_id = {row.get("id"): row for row in self._online_queue}
                ordered = [by_id.pop(row.get("id")) for row in self._online_original if row.get("id") in by_id]
                self._online_queue = ordered + list(by_id.values())
                self._online_original = []
            self._online_index = next(i for i, row in enumerate(self._online_queue) if row.get("id") == current_id)
        elif self._queue:
            self._shuffle_queue() if self._shuffle else self._restore_queue_order()
        self.playerChanged.emit()
        if getattr(self, "_connect", None): self._connect.schedule_publish(180)

    @Slot()
    def cycleRepeat(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.cycle_remote_repeat()
            return
        self._repeat_mode = (self._repeat_mode + 1) % 3
        self._settings.setValue("repeatMode", self._repeat_mode)
        self.playerChanged.emit()
        if getattr(self, "_connect", None): self._connect.schedule_publish(180)

    def _queue_current_index(self):
        key = self._current.get("path") or self._current.get("url")
        return next((i for i, row in enumerate(self._queue)
                     if (row.get("path") or row.get("url")) == key), self._queue_index)

    @Slot(int, int)
    def moveQueueItem(self, source, target):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.move_remote_queue(source, target)
            return
        if self._online_queue_active():
            if 0 <= source < len(self._online_queue) and 0 <= target < len(self._online_queue):
                current = self._online_queue[self._online_index]
                self._online_queue.insert(target, self._online_queue.pop(source))
                self._online_index = self._online_queue.index(current)
                self.playerChanged.emit()
                if getattr(self, "_connect", None): self._connect.schedule_publish(250)
            return
        count = len(self._queue)
        if not (0 <= source < count and 0 <= target < count) or source == target:
            return
        self._queue.insert(target, self._queue.pop(source))
        self._queue_index = self._queue_current_index()
        self.playerChanged.emit()
        if getattr(self, "_connect", None): self._connect.schedule_publish(250)

    @Slot(int)
    def removeQueueItem(self, index):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.remove_remote_queue(index)
            return
        if self._online_queue_active():
            if 0 <= index < len(self._online_queue) and index != self._online_index:
                current = self._online_queue[self._online_index]
                del self._online_queue[index]
                self._online_index = self._online_queue.index(current)
                self.playerChanged.emit()
                if getattr(self, "_connect", None): self._connect.schedule_publish(250)
            return
        if not (0 <= index < len(self._queue)) or index == self._queue_index:
            return
        del self._queue[index]
        self._queue_index = self._queue_current_index()
        self.playerChanged.emit()
        if getattr(self, "_connect", None): self._connect.schedule_publish(250)

    @Slot()
    def clearQueue(self):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.clear_remote_queue()
            return
        if self._online_queue_active():
            current = self._online_queue[self._online_index]
            self._reset_online_queue()
            self._online_queue, self._online_index = [current], 0
            self._autoplay_tried = current.get("id", "")
            self.playerChanged.emit()
            if getattr(self, "_connect", None): self._connect.schedule_publish(250)
            return
        if 0 <= self._queue_index < len(self._queue):
            self._queue = [self._queue[self._queue_index]]
            self._queue_index = 0
        else:
            self._queue = []
            self._queue_index = -1
        self.playerChanged.emit()
        if getattr(self, "_connect", None): self._connect.schedule_publish(250)

    def _enqueue(self, track, after_current):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.enqueue_remote(self._connect_track_dict(dict(track or {})), after_current)
            return
        item = dict(track or {})
        path = item.get("path", "")
        if not path or not Path(path).is_file():
            return
        if not self._current:
            self._queue = [item]
            self._queue_index = 0
            self._start_local_track(item)
            return
        self._queue = [row for row in self._queue if row.get("path") != path or row.get("path") == self._current.get("path")]
        current = self._queue_current_index()
        position = current + 1 if after_current else len(self._queue)
        self._queue.insert(max(0, min(position, len(self._queue))), item)
        self._queue_index = self._queue_current_index()
        self.playerChanged.emit()
        if getattr(self, "_connect", None): self._connect.schedule_publish(250)

    @Slot("QVariantMap")
    def playNextTrack(self, track):
        self._enqueue(track, True)

    @Slot("QVariantMap")
    def addToQueue(self, track):
        self._enqueue(track, False)

    @Slot(int)
    def playQueueIndex(self, index):
        if getattr(self, "_connect", None) and self._connect.is_controlling_remote():
            self._connect.play_remote_queue_index(index)
            return
        self._playback_failures = set()
        if self._online_queue_active():
            if 0 <= index < len(self._online_queue):
                self._online_index = index
                self._play_online(self._online_queue[index])
            return
        if 0 <= index < len(self._queue):
            self._queue_index = index
            self._start_queue_track(self._queue[index])

    @Slot("QVariantMap")
    def toggleFavoriteFor(self, track):
        self._toggle_favorite_item(dict(track or {}))


    def _toggle_favorite_item(self, item):
        key = self._canonical_key(item)
        if not key: return
        keys = self._track_keys(item)
        if keys & self._favorites:
            self._favorites -= keys
            for stale in keys:
                self._online_favorites_meta.pop(stale, None)
        else:
            self._favorites.add(key)
            self._remember_online(item)
            if "Favoritos" in self._auto_download_playlists and (item.get("url") or self._id_of(item)):
                self._reconcile_auto_downloads()
        self._playlists["Favoritos"] = [k for k in self._playlists.get("Favoritos", []) if k in self._favorites]
        self._save_playlists()
        self.playlistsChanged.emit()
        self._settings.setValue("favorites", list(self._favorites))
        if self._user:
            self._settings.setValue("favorites/" + self._user.get("uid", ""), list(self._favorites))
        self._library_all = [dict(it, favorite=self._is_fav(it)) for it in self._library_all]
        self._search_results = [dict(it, favorite=self._is_fav(it)) for it in self._search_results]
        self._apply_library_view()
        self.searchResultsChanged.emit()
        self.playerChanged.emit()
        self.discoveryChanged.emit()
        self._schedule_cloud_save()

    @Slot(str)
    def showInFolder(self, path):
        target = Path(path)
        if not target.exists(): return
        if os.name == "nt": subprocess.Popen(["explorer", "/select,", str(target)])
        else: QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.parent)))

    @Slot()
    def toggleFavorite(self):
        track = self.currentTrack
        if not track: return
        self._toggle_favorite_item(track)


    @Slot()
    def _media_status(self):
        self._resume_recovered_track()
        self.playerChanged.emit()
        if getattr(self, "_stream_resolving", False) or not getattr(self, "_play_when_ready", True): return
        if self._player.mediaStatus() == QMediaPlayer.StalledMedia and hasattr(self, "_prefetched"):
            self._use_prefetched_copy()
            return
        if self._player.mediaStatus() != QMediaPlayer.EndOfMedia: return
        if self._repeat_mode == 2 and self._current:
            self._sample_listening()
            self._listening_sample = None
            self._listening_started = False
            self._listening_elapsed = 0
            self._player.setPosition(0); self._player.play()
        elif self._advance_online(1):
            return
        elif self._repeat_mode == 1 or self._queue_index + 1 < len(self._queue):
            self.skip(1)
        elif self.autoplay:
            self._maybe_autoplay(self._current)
            self._online_waiting = self._autoplay_loading

    @Slot(str)
    def openPath(self, value):
        if value:
            target = Path(value)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    @Slot(str)
    def openUrl(self, value):
        if value:
            QDesktopServices.openUrl(QUrl(value))

    @Slot()
    def openClassicTools(self):
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        subprocess.Popen(worker_command("--classic"), cwd=ROOT, creationflags=flags)


def explicit_app_user_model_id(frozen=None, platform_name=None):
    """Identificador de barra de tareas que se fuerza al proceso, o vacío si no hace falta.

    Desde Python evita que Windows agrupe la ventana bajo python.exe. El MusicBox.exe instalado no lo
    fuerza: los accesos directos del instalador (y el icono anclado) se identifican por el propio .exe y,
    si el proceso declarara otro identificador, Windows abriría la ventana en un botón aparte sin icono.
    """
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    platform_name = os.name if platform_name is None else platform_name
    return "MusicBox.Desktop" if platform_name == "nt" and not frozen else ""


UI_SWITCH_INTERVAL = 0.0002


def keep_interface_responsive():
    """Reparte el GIL en turnos cortos para que la interfaz no quede «No responde».

    QML llama a Python en cada propiedad que dibuja (decenas o cientos por fotograma). Si un hilo de fondo
    está ocupado —yt-dlp resolviendo un vídeo, una descarga o una precarga—, cada una de esas llamadas espera
    el turno por defecto de 5 ms: con dos o tres hilos así, pulsar el vídeo bloqueaba la ventana más de
    10 segundos. Con turnos de 0,2 ms la misma situación queda por debajo de un segundo.
    """
    sys.setswitchinterval(UI_SWITCH_INTERVAL)


def main():
    if "--version" in sys.argv:
        print(f"MusicBox {__version__}")
        return 0
    if any(flag in sys.argv for flag in ("--worker", "--audio-worker", "--player-worker", "--songs-worker", "--classic")):
        return download_backend.run_cli()
    keep_interface_responsive()
    app_id = explicit_app_user_model_id()
    if app_id:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    QQuickStyle.setStyle("Material")
    app = QApplication(sys.argv)
    app.setApplicationName("MusicBox")
    app.setOrganizationName("MusicBox")
    icon = CODE_DIR / "assets" / "logo_app.ico"
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    engine = QQmlApplicationEngine()
    smoke_directory = None
    if "--smoke-test" in sys.argv:
        import tempfile
        smoke_directory = tempfile.TemporaryDirectory(prefix="musicbox-smoke-")
        smoke_settings = QSettings(str(Path(smoke_directory.name) / "settings.ini"), QSettings.IniFormat)
        bridge = MusicBoxBridge(settings=smoke_settings, load_startup=False)
    else:
        bridge = MusicBoxBridge()
    app.aboutToQuit.connect(bridge.flushListening)
    translator = i18n.Translator(app)
    app.installTranslator(translator)
    bridge.attach_engine(engine)
    engine.rootContext().setContextProperty("musicbox", bridge)
    downloads = DownloadsController(bridge)
    bridge.downloads = downloads
    engine.rootContext().setContextProperty("downloads", downloads)
    engine.addImageProvider("importer", ImporterImageProvider(downloads.importer))
    engine.load(QUrl.fromLocalFile(str(CODE_DIR / "ui" / "Main.qml")))
    if not engine.rootObjects():
        return 1
    if smoke_directory is not None:
        QTimer.singleShot(1200, app.quit)
    result = app.exec()
    if smoke_directory is not None:
        bridge._listening_timer.stop()
        bridge._device_timer.stop()
        engine.deleteLater()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        bridge._settings.sync()
        smoke_directory.cleanup()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
