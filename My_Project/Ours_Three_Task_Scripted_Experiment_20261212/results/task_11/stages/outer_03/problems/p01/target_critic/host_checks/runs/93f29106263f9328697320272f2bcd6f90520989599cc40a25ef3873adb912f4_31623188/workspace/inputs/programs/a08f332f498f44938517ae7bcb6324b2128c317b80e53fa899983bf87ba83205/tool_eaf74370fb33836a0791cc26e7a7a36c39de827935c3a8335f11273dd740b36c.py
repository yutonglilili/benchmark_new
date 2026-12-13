import math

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
DEFAULT_JOINT4_RANGE_M = (0.0, 0.46)
DEFAULT_CAPS_M = {'forward_m': 0.35, 'lateral_m': 0.32, 'yaw_rad': 0.40}
FORWARD_GRID_M = [-0.30, -0.20, -0.10, 0.0, 0.10, 0.20, 0.30]
LATERAL_GRID_M = [-0.30, -0.20, -0.10, 0.0, 0.10, 0.20, 0.30]
YAW_GRID_RAD = [-0.30, -0.15, 0.0, 0.15, 0.30]


def _wrap_angle(angle):
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def _horizontal_heading(quaternion_wxyz):
    w, x, y, z = (float(v) for v in quaternion_wxyz)
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if not (norm > 0.0) or not math.isfinite(norm):
        return None
    inverse = 1.0 / norm
    w = w * inverse
    x = x * inverse
    y = y * inverse
    z = z * inverse
    ax = 1.0 - 2.0 * (y * y + z * z)
    ay = 2.0 * (x * y + w * z)
    if math.hypot(ax, ay) <= HORIZONTAL_AXIS_MIN:
        return None
    return math.atan2(ay, ax)


def _capped_values(grid, cap):
    kept = [float(v) for v in grid if -cap <= float(v) <= cap]
    if not kept:
        return [0.0]
    return kept


def _cap_value(caps, name):
    value = caps.get(name)
    if value is None:
        return float(DEFAULT_CAPS_M[name])
    return float(value)


def _failing(position_residual, orientation_residual, required_joint4_m, joint4_in_range, clearance_m, joint4_high_m):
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
    target = tcp['position_m']
    tx = float(target[0])
    ty = float(target[1])
    tz = float(target[2])
    heading = _horizontal_heading(tcp['quaternion_wxyz'])
    raw_points = inputs.get('furniture_points_m') or []
    points = [(float(point[0]), float(point[1])) for point in raw_points]
    declared = inputs.get('joint4_range_m')
    if declared is None:
        joint4_low = DEFAULT_JOINT4_RANGE_M[0]
        joint4_high = DEFAULT_JOINT4_RANGE_M[1]
    else:
        joint4_low = float(declared[0])
        joint4_high = float(declared[1])
    caps = inputs.get('caps') or {}
    cap_forward = _cap_value(caps, 'forward_m')
    cap_lateral = _cap_value(caps, 'lateral_m')
    cap_yaw = _cap_value(caps, 'yaw_rad')
    forward_values = _capped_values(FORWARD_GRID_M, cap_forward)
    lateral_values = _capped_values(LATERAL_GRID_M, cap_lateral)
    yaw_values = _capped_values(YAW_GRID_RAD, cap_yaw)
    required_joint4_m = tz - z_m
    joint4_in_range = bool(joint4_low <= required_joint4_m <= joint4_high)
    turn = complex(math.cos(yaw_rad), math.sin(yaw_rad))
    origin = complex(x_m, y_m)
    entries = []
    for forward in forward_values:
        for lateral in lateral_values:
            for delta_yaw in yaw_values:
                candidate = origin + complex(forward, lateral) * turn
                bx = candidate.real
                by = candidate.imag
                psi = _wrap_angle(yaw_rad + delta_yaw)
                radius = math.sqrt((tx - bx) * (tx - bx) + (ty - by) * (ty - by))
                position_residual = max(0.0, radius - REACH_MAX_M) + max(0.0, REACH_MIN_M - radius)
                if heading is None:
                    orientation_residual = None
                else:
                    difference = heading - psi
                    orientation_residual = abs(math.atan2(math.sin(difference), math.cos(difference)))
                clearance_m = None
                if points:
                    clearance_m = min(math.hypot(px - bx, py - by) for px, py in points) - FOOTPRINT_RADIUS_M
                clearance_ok = None
                if clearance_m is not None:
                    clearance_ok = bool(clearance_m >= REQUIRED_CLEARANCE_M)
                if orientation_residual is None:
                    reach_ok = None
                else:
                    reach_ok = bool(position_residual <= POSITION_OK_M and orientation_residual <= ORIENTATION_OK_RAD and joint4_in_range)
                feasible = bool(reach_ok is True and clearance_ok is True)
                orientation_term = 0.20
                if orientation_residual is not None:
                    orientation_term = orientation_residual
                clearance_term = 0.05
                if clearance_m is not None:
                    clearance_term = max(0.0, REQUIRED_CLEARANCE_M - clearance_m)
                score_m = (position_residual + 0.25 * orientation_term + clearance_term
                           + max(0.0, joint4_low - required_joint4_m)
                           + max(0.0, required_joint4_m - joint4_high))
                travel = abs(forward) + abs(lateral) + abs(delta_yaw)
                zero_flag = 1 if travel < 1e-9 else 0
                key = (not feasible, score_m, zero_flag, travel, forward, lateral, delta_yaw)
                terms = []
                if not feasible:
                    terms = _failing(position_residual, orientation_residual, required_joint4_m, joint4_in_range, clearance_m, joint4_high)
                orientation_sigma = None
                orientation_reason = None
                if orientation_residual is None:
                    orientation_reason = 'approach_axis_vertical'
                else:
                    orientation_sigma = ORIENTATION_SIGMA_RAD
                clearance_reason = None
                if clearance_m is None:
                    clearance_reason = 'furniture_surface_unavailable'
                placement = {'arm': arm,
                             'forward_m': forward,
                             'lateral_m': lateral,
                             'yaw_rad': delta_yaw,
                             'required_joint4_m': required_joint4_m,
                             'required_joint4_sigma_m': None,
                             'joint4_in_range': joint4_in_range,
                             'seat_position_residual_m': position_residual,
                             'seat_position_residual_sigma_m': POSITION_SIGMA_M,
                             'seat_position_residual_bound_m': POSITION_BOUND_M,
                             'seat_orientation_residual_rad': orientation_residual,
                             'seat_orientation_residual_sigma_rad': orientation_sigma,
                             'seat_orientation_residual_bound_rad': ORIENTATION_BOUND_RAD,
                             'clearance_m': clearance_m,
                             'clearance_ok': clearance_ok,
                             'reach_ok': reach_ok,
                             'feasible': feasible,
                             'score_m': score_m,
                             'failing_terms': terms,
                             'unavailable_reason': {'required_joint4_sigma_m': 'measurement_sigma_unavailable',
                                                    'seat_orientation_residual_rad': orientation_reason,
                                                    'clearance_m': clearance_reason}}
                entries.append((key, placement))
    entries.sort(key=lambda item: item[0])
    placements = [item[1] for item in entries[:3]]
    found = False
    orientation_null = False
    clearance_null = False
    for item in entries:
        placement = item[1]
        if placement['feasible']:
            found = True
        if placement['seat_orientation_residual_rad'] is None:
            orientation_null = True
        if placement['reach_ok'] is True and placement['clearance_ok'] is None:
            clearance_null = True
    if found:
        verdict = 'placement_found'
    elif orientation_null:
        verdict = 'reach_unverifiable'
    elif clearance_null:
        verdict = 'clearance_unverifiable'
    else:
        verdict = 'no_placement_within_bounds'
    return {'verdict': verdict,
            'placements': placements,
            'search_bounds': {'forward_m': max(abs(v) for v in forward_values),
                              'lateral_m': max(abs(v) for v in lateral_values),
                              'yaw_rad': max(abs(v) for v in yaw_values),
                              'candidates': len(entries),
                              'joint4_range_m': [joint4_low, joint4_high]},
            'required_clearance_m': REQUIRED_CLEARANCE_M,
            'footprint_radius_m': FOOTPRINT_RADIUS_M,
            'position_residual_bound_m': POSITION_BOUND_M,
            'orientation_residual_bound_rad': ORIENTATION_BOUND_RAD,
            'motion_commanded': False}