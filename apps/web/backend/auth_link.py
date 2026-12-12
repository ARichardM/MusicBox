"""Inicio de sesión por QR: un equipo sin sesión pide un código y otro ya autenticado lo aprueba.

El servidor es solo un puente: guarda el permiso de Google durante dos minutos, lo entrega una sola vez al
equipo que tiene el testigo de sondeo y no lo canjea; cada equipo abre su propia sesión con él.
"""

from __future__ import annotations

from dataclasses import dataclass
import io
import os
import secrets
import threading
import time

import segno
from fastapi import APIRouter, HTTPException, Response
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


class PollRequest(BaseModel):
    code: str = Field(min_length=CODE_LENGTH, max_length=CODE_LENGTH)
    poll_token: str = Field(min_length=16, max_length=128)


class ApproveRequest(BaseModel):
    code: str = Field(min_length=CODE_LENGTH, max_length=CODE_LENGTH)
    session: SessionPayload


class CancelRequest(PollRequest):
    pass


@dataclass
class _Ticket:
    code: str
    poll_token: str
    expires_at: float
    state: str = "pending"
    session: dict | None = None


_lock = threading.Lock()
_tickets: dict[str, _Ticket] = {}


def public_base() -> str:
    return os.environ.get("MUSICBOX_PUBLIC_URL", "https://openmusicbox.duckdns.org").rstrip("/")


def public_link(code: str) -> str:
    """Dirección que abre el teléfono: se puede teclear a mano si el QR no se puede escanear."""
    return f"{public_base()}/link/?c={code}"


def qr_url(code: str) -> str:
    return f"{public_base()}/api/auth/link/qr/{code}.svg"


def qr_svg(link: str) -> str:
    """QR vectorial: se ve nítido en cualquier pantalla y no necesita Pillow en el servidor."""
    buffer = io.BytesIO()
    # El SVG va como documento propio (con xmlns), porque los navegadores lo cargan dentro de un <img>.
    segno.make(link, error="m").save(buffer, kind="svg", scale=6, border=2,
                                     dark="#111318", light="#FFFFFF")
    return buffer.getvalue().decode("utf-8")


def _prune(now: float) -> None:
    for code, ticket in list(_tickets.items()):
        if ticket.expires_at <= now:
            _tickets.pop(code, None)


def _new_code() -> str:
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        if code not in _tickets:
            return code


def start() -> dict:
    now = time.monotonic()
    with _lock:
        _prune(now)
        if len(_tickets) >= MAX_PENDING:
            raise HTTPException(status_code=429, detail="Demasiados enlaces pendientes. Prueba en un minuto.")
        ticket = _Ticket(_new_code(), secrets.token_urlsafe(24), now + TTL_SECONDS)
        _tickets[ticket.code] = ticket
    link = public_link(ticket.code)
    return {"code": ticket.code, "poll_token": ticket.poll_token, "expires_in": TTL_SECONDS,
            "link": link, "qr": qr_url(ticket.code)}


def approve(code: str, session: dict) -> dict:
    now = time.monotonic()
    with _lock:
        _prune(now)
        key = code.strip().upper()
        ticket = _tickets.get(key)
        if ticket is None:
            raise HTTPException(status_code=404, detail="El código no existe o ya caducó.")
        if ticket.state != "pending":
            raise HTTPException(status_code=409, detail="Ese enlace ya se usó.")
        ticket.state, ticket.session = "approved", session
        remaining = max(0, int(ticket.expires_at - now))
    return {"ok": True, "expires_in": remaining}


def poll(code: str, poll_token: str) -> dict:
    now = time.monotonic()
    with _lock:
        _prune(now)
        ticket = _tickets.get(code.strip().upper())
        if ticket is None:
            return {"state": "expired"}
        if not secrets.compare_digest(ticket.poll_token, poll_token):
            raise HTTPException(status_code=403, detail="Testigo de sondeo inválido.")
        if ticket.state != "approved":
            return {"state": ticket.state, "expires_in": max(0, int(ticket.expires_at - now))}
        session = ticket.session or {}
        _tickets.pop(ticket.code, None)  # Un solo uso: la sesión no queda guardada.
    return {"state": "approved", "session": session}


def cancel(code: str, poll_token: str) -> dict:
    with _lock:
        ticket = _tickets.get(code.strip().upper())
        if ticket is not None and secrets.compare_digest(ticket.poll_token, poll_token):
            _tickets.pop(ticket.code, None)
    return {"ok": True}


def pending_count() -> int:
    with _lock:
        _prune(time.monotonic())
        return len(_tickets)


def reset() -> None:
    """Vacía los enlaces pendientes (pruebas y reinicios)."""
    with _lock:
        _tickets.clear()


@router.post("/start", response_model=StartResponse)
def link_start() -> dict:
    """Crea un enlace de un solo uso para iniciar sesión desde otro dispositivo."""
    return start()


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
def link_qr(code: str) -> Response:
    """Imagen del QR que muestra el equipo que espera; caduca junto con el enlace."""
    key = code.strip().upper()
    if len(key) != CODE_LENGTH or any(character not in CODE_ALPHABET for character in key):
        raise HTTPException(status_code=404, detail="Código inválido.")
    return Response(content=qr_svg(public_link(key)), media_type="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=120"})
