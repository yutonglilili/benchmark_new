"""Prepare one segmented-part surface sample from a saved public capture.

Goal supported by this preparer: turn a saved ``get_object_pose`` capture of a
cabinet part (the bedside-table door panel or the handle bar on it) into a
world-frame surface sample from which a tool must measure the part's front-face
plane frame, its two vertical edges, its hinge line and its span (the pull-arc
moment arm).

Only the observed surface points of the capture plus naming metadata are
forwarded.  The service-reported position, OBB extent and OBB object are *not*
forwarded, so the frame, the edges and the hinge line have to be measured from
the geometry itself.

A capture that is not a usable segmented observation (a low-score detection
returned five nulls, too few finite depth points, a different operation) raises
``InputUnavailable`` for that context.
"""
from ours_public_api import InputUnavailable

MAX_POINTS = 4000
VOXEL_M = 0.005
MIN_POINTS = 8
OPERATION = "get_object_pose"


def _candidate_points(observation):
    """Locate the world point array inside a get_object_pose observation."""
    if isinstance(observation, (list, tuple)):
        if len(observation) < 5:
            raise InputUnavailable("get_object_pose observation is not the five-field result")
        return observation[3]
    if isinstance(observation, dict):
        for key in ("points", "points_world", "world_points"):
            if key in observation:
                return observation[key]
    raise InputUnavailable("observation carries no segmented surface points")


def _finite_points(raw):
    import numpy as np

    if raw is None:
        raise InputUnavailable("segmented detection returned no world points")
    try:
        array = np.asarray(raw, dtype=float)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable("world points are not numeric: %s" % (exc,)) from None
    if array.ndim != 2 or array.shape[1] != 3:
        raise InputUnavailable("world points are not an (N, 3) array")
    array = array[np.all(np.isfinite(array), axis=1)]
    if array.shape[0] < MIN_POINTS:
        raise InputUnavailable("fewer than %d finite world points" % MIN_POINTS)
    return array


def _thin(points):
    """Deterministic spatial thinning: 5 mm voxel means, then a hard cap."""
    import numpy as np

    keys = np.floor(points / VOXEL_M).astype(np.int64)
    _, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    cells = int(inverse.max()) + 1
    if cells >= MIN_POINTS and cells < points.shape[0]:
        sums = np.zeros((cells, 3), dtype=float)
        np.add.at(sums, inverse, points)
        counts = np.bincount(inverse, minlength=cells).astype(float)
        points = sums / counts[:, None]
    if points.shape[0] > MAX_POINTS:
        stride = int(np.ceil(points.shape[0] / float(MAX_POINTS)))
        points = points[::stride]
    order = np.lexsort((points[:, 2], points[:, 1], points[:, 0]))
    return points[order]


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("context is not an object")
    operation = context.get("operation")
    if operation is not None and operation != OPERATION:
        raise InputUnavailable("context operation %r is not a segmented object pose read" % (operation,))
    points = _thin(_finite_points(_candidate_points(context.get("observation"))))

    target_name = context.get("target_entity")
    target_name = target_name if isinstance(target_name, str) else ""
    camera = context.get("input_camera")
    camera = camera if isinstance(camera, str) else None
    frame = context.get("input_frame")
    frame = frame if isinstance(frame, int) and not isinstance(frame, bool) else None
    return {
        "points_world": points.tolist(),
        "target_name": target_name,
        "camera": camera,
        "frame": frame,
    }
