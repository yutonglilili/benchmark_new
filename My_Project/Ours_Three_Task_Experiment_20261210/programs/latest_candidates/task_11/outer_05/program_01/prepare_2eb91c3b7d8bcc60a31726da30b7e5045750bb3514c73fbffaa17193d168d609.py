"""Extraction of one decoded public get_object_pose capture into the declared
sparse-front seat decision input.

The preparer only translates public fields that the robot already returns. It
never proposes a seat, never implements the candidate ranking and never invents
geometry: an unusable or out-of-applicability capture is reported through
InputUnavailable.

Declared applicability (stated in target.json and the problem text): a measured
sparse front of 5 to 400 finite points, spanning at most 0.30 m on every world
axis, that contains at least one location holding four other measured points
within 0.02 m.  The 0.02 m support radius and the four-point minimum are the
published necessary condition of the capability, so a capture that cannot
supply one admissible seat has no legal output and is excluded here instead of
being scored as a failure the capability could never avoid.
"""
import numpy as np

try:  # published helper module on the authoring path
    from ours_public_api import InputUnavailable
except ImportError:  # pragma: no cover - fallback keeps the same semantics
    class InputUnavailable(ValueError):
        pass

MIN_POINTS = 5
MAX_POINTS = 400
MAX_SPREAD_M = 0.30
SUPPORT_RADIUS_M = 0.02
MIN_SUPPORT = 4


def _array(value, shape=None):
    raw = np.asarray(value)
    if raw.dtype.kind not in "biuf":
        raise InputUnavailable("public field is not a real numeric array")
    array = np.array(raw, dtype=float, copy=True)
    if shape is not None and array.shape != tuple(shape):
        raise InputUnavailable("public field has unexpected shape " + str(array.shape))
    if not np.isfinite(array).all():
        raise InputUnavailable("public field contains non-finite values")
    return array


def _observation(context):
    if not isinstance(context, dict):
        raise InputUnavailable("anchor context is not an object")
    observation = context.get("observation")
    if isinstance(observation, dict):
        observation = list(observation.values())
    if not isinstance(observation, (list, tuple)) or len(observation) < 4:
        raise InputUnavailable("get_object_pose observation tuple is missing")
    points = None
    for item in observation:
        try:
            candidate = np.asarray(item)
        except (TypeError, ValueError):
            continue
        if candidate.dtype.kind in "biuf" and candidate.ndim == 2 and candidate.shape[1] == 3:
            points = candidate
            break
    if points is None:
        raise InputUnavailable("no (N,3) segmented point cloud in the anchor context")
    return observation, points


def _max_support(points):
    delta = points[:, None, :] - points[None, :, :]
    distance = np.sqrt((delta * delta).sum(axis=2))
    neighbours = (distance > 1e-9) & (distance <= SUPPORT_RADIUS_M)
    return int(neighbours.sum(axis=1).max())


def prepare_inputs(context):
    observation, points = _observation(context)
    center = _array(observation[0], (3,))
    quaternion_wxyz = _array(observation[1], (4,))
    points = _array(points, None)
    if points.shape[0] < MIN_POINTS:
        raise InputUnavailable("segmented surface has fewer than %d measured points" % MIN_POINTS)
    if points.shape[0] > MAX_POINTS:
        raise InputUnavailable("segmented surface is not a sparse front (more than %d points)" % MAX_POINTS)
    if float(np.linalg.norm(quaternion_wxyz)) == 0.0:
        raise InputUnavailable("public OBB quaternion is zero")
    spread = points.max(axis=0) - points.min(axis=0)
    if float(spread.max()) > MAX_SPREAD_M:
        raise InputUnavailable("segmented surface spans more than %.2f m on a world axis" % MAX_SPREAD_M)
    if _max_support(points) < MIN_SUPPORT:
        raise InputUnavailable("no measured location holds %d neighbours within %.3f m"
                               % (MIN_SUPPORT, SUPPORT_RADIUS_M))
    return {
        "points_world": points,
        "obb_center_world": center,
        "obb_quaternion_wxyz": quaternion_wxyz,
    }
