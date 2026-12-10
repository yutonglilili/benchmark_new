"""Prepare a drawer-pull input from one saved public get_object_pose capture.

The saved context is a single public read of the drawer (or of its knob / pull
handle).  The tool input is exactly that measured surface geometry, expressed as
plain floats in the world frame with metres and a wxyz quaternion, so a deployed
program can recover the drawer's translation axis and a grip point without any
authored asset knowledge.
"""

from ours_public_api import InputUnavailable

# Prompts that target the bedside-table drawer front, its knob or its handle.
DRAWER_HINTS = ("drawer", "knob", "handle", "pull", "bedside", "nightstand")

MIN_POINTS = 4


def _decode(value):
    """Accept restored public values and replay-coded ones alike."""
    if isinstance(value, dict) and "__ours_type__" in value:
        kind = value["__ours_type__"]
        if kind == "ndarray":
            import base64
            import io

            import numpy as np

            try:
                return np.load(io.BytesIO(base64.b64decode(value["npy"])), allow_pickle=False)
            except Exception:
                return None
        if kind in ("list", "tuple"):
            return [_decode(item) for item in value.get("items") or []]
        if kind == "dict":
            return {str(k): _decode(v) for k, v in (value.get("items") or {}).items()}
        if kind in ("oriented_box", "pointcloud"):
            return {k: _decode(v) for k, v in value.items() if k != "__ours_type__"}
        if kind == "float":
            try:
                return float(value["value"])
            except Exception:
                return None
        return None
    if isinstance(value, dict):
        return {str(k): _decode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def _numeric(value, shape):
    """Finite float64 array of the requested shape, or None."""
    import numpy as np

    value = _decode(value)
    if value is None:
        return None
    try:
        array = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if shape is not None and array.shape != tuple(shape):
        return None
    if array.size == 0 or not np.isfinite(array).all():
        return None
    return array.astype(float, copy=False)


def _points(value):
    """Finite (N, 3) world points with at least MIN_POINTS usable rows."""
    import numpy as np

    value = _decode(value)
    if value is None:
        return None
    try:
        array = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if array.ndim != 2 or array.shape[1] != 3:
        return None
    array = array[np.isfinite(array).all(axis=1)]
    if array.shape[0] < MIN_POINTS:
        return None
    return array


def _label(context):
    target = context.get("target_entity")
    if isinstance(target, str) and target.strip():
        return target.strip()
    args = context.get("args")
    if isinstance(args, (list, tuple)) and args and isinstance(args[0], str):
        return args[0].strip()
    return None


def _floats(array):
    return [float(x) for x in array.reshape(-1).tolist()] if array is not None else None


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("saved context is not an object")
    if context.get("operation") != "get_object_pose":
        raise InputUnavailable("capture is not a get_object_pose read")
    observation = _decode(context.get("observation"))
    if not isinstance(observation, (list, tuple)) or len(observation) < 4:
        raise InputUnavailable("get_object_pose observation does not carry position/quaternion/extent/points")

    label = _label(context)
    if label is None:
        raise InputUnavailable("capture does not name the queried object")
    if not any(hint in label.lower() for hint in DRAWER_HINTS):
        raise InputUnavailable("capture target is not the bedside-table drawer: " + label)

    position = _numeric(observation[0], (3,))
    if position is None:
        raise InputUnavailable("world position is missing or not a finite 3-vector")
    points = _points(observation[3])
    if points is None:
        raise InputUnavailable("fewer than %d finite world surface points" % MIN_POINTS)

    payload = {
        "object_label": label,
        "object_position_world": _floats(position),
        "object_quaternion_wxyz": _floats(_numeric(observation[1], (4,))),
        "object_extent_m": _floats(_numeric(observation[2], (3,))),
        "surface_points_world": points.tolist(),
        "obb_center_world": None,
        "obb_extent_m": None,
        "obb_rotation": None,
        "camera": context.get("input_camera") if isinstance(context.get("input_camera"), str) else None,
        "frame": context.get("input_frame") if type(context.get("input_frame")) is int else None,
    }
    if len(observation) > 4:
        box = _decode(observation[4])
        if isinstance(box, dict):
            payload["obb_center_world"] = _floats(_numeric(box.get("center"), (3,)))
            payload["obb_extent_m"] = _floats(_numeric(box.get("extent"), (3,)))
            payload["obb_rotation"] = _floats(_numeric(box.get("R"), (3, 3)))
    if payload["object_quaternion_wxyz"] is None:
        raise InputUnavailable("pose quaternion is missing or not a finite 4-vector")
    return payload
