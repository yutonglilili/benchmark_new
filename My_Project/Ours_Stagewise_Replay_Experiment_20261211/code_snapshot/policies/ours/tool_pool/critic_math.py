"""Small numerical primitives; no references, task thresholds or success rules.

All operands must share the declared frame/unit. Distances preserve input units;
angles use radians. Invalid shapes, zero directions and nonfinite values raise
ValueError (implementation/data error, never an implicit zero score).
"""
import math
import numpy as np

VERSION = "critic-math-v2-score-only"


def finite_array(value, shape=None):
    """Detached float64 array; optional exact shape, finite real values only."""
    raw = np.asarray(value)
    if raw.dtype.kind not in "biuf" or (shape is not None and raw.shape != tuple(shape)):
        raise ValueError("expected finite real array" + (" of shape " + str(shape) if shape else ""))
    array = np.array(raw, dtype=float, copy=True)
    if not np.isfinite(array).all():
        raise ValueError("nonfinite numerical value")
    return array


def _unit(value, shape):
    array = finite_array(value, shape)
    scale = float(np.max(np.abs(array)))
    if scale == 0:
        raise ValueError("zero direction/quaternion")
    scaled = array / scale
    return scaled / math.hypot(*scaled)


def _difference(a, b):
    with np.errstate(over="ignore", invalid="ignore"):
        result = a - b
    if not np.isfinite(result).all():
        raise ValueError("unrepresentable difference")
    return result


def _norm(value):
    result = math.hypot(*value)
    if not math.isfinite(result):
        raise ValueError("unrepresentable distance")
    return result


def distance3(a, b):
    """Euclidean distance between (3,) positions in the same frame/unit."""
    return _norm(_difference(finite_array(a, (3,)), finite_array(b, (3,))))


def rotate_vector_xyzw(quaternion, vector):
    """Active right-handed XYZW rotation; normalize q, return detached float64 (3,).

    Finite nonzero quaternions of any usable scale are accepted. A zero vector
    is valid; API-specific frames and quaternion ordering remain the caller's job.
    """
    q, v = _unit(quaternion, (4,)), finite_array(vector, (3,))
    u, w = q[:3], q[3]
    with np.errstate(over="ignore", invalid="ignore"):
        t = 2 * np.cross(u, v)
        result = v + w * t + np.cross(u, t)
    if not np.isfinite(result).all():
        raise ValueError("nonfinite rotated vector")
    return result


def direction_error(a, b, *, unoriented=False):
    """Angle [0, pi] in radians between nonzero (3,) directions."""
    a, b = _unit(a, (3,)), _unit(b, (3,))
    cosine = float(np.dot(a, b))
    return math.atan2(_norm(np.cross(a, b)), abs(cosine) if unoriented else cosine)


def orientation_error_xyzw(a, b):
    """Shortest rotation angle [0, pi] in radians; normalized XYZW quaternions."""
    a, b = _unit(a, (4,)), _unit(b, (4,))
    if np.dot(a, b) < 0:
        b = -b
    return 4 * math.atan2(_norm(a - b), _norm(a + b))


def axial_transverse(point, origin, axis):
    """Signed axial and nonnegative transverse distances; common frame/unit."""
    delta = _difference(finite_array(point, (3,)), finite_array(origin, (3,)))
    axis = _unit(axis, (3,))
    scale = float(np.max(np.abs(delta)))
    axial = float(np.dot(delta / scale, axis)) * scale if scale else 0.0
    if not math.isfinite(axial):
        raise ValueError("unrepresentable axial distance")
    return axial, _norm(_difference(delta, axial * axis))


def boundary_distance(point, bounds):
    """Signed distance to (2,3) AABB surface: positive outside, negative inside."""
    p, bounds = finite_array(point, (3,)), finite_array(bounds, (2, 3))
    lo, hi = bounds
    if (lo > hi).any():
        raise ValueError("reversed bounds")
    # Discard irrelevant far-side overflow before checking the geometric result.
    with np.errstate(over="ignore", invalid="ignore"):
        lower, upper = lo - p, p - hi
    outside = np.maximum(np.maximum(lower, upper), 0.)
    if outside.any():
        return _norm(outside)
    result = -float(np.min(np.minimum(-lower, -upper)))
    if not math.isfinite(result):
        raise ValueError("unrepresentable distance")
    return result


def score_result(score, measurements=None):
    """Score-only evaluation; legacy READY/helper arguments are not supported."""
    if type(score) not in (int, float) or not math.isfinite(score) or score < 0:
        raise ValueError("invalid finite nonnegative score")
    if measurements is not None and not isinstance(measurements, dict):
        raise ValueError("score-only protocol: measurements must be an object; legacy ready is unsupported")
    return dict(score=score, measurements=measurements or {})


def effect_result(status, measurements=None, reason=""):
    if status not in ("pass", "fail", "unknown") or not isinstance(reason, str):
        raise ValueError("invalid effect status/reason")
    if measurements is not None and not isinstance(measurements, dict):
        raise ValueError("measurements must be an object")
    return dict(status=status, measurements=measurements or {}, reason=reason)
