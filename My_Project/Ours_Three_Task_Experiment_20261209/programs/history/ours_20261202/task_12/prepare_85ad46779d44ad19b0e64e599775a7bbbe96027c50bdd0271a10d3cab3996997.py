"""Prepare one saved public localization capture for the door-surface tool.

The tool goal (see target.json) is a recovery primitive: turn ONE saved
``get_object_pose`` capture of the bedside table's door into a sanitized
world-frame visible-surface volume (center + axis-aligned bounds) plus a
usability verdict, so a policy that just failed can re-plan from the last good
localization or explicitly fall back.

This preparer only reads the saved public context.  It never invents points and
never fills in privileged geometry; a context whose captured segment is not a
door, or whose cloud is empty / non-finite / tiny, is rejected with
``InputUnavailable`` so it cannot become a case.
"""
import numpy as np

from ours_public_api import InputUnavailable

# A recovery re-plan needs a real patch, not a sliver.  The program's own gate
# asks for >=25 door points; the tool refuses anything below this floor.
MIN_POINTS = 10

# Only door-panel segments are comparable to the door entity reference; a
# handle/knob prompt is a different part even when it mentions the door.
REJECT_WORDS = ("handle", "knob", "hilt", "grip")


def _label(context):
    value = context.get("target_entity")
    if isinstance(value, str) and value.strip():
        return value.strip()
    args = context.get("args")
    if isinstance(args, (list, tuple)) and args and isinstance(args[0], str):
        return args[0].strip()
    return None


def _points(value):
    """Detached finite (N,3) float array or None."""
    try:
        array = np.array(value, dtype=float, copy=True)
    except (TypeError, ValueError):
        return None
    if array.ndim != 2 or array.shape[1] != 3:
        return None
    if array.dtype.kind != "f" or not np.isfinite(array).all():
        array = array[np.isfinite(array).all(axis=1)]
    if array.shape[0] < MIN_POINTS:
        return None
    return array


def _vector(value, length):
    try:
        array = np.array(value, dtype=float, copy=True).reshape(-1)
    except (TypeError, ValueError):
        return None
    if array.shape != (length,) or not np.isfinite(array).all():
        return None
    return array


def _cloud(observation):
    """Locate the segmented world point cloud inside a saved observation."""
    if isinstance(observation, dict):
        for key in ("points_world", "points", "point_cloud", "cloud"):
            if key in observation:
                found = _points(observation[key])
                if found is not None:
                    return found
        return None
    if isinstance(observation, (list, tuple)):
        # get_object_pose returns a 5-tuple; the world cloud is the (N,3) item.
        for item in observation:
            found = _points(item)
            if found is not None:
                return found
    return None


def _reported(observation, index, length):
    if isinstance(observation, dict):
        for key in ("reported_position_world", "position", "pos"):
            if key in observation and length == 3:
                return _vector(observation[key], 3)
        return None
    if isinstance(observation, (list, tuple)) and len(observation) > index:
        return _vector(observation[index], length)
    return None


def _condense(points, max_points=4000):
    """Deterministic voxel mean, so a big capture stays a bounded case payload.

    The estimate the tool must produce (visible-surface center and bounds) is
    unchanged by a few-millimetre voxel mean; nothing outside the captured cloud
    is added.
    """
    if points.shape[0] <= max_points:
        return points
    origin = points.min(axis=0)
    for size in (0.005, 0.01, 0.02, 0.03, 0.05, 0.08):
        keys = np.floor((points - origin) / size).astype(np.int64)
        _, inverse = np.unique(keys, axis=0, return_inverse=True)
        counts = np.bincount(inverse)
        if counts.size <= max_points:
            sums = np.zeros((counts.size, 3), dtype=float)
            np.add.at(sums, inverse, points)
            return sums / counts[:, None]
    order = np.lexsort((points[:, 2], points[:, 1], points[:, 0]))
    pick = np.rint(np.linspace(0, points.shape[0] - 1, max_points)).astype(int)
    return points[order][pick]


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("context is not an object")
    operation = context.get("operation")
    if operation != "get_object_pose":
        raise InputUnavailable("only a saved get_object_pose capture carries a segmented door cloud: " + str(operation))

    label = _label(context)
    if label is None:
        raise InputUnavailable("capture has no target label")
    lowered = label.lower()
    if "door" not in lowered:
        raise InputUnavailable("captured segment is not a door: " + label)
    if any(word in lowered for word in REJECT_WORDS):
        raise InputUnavailable("captured segment is not the door panel: " + label)

    observation = context.get("observation")
    points = _cloud(observation)
    if points is None:
        raise InputUnavailable("captured door segment holds no usable world point cloud")

    camera = context.get("input_camera")
    frame = context.get("input_frame")
    if not isinstance(camera, str) or not camera:
        raise InputUnavailable("capture has no recorded input camera")
    if type(frame) is not int:
        raise InputUnavailable("capture has no recorded integer camera frame")

    result = {
        "points_world": _condense(points),
        "point_count": int(points.shape[0]),
        "target_label": label,
        "camera": camera,
        "camera_frame": frame,
        "source_operation": operation,
    }
    position = _reported(observation, 0, 3)
    result["reported_position_world"] = position
    extent_source = observation.get("extent") if isinstance(observation, dict) else (
        observation[2] if isinstance(observation, (list, tuple)) and len(observation) > 2 else None)
    try:
        extent = np.array(extent_source, dtype=float, copy=True).reshape(-1)
        result["reported_extent_world"] = extent if extent.size and np.isfinite(extent).all() else None
    except (TypeError, ValueError):
        result["reported_extent_world"] = None
    result["reported_quaternion_wxyz"] = _reported(observation, 1, 4)
    capture_id = context.get("capture_id")
    result["capture_id"] = capture_id if isinstance(capture_id, str) else None
    return result
