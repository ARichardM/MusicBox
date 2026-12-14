"""Inicio de sesión por QR: un solo uso, caducidad corta y la sesión solo la cobra quien pidió el enlace."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "web" / "backend"))
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import auth_link  # noqa: E402

SESSION = {"google_id_token": "permiso-de-google-" + "x" * 48,
           "user": {"uid": "u1", "email": "persona@example.test", "name": "Persona"}}


class AuthLinkTests(unittest.TestCase):
    def setUp(self):
        auth_link.reset()
        application = FastAPI()
        application.include_router(auth_link.router)
        self.client = TestClient(application)

    def tearDown(self):
        auth_link.reset()

    def start(self):
        response = self.client.post("/api/auth/link/start")
        self.assertEqual(200, response.status_code)
        return response.json()

    def poll(self, data, token=None):
        return self.client.post("/api/auth/link/poll",
                                json={"code": data["code"], "poll_token": token or data["poll_token"]})

    def approve(self, data, session=None):
        return self.client.post("/api/auth/link/approve",
                                json={"code": data["code"], "session": session or SESSION})

    def test_start_returns_a_short_code_a_watch_token_and_a_link(self):
        data = self.start()
        self.assertRegex(data["code"], r"^[A-Z0-9]{6}$")
        self.assertGreaterEqual(len(data["poll_token"]), 20)
        self.assertEqual(120, data["expires_in"])
        self.assertTrue(data["link"].endswith("/link/?c=" + data["code"]))
        self.assertTrue(data["qr"].endswith("/api/auth/link/qr/" + data["code"] + ".svg"))

    def test_polling_waits_until_the_phone_approves_and_delivers_the_session(self):
        data = self.start()
        self.assertEqual("pending", self.poll(data).json()["state"])
        self.assertEqual(200, self.approve(data).status_code)
        approved = self.poll(data)
        self.assertEqual(200, approved.status_code)
        self.assertEqual("approved", approved.json()["state"])
        self.assertEqual(SESSION["google_id_token"], approved.json()["session"]["google_id_token"])
        self.assertEqual("u1", approved.json()["session"]["user"]["uid"])

    def test_the_session_is_delivered_only_once(self):
        data = self.start()
        self.approve(data)
        self.assertEqual("approved", self.poll(data).json()["state"])
        self.assertEqual("expired", self.poll(data).json()["state"], "La sesión no puede quedar guardada")

    def test_a_wrong_watch_token_cannot_collect_the_session(self):
        data = self.start()
        self.approve(data)
        self.assertEqual(403, self.poll(data, token="x" * 32).status_code)
        self.assertEqual("approved", self.poll(data).json()["state"], "El intento fallido no gasta el enlace")

    def test_unknown_codes_and_double_approvals_are_rejected(self):
        data = self.start()
        unknown = self.client.post("/api/auth/link/approve",
                                   json={"code": "ZZZZZZ", "session": SESSION})
        self.assertEqual(404, unknown.status_code)
        self.assertEqual(200, self.approve(data).status_code)
        self.assertEqual(409, self.approve(data).status_code, "Un enlace aprobado no se reutiliza")

    def test_expired_links_are_dropped(self):
        original = auth_link.TTL_SECONDS
        auth_link.TTL_SECONDS = 0
        try:
            data = self.start()
        finally:
            auth_link.TTL_SECONDS = original
        self.assertEqual("expired", self.poll(data).json()["state"])
        self.assertEqual(404, self.approve(data).status_code)

    def test_cancel_removes_the_pending_link(self):
        data = self.start()
        self.assertEqual(200, self.client.post("/api/auth/link/cancel",
                                               json={"code": data["code"],
                                                     "poll_token": data["poll_token"]}).status_code)
        self.assertEqual("expired", self.poll(data).json()["state"])
        self.assertEqual(0, auth_link.pending_count())

    def test_cancel_with_a_foreign_token_keeps_the_link(self):
        data = self.start()
        self.client.post("/api/auth/link/cancel", json={"code": data["code"], "poll_token": "y" * 32})
        self.assertEqual(1, auth_link.pending_count())
        self.assertEqual("pending", self.poll(data).json()["state"])

    def test_qr_is_a_real_svg_and_garbage_is_rejected(self):
        data = self.start()
        image = self.client.get("/api/auth/link/qr/" + data["code"] + ".svg")
        self.assertEqual(200, image.status_code)
        self.assertEqual("image/svg+xml", image.headers["content-type"])
        self.assertIn("<svg", image.text)
        self.assertIn('xmlns="http://www.w3.org/2000/svg"', image.text,
                      "El SVG debe ser un documento propio para poder mostrarse dentro de un <img>")
        self.assertEqual(404, self.client.get("/api/auth/link/qr/BAD.svg").status_code)

    def test_malformed_requests_are_rejected_before_touching_the_store(self):
        self.assertEqual(422, self.client.post("/api/auth/link/poll",
                                               json={"code": "ABC", "poll_token": "z" * 32}).status_code)
        self.assertEqual(422, self.client.post("/api/auth/link/approve",
                                               json={"code": "ABCDEF",
                                                     "session": {"google_id_token": "corto"}}).status_code)
        self.assertEqual(0, auth_link.pending_count())

    def test_pending_links_are_bounded(self):
        original = auth_link.MAX_PENDING
        auth_link.MAX_PENDING = 2
        try:
            self.start()
            self.start()
            self.assertEqual(429, self.client.post("/api/auth/link/start").status_code)
        finally:
            auth_link.MAX_PENDING = original


class WiredAppTests(unittest.TestCase):
    def test_the_real_web_app_serves_the_qr_endpoints(self):
        import api  # El módulo real: comprueba que el router quedó incluido.

        auth_link.reset()
        self.addCleanup(auth_link.reset)
        client = TestClient(api.app)
        started = client.post("/api/auth/link/start")
        self.assertEqual(200, started.status_code)
        code = started.json()["code"]
        self.assertEqual("image/svg+xml",
                         client.get("/api/auth/link/qr/" + code + ".svg").headers["content-type"])
        self.assertEqual("pending",
                         client.post("/api/auth/link/poll",
                                     json={"code": code,
                                           "poll_token": started.json()["poll_token"]}).json()["state"])

    def test_tickets_are_shared_across_multiple_worker_processes(self):
        import json
        import os
        import subprocess
        import tempfile
        from pathlib import Path

        backend_dir = str(Path(__file__).resolve().parents[2] / "apps" / "web" / "backend")
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ)
            env["PYTHONPATH"] = backend_dir
            env["MUSICBOX_AUTH_LINK_DB"] = str(Path(directory) / "workers.sqlite3")
            run = lambda snippet: json.loads(subprocess.check_output([sys.executable, "-c", snippet], env=env).decode("utf-8"))
            ticket = run("import json, auth_link; print(json.dumps(auth_link.start()))")
            code = ticket["code"]
            token = ticket["poll_token"]
            self.assertEqual("pending", run(f"import json, auth_link; print(json.dumps(auth_link.poll({code!r}, {token!r})))")["state"])
            fake_id = "x" * 60
            self.assertTrue(run(f"import json, auth_link; print(json.dumps(auth_link.approve({code!r}, {{'google_id_token': {fake_id!r}}})))")["ok"])
            approved = run(f"import json, auth_link; print(json.dumps(auth_link.poll({code!r}, {token!r})))")
            self.assertEqual("approved", approved["state"])
            self.assertEqual(fake_id, approved["session"]["google_id_token"])
            self.assertEqual("expired", run(f"import json, auth_link; print(json.dumps(auth_link.poll({code!r}, {token!r})))")["state"])


if __name__ == "__main__":
    unittest.main()
