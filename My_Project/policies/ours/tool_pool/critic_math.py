"""Small numerical primitives; no references, task thresholds or success rules.

All operands must share the declared frame/unit. Distances preserve input units;
angles use radians. Invalid shapes, zero directions and nonfinite values raise
ValueError (implementation/data error, never an implicit zero score).
"""
import math
import numpy as np

VERSION = "critic-math-v1"


def finite_array(value, shape=None):
    """Detached float64 array; optional exact shape, finite real values only."""
    raw = np.asarray(value)
    if raw.dtype.kind not in "biuf" or (shape is not None and raw.shape != tuple(shape)):
        raise ValueError("expected finite real array" + (" of shape " + str(shape) if shape else ""))
    array = np.array(raw, dtype=float, copy=True)
    if not np.isfinite(array).all():
        raise ValueError("nonfinite numerical value")
    return array


def distance3(a, b):
    """Euclidean distance between (3,) positions in the same frame/unit."""
    return float(np.linalg.norm(finite_array(a, (3,)) - finite_array(b, (3,))))


def rotate_vector_xyzw(quaternion, vector):
    """Active right-handed XYZW rotation; normalize q, return detached float64 (3,).

    Finite nonzero quaternions of any usable scale are accepted. A zero vector
    is valid; API-specific frames and quaternion ordering remain the caller's job.
    """
    q, v = finite_array(quaternion, (4,)), finite_array(vector, (3,))
    scale = np.max(np.abs(q))
    if scale == 0:
        raise ValueError("zero quaternion")
    q /= scale
    q /= np.linalg.norm(q)
    u, w = q[:3], q[3]
    with np.errstate(over="ignore", invalid="ignore"):
        t = 2 * np.cross(u, v)
        result = v + w * t + np.cross(u, t)
    if not np.isfinite(result).all():
        raise ValueError("nonfinite rotated vector")
    return result


def direction_error(a, b, *, unoriented=False):
    """Angle [0, pi] in radians between nonzero (3,) directions."""
    a, b = finite_array(a, (3,)), finite_array(b, (3,))
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if not na or not nb:
        raise ValueError("zero direction")
    cosine = float(np.dot(a / na, b / nb))
    return math.acos(min(1., max(-1., abs(cosine) if unoriented else cosine)))


def orientation_error_xyzw(a, b):
    """Shortest rotation angle [0, pi] in radians; normalized XYZW quaternions."""
    a, b = finite_array(a, (4,)), finite_array(b, (4,))
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if not na or not nb:
        raise ValueError("zero quaternion")
    return 2 * math.acos(min(1., abs(float(np.dot(a / na, b / nb)))))


def axial_transverse(point, origin, axis):
    """Signed axial and nonnegative transverse distances; common frame/unit."""
    delta = finite_array(point, (3,)) - finite_array(origin, (3,))
    axis = finite_array(axis, (3,))
    length = np.linalg.norm(axis)
    if not length:
        raise ValueError("zero axis")
    axis /= length
    axial = float(np.dot(delta, axis))
    return axial, float(np.linalg.norm(delta - axial * axis))


def boundary_distance(point, bounds):
    """Signed distance to (2,3) AABB surface: positive outside, negative inside."""
    p, bounds = finite_array(point, (3,)), finite_array(bounds, (2, 3))
    lo, hi = bounds
    if (lo > hi).any():
        raise ValueError("reversed bounds")
    outside = np.maximum(np.maximum(lo - p, p - hi), 0.)
    return float(np.linalg.norm(outside)) if outside.any() else -float(np.min(np.minimum(p - lo, hi - p)))


def score_result(score, ready=False, measurements=None):
    """Assemble a formal evaluate return; errors remain errors."""
    if type(score) not in (int, float) or (isinstance(score,float) and not math.isfinite(score)) or score < 0 or type(ready) is not bool:
        raise ValueError("invalid finite nonnegative score/READY")
    if measurements is not None and not isinstance(measurements, dict):
        raise ValueError("measurements must be an object")
    return dict(score=score, ready=ready, measurements=measurements or {})


def effect_result(status, measurements=None, reason=""):
    if status not in ("pass", "fail", "unknown") or not isinstance(reason, str):
        raise ValueError("invalid effect status/reason")
    if measurements is not None and not isinstance(measurements, dict):
        raise ValueError("measurements must be an object")
    return dict(status=status, measurements=measurements or {}, reason=reason)
