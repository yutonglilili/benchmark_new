from __future__ import annotations

import copy
import threading
import time
from dataclasses import dataclass, field

import cv2


_KEY_ALIASES = {
    13: "enter",
    8: "backspace",
    27: "esc",
    32: "space",
    81: "left",
    82: "up",
    83: "right",
    84: "down",
    2424832: "left",
    2490368: "up",
    2555904: "right",
    2621440: "down",
    65361: "left",
    65362: "up",
    65363: "right",
    65364: "down",
}


@dataclass
class ControllerState:
    connected: bool = False
    tracked: bool = False
    thumbstick: tuple[float, float] = (0.0, 0.0)
    trigger: float = 0.0
    squeeze: float = 0.0
    primary: bool = False
    secondary: bool = False
    thumbstick_pressed: bool = False
    pose: dict | None = None


@dataclass
class QuestState:
    session_active: bool = False
    recenter_count: int = 0
    controllers: dict[str, ControllerState] = field(
        default_factory=lambda: {"left": ControllerState(), "right": ControllerState()}
    )


class TeleopInputState:
    """Thread-safe input state shared by UI/network threads and the sim loop."""

    def __init__(self):
        self._lock = threading.Lock()
        self._pressed: dict[str, float | None] = {}
        self._quest = QuestState()
        self._reset_requested = False
        self._start_record_requested = False
        self._stop_record_requested = False
        self._last_client_ts = None

    def set_keys(self, keys, *, ttl: float | None = None, client_ts=None):
        expire_at = None if ttl is None else time.monotonic() + ttl
        with self._lock:
            self._pressed = {str(key).lower(): expire_at for key in keys}
            if client_ts is not None:
                self._last_client_ts = client_ts

    def press_key(self, key: str, *, ttl: float = 0.12):
        with self._lock:
            self._pressed[str(key).lower()] = time.monotonic() + ttl

    def is_pressed(self, key: str) -> bool:
        key = key.lower()
        now = time.monotonic()
        with self._lock:
            expires = self._pressed.get(key)
            if expires is None:
                return key in self._pressed
            if expires >= now:
                return True
            self._pressed.pop(key, None)
            return False

    def pressed_keys(self) -> set[str]:
        now = time.monotonic()
        with self._lock:
            expired = [key for key, expires in self._pressed.items() if expires is not None and expires < now]
            for key in expired:
                self._pressed.pop(key, None)
            return set(self._pressed)

    def update_quest(self, payload: dict, client_ts=None):
        controllers = payload.get("controllers") or {}
        parsed = {}
        for hand in ("left", "right"):
            raw = controllers.get(hand) or {}
            thumbstick = raw.get("thumbstick") or [0.0, 0.0]
            parsed[hand] = ControllerState(
                connected=bool(raw.get("connected")),
                tracked=bool(raw.get("tracked")),
                thumbstick=(
                    float(thumbstick[0]) if len(thumbstick) > 0 else 0.0,
                    float(thumbstick[1]) if len(thumbstick) > 1 else 0.0,
                ),
                trigger=float(raw.get("trigger") or 0.0),
                squeeze=float(raw.get("squeeze") or 0.0),
                primary=bool(raw.get("primary")),
                secondary=bool(raw.get("secondary")),
                thumbstick_pressed=bool(raw.get("thumbstick_pressed")),
                pose=copy.deepcopy(raw.get("pose")),
            )
        with self._lock:
            self._quest = QuestState(
                session_active=bool(payload.get("session_active")),
                recenter_count=int(payload.get("recenter_count") or 0),
                controllers=parsed,
            )
            if client_ts is not None:
                self._last_client_ts = client_ts

    def quest_state(self) -> QuestState:
        with self._lock:
            return copy.deepcopy(self._quest)

    def request_reset(self):
        with self._lock:
            self._reset_requested = True

    def consume_reset(self) -> bool:
        with self._lock:
            value = self._reset_requested
            self._reset_requested = False
            return value

    def request_start_recording(self):
        with self._lock:
            self._start_record_requested = True

    def request_stop_recording(self):
        with self._lock:
            self._stop_record_requested = True

    def consume_record_commands(self) -> tuple[bool, bool]:
        with self._lock:
            start = self._start_record_requested
            stop = self._stop_record_requested
            self._start_record_requested = False
            self._stop_record_requested = False
            return start, stop

    def pop_client_ts(self):
        with self._lock:
            ts = self._last_client_ts
            self._last_client_ts = None
            return ts

    def clear(self):
        with self._lock:
            self._pressed.clear()
            self._quest = QuestState()
            self._reset_requested = False
            self._start_record_requested = False
            self._stop_record_requested = False
            self._last_client_ts = None


class EdgeTracker:
    def __init__(self):
        self._prev: dict[str, bool] = {}

    def rising(self, name: str, value: bool) -> bool:
        old = self._prev.get(name, False)
        self._prev[name] = bool(value)
        return bool(value) and not old


class Cv2KeyboardPoller:
    """Read local keyboard events from the active OpenCV window."""

    def __init__(self, input_state: TeleopInputState, ttl: float = 0.14, enabled: bool = True):
        self.input_state = input_state
        self.ttl = ttl
        self.enabled = enabled
        self.disabled_reason = None

    def poll(self):
        if not self.enabled:
            return
        try:
            key_code = cv2.waitKeyEx(1)
        except cv2.error as exc:
            self.enabled = False
            self.disabled_reason = str(exc)
            return
        if key_code == 255:
            return
        key = _KEY_ALIASES.get(key_code)
        if key is None:
            key = _KEY_ALIASES.get(key_code & 0xFF)
        if key is None and 0 <= key_code < 128:
            key = chr(key_code).lower()
        if key:
            self.input_state.press_key(key, ttl=self.ttl)
            if key == "r":
                self.input_state.request_reset()
            elif key == "enter":
                self.input_state.request_start_recording()
            elif key == "backspace":
                self.input_state.request_stop_recording()


def cv2_highgui_status() -> tuple[bool, str | None]:
    """Return whether OpenCV HighGUI is available in this process."""

    try:
        cv2.waitKey(1)
    except cv2.error as exc:
        return False, str(exc)
    return True, None
