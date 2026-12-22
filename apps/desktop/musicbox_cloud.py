"""Google/Firebase session and small Firestore state document for MusicBox Desktop."""

from __future__ import annotations

from email.utils import parsedate_to_datetime
import json
from pathlib import Path
import re
import sys
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


from app_paths import RESOURCE_ROOT

OAUTH_FILE = RESOURCE_ROOT / "desktop_oauth_client.json"
FIREBASE_CONFIG_FILE = RESOURCE_ROOT / "desktop_firebase_config.json"
GOOGLE_SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
]


class StateConflict(RuntimeError):
    """El documento cambió entre la lectura y la escritura; se vuelve a mezclar."""


def _post_json(url, payload, headers=None, method="POST"):
    data = json.dumps(payload).encode("utf-8")
    request = Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})}, method=method)
    try:
        with urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        if exc.code in (409, 412):
            raise StateConflict("El estado cambió durante la sincronización") from exc
        raise RuntimeError(json.loads(detail).get("error", {}).get("message", detail)) from exc


def _api_config():
    config = json.loads(FIREBASE_CONFIG_FILE.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise RuntimeError("La configuración de Firebase para escritorio está incompleta.")
    project_id = str(config.get("project_id", "")).strip()
    api_key = str(config.get("api_key", "")).strip()
    if not project_id or not api_key:
        raise RuntimeError(
            "La configuración de Firebase para escritorio está incompleta.")
    return project_id, api_key


SIGN_IN_DONE_PAGE = (
    "<!doctype html><html><head><meta charset='utf-8'><title>MusicBox</title></head>"
    "<body style=\"margin:0;height:100vh;display:flex;flex-direction:column;align-items:center;"
    "justify-content:center;gap:10px;background:#0E1116;color:#fff;font-family:'Segoe UI',sans-serif\">"
    "<div style='font-size:42px;color:#50E9FF'>&#10003;</div>"
    "<div style='font-size:20px;font-weight:600'>Sesi&oacute;n iniciada / Signed in</div>"
    "<div style='font-size:14px;color:#8E93A3'>Ya puedes cerrar esta pesta&ntilde;a y volver a MusicBox."
    "<br>You can close this tab and return to MusicBox.</div>"
    "<script>setTimeout(function(){window.close()},600)</script></body></html>"
)


class _HtmlRedirectApp:
    """Respuesta de retorno de Google servida como HTML y no como texto plano."""

    def __init__(self, success_message):
        self.last_request_uri = None
        self._success_message = success_message

    def __call__(self, environ, start_response):
        import wsgiref.util
        start_response("200 OK", [("Content-Type", "text/html; charset=utf-8")])
        self.last_request_uri = wsgiref.util.request_uri(environ)
        return [self._success_message.encode("utf-8")]


class FirebaseDesktopClient:
    def __init__(self, refresh_token=""):
        self.project_id, self.api_key = "", ""
        try:
            self.project_id, self.api_key = _api_config()
        except (OSError, ValueError, RuntimeError):
            pass
        self.refresh_token = refresh_token
        self.id_token = ""
        self.user = {}
        self._connect_session = None
        self._token_lock = threading.Lock()
        self.server_time_offset_ms = 0

    def server_now_ms(self) -> int:
        return int(time.time() * 1000) + int(self.server_time_offset_ms)

    def _capture_server_date(self, date_header: str | None):
        if not date_header:
            return
        try:
            server_ms = int(parsedate_to_datetime(date_header).timestamp() * 1000)
            local_ms = int(time.time() * 1000)
            self.server_time_offset_ms = server_ms - local_ms
        except Exception:
            pass

    @staticmethod
    def _firestore_field_path(key: str) -> str:
        text = str(key or "")
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", text):
            return text
        return "`" + text.replace("\\", "\\\\").replace("`", "\\`") + "`"

    def _refresh_token_if_needed(self, failed_token: str) -> bool:
        if not getattr(self, "refresh_token", ""):
            return False
        lock = getattr(self, "_token_lock", None)
        if lock is None:
            lock = threading.Lock()
            self._token_lock = lock
        with lock:
            if self.id_token and self.id_token != failed_token:
                return True
            try:
                return bool(self.restore())
            except Exception:
                return False

    def _http_session(self):
        if self._connect_session is None:
            try:
                import requests
                self._connect_session = requests.Session()
            except Exception:
                self._connect_session = False
        return self._connect_session or None

    @property
    def configured(self):
        return bool(self.project_id and self.api_key and OAUTH_FILE.is_file() and FIREBASE_CONFIG_FILE.is_file())

    def _ensure_api_config(self):
        if self.project_id and self.api_key:
            return
        try:
            self.project_id, self.api_key = _api_config()
        except (OSError, ValueError) as exc:
            raise RuntimeError("El inicio de sesión no está configurado en esta instalación.") from exc

    def sign_in(self):
        self._ensure_api_config()
        if not OAUTH_FILE.is_file():
            raise RuntimeError("El inicio de sesión no está configurado en esta instalación.")
        from google_auth_oauthlib.flow import InstalledAppFlow

        flow = InstalledAppFlow.from_client_secrets_file(
            str(OAUTH_FILE), scopes=GOOGLE_SCOPES)
        import google_auth_oauthlib.flow as flow_module
        original_app = flow_module._RedirectWSGIApp
        flow_module._RedirectWSGIApp = _HtmlRedirectApp
        try:
            credentials = flow.run_local_server(
                host="127.0.0.1", port=0, open_browser=True,
                authorization_prompt_message="", success_message=SIGN_IN_DONE_PAGE)
        finally:
            flow_module._RedirectWSGIApp = original_app
        if not credentials.id_token:
            raise RuntimeError("Google no devolvió un token de identidad.")
        response = _post_json(
            "https://identitytoolkit.googleapis.com/v1/accounts:signInWithIdp?key=" + self.api_key,
            {"postBody": "id_token=" + credentials.id_token + "&providerId=google.com",
             "requestUri": "http://localhost", "returnIdpCredential": True,
             "returnSecureToken": True})
        self._accept(response)
        return self.user

    def sign_in_with_id_token(self, id_token: str):
        """Sesión a partir de un permiso de Google concedido en otro dispositivo (inicio de sesión por QR)."""
        if not id_token:
            raise RuntimeError("La aprobación no trajo un permiso de Google.")
        self._ensure_api_config()
        response = _post_json(
            "https://identitytoolkit.googleapis.com/v1/accounts:signInWithIdp?key=" + self.api_key,
            {"postBody": "id_token=" + id_token + "&providerId=google.com",
             "requestUri": "http://localhost", "returnIdpCredential": True, "returnSecureToken": True})
        self._accept(response)
        return self.user

    def restore(self):
        if not self.refresh_token:
            return None
        self._ensure_api_config()
        body = urlencode({"grant_type": "refresh_token", "refresh_token": self.refresh_token}).encode()
        request = Request("https://securetoken.googleapis.com/v1/token?key=" + self.api_key,
                          data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urlopen(request, timeout=20) as response:
                token = json.loads(response.read().decode("utf-8"))
            self.id_token = token["id_token"]
            self.refresh_token = token.get("refresh_token", self.refresh_token)
            info = _post_json("https://identitytoolkit.googleapis.com/v1/accounts:lookup?key=" + self.api_key,
                              {"idToken": self.id_token})["users"][0]
            self.user = {"uid": info["localId"], "name": info.get("displayName", ""),
                         "email": info.get("email", ""), "photo": info.get("photoUrl", "")}
            return self.user
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            if any(code in detail for code in ("INVALID_REFRESH_TOKEN", "TOKEN_EXPIRED", "USER_DISABLED", "USER_NOT_FOUND")):
                self.id_token = ""
                self.user = {}
                return None
            raise

    def _accept(self, response):
        self.id_token = response["idToken"]
        self.refresh_token = response["refreshToken"]
        self.user = {"uid": response["localId"], "name": response.get("displayName", ""),
                     "email": response.get("email", ""), "photo": response.get("photoUrl", "")}

    def _document_url(self, name="musicbox"):
        uid = self.user["uid"]
        return (f"https://firestore.googleapis.com/v1/projects/{self.project_id}/databases/(default)"
                f"/documents/users/{uid}/state/{name}")

    @staticmethod
    def revocation_field(device_id):
        return "d_" + device_id

    def load_revocations(self):
        """Marcas de cierre de sesión remoto: {campo: milisegundos}."""
        if not self.id_token or not self.user:
            return {}
        document = None
        for attempt in range(2):
            token = self.id_token
            request = Request(self._document_url("revocations"), headers={"Authorization": "Bearer " + token})
            try:
                with urlopen(request, timeout=20) as response:
                    document = json.loads(response.read().decode("utf-8"))
                break
            except HTTPError as exc:
                if exc.code == 404:
                    return {}
                if exc.code == 401 and attempt == 0 and self._refresh_token_if_needed(token):
                    continue
                raise
        if not isinstance(document, dict):
            return {}
        marks = {}
        for key, value in (document.get("fields") or {}).items():
            raw = value.get("integerValue", value.get("doubleValue"))
            if raw is None:
                continue
            try:
                marks[key] = int(float(raw))
            except (TypeError, ValueError):
                pass
        return marks

    def revoke_device(self, device_id, now_ms):
        """Pide a otro dispositivo que cierre su sesión guardada."""
        if not self.id_token or not self.user:
            raise RuntimeError("No hay una sesión activa.")
        field = self.revocation_field(device_id)
        for attempt in range(2):
            token = self.id_token
            try:
                _post_json(self._document_url("revocations") + "?updateMask.fieldPaths=" + field,
                           {"fields": {field: {"integerValue": str(int(now_ms))}}},
                           {"Authorization": "Bearer " + token}, method="PATCH")
                break
            except RuntimeError as exc:
                if attempt == 0 and "UNAUTHENTICATED" in str(exc).upper() and self._refresh_token_if_needed(token):
                    continue
                raise
        def remove_device(state):
            devices = state.get("devices")
            if isinstance(devices, dict):
                devices.pop(device_id, None)
            return state
        self.update_state(remove_device)

    def load_state(self):
        if not self.id_token or not self.user:
            return {}
        for attempt in range(2):
            token = self.id_token
            request = Request(self._document_url(), headers={"Authorization": "Bearer " + token})
            try:
                with urlopen(request, timeout=20) as response:
                    document = json.loads(response.read().decode("utf-8"))
                return json.loads(document.get("fields", {}).get("payload", {}).get("stringValue", "{}"))
            except HTTPError as exc:
                if exc.code == 404:
                    return {}
                if exc.code == 401 and attempt == 0 and self._refresh_token_if_needed(token):
                    continue
                raise
        return {}

    def save_state(self, state):
        if not self.id_token or not self.user:
            return
        for attempt in range(2):
            token = self.id_token
            try:
                _post_json(self._document_url() + "?updateMask.fieldPaths=payload", {
                    "fields": {"payload": {"stringValue": json.dumps(state, ensure_ascii=False, separators=(",", ":"))}}
                }, {"Authorization": "Bearer " + token}, method="PATCH")
                return
            except RuntimeError as exc:
                if attempt == 0 and "UNAUTHENTICATED" in str(exc).upper() and self._refresh_token_if_needed(token):
                    continue
                raise

    def update_state(self, transform, retries=4):
        """Lectura y escritura condicional para no pisar un cambio simultáneo de otro dispositivo."""
        if not self.id_token or not self.user:
            raise RuntimeError("No hay una sesión activa.")
        document_url = self._document_url()
        refreshed = False
        attempt = 0
        while attempt < retries:
            token = self.id_token
            if not token or not self.user or self._document_url() != document_url:
                raise RuntimeError("La sesión cambió durante la sincronización")
            try:
                request = Request(document_url, headers={"Authorization": "Bearer " + token})
                try:
                    with urlopen(request, timeout=20) as response:
                        document = json.loads(response.read().decode("utf-8"))
                    remote = json.loads(document.get("fields", {}).get("payload", {}).get("stringValue", "{}"))
                    version = {"currentDocument.updateTime": document["updateTime"]}
                except HTTPError as exc:
                    if exc.code == 401 and not refreshed and self._refresh_token_if_needed(token):
                        refreshed = True
                        continue
                    if exc.code != 404:
                        raise
                    remote, version = {}, {"currentDocument.exists": "false"}
                state = transform(remote)
                query = urlencode({"updateMask.fieldPaths": "payload", **version})
                _post_json(document_url + "?" + query,
                           {"fields": {"payload": {"stringValue": json.dumps(state, ensure_ascii=False, separators=(",", ":"))}}},
                           {"Authorization": "Bearer " + token}, method="PATCH")
                return state
            except StateConflict:
                attempt += 1
                if attempt >= retries:
                    raise
            except RuntimeError as exc:
                if not refreshed and "UNAUTHENTICATED" in str(exc).upper() and self._refresh_token_if_needed(token):
                    refreshed = True
                    continue
                raise

    def load_connect(self):
        """Lee el documento compacto users/{uid}/state/connect y devuelve {campo: valor}."""
        if not self.id_token or not self.user:
            return {}
        url = self._document_url("connect")
        session = self._http_session()
        document = None
        for attempt in range(2):
            token = self.id_token
            headers = {"Authorization": "Bearer " + token}
            if session is not None:
                response = session.get(url, headers=headers, timeout=10)
                self._capture_server_date(response.headers.get("Date"))
                if response.status_code == 401 and attempt == 0 and self._refresh_token_if_needed(token):
                    continue
                if response.status_code == 404:
                    return {}
                response.raise_for_status()
                document = response.json()
                break
            else:
                request = Request(url, headers=headers)
                try:
                    with urlopen(request, timeout=10) as response:
                        self._capture_server_date(response.headers.get("Date"))
                        document = json.loads(response.read().decode("utf-8"))
                    break
                except HTTPError as exc:
                    if exc.code == 401 and attempt == 0 and self._refresh_token_if_needed(token):
                        continue
                    if exc.code == 404:
                        return {}
                    raise
        raw_fields = (document or {}).get("fields") or {}
        result = {}
        for key, value in raw_fields.items():
            if not isinstance(value, dict):
                continue
            if "stringValue" in value:
                result[key] = value["stringValue"]
            elif "integerValue" in value:
                try:
                    result[key] = int(value["integerValue"])
                except (TypeError, ValueError):
                    pass
            elif "doubleValue" in value:
                try:
                    result[key] = float(value["doubleValue"])
                except (TypeError, ValueError):
                    pass
            elif "booleanValue" in value:
                result[key] = bool(value["booleanValue"])
        return result

    def patch_connect(self, fields):
        """Actualiza campos puntuales en users/{uid}/state/connect sin pisar otros dispositivos."""
        if not self.id_token or not self.user or not fields:
            return
        encoded = {}
        mask = []
        for key, value in fields.items():
            mask.append(("updateMask.fieldPaths", self._firestore_field_path(key)))
            if isinstance(value, bool):
                encoded[key] = {"booleanValue": value}
            elif isinstance(value, int):
                encoded[key] = {"integerValue": str(value)}
            elif isinstance(value, float):
                encoded[key] = {"doubleValue": value}
            else:
                encoded[key] = {"stringValue": str(value)}
        url = self._document_url("connect") + "?" + urlencode(mask)
        body = {"fields": encoded}
        session = self._http_session()
        for attempt in range(2):
            token = self.id_token
            headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
            if session is not None:
                response = session.patch(url, json=body, headers=headers, timeout=10)
                self._capture_server_date(response.headers.get("Date"))
                if response.status_code == 401 and attempt == 0 and self._refresh_token_if_needed(token):
                    continue
                response.raise_for_status()
                return
            else:
                try:
                    _post_json(url, body, {"Authorization": "Bearer " + token}, method="PATCH")
                    return
                except Exception as exc:
                    if attempt == 0 and "UNAUTHENTICATED" in str(exc).upper() and self._refresh_token_if_needed(token):
                        continue
                    raise

