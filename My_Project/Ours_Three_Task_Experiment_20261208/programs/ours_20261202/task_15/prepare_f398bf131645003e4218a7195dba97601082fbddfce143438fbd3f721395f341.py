"""Prepare grasp-approach planning inputs from one saved public observation.

Supported public context: ``get_object_pose`` and only that operation.  The
saved observation is the five-item detection tuple
``(position, orientation, extent, points_world, score)``; only the public
fields that describe the segmented cup are forwarded, as plain JSON values.
"""

import math

from ours_public_api import InputUnavailable
from public_codec import restore_public

SUPPORTED_OPERATIONS = ("get_object_pose",)

MAX_POINTS = 400          # even-stride subsample keeps the input small
MIN_POINTS = 18           # fewer return points cannot describe a graspable cup
MAX_OBJECT_DIM_M = 0.16   # a cup-scale object; larger blobs are containers
MAX_CLOUD_SPAN_M = 0.35   # reject clouds that are not object-sized


def _vector(value, size):
    """Finite float list of exactly ``size`` entries, or None."""
    if value is None:
        return None
    try:
        rows = list(value)
    except Exception:
        return None
    if len(rows) < size:
        return None
    try:
        out = [float(v) for v in rows[:size]]
    except Exception:
        return None
    if not all(math.isfinite(v) for v in out):
        return None
    return out


def _cloud(value):
    """Finite world XYZ rows; malformed rows are dropped, never fatally."""
    if value is None:
        return []
    try:
        rows = list(value)
    except Exception:
        return []
    points = []
    for row in rows:
        point = _vector(row, 3)
        if point is not None:
            points.append(point)
    return points


def _score(value):
    try:
        out = float(value)
    except Exception:
        return None
    return out if math.isfinite(out) else None


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("context is not an object")
    operation = context.get("operation")
    if operation not in SUPPORTED_OPERATIONS:
        raise InputUnavailable("unsupported public operation: %r" % (operation,))

    observation = restore_public(context.get("observation"))
    args = restore_public(context.get("args") or [])
    if not isinstance(observation, (list, tuple)) or len(observation) < 5:
        raise InputUnavailable("observation is not a five-item detection tuple")

    position = _vector(observation[0], 3)
    if position is None:
        raise InputUnavailable("detection reported no finite world position")
    points = _cloud(observation[3])
    if len(points) < MIN_POINTS:
        raise InputUnavailable("segmented cloud has %d finite points (need %d)"
                               % (len(points), MIN_POINTS))

    extent = _vector(observation[2], 3)
    if extent is not None and max(abs(v) for v in extent) > MAX_OBJECT_DIM_M:
        raise InputUnavailable("detection extent exceeds a cup-sized object")
    span = max(max(row[k] for row in points) - min(row[k] for row in points)
               for k in range(3))
    if span > MAX_CLOUD_SPAN_M:
        raise InputUnavailable("cloud span %.3f m is not object-sized" % span)

    label = context.get("target_entity")
    if not isinstance(label, str) and len(args) >= 1 and isinstance(args[0], str):
        label = args[0]
    if not isinstance(label, str) or "cup" not in label.lower():
        raise InputUnavailable("target entity is not the task cup: %r" % (label,))

    camera = context.get("input_camera")
    frame = context.get("input_frame")
    stride = max(1, int(math.ceil(len(points) / float(MAX_POINTS))))
    kept = [[float(row[0]), float(row[1]), float(row[2])]
            for row in points[::stride][:MAX_POINTS]]
    return {
        "target_entity": label,
        "camera": camera if isinstance(camera, str) else None,
        "frame": int(frame) if isinstance(frame, int) and not isinstance(frame, bool) else None,
        "position_world": position,
        "extent_m": extent,
        "points_world": kept,
        "point_count": len(kept),
        "detection_score": _score(observation[4]),
    }
