"""Prepare ONE saved public door localization for the door-face-frame tool.

The tool goal (see target.json) is a recovery primitive: turn ONE saved
``get_object_pose`` capture of the bedside table's door into a door-aligned
world frame (centre, unit panel normal, in-plane hinge and width axes, spans,
thickness, planarity) plus an explicit usable verdict, so a policy that just
failed a pull can re-plan against the surface it actually sees.

This preparer reads ONLY the saved public context.  It never invents points and
never forwards the localization's own reported pose/quaternion/extent: the
frame has to come from the captured surface.  A context that is not a door-panel
localization, or whose observation carries no usable world cloud or no recorded
camera/frame, is rejected with ``InputUnavailable`` so it cannot become a case.
"""
import numpy as np

from ours_public_api import InputUnavailable

# A recovery re-plan needs a real patch, not a few specks.  The program's own
# door gate asks for >=25 points; keep a slightly lower floor here so that
# thin-but-meaningful captures still become cases the tool may refuse.
MIN_POINTS = 20
MAX_POINTS = 4000

# Only door-panel segments are comparable to the door entity reference; a
# handle/knob prompt names a different part even when it mentions the door.
REJECT_WORDS = ("handle", "knob", "hilt", "grip")


def _restore(value):
    """Decode __ours_type__ payloads if the host passed an encoded context."""
    if isinstance(value, dict):
        if "__ours_type__" in value:
            try:
                from public_codec import restore_public
            except Exception:            # noqa: BLE001 - keep the raw value
                return value
            return restore_public(value)
        return {key: _restore(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_restore(item) for item in value]
    return value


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
    if not np.isfinite(array).all():
        array = array[np.isfinite(array).all(axis=1)]
    if array.shape[0] < MIN_POINTS:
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


def _condense(points, max_points=MAX_POINTS):
    """Deterministic voxel mean, so a big capture stays a bounded case payload.

    The visible-surface centre and the panel frame are unchanged by a
    few-millimetre voxel mean; nothing outside the captured cloud is added.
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
    context = _restore(context)
    if not isinstance(context, dict):
        raise InputUnavailable("context is not an object")

    operation = context.get("operation")
    if operation != "get_object_pose":
        raise InputUnavailable(
            "only a saved get_object_pose capture carries a segmented door cloud: "
            + str(operation))

    label = _label(context)
    if label is None:
        raise InputUnavailable("capture has no target label")
    lowered = label.lower()
    if "door" not in lowered:
        raise InputUnavailable("captured segment is not a door: " + label)
    if any(word in lowered for word in REJECT_WORDS):
        raise InputUnavailable("captured segment is not the door panel: " + label)

    observation = _restore(context.get("observation"))
    points = _cloud(observation)
    if points is None:
        raise InputUnavailable("captured door segment holds no usable world point cloud")

    camera = context.get("input_camera")
    frame = context.get("input_frame")
    if not isinstance(camera, str) or not camera:
        raise InputUnavailable("capture has no recorded input camera")
    if type(frame) is not int:
        raise InputUnavailable("capture has no recorded integer camera frame")

    capture_id = context.get("capture_id")
    return {
        "points_world": _condense(points),
        "point_count": int(points.shape[0]),
        "target_label": label,
        "camera": camera,
        "camera_frame": int(frame),
        "capture_id": capture_id if isinstance(capture_id, str) else None,
        "source_operation": operation,
    }
