"""Controlador de «Canciones similares»: la radio de YouTube Music a partir de una canción, lista para escuchar."""

from __future__ import annotations

import threading

from PySide6.QtCore import Property, QObject, Signal, Slot

import i18n
import ytmusic


class RelatedController(QObject):
    changed = Signal()
    _found = Signal(object, str, int)

    def __init__(self, bridge, finder=ytmusic.related, parent=None):
        super().__init__(parent)
        self._bridge = bridge
        self._finder = finder
        self._state = "idle"          # idle, loading, ready, empty, error
        self._track = {}
        self._results = []
        self._error = ""
        self._generation = 0
        self._found.connect(self._apply)

    @Property(str, notify=changed)
    def state(self):
        return self._state

    @Property("QVariantMap", notify=changed)
    def track(self):
        return self._track

    @Property("QVariantList", notify=changed)
    def results(self):
        return self._results

    @Property(str, notify=changed)
    def error(self):
        return self._error

    @Slot("QVariantMap")
    def load(self, track):
        self._track = dict(track or {})
        self._results, self._error = [], ""
        self._generation += 1
        generation = self._generation
        self._state = "loading"
        self.changed.emit()
        video_id = self._bridge.trackVideoId(self._track)

        def worker():
            if not video_id:
                self._found.emit([], "", generation)
                return
            try:
                self._found.emit(self._finder(video_id, 15), "", generation)
            except Exception as error:
                self._found.emit([], str(error) or error.__class__.__name__, generation)

        threading.Thread(target=worker, daemon=True).start()

    @Slot(object, str, int)
    def _apply(self, results, error, generation):
        if generation != self._generation:
            return
        self._results = [dict(item) for item in (results or []) if dict(item).get("kind") != "video"]
        self._error = error
        self._state = "error" if error else ("ready" if self._results else "empty")
        self.changed.emit()

    @Slot()
    def reset(self):
        self._generation += 1
        self._state, self._results, self._track, self._error = "idle", [], {}, ""
        self.changed.emit()

    @Slot("QVariantMap", result=str)
    def detail(self, item):
        """«Artista · 3:45» para una fila de resultados."""
        artist = str(item.get("artist") or item.get("channel") or item.get("subtitle") or "").split(" · ")[0]
        seconds = int(item.get("duration") or 0)
        clock = f"{seconds // 60}:{seconds % 60:02d}" if seconds > 0 else ""
        return " · ".join(part for part in (artist, clock) if part)

    @Slot(result=str)
    def emptyText(self):
        return i18n.tr("No encontramos canciones similares a esta.")
