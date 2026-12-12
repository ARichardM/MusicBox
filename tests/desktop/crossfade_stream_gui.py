"""Prueba visual con la ventana real de MusicBox: streaming y crossfade, con capturas.

Uso: python tests/desktop/crossfade_stream_gui.py <id1> <id2> <carpeta_de_salida> [segundos]
"""
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/desktop"))
from PySide6.QtCore import QEventLoop, QSettings, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication

import i18n
import musicbox_desktop as module


def run(ids, output, seconds=5):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    module.keep_interface_responsive()
    QQuickStyle.setStyle("Material")
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("MusicBox")
    icon = module.CODE_DIR / "assets" / "logo_app.ico"
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    shots = []

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
        settings.setValue("muted", True)
        settings.setValue("repeatMode", 0)
        with patch.object(module, "ROOT", Path(directory)), \
                patch.object(module, "STREAM_CACHE_DIR", Path(directory) / "cache"), \
                patch.object(module.MusicBoxBridge, "_maybe_autoplay"), \
                patch.object(module.MusicBoxBridge, "refresh"), \
                patch.object(module.MusicBoxBridge, "checkForUpdate"), \
                patch.object(module.MusicBoxBridge, "refreshForYou"):
            bridge = module.MusicBoxBridge(settings=settings, load_startup=False)
            bridge._user = {"uid": "verificacion-local", "displayName": "Verificación"}
            bridge.authChanged.emit()
            engine = QQmlApplicationEngine()
            translator = i18n.Translator(app)
            app.installTranslator(translator)
            bridge.attach_engine(engine)
            engine.rootContext().setContextProperty("musicbox", bridge)
            downloads = module.DownloadsController(bridge)
            bridge.downloads = downloads
            engine.rootContext().setContextProperty("downloads", downloads)
            engine.addImageProvider("importer", module.ImporterImageProvider(downloads.importer))
            engine.load(QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "Main.qml")))
            window = engine.rootObjects()[0]
            window.setWidth(1280)
            window.setHeight(820)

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

            def settle(seconds):
                deadline = time.monotonic() + seconds
                while time.monotonic() < deadline:
                    pump()
                    time.sleep(.02)

            def shot(name):
                pump()
                image = window.grabWindow()
                path = output / name
                image.save(str(path))
                shots.append(str(path))

            bridge.setCrossfadeSeconds(seconds)
            tracks = [{"id": identifier, "title": identifier,
                       "url": "https://www.youtube.com/watch?v=" + identifier} for identifier in ids]
            try:
                settle(3)  # La pantalla de carga tapa la interfaz los primeros segundos.
                bridge.playOnlineList(tracks, 0)
                assert wait(lambda: bridge.playing and bridge._player.position() > 500), (
                    "El streaming no arrancó: %s / %s" % (bridge._status, bridge._notice))
                window.setProperty("expanded", True)
                settle(.8)
                shot("1_sonando.png")
                assert wait(lambda: bridge._stream_ready_for(tracks[1]), 30), "La siguiente no se resolvió"
                bridge.seek(max(0, bridge._player.duration() - (seconds + 1500)))
                assert wait(lambda: bridge._crossfade.outgoing is not None, 15), "El crossfade no arrancó"
                settle(.5)
                shot("2_crossfade.png")
                assert wait(lambda: (bridge.currentTrack or {}).get("id") == ids[1], 20), (
                    "No avanzó a la segunda: %s" % (bridge._current or {}).get("title"))
                settle(1.2)
                shot("3_siguiente.png")
                print("Crossfade visual completado: %s -> %s" % (ids[0], ids[1]), flush=True)
            finally:
                bridge._crossfade.cancel()
                bridge._player.stop()
                for timer in (bridge._listening_timer, bridge._device_timer,
                              bridge._playback_session_timer, bridge._prefetch_timer):
                    timer.stop()
                engine.deleteLater()
    return shots


if __name__ == "__main__":
    assert len(sys.argv) >= 4, "Uso: <id1> <id2> <carpeta> [segundos]"
    print("\n".join(run(sys.argv[1:3], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 5)))
