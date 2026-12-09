"""Prepare the input of a drawer-front descriptor tool from ONE saved public capture.

The only supported source is a saved ``get_object_pose`` read of the white
bedside table's drawer (front panel, handle or knob).  Its five-field public
result contains the observed surface points plus the fitted oriented box, which
is exactly the raw geometry a pull-frame estimator needs.
"""
import numpy as np

from ours_public_api import InputUnavailable

SUPPORTED_OPERATION = "get_object_pose"
DRAWER_WORDS = ("drawer", "handle", "knob", "pull", "nightstand", "bedside", "table")
MIN_POINTS = 4


def _vector(value, size):
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    if array.size != size or not np.all(np.isfinite(array)):
        return None
    return array


def _rotation(value):
    try:
        array = np.asarray(value, dtype=float)
    except Exception:
        return None
    if array.shape != (3, 3) or not np.all(np.isfinite(array)):
        return None
    if not np.allclose(array.T @ array, np.eye(3), atol=1e-3):
        return None
    return array


def _quaternion_rotation(quat):
    """wxyz -> 3x3 rotation matrix (columns are the box axes)."""
    w, x, y, z = [float(v) for v in quat]
    norm = w * w + x * x + y * y + z * z
    if not np.isfinite(norm) or norm < 1e-12:
        return None
    w, x, y, z = w / norm ** 0.5, x / norm ** 0.5, y / norm ** 0.5, z / norm ** 0.5
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ], dtype=float)


def _label(context):
    for key in ("target_entity",):
        value = context.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    args = context.get("args")
    if isinstance(args, (list, tuple)) and args and isinstance(args[0], str):
        return args[0].strip()
    return ""


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("saved context is not an object")
    if context.get("operation") != SUPPORTED_OPERATION:
        raise InputUnavailable("context operation is not a saved get_object_pose read")

    label = _label(context)
    if not any(word in label.lower() for word in DRAWER_WORDS):
        raise InputUnavailable("capture is not a drawer/handle prompt: %r" % (label,))

    observation = context.get("observation")
    if not isinstance(observation, (list, tuple)) or len(observation) < 5:
        raise InputUnavailable("get_object_pose result is not the five-field public tuple")
    position, quaternion, extent, points, box = observation[:5]
    if position is None or points is None:
        raise InputUnavailable("detection is empty (below-threshold result)")

    center = _vector(position, 3)
    if center is None:
        raise InputUnavailable("observed OBB center is not a finite 3-vector")
    extents = _vector(extent, 3)
    if extents is None or np.any(extents <= 0.0):
        raise InputUnavailable("observed OBB extent is missing or degenerate")

    try:
        cloud = np.asarray(points, dtype=float).reshape(-1, 3)
    except Exception:
        raise InputUnavailable("observed points are not an (N,3) array")
    cloud = cloud[np.all(np.isfinite(cloud), axis=1)]
    if cloud.shape[0] < MIN_POINTS:
        raise InputUnavailable("observed point cloud has fewer than %d points" % MIN_POINTS)

    rotation = None
    if isinstance(box, dict):
        rotation = _rotation(box.get("R"))
        if rotation is None:
            rotation = _rotation(box.get("rotation"))
    if rotation is None:
        norm_quat = _vector(quaternion, 4)
        if norm_quat is None:
            raise InputUnavailable("observed OBB orientation is not a finite quaternion")
        rotation = _quaternion_rotation(norm_quat)
        if rotation is None:
            raise InputUnavailable("observed OBB quaternion is degenerate")

    frame = context.get("input_frame")
    if isinstance(frame, (bool, np.bool_)) or not isinstance(frame, (int, np.integer)):
        frame = None
    else:
        frame = int(frame)
    camera = context.get("input_camera")
    if not isinstance(camera, str) or not camera:
        camera = None
    capture_id = context.get("capture_id")
    if not isinstance(capture_id, str):
        capture_id = None

    return {
        "target_label": label,
        "camera": camera,
        "frame": frame,
        "capture_id": capture_id,
        "points_world": [[float(v) for v in row] for row in cloud],
        "point_count": int(cloud.shape[0]),
        "obb_center_world": [float(v) for v in center],
        "obb_extent_m": [float(v) for v in extents],
        "obb_rotation_world": [[float(v) for v in row] for row in rotation],
    }
