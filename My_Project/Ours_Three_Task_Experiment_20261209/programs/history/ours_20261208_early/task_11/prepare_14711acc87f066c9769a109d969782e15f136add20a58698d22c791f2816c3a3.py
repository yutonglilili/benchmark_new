"""Extract one recorded Lift2 get_object_pose drawer observation into the declared input.

Only the recorded segmented world cloud, the descriptive label of the same
recorded call and the declared residual band are used. No plane, normal,
offset, inlier set or tilt is precomputed here; that is the capability under
evaluation. Observations whose cloud is absent, non-numeric, non-finite,
shorter than the declared minimum, degenerate or collinear are unavailable
inputs, not candidate rejections.
"""
import numpy as np

try:  # published public signal that one observation lacks required inputs
    from ours_public_api import InputUnavailable
except ImportError:  # keep the same ValueError base if the module is absent
    class InputUnavailable(ValueError):
        pass

MIN_POINTS = 8
MIN_SPREAD = 1e-9
BAND_M = 0.01


def _array(value, label):
    """Decode one recorded numeric array, including the public transport wrappers."""
    if isinstance(value, dict):
        if value.get("__ours_array__") is True:
            shape = value.get("shape") or None
            items = value.get("items")
            array = np.asarray(items, dtype=np.float64)
            if shape is not None and array.size == int(np.prod(shape)):
                array = array.reshape(tuple(int(entry) for entry in shape))
            return array
        raise ValueError("recorded " + label + " is not a numeric array")
    return np.asarray(value, dtype=np.float64)


def _observation(context):
    if not isinstance(context, dict):
        raise ValueError("decoded public context must be an object")
    if context.get("operation") not in (None, "get_object_pose"):
        raise ValueError("context operation is not get_object_pose")
    observation = context.get("observation")
    if not isinstance(observation, (list, tuple)) or len(observation) < 4:
        raise ValueError("get_object_pose context has no decoded observation tuple")
    return observation


def _label(context):
    target = context.get("target_entity")
    if isinstance(target, str) and target.strip():
        return target.strip()
    args = context.get("args")
    if isinstance(args, (list, tuple)) and args and isinstance(args[0], str) and args[0].strip():
        return args[0].strip()
    raise InputUnavailable("recorded context carries no descriptive target label")


def prepare_inputs(context):
    observation = _observation(context)
    label = _label(context)
    try:
        points = _array(observation[3], "segmented cloud")
    except (TypeError, ValueError):
        raise InputUnavailable("recorded segmented cloud is not a numeric (N, 3) array")
    if points.ndim != 2 or points.shape[1] != 3:
        # A low-score detection returns five None values, so no cloud exists.
        raise InputUnavailable("recorded segmented cloud is not (N, 3)")
    if not np.isfinite(points).all():
        raise InputUnavailable("recorded segmented cloud contains a non-finite coordinate")
    if points.shape[0] < MIN_POINTS:
        raise InputUnavailable("recorded segmented cloud has fewer than the declared minimum of points")
    centred = points - points.mean(axis=0)
    scatter = centred.T @ centred / float(points.shape[0])
    eigenvalues = np.sort(np.linalg.eigvalsh(scatter))
    if not np.isfinite(eigenvalues).all() or eigenvalues[2] <= MIN_SPREAD:
        raise InputUnavailable("recorded segmented cloud has a degenerate scatter matrix")
    if float(eigenvalues[1]) <= MIN_SPREAD:
        raise InputUnavailable("recorded segmented cloud is collinear, so no least-squares plane normal exists")
    return {
        "target_label": label,
        "points_world_m": [[float(entry) for entry in row] for row in points],
        "point_count": int(points.shape[0]),
        "band_m": BAND_M,
    }
