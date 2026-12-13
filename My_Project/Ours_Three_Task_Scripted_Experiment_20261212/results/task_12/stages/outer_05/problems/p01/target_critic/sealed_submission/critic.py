import numpy as np

MIN_POINTS = 12
MINOR_STD_RATIO = 0.08
DEFAULT_MIN_ARC_RAD = 0.60
THICKNESS_RATIO_MAX = 1.15
THICKNESS_TOL_M = 0.0005
DEFAULT_MIN_BAR_RADIUS_M = 0.0015
DEFAULT_MAX_BAR_RADIUS_M = 0.060
RESIDUAL_FLOOR_M = 0.0015
RESIDUAL_RATIO = 0.15

QUANTITIES = (
    "handle_center_m",
    "handle_center_sigma_m",
    "bar_axis_unit",
    "bar_radius_m",
    "bar_radius_sigma_m",
    "required_pad_gap_m",
    "cross_section_width_m",
    "cross_section_arc_rad",
)


def _case_inputs(case):
    if isinstance(case, dict):
        raw = case.get("inputs")
    else:
        raw = getattr(case, "inputs", None)
    return raw if isinstance(raw, dict) else {}


def _finite_float(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if np.isfinite(out) else None


def _cloud(value):
    empty = np.zeros((0, 3), dtype=float)
    if value is None:
        return empty
    try:
        arr = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return empty
    if arr.size == 0:
        return empty
    if arr.ndim == 1:
        if arr.size % 3 != 0:
            return empty
        arr = arr.reshape(-1, 3)
    if arr.ndim != 2 or arr.shape[1] != 3:
        return empty
    return arr[np.isfinite(arr).all(axis=1)]


def _reject(reason, count, echo, declared):
    out = {
        "decision": "reject",
        "reject_reason": reason,
        "point_count": int(count),
        "point_resolution_m": echo,
        "resolution_declared": bool(declared),
        "unavailable_reason": {key: reason for key in QUANTITIES},
    }
    for key in QUANTITIES:
        out[key] = None
    return out


def _convex_hull(plane):
    pts = np.unique(np.asarray(plane, dtype=float), axis=0)
    if pts.shape[0] <= 2:
        return pts
    order = np.lexsort((pts[:, 1], pts[:, 0]))
    ordered = pts[order]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for q in ordered:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 0.0:
            lower.pop()
        lower.append(q)
    upper = []
    for q in ordered[::-1]:
        while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 0.0:
            upper.pop()
        upper.append(q)
    hull = np.asarray(lower[:-1] + upper[:-1], dtype=float)
    if hull.shape[0] < 1:
        return ordered
    return hull


def _cross_section_width(plane):
    pts = np.asarray(plane, dtype=float)
    if pts.shape[0] <= 1:
        return 0.0
    hull = _convex_hull(pts)
    if hull.shape[0] == 1:
        return 0.0
    size = int(hull.shape[0])
    chunk = max(1, int(2000000 // size))
    best = 0.0
    for start in range(0, size, chunk):
        block = hull[start:start + chunk]
        diff = block[:, None, :] - hull[None, :, :]
        sq = (diff * diff).sum(axis=2)
        value = float(sq.max())
        if value > best:
            best = value
    return float(np.sqrt(best))


def classify_case(case, api):
    inputs = _case_inputs(case)
    count = int(_cloud(inputs.get("handle_points_m")).shape[0])
    return {
        "evaluation_status": "quality",
        "reason": (
            "public segmented handle cloud with %d finite rows from get_object_pose points; "
            "an empty or sparse cloud is an in-band observation, so the bar verdict is "
            "computed deterministically from the crowd and never refused" % count
        ),
    }


def expected_output(case, api):
    inputs = _case_inputs(case)
    points = _cloud(inputs.get("handle_points_m"))
    count = int(points.shape[0])

    resolution = _finite_float(inputs.get("point_resolution_m"))
    echo = float(resolution) if resolution is not None else None
    declared = echo is not None and echo > 0.0

    min_radius = _finite_float(inputs.get("min_bar_radius_m"))
    max_radius = _finite_float(inputs.get("max_bar_radius_m"))
    min_arc = _finite_float(inputs.get("min_arc_coverage_rad"))
    min_radius = DEFAULT_MIN_BAR_RADIUS_M if min_radius is None else min_radius
    max_radius = DEFAULT_MAX_BAR_RADIUS_M if max_radius is None else max_radius
    min_arc = DEFAULT_MIN_ARC_RAD if min_arc is None else min_arc

    if count == 0:
        return _reject("no_detection", count, echo, declared)
    if count < MIN_POINTS:
        return _reject("too_few_points", count, echo, declared)

    mean = points.mean(axis=0)
    centred = points - mean
    cov = (centred.T @ centred) / float(count - 1)
    try:
        values, vectors = np.linalg.eigh(cov)
    except np.linalg.LinAlgError:
        return _reject("cross_section_not_covered", count, echo, declared)
    lam0 = float(values[0])
    lam1 = float(values[1])
    e0 = np.asarray(vectors[:, 0], dtype=float)
    e1 = np.asarray(vectors[:, 1], dtype=float)
    e2 = np.asarray(vectors[:, 2], dtype=float)

    if not np.isfinite(lam1) or lam1 <= 0.0 or lam0 < (MINOR_STD_RATIO ** 2) * lam1:
        return _reject("cross_section_not_covered", count, echo, declared)

    u = centred @ e0
    w = centred @ e1
    design = np.column_stack((2.0 * u, 2.0 * w, np.ones_like(u)))
    rhs = u * u + w * w
    try:
        sol = np.linalg.lstsq(design, rhs, rcond=None)[0]
    except np.linalg.LinAlgError:
        return _reject("cross_section_not_covered", count, echo, declared)
    uc = float(sol[0])
    vc = float(sol[1])
    const = float(sol[2])
    radius_sq = const + uc * uc + vc * vc
    if not np.isfinite(radius_sq) or radius_sq <= 0.0:
        return _reject("cross_section_not_covered", count, echo, declared)
    radius = float(np.sqrt(radius_sq))
    if not np.isfinite(radius) or radius <= 0.0:
        return _reject("cross_section_not_covered", count, echo, declared)

    radial = np.hypot(u - uc, w - vc) - radius
    residual = float(np.sqrt(np.mean(radial * radial)))

    angles = np.sort(np.arctan2(w - vc, u - uc))
    gaps = np.diff(angles)
    largest = float(gaps.max()) if gaps.size else 0.0
    wrap = float(angles[0] + 2.0 * np.pi - angles[-1])
    if wrap > largest:
        largest = wrap
    arc = float(2.0 * np.pi - largest)
    if arc < min_arc:
        return _reject("cross_section_not_covered", count, echo, declared)

    width = _cross_section_width(np.column_stack((u, w)))
    if 2.0 * radius > THICKNESS_RATIO_MAX * width + THICKNESS_TOL_M:
        return _reject("thickness_inconsistent", count, echo, declared)
    if radius < min_radius or radius > max_radius:
        return _reject("not_bar_like", count, echo, declared)
    if residual > max(RESIDUAL_FLOOR_M, RESIDUAL_RATIO * radius):
        return _reject("not_bar_like", count, echo, declared)

    centre = mean + uc * e0 + vc * e1
    axis = np.array(e2, dtype=float)
    lead = int(np.argmax(np.abs(axis)))
    if axis[lead] < 0.0:
        axis = -axis
    norm = float(np.linalg.norm(axis))
    if norm > 0.0:
        axis = axis / norm

    out = {
        "decision": "measure",
        "reject_reason": None,
        "point_count": count,
        "point_resolution_m": echo,
        "resolution_declared": bool(declared),
        "handle_center_m": [float(centre[0]), float(centre[1]), float(centre[2])],
        "handle_center_sigma_m": None,
        "bar_axis_unit": [float(axis[0]), float(axis[1]), float(axis[2])],
        "bar_radius_m": float(radius),
        "bar_radius_sigma_m": None,
        "required_pad_gap_m": float(2.0 * radius),
        "cross_section_width_m": float(width),
        "cross_section_arc_rad": float(arc),
        "unavailable_reason": {key: None for key in QUANTITIES},
    }
    if declared:
        sigma = max(float(echo), residual / np.sqrt(float(count)))
        out["handle_center_sigma_m"] = float(sigma)
        out["bar_radius_sigma_m"] = float(sigma)
    else:
        out["unavailable_reason"]["handle_center_sigma_m"] = "resolution_not_declared"
        out["unavailable_reason"]["bar_radius_sigma_m"] = "resolution_not_declared"
    return out


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'required': ['decision', 'reject_reason', 'point_count', 'point_resolution_m', 'resolution_declared', 'handle_center_m', 'handle_center_sigma_m', 'bar_axis_unit', 'bar_radius_m', 'bar_radius_sigma_m', 'required_pad_gap_m', 'cross_section_width_m', 'cross_section_arc_rad', 'unavailable_reason'], 'properties': {'decision': {'type': 'string', 'enum': ['measure', 'reject']}, 'reject_reason': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'cross_section_not_covered', 'thickness_inconsistent', 'not_bar_like', None]}, 'point_count': {'type': 'integer', 'minimum': 0}, 'point_resolution_m': {'type': ['number', 'null']}, 'resolution_declared': {'type': 'boolean'}, 'handle_center_m': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'handle_center_sigma_m': {'type': ['number', 'null']}, 'bar_axis_unit': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'bar_radius_m': {'type': ['number', 'null']}, 'bar_radius_sigma_m': {'type': ['number', 'null']}, 'required_pad_gap_m': {'type': ['number', 'null']}, 'cross_section_width_m': {'type': ['number', 'null']}, 'cross_section_arc_rad': {'type': ['number', 'null']}, 'unavailable_reason': {'type': 'object', 'required': ['handle_center_m', 'handle_center_sigma_m', 'bar_axis_unit', 'bar_radius_m', 'bar_radius_sigma_m', 'required_pad_gap_m', 'cross_section_width_m', 'cross_section_arc_rad'], 'properties': {'handle_center_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'cross_section_not_covered', 'thickness_inconsistent', 'not_bar_like', 'resolution_not_declared', None]}, 'handle_center_sigma_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'cross_section_not_covered', 'thickness_inconsistent', 'not_bar_like', 'resolution_not_declared', None]}, 'bar_axis_unit': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'cross_section_not_covered', 'thickness_inconsistent', 'not_bar_like', 'resolution_not_declared', None]}, 'bar_radius_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'cross_section_not_covered', 'thickness_inconsistent', 'not_bar_like', 'resolution_not_declared', None]}, 'bar_radius_sigma_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'cross_section_not_covered', 'thickness_inconsistent', 'not_bar_like', 'resolution_not_declared', None]}, 'required_pad_gap_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'cross_section_not_covered', 'thickness_inconsistent', 'not_bar_like', 'resolution_not_declared', None]}, 'cross_section_width_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'cross_section_not_covered', 'thickness_inconsistent', 'not_bar_like', 'resolution_not_declared', None]}, 'cross_section_arc_rad': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'cross_section_not_covered', 'thickness_inconsistent', 'not_bar_like', 'resolution_not_declared', None]}}, 'additionalProperties': False}}, 'additionalProperties': False}, 'rejection': None}

def _host_measure(output, case, api):
    expected = expected_output(case, api)
    _host_validate_output(expected, _HOST_OUTPUT_SCHEMA)
    return _host_compare(output, expected, api.parameters['host_comparison'])

def evaluate(output, case, api):
    return _host_measure(output, case, api)

def check_effect(event, api):
    if not event.checkpoint.reached:
        return {'status':'unknown','measurements':{},'reason':'output checkpoint unavailable'}
    if len(event.subjects) != 1:
        raise ValueError('expected-output recipe requires one subject')
    subject = event.subjects[0]
    case = _HostCase(inputs=subject.inputs, context=event.public_context)
    measured = _host_measure(subject.output, case, api)
    return {'status':'pass' if measured['score'] >= api.parameters['host_comparison']['effect_min_quality'] else 'fail',
            'measurements':measured['measurements'],'reason':'all independent expected output fields'}
