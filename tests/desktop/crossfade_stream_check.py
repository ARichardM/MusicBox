"""Prueba optativa con red real: crossfade entre dos pistas de YouTube sin pausas ni cortes.

Uso: PYTHONPATH=apps/desktop python tests/desktop/crossfade_stream_check.py <id1> <id2> [segundos]
Imprime un JSON con tiempos de resolución, precarga y la transición completa.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps/desktop"))
from PySide6.QtCore import QEventLoop, QSettings
from PySide6.QtWidgets import QApplication

import musicbox_desktop as module

app = QApplication.instance() or QApplication([])


def run(ids, seconds):
    report = {"tracks": ids, "crossfade_seconds": seconds}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
        settings.setValue("muted", True)
        settings.setValue("repeatMode", 0)
        with patch.object(module, "ROOT", Path(directory)), \
                patch.object(module, "STREAM_CACHE_DIR", Path(directory) / "cache"), \
                patch.object(module, "FirebaseDesktopClient",
                             return_value=SimpleNamespace(refresh_token="", configured=False)), \
                patch.object(module.MusicBoxBridge, "_maybe_autoplay"), \
                patch.object(module.MusicBoxBridge, "refresh"), \
                patch.object(module.MusicBoxBridge, "checkForUpdate"), \
                patch.object(module.MusicBoxBridge, "refreshForYou"):
            bridge = module.MusicBoxBridge(settings=settings, load_startup=False)
            original = module.youtube_streams.resolve_stream
            original_fast = module.youtube_streams.resolve_fast_audio
            resolves, fasts = [], []

            def timed(url, *args, **kwargs):
                begin = time.monotonic()
                try:
                    return original(url, *args, **kwargs)
                finally:
                    resolves.append(round((time.monotonic() - begin) * 1000))

            def timed_fast(url, *args, **kwargs):
                begin = time.monotonic()
                try:
                    return original_fast(url, *args, **kwargs)
                finally:
                    fasts.append(round((time.monotonic() - begin) * 1000))

            def pump():
                app.processEvents(QEventLoop.AllEvents, 10)

            def wait(condition, timeout=45):
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    pump()
                    if condition():
                        return True
                    time.sleep(.02)
                return False

            tracks = [{"id": identifier, "title": identifier,
                       "url": "https://www.youtube.com/watch?v=" + identifier} for identifier in ids]
            bridge._online_queue, bridge._online_index = tracks, 0
            bridge.setCrossfadeSeconds(seconds)
            with patch.object(module.youtube_streams, "resolve_stream", timed), \
                    patch.object(module.youtube_streams, "resolve_fast_audio", timed_fast):
                try:
                    begin = time.monotonic()
                    bridge._play_online(tracks[0])
                    assert wait(lambda: bridge.playing and bridge._player.position() > 200), (
                        "El primer audio no arrancó: %s / %s" % (bridge._status, bridge._notice))
                    report["first_audio_ms"] = round((time.monotonic() - begin) * 1000)
                    report["duration_ms"] = bridge._player.duration()
                    assert wait(lambda: bridge._stream_ready_for(tracks[1])), (
                        "La siguiente pista no quedó resuelta: %s" % bridge._prefetched)
                    report["next_ready_ms"] = round((time.monotonic() - begin) * 1000)
                    deadline = time.monotonic() + 25
                    while time.monotonic() < deadline:
                        cached = bridge._prefetched.get(tracks[1]["url"])
                        if cached and Path(cached).is_file():
                            report["prefetch_file_ms"] = round((time.monotonic() - begin) * 1000)
                            report["prefetched_bytes"] = Path(cached).stat().st_size
                            break
                        pump()
                        time.sleep(.05)
                    report.setdefault("prefetch_file_ms", None)
                    bridge.seek(max(0, bridge._player.duration() - (seconds + 1500)))
                    events = []
                    deadline = time.monotonic() + seconds + 12
                    while time.monotonic() < deadline:
                        fade = bridge._crossfade
                        events.append({
                            "t": round(time.monotonic() - begin, 3),
                            "fading": fade.outgoing is not None,
                            "out": round(fade.output.volume(), 3) if fade.outgoing is not None else None,
                            "in": round(bridge._audio.volume(), 3),
                            "in_pos": bridge._player.position(),
                            "playing": bridge.playing,
                            "local": bridge._player.source().isLocalFile(),
                            "track": (bridge._current or {}).get("title", ""),
                        })
                        if fade.outgoing is None and events and events[-1]["track"] == ids[1] \
                                and bridge._player.position() > seconds * 1000:
                            break
                        pump()
                        time.sleep(.02)
                finally:
                    bridge._crossfade.cancel()
                    bridge._player.stop()
                    for timer in (bridge._listening_timer, bridge._device_timer,
                                  bridge._playback_session_timer, bridge._prefetch_timer):
                        timer.stop()
                    wait(lambda: not bridge._prefetching, 20)

    fade_rows = [row for row in events if row["fading"]]
    report["resolve_ms"] = resolves
    report["fast_resolve_ms"] = fasts
    report["fade_samples"] = len(fade_rows)
    if fade_rows:
        report["fade_started_after_ms"] = round((fade_rows[0]["t"] - events[0]["t"]) * 1000)
        audible = [row for row in fade_rows if row["in_pos"] > 0]
        report["incoming_audio_delay_ms"] = round((audible[0]["t"] - fade_rows[0]["t"]) * 1000) if audible else None
        report["incoming_started"] = bool(audible)
        report["crossed"] = any(row["out"] > .1 and row["in"] > .1 for row in fade_rows)
        # Hueco audible: la que sale ya terminó (o está a 0) y la que entra todavía no suena.
        gaps, silent_since = [], None
        for row in events:
            audible_now = (row["out"] or 0) > .01 or (row["in"] > .01 and row["in_pos"] > 0)
            if audible_now:
                if silent_since is not None:
                    gaps.append(round((row["t"] - silent_since) * 1000))
                    silent_since = None
            elif silent_since is None and row["t"] > fade_rows[0]["t"]:
                silent_since = row["t"]
        report["audible_gaps_ms"] = gaps
        report["max_silence_ms"] = max(gaps) if gaps else 0
        report["outgoing_ended_first"] = bool(audible and fade_rows[-1]["t"] < audible[0]["t"])
    report["tracks_advanced"] = (bridge._current or {}).get("title") == ids[1]
    return report


if __name__ == "__main__":
    assert len(sys.argv) >= 3, "Faltan los dos ids de YouTube"
    print(json.dumps(run(sys.argv[1:3], int(sys.argv[3]) if len(sys.argv) > 3 else 5), indent=2))
