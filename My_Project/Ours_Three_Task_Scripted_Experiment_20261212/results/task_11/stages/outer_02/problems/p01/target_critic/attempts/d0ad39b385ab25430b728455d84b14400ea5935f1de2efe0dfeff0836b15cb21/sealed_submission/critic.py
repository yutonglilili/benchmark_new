import math

GRID = (-0.30, -0.20, -0.10, 0.0, 0.10, 0.20, 0.30)
YAWS = (-0.30, -0.15, 0.0, 0.15, 0.30)
REACH_MIN = 0.25
REACH_MAX = 0.80
POS_OK = 0.030
ORI_OK = 0.20
REQ_CLEAR = 0.05
FOOTPRINT = 0.421
POS_SIGMA = 0.010
ORI_SIGMA = 0.050
POS_BOUND = 0.080
ORI_BOUND = 0.130
AXIS_MIN = 0.10
RANGE_DEFAULT = (0.0, 0.46)
EPS = 1e-12


def _inputs(case):
    value = getattr(case, 'inputs', None)
    if value is None and isinstance(case, dict):
        value = case.get('inputs')
    return value if isinstance(value, dict) else {}


def _wrap(value):
    return (value + math.pi) % (2.0 * math.pi) - math.pi


def classify_case(case, api):
    inputs = _inputs(case)
    if not all(k in inputs for k in ('arm', 'base', 'tcp_target', 'furniture_points_m')):
        return {'evaluation_status': 'unscorable', 'reason': 'public base, tcp, arm or furniture field missing'}
    try:
        pos = [float(v) for v in inputs['tcp_target']['position_m']]
        quat = [float(v) for v in inputs['tcp_target']['quaternion_wxyz']]
    except (KeyError, TypeError, ValueError):
        return {'evaluation_status': 'unscorable', 'reason': 'public tcp target is not numeric'}
    if len(pos) != 3 or len(quat) != 4 or max(abs(v) for v in quat) == 0.0:
        return {'evaluation_status': 'unscorable', 'reason': 'public tcp target is degenerate'}
    return {'evaluation_status': 'quality', 'reason': 'public measured base pose, tcp pinch pose and furniture cloud'}


def _ranked(inputs):
    base = inputs['base']
    tcp = inputs['tcp_target']
    x = float(base['x_m'])
    y = float(base['y_m'])
    z = float(base['z_m'])
    yaw = float(base['yaw_rad'])
    tx = float(tcp['position_m'][0])
    ty = float(tcp['position_m'][1])
    tz = float(tcp['position_m'][2])
    quat = [float(v) for v in tcp['quaternion_wxyz']]
    norm = math.sqrt(sum(v * v for v in quat))
    w, qx, qy, qz = [v / norm for v in quat]
    ax = 1.0 - 2.0 * (qy * qy + qz * qz)
    ay = 2.0 * (qx * qy + w * qz)
    pts = [(float(p[0]), float(p[1])) for p in (inputs.get('furniture_points_m') or [])]
    bounds = inputs.get('joint4_range_m') or RANGE_DEFAULT
    lo = float(bounds[0])
    hi = float(bounds[1])
    caps = inputs.get('caps') or {}
    fw = [v for v in GRID if abs(v) <= float(caps.get('forward_m') or 0.35) + EPS] or [0.0]
    lw = [v for v in GRID if abs(v) <= float(caps.get('lateral_m') or 0.32) + EPS] or [0.0]
    yw = [v for v in YAWS if abs(v) <= float(caps.get('yaw_rad') or 0.40) + EPS] or [0.0]
    joint4 = tz - z
    in_range = bool(lo - EPS <= joint4 <= hi + EPS)
    vertical = math.hypot(ax, ay) <= AXIS_MIN
    heading = 0.0 if vertical else math.atan2(ay, ax)
    entries = []
    for forward in fw:
        for lateral in lw:
            for dyaw in yw:
                bx = x + forward * math.cos(yaw) - lateral * math.sin(yaw)
                by = y + forward * math.sin(yaw) + lateral * math.cos(yaw)
                psi = _wrap(yaw + dyaw)
                radius = math.hypot(tx - bx, ty - by)
                residual = max(0.0, radius - REACH_MAX) + max(0.0, REACH_MIN - radius)
                if vertical:
                    orientation = None
                else:
                    orientation = abs(_wrap(heading - psi))
                if pts:
                    clearance = min(math.hypot(px - bx, py - by) for px, py in pts) - FOOTPRINT
                else:
                    clearance = None
                clear_ok = None if clearance is None else bool(clearance >= REQ_CLEAR - EPS)
                if orientation is None:
                    reach_ok = None
                else:
                    reach_ok = bool(residual <= POS_OK + EPS and orientation <= ORI_OK + EPS and in_range)
                feasible = bool(reach_ok is True and clear_ok is True)
                penalty = REQ_CLEAR if clearance is None else max(0.0, REQ_CLEAR - clearance)
                score = (residual + 0.25 * (ORI_OK if orientation is None else orientation)
                         + penalty + max(0.0, lo - joint4) + max(0.0, joint4 - hi))
                terms = []
                if residual > POS_OK + EPS:
                    terms.append({'term': 'reach_position', 'value': residual, 'limit': POS_OK, 'reason': 'predicted_position_residual_above_limit'})
                if orientation is None:
                    terms.append({'term': 'reach_orientation', 'value': None, 'limit': ORI_OK, 'reason': 'approach_axis_vertical'})
                elif orientation > ORI_OK + EPS:
                    terms.append({'term': 'reach_orientation', 'value': orientation, 'limit': ORI_OK, 'reason': 'predicted_orientation_residual_above_limit'})
                if not in_range:
                    terms.append({'term': 'joint4_range', 'value': joint4, 'limit': hi, 'reason': 'required_joint4_outside_range'})
                if clearance is None:
                    terms.append({'term': 'clearance', 'value': None, 'limit': REQ_CLEAR, 'reason': 'furniture_surface_unavailable'})
                elif clearance < REQ_CLEAR - EPS:
                    terms.append({'term': 'clearance', 'value': clearance, 'limit': REQ_CLEAR, 'reason': 'clearance_below_required'})
                item = {
                    'arm': int(inputs['arm']),
                    'forward_m': forward,
                    'lateral_m': lateral,
                    'yaw_rad': dyaw,
                    'required_joint4_m': joint4,
                    'required_joint4_sigma_m': None,
                    'joint4_in_range': in_range,
                    'seat_position_residual_m': residual,
                    'seat_position_residual_sigma_m': POS_SIGMA,
                    'seat_position_residual_bound_m': POS_BOUND,
                    'seat_orientation_residual_rad': orientation,
                    'seat_orientation_residual_sigma_rad': None if orientation is None else ORI_SIGMA,
                    'seat_orientation_residual_bound_rad': ORI_BOUND,
                    'clearance_m': clearance,
                    'clearance_ok': clear_ok,
                    'reach_ok': reach_ok,
                    'feasible': feasible,
                    'score_m': score,
                    'failing_terms': terms,
                    'unavailable_reason': {
                        'required_joint4_sigma_m': 'measurement_sigma_unavailable',
                        'seat_orientation_residual_rad': 'approach_axis_vertical' if orientation is None else None,
                        'clearance_m': 'furniture_surface_unavailable' if clearance is None else None,
                    },
                }
                total = abs(forward) + abs(lateral) + abs(dyaw)
                key = (0 if feasible else 1, score, 1 if total < 1e-9 else 0, total, forward, lateral, dyaw)
                entries.append((key, item))
    entries.sort(key=lambda pair: pair[0])
    bound = (max(abs(v) for v in fw), max(abs(v) for v in lw), max(abs(v) for v in yw))
    return ([pair[1] for pair in entries], lo, hi, bound, len(entries))


def expected_output(case, api):
    inputs = _inputs(case)
    items, lo, hi, bound, count = _ranked(inputs)
    if any(c['feasible'] for c in items):
        verdict = 'placement_found'
    elif any(c['seat_orientation_residual_rad'] is None for c in items):
        verdict = 'reach_unverifiable'
    elif any(c['reach_ok'] is True and c['clearance_ok'] is None for c in items):
        verdict = 'clearance_unverifiable'
    else:
        verdict = 'no_placement_within_bounds'
    return {
        'verdict': verdict,
        'placements': items[:3],
        'search_bounds': {
            'forward_m': bound[0],
            'lateral_m': bound[1],
            'yaw_rad': bound[2],
            'candidates': count,
            'joint4_range_m': [lo, hi],
        },
        'required_clearance_m': REQ_CLEAR,
        'footprint_radius_m': FOOTPRINT,
        'position_residual_bound_m': POS_BOUND,
        'orientation_residual_bound_rad': ORI_BOUND,
        'motion_commanded': False,
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['verdict', 'placements', 'search_bounds', 'required_clearance_m', 'footprint_radius_m', 'position_residual_bound_m', 'orientation_residual_bound_rad', 'motion_commanded'], 'properties': {'verdict': {'type': 'string', 'enum': ['placement_found', 'reach_unverifiable', 'clearance_unverifiable', 'no_placement_within_bounds']}, 'placements': {'type': 'array', 'minItems': 1, 'maxItems': 3, 'items': {'type': 'object', 'additionalProperties': False, 'required': ['arm', 'forward_m', 'lateral_m', 'yaw_rad', 'required_joint4_m', 'required_joint4_sigma_m', 'joint4_in_range', 'seat_position_residual_m', 'seat_position_residual_sigma_m', 'seat_position_residual_bound_m', 'seat_orientation_residual_rad', 'seat_orientation_residual_sigma_rad', 'seat_orientation_residual_bound_rad', 'clearance_m', 'clearance_ok', 'reach_ok', 'feasible', 'score_m', 'failing_terms', 'unavailable_reason'], 'properties': {'arm': {'type': 'integer', 'enum': [0, 1]}, 'forward_m': {'type': 'number'}, 'lateral_m': {'type': 'number'}, 'yaw_rad': {'type': 'number'}, 'required_joint4_m': {'type': 'number'}, 'required_joint4_sigma_m': {'type': ['number', 'null']}, 'joint4_in_range': {'type': 'boolean'}, 'seat_position_residual_m': {'type': 'number'}, 'seat_position_residual_sigma_m': {'type': 'number'}, 'seat_position_residual_bound_m': {'type': 'number'}, 'seat_orientation_residual_rad': {'type': ['number', 'null']}, 'seat_orientation_residual_sigma_rad': {'type': ['number', 'null']}, 'seat_orientation_residual_bound_rad': {'type': 'number'}, 'clearance_m': {'type': ['number', 'null']}, 'clearance_ok': {'type': ['boolean', 'null']}, 'reach_ok': {'type': ['boolean', 'null']}, 'feasible': {'type': 'boolean'}, 'score_m': {'type': 'number'}, 'failing_terms': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['term', 'value', 'limit', 'reason'], 'properties': {'term': {'type': 'string', 'enum': ['reach_position', 'reach_orientation', 'joint4_range', 'clearance']}, 'value': {'type': ['number', 'null']}, 'limit': {'type': 'number'}, 'reason': {'type': 'string', 'enum': ['predicted_position_residual_above_limit', 'predicted_orientation_residual_above_limit', 'approach_axis_vertical', 'required_joint4_outside_range', 'clearance_below_required', 'furniture_surface_unavailable']}}}}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['required_joint4_sigma_m', 'seat_orientation_residual_rad', 'clearance_m'], 'properties': {'required_joint4_sigma_m': {'type': ['string', 'null'], 'enum': [None, 'measurement_sigma_unavailable']}, 'seat_orientation_residual_rad': {'type': ['string', 'null'], 'enum': [None, 'approach_axis_vertical']}, 'clearance_m': {'type': ['string', 'null'], 'enum': [None, 'furniture_surface_unavailable']}}}}}}, 'search_bounds': {'type': 'object', 'additionalProperties': False, 'required': ['forward_m', 'lateral_m', 'yaw_rad', 'candidates', 'joint4_range_m'], 'properties': {'forward_m': {'type': 'number'}, 'lateral_m': {'type': 'number'}, 'yaw_rad': {'type': 'number'}, 'candidates': {'type': 'integer'}, 'joint4_range_m': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 2, 'maxItems': 2}}}, 'required_clearance_m': {'type': 'number'}, 'footprint_radius_m': {'type': 'number'}, 'position_residual_bound_m': {'type': 'number'}, 'orientation_residual_bound_rad': {'type': 'number'}, 'motion_commanded': {'type': 'boolean'}}}, 'rejection': None}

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
