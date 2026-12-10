"""Extract one recorded Lift2 get_object_pose point cloud into the declared input.

Only the recorded segmented world point cloud and its descriptive label are
used. The residual band is a declared fixed distance, not a fitted or invented
value.
"""
import numpy as np

try:  # published public signal that one observation lacks required inputs
    from ours_public_api import InputUnavailable
except ImportError:  # keep the same ValueError base if the module is absent
    class InputUnavailable(ValueError):
        pass

BAND_M = 0.01
MIN_POINTS = 8


def _observation(context):
    if not isinstance(context, dict):
        raise InputUnavailable("decoded public context must be an object")
    if context.get("operation") not in (None, "get_object_pose"):
        raise InputUnavailable("context operation is not get_object_pose")
    observation = context.get("observation")
    if not isinstance(observation, (list, tuple)) or len(observation) < 4:
        raise InputUnavailable("get_object_pose context has no decoded observation tuple")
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
    try:
        points = np.asarray(observation[3], dtype=np.float64)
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
    covariance = centred.T @ centred / float(points.shape[0])
    eigenvalues = np.sort(np.linalg.eigvalsh(covariance))
    if not np.isfinite(eigenvalues).all() or eigenvalues[2] <= 0.0:
        raise InputUnavailable("recorded segmented cloud has a degenerate scatter matrix")
    if float(eigenvalues[1]) <= 0.0:
        raise InputUnavailable("recorded segmented cloud is collinear, so no least-squares plane normal exists")
    return {
        "target_label": _label(context),
        "points_world_m": [[float(entry) for entry in row] for row in points],
        "band_m": BAND_M,
    }
