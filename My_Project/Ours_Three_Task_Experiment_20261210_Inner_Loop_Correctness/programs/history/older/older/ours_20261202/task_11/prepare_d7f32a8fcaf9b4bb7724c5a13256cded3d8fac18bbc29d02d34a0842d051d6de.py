"""Prepare the input of a drawer-front navigation-target estimator from ONE saved capture.

The only supported source is a saved public ``get_object_pose`` read of the white
bedside table's drawer (front panel, drawer handle or knob).  That five-field public
result carries the observed surface points plus the fitted oriented box, which is the
raw geometry needed to decide on which side of the furniture the base should stand.

Nothing is measured from the capture here: the preparer only validates that the record
holds a usable patch (a finite point cloud and a finite oriented box) and re-expresses
it as the tool input contract.  Estimating the outward axis and the standoff goal is
the tool's job.
"""
import numpy as np

from ours_public_api import InputUnavailable

SUPPORTED_OPERATION = "get_object_pose"

#: prompts that may reasonably observe the white bedside table or its drawer part
FURNITURE_WORDS = (
    "drawer", "handle", "knob", "pull", "nightstand", "bedside", "table",
)

#: a plane / face estimate needs at least three points; four keeps the fit honest
MIN_POINTS = 4

#: horizontal base standoff used by the recorded policy before the pull (metres)
STANDOFF_M = 0.54


def _vector(value, size):
    """Finite float copy of a length-``size`` vector, or None."""
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    if array.size != size or not np.all(np.isfinite(array)):
        return None
    return array


def _rotation(value):
    """Finite, nearly orthonormal 3x3 rotation whose columns are the box axes."""
    try:
        array = np.asarray(value, dtype=float)
    except Exception:
        return None
    if array.shape != (3, 3) or not np.all(np.isfinite(array)):
        return None
    if not np.allclose(array.T @ array, np.eye(3), atol=5e-3):
        return None
    if float(np.linalg.det(array)) <= 0.0:
        return None
    return array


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
    if not any(word in label.lower() for word in FURNITURE_WORDS):
        raise InputUnavailable("capture is not a bedside-table/drawer prompt: %r" % (label,))

    observation = context.get("observation")
    if not isinstance(observation, (list, tuple)) or len(observation) < 5:
        raise InputUnavailable("get_object_pose result is not the five-field public tuple")
    position, _quaternion, extent, points, box = observation[:5]
    if position is None or points is None:
        raise InputUnavailable("detection is empty (below-threshold result)")

    centre = _vector(position, 3)
    if centre is None:
        raise InputUnavailable("observed OBB centre is not a finite 3-vector")
    sizes = _vector(extent, 3)
    if sizes is None or np.any(sizes <= 0.0):
        raise InputUnavailable("observed OBB extent is missing or degenerate")

    try:
        cloud = np.asarray(points, dtype=float).reshape(-1, 3)
    except Exception:
        raise InputUnavailable("observed points are not an (N,3) array")
    cloud = cloud[np.all(np.isfinite(cloud), axis=1)]
    if cloud.shape[0] < MIN_POINTS:
        raise InputUnavailable("observed point cloud has fewer than %d finite points" % MIN_POINTS)

    rotation = None
    if isinstance(box, dict):
        rotation = _rotation(box.get("R"))
        if rotation is None:
            rotation = _rotation(box.get("rotation"))
    if rotation is None:
        raise InputUnavailable("observed oriented box has no finite orthonormal rotation")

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
        "obb_center_world": [float(v) for v in centre],
        "obb_extent_m": [float(v) for v in sizes],
        "obb_rotation_world": [[float(v) for v in row] for row in rotation],
        "standoff_m": float(STANDOFF_M),
    }
