"""Small numerical primitives; no references, task thresholds or success rules.

All operands must share the declared frame/unit. Distances preserve input units;
angles use radians. Invalid shapes, zero directions and nonfinite values raise
ValueError (implementation/data error, never an implicit zero score).
"""
import math
import numpy as np

VERSION = "critic-math-v3-comparison"


def ratio_uncertainty(numerator, denominator, numerator_sigma, denominator_sigma):
    """Independent first-order quotient standard uncertainty, valid at numerator=0.

    Denominator must be nonzero; sigmas finite and nonnegative. This does not
    infer independence, units, measurement availability or task tolerances.
    """
    a, b, sa, sb = finite_array([numerator, denominator, numerator_sigma, denominator_sigma], (4,))
    if b == 0 or sa < 0 or sb < 0:
        raise ValueError('nonzero denominator and nonnegative sigmas required')
    result = math.hypot(sa / b, (a / b) * (sb / b))
    if not math.isfinite(result):
        raise ValueError('unrepresentable ratio uncertainty')
    return result


def chord_radius(chord, angle_rad, chord_sigma, angle_sigma_rad):
    """Radius and independent first-order sigma from a rigid circular chord.

    Assumes a tracked material point, common plane and 0 < abs(angle) <= pi.
    Visible OBB centres or unconstrained hand travel need not satisfy that model.
    Lengths share units; angle and its sigma use radians. Returns (radius, sigma).
    The caller owns identifiability, minimum-angle resolution and independence.
    """
    c, theta, sc, st = finite_array([chord, angle_rad, chord_sigma, angle_sigma_rad], (4,))
    theta = abs(float(theta))
    if c < 0 or sc < 0 or st < 0 or not 0 < theta <= math.pi:
        raise ValueError('nonnegative chord/sigmas and 0 < abs(angle_rad) <= pi required')
    sine, cosine = math.sin(theta/2), math.cos(theta/2)
    radius = float(c)/(2*sine)
    sigma = math.hypot(float(sc)/(2*sine), radius*cosine/(2*sine)*float(st))
    if not math.isfinite(radius) or not math.isfinite(sigma):
        raise ValueError('unrepresentable circular chord estimate')
    return radius, sigma


def comparison_contract(value):
    """Explicit tolerances only; no scientific defaults or inferred thresholds."""
    if not isinstance(value, dict) or set(value) != {'default_tolerance', 'tolerances', 'effect_min_quality'}:
        raise ValueError('comparison requires default_tolerance, tolerances, effect_min_quality')
    overrides = value['tolerances']
    if not isinstance(overrides, dict):
        raise ValueError('tolerances must map exact JSON Pointers to atol/rtol')
    for path, tolerance in [('', value['default_tolerance']), *overrides.items()]:
        if not isinstance(path, str) or (path and not path.startswith('/')):
            raise ValueError('tolerance paths must be exact JSON Pointers')
        if not isinstance(tolerance, dict) or set(tolerance) != {'atol', 'rtol'}:
            raise ValueError('every tolerance requires explicit atol and rtol')
        if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in tolerance.values()):
            raise ValueError('tolerances must be finite nonnegative numbers')
    threshold = value['effect_min_quality']
    if type(threshold) not in (int, float) or not math.isfinite(threshold) or not 0 < threshold <= 1:
        raise ValueError('effect_min_quality must be in (0,1]')
    return value


def compare_expected(actual, expected, comparison):
    """Compare complete deterministic outputs: score 1 iff all leaves agree.

    Dict key sets and array lengths must match; null, booleans and text are
    exact. Numeric tolerance is atol+rtol*abs(expected), selected by exact JSON
    Pointer. All necessary quantities must pass; none compensate for others.
    Expected values must be finite JSON-like values. Schema validation belongs
    to the caller. No candidate output is used to construct an expectation.
    """
    comparison_contract(comparison)
    failures, errors = [], {}
    def visit(a, e, path):
        if isinstance(e, np.ndarray):
            e = e.tolist()
        if isinstance(a, np.ndarray):
            a = a.tolist()
        if isinstance(e, dict):
            if not isinstance(a, dict) or set(a) != set(e):
                failures.append(path + ':keys')
            for key, val in e.items():
                if not isinstance(key, str):
                    raise ValueError('expected object keys must be strings')
                child = path + '/' + key.replace('~', '~0').replace('/', '~1')
                if isinstance(a, dict) and key in a:
                    visit(a[key], val, child)
                else:
                    # Validate expectations even when actual output is absent.
                    visit(val, val, child)
            return
        if isinstance(e, (list, tuple)):
            if not isinstance(a, (list, tuple)) or len(a) != len(e):
                failures.append(path + ':length')
            for index, val in enumerate(e):
                visit(a[index] if isinstance(a, (list, tuple)) and index < len(a) else val,
                      val, path + '/' + str(index))
            return
        if isinstance(e, (int, float, np.integer, np.floating)) and not isinstance(e, (bool, np.bool_)):
            if not math.isfinite(e):
                raise ValueError('nonfinite independent expectation at ' + path)
            valid = isinstance(a, (int, float, np.integer, np.floating)) and not isinstance(a, (bool, np.bool_)) and math.isfinite(a)
            tol = comparison['tolerances'].get(path, comparison['default_tolerance'])
            error = abs(float(a) - float(e)) if valid else None
            limit = tol['atol'] + tol['rtol'] * abs(float(e))
            if not math.isfinite(limit):
                raise ValueError('unrepresentable comparison tolerance')
            errors[path] = error if error is not None and math.isfinite(error) else None
            if error is None or error > limit:
                failures.append(path + ':number')
            return
        if e is not None and type(e) not in (str, bool):
            raise ValueError('unsupported independent expectation at ' + path)
        if type(a) is not type(e) or a != e:
            failures.append(path + ':exact')
    visit(actual, expected, '')
    quality = 0.0 if failures else 1.0
    return score_result(quality, dict(agreement=quality, mismatches=failures, absolute_errors=errors))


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
