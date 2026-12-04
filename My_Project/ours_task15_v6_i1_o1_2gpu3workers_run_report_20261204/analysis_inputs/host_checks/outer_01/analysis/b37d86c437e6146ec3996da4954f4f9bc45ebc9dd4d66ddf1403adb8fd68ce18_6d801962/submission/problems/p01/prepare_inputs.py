"""Extract one recorded get_object_pose context into candidate inputs.

Only extraction, validation, conversion and missing-data reporting happen here.
The plausibility decision and all geometry estimation belong to the candidate.
"""
import numpy as np


def _vec(value, length):
    if value is None:
        return None
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if array.size != length or not np.isfinite(array).all():
        return None
    return [float(x) for x in array]


def _points(value):
    if value is None:
        return np.zeros((0, 3), dtype=float)
    try:
        array = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return np.zeros((0, 3), dtype=float)
    if array.ndim != 2 or array.shape[1] != 3:
        array = array.reshape(-1, 3) if array.size % 3 == 0 else np.zeros((0, 3), dtype=float)
    if array.size == 0:
        return np.zeros((0, 3), dtype=float)
    return array[np.isfinite(array).all(axis=1)]


def _text(value):
    return value if isinstance(value, str) else None


def prepare_inputs(inputs):
    context = inputs if isinstance(inputs, dict) else {}
    missing = []
    operation = _text(context.get("operation")) or "get_object_pose"
    args = context.get("args") or []
    requested = None
    if isinstance(args, (list, tuple)) and args and isinstance(args[0], str):
        requested = args[0]
    requested = requested or _text(context.get("target_entity"))
    if requested is None:
        missing.append("requested_name")

    observation = context.get("observation")
    position = quaternion = recorded_extent = None
    points = np.zeros((0, 3), dtype=float)
    obb_center = obb_extent = None
    items = list(observation) if isinstance(observation, (list, tuple)) else []
    if not items:
        missing.append("observation")
    else:
        if len(items) > 0:
            position = _vec(items[0], 3)
        if len(items) > 1:
            quaternion = _vec(items[1], 4)
        if len(items) > 2:
            recorded_extent = _vec(items[2], 3)
        if len(items) > 3:
            points = _points(items[3])
        if len(items) > 4 and isinstance(items[4], dict):
            obb_center = _vec(items[4].get("center"), 3)
            obb_extent = _vec(items[4].get("extent"), 3)
    for name, value in (("position", position), ("quaternion_wxyz", quaternion)):
        if value is None:
            missing.append(name)
    if recorded_extent is None:
        missing.append("recorded_extent_m")
    if points.shape[0] == 0:
        missing.append("points")

    stamp = context.get("capture_stamp")
    return {
        "operation": operation,
        "requested_name": requested,
        "target_entity": _text(context.get("target_entity")),
        "capture_id": _text(context.get("capture_id")),
        "capture_stamp": stamp if isinstance(stamp, dict) else None,
        "input_camera": _text(context.get("input_camera")),
        "input_frame": context.get("input_frame") if isinstance(context.get("input_frame"), int) else None,
        "position": position,
        "quaternion_wxyz": quaternion,
        "recorded_extent_m": recorded_extent,
        "points": points,
        "point_count": int(points.shape[0]),
        "obb_center": obb_center,
        "obb_extent": obb_extent,
        "missing": missing,
    }
