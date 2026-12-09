"""Extract one saved public door-leaf observation into the p01 input contract.

The recorded context is a decoded ``lift2.get_object_pose`` call: the tool
return is ``(position, quaternion_wxyz, extent, points, obb)`` where the
low-score form is five nulls.  Nothing is re-sampled, re-ordered or invented:
the returned rows are the recorded world-frame rows, and the all-null form is
kept as a real case because the refusal branch is part of the contract.
"""
import numpy as np

try:
    from ours_public_api import InputUnavailable
except Exception:  # pragma: no cover - Host provides the published signal
    class InputUnavailable(ValueError):
        pass


def _first(value, keys):
    for key in keys:
        if isinstance(value, dict) and key in value:
            return value[key]
    return None


def _rows(value):
    """Recorded world rows -> (N, 3) float64; None/unreadable -> empty cloud."""
    if value is None:
        return np.empty((0, 3), dtype=np.float64)
    if isinstance(value, dict):
        if not value.get("__ours_array__"):
            return np.empty((0, 3), dtype=np.float64)
        value = value.get("items")
        if value is None:
            return np.empty((0, 3), dtype=np.float64)
    try:
        array = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        return np.empty((0, 3), dtype=np.float64)
    if array.size == 0:
        return np.empty((0, 3), dtype=np.float64)
    if array.ndim != 2 or array.shape[1] != 3:
        if array.size % 3 != 0:
            return np.empty((0, 3), dtype=np.float64)
        array = array.reshape(-1, 3)
    return np.ascontiguousarray(array, dtype=np.float64)


def prepare_inputs(context):
    """Decoded public get_object_pose context -> input_schema dictionary."""
    if not isinstance(context, dict):
        raise InputUnavailable("context is not a decoded observation record")
    observation = context.get("observation")
    position = None
    points = None
    if isinstance(observation, dict) and "observation" not in observation:
        position = _first(observation, ("position", "position_world", "center"))
        points = _first(observation, ("points", "point_cloud", "cloud"))
    elif isinstance(observation, (tuple, list)):
        if len(observation) >= 4:
            position = observation[0]
            points = observation[3]
        elif observation:
            position = observation[0]
    elif observation is not None:
        points = observation
    rows = _rows(points)
    finite = rows[np.all(np.isfinite(rows), axis=1)] if rows.size else rows
    reported = None
    if position is not None:
        try:
            vector = np.asarray(position, dtype=np.float64).reshape(-1)
        except (TypeError, ValueError):
            vector = np.empty((0,), dtype=np.float64)
        if vector.size == 3 and bool(np.all(np.isfinite(vector))):
            reported = [float(vector[0]), float(vector[1]), float(vector[2])]
    operation = context.get("operation") or "get_object_pose"
    if str(operation) != "get_object_pose":
        raise InputUnavailable("recorded operation is not get_object_pose")
    try:
        frame = int(context.get("input_frame"))
    except (TypeError, ValueError):
        frame = -1
    return {
        "operation": "get_object_pose",
        "target_entity": str(context.get("target_entity") or ""),
        "input_camera": str(context.get("input_camera") or ""),
        "input_frame": frame,
        "detection_present": bool(reported is not None and finite.shape[0] > 0),
        "reported_position": reported,
        "point_count": int(finite.shape[0]),
        "points": np.ascontiguousarray(finite, dtype=np.float64),
    }
