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
JOINT4_RANGE_DEFAULT_M = (0.0, 0.46)
CAPS_DEFAULT_M = (0.35, 0.32, 0.40)
GRID_FORWARD_M = (-0.30, -0.20, -0.10, 0.0, 0.10, 0.20, 0.30)
GRID_LATERAL_M = (-0.30, -0.20, -0.10, 0.0, 0.10, 0.20, 0.30)
GRID_YAW_RAD = (-0.30, -0.15, 0.0, 0.15, 0.30)


def _wrap(angle):
    value = math.fmod(angle + math.pi, 2.0 * math.pi)
    if value < 0.0:
        value = value + 2.0 * math.pi
    return value - math.pi


def _approach_axis(quaternion_wxyz):
    w, x, y, z = (float(v) for v in quaternion_wxyz)
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    w = w / norm
    x = x / norm
    y = y / norm
    z = z / norm
    return (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y))


def _kept_grid(values, cap):
    kept = [float(v) for v in values if abs(float(v)) <= cap]
    if not kept:
        return [0.0]
    return kept


def _failing_terms(position_residual, orientation_residual, required_joint4_m, joint4_in_range, clearance_m, joint4_high_m):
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
    target = inputs['tcp_target']
    position = target['position_m']
    tx = float(position[0])
    ty = float(position[1])
    tz = float(position[2])
    axis = _approach_axis(target['quaternion_wxyz'])
    heading = None
    if axis is not None:
        if math.hypot(axis[0], axis[1]) > HORIZONTAL_AXIS_MIN:
            heading = math.atan2(axis[1], axis[0])
    points = [(float(p[0]), float(p[1])) for p in (inputs.get('furniture_points_m') or [])]
    declared = inputs.get('joint4_range_m')
    if declared is None:
        joint4_low = JOINT4_RANGE_DEFAULT_M[0]
        joint4_high = JOINT4_RANGE_DEFAULT_M[1]
    else:
        joint4_low = float(declared[0])
        joint4_high = float(declared[1])
    caps = inputs.get('caps') or {}
    cap_forward = caps.get('forward_m')
    cap_lateral = caps.get('lateral_m')
    cap_yaw = caps.get('yaw_rad')
    if cap_forward is None:
        cap_forward = CAPS_DEFAULT_M[0]
    if cap_lateral is None:
        cap_lateral = CAPS_DEFAULT_M[1]
    if cap_yaw is None:
        cap_yaw = CAPS_DEFAULT_M[2]
    cap_forward = float(cap_forward)
    cap_lateral = float(cap_lateral)
    cap_yaw = float(cap_yaw)
    forward_values = _kept_grid(GRID_FORWARD_M, cap_forward)
    lateral_values = _kept_grid(GRID_LATERAL_M, cap_lateral)
    yaw_values = _kept_grid(GRID_YAW_RAD, cap_yaw)
    required_joint4_m = tz - z_m
    joint4_in_range = bool(joint4_low <= required_joint4_m <= joint4_high)
    rows = []
    for forward in forward_values:
        for lateral in lateral_values:
            for delta_yaw in yaw_values:
                bx = x_m + forward * math.cos(yaw_rad) - lateral * math.sin(yaw_rad)
                by = y_m + forward * math.sin(yaw_rad) + lateral * math.cos(yaw_rad)
                psi = _wrap(yaw_rad + delta_yaw)
                radius = math.hypot(tx - bx, ty - by)
                position_residual = max(0.0, radius - REACH_MAX_M) + max(0.0, REACH_MIN_M - radius)
                if heading is None:
                    orientation_residual = None
                else:
                    orientation_residual = abs(_wrap(heading - psi))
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
                if reach_ok is True and clearance_ok is True:
                    feasible = True
                else:
                    feasible = False
                orientation_term = orientation_residual
                if orientation_term is None:
                    orientation_term = 0.20
                clearance_term = 0.05
                if clearance_m is not None:
                    clearance_term = max(0.0, REQUIRED_CLEARANCE_M - clearance_m)
                score_m = position_residual + 0.25 * orientation_term + clearance_term + max(0.0, joint4_low - required_joint4_m) + max(0.0, required_joint4_m - joint4_high)
                travel = abs(forward) + abs(lateral) + abs(delta_yaw)
                zero_flag = 0
                if travel < 1e-9:
                    zero_flag = 1
                key = (not feasible, score_m, zero_flag, travel, forward, lateral, delta_yaw)
                terms = []
                if not feasible:
                    terms = _failing_terms(position_residual, orientation_residual, required_joint4_m, joint4_in_range, clearance_m, joint4_high)
                orientation_sigma = ORIENTATION_SIGMA_RAD
                if orientation_residual is None:
                    orientation_sigma = None
                orientation_reason = None
                if orientation_residual is None:
                    orientation_reason = 'approach_axis_vertical'
                clearance_reason = None
                if clearance_m is None:
                    clearance_reason = 'furniture_surface_unavailable'
                placement = {'arm': arm, 'forward_m': forward, 'lateral_m': lateral, 'yaw_rad': delta_yaw,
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
                rows.append((key, placement))
    rows.sort(key=lambda item: item[0])
    placements = [item[1] for item in rows[:3]]
    found = False
    ori_null = False
    clearance_null = False
    for item in rows:
        placement = item[1]
        if placement['feasible']:
            found = True
        if placement['seat_orientation_residual_rad'] is None:
            ori_null = True
        if placement['reach_ok'] is True and placement['clearance_ok'] is None:
            clearance_null = True
    if found:
        verdict = 'placement_found'
    elif ori_null:
        verdict = 'reach_unverifiable'
    elif clearance_null:
        verdict = 'clearance_unverifiable'
    else:
        verdict = 'no_placement_within_bounds'
    return {'verdict': verdict,
            'placements': placements,
            'search_bounds': {'forward_m': cap_forward, 'lateral_m': cap_lateral, 'yaw_rad': cap_yaw,
                              'candidates': len(rows),
                              'joint4_range_m': [joint4_low, joint4_high]},
            'required_clearance_m': REQUIRED_CLEARANCE_M,
            'footprint_radius_m': FOOTPRINT_RADIUS_M,
            'position_residual_bound_m': POSITION_BOUND_M,
            'orientation_residual_bound_rad': ORIENTATION_BOUND_RAD,
            'motion_commanded': False}