import itertools
import math
from heapq import nsmallest

REACH_MIN_M = 0.25
REACH_MAX_M = 0.80
POSITION_OK_M = 0.030
ORIENTATION_OK_RAD = 0.20
REQUIRED_CLEARANCE_M = 0.05
FOOTPRINT_RADIUS_M = 0.421
POSITION_SIGMA_M = 0.010
ORIENTATION_SIGMA_RAD = 0.050
POSITION_BOUND_M = 0.080
ORIENTATION_BOUND_RAD = 0.130
HORIZONTAL_AXIS_MIN = 0.10
JOINT4_RANGE_DEFAULT_M = (0.0, 0.46)
CAPS_DEFAULT_M = {'forward_m': 0.35, 'lateral_m': 0.32, 'yaw_rad': 0.40}
GRID_FORWARD_M = (-0.30, -0.20, -0.10, 0.0, 0.10, 0.20, 0.30)
GRID_LATERAL_M = (-0.30, -0.20, -0.10, 0.0, 0.10, 0.20, 0.30)
GRID_YAW_RAD = (-0.30, -0.15, 0.0, 0.15, 0.30)


def _wrap(angle):
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def _axis(quaternion_wxyz):
    w, x, y, z = (float(v) for v in quaternion_wxyz)
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm <= 0.0 or not math.isfinite(norm):
        return None
    scale = 1.0 / norm
    w = w * scale
    x = x * scale
    y = y * scale
    z = z * scale
    return (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z))


def _kept(values, cap):
    kept = [float(v) for v in values if abs(float(v)) <= cap]
    return kept if kept else [0.0]


def _cap(caps, name):
    value = caps.get(name)
    if value is None:
        return float(CAPS_DEFAULT_M[name])
    return float(value)


def _clearance(points, bx, by):
    best = None
    for px, py in points:
        dx = px - bx
        dy = py - by
        squared = dx * dx + dy * dy
        if best is None or squared < best:
            best = squared
    return math.sqrt(best) - FOOTPRINT_RADIUS_M


def _terms(position_residual, orientation_residual, required_joint4_m, joint4_in_range, clearance_m, joint4_high_m):
    terms = []
    if position_residual > POSITION_OK_M:
        terms.append({'term': 'reach_position', 'value': position_residual, 'limit': POSITION_OK_M, 'reason': 'predicted_position_residual_above_limit'})
    if orientation_residual is None:
        terms.append({'term': 'reach_orientation', 'value': None, 'limit': ORIENTATION_OK_RAD, 'reason': 'approach_axis_vertical'})
    elif orientation_residual > ORIENTATION_OK_RAD:
        terms.append({'term': 'reach_orientation', 'value': orientation_residual, 'limit': ORIENTATION_OK_RAD, 'reason': 'predicted_orientation_residual_above_limit'})
    if not joint4_in_range:
        terms.append({'term': 'joint4_range', 'value': required_joint4_m, 'limit': joint4_high_m, 'reason': 'required_joint4_outside_range'})
    if clearance_m is None:
        terms.append({'term': 'clearance', 'value': None, 'limit': REQUIRED_CLEARANCE_M, 'reason': 'furniture_surface_unavailable'})
    elif clearance_m < REQUIRED_CLEARANCE_M:
        terms.append({'term': 'clearance', 'value': clearance_m, 'limit': REQUIRED_CLEARANCE_M, 'reason': 'clearance_below_required'})
    return terms


def run(inputs):
    arm = int(inputs['arm'])
    base = inputs['base']
    x_m = float(base['x_m'])
    y_m = float(base['y_m'])
    z_m = float(base['z_m'])
    yaw_rad = float(base['yaw_rad'])
    tcp = inputs['tcp_target']
    tx = float(tcp['position_m'][0])
    ty = float(tcp['position_m'][1])
    tz = float(tcp['position_m'][2])
    axis = _axis(tcp['quaternion_wxyz'])
    heading = None
    if axis is not None and math.hypot(axis[0], axis[1]) > HORIZONTAL_AXIS_MIN:
        heading = math.atan2(axis[1], axis[0])
    points = [(float(p[0]), float(p[1])) for p in (inputs.get('furniture_points_m') or [])]
    declared = inputs.get('joint4_range_m')
    if declared is None:
        joint4_low, joint4_high = JOINT4_RANGE_DEFAULT_M
    else:
        joint4_low = float(declared[0])
        joint4_high = float(declared[1])
    caps = inputs.get('caps') or {}
    cap_forward = _cap(caps, 'forward_m')
    cap_lateral = _cap(caps, 'lateral_m')
    cap_yaw = _cap(caps, 'yaw_rad')
    forward_values = _kept(GRID_FORWARD_M, cap_forward)
    lateral_values = _kept(GRID_LATERAL_M, cap_lateral)
    yaw_values = _kept(GRID_YAW_RAD, cap_yaw)
    required_joint4_m = tz - z_m
    joint4_in_range = joint4_low <= required_joint4_m <= joint4_high
    cos_yaw = math.cos(yaw_rad)
    sin_yaw = math.sin(yaw_rad)
    entries = []
    for forward, lateral, delta_yaw in itertools.product(forward_values, lateral_values, yaw_values):
        bx = x_m + forward * cos_yaw - lateral * sin_yaw
        by = y_m + forward * sin_yaw + lateral * cos_yaw
        psi = _wrap(yaw_rad + delta_yaw)
        radius = math.hypot(tx - bx, ty - by)
        position_residual = max(0.0, radius - REACH_MAX_M) + max(0.0, REACH_MIN_M - radius)
        orientation_residual = None
        if heading is not None:
            orientation_residual = abs(_wrap(heading - psi))
        clearance_m = _clearance(points, bx, by) if points else None
        clearance_ok = None
        if clearance_m is not None:
            clearance_ok = clearance_m >= REQUIRED_CLEARANCE_M
        reach_ok = None
        if orientation_residual is not None:
            reach_ok = (position_residual <= POSITION_OK_M) and (orientation_residual <= ORIENTATION_OK_RAD) and bool(joint4_in_range)
        feasible = (reach_ok is True) and (clearance_ok is True)
        score_m = (position_residual
                   + 0.25 * (orientation_residual if orientation_residual is not None else 0.20)
                   + (max(0.0, REQUIRED_CLEARANCE_M - clearance_m) if clearance_m is not None else 0.05)
                   + max(0.0, joint4_low - required_joint4_m)
                   + max(0.0, required_joint4_m - joint4_high))
        travel = abs(forward) + abs(lateral) + abs(delta_yaw)
        rank_key = (not feasible, score_m, 1 if travel < 1e-9 else 0, travel, forward, lateral, delta_yaw)
        entries.append((rank_key, {
            'arm': arm,
            'forward_m': forward,
            'lateral_m': lateral,
            'yaw_rad': delta_yaw,
            'required_joint4_m': required_joint4_m,
            'required_joint4_sigma_m': None,
            'joint4_in_range': bool(joint4_in_range),
            'seat_position_residual_m': position_residual,
            'seat_position_residual_sigma_m': POSITION_SIGMA_M,
            'seat_position_residual_bound_m': POSITION_BOUND_M,
            'seat_orientation_residual_rad': orientation_residual,
            'seat_orientation_residual_sigma_rad': (None if orientation_residual is None else ORIENTATION_SIGMA_RAD),
            'seat_orientation_residual_bound_rad': ORIENTATION_BOUND_RAD,
            'clearance_m': clearance_m,
            'clearance_ok': clearance_ok,
            'reach_ok': reach_ok,
            'feasible': feasible,
            'score_m': score_m,
            'failing_terms': ([] if feasible else _terms(position_residual, orientation_residual, required_joint4_m, joint4_in_range, clearance_m, joint4_high)),
            'unavailable_reason': {
                'required_joint4_sigma_m': 'measurement_sigma_unavailable',
                'seat_orientation_residual_rad': (None if orientation_residual is not None else 'approach_axis_vertical'),
                'clearance_m': (None if clearance_m is not None else 'furniture_surface_unavailable'),
            },
        }))
    best = nsmallest(3, entries, key=lambda item: item[0])
    placements = [item[1] for item in best]
    verdict = 'no_placement_within_bounds'
    if any(item[1]['feasible'] for item in entries):
        verdict = 'placement_found'
    elif any(item[1]['seat_orientation_residual_rad'] is None for item in entries):
        verdict = 'reach_unverifiable'
    elif any(item[1]['reach_ok'] is True and item[1]['clearance_ok'] is None for item in entries):
        verdict = 'clearance_unverifiable'
    return {
        'verdict': verdict,
        'placements': placements,
        'search_bounds': {'forward_m': cap_forward, 'lateral_m': cap_lateral, 'yaw_rad': cap_yaw,
                          'candidates': len(entries),
                          'joint4_range_m': [joint4_low, joint4_high]},
        'required_clearance_m': REQUIRED_CLEARANCE_M,
        'footprint_radius_m': FOOTPRINT_RADIUS_M,
        'position_residual_bound_m': POSITION_BOUND_M,
        'orientation_residual_bound_rad': ORIENTATION_BOUND_RAD,
        'motion_commanded': False,
    }