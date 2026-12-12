"""Inicio de sesión por QR: pide un enlace al backend de MusicBox Web y espera la aprobación del teléfono.

El equipo muestra el QR, el teléfono lo aprueba con su cuenta y aquí solo se recibe la sesión resultante.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request

DEFAULT_API_BASE = "https://openmusicbox.duckdns.org"
POLL_SECONDS = 1.5


def api_base() -> str:
    return (os.environ.get("MUSICBOX_API_BASE") or DEFAULT_API_BASE).rstrip("/")


def _post(path: str, payload: dict, timeout: float = 12.0) -> dict:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(api_base() + path, data=data,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8", "replace")
    return json.loads(body) if body.strip() else {}


def start(timeout: float = 12.0) -> dict:
    """Crea el enlace de un solo uso: devuelve el código, el testigo de sondeo, la URL y el QR."""
    return _post("/api/auth/link/start", {}, timeout)


def poll(code: str, poll_token: str, timeout: float = 12.0) -> dict:
    return _post("/api/auth/link/poll", {"code": code, "poll_token": poll_token}, timeout)


def cancel(code: str, poll_token: str, timeout: float = 6.0) -> None:
    try:
        _post("/api/auth/link/cancel", {"code": code, "poll_token": poll_token}, timeout)
    except Exception:
        pass  # Si falla, el enlace caduca solo en dos minutos.


def wait(code: str, poll_token: str, on_state=None, stop=None,
         interval: float = POLL_SECONDS, timeout: float | None = None) -> dict:
    """Sondea hasta que aprueban, caduca o se cancela. Devuelve ``{"state": ..., "session": ...}``."""
    limit = time.monotonic() + (timeout if timeout is not None else 150.0)
    while time.monotonic() < limit:
        if stop is not None and stop.is_set():
            return {"state": "cancelled"}
        try:
            reply = poll(code, poll_token)
        except Exception:
            reply = {}  # Un corte de red no cancela: se reintenta hasta el vencimiento.
        state = reply.get("state", "")
        if state == "approved":
            session = reply.get("session") or {}
            return {"state": "approved", "session": session} if session.get("google_id_token") else {
                "state": "error", "message": "La aprobación llegó incompleta."}
        if state in ("expired", "denied"):
            return {"state": state}
        if on_state is not None and state:
            on_state(state)
        if stop is not None:
            stop.wait(interval)
        else:
            time.sleep(interval)
    return {"state": "expired"}
