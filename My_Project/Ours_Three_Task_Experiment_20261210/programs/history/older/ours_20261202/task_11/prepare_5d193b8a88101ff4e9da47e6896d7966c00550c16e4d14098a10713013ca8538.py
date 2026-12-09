"""Prepare the tool input for one saved drawer-surface observation.

Only a single saved context is available and the scored goal is a pure geometry
estimator, so the only compatible public operation is the segmented object
observation ``get_object_pose`` (position, OBB orientation, extent, filtered
world points, OBB record) taken with a known camera frame. Incompatible
captures raise ``InputUnavailable`` instead of inventing geometry or a frame.
"""

from ours_public_api import InputUnavailable

MAX_POINTS = 2000


def _floats(value, size=None):
    """Flat list of finite floats from a list/tuple/numpy array, else None."""
    if value is None:
        return None
    try:
        items = value.tolist() if hasattr(value, "tolist") else list(value)
    except TypeError:
        return None
    if size is not None and len(items) != size:
        return None
    out = []
    for item in items:
        if isinstance(item, (list, tuple)) or hasattr(item, "tolist"):
            return None
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if number != number or number in (float("inf"), float("-inf")):
            return None
        out.append(number)
    return out


def _rows(value, width):
    """(N, width) list of finite floats from a nested sequence, else None."""
    if value is None:
        return None
    try:
        rows = value.tolist() if hasattr(value, "tolist") else list(value)
    except TypeError:
        return None
    out = []
    for row in rows:
        flat = _floats(row, width)
        if flat is None:
            return None
        out.append(flat)
    return out


def _obb_record(value):
    """OBB axes (columns, world) and extent (m) from the recorded OBB mapping."""
    if not isinstance(value, dict):
        return None, None
    rotation = _rows(value.get("R"), 3)
    extent = _floats(value.get("extent"), 3)
    if rotation is None or len(rotation) != 3:
        return None, extent
    # R is recorded row-major; its columns are the OBB axes in the world frame.
    axes = [[rotation[row][col] for row in range(3)] for col in range(3)]
    return axes, extent


def _cap(points):
    if len(points) <= MAX_POINTS:
        return points
    stride = (len(points) + MAX_POINTS - 1) // MAX_POINTS
    return points[::stride][:MAX_POINTS]


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("context is not a mapping")
    operation = context.get("operation")
    if operation != "get_object_pose":
        raise InputUnavailable("unsupported operation: %r" % (operation,))
    observation = context.get("observation")
    if not isinstance(observation, (list, tuple)) or len(observation) < 5:
        raise InputUnavailable("no five-element get_object_pose observation")
    position = _floats(observation[0], 3)
    if position is None:
        raise InputUnavailable("no detection: observation position is absent")
    points = _rows(observation[3], 3)
    if points is None:
        raise InputUnavailable("no filtered world points in the observation")
    points = _cap([row for row in points if _floats(row, 3) is not None])
    if len(points) < 3:
        raise InputUnavailable("fewer than three finite world points")
    camera = context.get("input_camera")
    if not isinstance(camera, str) or not camera:
        raise InputUnavailable("no recorded input camera for this capture")
    frame = context.get("input_frame")
    if isinstance(frame, bool) or not isinstance(frame, int):
        raise InputUnavailable("no recorded input camera frame for this capture")
    quaternion = _floats(observation[1], 4)
    extent = _floats(observation[2], 3)
    axes, obb_extent = _obb_record(observation[4])
    if extent is None:
        extent = obb_extent
    entity = context.get("target_entity")
    if not isinstance(entity, str) or not entity:
        entity = None
    return {
        "entity": entity,
        "camera": camera,
        "frame": frame,
        "position_world": position,
        "quaternion_wxyz": quaternion,
        "obb_axes_world": axes,
        "obb_extent_m": extent,
        "points_world": points,
        "point_count": len(points),
    }
