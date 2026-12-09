"""Preparer: one saved ``get_object_pose`` context -> visible-surface point cloud.

The saved public call already segmented the queried entity and returned its
world-frame samples.  Only the measured surface is forwarded (plus the recorded
camera/frame identity, which the critic uses as reference selectors); the
detector's own box centre, orientation and extent are deliberately NOT passed,
so the tool has to summarise the surface itself instead of echoing a box.

Accepted operation: ``get_object_pose`` (see target.json context_operations).
Every other operation is reported as unavailable.
"""

import numpy as np

from ours_public_api import InputUnavailable
from public_codec import restore_public

SUPPORTED_OPERATIONS = ("get_object_pose",)

MIN_POINTS = 24          # fewer finite samples cannot describe a surface
MAX_POINTS = 6000        # keeps the tool input small; even stride, no reordering
MIN_SPAN_M = 1e-3        # a single duplicate return is not a surface
MAX_SPAN_M = 4.0         # a table-top entity; larger means a broken segmentation


def _cloud(value):
    """(N, 3) finite float64 world points, or None."""
    if isinstance(value, dict):
        value = value.get("points")
    if value is None:
        return None
    try:
        raw = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if raw.ndim != 2 or raw.shape[1] != 3 or raw.shape[0] < MIN_POINTS:
        return None
    finite = np.isfinite(raw).all(axis=1)
    points = raw[finite]
    if points.shape[0] < MIN_POINTS:
        return None
    span = float(np.max(points.max(axis=0) - points.min(axis=0)))
    if not np.isfinite(span) or span < MIN_SPAN_M or span > MAX_SPAN_M:
        return None
    return points


def _label(context, args):
    label = context.get("target_entity")
    if isinstance(label, str) and label:
        return label
    for item in args:
        if isinstance(item, str) and item:
            return item
    return ""


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("saved context is not an object")
    operation = context.get("operation")
    if operation not in SUPPORTED_OPERATIONS:
        raise InputUnavailable("operation %r carries no segmented entity cloud" % (operation,))

    observation = restore_public(context.get("observation"))
    args = restore_public(context.get("args") or [])
    if isinstance(observation, dict):
        points = _cloud(observation.get("points_world", observation.get("points")))
    elif isinstance(observation, (list, tuple)) and len(observation) >= 4:
        points = _cloud(observation[3])          # (position, quat, extent, points, box)
    else:
        raise InputUnavailable("get_object_pose observation is not a detection tuple")

    if points is None:
        raise InputUnavailable("segmented cloud missing, short, non-finite or not entity sized")

    stride = int(np.ceil(points.shape[0] / float(MAX_POINTS)))
    kept = np.ascontiguousarray(points[::stride][:MAX_POINTS], dtype=np.float64)

    camera = context.get("input_camera")
    frame = context.get("input_frame")
    return {
        "points_world": kept,
        "n_points": int(kept.shape[0]),
        "target_entity": _label(context, args),
        "camera_id": camera if isinstance(camera, str) else None,
        "camera_frame": int(frame) if isinstance(frame, int) and not isinstance(frame, bool) else None,
    }
