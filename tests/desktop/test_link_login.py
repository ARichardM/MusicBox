"""Inicio de sesión por QR en el escritorio: cliente HTTP, espera de la aprobación y adopción de la sesión."""

import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import musicbox_desktop as module  # noqa: E402
import musicbox_link  # noqa: E402

APP = QApplication.instance() or QApplication([])
SESSION = {"google_id_token": "permiso-de-google-" + "x" * 48,
           "user": {"uid": "u1", "email": "persona@example.test", "name": "Persona"}}


class _Handler(BaseHTTPRequestHandler):
    """API mínima: guarda lo que recibe y devuelve lo que el test indique."""

    routes = {}

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        self.routes.setdefault("calls", []).append((self.path, body))
        reply = self.routes.get(self.path, {"ok": True})
        payload = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


class ClientTests(unittest.TestCase):
    def setUp(self):
        _Handler.routes = {}
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        patcher = patch.dict(os.environ, {"MUSICBOX_API_BASE": "http://127.0.0.1:%d" % self.server.server_port})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.server.shutdown)

    def test_start_sends_the_expected_request_and_reads_the_link(self):
        _Handler.routes["/api/auth/link/start"] = {
            "code": "ABC123", "poll_token": "t" * 32, "expires_in": 120,
            "link": "https://openmusicbox.duckdns.org/link/?c=ABC123",
            "qr": "https://openmusicbox.duckdns.org/api/auth/link/qr/ABC123.svg"}
        info = musicbox_link.start()
        self.assertEqual("ABC123", info["code"])
        self.assertEqual([("/api/auth/link/start", {})], _Handler.routes["calls"])

    def test_poll_and_cancel_send_the_code_with_the_watch_token(self):
        _Handler.routes["/api/auth/link/poll"] = {"state": "pending", "expires_in": 90}
        self.assertEqual("pending", musicbox_link.poll("ABC123", "t" * 32)["state"])
        musicbox_link.cancel("ABC123", "t" * 32)
        calls = _Handler.routes["calls"]
        self.assertEqual([{"code": "ABC123", "poll_token": "t" * 32}] * 2, [body for _, body in calls])
        self.assertEqual(["/api/auth/link/poll", "/api/auth/link/cancel"], [path for path, _ in calls])

    def test_api_base_can_be_overridden(self):
        self.assertTrue(musicbox_link.api_base().startswith("http://127.0.0.1:"))
        with patch.dict(os.environ, {"MUSICBOX_API_BASE": "https://ejemplo.test/"}):
            self.assertEqual("https://ejemplo.test", musicbox_link.api_base())


class WaitTests(unittest.TestCase):
    def setUp(self):
        self.seen = []
        self.calls = 0

    def poll_sequence(self, *replies):
        def fake(code, token):
            self.calls += 1
            return replies[min(self.calls - 1, len(replies) - 1)]
        return fake

    def test_returns_the_session_as_soon_as_the_phone_approves(self):
        with patch.object(musicbox_link, "poll", side_effect=self.poll_sequence(
                {"state": "pending"}, {"state": "approved", "session": SESSION})):
            result = musicbox_link.wait("ABC123", "t" * 32, on_state=self.seen.append, interval=0)
        self.assertEqual({"state": "approved", "session": SESSION}, result)
        self.assertEqual(["pending"], self.seen, "se avisa el estado una vez por consulta")

    def test_an_incomplete_approval_is_an_error(self):
        with patch.object(musicbox_link, "poll", side_effect=self.poll_sequence(
                {"state": "approved", "session": {}})):
            result = musicbox_link.wait("ABC123", "t" * 32, interval=0)
        self.assertEqual("error", result["state"])

    def test_expired_and_denied_end_the_wait(self):
        for state in ("expired", "denied"):
            with patch.object(musicbox_link, "poll", side_effect=self.poll_sequence({"state": state})):
                self.assertEqual({"state": state}, musicbox_link.wait("ABC123", "t" * 32, interval=0))

    def test_network_cuts_do_not_cancel_the_wait(self):
        def flaky(code, token):
            self.calls += 1
            if self.calls == 1:
                raise OSError("sin red")
            return {"state": "approved", "session": SESSION}
        with patch.object(musicbox_link, "poll", side_effect=flaky):
            self.assertEqual("approved", musicbox_link.wait("ABC123", "t" * 32, interval=0)["state"])

    def test_the_wait_can_be_cancelled(self):
        stop = threading.Event()
        with patch.object(musicbox_link, "poll", side_effect=lambda code, token: {"state": "pending"}):
            stop.set()
            self.assertEqual({"state": "cancelled"}, musicbox_link.wait("ABC123", "t" * 32, stop=stop, interval=0))

    def test_the_deadline_ends_the_wait(self):
        with patch.object(musicbox_link, "poll", side_effect=lambda code, token: {"state": "pending"}):
            self.assertEqual({"state": "expired"}, musicbox_link.wait("ABC123", "t" * 32, interval=0, timeout=0.05))


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        settings = QSettings(str(Path(self.temporary.name) / "settings.ini"), QSettings.IniFormat)
        settings.setValue("muted", True)
        with patch.object(module, "FirebaseDesktopClient",
                          return_value=SimpleNamespace(refresh_token="", configured=False)):
            self.bridge = module.MusicBoxBridge(settings=settings, load_startup=False)
        self.addCleanup(self.bridge.deleteLater)
        for timer in (self.bridge._listening_timer, self.bridge._device_timer,
                      self.bridge._playback_session_timer, self.bridge._prefetch_timer):
            timer.stop()

    def wait(self, condition, timeout=4000):
        deadline = time.monotonic() + timeout / 1000
        while time.monotonic() < deadline:
            APP.processEvents()
            if condition():
                return True
            QTest.qWait(10)
        return False

    def test_the_link_login_shows_the_qr_and_adopts_the_approved_session(self):
        info = {"code": "ABC123", "poll_token": "t" * 32, "qr": "https://ejemplo.test/qr.svg",
                "link": "https://ejemplo.test/link/?c=ABC123"}
        class Cloud:
            refresh_token = ""

            def __init__(self):
                self.tokens = []

            def sign_in_with_id_token(self, token):
                self.tokens.append(token)
                self.refresh_token = "refresh-adoptado-0123456789"
                return {"uid": "u1", "email": "a@b.test"}

            def load_state(self):
                return {"playlists": {"playlists": {}}}

        cloud = Cloud()
        self.bridge._cloud = cloud
        release = threading.Event()

        def held_wait(*args, **kwargs):
            release.wait(3)
            return {"state": "approved", "session": SESSION}

        with patch.object(musicbox_link, "start", return_value=info), \
                patch.object(musicbox_link, "wait", side_effect=held_wait):
            self.bridge.startLinkLogin()
            self.assertEqual("starting", self.bridge.linkState)
            self.assertTrue(self.wait(lambda: self.bridge.linkState == "waiting"))
            self.assertEqual("https://ejemplo.test/qr.svg", self.bridge.linkQr)
            self.assertEqual("ABC123", self.bridge.linkCode)
            release.set()
            self.assertTrue(self.wait(lambda: (self.bridge._user or {}).get("uid") == "u1"))
        self.assertEqual([SESSION["google_id_token"]], cloud.tokens)
        self.assertTrue(self.bridge.authenticated)

    def test_a_failure_starting_the_link_is_reported_and_can_be_retried(self):
        with patch.object(musicbox_link, "start", side_effect=RuntimeError("sin servidor")):
            self.bridge.startLinkLogin()
            self.assertTrue(self.wait(lambda: self.bridge.linkState == "error"))
        self.assertIn("sin servidor", self.bridge.linkError)
        self.assertFalse(self.bridge._link_busy)
        with patch.object(musicbox_link, "start", return_value={"code": "ABC123", "poll_token": "t" * 32}), \
                patch.object(musicbox_link, "wait", return_value={"state": "expired"}):
            self.bridge.startLinkLogin()
            self.assertTrue(self.wait(lambda: self.bridge.linkState == "expired"))
        self.assertTrue(self.bridge.linkError)

    def test_cancelling_clears_the_panel_and_tells_the_server(self):
        cancelled, release = [], threading.Event()

        def held_wait(*args, **kwargs):
            release.wait(3)
            return {"state": "cancelled"}

        with patch.object(musicbox_link, "start", return_value={"code": "ABC123", "poll_token": "t" * 32,
                                                                "qr": "https://ejemplo.test/qr.svg"}), \
                patch.object(musicbox_link, "wait", side_effect=held_wait), \
                patch.object(musicbox_link, "cancel", side_effect=lambda code, token: cancelled.append(code)):
            self.bridge.startLinkLogin()
            self.assertTrue(self.wait(lambda: self.bridge.linkState == "waiting"))
            self.bridge.cancelLinkLogin()
            self.assertEqual("", self.bridge.linkState)
            self.assertTrue(self.wait(lambda: cancelled == ["ABC123"]))
        release.set()

    def test_the_panel_ignores_start_requests_while_one_is_running(self):
        release = threading.Event()

        def held_wait(*args, **kwargs):
            release.wait(3)
            return {"state": "pending"}

        with patch.object(musicbox_link, "start",
                          return_value={"code": "ABC123", "poll_token": "t" * 32}) as start, \
                patch.object(musicbox_link, "wait", side_effect=held_wait):
            self.bridge.startLinkLogin()
            self.assertTrue(self.wait(lambda: self.bridge.linkState == "waiting"))
            self.bridge.startLinkLogin()
            self.assertEqual(1, start.call_count)
        release.set()
        self.bridge.cancelLinkLogin()

    def test_results_from_a_cancelled_attempt_cannot_replace_a_retried_code(self):
        release = threading.Event()
        info = {"code": "SECOND", "poll_token": "test-token", "expires_in": 120}
        with patch.object(musicbox_link, "start", return_value=info), \
                patch.object(musicbox_link, "wait", side_effect=lambda *a, **kw: (release.wait(3), {"state": "cancelled"})[1]), \
                patch.object(musicbox_link, "cancel"):
            self.bridge.startLinkLogin()
            self.assertTrue(self.wait(lambda: self.bridge.linkState == "waiting"))
            old = self.bridge._link_generation
            self.bridge.cancelLinkLogin()
            self.bridge.startLinkLogin()
            self.assertTrue(self.wait(lambda: self.bridge.linkCode == "SECOND"))
            self.bridge._apply_link_result({"state": "error", "message": "Error antiguo"}, old)
            self.bridge._apply_link_result({"state": "approved", "session": SESSION}, old)
            self.assertEqual(self.bridge.linkState, "waiting")
            self.assertFalse(self.bridge.authBusy)
            self.bridge.cancelLinkLogin()
            release.set()

    def test_expiry_renews_a_valid_code_and_offer_refresh_when_limit_is_reached(self):
        release = threading.Event()
        self.bridge._cloud.configured = True
        tickets = [{"code": code, "poll_token": "test-token", "expires_in": 12}
                   for code in ("FIRST1", "SECOND")]
        with patch.object(musicbox_link, "start", side_effect=tickets), \
                patch.object(musicbox_link, "wait", side_effect=lambda *a, **kw: (release.wait(3), {"state": "cancelled"})[1]):
            self.bridge.startLinkLogin()
            self.assertTrue(self.wait(lambda: self.bridge.linkCode == "FIRST1"))
            self.assertEqual(self.bridge.linkRemaining, 12)
            self.bridge._link_started_at -= 12
            self.bridge._link_expires_at = time.monotonic() - 1
            self.bridge._tick_link_countdown()
            self.assertTrue(self.wait(lambda: self.bridge.linkCode == "SECOND"))
            self.assertEqual(self.bridge._link_auto_retries, 1)
            self.bridge._link_auto_retries = 3
            self.bridge._link_started_at -= 12
            self.bridge._link_expires_at = time.monotonic() - 1
            self.bridge._tick_link_countdown()
            self.assertEqual(self.bridge.linkState, "expired")
            self.assertFalse(self.bridge._link_busy)
            release.set()


if __name__ == "__main__":
    unittest.main()
