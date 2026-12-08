"""Extract one recorded Lift2 get_object_pose drawer observation into the declared input.

Only the recorded segmented world cloud, the object position that the same
recorded call reported and the declared pinch-width band are used. No plane,
normal, pad, axis or grasp target is precomputed here; that is the capability
under evaluation. Observations whose cloud is absent, non-numeric, non-finite,
shorter than the declared minimum or geometrically degenerate are unavailable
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
MIN_PINCH_WIDTH_M = 0.005
MAX_PINCH_WIDTH_M = 0.09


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


def prepare_inputs(context):
    observation = _observation(context)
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

    try:
        reported = _array(observation[0], "reported object position")
    except (TypeError, ValueError):
        reported = None
    if reported is not None and reported.shape == (3,) and np.isfinite(reported).all():
        centre = [float(entry) for entry in reported]
    else:
        centre = [float(entry) for entry in points.mean(axis=0)]

    return {
        "points_world_m": [[float(entry) for entry in row] for row in points],
        "point_count": int(points.shape[0]),
        "observed_object_center_world_m": centre,
        "min_pinch_width_m": MIN_PINCH_WIDTH_M,
        "max_pinch_width_m": MAX_PINCH_WIDTH_M,
    }
