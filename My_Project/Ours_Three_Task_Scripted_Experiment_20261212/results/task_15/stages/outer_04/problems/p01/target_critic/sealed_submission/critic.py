import math

MU = 0.60
RIM_INSET_M = 0.005
SIGMA_FLOOR_M = 0.010
TOP_BOTTOM_AXIS = 0.85
SPARSE_POINTS = 3
SIGMA_POINTS = 2


def _inputs(case):
    if isinstance(case, dict):
        inputs = case.get('inputs')
    else:
        inputs = getattr(case, 'inputs', None)
    return inputs if isinstance(inputs, dict) else {}


def _numbers(value, count):
    if value is None:
        return None
    try:
        seq = list(value)
    except TypeError:
        return None
    if len(seq) != count:
        return None
    out = []
    for item in seq:
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _finite_points(value):
    if value is None:
        return []
    try:
        rows = list(value)
    except TypeError:
        return []
    points = []
    for row in rows:
        point = _numbers(row, 3)
        if point is not None:
            points.append(point)
    return points


def _contact_side(quaternion):
    if quaternion is None:
        return 'unresolved'
    x, y, z, w = quaternion
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if not math.isfinite(norm) or norm <= 0.0:
        return 'unresolved'
    x = x / norm
    y = y / norm
    z = z / norm
    w = w / norm
    bx = 2.0 * (x * y - w * z)
    by = 1.0 - 2.0 * (x * x + z * z)
    bz = 2.0 * (y * z + w * x)
    if abs(bz) > TOP_BOTTOM_AXIS:
        return 'top_and_bottom'
    if abs(bx) >= abs(by):
        return 'plus_minus_x'
    return 'plus_minus_y'


def _spread(points, axis):
    count = len(points)
    values = [p[axis] for p in points]
    mean = sum(values) / count
    variance = sum((v - mean) * (v - mean) for v in values) / (count - 1)
    return math.sqrt(variance) / math.sqrt(count)


def _record(candidate, points):
    try:
        index = int(candidate.get('index'))
    except (TypeError, ValueError):
        index = -1
    position = _numbers(candidate.get('grasp_position'), 3)
    side = _contact_side(_numbers(candidate.get('grasp_quaternion_xyzw'), 4))
    count = len(points)
    if count == 0:
        reason_margin = 'object_cloud_missing'
        reason_sigma = 'object_cloud_missing'
    else:
        if count < SPARSE_POINTS:
            reason_margin = 'object_cloud_too_sparse'
        elif position is None:
            reason_margin = 'grasp_position_unavailable'
        else:
            reason_margin = None
        if count < SIGMA_POINTS:
            reason_sigma = 'object_cloud_too_sparse_for_uncertainty'
        else:
            reason_sigma = None

    margin = None
    drop = None
    offset = None
    if reason_margin is None:
        centroid = [sum(p[i] for p in points) / count for i in range(3)]
        top = max(p[2] for p in points)
        drop = position[2] - centroid[2]
        offset = math.hypot(position[0] - centroid[0], position[1] - centroid[1])
        cone = MU * drop - offset
        capture = top - position[2] - RIM_INSET_M
        margin = min(cone, capture)

    sigma = None
    if reason_sigma is None:
        sx = _spread(points, 0)
        sy = _spread(points, 1)
        sz = _spread(points, 2)
        total = (MU * sz) ** 2 + sz ** 2 + sx ** 2 + sy ** 2 + SIGMA_FLOOR_M ** 2
        sigma = math.sqrt(total)

    return {
        'index': index,
        'predicted_retention_margin_m': margin,
        'retention_sigma_m': sigma,
        'calibration_n': 0,
        'contact_side': side,
        'mass_center_drop_m': drop,
        'mass_center_horizontal_offset_m': offset,
        'unavailable_reason': {
            'predicted_retention_margin_m': reason_margin,
            'retention_sigma_m': reason_sigma,
            'mass_center_drop_m': reason_margin,
            'mass_center_horizontal_offset_m': reason_margin,
        },
    }


def classify_case(case, api):
    inputs = _inputs(case)
    candidates = inputs.get('candidates')
    if not isinstance(candidates, list) or not candidates:
        return {'evaluation_status': 'unscorable', 'reason': 'no public grasp candidate is supplied, so there is no aim to score'}
    for candidate in candidates:
        if not isinstance(candidate, dict) or 'index' not in candidate:
            return {'evaluation_status': 'unscorable', 'reason': 'a candidate does not carry its input index, so ordering cannot be scored'}
    return {'evaluation_status': 'quality', 'reason': 'public candidate TCP poses plus the declared object cloud; the margin, sigma, mass-centre components and contact-side assumption are recomputed independently, and an absent or sparse cloud yields the published per-quantity unavailable reason'}


def expected_output(case, api):
    inputs = _inputs(case)
    points = _finite_points(inputs.get('object_points'))
    try:
        lift = float(inputs.get('commanded_lift_m'))
    except (TypeError, ValueError):
        lift = 0.0
    records = []
    for candidate in inputs.get('candidates') or []:
        if isinstance(candidate, dict):
            records.append(_record(candidate, points))
    return {'commanded_lift_m': lift, 'object_points_used': len(points), 'candidates': records}


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'required': ['commanded_lift_m', 'object_points_used', 'candidates'], 'properties': {'commanded_lift_m': {'type': 'number'}, 'object_points_used': {'type': 'integer', 'minimum': 0}, 'candidates': {'type': 'array', 'items': {'type': 'object', 'required': ['index', 'predicted_retention_margin_m', 'retention_sigma_m', 'calibration_n', 'contact_side', 'mass_center_drop_m', 'mass_center_horizontal_offset_m', 'unavailable_reason'], 'properties': {'index': {'type': 'integer'}, 'predicted_retention_margin_m': {'type': ['number', 'null']}, 'retention_sigma_m': {'type': ['number', 'null'], 'minimum': 0}, 'calibration_n': {'type': 'integer', 'minimum': 0}, 'contact_side': {'enum': ['top_and_bottom', 'plus_minus_x', 'plus_minus_y', 'unresolved']}, 'mass_center_drop_m': {'type': ['number', 'null']}, 'mass_center_horizontal_offset_m': {'type': ['number', 'null']}, 'unavailable_reason': {'type': 'object', 'required': ['predicted_retention_margin_m', 'retention_sigma_m', 'mass_center_drop_m', 'mass_center_horizontal_offset_m'], 'properties': {'predicted_retention_margin_m': {'enum': [None, 'object_cloud_missing', 'object_cloud_too_sparse', 'grasp_position_unavailable']}, 'retention_sigma_m': {'enum': [None, 'object_cloud_missing', 'object_cloud_too_sparse_for_uncertainty']}, 'mass_center_drop_m': {'enum': [None, 'object_cloud_missing', 'object_cloud_too_sparse', 'grasp_position_unavailable']}, 'mass_center_horizontal_offset_m': {'enum': [None, 'object_cloud_missing', 'object_cloud_too_sparse', 'grasp_position_unavailable']}}, 'additionalProperties': False}}, 'additionalProperties': False}}}, 'additionalProperties': False}, 'rejection': None}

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
