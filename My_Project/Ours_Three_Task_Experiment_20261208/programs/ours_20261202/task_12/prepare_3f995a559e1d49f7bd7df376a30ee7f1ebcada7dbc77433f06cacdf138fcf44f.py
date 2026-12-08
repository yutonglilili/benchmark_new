"""Prepare one door-part surface-frame request from a saved public observation.

Compatible context: a recorded ``get_object_pose`` capture whose observation
still carries the filtered WORLD point cloud of a detected door-panel region.
The recorded text prompt identifies the part; the camera/frame fields are kept
as provenance only.  Everything the original call returned about the pose
(position / quaternion / extent / OBB) is withheld on purpose: the tool must
derive the part frame from the measured points.

Any other capture is reported as unavailable through
``ours_public_api.InputUnavailable``.
"""
import numpy as np

from ours_public_api import InputUnavailable

MIN_POINTS = 16
MAX_POINTS = 20000
NON_PANEL_WORDS = ("handle", "knob", "drawer", "hinge", "pull", "shelf")


def _as_label(value):
    if isinstance(value, str):
        return value
    return None


def _panel_label(context):
    """Recorded prompt/target wording, if it names the door panel itself."""
    label = _as_label(context.get("target_entity"))
    if label is None:
        args = context.get("args")
        if isinstance(args, (list, tuple)) and args:
            label = _as_label(args[0])
    if label is None:
        return None
    text = label.strip().lower()
    if "door" not in text:
        return None
    if any(word in text for word in NON_PANEL_WORDS):
        return None
    return label.strip()


def _points_from_state(state):
    """World points of the recorded get_object_pose return value."""
    if isinstance(state, dict):
        for key in ("points_world", "points", "world_points"):
            if state.get(key) is not None:
                return state[key]
        return None
    if isinstance(state, (list, tuple)):
        if len(state) < 4:
            return None
        return state[3]
    return None


def _clean_points(raw):
    try:
        array = np.asarray(raw, dtype=float)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable("recorded points are not numeric") from exc
    if array.ndim != 2 or array.shape[1] != 3:
        raise InputUnavailable("recorded points are not an (N,3) cloud")
    finite = array[np.isfinite(array).all(axis=1)]
    if finite.shape[0] < MIN_POINTS:
        raise InputUnavailable("recorded cloud has too few finite world points")
    if finite.shape[0] > MAX_POINTS:
        stride = int(np.ceil(finite.shape[0] / float(MAX_POINTS)))
        finite = finite[::stride]
    return np.ascontiguousarray(finite, dtype=np.float64)


def _as_frame(value):
    """Recorded frame index as an int when it is stored numerically."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("saved context is not an object")
    if context.get("operation") != "get_object_pose":
        raise InputUnavailable("capture is not a saved get_object_pose observation")
    label = _panel_label(context)
    if label is None:
        raise InputUnavailable("recorded target wording does not name the door panel")
    points = _clean_points(_points_from_state(context.get("observation")))
    camera = context.get("input_camera")
    frame = context.get("input_frame")
    return {
        "points_world": points,
        "point_count": int(points.shape[0]),
        "target_label": label,
        "camera": camera if isinstance(camera, str) and camera else None,
        "frame": _as_frame(frame),
    }
