"""MusicBox Connect controller for Desktop (Windows): cross-device presence, remote control & handoff."""

from __future__ import annotations

import json
import logging
import platform
import re
import threading
import time
import uuid

from PySide6.QtCore import QObject, QTimer, Signal

logger = logging.getLogger("musicbox.connect")

HEARTBEAT_INTERVAL_MS = 20_000
DEVICE_ONLINE_WINDOW_MS = 300_000
COMMAND_MAX_AGE_MS = 60_000
OPTIMISTIC_TTL_MS = 2_400
MAX_SHARED_QUEUE = 350

PLATFORM_ANDROID = "android"
PLATFORM_WINDOWS = "windows"
PLATFORM_WEB = "web"
PLATFORM_DESKTOP = "desktop"


def safe_connect_key(device_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", str(device_id or "unknown"))
    return cleaned[:48] or "unknown"


def normalize_platform(raw: str) -> str:
    lower = str(raw or "").strip().lower()
    if "android" in lower or "phone" in lower or "mobile" in lower:
        return PLATFORM_ANDROID
    if "web" in lower or "browser" in lower:
        return PLATFORM_WEB
    if "win" in lower:
        return PLATFORM_WINDOWS
    return PLATFORM_DESKTOP


def platform_icon(plat: str) -> str:
    norm = normalize_platform(plat)
    if norm == PLATFORM_ANDROID:
        return "icons/device_phone.svg"
    if norm == PLATFORM_WEB:
        return "icons/device_web.svg"
    return "icons/device_desktop.svg"


def platform_label(plat: str, tr=None) -> str:
    norm = normalize_platform(plat)
    if norm == PLATFORM_ANDROID:
        return "Android"
    if norm == PLATFORM_WINDOWS:
        return "Windows"
    if norm == PLATFORM_WEB:
        return "Web"
    return tr("Computador") if callable(tr) else "Computador"


def estimated_position_ms(device: dict, now_ms: int) -> int:
    pos = max(0, int(device.get("positionMs") or 0))
    dur = max(0, int(device.get("durationMs") or 0))
    if not device.get("playing") or device.get("loading"):
        return pos
    updated = int(device.get("updatedAt") or 0)
    if updated <= 0:
        return pos
    elapsed = max(0, now_ms - updated)
    est = pos + elapsed
    return min(dur, est) if dur > 0 else est


def is_device_online(device: dict, now_ms: int) -> bool:
    if not isinstance(device, dict) or not device.get("id"):
        return False
    if device.get("online") is False:
        return False
    hb = int(device.get("heartbeatAt") or device.get("updatedAt") or 0)
    return hb > 0 and (now_ms - hb) <= DEVICE_ONLINE_WINDOW_MS


def should_execute_command(cmd: dict | None, my_device_id: str, last_handled_id: str, now_ms: int) -> bool:
    if not isinstance(cmd, dict):
        return False
    cmd_id = str(cmd.get("cmdId") or "").strip()
    action = str(cmd.get("action") or "").strip()
    if not cmd_id or not action or cmd_id == last_handled_id:
        return False
    if str(cmd.get("fromId") or "") == str(my_device_id or ""):
        return False
    sent_at = int(cmd.get("sentAt") or 0)
    if sent_at <= 0 or abs(now_ms - sent_at) > COMMAND_MAX_AGE_MS:
        return False
    return True


def parse_connect_document(fields: dict | None, my_device_id: str, now_ms: int) -> dict:
    devices = []
    active_id = ""
    active_at = 0
    pending_cmd = None
    my_cmd_field = "cmd_" + safe_connect_key(my_device_id)
    if isinstance(fields, dict):
        active_id = str(fields.get("activeDeviceId") or "")
        try:
            active_at = int(fields.get("activeUpdatedAt") or 0)
        except (TypeError, ValueError):
            active_at = 0
        for key, raw in fields.items():
            if not isinstance(raw, str):
                continue
            if key.startswith("dev_"):
                try:
                    dev = json.loads(raw)
                except (ValueError, TypeError):
                    continue
                if isinstance(dev, dict) and is_device_online(dev, now_ms):
                    dev["platform"] = normalize_platform(dev.get("platform", ""))
                    devices.append(dev)
            elif key == my_cmd_field:
                try:
                    cmd = json.loads(raw)
                    if isinstance(cmd, dict):
                        pending_cmd = cmd
                except (ValueError, TypeError):
                    pass

    devices.sort(key=lambda d: (
        0 if d.get("id") == active_id else 1,
        0 if d.get("playing") else 1,
        0 if d.get("id") == my_device_id else 1,
        -int(d.get("heartbeatAt") or 0),
    ))
    return {
        "devices": devices,
        "activeDeviceId": active_id,
        "activeUpdatedAt": active_at,
        "command": pending_cmd,
    }


def extract_video_id(track: dict | None) -> str:
    if not isinstance(track, dict):
        return ""
    for candidate in (track.get("video_id"), track.get("videoId"), track.get("id")):
        text = str(candidate or "").strip()
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", text):
            return text
    url = str(track.get("url") or track.get("key") or "")
    match = re.search(r"(?:yt:|youtube:|v=|youtu\.be/|/vi/)([A-Za-z0-9_-]{11})", url)
    return match.group(1) if match else ""


def track_to_connect_payload(track: dict | None, fallback_duration_ms: int = 0) -> dict | None:
    if not isinstance(track, dict) or not track:
        return None
    video_id = extract_video_id(track)
    title = str(track.get("title") or "").strip()
    if not title and not video_id:
        return None
    duration_raw = track.get("durationMs")
    if duration_raw is None:
        sec = track.get("duration") or 0
        try:
            duration_raw = int(float(sec) * 1000) if float(sec) < 36_000 else int(float(sec))
        except (TypeError, ValueError):
            duration_raw = 0
    duration_ms = max(0, int(duration_raw or fallback_duration_ms or 0))
    thumb = str(track.get("thumbnail") or "").strip()
    if not thumb.startswith(("http://", "https://")):
        thumb = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg" if video_id else ""
    return {
        "videoId": video_id,
        "title": title,
        "artist": str(track.get("artist") or track.get("channel") or "").strip(),
        "album": str(track.get("album") or ("YouTube" if video_id else "")).strip(),
        "durationMs": duration_ms,
        "thumbnail": thumb,
        "localOnly": not bool(video_id),
    }


def compact_queue_payload(payload: dict | None) -> dict | None:
    if not isinstance(payload, dict):
        return None
    vid = str(payload.get("videoId") or "").strip()
    out = {
        "videoId": vid,
        "title": str(payload.get("title") or "").strip(),
        "artist": str(payload.get("artist") or "").strip(),
    }
    dur = int(payload.get("durationMs") or 0)
    if dur > 0:
        out["durationMs"] = dur
    alb = str(payload.get("album") or "").strip()
    if alb and alb != "YouTube":
        out["album"] = alb
    th = str(payload.get("thumbnail") or "").strip()
    def_thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else ""
    if th and th.startswith(("http://", "https://")) and th != def_thumb:
        out["thumbnail"] = th
    if payload.get("localOnly") or not vid:
        out["localOnly"] = True
    return out


def connect_payload_to_track(payload: dict | None) -> dict | None:
    if not isinstance(payload, dict):
        return None
    video_id = str(payload.get("videoId") or "").strip()
    title = str(payload.get("title") or "").strip()
    if not title and not video_id:
        return None
    duration_ms = max(0, int(payload.get("durationMs") or 0))
    thumb = str(payload.get("thumbnail") or "").strip()
    if not thumb.startswith(("http://", "https://")):
        thumb = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg" if video_id else ""
    return {
        "id": video_id,
        "video_id": video_id,
        "title": title,
        "artist": str(payload.get("artist") or "").strip(),
        "channel": str(payload.get("artist") or "").strip(),
        "album": str(payload.get("album") or ("YouTube" if video_id else "")).strip(),
        "duration": duration_ms / 1000.0 if duration_ms else 0,
        "durationMs": duration_ms,
        "thumbnail": thumb,
        "url": f"https://www.youtube.com/watch?v={video_id}" if video_id else "",
        "key": f"yt:{video_id}" if video_id else "",
        "localOnly": bool(payload.get("localOnly", not bool(video_id))),
    }


class ConnectController(QObject):
    """Coordinates live Firestore connect state for MusicBox Desktop."""

    stateChanged = Signal()
    progressTick = Signal()
    _snapshotReady = Signal(object)

    def __init__(self, cloud, device_id: str, local_state_fn, execute_cmd_fn, notice_fn=None, tr_fn=None, parent=None):
        super().__init__(parent)
        self._cloud = cloud
        self._device_id = device_id
        self._device_name = platform.node() or "Este PC"
        self._local_state_fn = local_state_fn
        self._execute_cmd_fn = execute_cmd_fn
        self._notice_fn = notice_fn or (lambda *_args, **_kw: None)
        self._tr = tr_fn or (lambda text, **_kw: text)

        self._active = False
        self._polling = False
        self._first_snapshot = True
        self._last_handled_cmd_id = ""
        self._last_published_sig = ""
        self._last_publish_ms = 0
        self._last_state_change_ms = 0

        self._online_devices: list[dict] = []
        self._active_device_id = ""
        self._active_updated_at = 0
        self._controlled_device_id = ""
        self._local_pinned_at = 0

        self._optimistic: dict = {}
        self._optimistic_until = 0
        self._optimistic_base_updated_at = 0

        self._poll_timer = QTimer(self)
        self._poll_timer.setSingleShot(True)
        self._poll_timer.timeout.connect(self._poll_now)

        self._publish_timer = QTimer(self)
        self._publish_timer.setSingleShot(True)
        self._publish_timer.timeout.connect(lambda: self.publish_local_state(False, False))

        self._heartbeat_timer = QTimer(self)
        self._heartbeat_timer.setInterval(HEARTBEAT_INTERVAL_MS)
        self._heartbeat_timer.timeout.connect(lambda: self.publish_local_state(True, False))

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(450)
        self._tick_timer.timeout.connect(self._on_remote_tick)

        self._snapshotReady.connect(self._apply_snapshot)

    def _now_ms(self) -> int:
        fn = getattr(self._cloud, "server_now_ms", None)
        if callable(fn):
            try:
                return int(fn())
            except Exception:
                pass
        return int(time.time() * 1000)

    def refresh_now(self):
        if not self._active:
            return
        self.publish_local_state(True, False)
        self._poll_now()

    @property
    def device_id(self) -> str:
        return self._device_id

    @property
    def device_name(self) -> str:
        return self._device_name

    def start(self):
        if not getattr(self._cloud, "id_token", "") or not getattr(self._cloud, "user", None):
            return
        if self._active:
            return
        self._active = True
        self._first_snapshot = True
        self.publish_local_state(True, False)
        self._heartbeat_timer.start()
        self._poll_now()

    def stop(self, mark_offline: bool = True):
        self._poll_timer.stop()
        self._publish_timer.stop()
        self._heartbeat_timer.stop()
        self._tick_timer.stop()
        was_active = self._active
        self._active = False
        if mark_offline and was_active:
            self._publish_offline()
        self._online_devices = []
        self._controlled_device_id = ""
        self._active_device_id = ""
        self._optimistic.clear()
        self._optimistic_until = 0
        self.stateChanged.emit()

    def schedule_publish(self, delay_ms: int = 150):
        if not self._active:
            return
        self._publish_timer.start(max(40, delay_ms))

    def claim_local_playback(self):
        was_remote = self.is_controlling_remote()
        self._controlled_device_id = ""
        self._local_pinned_at = self._now_ms()
        self._optimistic.clear()
        self._optimistic_until = 0
        self._sync_ticker()
        if was_remote:
            self.stateChanged.emit()

    def _next_poll_ms(self) -> int:
        if self.is_controlling_remote():
            return 1400
        local = self._local_state_fn()
        if local.get("playing") or self.other_online_count() > 0:
            return 2000
        return 2500

    def _poll_now(self):
        if not self._active or self._polling:
            return
        if not getattr(self._cloud, "id_token", ""):
            self._poll_timer.start(4000)
            return
        self._polling = True

        def worker():
            try:
                fields = self._cloud.load_connect()
            except Exception as exc:
                logger.warning("Connect poll failed: %s", exc)
                fields = None
            self._snapshotReady.emit(fields)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_snapshot(self, fields):
        self._polling = False
        if not self._active:
            return
        if fields is not None:
            now_ms = self._now_ms()
            parsed = parse_connect_document(fields, self._device_id, now_ms)
            self._online_devices = parsed["devices"]
            self._active_device_id = parsed["activeDeviceId"]
            self._active_updated_at = parsed["activeUpdatedAt"]

            cmd = parsed["command"]
            if self._first_snapshot:
                self._first_snapshot = False
                if isinstance(cmd, dict) and cmd.get("cmdId"):
                    sent_at = int(cmd.get("sentAt") or 0)
                    if abs(now_ms - sent_at) > 10_000:
                        self._last_handled_cmd_id = str(cmd.get("cmdId") or "")
            if should_execute_command(cmd, self._device_id, self._last_handled_cmd_id, now_ms):
                self._last_handled_cmd_id = str(cmd.get("cmdId") or "")
                try:
                    self._execute_cmd_fn(cmd)
                except Exception as exc:
                    logger.warning("Connect command execution failed: %s", exc)
                self.schedule_publish(120)

            if self._controlled_device_id and self._controlled_device_id != self._device_id:
                if self.find_device(self._controlled_device_id) is None:
                    self._controlled_device_id = ""
                    self._optimistic.clear()

            local = self._local_state_fn()
            if not local.get("playing") and not self._controlled_device_id:
                best = self._find_best_remote(now_ms)
                if best and int(best.get("updatedAt") or 0) > self._local_pinned_at:
                    self._controlled_device_id = str(best.get("id") or "")

            current_remote = self.controlled_device()
            if now_ms > self._optimistic_until or (
                current_remote is not None
                and self._optimistic_until > 0
                and int(current_remote.get("updatedAt") or 0) > self._optimistic_base_updated_at + 50
            ):
                self._optimistic.clear()
                self._optimistic_until = 0
                self._optimistic_base_updated_at = 0
            self._sync_ticker()
            self.stateChanged.emit()

        self._poll_timer.start(self._next_poll_ms())

    def _find_best_remote(self, now_ms: int) -> dict | None:
        if self._active_device_id and self._active_device_id != self._device_id:
            dev = self.find_device(self._active_device_id)
            if dev and is_device_online(dev, now_ms) and dev.get("playing") and dev.get("track"):
                return dev
        for dev in self._online_devices:
            if dev.get("id") != self._device_id and is_device_online(dev, now_ms) and dev.get("playing") and dev.get("track"):
                return dev
        return None

    def publish_local_state(self, force: bool = False, claim_active: bool = False):
        if not self._active or not getattr(self._cloud, "id_token", ""):
            return
        now_ms = self._now_ms()
        local = self._local_state_fn()
        playing = bool(local.get("playing"))
        is_active = bool(claim_active or playing or self._device_id == self._active_device_id)
        payload = {
            "id": self._device_id,
            "name": self._device_name,
            "platform": PLATFORM_WINDOWS,
            "online": True,
            "active": is_active,
            "playing": playing,
            "loading": bool(local.get("loading")),
            "positionMs": max(0, int(local.get("positionMs") or 0)),
            "durationMs": max(0, int(local.get("durationMs") or 0)),
            "volume": round(max(0.0, min(1.0, float(local.get("volume", 1.0)))), 2),
            "muted": bool(local.get("muted")),
            "shuffle": bool(local.get("shuffle")),
            "repeat": int(local.get("repeat") or 0),
            "autoplay": bool(local.get("autoplay", True)),
            "sourceType": str(local.get("sourceType") or "songs"),
            "sourceName": str(local.get("sourceName") or ""),
            "track": local.get("track"),
            "queue": [c for c in (compact_queue_payload(it) for it in (local.get("queue") or [])[:MAX_SHARED_QUEUE]) if c],
            "queueIndex": max(0, int(local.get("queueIndex") or 0)),
            "queueOffset": max(0, int(local.get("queueOffset") or 0)),
            "queueTotal": max(0, int(local.get("queueTotal") or len(local.get("queue") or []))),
        }
        sig = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        changed = sig != self._last_published_sig or claim_active
        if not force and not changed and (now_ms - self._last_publish_ms) < (HEARTBEAT_INTERVAL_MS - 1000):
            return
        if changed or self._last_state_change_ms <= 0:
            self._last_state_change_ms = now_ms
        self._last_published_sig = sig
        self._last_publish_ms = now_ms
        payload["updatedAt"] = self._last_state_change_ms
        payload["heartbeatAt"] = now_ms

        patch = {"dev_" + safe_connect_key(self._device_id): json.dumps(payload, ensure_ascii=False, separators=(",", ":"))}
        if claim_active or playing:
            patch["activeDeviceId"] = self._device_id
            patch["activeUpdatedAt"] = now_ms
        self._patch_async(patch)

    def _publish_offline(self):
        if not getattr(self._cloud, "id_token", ""):
            return
        now_ms = self._now_ms()
        payload = {
            "id": self._device_id,
            "name": self._device_name,
            "platform": PLATFORM_WINDOWS,
            "online": False,
            "active": False,
            "playing": False,
            "updatedAt": now_ms,
            "heartbeatAt": 0,
        }
        patch = {"dev_" + safe_connect_key(self._device_id): json.dumps(payload, ensure_ascii=False, separators=(",", ":"))}
        try:
            self._cloud.patch_connect(patch)
        except Exception as exc:
            logger.warning("Connect offline publish failed: %s", exc)

    def _patch_async(self, patch: dict):
        def worker():
            try:
                self._cloud.patch_connect(patch)
            except Exception as exc:
                logger.warning("Connect patch failed: %s", exc)

        threading.Thread(target=worker, daemon=True).start()

    # ── Query API ─────────────────────────────────────────────────────────

    def find_device(self, device_id: str) -> dict | None:
        for dev in self._online_devices:
            if dev.get("id") == device_id:
                return dev
        return None

    def controlled_device(self) -> dict | None:
        if not self._controlled_device_id or self._controlled_device_id == self._device_id:
            return None
        return self.find_device(self._controlled_device_id)

    def is_controlling_remote(self) -> bool:
        return self.controlled_device() is not None

    def other_online_count(self) -> int:
        now_ms = self._now_ms()
        return sum(1 for d in self._online_devices if d.get("id") != self._device_id and is_device_online(d, now_ms))

    def ui_devices(self) -> list[dict]:
        now_ms = self._now_ms()
        remote = self.controlled_device()
        selected_id = str(remote.get("id")) if remote else self._device_id
        local = self._local_state_fn()
        rows = []
        seen_self = False
        for d in self._online_devices:
            if not is_device_online(d, now_ms):
                continue
            is_self = d.get("id") == self._device_id
            if is_self:
                seen_self = True
            rows.append(self._format_device_row(d, is_self, d.get("id") == selected_id))
        if not seen_self:
            self_dev = {
                "id": self._device_id,
                "name": self._device_name,
                "platform": PLATFORM_WINDOWS,
                "playing": bool(local.get("playing")),
                "track": local.get("track"),
            }
            rows.insert(0, self._format_device_row(self_dev, True, self._device_id == selected_id))
        return rows

    def _format_device_row(self, dev: dict, is_self: bool, selected: bool) -> dict:
        plat = normalize_platform(dev.get("platform", ""))
        p_label = platform_label(plat, self._tr)
        track = dev.get("track") if isinstance(dev.get("track"), dict) else None
        title = str(track.get("title") or "").strip() if track else ""
        if dev.get("playing") and title:
            status = f"{p_label} · {self._tr('Reproduciendo')} · {title}"
        elif title:
            status = f"{p_label} · {self._tr('En pausa')} · {title}"
        else:
            status = f"{p_label} · {self._tr('Disponible')}"
        name = str(dev.get("name") or p_label)
        return {
            "id": str(dev.get("id") or ""),
            "name": f"{self._tr('Este equipo')} · {name}" if is_self else name,
            "shortName": name,
            "platform": plat,
            "platformLabel": p_label,
            "icon": platform_icon(plat),
            "current": is_self,
            "selected": selected,
            "playing": bool(dev.get("playing")),
            "statusText": status,
            "actionLabel": self._tr("Activo") if selected else (self._tr("Escuchar aquí") if is_self else self._tr("Cambiar")),
        }

    def _opt(self, key: str, fallback):
        if self._now_ms() < self._optimistic_until and key in self._optimistic:
            return self._optimistic[key]
        return fallback

    def remote_queue(self) -> list[dict]:
        remote = self.controlled_device()
        if not remote:
            return []
        opt_q = self._opt("queue", None)
        if isinstance(opt_q, list):
            return list(opt_q)
        raw_q = remote.get("queue") if isinstance(remote.get("queue"), list) else []
        out = []
        for item in raw_q:
            t = connect_payload_to_track(item)
            if t:
                out.append(t)
        if not out and isinstance(remote.get("track"), dict):
            cur = connect_payload_to_track(remote["track"])
            if cur:
                out.append(cur)
        return out

    def remote_queue_index(self) -> int:
        remote = self.controlled_device()
        if not remote:
            return -1
        q = self.remote_queue()
        if not q:
            return -1
        idx = int(self._opt("queueIndex", int(remote.get("queueIndex") or 0)))
        return max(0, min(idx, len(q) - 1))

    def remote_queue_offset(self) -> int:
        remote = self.controlled_device()
        if not remote:
            return 0
        return max(0, int(remote.get("queueOffset") or 0))

    def remote_track(self) -> dict:
        remote = self.controlled_device()
        if not remote:
            return {}
        opt_track = self._opt("track", None)
        if isinstance(opt_track, dict) and opt_track:
            return dict(opt_track)
        if not isinstance(remote.get("track"), dict):
            return {}
        return connect_payload_to_track(remote["track"]) or {}

    def remote_next_track(self) -> dict:
        remote = self.controlled_device()
        if not remote:
            return {}
        queue = self.remote_queue()
        if len(queue) < 2:
            return {}
        idx = self.remote_queue_index()
        nxt = idx + 1
        if nxt >= len(queue):
            if self.remote_repeat() == 1:
                nxt = 0
            else:
                return {}
        return queue[nxt] if 0 <= nxt < len(queue) else {}

    def remote_has_next(self) -> bool:
        return bool(self.remote_next_track())

    def remote_playing(self) -> bool:
        remote = self.controlled_device()
        if not remote:
            return False
        return bool(self._opt("playing", bool(remote.get("playing"))))

    def remote_loading(self) -> bool:
        remote = self.controlled_device()
        return bool(remote and remote.get("loading"))

    def remote_position_ms(self) -> int:
        remote = self.controlled_device()
        if not remote:
            return 0
        now_ms = self._now_ms()
        if now_ms < self._optimistic_until and "positionMs" in self._optimistic:
            return int(self._optimistic["positionMs"])
        return estimated_position_ms(remote, now_ms)

    def remote_duration_ms(self) -> int:
        remote = self.controlled_device()
        if not remote:
            return 0
        dur = int(remote.get("durationMs") or 0)
        if dur > 0:
            return dur
        track = remote.get("track") if isinstance(remote.get("track"), dict) else {}
        return int(track.get("durationMs") or 0)

    def remote_volume(self) -> float:
        remote = self.controlled_device()
        if not remote:
            return 1.0
        return float(self._opt("volume", float(remote.get("volume", 1.0))))

    def remote_muted(self) -> bool:
        remote = self.controlled_device()
        if not remote:
            return False
        return bool(self._opt("muted", bool(remote.get("muted"))))

    def remote_shuffle(self) -> bool:
        remote = self.controlled_device()
        if not remote:
            return False
        return bool(self._opt("shuffle", bool(remote.get("shuffle"))))

    def remote_repeat(self) -> int:
        remote = self.controlled_device()
        if not remote:
            return 0
        return int(self._opt("repeat", int(remote.get("repeat") or 0)))

    def remote_autoplay(self) -> bool:
        remote = self.controlled_device()
        if not remote:
            return True
        return bool(self._opt("autoplay", bool(remote.get("autoplay", True))))

    def remote_source_type(self) -> str:
        remote = self.controlled_device()
        if not remote:
            return ""
        return str(remote.get("sourceType") or "")

    def remote_source_name(self) -> str:
        remote = self.controlled_device()
        if not remote:
            return ""
        return str(remote.get("sourceName") or "")

    # ── Commands & Transfer ───────────────────────────────────────────────

    def _set_optimistic(self, **updates):
        remote = self.controlled_device()
        self._optimistic_base_updated_at = int(remote.get("updatedAt") or 0) if remote else 0
        self._optimistic.update(updates)
        self._optimistic_until = self._now_ms() + OPTIMISTIC_TTL_MS

    def send_remote_action(self, action: str, value=0, track=None, queue=None, queue_index=0,
                           position_ms=0, playing=True, source_type="", source_name="", target_id=None,
                           from_index=None, to_index=None, queue_offset=None, shuffle=None,
                           from_video_id="", to_video_id=""):
        target = target_id or self._controlled_device_id
        if not self._active or not target or target == self._device_id:
            return False
        now_ms = self._now_ms()
        cmd = {
            "cmdId": uuid.uuid4().hex,
            "fromId": self._device_id,
            "fromName": self._device_name,
            "fromPlatform": PLATFORM_WINDOWS,
            "action": action,
            "value": value,
            "positionMs": max(0, int(position_ms or 0)),
            "playing": bool(playing),
            "queueIndex": max(0, int(queue_index or 0)),
            "sourceType": str(source_type or ""),
            "sourceName": str(source_name or ""),
            "sentAt": now_ms,
        }
        if from_index is not None:
            cmd["fromIndex"] = max(0, int(from_index))
        if to_index is not None:
            cmd["toIndex"] = max(0, int(to_index))
        if from_video_id:
            cmd["fromVideoId"] = str(from_video_id)
        if to_video_id:
            cmd["toVideoId"] = str(to_video_id)
        if queue_offset is not None:
            cmd["queueOffset"] = max(0, int(queue_offset))
        if shuffle is not None:
            cmd["shuffle"] = bool(shuffle)
        if track is not None:
            cmd["track"] = track
        if queue:
            cmd["queue"] = [c for c in (compact_queue_payload(it) for it in queue[:MAX_SHARED_QUEUE]) if c]
        patch = {"cmd_" + safe_connect_key(target): json.dumps(cmd, ensure_ascii=False, separators=(",", ":"))}
        if action in ("transfer_here", "play_track"):
            patch["activeDeviceId"] = target
            patch["activeUpdatedAt"] = now_ms
        self._patch_async(patch)
        if not self._polling:
            self._poll_timer.start(350)
        return True

    def toggle_remote_playback(self):
        next_playing = not self.remote_playing()
        pos = self.remote_position_ms()
        self._set_optimistic(playing=next_playing, positionMs=pos)
        self.send_remote_action("play" if next_playing else "pause", playing=next_playing)
        self._sync_ticker()
        self.stateChanged.emit()

    def seek_remote(self, position_ms: int):
        clamped = max(0, int(position_ms))
        self._set_optimistic(positionMs=clamped)
        self.send_remote_action("seek", value=clamped, position_ms=clamped, playing=self.remote_playing())
        self.stateChanged.emit()

    def set_remote_volume(self, volume: float):
        clamped = max(0.0, min(1.0, float(volume)))
        self._set_optimistic(volume=clamped, muted=(clamped <= 0.001))
        self.send_remote_action("volume", value=round(clamped, 2))
        self.stateChanged.emit()

    def toggle_remote_mute(self):
        next_muted = not self.remote_muted()
        self._set_optimistic(muted=next_muted)
        self.send_remote_action("mute", value=1 if next_muted else 0)
        self.stateChanged.emit()

    def skip_remote(self, direction: int):
        self.send_remote_action("next" if direction >= 0 else "prev")

    def toggle_remote_shuffle(self):
        next_val = not self.remote_shuffle()
        self._set_optimistic(shuffle=next_val)
        self.send_remote_action("shuffle", value=1 if next_val else 0)
        self.stateChanged.emit()

    def cycle_remote_repeat(self):
        next_val = (self.remote_repeat() + 1) % 3
        self._set_optimistic(repeat=next_val)
        self.send_remote_action("repeat", value=next_val)
        self.stateChanged.emit()

    def play_track_on_remote(self, track: dict, queue: list[dict], index: int, source_type="", source_name="", shuffle=None) -> bool:
        remote = self.controlled_device()
        if not remote:
            return False
        primary = track_to_connect_payload(track)
        if not primary or primary.get("localOnly"):
            self.claim_local_playback()
            self._notice_fn(self._tr("Esta pista solo está en este equipo; se reproduce aquí."), kind="info")
            return False
        portable_q = []
        target_index = 0
        q_list = list(queue or [])
        start = 0 if len(q_list) <= MAX_SHARED_QUEUE else max(0, min(index - 10, max(0, len(q_list) - MAX_SHARED_QUEUE)))
        for i, row in enumerate(q_list[start:start + MAX_SHARED_QUEUE], start=start):
            item = track_to_connect_payload(row)
            if item and not item.get("localOnly"):
                if i == index:
                    target_index = len(portable_q)
                portable_q.append(item)
        if not portable_q:
            portable_q = [primary]
        opt_updates = {
            "playing": True,
            "positionMs": 0,
            "track": connect_payload_to_track(primary),
            "queue": [connect_payload_to_track(p) for p in portable_q if connect_payload_to_track(p)],
            "queueIndex": target_index,
        }
        if shuffle is not None:
            opt_updates["shuffle"] = bool(shuffle)
        self._set_optimistic(**opt_updates)
        self.send_remote_action("play_track", track=primary, queue=portable_q, queue_index=target_index,
                                position_ms=0, playing=True, source_type=source_type, source_name=source_name,
                                shuffle=shuffle)
        self._sync_ticker()
        self.stateChanged.emit()
        return True

    def play_remote_queue_index(self, local_idx: int) -> bool:
        remote = self.controlled_device()
        if not remote:
            return False
        q = self.remote_queue()
        if not (0 <= local_idx < len(q)):
            return True
        target = q[local_idx]
        offset = self.remote_queue_offset()
        payload = track_to_connect_payload(target)
        self._set_optimistic(queueIndex=local_idx, track=target, playing=True, positionMs=0)
        self.send_remote_action("play_queue_index", value=offset + local_idx, track=payload,
                                queue_offset=offset, playing=True)
        self._sync_ticker()
        self.stateChanged.emit()
        return True

    def move_remote_queue(self, from_local: int, to_local: int) -> bool:
        remote = self.controlled_device()
        if not remote:
            return False
        q = self.remote_queue()
        if not (0 <= from_local < len(q) and 0 <= to_local < len(q)) or from_local == to_local:
            return True
        playing = self.remote_queue_index()
        moved = q.pop(from_local)
        q.insert(to_local, moved)
        if from_local == playing:
            playing = to_local
        elif from_local < playing <= to_local:
            playing -= 1
        elif to_local <= playing < from_local:
            playing += 1
        offset = self.remote_queue_offset()
        neighbor = q[1] if (to_local == 0 and len(q) > 1) else (q[to_local - 1] if to_local > 0 else {})
        self._set_optimistic(queue=q, queueIndex=playing)
        self.send_remote_action("move_queue", from_index=offset + from_local, to_index=offset + to_local,
                                queue_offset=offset,
                                from_video_id=extract_video_id(moved),
                                to_video_id=extract_video_id(neighbor))
        self.stateChanged.emit()
        return True

    def remove_remote_queue(self, local_idx: int) -> bool:
        remote = self.controlled_device()
        if not remote:
            return False
        q = self.remote_queue()
        playing = self.remote_queue_index()
        if not (0 <= local_idx < len(q)) or local_idx == playing:
            return True
        removed = q.pop(local_idx)
        if local_idx < playing:
            playing -= 1
        offset = self.remote_queue_offset()
        self._set_optimistic(queue=q, queueIndex=playing)
        self.send_remote_action("remove_queue", value=offset + local_idx, queue_offset=offset,
                                track=track_to_connect_payload(removed))
        self.stateChanged.emit()
        return True

    def clear_remote_queue(self) -> bool:
        remote = self.controlled_device()
        if not remote:
            return False
        cur = self.remote_track()
        self._set_optimistic(queue=[cur] if cur else [], queueIndex=0 if cur else -1)
        self.send_remote_action("clear_queue")
        self.stateChanged.emit()
        return True

    def enqueue_remote(self, track: dict, after_current: bool = False) -> bool:
        remote = self.controlled_device()
        if not remote:
            return False
        payload = track_to_connect_payload(track)
        if not payload or payload.get("localOnly"):
            self._notice_fn(self._tr("Esta canción es solo local y no se puede enviar a otro dispositivo."), kind="info")
            return True
        q = self.remote_queue()
        playing = self.remote_queue_index()
        item = connect_payload_to_track(payload)
        if item:
            if after_current:
                q.insert(max(0, min(len(q), playing + 1)), item)
            else:
                q.append(item)
            self._set_optimistic(queue=q, queueIndex=playing)
        self.send_remote_action("enqueue_next" if after_current else "enqueue_end", track=payload)
        self.stateChanged.emit()
        return True

    def set_remote_autoplay(self, enabled: bool) -> bool:
        remote = self.controlled_device()
        if not remote:
            return False
        self._set_optimistic(autoplay=bool(enabled))
        self.send_remote_action("autoplay", value=1 if enabled else 0)
        self.stateChanged.emit()
        return True

    def select_device(self, target_device_id: str, pause_local_fn, start_local_transfer_fn):
        if not target_device_id:
            return
        now_ms = self._now_ms()
        if target_device_id == self._device_id:
            prev_remote = self.controlled_device()
            self._controlled_device_id = ""
            self._local_pinned_at = now_ms
            self._optimistic.clear()
            if prev_remote and isinstance(prev_remote.get("track"), dict):
                track = prev_remote["track"]
                if track.get("localOnly"):
                    self._notice_fn(self._tr("Esa pista solo existe localmente en {name}", name=prev_remote.get("name", "")), kind="info")
                else:
                    pos = estimated_position_ms(prev_remote, now_ms)
                    was_playing = bool(prev_remote.get("playing"))
                    self.send_remote_action("stop_transfer", target_id=prev_remote["id"], playing=False)
                    start_local_transfer_fn({
                        "track": track,
                        "queue": prev_remote.get("queue") or [track],
                        "queueIndex": int(prev_remote.get("queueIndex") or 0),
                        "positionMs": pos,
                        "playing": was_playing,
                        "sourceType": prev_remote.get("sourceType") or "songs",
                        "sourceName": prev_remote.get("sourceName") or "",
                        "shuffle": bool(prev_remote.get("shuffle")),
                    })
                    self.publish_local_state(True, True)
            else:
                self.publish_local_state(True, True)
            self._sync_ticker()
            self.stateChanged.emit()
            return

        target = self.find_device(target_device_id)
        if not target:
            return

        current_remote = self.controlled_device()
        if current_remote and current_remote.get("id") != target_device_id:
            if current_remote.get("playing") and isinstance(current_remote.get("track"), dict) and not current_remote["track"].get("localOnly"):
                pos = estimated_position_ms(current_remote, now_ms)
                self.send_remote_action("stop_transfer", target_id=current_remote["id"], playing=False)
                self.send_remote_action("transfer_here", target_id=target_device_id,
                                        track=current_remote["track"], queue=current_remote.get("queue") or [],
                                        queue_index=int(current_remote.get("queueIndex") or 0),
                                        position_ms=pos, playing=True,
                                        source_type=current_remote.get("sourceType") or "",
                                        source_name=current_remote.get("sourceName") or "",
                                        shuffle=bool(current_remote.get("shuffle")))
            self._controlled_device_id = target_device_id
            self._optimistic.clear()
            self._sync_ticker()
            self.stateChanged.emit()
            return

        local = self._local_state_fn()
        local_track = local.get("track")
        if local_track and (local.get("playing") or not target.get("track")):
            if local_track.get("localOnly"):
                if target.get("track"):
                    pause_local_fn()
                    self._controlled_device_id = target_device_id
                else:
                    self._notice_fn(self._tr("Esta canción es solo local y no se puede transferir a otro dispositivo."), kind="info")
                    return
            else:
                pos = int(local.get("positionMs") or 0)
                pause_local_fn()
                self.send_remote_action("transfer_here", target_id=target_device_id,
                                        track=local_track, queue=local.get("queue") or [local_track],
                                        queue_index=int(local.get("queueIndex") or 0),
                                        position_ms=pos, playing=True,
                                        source_type=local.get("sourceType") or "",
                                        source_name=local.get("sourceName") or "",
                                        shuffle=bool(local.get("shuffle")))
                self._controlled_device_id = target_device_id
                self._set_optimistic(playing=True, positionMs=pos)
                self.publish_local_state(True, False)
        else:
            self._controlled_device_id = target_device_id
            self._optimistic.clear()
        self._sync_ticker()
        self.stateChanged.emit()

    def _sync_ticker(self):
        if self.is_controlling_remote() and self.remote_playing():
            if not self._tick_timer.isActive():
                self._tick_timer.start()
        else:
            self._tick_timer.stop()

    def _on_remote_tick(self):
        if not self.is_controlling_remote() or not self.remote_playing():
            self._tick_timer.stop()
            return
        self.progressTick.emit()
