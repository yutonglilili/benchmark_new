"""Preparer: one saved ``get_object_pose`` capture of the cup -> surface cloud.

The saved public call already segmented the queried entity and returned its
world-frame samples.  Only that measured surface is forwarded (plus the recorded
label and camera/frame selectors, which the critic uses as reference selectors).
The detector's own box centre, orientation and extent are deliberately NOT
passed: the tool has to recover the cup axis from the measured surface itself
instead of echoing the detector box, which is exactly the recovery decision this
tool goal is about.

Accepted operation: ``get_object_pose`` (see target.json context_operations).
Every other operation, and any capture that did not query the cup, is reported
as unavailable instead of being guessed at.
"""

import math

import numpy as np

from ours_public_api import InputUnavailable
from public_codec import restore_public

SUPPORTED_OPERATIONS = ("get_object_pose",)

MIN_POINTS = 12          # fewer finite samples cannot describe a cup surface
MAX_POINTS = 2000        # keeps the tool input small; even stride, no reordering
MIN_SPAN_M = 1e-3        # a single duplicated return is not a surface
MAX_SPAN_M = 0.45        # a cup-scale object; larger means the segmentation leaked
CUP_LABEL_TOKENS = ("cup",)


def _cloud(value):
    """(N, 3) finite float64 world points, or None."""
    if isinstance(value, dict):
        value = value.get("points", value.get("points_world"))
    if value is None:
        return None
    try:
        raw = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if raw.ndim != 2 or raw.shape[1] != 3 or raw.shape[0] < MIN_POINTS:
        return None
    points = raw[np.isfinite(raw).all(axis=1)]
    if points.shape[0] < MIN_POINTS:
        return None
    span = float(np.max(points.max(axis=0) - points.min(axis=0)))
    if not math.isfinite(span) or span < MIN_SPAN_M or span > MAX_SPAN_M:
        return None
    return points


def _label(context, args):
    """The recorded query label, preferring the bound target entity."""
    for item in (context.get("target_entity"), *(args or ())):
        if isinstance(item, str) and item.strip():
            return item.strip()
    return ""


def _is_cup(label):
    text = label.lower()
    return any(token in text for token in CUP_LABEL_TOKENS)


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("saved context is not an object")
    operation = context.get("operation")
    if operation not in SUPPORTED_OPERATIONS:
        raise InputUnavailable(
            "operation %r carries no segmented entity surface" % (operation,))

    observation = restore_public(context.get("observation"))
    args = restore_public(context.get("args") or [])
    if isinstance(observation, dict):
        points = _cloud(observation)
    elif isinstance(observation, (list, tuple)) and len(observation) >= 4:
        points = _cloud(observation[3])      # (position, quat, extent, points, box)
    else:
        points = None
    if points is None:
        raise InputUnavailable(
            "segmented surface missing, short, non-finite or not cup sized")

    label = _label(context, args)
    if not _is_cup(label):
        raise InputUnavailable(
            "capture did not query the cup (label %r)" % (label,))

    stride = int(math.ceil(points.shape[0] / float(MAX_POINTS)))
    kept = np.ascontiguousarray(points[::stride][:MAX_POINTS], dtype=np.float64)

    camera = context.get("input_camera")
    frame = context.get("input_frame")
    return {
        "points_world": [[float(x), float(y), float(z)] for x, y, z in kept],
        "n_points": int(kept.shape[0]),
        "target_label": label,
        "camera_id": camera if isinstance(camera, str) else None,
        "camera_frame": (int(frame)
                         if isinstance(frame, int) and not isinstance(frame, bool)
                         else None),
    }
