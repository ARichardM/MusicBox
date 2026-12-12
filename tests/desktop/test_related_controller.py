"""Controlador de «Canciones similares»: radio de YouTube Music, sin videos y con detalle legible."""

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication  # noqa: E402

from related_controller import RelatedController  # noqa: E402

APP = QApplication.instance() or QApplication([])


class _Bridge:
    def __init__(self, video_id):
        self.video_id = video_id

    def trackVideoId(self, track):
        return self.video_id


class RelatedControllerTests(unittest.TestCase):
    def wait(self, controller, seconds=3):
        deadline = time.monotonic() + seconds
        while controller.state == "loading" and time.monotonic() < deadline:
            APP.processEvents()
            time.sleep(0.02)

    def test_loads_related_songs_and_drops_videos(self):
        found = [
            {"id": "a", "title": "A", "artist": "X", "kind": "song", "duration": 180},
            {"id": "v", "title": "V", "kind": "video", "duration": 200},
            {"id": "b", "title": "B", "artist": "Y", "kind": "song", "duration": 240},
        ]
        controller = RelatedController(_Bridge("SEED12345678"), finder=lambda video_id, count: found)
        controller.load({"id": "SEED12345678", "title": "Semilla"})
        self.wait(controller)
        self.assertEqual("ready", controller.state)
        self.assertEqual(["a", "b"], [item["id"] for item in controller.results])
        self.assertEqual("X · 3:00", controller.detail(controller.results[0]))
        self.assertEqual("Y · 4:00", controller.detail(controller.results[1]))

    def test_without_a_video_id_is_empty(self):
        controller = RelatedController(_Bridge(""), finder=lambda video_id, count: [])
        controller.load({"path": "C:/musica/a.mp3", "title": "Local"})
        self.wait(controller)
        self.assertEqual("empty", controller.state)
        self.assertEqual([], controller.results)

    def test_an_error_is_reported(self):
        def broken(video_id, count):
            raise RuntimeError("sin red")

        controller = RelatedController(_Bridge("SEED12345678"), finder=broken)
        controller.load({"id": "SEED12345678"})
        self.wait(controller)
        self.assertEqual("error", controller.state)
        self.assertIn("sin red", controller.error)

    def test_reset_returns_to_idle(self):
        controller = RelatedController(_Bridge(""), finder=lambda video_id, count: [{"id": "a", "kind": "song"}])
        controller.load({"id": "SEED12345678"})
        self.wait(controller)
        controller.reset()
        self.assertEqual("idle", controller.state)
        self.assertEqual([], controller.results)


if __name__ == "__main__":
    unittest.main()
