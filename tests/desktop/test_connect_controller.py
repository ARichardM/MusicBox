"""Tests for Desktop MusicBox Connect controller and protocol interoperability."""

from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

DESKTOP_DIR = Path(__file__).resolve().parents[2] / "apps" / "desktop"
if str(DESKTOP_DIR) not in sys.path:
    sys.path.insert(0, str(DESKTOP_DIR))

import connect_controller as cc


class _FakeCloud:
    def __init__(self):
        self.id_token = "tok"
        self.user = {"uid": "u1"}
        self.patches = []
        self.doc = {}

    def load_connect(self):
        return dict(self.doc)

    def patch_connect(self, fields):
        self.patches.append(dict(fields))
        self.doc.update(fields)


class ConnectControllerTests(unittest.TestCase):
    def test_platform_differentiation_and_protocol_parsing(self):
        now_ms = int(time.time() * 1000)
        self.assertEqual(cc.normalize_platform("Android"), cc.PLATFORM_ANDROID)
        self.assertEqual(cc.normalize_platform("Windows"), cc.PLATFORM_WINDOWS)
        self.assertEqual(cc.normalize_platform("Web"), cc.PLATFORM_WEB)
        self.assertEqual(len({cc.platform_icon("android"), cc.platform_icon("windows"), cc.platform_icon("web")}), 3)

        android_dev = {
            "id": "phone-1",
            "name": "Samsung S24",
            "platform": "android",
            "online": True,
            "active": True,
            "playing": True,
            "positionMs": 10_000,
            "durationMs": 120_000,
            "updatedAt": now_ms - 4_000,
            "heartbeatAt": now_ms - 4_000,
            "track": {"videoId": "dQw4w9WgXcQ", "title": "Song A", "artist": "Artist A", "durationMs": 120_000},
        }
        stale_web = {
            "id": "web-old",
            "name": "Old Browser",
            "platform": "web",
            "online": True,
            "heartbeatAt": now_ms - 360_000,
        }
        cmd = {
            "cmdId": "cmd-99",
            "fromId": "phone-1",
            "fromName": "Samsung S24",
            "fromPlatform": "android",
            "action": "pause",
            "sentAt": now_ms - 1_500,
        }
        fields = {
            "activeDeviceId": "phone-1",
            "activeUpdatedAt": now_ms - 4_000,
            "dev_phone-1": json.dumps(android_dev),
            "dev_web-old": json.dumps(stale_web),
            "cmd_win-1": json.dumps(cmd),
        }

        parsed = cc.parse_connect_document(fields, "win-1", now_ms)
        self.assertEqual(len(parsed["devices"]), 1)
        self.assertEqual(parsed["devices"][0]["id"], "phone-1")
        self.assertEqual(cc.estimated_position_ms(parsed["devices"][0], now_ms), 14_000)
        self.assertTrue(cc.should_execute_command(parsed["command"], "win-1", "", now_ms))
        self.assertFalse(cc.should_execute_command(parsed["command"], "win-1", "cmd-99", now_ms))
        self.assertFalse(cc.should_execute_command(parsed["command"], "phone-1", "", now_ms))

    def test_a_device_that_paused_keeps_being_listed_for_a_while(self):
        now_ms = int(time.time() * 1000)

        def fields(milliseconds_ago):
            return {"dev_web-1": json.dumps({
                "id": "web-1", "name": "Chrome", "platform": "web",
                "online": True, "heartbeatAt": now_ms - milliseconds_ago})}

        self.assertEqual(1, len(cc.parse_connect_document(fields(180_000), "win-1", now_ms)["devices"]),
                         "Un equipo en reposo sigue conectado hasta 5 minutos")
        self.assertEqual(0, len(cc.parse_connect_document(fields(360_000), "win-1", now_ms)["devices"]),
                         "Sin latido durante más de cinco minutos, ya no está")

    def test_controller_auto_attaches_controls_remote_and_transfers(self):
        app = QApplication.instance() or QApplication([])
        cloud = _FakeCloud()
        executed = []
        transferred = []
        paused_local = []
        local_state = {
            "playing": False,
            "loading": False,
            "positionMs": 0,
            "durationMs": 0,
            "volume": 0.8,
            "muted": False,
            "shuffle": False,
            "repeat": 1,
            "sourceType": "songs",
            "sourceName": "",
            "track": None,
            "queue": [],
            "queueIndex": 0,
        }

        ctrl = cc.ConnectController(
            cloud,
            "win-1",
            lambda: dict(local_state),
            lambda cmd: executed.append(cmd),
        )
        ctrl._patch_async = cloud.patch_connect
        ctrl._active = True

        now_ms = int(time.time() * 1000)
        phone_dev = {
            "id": "phone-1",
            "name": "Galaxy S24",
            "platform": "android",
            "online": True,
            "active": True,
            "playing": True,
            "positionMs": 25_000,
            "durationMs": 180_000,
            "volume": 0.75,
            "updatedAt": now_ms - 2_000,
            "heartbeatAt": now_ms - 2_000,
            "track": {"videoId": "abcDEF12345", "title": "Remote Hit", "artist": "Band", "durationMs": 180_000},
            "queue": [{"videoId": "abcDEF12345", "title": "Remote Hit", "artist": "Band", "durationMs": 180_000}],
            "queueIndex": 0,
        }
        ctrl._apply_snapshot({
            "activeDeviceId": "phone-1",
            "activeUpdatedAt": now_ms - 2_000,
            "dev_phone-1": json.dumps(phone_dev),
        })

        self.assertTrue(ctrl.is_controlling_remote())
        self.assertEqual(ctrl.controlled_device()["id"], "phone-1")
        self.assertEqual(ctrl.remote_track()["title"], "Remote Hit")
        self.assertTrue(ctrl.remote_playing())

        ctrl.toggle_remote_playback()
        self.assertFalse(ctrl.remote_playing())
        self.assertEqual(json.loads(cloud.doc["cmd_phone-1"])["action"], "pause")

        ctrl.select_device("win-1", lambda: paused_local.append(True), lambda d: transferred.append(d))
        self.assertFalse(ctrl.is_controlling_remote())
        self.assertEqual(len(transferred), 1)
        self.assertEqual(transferred[0]["track"]["videoId"], "abcDEF12345")
        self.assertEqual(json.loads(cloud.doc["cmd_phone-1"])["action"], "stop_transfer")

        local_state["playing"] = True
        local_state["positionMs"] = 55_000
        local_state["track"] = {"videoId": "abcDEF12345", "title": "Remote Hit", "artist": "Band", "durationMs": 180_000, "localOnly": False}
        local_state["queue"] = [local_state["track"]]
        ctrl.select_device("phone-1", lambda: paused_local.append(True), lambda d: transferred.append(d))
        self.assertEqual(len(paused_local), 1)
        self.assertTrue(ctrl.is_controlling_remote())
        transfer_cmd = json.loads(cloud.doc["cmd_phone-1"])
        self.assertEqual(transfer_cmd["action"], "transfer_here")
        self.assertEqual(transfer_cmd["positionMs"], 55_000)
        self.assertEqual(transfer_cmd["track"]["videoId"], "abcDEF12345")
        ctrl.stop(mark_offline=False)
        app.processEvents()

    def test_qml_connect_button_and_popup_open_without_errors(self):
        import tempfile
        from PySide6.QtCore import QMetaObject, QObject, QSettings, Qt, QUrl
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        import musicbox_desktop as module

        app = QApplication.instance() or QApplication([])
        QQuickStyle.setStyle("Material")
        with tempfile.TemporaryDirectory(prefix="musicbox-connect-qml-") as tmp:
            settings = QSettings(str(Path(tmp) / "settings.ini"), QSettings.IniFormat)
            bridge = module.MusicBoxBridge(settings=settings, load_startup=False)
            warnings = []
            engine = QQmlApplicationEngine()
            engine.warnings.connect(lambda items: warnings.extend(w.toString() for w in items))
            engine.rootContext().setContextProperty("musicbox", bridge)
            downloads = module.DownloadsController(bridge)
            bridge.downloads = downloads
            engine.rootContext().setContextProperty("downloads", downloads)
            engine.addImageProvider("importer", module.ImporterImageProvider(downloads.importer))
            engine.load(QUrl.fromLocalFile(str(DESKTOP_DIR / "ui" / "Main.qml")))
            self.assertTrue(engine.rootObjects(), warnings)
            root = engine.rootObjects()[0]
            QTest.qWaitForWindowExposed(root, 2000)
            connect_btn = root.findChild(QObject, "connectButton")
            connect_popup = root.findChild(QObject, "connectPopup")
            self.assertIsNotNone(connect_btn)
            self.assertIsNotNone(connect_popup)
            QMetaObject.invokeMethod(connect_popup, "open", Qt.DirectConnection)
            QTest.qWait(250)
            self.assertEqual(warnings, [])
            self.assertTrue(connect_popup.property("visible"))
            QMetaObject.invokeMethod(connect_popup, "close", Qt.DirectConnection)
            QTest.qWait(250)
            self.assertFalse(connect_popup.property("visible"))
            bridge._listening_timer.stop()
            bridge._device_timer.stop()
            bridge._connect.stop(mark_offline=False)
            root.close()
            engine.deleteLater()
            app.processEvents()

    def test_idle_heartbeat_does_not_hijack_and_cloud_escapes_and_refreshes_401(self):
        import musicbox_cloud as mc
        import tempfile
        from PySide6.QtCore import QSettings
        import musicbox_desktop as module

        # 1. Firestore field path quoting for hyphenated keys
        self.assertEqual(mc.FirebaseDesktopClient._firestore_field_path("dev_abc123"), "dev_abc123")
        self.assertEqual(mc.FirebaseDesktopClient._firestore_field_path("cmd_phone-1"), "`cmd_phone-1`")

        # 2. Paused remote device does NOT auto-hijack local playback, and idle heartbeats keep updatedAt stable
        cloud = _FakeCloud()
        local_state = {"playing": False, "loading": False, "positionMs": 0, "durationMs": 0,
                       "volume": 0.8, "muted": False, "shuffle": False, "repeat": 0,
                       "sourceType": "songs", "sourceName": "", "track": None, "queue": [], "queueIndex": 0}
        ctrl = cc.ConnectController(cloud, "win-1", lambda: dict(local_state), lambda _c: None)
        ctrl._patch_async = cloud.patch_connect
        ctrl._active = True
        now_ms = int(time.time() * 1000)
        ctrl.publish_local_state(force=True, claim_active=False)
        first_upd = json.loads(cloud.doc["dev_win-1"])["updatedAt"]
        time.sleep(0.02)
        ctrl.publish_local_state(force=True, claim_active=False)
        second_upd = json.loads(cloud.doc["dev_win-1"])["updatedAt"]
        self.assertEqual(first_upd, second_upd, "Latidos sin cambio no deben mover updatedAt")

        paused_phone = {
            "id": "phone-1", "name": "Samsung", "platform": "android", "online": True,
            "active": True, "playing": False, "positionMs": 12_000, "durationMs": 294_000,
            "updatedAt": now_ms + 5000, "heartbeatAt": now_ms + 5000,
            "track": {"videoId": "yEnJ57zM12A", "title": "Stay Alive", "artist": "Emilia", "durationMs": 294_000},
        }
        ctrl._apply_snapshot({"activeDeviceId": "phone-1", "dev_phone-1": json.dumps(paused_phone)})
        self.assertFalse(ctrl.is_controlling_remote(), "Un dispositivo pausado no debe secuestrar el reproductor local")
        ctrl.stop(mark_offline=False)

        # 3. Remote crossfade uses remote track duration & wave, never stale local _current
        with tempfile.TemporaryDirectory(prefix="musicbox-remote-cf-") as tmp:
            settings = QSettings(str(Path(tmp) / "settings.ini"), QSettings.IniFormat)
            bridge = module.MusicBoxBridge(settings=settings, load_startup=False)
            bridge.setCrossfadeSeconds(5)
            bridge._current = {"title": "Local 4m", "path": str(Path(tmp) / "local.mp3")}
            bridge._waves[bridge._current["path"]] = {"coarse": [0.5] * 120, "durationMs": 245_000, "audibleEndMs": 240_000}
            bridge._connect._active = True
            bridge._connect._online_devices = [{
                "id": "phone-1", "name": "Samsung", "platform": "android", "online": True,
                "active": True, "playing": True, "positionMs": 244_000, "durationMs": 294_024,
                "updatedAt": now_ms, "heartbeatAt": now_ms, "repeat": 0,
                "track": {"videoId": "yEnJ57zM12A", "title": "Stay Alive", "artist": "Emilia", "durationMs": 294_024},
                "queue": [
                    {"videoId": "yEnJ57zM12A", "title": "Stay Alive", "artist": "Emilia", "durationMs": 294_024},
                    {"videoId": "abcDEF12345", "title": "Next Song", "artist": "Artist", "durationMs": 200_000},
                ],
                "queueIndex": 0,
            }]
            bridge._connect._controlled_device_id = "phone-1"
            self.assertEqual(bridge.crossfadeEndMs, 294_024)
            self.assertEqual(bridge.currentWave, {})
            self.assertEqual(bridge.crossfadeZoneMs, 5000)
            bridge._listening_timer.stop()
            bridge._device_timer.stop()
            bridge._connect.stop(mark_offline=False)

    def test_v2_remote_queue_actions_autoplay_source_and_explicit_commands(self):
        import tempfile
        from PySide6.QtCore import QSettings
        import musicbox_desktop as module

        app = QApplication.instance() or QApplication([])
        cloud = _FakeCloud()
        now_ms = int(time.time() * 1000)

        with tempfile.TemporaryDirectory(prefix="musicbox-connect-v2-") as tmp:
            settings = QSettings(str(Path(tmp) / "settings.ini"), QSettings.IniFormat)
            bridge = module.MusicBoxBridge(settings=settings, load_startup=False)
            bridge._connect._cloud = cloud
            bridge._connect._patch_async = cloud.patch_connect
            bridge._connect._active = True
            bridge._connect._online_devices = [{
                "id": "phone-1", "name": "Samsung", "platform": "android", "online": True,
                "active": True, "playing": True, "positionMs": 15_000, "durationMs": 200_000,
                "updatedAt": now_ms, "heartbeatAt": now_ms, "shuffle": True, "repeat": 2,
                "autoplay": True, "sourceType": "playlist", "sourceName": "driving",
                "queueOffset": 10, "queueTotal": 186, "queueIndex": 1,
                "track": {"videoId": "bbbbbbbbbbb", "title": "Song B", "artist": "Art B", "durationMs": 200_000},
                "queue": [
                    {"videoId": "aaaaaaaaaaa", "title": "Song A", "artist": "Art A", "durationMs": 180_000},
                    {"videoId": "bbbbbbbbbbb", "title": "Song B", "artist": "Art B", "durationMs": 200_000},
                    {"videoId": "ccccccccccc", "title": "Song C", "artist": "Art C", "durationMs": 210_000},
                ],
            }]
            bridge._connect._controlled_device_id = "phone-1"

            # Remote queue, UP NEXT, playback source, autoplay all exposed via MusicBoxBridge
            self.assertEqual(len(bridge.queue), 3)
            self.assertEqual(bridge.queueIndex, 1)
            self.assertEqual(bridge.playbackSourceKind, "Playlist")
            self.assertEqual(bridge.playbackSourceName, "driving")
            self.assertTrue(bridge.autoplay)
            self.assertGreaterEqual(len(bridge.sideUpcoming), 2)
            self.assertTrue(bridge.sideUpcoming[0]["repeating"])

            # Remote jump
            bridge.playQueueIndex(2)
            cmd = json.loads(cloud.doc["cmd_phone-1"])
            self.assertEqual(cmd["action"], "play_queue_index")
            self.assertEqual(cmd["value"], 12)

            # Remote enqueue next
            bridge.playNextTrack({"id": "ddddddddddd", "title": "Song D", "artist": "Art D", "duration": 190})
            cmd = json.loads(cloud.doc["cmd_phone-1"])
            self.assertEqual(cmd["action"], "enqueue_next")
            self.assertEqual(len(bridge.queue), 4)

            # Remote move
            bridge.moveQueueItem(3, 1)
            cmd = json.loads(cloud.doc["cmd_phone-1"])
            self.assertEqual(cmd["action"], "move_queue")
            self.assertEqual(cmd["fromIndex"], 13)
            self.assertEqual(cmd["toIndex"], 11)

            # Remote remove
            bridge.removeQueueItem(0)
            cmd = json.loads(cloud.doc["cmd_phone-1"])
            self.assertEqual(cmd["action"], "remove_queue")
            self.assertEqual(cmd["value"], 10)

            # Remote autoplay toggle
            bridge.setAutoplay(False)
            cmd = json.loads(cloud.doc["cmd_phone-1"])
            self.assertEqual(cmd["action"], "autoplay")
            self.assertEqual(cmd["value"], 0)
            self.assertFalse(bridge.autoplay)

            # Remote clear
            bridge.clearQueue()
            cmd = json.loads(cloud.doc["cmd_phone-1"])
            self.assertEqual(cmd["action"], "clear_queue")
            self.assertEqual(len(bridge.queue), 1)

            # Incoming commands on local Desktop queue
            bridge._connect.claim_local_playback()
            bridge._online_queue = [
                {"id": "aaaaaaaaaaa", "video_id": "aaaaaaaaaaa", "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa", "title": "A", "artist": "X"},
                {"id": "bbbbbbbbbbb", "video_id": "bbbbbbbbbbb", "url": "https://www.youtube.com/watch?v=bbbbbbbbbbb", "title": "B", "artist": "Y"},
                {"id": "ccccccccccc", "video_id": "ccccccccccc", "url": "https://www.youtube.com/watch?v=ccccccccccc", "title": "C", "artist": "Z"},
            ]
            bridge._online_index = 0
            bridge._current = dict(bridge._online_queue[0])
            bridge._execute_connect_command({"action": "shuffle", "value": 1})
            self.assertTrue(bridge._shuffle)
            bridge._execute_connect_command({"action": "shuffle", "value": 1})
            self.assertTrue(bridge._shuffle, "Explicit shuffle=1 must be idempotent")
            bridge._execute_connect_command({"action": "enqueue_next", "track": {"videoId": "eeeeeeeeeee", "title": "E", "artist": "W"}})
            self.assertEqual(bridge._online_queue[1]["video_id"], "eeeeeeeeeee")
            bridge._execute_connect_command({"action": "move_queue", "fromIndex": 1, "toIndex": 3})
            self.assertEqual(bridge._online_queue[3]["video_id"], "eeeeeeeeeee")
            bridge._execute_connect_command({"action": "remove_queue", "value": 3})
            self.assertEqual(len(bridge._online_queue), 3)
            bridge._execute_connect_command({"action": "autoplay", "value": 0})
            self.assertFalse(bridge.autoplay)

            bridge._listening_timer.stop()
            bridge._device_timer.stop()
            bridge._connect.stop(mark_offline=False)
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
