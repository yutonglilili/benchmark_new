"""Prepare a docking-plan input from ONE saved public get_object_pose capture.

The saved context must be a get_object_pose read whose observation carries the
segmented surface geometry: world position, WXYZ quaternion, optional extent and
world points.  A capture that returned five ``None`` values (below-threshold
detection) or that comes from another public operation is rejected with
InputUnavailable; nothing is invented and no other capture is combined.

Frames/units: world metres, WXYZ quaternion, stand-off in metres.
"""

import math

from ours_public_api import InputUnavailable

# Stand-off from the observed face centre to the base centre.  The episode's own
# door-clearance constants keep the base centre roughly 0.40-0.48 m away from the
# door face before a pull, so a 0.45 m docking stand-off is inside arm reach.
STANDOFF_M = 0.45
MIN_POINTS = 8
MAX_POINTS = 600


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vector(value, size):
    """Finite float list of the requested length, or None."""
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    numbers = [_finite(item) for item in items]
    if any(number is None for number in numbers):
        return None
    return numbers


def _points(value, limit=MAX_POINTS):
    """Finite (N,3) world points, deterministically decimated to `limit`."""
    if value is None:
        return []
    try:
        rows = list(value)
    except TypeError:
        return []
    out = []
    for row in rows:
        point = _vector(row, 3)
        if point is not None:
            out.append(point)
    if len(out) > limit:
        stride = int(math.ceil(len(out) / float(limit)))
        out = out[::stride][:limit]
    return out


def _unpack(observation):
    """(position, quaternion, extent, points) from the saved read, or None."""
    if isinstance(observation, dict):
        position = observation.get("position", observation.get("position_world"))
        quaternion = observation.get("quaternion", observation.get("quaternion_wxyz"))
        extent = observation.get("extent", observation.get("bbox_extent"))
        points = observation.get("points", observation.get("points_world"))
        return position, quaternion, extent, points
    if isinstance(observation, (list, tuple)):
        if len(observation) >= 4:
            return observation[0], observation[1], observation[2], observation[3]
    return None


def _label(context):
    label = context.get("target_entity")
    if not isinstance(label, str) or not label.strip():
        label = None
        try:
            args = list(context.get("args") or [])
        except TypeError:
            args = []
        for candidate in args:
            if isinstance(candidate, str) and candidate.strip():
                label = candidate
                break
    return label


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("saved context is not an object")
    if context.get("operation") != "get_object_pose":
        raise InputUnavailable("only get_object_pose captures carry a segmented target surface")
    unpacked = _unpack(context.get("observation"))
    if unpacked is None:
        raise InputUnavailable("observation does not have get_object_pose geometry fields")
    position, quaternion, extent, raw_points = unpacked
    points = _points(raw_points)
    if len(points) < MIN_POINTS:
        raise InputUnavailable("observed surface has too few finite world points")
    centre = _vector(position, 3)
    if centre is None:
        # Fall back to the observed centroid only when the OBB centre is absent.
        count = float(len(points))
        centre = [sum(point[axis] for point in points) / count for axis in range(3)]
        if any(not math.isfinite(value) for value in centre):
            raise InputUnavailable("observed surface centre is not finite")
    inputs = {
        "face_points_world": points,
        "face_center_world": centre,
        "face_quaternion_wxyz": _vector(quaternion, 4),
        "face_extent_m": _vector(extent, 3),
        "standoff_m": STANDOFF_M,
    }
    label = _label(context)
    if label is not None:
        inputs["target_label"] = label
    return inputs
