from __future__ import annotations

import asyncio
import functools
import http.server
import json
import os
import ssl
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import cv2

from lift2_teleop.control.input import TeleopInputState


PROJECT_ROOT = Path(__file__).resolve().parents[2]
QUEST_TLS_CERT = PROJECT_ROOT / "config" / "quest_tls" / "cert.pem"
QUEST_TLS_KEY = PROJECT_ROOT / "config" / "quest_tls" / "key.pem"


def require_quest_tls() -> tuple[Path, Path]:
    """Return the single project TLS certificate pair or fail explicitly."""

    missing = [path for path in (QUEST_TLS_CERT, QUEST_TLS_KEY) if not path.is_file()]
    if missing:
        expected = ", ".join(str(path) for path in (QUEST_TLS_CERT, QUEST_TLS_KEY))
        raise FileNotFoundError(f"Quest TLS files are missing. Required project paths: {expected}")
    return QUEST_TLS_CERT, QUEST_TLS_KEY


class FrameBuffer:
    def __init__(self, max_encode_fps: float = 30.0):
        self._lock = threading.Lock()
        self._frames = {}
        self._frame_ids = {}
        self._default_name = "teleop"
        self._requested_until = {}
        self._last_encoded_at = {}
        self.max_encode_fps = float(max_encode_fps)

    def request(self, name: str, ttl: float = 1.0):
        with self._lock:
            self._requested_until[str(name)] = time.monotonic() + float(ttl)

    def requested_names(self, extra: set[str] | None = None) -> set[str]:
        now = time.monotonic()
        with self._lock:
            expired = [name for name, until in self._requested_until.items() if until < now]
            for name in expired:
                self._requested_until.pop(name, None)
            names = {name for name, until in self._requested_until.items() if until >= now}
        if extra:
            names.update(str(name) for name in extra)
        return names

    def update_rgb(self, rgb_frame, jpeg_quality: int = 75, name: str = "teleop"):
        self.update_many({name: rgb_frame}, jpeg_quality=jpeg_quality, default_name=name, requested={name})

    def update_many(
        self,
        rgb_frames: dict[str, object],
        jpeg_quality: int = 75,
        default_name: str = "teleop",
        requested: set[str] | None = None,
    ):
        now = time.monotonic()
        interval = 1.0 / max(1.0, self.max_encode_fps)
        wanted = requested or {default_name}
        encoded = {}
        for name, rgb_frame in rgb_frames.items():
            name = str(name)
            if name not in wanted or rgb_frame is None:
                continue
            if now - self._last_encoded_at.get(name, 0.0) < interval:
                continue
            bgr = cv2.cvtColor(rgb_frame, cv2.COLOR_RGB2BGR)
            ok, buf = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, int(jpeg_quality)])
            if ok:
                encoded[name] = buf.tobytes()
        if not encoded:
            return
        with self._lock:
            for name, data in encoded.items():
                self._frames[name] = data
                self._frame_ids[name] = self._frame_ids.get(name, 0) + 1
                self._last_encoded_at[name] = now
            if default_name in self._frames:
                self._default_name = default_name

    def get(self, name: str | None = None):
        with self._lock:
            selected = name if name in self._frames else self._default_name
            if selected not in self._frames and self._frames:
                selected = next(iter(self._frames))
            return self._frames.get(selected), self._frame_ids.get(selected, 0), selected

    def names(self) -> list[str]:
        with self._lock:
            return list(self._frames.keys())


class TeleopStreamServer:
    """HTTPS static server + WSS server for remote keyboard and Quest input."""

    def __init__(
        self,
        input_state: TeleopInputState,
        *,
        host: str = "0.0.0.0",
        ws_port: int = 8765,
        http_port: int = 8080,
        web_dir: str,
        idle_timeout: float = 120.0,
        jpeg_quality: int = 75,
        target_send_fps: int = 15,
        use_tls: bool,
        quest_record_buttons: bool = True,
    ):
        self.input_state = input_state
        self.host = host
        self.ws_port = ws_port
        self.http_port = http_port
        self.web_dir = web_dir
        self.idle_timeout = idle_timeout
        self.jpeg_quality = jpeg_quality
        self.target_send_fps = target_send_fps
        self.use_tls = use_tls
        if self.use_tls:
            self.tls_cert, self.tls_key = require_quest_tls()
        else:
            self.tls_cert = None
            self.tls_key = None
        self.quest_record_buttons = bool(quest_record_buttons)
        self.frame_buffer = FrameBuffer(max_encode_fps=30.0)
        self._ws_thread = None
        self._http_thread = None
        self._connections = set()
        self._active_ws = None
        self._queue = []
        self._client_views = {}
        self._client_frame_transports = {}
        self._viewer_ws = set()
        self._status_ws = set()
        self._last_activity = None
        self._last_quest_log = 0.0
        self._quest_button_prev = {}
        self._status_lock = threading.Lock()
        self._status_id = 0
        self._status = {
            "phase": "idle",
            "message": "Waiting for teleop events...",
            "recording": False,
            "samples": 0,
            "timestamp": time.time(),
        }

    def start(self):
        self._ws_thread = threading.Thread(target=self._run_ws, daemon=True)
        self._ws_thread.start()
        self._http_thread = threading.Thread(target=self._run_http, daemon=True)
        self._http_thread.start()
        time.sleep(0.2)

    def update_frame(self, rgb_frame):
        if self._connections:
            self.frame_buffer.update_rgb(rgb_frame, jpeg_quality=self.jpeg_quality)

    def requested_frame_names(self, default_name: str = "teleop") -> set[str]:
        requested = set(self._client_views.values()) if self._connections else set()
        if self._active_ws is not None:
            requested.add(default_name)
        return self.frame_buffer.requested_names(requested)

    def update_frames(self, rgb_frames: dict[str, object], default_name: str = "teleop"):
        requested = self.requested_frame_names(default_name)
        if not requested:
            return
        self.frame_buffer.update_many(
            rgb_frames,
            jpeg_quality=self.jpeg_quality,
            default_name=default_name,
            requested=requested,
        )

    def set_status(self, message: str, *, phase: str = "info", **fields):
        payload = {
            "phase": str(phase),
            "message": str(message),
            "timestamp": time.time(),
            **fields,
        }
        with self._status_lock:
            self._status_id += 1
            self._status.update(payload)
            self._status["id"] = self._status_id

    def _status_snapshot(self):
        with self._status_lock:
            payload = dict(self._status)
            payload["id"] = self._status_id
        payload["type"] = "status"
        return payload

    def status_callback(self, message: str, *, phase: str = "info", **fields):
        self.set_status(message, phase=phase, **fields)

    def _handle_quest_button_edges(self, websocket, data: dict):
        controllers = data.get("controllers") or {}
        left = controllers.get("left") or {}
        right = controllers.get("right") or {}
        current = {
            "left_secondary": bool(left.get("secondary")),
            "right_primary": bool(right.get("primary")),
            "right_secondary": bool(right.get("secondary")),
        }
        previous = self._quest_button_prev.get(websocket, {})

        if self.quest_record_buttons and current["right_primary"] and not previous.get("right_primary", False):
            self.input_state.request_start_recording()
            self.set_status("A received: start recording requested", phase="recording", recording=True)
        if self.quest_record_buttons and current["right_secondary"] and not previous.get("right_secondary", False):
            self.input_state.request_stop_recording()
            self.set_status("B received: save recording requested", phase="saving", recording=False, save_progress=0.0)
        if current["left_secondary"] and not previous.get("left_secondary", False):
            self.input_state.request_reset()
            self.set_status("Y received: reset requested", phase="reset", recording=False)

        self._quest_button_prev[websocket] = current

    def _ssl_context(self):
        if self.use_tls is False:
            return None
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certfile=str(self.tls_cert), keyfile=str(self.tls_key))
        return context

    @property
    def http_scheme(self) -> str:
        return "https" if self._ssl_context() is not None else "http"

    def _run_ws(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self._serve_ws())

    async def _serve_ws(self):
        import websockets

        ssl_context = self._ssl_context()
        scheme = "wss" if ssl_context else "ws"
        async with websockets.serve(
            self._ws_handler,
            self.host,
            self.ws_port,
            ssl=ssl_context,
            max_size=2**20,
            ping_interval=20,
            ping_timeout=60,
        ):
            print(f"[TeleopStream] WebSocket: {scheme}://{self.host}:{self.ws_port}")
            await asyncio.Future()

    def _websocket_path(self, websocket) -> str:
        request = getattr(websocket, "request", None)
        if request is not None and getattr(request, "path", None):
            return request.path
        return getattr(websocket, "path", "") or ""

    def _websocket_role(self, websocket) -> str:
        query = parse_qs(urlparse(self._websocket_path(websocket)).query)
        return (query.get("role") or ["controller"])[0]

    async def _ws_handler(self, websocket):
        role = self._websocket_role(websocket)
        if role == "status":
            self._status_ws.add(websocket)
            try:
                await websocket.send(json.dumps({"type": "status_connected"}))
                await websocket.send(json.dumps(self._status_snapshot()))
                print(f"[TeleopStream] Status monitor connected: {getattr(websocket, 'remote_address', '<unknown>')}")
                await self._send_status(websocket)
            finally:
                self._status_ws.discard(websocket)
            return

        self._connections.add(websocket)
        self._client_views[websocket] = "teleop"
        self._client_frame_transports[websocket] = "websocket"
        if role == "viewer":
            self._viewer_ws.add(websocket)
            await websocket.send(json.dumps({"type": "viewer"}))
            await websocket.send(json.dumps(self._status_snapshot()))
            print(f"[TeleopStream] Viewer connected: {getattr(websocket, 'remote_address', '<unknown>')}")
        else:
            await self._make_active(websocket)
        try:
            recv_task = asyncio.create_task(self._receive(websocket))
            send_task = asyncio.create_task(self._send_frames(websocket))
            done, pending = await asyncio.wait([recv_task, send_task], return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
        finally:
            self._connections.discard(websocket)
            self._viewer_ws.discard(websocket)
            self._client_views.pop(websocket, None)
            self._client_frame_transports.pop(websocket, None)
            self._quest_button_prev.pop(websocket, None)
            if websocket is self._active_ws:
                self._active_ws = None
                self._last_activity = None
                self.input_state.clear()
                await self._promote_next()
            elif websocket in self._queue:
                self._queue.remove(websocket)
                await self._broadcast_queue()

    async def _make_active(self, websocket):
        previous = self._active_ws
        if websocket in self._queue:
            self._queue.remove(websocket)
        if previous is not None and previous is not websocket and previous in self._connections:
            if previous not in self._queue:
                self._queue.insert(0, previous)
            try:
                await previous.send(json.dumps({"type": "viewer"}))
            except Exception:
                self._connections.discard(previous)
        await self._set_active(websocket)
        await self._broadcast_queue()

    async def _set_active(self, websocket):
        self._active_ws = websocket
        self._last_activity = time.monotonic()
        print(f"[TeleopStream] Active controller connected: {getattr(websocket, 'remote_address', '<unknown>')}")
        await websocket.send(json.dumps({"type": "active"}))

    async def _promote_next(self):
        while self._queue:
            ws = self._queue.pop(0)
            try:
                await self._set_active(ws)
                await self._broadcast_queue()
                return
            except Exception:
                self._connections.discard(ws)
        self.input_state.clear()

    async def _broadcast_queue(self):
        for idx, ws in enumerate(self._queue):
            try:
                await ws.send(json.dumps({"type": "queue", "position": idx + 1, "total": len(self._queue)}))
            except Exception:
                pass

    async def _receive(self, websocket):
        async for message in websocket:
            try:
                data = json.loads(message)
            except json.JSONDecodeError:
                continue
            msg_type = data.get("type")
            if msg_type == "view":
                self._client_views[websocket] = str(data.get("camera") or "teleop")
                transport = str(data.get("transport") or "websocket")
                self._client_frame_transports[websocket] = (
                    transport if transport in {"http", "websocket"} else "websocket"
                )
                continue
            if websocket is not self._active_ws:
                continue
            self._last_activity = time.monotonic()
            if msg_type == "keys":
                self.input_state.set_keys(data.get("keys", []), client_ts=data.get("timestamp"))
            elif msg_type == "quest_state":
                self._log_quest_state(data)
                self._handle_quest_button_edges(websocket, data)
                self.input_state.update_quest(data, client_ts=data.get("timestamp"))
            elif msg_type == "reset":
                self.input_state.request_reset()
            elif msg_type == "record_start":
                self.input_state.request_start_recording()
                self.set_status("Start recording requested from web button", phase="recording", recording=True)
            elif msg_type == "record_stop":
                self.input_state.request_stop_recording()
                self.set_status("Save recording requested from web button", phase="saving", recording=False, save_progress=0.0)

    def _log_quest_state(self, data):
        now = time.monotonic()
        if now - self._last_quest_log < 1.0:
            return
        self._last_quest_log = now
        controllers = data.get("controllers") or {}
        parts = []
        for hand in ("left", "right"):
            state = controllers.get(hand) or {}
            pose = state.get("pose") or {}
            has_pose = bool(pose.get("position") and pose.get("orientation"))
            parts.append(
                f"{hand}:connected={bool(state.get('connected'))} "
                f"tracked={bool(state.get('tracked'))} "
                f"trigger={float(state.get('trigger') or 0.0):.2f} "
                f"squeeze={float(state.get('squeeze') or 0.0):.2f} "
                f"pose={has_pose}"
            )
        print(f"[TeleopStream] Quest state session={bool(data.get('session_active'))} " + " | ".join(parts))

    async def _send_status(self, websocket):
        last_status_id = -1
        interval = 1.0 / max(1, self.target_send_fps)
        while True:
            status = self._status_snapshot()
            if status.get("id", 0) != last_status_id:
                try:
                    await websocket.send(json.dumps(status))
                    last_status_id = status.get("id", 0)
                except Exception:
                    break
            await asyncio.sleep(interval)

    async def _send_frames(self, websocket):
        last_frame_ids = {}
        last_status_id = -1
        interval = 1.0 / max(1, self.target_send_fps)
        while True:
            if (
                websocket is self._active_ws
                and self._last_activity is not None
                and time.monotonic() - self._last_activity > self.idle_timeout
            ):
                await websocket.close()
                break

            if (
                websocket not in self._viewer_ws
                and self._client_frame_transports.get(websocket, "websocket") == "websocket"
            ):
                view_name = self._client_views.get(websocket, "teleop")
                frame_bytes, frame_id, selected_name = self.frame_buffer.get(view_name)
                if frame_bytes is not None and frame_id != last_frame_ids.get(selected_name, -1):
                    try:
                        await websocket.send(frame_bytes)
                        last_frame_ids[selected_name] = frame_id
                    except Exception:
                        break

            status = self._status_snapshot()
            if status.get("id", 0) != last_status_id:
                try:
                    await websocket.send(json.dumps(status))
                    last_status_id = status.get("id", 0)
                except Exception:
                    break

            if websocket is self._active_ws:
                client_ts = self.input_state.pop_client_ts()
                if client_ts is not None:
                    try:
                        await websocket.send(json.dumps({"type": "pong", "client_ts": client_ts}))
                    except Exception:
                        break
            await asyncio.sleep(interval)

    def _run_http(self):
        handler = functools.partial(
            _SilentHTTPHandler,
            directory=self.web_dir,
            frame_buffer=self.frame_buffer,
            status_getter=self._status_snapshot,
        )
        httpd = http.server.ThreadingHTTPServer((self.host, self.http_port), handler)
        ssl_context = self._ssl_context()
        if ssl_context is not None:
            httpd.socket = ssl_context.wrap_socket(httpd.socket, server_side=True)
            scheme = "https"
        else:
            scheme = "http"
        print(f"[TeleopStream] Web UI: {scheme}://{self.host}:{self.http_port}")
        httpd.serve_forever()


class _SilentHTTPHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, frame_buffer=None, status_getter=None, **kwargs):
        self.frame_buffer = frame_buffer
        self.status_getter = status_getter
        super().__init__(*args, **kwargs)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/status.json":
            status = self.status_getter() if self.status_getter is not None else {"type": "status", "phase": "idle"}
            data = json.dumps(status, default=str).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/frame.jpg":
            query = parse_qs(parsed.query)
            view = (query.get("view") or ["teleop"])[0]
            if self.frame_buffer is not None:
                self.frame_buffer.request(view)
            frame_bytes, _, selected = self.frame_buffer.get(view) if self.frame_buffer is not None else (None, 0, view)
            if frame_bytes is None:
                self.send_response(503)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"No frame yet")
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("X-Lift2-View", selected or view)
            self.send_header("Content-Length", str(len(frame_bytes)))
            self.end_headers()
            self.wfile.write(frame_bytes)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def log_message(self, format, *args):
        pass
