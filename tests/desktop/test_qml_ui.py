"""Carga real de QML y paneles de cola/estadísticas con datos y preferencias aislados."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QPoint, QPointF, QSettings, QUrl, QMetaObject, Qt, Q_ARG
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtGui import QFont, QFontDatabase, QImage, QColor
from PySide6.QtWidgets import QApplication
import i18n
import musicbox_desktop as module
from downloads_controller import DownloadsController
from importer_controller import ImporterImageProvider

APP = QApplication.instance() or QApplication([])


class QmlUiTests(unittest.TestCase):
    def setUp(self):
        # Los textos esperados están en español: el idioma «auto» no debe depender del equipo que ejecuta las pruebas.
        original = i18n.resolve
        patcher = patch.object(i18n, "resolve", lambda setting: "es" if setting == "auto" else original(setting))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(i18n.set_language, "es")

    def window_for(self, bridge):
        QQuickStyle.setStyle("Material")
        if os.environ.get("MUSICBOX_UI_PREVIEW_DIR"):
            for filename in ("segoeui.ttf", "segoeuib.ttf", "consola.ttf"):
                QFontDatabase.addApplicationFont(str(Path("C:/Windows/Fonts") / filename))
            APP.setFont(QFont("Segoe UI", 10))
        engine = QQmlApplicationEngine()
        errors = []
        engine.warnings.connect(lambda warnings: errors.extend(warning.toString() for warning in warnings))
        bridge.attach_engine(engine)
        engine.rootContext().setContextProperty("musicbox", bridge)
        downloads = bridge.downloads = DownloadsController(bridge)
        engine.rootContext().setContextProperty("downloads", downloads)
        engine.addImageProvider("importer", ImporterImageProvider(downloads.importer))
        engine.load(QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "Main.qml")))
        self.assertTrue(engine.rootObjects(), "\n".join(errors))
        window = engine.rootObjects()[0]
        window.setProperty("splashVisible", False)
        self.assertTrue(QTest.qWaitForWindowExposed(window))
        window.requestActivate()
        for timer in (bridge._listening_timer, bridge._device_timer, bridge._playback_session_timer):
            timer.stop()
        return engine, window, errors

    def test_move_picker_click_commits_once_then_closes_and_keeps_the_playback_source(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
            with patch.object(module, "FirebaseDesktopClient", return_value=SimpleNamespace(refresh_token="", configured=False)):
                bridge = module.MusicBoxBridge(settings=settings, load_startup=False)
            bridge._user = {"uid": "test-only"}
            bridge._schedule_cloud_save = lambda: None
            bridge._playback_origin = ("Origen", "")
            track = Path(directory) / "Canción.mp3"
            track.touch()
            existing = Path(directory) / "Ya guardada.mp3"
            existing.touch()
            cover = QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "icons" / "music.svg")).toString()
            bridge._library_all = [
                {"path": str(track), "title": "Canción", "thumbnail": cover},
                {"path": str(existing), "title": "Ya guardada", "thumbnail": cover},
            ]
            bridge._playlists.update(Origen=[str(track)], Destino=[str(existing)])
            bridge._save_playlists()
            bridge._library_playlist = "Origen"
            bridge._apply_library_view()
            engine, window, errors = self.window_for(bridge)
            try:
                window.setProperty("libraryPlaylist", "Origen")
                window.setProperty("libraryFilter", "playlists")
                window.setProperty("page", 1)
                QTest.qWait(500)

                def center(item):
                    return item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()

                icon = window.findChild(QObject, "sidebarNewPlaylistIcon")
                button = window.findChild(QObject, "sidebarNewPlaylistButton")
                self.assertGreater(button.width(), 44)
                self.assertAlmostEqual(center(icon).y(), center(button).y(), delta=1)
                window.setWidth(900)
                QTest.qWait(300)
                self.assertEqual(button.width(), 44)
                self.assertEqual(center(icon), center(button))

                rows = window.findChild(QObject, "libraryList")
                row = rows.property("currentItem")
                self.assertIsNotNone(row)
                more = row.findChild(QObject, "trackMoreButton")
                QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center(more))
                QTest.qWait(260)
                action = row.findChild(QObject, "moveTrackAction")
                self.assertTrue(action.isVisible())
                QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center(action))
                QTest.qWait(310)
                picker = window.findChild(QObject, "addToPlaylistDialog")
                self.assertTrue(picker.property("opened"))

                def descendants(item):
                    yield item
                    for child in item.childItems():
                        yield from descendants(child)

                choices = {item.property("text"): item for item in descendants(picker.property("contentItem"))
                           if item.objectName() == "playlistPickerRow"}
                self.assertEqual(set(choices), {"Favoritos", "Destino"})
                artwork = choices["Destino"].findChild(QObject, "playlistPickerCover")
                self.assertEqual(artwork.property("source"), QUrl(cover))
                if preview_dir := os.environ.get("MUSICBOX_UI_PREVIEW_DIR"):
                    self.assertTrue(window.grabWindow().save(str(Path(preview_dir) / "desktop-move-picker.png")))
                notices = []
                bridge.noticeChanged.connect(lambda: notices.append(bridge.notice.get("text")))
                with patch.object(bridge, "_schedule_cloud_save") as save_cloud:
                    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center(choices["Destino"]))
                    QTest.qWait(350)
                    save_cloud.assert_called_once()
                self.assertFalse(picker.property("visible"))
                persisted = json.loads(QSettings(settings.fileName(), QSettings.IniFormat).value("playlistsData"))
                self.assertEqual(persisted["Origen"], [])
                self.assertEqual(persisted["Destino"], [str(existing), str(track)])
                self.assertEqual(notices, ["Movida a «Destino»"])
                self.assertEqual(bridge.playbackSourceName, "Origen")
                self.assertFalse(errors, "\n".join(errors))
            finally:
                window.close()
                engine.deleteLater()
                APP.processEvents()

    def test_wide_qr_appears_after_restore_failure_and_recovers_after_google_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
            cloud = SimpleNamespace(refresh_token="synthetic", configured=True, sign_in=lambda: None,
                                    load_state=lambda: {})
            with patch.object(module, "FirebaseDesktopClient", return_value=cloud):
                bridge = module.MusicBoxBridge(settings=settings, load_startup=False)
            finished = threading.Event()
            svg = '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32"/></svg>'
            tickets = [{"code": code, "poll_token": "test-token", "qr_svg": svg, "expires_in": 120}
                       for code in ("FIRST1", "SECOND")]
            engine, window, errors = self.window_for(bridge)
            try:
                def settled(condition):
                    for _ in range(100):
                        if condition():
                            return True
                        QTest.qWait(20)
                    return False

                def fail_google():
                    raise RuntimeError("Google de prueba no disponible.")

                cloud.sign_in = fail_google
                with patch.object(module.musicbox_link, "start", side_effect=tickets) as start, \
                        patch.object(module.musicbox_link, "wait", side_effect=lambda *a, **kw: (finished.wait(5), {"state": "cancelled"})[1]), \
                        patch.object(module.musicbox_link, "cancel"):
                    self.assertTrue(bridge.authBusy)
                    self.assertEqual(bridge.linkState, "")
                    bridge._apply_auth_result({}, "No se restauró la sesión.")
                    self.assertTrue(settled(lambda: bridge.linkCode == "FIRST1"))
                    qr = window.findChild(QObject, "linkQrImage")
                    self.assertTrue(qr.property("source").toString().startswith("data:image/svg+xml"))
                    bridge.signInGoogle()
                    self.assertTrue(settled(lambda: bridge.linkCode == "SECOND"))
                    self.assertEqual(start.call_count, 2)
                    self.assertIn("Google", bridge.authError)
                    self.assertTrue(settled(lambda: bool(qr.property("ready"))))
                    if preview_dir := os.environ.get("MUSICBOX_UI_PREVIEW_DIR"):
                        QTest.qWait(250)
                        self.assertTrue(window.grabWindow().save(str(Path(preview_dir) / "desktop-qr.png")))
                    window.close()
                    bridge.cancelLinkLogin()
                self.assertFalse(errors, "\n".join(errors))
            finally:
                finished.set()
                window.close()
                engine.deleteLater()
                APP.processEvents()

    def test_suggestion_card_bounces_on_press_and_does_not_play_on_drag(self):
        QQuickStyle.setStyle("Material")
        engine = QQmlApplicationEngine()
        source = QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "SuggestionTest.qml"))
        engine.loadData(b"""
            import QtQuick
            import "components" as Mb
            Window {
                id: harness
                width: 480
                height: 180
                visible: true
                property int plays: 0
                Mb.PlaylistSuggestions {
                    width: parent.width
                    height: implicitHeight
                    suggestions: [{id: "first", title: "First"}, {id: "second", title: "Second"}]
                    onPlayRequested: harness.plays += 1
                }
            }
        """, source)
        self.assertTrue(engine.rootObjects())
        window = engine.rootObjects()[0]
        try:
            self.assertTrue(QTest.qWaitForWindowExposed(window))
            window.requestActivate()
            QTest.qWait(350)
            carousel = window.findChild(QObject, "playlistSuggestionsCarousel")
            card = carousel.property("currentItem")
            self.assertIsNotNone(card)
            start = card.mapToScene(QPointF(card.width() / 2, card.height() / 2)).toPoint()
            QTest.mouseMove(window, start)
            QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
            try:
                for _ in range(50):
                    if card.scale() < .98:
                        break
                    QTest.qWait(20)
                self.assertLess(card.scale(), .98)
            finally:
                QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, start)
            QTest.qWait(230)
            self.assertAlmostEqual(card.scale(), 1)
            self.assertEqual(window.property("plays"), 1)

            QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
            before_drag = carousel.property("contentX")
            for offset in (30, 70, 120, 160):
                QTest.mouseMove(window, start - QPoint(offset, 0), 25)
            self.assertGreater(carousel.property("contentX"), before_drag)
            QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, start - QPoint(160, 0))
            QTest.qWait(400)
            self.assertEqual(window.property("plays"), 1)
        finally:
            window.close()

    def test_remote_format_controls_playlist_download_and_preserves_pending_local_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
            with patch.object(module, "QSettings", return_value=settings), \
                    patch.object(module.MusicBoxBridge, "refresh"), \
                    patch.object(module.MusicBoxBridge, "checkForUpdate"), \
                    patch.object(module.MusicBoxBridge, "refreshForYou"):
                bridge = module.MusicBoxBridge()
            bridge._user = {"uid": "test"}
            bridge._schedule_cloud_save = lambda: None
            bridge._apply_preferences({"preferences": {"autoFormat": "MP4", "quality_mp4": "720p"}})
            settings.setValue("libraryFoldersJson", '["' + Path(directory).as_posix() + '"]')
            with patch.object(bridge, "startDownload") as enqueue:
                bridge.downloadOnlineTrack({"id": "ejemplo"})
                self.assertEqual(enqueue.call_args.args[3:5], ("MP4", "720p"))
            bridge.setDownloadPref("autoFormat", "MP3")
            bridge._apply_preferences({"preferences": {"autoFormat": "MP4", "quality_mp3": "320 kbps"}})
            self.assertEqual(bridge.downloadPrefs["autoFormat"], "MP3")
            self.assertEqual(bridge.downloadPrefs["quality_mp3"], "320 kbps")

    def test_click_metrics_use_headphones_instead_of_play_icon(self):
        source = (module.CODE_DIR / "ui" / "Main.qml").read_text(encoding="utf-8")
        self.assertEqual(source.count('clicks>0?"  ·  🎧 "'), 2)
        self.assertIn('objectName:"rowPlays"', source)
        self.assertIn('text:"🎧 "+itemData.clicks', source)
        self.assertNotIn('clicks>0?"  ·  ▶ "', source)

    def test_main_window_opens_queue_and_statistics_without_qml_errors(self):
        QQuickStyle.setStyle("Material")
        if os.environ.get("MUSICBOX_UI_PREVIEW_DIR"):
            for font_name in ("segoeui.ttf", "segoeuib.ttf"):
                font_path = Path("C:/Windows/Fonts") / font_name
                if font_path.is_file():
                    QFontDatabase.addApplicationFont(str(font_path))
            APP.setFont(QFont("Segoe UI", 10))
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
            with patch.object(module, "QSettings", return_value=settings), \
                    patch.object(module, "FirebaseDesktopClient", return_value=SimpleNamespace(refresh_token="", configured=False)), \
                    patch.object(module.MusicBoxBridge, "refresh"), \
                    patch.object(module.MusicBoxBridge, "checkForUpdate"), \
                    patch.object(module.MusicBoxBridge, "refreshForYou"):
                bridge = module.MusicBoxBridge()
            bridge._user = {"name": "Demostración", "email": "demo@example.invalid"}
            bridge._resolve_artist = lambda name: {"name": name, "photo": ""}
            photo = QImage(32, 32, QImage.Format_ARGB32)
            photo.fill(QColor("#9D69C5"))
            photo_path = str(Path(directory) / "demo-avatar.png")
            self.assertTrue(photo.save(photo_path))
            photo_url = QUrl.fromLocalFile(photo_path).toString()
            bridge._artist_directory["ana"] = {"name": "Ana", "photo": photo_url}
            thumbnail = QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "icons" / "music.svg")).toString()
            bridge._online_queue = [{"id": "sample", "url": "https://example.invalid/sample", "title": "Canción de prueba", "thumbnail": thumbnail}]
            bridge._online_index = 0
            bridge._current = dict(bridge._online_queue[0])
            bridge._clicks_stats.record("yt:sample", "Canción de prueba")
            bridge._clicks_stats.record_listening("yt:sample", "Canción de prueba", thumbnail=thumbnail,
                                                  millis=12500, start=True, playlist="Favoritos")
            engine = QQmlApplicationEngine()
            errors = []
            engine.warnings.connect(lambda warnings: errors.extend(warning.toString() for warning in warnings))
            bridge.attach_engine(engine)
            engine.rootContext().setContextProperty("musicbox", bridge)
            downloads = DownloadsController(bridge)
            bridge.downloads = downloads
            engine.rootContext().setContextProperty("downloads", downloads)
            engine.addImageProvider("importer", ImporterImageProvider(downloads.importer))
            engine.load(QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "Main.qml")))
            self.assertTrue(engine.rootObjects(), "\n".join(errors))
            root = engine.rootObjects()[0]
            root.setProperty("page", 1)
            # «Importar playlists» ya no es un botón suelto: vive en el menú «⋯» de la cabecera de la biblioteca.
            more_button = root.findChild(QObject, "libraryMoreButton")
            self.assertIsNotNone(more_button, "La cabecera de la biblioteca tiene un botón de tres puntos")
            self.assertTrue(more_button.property("visible"))
            import_button = root.findChild(QObject, "importLinkButton")
            self.assertEqual(import_button.property("text"), "Importar playlists")
            QMetaObject.invokeMethod(import_button, "triggered", Qt.DirectConnection)
            import_dialog = root.findChild(QObject, "importLinkDialog")
            QTest.qWait(80)
            self.assertTrue(import_dialog.property("visible"))
            self.assertIsNotNone(import_dialog.findChild(QObject, "importLinkField"))
            QMetaObject.invokeMethod(import_dialog, "close", Qt.DirectConnection)
            bridge._library_all = [
                {"path": "/test/a.mp3", "title": "Primera", "artist": "Ana"},
                {"path": "/test/b.mp3", "title": "Segunda", "artist": "Otro"}]
            bridge._playlists["Demostración"] = ["/test/a.mp3", "/test/b.mp3"]
            bridge._playlists["Siguiente"] = ["/test/b.mp3"]
            bridge.playlistsChanged.emit()
            bridge.setLibraryPlaylist("Demostración")
            root.setProperty("libraryPlaylist", "Demostración")
            root.setProperty("libraryFilter", "playlists")
            root.setProperty("page", 1)
            APP.processEvents()
            context_label = root.findChild(QObject, "libraryContextLabel")
            collection_heading = root.findChild(QObject, "libraryHeading")
            collection_count = root.findChild(QObject, "libraryCollectionCount")
            self.assertEqual(context_label.property("text"), "PLAYLIST")
            self.assertEqual(collection_heading.property("text"), "Demostración")
            self.assertEqual(collection_count.property("text"), "2 canciones")
            artist_filter = root.findChild(QObject, "playlistArtistFilter")
            self.assertIsNotNone(artist_filter)
            self.assertEqual(artist_filter.property("count"), 3)
            artist_filter.setProperty("currentIndex", 1)
            QMetaObject.invokeMethod(artist_filter, "activated", Qt.DirectConnection, Q_ARG(int, 1))
            APP.processEvents()
            self.assertEqual(bridge.libraryArtist, "Ana")
            avatar = artist_filter.findChild(QObject, "selectedArtistAvatar")
            self.assertIsNotNone(avatar)
            QTest.qWait(150)
            self.assertEqual(avatar.property("photo").toString(), photo_url)
            self.assertTrue(avatar.property("ready"))
            self.assertEqual([row["title"] for row in bridge.library], ["Primera"])
            tools = root.findChild(QObject, "playlistTools")
            clear_artist = root.findChild(QObject, "clearPlaylistArtistFilter")
            auto_download = root.findChild(QObject, "playlistAutoDownload")
            self.assertTrue(clear_artist.property("visible"))
            QMetaObject.invokeMethod(clear_artist, "clicked", Qt.DirectConnection)
            APP.processEvents()
            self.assertEqual(bridge.libraryArtist, "")
            self.assertEqual(avatar.property("artistName"), "")
            self.assertFalse(clear_artist.property("visible"))
            # El estado visual sigue al puente y tolera nombres largos y ventanas estrechas.
            long_artist = "Un artista con un nombre muy largo que debe recortarse"
            bridge._artist_directory[module.ytmusic.normalize(long_artist)] = {"name": long_artist, "photo": photo_url}
            bridge._library_all[0]["artist"] = long_artist
            bridge.setLibraryArtist(long_artist)
            root.setProperty("splashVisible", False)
            for dark in (False, True):
                if bridge.darkMode != dark:
                    bridge.toggleTheme()
                for width in (900, 1180):
                    root.setProperty("width", width)
                    root.setProperty("height", 620)
                    QTest.qWait(200)
                    self.assertEqual(artist_filter.property("selectedArtist"), long_artist)
                    self.assertTrue(artist_filter.property("filtering"))
                    self.assertLessEqual(artist_filter.property("width"), 260)
                    self.assertLessEqual(tools.property("height"), 36)
                    self.assertLessEqual(artist_filter.property("x") + artist_filter.property("width"),
                                         clear_artist.property("x"))
                    self.assertLessEqual(clear_artist.property("x") + clear_artist.property("width"),
                                         auto_download.property("x"))
                    preview_dir = os.environ.get("MUSICBOX_UI_PREVIEW_DIR")
                    if preview_dir:
                        Path(preview_dir).mkdir(parents=True, exist_ok=True)
                        self.assertTrue(root.grabWindow().save(str(Path(preview_dir) / f"artist-{'dark' if dark else 'light'}-{width}.png")))
            # El desplegable sigue acotado aunque existan muchos artistas.
            bridge._library_all.extend({"path": f"/test/{i}.mp3", "title": f"Tema {i}", "artist": f"Artista {i}"}
                                       for i in range(40))
            bridge._playlists["Demostración"] = [row["path"] for row in bridge._library_all]
            bridge._apply_library_view()
            popup = root.findChild(QObject, "artistFilterPopup")
            self.assertIsNotNone(popup)
            QMetaObject.invokeMethod(artist_filter, "forceActiveFocus", Qt.DirectConnection)
            QTest.keyClick(root, Qt.Key_Space)
            QTest.qWait(150)
            self.assertTrue(popup.property("visible"))
            self.assertLessEqual(popup.property("height"), 360)
            artist_search = root.findChild(QObject, "artistFilterSearch")
            artist_list = root.findChild(QObject, "artistFilterList")
            self.assertIsNotNone(artist_search)
            self.assertIsNotNone(artist_list)
            artist_search.setProperty("text", "Artista 39")
            APP.processEvents()
            self.assertEqual(artist_filter.property("filteredCount"), 1)
            self.assertEqual(artist_list.property("count"), 1)
            preview_dir = os.environ.get("MUSICBOX_UI_PREVIEW_DIR")
            if preview_dir:
                self.assertTrue(root.grabWindow().save(str(Path(preview_dir) / "artist-dialog-search.png")))
            QTest.keyClick(APP.focusWindow() or root, Qt.Key_Escape)
            QTest.qWait(400)
            self.assertFalse(popup.property("visible"),
                             f"focus={popup.property('activeFocus')} opened={popup.property('opened')}")
            names = [row["name"] for row in bridge.visiblePlaylists]
            current = names.index("Demostración")
            direction = 1 if current + 1 < len(names) else -1
            expected = names[current + direction]
            navigation_button = root.findChild(
                QObject, "nextCollectionButton" if direction > 0 else "previousCollectionButton")
            self.assertIsNotNone(navigation_button)
            self.assertTrue(navigation_button.property("enabled"))
            QMetaObject.invokeMethod(navigation_button, "clicked", Qt.DirectConnection)
            QTest.qWait(650)
            self.assertEqual(root.property("libraryPlaylist"), expected, "\n".join(errors))
            self.assertEqual(bridge._library_playlist, expected)
            self.assertEqual(collection_heading.property("text"), expected)
            bridge.setLibraryArtist("")
            bridge.setLibraryPlaylist("")
            root.setProperty("libraryPlaylist", "")
            root.setProperty("page", 0)
            # La edición real de QML programa la búsqueda; setText por sí solo no la dispara.
            search_field = root.findChild(QObject, "homeSearchField")
            search_field.setProperty("text", "luis jara")
            self.assertFalse(bridge._search_timer.isActive())
            QMetaObject.invokeMethod(search_field, "textEdited", Qt.DirectConnection)
            self.assertTrue(bridge._search_timer.isActive())
            self.assertEqual(bridge._pending_search_query, "luis jara")
            search_spinner = root.findChild(QObject, "searchLoadingSpinner")
            APP.processEvents()
            self.assertTrue(search_spinner.property("visible"))
            self.assertTrue(search_spinner.property("running"))
            QTest.qWait(80)  # Pintar el Canvas, además de cargar el componente.
            bridge.clearSearch()
            search_field.setProperty("text", "")
            bridge._search_results = [
                {"id": "saved", "title": "Descargada", "thumbnail": photo_url, "downloaded": True},
                {"id": "folder", "title": "De una carpeta", "thumbnail": photo_url, "downloaded": True, "fromFolder": True},
                {"id": "pending", "title": "Descargando", "thumbnail": photo_url}]
            bridge._downloading_ids = {"pending"}
            bridge._active_download_id = "pending"
            bridge.searchResultsChanged.emit()
            bridge.downloadingIdsChanged.emit()
            QTest.qWait(100)
            def visual_items(item):
                yield item
                for child in item.childItems():
                    yield from visual_items(child)
            for name in ("rowDownloadBadge", "rowDownloadRing"):
                indicators = [item for item in visual_items(root.contentItem())
                              if item.objectName() == name and item.property("visible")]
                self.assertTrue(indicators, name)
                for indicator in indicators:
                    subtitle = next((item for item in indicator.parentItem().childItems()
                                     if item.objectName() == "rowSubtitle"), None)
                    self.assertIsNotNone(subtitle)
                    self.assertLessEqual(indicator.property("x") + indicator.property("width"), subtitle.property("x"))
            info = root.findChild(QObject, "trackInfoDialog")
            info.setProperty("rows", bridge.trackInfo(bridge._search_results[0]))
            QMetaObject.invokeMethod(info, "open", Qt.DirectConnection)
            for _ in range(100):
                if info.property("opened"):
                    break
                QTest.qWait(20)
            self.assertTrue(info.property("opened"), "Capturar el diálogo después de su transición de entrada")
            dialog_image = root.grabWindow()
            dialog_x, dialog_y = int(info.property("x")), int(info.property("y"))
            center_x = dialog_x + int(info.property("width")) // 2
            self.assertLess(dialog_image.pixelColor(center_x, dialog_y + 8).lightness(), 45)
            self.assertLess(dialog_image.pixelColor(center_x, dialog_y + int(info.property("height")) - 8).lightness(), 45)
            QMetaObject.invokeMethod(info, "close", Qt.DirectConnection)
            bridge._for_you = {"songs": [dict(bridge._search_results[0], subtitle="Un artista con nombre largo")], "artists": [], "mode": "seeds"}
            bridge._finish_home_loading()
            bridge._search_results = []
            bridge.searchResultsChanged.emit()
            bridge.forYouChanged.emit()
            root.setProperty("page", 0)
            QTest.qWait(500)
            card = next((item for item in visual_items(root.contentItem()) if item.objectName() == "forYouCard"), None)
            self.assertIsNotNone(card)
            self.assertTrue(card.property("visible"))
            text_box = card.findChild(QObject, "forYouText")
            actions = card.findChild(QObject, "forYouActions")
            self.assertLessEqual(text_box.property("y") + text_box.property("height"), actions.property("y"))
            if preview_dir:
                self.assertTrue(root.grabWindow().save(str(Path(preview_dir) / "recommendation-actions.png")))
            bridge._for_you["songs"] = []
            bridge.forYouChanged.emit()
            bridge._stream_resolving = True
            bridge.playerChanged.emit()
            play_button = root.findChild(QObject, "playerPlayButton")
            self.assertTrue(play_button.property("busy"))
            self.assertFalse(play_button.property("enabled"))
            for dark in (False, True):
                if bridge.darkMode != dark:
                    bridge.toggleTheme()
                QTest.qWait(180)
                if preview_dir:
                    self.assertTrue(root.grabWindow().save(str(Path(preview_dir) / f"loading-{'dark' if dark else 'light'}.png")))
            bridge._stream_resolving = False
            bridge.playerChanged.emit()
            self.assertFalse(play_button.property("busy"))
            self.assertTrue(play_button.property("enabled"))
            bridge._online_tracks["youtube:cover-demo"] = {"id": "cover-demo", "title": "Cover demo", "thumbnail": photo_url}
            bridge._playlists["Cover demo"] = ["youtube:cover-demo"]
            bridge.playlistsChanged.emit()
            picker = root.findChild(QObject, "addToPlaylistDialog")
            QMetaObject.invokeMethod(picker, "open", Qt.DirectConnection)
            QTest.qWait(150)
            covers = [item for item in visual_items(root.contentItem()) if item.objectName() == "playlistPickerCover"]
            self.assertTrue(any(cover.property("source").toString() == photo_url for cover in covers), "Playlist chooser displays actual cover art")
            QMetaObject.invokeMethod(picker, "close", Qt.DirectConnection)
            QTest.qWait(250)
            statistics = root.findChild(QObject, "statisticsDialog")
            self.assertIsNotNone(statistics)
            QMetaObject.invokeMethod(statistics, "open", Qt.DirectConnection)
            APP.processEvents()
            self.assertTrue(statistics.property("visible"))
            self.assertEqual(bridge.statistics["ms"], 12500)
            self.assertEqual(bridge.statistics["plays"], 1)
            QMetaObject.invokeMethod(statistics, "close", Qt.DirectConnection)
            queue = root.findChild(QObject, "queueDrawer")
            self.assertIsNotNone(queue)
            QMetaObject.invokeMethod(queue, "open", Qt.DirectConnection)
            APP.processEvents()
            self.assertTrue(queue.property("visible"))
            self.assertEqual(bridge.queue[0]["title"], "Canción de prueba")
            original_queue = list(bridge._online_queue)
            bridge._online_queue = [dict(original_queue[0], id=f"queue-{i}", title=f"Queue {i}") for i in range(20)]
            bridge.playerChanged.emit()
            QTest.qWait(100)
            queue_list = next(item for item in visual_items(queue.property("contentItem")) if item.inherits("QQuickListView"))
            QMetaObject.invokeMethod(queue_list, "positionViewAtEnd", Qt.DirectConnection)
            QTest.qWait(80)
            self.assertGreaterEqual(queue_list.property("contentY") + queue_list.property("height"), queue_list.property("contentHeight") - 1)
            self.assertGreater(queue_list.property("height"), 70)
            bridge._online_queue = original_queue
            bridge.playerChanged.emit()
            QMetaObject.invokeMethod(queue, "close", Qt.DirectConnection)
            QTest.qWait(250)  # Finish popup exit animations before checking the full player.
            original_page = root.property("page")
            compact = root.findChild(QObject, "bottomPlayer")
            self.assertEqual(compact.property("height"), 96)
            QMetaObject.invokeMethod(root.findChild(QObject, "expandPlayerButton"), "clicked", Qt.DirectConnection)
            QTest.qWait(80)
            large = root.findChild(QObject, "largePlayer")
            self.assertTrue(large.property("visible"))
            self.assertEqual(large.property("height"), root.property("height"))
            def wait_for_cover(target):
                # El tiempo real de la animación varía según el equipo: se espera a que termine en lugar de un plazo fijo.
                for _ in range(80):
                    if abs(large.property("coverProgress") - target) < 0.001:
                        break
                    QTest.qWait(50)
                QTest.qWait(30)
            large.setProperty("coverImmersive", True)
            wait_for_cover(1)
            immersive_artwork = root.findChild(QObject, "immersiveArtwork")
            self.assertAlmostEqual(immersive_artwork.property("x"), 0, delta=1)
            self.assertAlmostEqual(immersive_artwork.property("y"), 0, delta=1)
            self.assertAlmostEqual(immersive_artwork.property("width"), root.property("width"), delta=1)
            large.setProperty("coverImmersive", False)
            wait_for_cover(0)
            if preview_dir:
                self.assertTrue(root.grabWindow().save(str(Path(preview_dir) / "expanded-player.png")))
            root.setProperty("expanded", False)
            APP.processEvents()
            self.assertFalse(large.property("visible"))
            self.assertEqual(root.property("page"), original_page)
            root.setProperty("visible", False)
            bridge._listening_timer.stop()
            bridge._device_timer.stop()
            # Destruir QML antes que sus contextos evita avisos de propiedades nulas al salir.
            engine.deleteLater()
            from PySide6.QtCore import QCoreApplication, QEvent
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            self.assertEqual(errors, [])

    def test_reopening_on_a_saved_playlist_loads_its_songs(self):
        """Al reabrir en una playlist guardada, el título y la lista deben coincidir (no «0 canciones»)."""
        QQuickStyle.setStyle("Material")
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
            settings.setValue("sessionView", json.dumps({"page": 1, "filter": "playlists", "playlist": "chill", "folder": ""}))
            with patch.object(module, "QSettings", return_value=settings), \
                    patch.object(module, "FirebaseDesktopClient", return_value=SimpleNamespace(refresh_token="", configured=False)), \
                    patch.object(module.MusicBoxBridge, "refresh"), \
                    patch.object(module.MusicBoxBridge, "checkForUpdate"), \
                    patch.object(module.MusicBoxBridge, "refreshForYou"):
                bridge = module.MusicBoxBridge()
            bridge._library_all = [{"path": f"/test/{i}.mp3", "title": f"Tema {i}", "artist": "Ana"} for i in range(3)]
            bridge._playlists["chill"] = [row["path"] for row in bridge._library_all]
            engine = QQmlApplicationEngine()
            errors = []
            engine.warnings.connect(lambda warnings: errors.extend(warning.toString() for warning in warnings))
            bridge.attach_engine(engine)
            engine.rootContext().setContextProperty("musicbox", bridge)
            downloads = DownloadsController(bridge)
            bridge.downloads = downloads
            engine.rootContext().setContextProperty("downloads", downloads)
            engine.addImageProvider("importer", ImporterImageProvider(downloads.importer))
            engine.load(QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "Main.qml")))
            self.assertTrue(engine.rootObjects(), "\n".join(errors))
            root = engine.rootObjects()[0]
            try:
                APP.processEvents()
                self.assertEqual(root.property("libraryPlaylist"), "chill")
                heading = root.findChild(QObject, "libraryHeading")
                self.assertEqual(heading.property("text"), "chill")
                self.assertEqual(len(bridge._library), 3, "El backend debe mostrar las canciones de la playlist restaurada")
                count = root.findChild(QObject, "libraryCollectionCount")
                self.assertEqual(count.property("text"), "3 canciones")
            finally:
                root.setProperty("visible", False)
                bridge._listening_timer.stop()
                bridge._device_timer.stop()
                engine.deleteLater()
                from PySide6.QtCore import QCoreApplication, QEvent
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_reaching_the_end_of_the_search_results_loads_the_next_page(self):
        """Scroll infinito en Inicio: al llegar al final de los resultados se pide la página siguiente."""
        QQuickStyle.setStyle("Material")
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
            with patch.object(module, "QSettings", return_value=settings),                     patch.object(module, "FirebaseDesktopClient", return_value=SimpleNamespace(refresh_token="", configured=False)),                     patch.object(module.MusicBoxBridge, "refresh"),                     patch.object(module.MusicBoxBridge, "checkForUpdate"),                     patch.object(module.MusicBoxBridge, "refreshForYou"):
                bridge = module.MusicBoxBridge()
            bridge._search_query = "queen"
            bridge._search_results = [{"id": f"first{i:06d}", "title": f"Tema {i}", "subtitle": "Artista", "web": True} for i in range(12)]
            bridge._search_continuation = "T1"
            engine = QQmlApplicationEngine()
            errors = []
            engine.warnings.connect(lambda warnings: errors.extend(warning.toString() for warning in warnings))
            bridge.attach_engine(engine)
            engine.rootContext().setContextProperty("musicbox", bridge)
            downloads = DownloadsController(bridge)
            bridge.downloads = downloads
            engine.rootContext().setContextProperty("downloads", downloads)
            engine.addImageProvider("importer", ImporterImageProvider(downloads.importer))
            engine.load(QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "Main.qml")))
            self.assertTrue(engine.rootObjects(), "\n".join(errors))
            root = engine.rootObjects()[0]
            pages = []
            try:
                root.setProperty("splashVisible", False)
                root.setProperty("page", 0)
                bridge.searchResultsChanged.emit()
                APP.processEvents()
                results = root.findChild(QObject, "searchResultsList")
                self.assertIsNotNone(results, "La lista de resultados está identificada para el scroll")
                def fake_page(query, kind="songs", continuation="", api=None):
                    pages.append(continuation)
                    return {"items": [{"id": f"second{i:05d}", "title": f"Más {i}", "subtitle": "Artista"} for i in range(5)], "continuation": ""}
                with patch.object(module.ytmusic, "search_page", side_effect=fake_page):
                    QMetaObject.invokeMethod(results, "positionViewAtEnd", Qt.DirectConnection)
                    for _ in range(60):
                        QTest.qWait(50)
                        if len(bridge.searchResults) > 12:
                            break
                self.assertEqual(pages, ["T1"], "Al llegar al final se pide la página siguiente una sola vez")
                self.assertEqual(len(bridge.searchResults), 17)
                self.assertFalse(bridge.searchHasMore)
            finally:
                root.setProperty("visible", False)
                bridge._listening_timer.stop()
                bridge._device_timer.stop()
                engine.deleteLater()
                from PySide6.QtCore import QCoreApplication, QEvent
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_video_mode_uses_a_wide_frame_instead_of_a_small_square(self):
        """En el reproductor ampliado, el vídeo ocupa un marco 16:9 mayor en vez de un clip pequeño en un cuadrado."""
        QQuickStyle.setStyle("Material")
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
            with patch.object(module, "QSettings", return_value=settings), \
                    patch.object(module, "FirebaseDesktopClient", return_value=SimpleNamespace(refresh_token="", configured=False)), \
                    patch.object(module.MusicBoxBridge, "refresh"), \
                    patch.object(module.MusicBoxBridge, "checkForUpdate"), \
                    patch.object(module.MusicBoxBridge, "refreshForYou"):
                bridge = module.MusicBoxBridge()
            thumbnail = QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "icons" / "music.svg")).toString()
            bridge._online_queue = [{"id": "sample", "url": "https://example.invalid/sample", "title": "Canción de prueba", "thumbnail": thumbnail}]
            bridge._online_index = 0
            bridge._current = dict(bridge._online_queue[0])
            engine = QQmlApplicationEngine()
            errors = []
            engine.warnings.connect(lambda warnings: errors.extend(warning.toString() for warning in warnings))
            bridge.attach_engine(engine)
            engine.rootContext().setContextProperty("musicbox", bridge)
            downloads = DownloadsController(bridge)
            bridge.downloads = downloads
            engine.rootContext().setContextProperty("downloads", downloads)
            engine.addImageProvider("importer", ImporterImageProvider(downloads.importer))
            engine.load(QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "Main.qml")))
            self.assertTrue(engine.rootObjects(), "\n".join(errors))
            root = engine.rootObjects()[0]
            try:
                root.setProperty("splashVisible", False)
                root.setProperty("width", 1000)
                root.setProperty("height", 760)
                root.setProperty("expanded", True)
                QTest.qWait(500)
                cover = root.findChild(QObject, "largeCover")
                square = (cover.property("width"), cover.property("height"))
                self.assertAlmostEqual(square[0], square[1], delta=1, msg="Sin vídeo la portada es cuadrada")
                bridge._video_mode = True
                bridge.videoModeChanged.emit()
                QTest.qWait(500)
                wide = (cover.property("width"), cover.property("height"))
                self.assertAlmostEqual(wide[0] / wide[1], 16 / 9, delta=.05, msg=f"Con vídeo el marco es 16:9: {wide}")
                self.assertGreater(wide[0], square[0] * 1.3, f"El vídeo gana tamaño: {square} -> {wide}")
                bridge._video_mode = False
                bridge.videoModeChanged.emit()
                QTest.qWait(500)
                self.assertAlmostEqual(cover.property("width"), cover.property("height"), delta=1, msg="Al salir del vídeo vuelve a ser cuadrada")
            finally:
                root.setProperty("visible", False)
                bridge._listening_timer.stop()
                bridge._device_timer.stop()
                engine.deleteLater()
                from PySide6.QtCore import QCoreApplication, QEvent
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_the_lyrics_drawer_closes_when_clicking_outside_it(self):
        """En Windows, el panel de letras se cierra al tocar fuera (referencia del comportamiento de la web)."""
        QQuickStyle.setStyle("Material")
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
            with patch.object(module, "QSettings", return_value=settings), \
                    patch.object(module, "FirebaseDesktopClient", return_value=SimpleNamespace(refresh_token="", configured=False)), \
                    patch.object(module.MusicBoxBridge, "refresh"), \
                    patch.object(module.MusicBoxBridge, "checkForUpdate"), \
                    patch.object(module.MusicBoxBridge, "refreshForYou"):
                bridge = module.MusicBoxBridge()
            engine = QQmlApplicationEngine()
            errors = []
            engine.warnings.connect(lambda warnings: errors.extend(warning.toString() for warning in warnings))
            bridge.attach_engine(engine)
            engine.rootContext().setContextProperty("musicbox", bridge)
            downloads = DownloadsController(bridge)
            bridge.downloads = downloads
            engine.rootContext().setContextProperty("downloads", downloads)
            engine.addImageProvider("importer", ImporterImageProvider(downloads.importer))
            engine.load(QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "Main.qml")))
            self.assertTrue(engine.rootObjects(), "\n".join(errors))
            root = engine.rootObjects()[0]
            try:
                root.setProperty("splashVisible", False)
                root.setProperty("width", 1100)
                root.setProperty("height", 760)
                QTest.qWait(400)
                drawer = root.findChild(QObject, "lyricsDrawer")
                self.assertIsNotNone(drawer)
                def wait_for(condition):
                    for _ in range(40):
                        if condition():
                            return True
                        QTest.qWait(50)
                    return False

                QMetaObject.invokeMethod(drawer, "open", Qt.DirectConnection)
                self.assertTrue(wait_for(lambda: drawer.property("opened") and drawer.property("position") > .99), "El panel de letras se abre")
                QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, QPoint(200, 300))
                self.assertTrue(wait_for(lambda: not drawer.property("opened")), "Tocar fuera del panel de letras lo cierra")
            finally:
                root.setProperty("visible", False)
                bridge._listening_timer.stop()
                bridge._device_timer.stop()
                engine.deleteLater()
                from PySide6.QtCore import QCoreApplication, QEvent
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_side_player_docked_drawers_resizer_sidebar_playlists_and_compact_controls(self):
        """Paridad Web↔Desktop: panel lateral de playlists por uso, reproductor redimensionable,
        panel de letras/cola acoplado a la derecha sin solape y controles compactos en ancho estrecho."""
        QQuickStyle.setStyle("Material")
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
            with patch.object(module, "QSettings", return_value=settings), \
                    patch.object(module, "FirebaseDesktopClient", return_value=SimpleNamespace(refresh_token="", configured=False)), \
                    patch.object(module.MusicBoxBridge, "refresh"), \
                    patch.object(module.MusicBoxBridge, "checkForUpdate"), \
                    patch.object(module.MusicBoxBridge, "refreshForYou"):
                bridge = module.MusicBoxBridge()

            # 1. Validar persistencia y límites de ancho del reproductor lateral en QSettings aislado
            self.assertEqual(bridge.sidePlayerWidth, 0)
            bridge.setSidePlayerWidth(200)
            self.assertEqual(bridge.sidePlayerWidth, 320)
            bridge.setSidePlayerWidth(900)
            self.assertEqual(bridge.sidePlayerWidth, 560)
            bridge.setSidePlayerWidth(440)
            self.assertEqual(bridge.sidePlayerWidth, 440)
            self.assertEqual(int(settings.value("sidePlayerWidth", 0)), 440)
            bridge.setSidePlayerWidth(0)
            self.assertEqual(bridge.sidePlayerWidth, 0)

            # 2. Validar ordenamiento de sidebarPlaylists (más reproducida a menos reproducida)
            thumbnail = QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "icons" / "music.svg")).toString()
            bridge._online_tracks["youtube:t1"] = {"id": "t1", "title": "Tema 1", "artist": "Artista A", "thumbnail": thumbnail}
            bridge._online_tracks["youtube:t2"] = {"id": "t2", "title": "Tema 2", "artist": "Artista B", "thumbnail": thumbnail}
            bridge._playlists["Chill"] = ["youtube:t1"]
            bridge._playlists["Gym"] = ["youtube:t1", "youtube:t2"]
            bridge._playlists["Roadtrip"] = ["youtube:t2"]
            for _ in range(5):
                bridge._clicks_stats.record("playlist:Roadtrip", "Roadtrip")
            for _ in range(2):
                bridge._clicks_stats.record("playlist:Gym", "Gym")
            bridge._clicks_stats.record_listening("yt:t2", "Tema 2", thumbnail=thumbnail, millis=180000, start=True, playlist="Roadtrip")
            bridge._clicks_stats.record_listening("yt:t1", "Tema 1", thumbnail=thumbnail, millis=60000, start=True, playlist="Gym")
            bridge.playlistsChanged.emit()
            names = [p["name"] for p in bridge.sidebarPlaylists]
            self.assertEqual(names[:2], ["Roadtrip", "Gym"])

            # 3. Cargar Main.qml en modo ancho (1440x900) con canción activa
            bridge._online_queue = [
                {"id": "t1", "url": "https://example.invalid/t1", "title": "Tema 1", "artist": "Artista A", "thumbnail": thumbnail},
                {"id": "t2", "url": "https://example.invalid/t2", "title": "Tema 2", "artist": "Artista B", "thumbnail": thumbnail},
            ]
            bridge._online_index = 0
            bridge._current = dict(bridge._online_queue[0])
            bridge._lyrics._available = True
            bridge._lyrics.changed.emit()

            engine = QQmlApplicationEngine()
            errors = []
            engine.warnings.connect(lambda warnings: errors.extend(warning.toString() for warning in warnings))
            bridge.attach_engine(engine)
            engine.rootContext().setContextProperty("musicbox", bridge)
            downloads = DownloadsController(bridge)
            bridge.downloads = downloads
            engine.rootContext().setContextProperty("downloads", downloads)
            engine.addImageProvider("importer", ImporterImageProvider(downloads.importer))
            engine.load(QUrl.fromLocalFile(str(module.CODE_DIR / "ui" / "Main.qml")))
            self.assertTrue(engine.rootObjects(), "\n".join(errors))
            root = engine.rootObjects()[0]
            try:
                root.setProperty("splashVisible", False)
                root.setProperty("width", 1440)
                root.setProperty("height", 900)
                QTest.qWait(320)

                content_stack = root.findChild(QObject, "contentStack")
                side_player = root.findChild(QObject, "sidePlayer")
                side_resizer = root.findChild(QObject, "sidePlayerResizer")
                side_drawer = root.findChild(QObject, "sideDrawerPanel")
                new_pl_btn = root.findChild(QObject, "sidebarNewPlaylistButton")
                pl_list = root.findChild(QObject, "sidebarPlaylistsList")
                self.assertIsNotNone(content_stack)
                self.assertIsNotNone(side_player)
                self.assertIsNotNone(side_resizer)
                self.assertIsNotNone(side_drawer)
                self.assertIsNotNone(new_pl_btn)
                self.assertIsNotNone(pl_list)
                self.assertTrue(root.property("sideLayout"))
                self.assertTrue(side_player.property("visible"))
                self.assertFalse(side_drawer.property("visible"))
                self.assertGreaterEqual(pl_list.property("count"), 3)

                # Abrir Cola acoplada a la derecha del reproductor
                QMetaObject.invokeMethod(root, "toggleQueuePanel", Qt.DirectConnection)
                for _ in range(30):
                    cs_right = content_stack.mapToScene(QPointF(content_stack.property("width"), 0)).x()
                    sp_left = side_player.mapToScene(QPointF(0, 0)).x()
                    sp_right = side_player.mapToScene(QPointF(side_player.property("width"), 0)).x()
                    sd_left = side_drawer.mapToScene(QPointF(0, 0)).x()
                    if cs_right <= sp_left + 1.5 and sp_right <= sd_left + 1.5 and side_drawer.property("visible"):
                        break
                    QTest.qWait(40)
                self.assertTrue(root.property("sideQueueOpen"))
                self.assertFalse(root.property("sideLyricsOpen"))
                self.assertTrue(side_drawer.property("visible"))

                cs_right = content_stack.mapToScene(QPointF(content_stack.property("width"), 0)).x()
                sp_left = side_player.mapToScene(QPointF(0, 0)).x()
                sp_right = side_player.mapToScene(QPointF(side_player.property("width"), 0)).x()
                sd_left = side_drawer.mapToScene(QPointF(0, 0)).x()
                self.assertLessEqual(cs_right, sp_left + 1.5, "El contenido principal no debe solaparse con el reproductor lateral")
                self.assertLessEqual(sp_right, sd_left + 1.5, "El reproductor lateral queda a la izquierda del panel de cola")

                # Alternar a Letras con letra disponible: cierra Cola y abre Letras en el mismo carril derecho
                bridge._lyrics.toggle()
                QTest.qWait(80)
                bridge._lyrics._lines = [{"timeMs": 0, "text": "Linea de prueba"}]
                bridge._lyrics.changed.emit()
                QTest.qWait(240)
                self.assertTrue(root.property("sideLyricsOpen"))
                self.assertFalse(root.property("sideQueueOpen"))
                self.assertTrue(side_drawer.property("visible"))

                # Si la canción siguiente no tiene letra, el carril lateral se cierra sin dejar franja vacía
                bridge._lyrics._lines = []
                bridge._lyrics.changed.emit()
                QTest.qWait(120)
                self.assertFalse(side_drawer.property("visible"))
                bridge._lyrics._lines = [{"timeMs": 0, "text": "Linea de prueba"}]
                bridge._lyrics.changed.emit()
                QTest.qWait(120)
                self.assertTrue(side_drawer.property("visible"))

                # Redimensionar reproductor a 520px y reducir ventana a 1240px: auto-clamp mantiene >= 340px en contenido
                bridge.setSidePlayerWidth(520)
                root.setProperty("width", 1240)
                root.setProperty("height", 760)
                QTest.qWait(320)
                self.assertGreaterEqual(content_stack.property("width"), 338, "Auto-clamp debe preservar el área principal legible")

                # En vista de playlist con ancho compacto (< 480), Auto-download y Ordenar pasan a modo compacto
                root.setProperty("page", 1)
                QMetaObject.invokeMethod(root, "openLibraryCollection", Qt.DirectConnection, Q_ARG("QVariant", "playlist"), Q_ARG("QVariant", "Roadtrip"))
                QTest.qWait(260)
                auto_dl = root.findChild(QObject, "playlistAutoDownload")
                sort_btn = root.findChild(QObject, "librarySortButton")
                self.assertIsNotNone(auto_dl)
                self.assertIsNotNone(sort_btn)
                if content_stack.property("width") < 480:
                    self.assertTrue(auto_dl.property("compact"))
                    self.assertTrue(sort_btn.property("compactSort"))

                # Recorrer Descargas e Historial en ancho estrecho sin errores QML
                root.setProperty("page", 2)
                QTest.qWait(180)
                root.setProperty("page", 3)
                QTest.qWait(180)

                # Colapsar barra lateral: botón Nueva playlist pasa a 44px
                if bridge.sidebarExpanded:
                    bridge.toggleSidebar()
                    QTest.qWait(320)
                self.assertAlmostEqual(new_pl_btn.property("width"), 44, delta=2)

                self.assertEqual(errors, [], "\n".join(errors))
            finally:
                root.setProperty("visible", False)
                bridge._listening_timer.stop()
                bridge._device_timer.stop()
                engine.deleteLater()
                from PySide6.QtCore import QCoreApplication, QEvent
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_side_upcoming_adapts_to_shuffle_repeat_and_queue_edits(self):
        """A continuación en Desktop refleja cambios de Aleatorio, Repetir (cola y canción) y edición de la cola."""
        with tempfile.TemporaryDirectory() as tmp:
            settings = QSettings(str(Path(tmp) / "settings.ini"), QSettings.IniFormat)
            settings.setValue("muted", True)
            with patch.object(module, "FirebaseDesktopClient",
                              return_value=SimpleNamespace(refresh_token="", configured=False)):
                bridge = module.MusicBoxBridge(settings=settings, load_startup=False)
            self.addCleanup(bridge.deleteLater)
            for timer in (bridge._listening_timer, bridge._device_timer,
                          bridge._playback_session_timer, bridge._prefetch_timer):
                timer.stop()

            tracks = [
                {"id": f"id{i}", "title": f"Track {i}", "artist": f"Artist {i}", "path": f"C:/fake/{i}.mp3"}
                for i in range(5)
            ]
            bridge._queue = list(tracks)
            bridge._queue_index = 0
            bridge._current = tracks[0]

            # Orden normal (repeat off)
            self.assertEqual([t["title"] for t in bridge.sideUpcoming], ["Track 1", "Track 2", "Track 3", "Track 4"])

            # Reordenar cola -> sideUpcoming cambia de inmediato
            bridge.moveQueueItem(1, 3)
            self.assertEqual([t["title"] for t in bridge.sideUpcoming], ["Track 2", "Track 3", "Track 1", "Track 4"])

            # Quitar elemento de la cola -> desaparece de sideUpcoming
            bridge.removeQueueItem(1)
            self.assertEqual([t["title"] for t in bridge.sideUpcoming], ["Track 3", "Track 1", "Track 4"])

            # Aleatorio ON y OFF -> restaura orden previo
            before_shuffle = [t["title"] for t in bridge.sideUpcoming]
            bridge.toggleShuffle()
            self.assertTrue(bridge.shuffleOn)
            self.assertEqual(set(t["title"] for t in bridge.sideUpcoming), set(before_shuffle))
            bridge.toggleShuffle()
            self.assertFalse(bridge.shuffleOn)
            self.assertEqual([t["title"] for t in bridge.sideUpcoming], before_shuffle)

            # Última canción + Repetir cola (mode=1) -> envuelve al inicio
            bridge._queue_index = len(bridge._queue) - 1
            bridge._current = bridge._queue[bridge._queue_index]
            self.assertEqual(bridge.sideUpcoming, [])
            bridge.cycleRepeat()  # 0 -> 1 (all)
            self.assertEqual(bridge.repeatMode, 1)
            self.assertEqual([t["title"] for t in bridge.sideUpcoming], ["Track 0", "Track 3", "Track 1"])

            # Repetir canción (mode=2) -> la actual aparece primero con repeating=True
            bridge.cycleRepeat()  # 1 -> 2 (one)
            self.assertEqual(bridge.repeatMode, 2)
            self.assertEqual(len(bridge.sideUpcoming), 1)
            self.assertEqual(bridge.sideUpcoming[0]["title"], "Track 4")
            self.assertTrue(bridge.sideUpcoming[0]["repeating"])

            # Limpiar cola con repeat off -> sideUpcoming queda vacío
            bridge.cycleRepeat()  # 2 -> 0 (off)
            bridge.clearQueue()
            self.assertEqual(bridge.sideUpcoming, [])


    def test_home_mixes_render_covers_and_weekly_skips_songs_saved_later(self):
        from recommendations import mix_week
        import time
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
            with patch.object(module, "FirebaseDesktopClient", return_value=SimpleNamespace(refresh_token="", configured=False)):
                bridge = module.MusicBoxBridge(settings=settings, load_startup=False)
            bridge._user = {"uid": "test-only"}
            colors = ["#E4572E", "#17BEBB", "#FFC914", "#76B041", "#7768AE", "#3A86FF"]
            covers = []
            for index, color in enumerate(colors):
                image = QImage(160, 160, QImage.Format_RGB32)
                image.fill(QColor(color))
                path = Path(directory) / f"cover{index}.png"
                image.save(str(path))
                covers.append(QUrl.fromLocalFile(str(path)).toString())

            def song(index, prefix):
                video_id = f"{prefix}{index:010d}"[-11:]
                return {"id": video_id, "title": f"{prefix.upper()} canción {index}", "artist": "Ana",
                        "thumbnail": covers[index % len(covers)], "duration": 200,
                        "url": f"https://www.youtube.com/watch?v={video_id}"}

            weekly = [song(i, "w") for i in range(6)]
            settings.setValue("weeklyMix/test-only", json.dumps({"week": mix_week(time.time()), "tracks": weekly}))
            bridge._for_you = {"owner": "weeklyMix/test-only", "songs": [], "artists": [], "mode": "seeds", "mixes": [
                {"key": "seed", "seed": "Semilla", "artist": "Ana", "label": "ana", "tracks": [song(i, "q") for i in range(8)]}]}
            bridge._favorites = {"youtube:" + weekly[0]["id"]}
            bridge._home_loading = False
            started = []
            bridge._start_queue_track = lambda item: started.append(item)
            engine, root, errors = self.window_for(bridge)
            bridge.discoveryChanged.emit()
            bridge.homeLoadingChanged.emit()
            root.setProperty("page", 0)
            QTest.qWait(900)
            mixes = {mix["key"]: mix for mix in bridge.homeMixes}
            self.assertEqual([row["id"] for row in mixes["weekly"]["tracks"]], [row["id"] for row in weekly[1:]])
            self.assertEqual(mixes["seed"]["title"], "Mix de Ana")
            self.assertIn("Ana y artistas similares", mixes["seed"]["description"])
            def items(item):
                for child in item.childItems():
                    yield child
                    yield from items(child)
            rows = [row for row in items(root.contentItem()) if row.objectName() == "homeMixRow" and row.property("count")]
            self.assertEqual(sorted(row.property("count") for row in rows), [1, 1, 1])
            # Una canción guardada después de generar el mix desaparece también al reproducirlo.
            bridge._favorites.add("youtube:" + weekly[1]["id"])
            bridge.playHomeMix("weekly")
            self.assertEqual([row["id"] for row in bridge._queue], [row["id"] for row in weekly[2:]])
            self.assertEqual(started[0]["id"], weekly[2]["id"])
            # Abrir el mix muestra su página propia con pistas filtradas, reproducción por índice, aleatorio y guardar playlist.
            bridge.openHomeMix("weekly")
            QTest.qWait(250)
            self.assertTrue(bridge.mixOpen)
            self.assertEqual(bridge.mixKey, "weekly")
            self.assertEqual([row["id"] for row in bridge.mixTracks], [row["id"] for row in weekly[2:]])
            self.assertTrue(bridge.mixCanSave)
            mix_page = next((it for it in items(root.contentItem()) if it.objectName() == "mixPage"), None)
            self.assertIsNotNone(mix_page)
            self.assertTrue(mix_page.isVisible())
            started.clear()
            bridge.playHomeMixFrom("weekly", 1, False)
            self.assertEqual(started[0]["id"], weekly[3]["id"])
            bridge.saveHomeMixAsPlaylist("weekly")
            self.assertTrue(bridge.mixSaved)
            self.assertTrue(any(name.startswith(bridge.mixTitle) for name in bridge._playlists))
            bridge.closeMix()
            QTest.qWait(150)
            self.assertFalse(bridge.mixOpen)
            preview_dir = os.environ.get("MUSICBOX_UI_PREVIEW_DIR")
            if preview_dir:
                Path(preview_dir).mkdir(parents=True, exist_ok=True)
                for width in (900, 1280):
                    root.setProperty("width", width)
                    root.setProperty("height", 760)
                    QTest.qWait(900)
                    self.assertTrue(root.grabWindow().save(str(Path(preview_dir) / f"home-mixes-{width}.png")))
            self.assertFalse([error for error in errors if "Main.qml" in error and "Error transferring" not in error], errors)

    def test_recent_played_renders_as_modern_grid_without_nested_scroll(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
            with patch.object(module, "FirebaseDesktopClient", return_value=SimpleNamespace(refresh_token="", configured=False)):
                bridge = module.MusicBoxBridge(settings=settings, load_startup=False)
            bridge._user = {"uid": "test-only"}
            colors = ["#E4572E", "#17BEBB", "#FFC914", "#76B041", "#7768AE", "#3A86FF"]
            titles = [
                ("シンデレラ - Cinderella", "Cidergirl"),
                ("狂乱 Hey Kids!! - Kyouran Hey Kids!!", "THE ORAL CIGARETTES"),
                ("センチメートル - Centimeter", "the peggies"),
                ("NIGHT DANCER", "imase"),
                ("少女A", "siinamota"),
                ("Dream lantern (Full Movie Version)", "RADWIMPS"),
            ]
            played = {}
            for idx, (title, artist) in enumerate(titles):
                image = QImage(160, 160, QImage.Format_RGB32)
                image.fill(QColor(colors[idx % len(colors)]))
                path = Path(directory) / f"recent{idx}.png"
                image.save(str(path))
                vid = f"rec{idx:08d}"
                played[vid] = {
                    "id": vid,
                    "title": title,
                    "artist": artist,
                    "subtitle": artist,
                    "thumbnail": QUrl.fromLocalFile(str(path)).toString(),
                    "duration": 210,
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }
            bridge._activity = {"played": played}
            bridge._home_loading = False
            engine, root, errors = self.window_for(bridge)
            try:
                bridge.discoveryChanged.emit()
                bridge.homeLoadingChanged.emit()
                root.setProperty("page", 0)
                root.setProperty("width", 1280)
                root.setProperty("height", 800)
                QTest.qWait(700)

                def items(item):
                    for child in item.childItems():
                        yield child
                        yield from items(child)

                grid = next((it for it in items(root.contentItem()) if it.objectName() == "recentPlayedGrid"), None)
                self.assertIsNotNone(grid)
                self.assertTrue(grid.isVisible())
                cards = [it for it in items(grid) if it.objectName() == "recentCard"]
                self.assertEqual(len(cards), len(titles))
                for card in cards:
                    self.assertGreater(card.width(), 120)
                    self.assertGreater(card.height(), 180)
                preview_dir = os.environ.get("MUSICBOX_UI_PREVIEW_DIR")
                if preview_dir:
                    Path(preview_dir).mkdir(parents=True, exist_ok=True)
                    self.assertTrue(root.grabWindow().save(str(Path(preview_dir) / "desktop-recent-grid.png")))
                self.assertFalse([error for error in errors if "Main.qml" in error and "Error transferring" not in error], errors)
            finally:
                root.close()
                engine.deleteLater()
                APP.processEvents()

if __name__ == "__main__":
    unittest.main()
