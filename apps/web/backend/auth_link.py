"""Inicio de sesión por QR: un equipo sin sesión pide un código y otro ya autenticado lo aprueba.

El servidor es solo un puente: guarda el permiso de Google durante dos minutos, lo entrega una sola vez al
equipo que tiene el testigo de sondeo y no lo canjea; cada equipo abre su propia sesión con él.
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile
import threading
import time

import segno
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

# Sin 0/O/1/I: el código se puede dictar por teléfono o copiar a mano sin dudas.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 6
TTL_SECONDS = 120
MAX_PENDING = 512
MAX_TOKEN_CHARS = 4096

router = APIRouter(prefix="/api/auth/link", tags=["auth"])


class SessionPayload(BaseModel):
    # Permiso de Google recién concedido en el teléfono: dura una hora y sirve una sola vez en cada equipo.
    google_id_token: str = Field(min_length=40, max_length=MAX_TOKEN_CHARS)
    user: dict = Field(default_factory=dict)


class StartResponse(BaseModel):
    code: str
    poll_token: str
    expires_in: int
    link: str
    qr: str
    qr_svg: str = ""


class PollRequest(BaseModel):
    code: str = Field(min_length=CODE_LENGTH, max_length=CODE_LENGTH)
    poll_token: str = Field(min_length=16, max_length=128)


class ApproveRequest(BaseModel):
    code: str = Field(min_length=CODE_LENGTH, max_length=CODE_LENGTH)
    session: SessionPayload


class CancelRequest(PollRequest):
    pass


_lock = threading.Lock()


def _db_path() -> Path:
    custom = os.environ.get("MUSICBOX_AUTH_LINK_DB", "").strip()
    if custom:
        return Path(custom)
    return Path(tempfile.gettempdir()) / "musicbox_auth_link.sqlite3"


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=5.0, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS auth_link_tickets (
               code TEXT PRIMARY KEY,
               poll_token TEXT NOT NULL,
               expires_at REAL NOT NULL,
               state TEXT NOT NULL DEFAULT 'pending',
               session_json TEXT
           )"""
    )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return conn


def public_base(request: Request | None = None) -> str:
    configured = os.environ.get("MUSICBOX_PUBLIC_URL", "").strip().rstrip("/")
    if configured:
        return configured
    if request is not None:
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
        hostname = host.split(":")[0].lower()
        if host and hostname not in ("testserver", "localhost", "127.0.0.1", "0.0.0.0"):
            proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
            return f"{proto}://{host}".rstrip("/")
    return "https://openmusicbox.duckdns.org"


def public_link(code: str, base: str | None = None) -> str:
    """Dirección que abre el teléfono: se puede teclear a mano si el QR no se puede escanear."""
    return f"{(base or public_base()).rstrip('/')}/link/?c={code}"


def qr_url(code: str, base: str | None = None) -> str:
    return f"{(base or public_base()).rstrip('/')}/api/auth/link/qr/{code}.svg"


def qr_svg(link: str) -> str:
    """QR vectorial: se ve nítido en cualquier pantalla y no necesita Pillow en el servidor."""
    buffer = io.BytesIO()
    # El SVG va como documento propio (con xmlns), porque los navegadores lo cargan dentro de un <img>.
    segno.make(link, error="m").save(buffer, kind="svg", scale=6, border=2,
                                     dark="#111318", light="#FFFFFF")
    return buffer.getvalue().decode("utf-8")


def _prune(conn: sqlite3.Connection, now: float) -> None:
    conn.execute("DELETE FROM auth_link_tickets WHERE expires_at <= ?", (now,))


def _new_code(conn: sqlite3.Connection) -> str:
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        row = conn.execute("SELECT 1 FROM auth_link_tickets WHERE code = ?", (code,)).fetchone()
        if row is None:
            return code


def start(base: str | None = None) -> dict:
    now = time.time()
    with _lock:
        conn = _connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            _prune(conn, now)
            count = conn.execute("SELECT COUNT(*) FROM auth_link_tickets").fetchone()[0]
            if count >= MAX_PENDING:
                conn.execute("ROLLBACK")
                raise HTTPException(status_code=429, detail="Demasiados enlaces pendientes. Prueba en un minuto.")
            code = _new_code(conn)
            poll_token = secrets.token_urlsafe(24)
            conn.execute(
                "INSERT INTO auth_link_tickets (code, poll_token, expires_at, state, session_json) VALUES (?, ?, ?, 'pending', NULL)",
                (code, poll_token, now + TTL_SECONDS),
            )
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()
    resolved_base = (base or public_base()).rstrip("/")
    link = public_link(code, resolved_base)
    return {"code": code, "poll_token": poll_token, "expires_in": TTL_SECONDS,
            "link": link, "qr": qr_url(code, resolved_base), "qr_svg": qr_svg(link)}


def approve(code: str, session: dict) -> dict:
    now = time.time()
    key = code.strip().upper()
    encoded = json.dumps(session, ensure_ascii=False, separators=(",", ":"))
    with _lock:
        conn = _connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            _prune(conn, now)
            row = conn.execute(
                "SELECT state, expires_at FROM auth_link_tickets WHERE code = ?", (key,)
            ).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                raise HTTPException(status_code=404, detail="El código no existe o ya caducó.")
            state, expires_at = row
            if state != "pending":
                conn.execute("ROLLBACK")
                raise HTTPException(status_code=409, detail="Ese enlace ya se usó.")
            conn.execute(
                "UPDATE auth_link_tickets SET state = 'approved', session_json = ? WHERE code = ?",
                (encoded, key),
            )
            conn.execute("COMMIT")
            remaining = max(0, int(expires_at - now))
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()
    return {"ok": True, "expires_in": remaining}


def poll(code: str, poll_token: str) -> dict:
    now = time.time()
    key = code.strip().upper()
    with _lock:
        conn = _connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            _prune(conn, now)
            row = conn.execute(
                "SELECT poll_token, expires_at, state, session_json FROM auth_link_tickets WHERE code = ?", (key,)
            ).fetchone()
            if row is None:
                conn.execute("COMMIT")
                return {"state": "expired"}
            stored_token, expires_at, state, session_json = row
            if not secrets.compare_digest(stored_token, poll_token):
                conn.execute("ROLLBACK")
                raise HTTPException(status_code=403, detail="Testigo de sondeo inválido.")
            if state != "approved":
                conn.execute("COMMIT")
                return {"state": state, "expires_in": max(0, int(expires_at - now))}
            session = json.loads(session_json) if session_json else {}
            conn.execute("DELETE FROM auth_link_tickets WHERE code = ?", (key,))  # Un solo uso: la sesión no queda guardada.
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()
    return {"state": "approved", "session": session}


def cancel(code: str, poll_token: str) -> dict:
    key = code.strip().upper()
    with _lock:
        conn = _connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT poll_token FROM auth_link_tickets WHERE code = ?", (key,)).fetchone()
            if row is not None and secrets.compare_digest(row[0], poll_token):
                conn.execute("DELETE FROM auth_link_tickets WHERE code = ?", (key,))
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()
    return {"ok": True}


def pending_count() -> int:
    now = time.time()
    with _lock:
        conn = _connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            _prune(conn, now)
            count = int(conn.execute("SELECT COUNT(*) FROM auth_link_tickets").fetchone()[0])
            conn.execute("COMMIT")
            return count
        finally:
            conn.close()


def reset() -> None:
    """Vacía los enlaces pendientes (pruebas y reinicios)."""
    with _lock:
        conn = _connect()
        try:
            conn.execute("DELETE FROM auth_link_tickets")
        finally:
            conn.close()


@router.post("/start", response_model=StartResponse)
def link_start(request: Request) -> dict:
    """Crea un enlace de un solo uso para iniciar sesión desde otro dispositivo."""
    return start(public_base(request))


@router.post("/poll")
def link_poll(request: PollRequest) -> dict:
    """El equipo que espera consulta si ya lo aprobaron; recibe la sesión una única vez."""
    return poll(request.code, request.poll_token)


@router.post("/approve")
def link_approve(request: ApproveRequest) -> dict:
    """El dispositivo que aprueba entrega la sesión del usuario para el equipo que la pidió."""
    return approve(request.code, request.session.model_dump())


@router.post("/cancel")
def link_cancel(request: CancelRequest) -> dict:
    """El equipo que espera descarta el enlace."""
    return cancel(request.code, request.poll_token)


@router.get("/qr/{code}.svg")
def link_qr(code: str, request: Request) -> Response:
    """Imagen del QR que muestra el equipo que espera; caduca junto con el enlace."""
    key = code.strip().upper()
    if len(key) != CODE_LENGTH or any(character not in CODE_ALPHABET for character in key):
        raise HTTPException(status_code=404, detail="Código inválido.")
    return Response(content=qr_svg(public_link(key, public_base(request))), media_type="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=120"})
