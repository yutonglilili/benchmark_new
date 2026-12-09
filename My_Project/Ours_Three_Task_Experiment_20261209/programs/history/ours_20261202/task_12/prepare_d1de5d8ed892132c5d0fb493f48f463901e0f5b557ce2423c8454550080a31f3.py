"""Prepare one segmented door-surface sample from a saved public capture.

Goal supported by this preparer: turn one saved ``get_object_pose`` capture of
the brown bedside-table *door panel* into a world-frame surface sample from
which a tool must measure the door's observed pull-surface frame (pinch point,
front-face normal, horizontal lateral axis, span, height).

Forwarded: only the observed world points of the segment plus naming metadata.
The service-reported position, OBB extent and OBB object are *not* forwarded, so
the frame has to be measured from the geometry itself.

A context that is not a usable segmented door observation (a different
operation, a prompt that asked for the handle or knob, a low-score detection
that returned five nulls, too few finite points, a sliver or a whole-room blob)
raises ``InputUnavailable`` for that context.
"""
from ours_public_api import InputUnavailable

OPERATION = "get_object_pose"
MIN_POINTS = 24
MAX_POINTS = 3000
VOXEL_M = 0.005
MIN_LARGEST_EXTENT_M = 0.08
MAX_LARGEST_EXTENT_M = 1.40
REJECT_WORDS = ("handle", "knob", "pull bar", "grip")


def _prompt(context):
    """The segmentation prompt of this capture, when the args carry it."""
    args = context.get("args")
    if isinstance(args, (list, tuple)) and args:
        first = args[0]
        if isinstance(first, str):
            return first
    return ""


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
    points = points[order]
    if points.shape[0] < MIN_POINTS:
        raise InputUnavailable("fewer than %d distinct surface points after thinning" % MIN_POINTS)
    return points


def prepare_inputs(context):
    import numpy as np

    if not isinstance(context, dict):
        raise InputUnavailable("context is not an object")
    operation = context.get("operation")
    if operation is not None and operation != OPERATION:
        raise InputUnavailable("context operation %r is not a segmented object pose read" % (operation,))
    prompt = _prompt(context)
    lowered = prompt.strip().lower()
    if "door" not in lowered:
        raise InputUnavailable("capture prompt %r did not ask for the door panel" % (prompt,))
    for word in REJECT_WORDS:
        if word in lowered:
            raise InputUnavailable("capture prompt %r asked for the %r part, not the door panel"
                                   % (prompt, word))
    points = _thin(_finite_points(_candidate_points(context.get("observation"))))
    largest = float(np.max(np.ptp(points, axis=0)))
    if not (MIN_LARGEST_EXTENT_M <= largest <= MAX_LARGEST_EXTENT_M):
        raise InputUnavailable("observed point set is not a door-sized patch (largest extent %.3f m)"
                               % (largest,))

    camera = context.get("input_camera")
    camera = camera if isinstance(camera, str) else None
    frame = context.get("input_frame")
    frame = frame if isinstance(frame, int) and not isinstance(frame, bool) else None
    return {
        "points_world": [[float(v) for v in row] for row in points],
        "target_name": prompt,
        "camera": camera,
        "frame": frame,
    }
