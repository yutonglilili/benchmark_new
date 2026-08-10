from __future__ import annotations

try:
    import cv2
except ModuleNotFoundError:
    cv2 = None

from input_state import TeleopInputState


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


class Cv2KeyboardPoller:
    """Best-effort local keyboard polling through OpenCV windows."""

    def __init__(self, input_state: TeleopInputState, ttl: float = 0.14, enabled: bool = True):
        self.input_state = input_state
        self.ttl = ttl
        self.enabled = enabled
        self.disabled_reason = None

    def poll(self):
        if cv2 is None or not self.enabled:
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
    """Return whether OpenCV's HighGUI functions are usable in this process."""

    if cv2 is None:
        return False, "OpenCV is not installed."
    try:
        cv2.waitKey(1)
    except cv2.error as exc:
        return False, str(exc)
    return True, None
