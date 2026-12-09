"""Prepare one handle-grasp-frame request from a saved public observation.

Compatible context: a recorded ``get_object_pose`` capture whose observation
still carries the filtered WORLD point cloud of the detected door-handle (or
door/panel) region.  The recorded prompt identifies the part; camera and frame
are kept as provenance only.  Everything the original call returned about the
part pose (position / quaternion / extent / OBB) is withheld on purpose: the
tool must derive the grasp point and bar axis from the measured points.

Any other capture is reported as unavailable through
``ours_public_api.InputUnavailable``.
"""
import numpy as np

from ours_public_api import InputUnavailable

MIN_POINTS = 8
MAX_POINTS = 5000
PART_WORDS = ("handle", "door", "knob", "bar")


def _as_label(value):
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _part_label(context):
    """Recorded prompt/target wording, if it names the handle/door region."""
    label = _as_label(context.get("target_entity"))
    if label is None:
        args = context.get("args")
        if isinstance(args, (list, tuple)):
            for item in args:
                label = _as_label(item)
                if label is not None:
                    break
    if label is None:
        return None
    text = label.lower()
    if not any(word in text for word in PART_WORDS):
        return None
    return label


def _points_from_state(state):
    """World points of the recorded get_object_pose observation."""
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
    label = _part_label(context)
    if label is None:
        raise InputUnavailable("recorded target wording does not name a handle/door part")
    points = _clean_points(_points_from_state(context.get("observation")))
    camera = context.get("input_camera")
    return {
        "points_world": points,
        "point_count": int(points.shape[0]),
        "target_label": label,
        "camera": camera if isinstance(camera, str) and camera else None,
        "frame": _as_frame(context.get("input_frame")),
    }
