"""Prepare one saved drawer observation for the drawer-pull geometry tool.

The tool goal is a recovery computation: from a single saved `get_object_pose`
capture of the bedside-table drawer (or its knob / pull / front panel) estimate
the horizontal world pull line of the drawer front and the world anchor point of
that front, so a policy that lost its grip can re-aim at the moved drawer front
instead of pulling along a stale direction.

Only the observation of one saved context is used. Nothing is re-captured,
nothing is combined across captures, and no privileged scene state is read.
"""
import math

from ours_public_api import InputUnavailable

# Drawer-family prompts that this tool is meaningful for. Other objects have no
# drawer travel axis, so their captures are not usable inputs for this goal.
DRAWER_HINTS = ("drawer", "knob", "handle", "pull", "bedside", "nightstand", "table")
MIN_POINTS = 4
MAX_POINTS = 4000


def _number(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _vector(value, size=None):
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        raw = list(value)
    except TypeError:
        return None
    values = [_number(item) for item in raw]
    if any(item is None for item in values):
        return None
    if size is not None and len(values) != size:
        return None
    return values


def _points(value):
    if value is None or isinstance(value, (str, bytes)):
        return []
    try:
        rows = list(value)
    except TypeError:
        return []
    points = []
    for row in rows:
        point = _vector(row, 3)
        if point is not None:
            points.append(point)
    return points


def _box(value):
    if not isinstance(value, dict):
        return None
    centre = _vector(value.get("center"), 3)
    extent = _vector(value.get("extent"), 3)
    rotation = value.get("R")
    rows = None
    if rotation is not None and not isinstance(rotation, (str, bytes)):
        try:
            rows = [_vector(row, 3) for row in list(rotation)]
        except TypeError:
            rows = None
    if rows is not None and any(row is None for row in rows):
        rows = None
    if rows is not None and len(rows) != 3:
        rows = None
    if centre is None and extent is None and rows is None:
        return None
    return {"center": centre, "extent": extent, "R": rows}


def _decode(observation):
    """Return (position, extent, points, obb) from a get_object_pose observation."""
    if isinstance(observation, dict):
        position = _vector(observation.get("position"), 3)
        extent = _vector(observation.get("extent"), 3)
        points = _points(observation.get("points"))
        return position, extent, points, _box(observation.get("obb"))
    if isinstance(observation, (list, tuple)) and len(observation) >= 4:
        position = _vector(observation[0], 3)
        extent = _vector(observation[2], 3)
        points = _points(observation[3])
        obb = _box(observation[4]) if len(observation) > 4 else None
        return position, extent, points, obb
    return None, None, None, None


def _thin(points):
    if len(points) <= MAX_POINTS:
        return points
    step = int(math.ceil(len(points) / float(MAX_POINTS)))
    return points[::step]


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("saved context is not an object")
    operation = context.get("operation")
    if operation != "get_object_pose":
        raise InputUnavailable("tool needs a saved get_object_pose capture")
    label = context.get("target_entity")
    if isinstance(label, str) and label.strip():
        low = label.lower()
        if not any(hint in low for hint in DRAWER_HINTS):
            raise InputUnavailable("target_entity is not part of the drawer family: " + label)
    position, extent, points, obb = _decode(context.get("observation"))
    if position is None and extent is None and not points:
        raise InputUnavailable("no segmented drawer geometry in this observation")
    if len(points) < MIN_POINTS:
        raise InputUnavailable("observed drawer cloud has %d usable points, need %d"
                               % (len(points), MIN_POINTS))
    points = _thin(points)
    frame = context.get("input_frame")
    if isinstance(frame, bool) or not isinstance(frame, int):
        try:
            frame = int(frame)
        except (TypeError, ValueError):
            frame = None
    camera = context.get("input_camera")
    return {
        "target_entity": label if isinstance(label, str) else None,
        "input_camera": camera if isinstance(camera, str) else None,
        "input_frame": frame,
        "cloud_points_world": points,
        "reported_position_world": position,
        "reported_extent_m": extent,
        "obb": obb,
    }
