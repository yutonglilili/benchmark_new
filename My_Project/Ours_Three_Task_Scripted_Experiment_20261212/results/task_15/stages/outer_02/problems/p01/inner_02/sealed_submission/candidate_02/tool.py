import math

REACH_MIN_M = 0.10
REACH_MAX_M = 0.65
ARM_MAX_ABOVE_BASE_M = 0.35
TCP_MIN_ABOVE_BASE_M = 0.02
JOINT4_MAX_M = 0.46
JOINT4_RANGE_TOL_M = 0.001
MIN_APPROACH_HORIZONTAL = 0.5
EPS = 1e-9


def _scalar(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _numbers(value, size):
    if value is None:
        return None
    try:
        if len(value) != size:
            return None
    except TypeError:
        return None
    out = []
    for item in value:
        number = _scalar(item)
        if number is None:
            return None
        out.append(number)
    return out


def _truth(value):
    if isinstance(value, str):
        return False
    return bool(value)


class _Pose(object):
    def __init__(self, data):
        self.target = _numbers(data.get('target_position_world_m'), 3)
        self.quat_raw = _numbers(data.get('target_quaternion_xyzw'), 4)
        self.quat = None
        if self.quat_raw is not None:
            norm = math.sqrt(sum(value * value for value in self.quat_raw))
            if norm > 1e-12:
                self.quat = [value / norm for value in self.quat_raw]
        self.base = None
        raw_base = data.get('base')
        if isinstance(raw_base, dict):
            values = [_scalar(raw_base.get(key)) for key in ('x', 'y', 'z', 'yaw_rad')]
            if all(value is not None for value in values):
                self.base = dict(zip(('x', 'y', 'z', 'yaw_rad'), values))
        self.forward = None
        self.lateral = None
        self.radius = None
        self.height = None
        if self.target is not None and self.base is not None:
            dx = self.target[0] - self.base['x']
            dy = self.target[1] - self.base['y']
            cosine = math.cos(self.base['yaw_rad'])
            sine = math.sin(self.base['yaw_rad'])
            self.forward = cosine * dx + sine * dy
            self.lateral = -sine * dx + cosine * dy
            self.radius = math.hypot(self.forward, self.lateral)
            self.height = self.target[2] - self.base['z']

    def approach(self):
        if self.quat is None:
            return None
        x, y, z, w = self.quat
        return (1.0 - 2.0 * (y * y + z * z),
                2.0 * (x * y + w * z),
                2.0 * (x * z - w * y))

    def frame_reason(self):
        if self.target is None:
            return 'target_position_unavailable'
        if self.base is None:
            return 'base_pose_unavailable'
        return None


class _Lift(object):
    def __init__(self, value):
        self.reason = None
        self.remaining = None
        joint = _scalar(value)
        if joint is None:
            self.reason = 'joint_state_unavailable'
            return
        if joint < -JOINT4_RANGE_TOL_M - EPS or joint > JOINT4_MAX_M + JOINT4_RANGE_TOL_M + EPS:
            self.reason = 'joint4_out_of_range'
            return
        self.remaining = max(0.0, JOINT4_MAX_M - joint)


class _Probe(object):
    def __init__(self, value):
        self.status = 'unavailable'
        self.values = {'position_error_m': (None, 'missing'),
                       'orientation_error_deg': (None, 'missing')}
        if isinstance(value, dict) and value.get('status') in ('found', 'not_found', 'unavailable'):
            self.status = value['status']
            for key in ('position_error_m', 'orientation_error_deg'):
                raw = value.get(key)
                if raw is None:
                    continue
                number = _scalar(raw)
                if number is None or number < 0.0:
                    self.values[key] = (None, 'invalid')
                else:
                    self.values[key] = (number, 'ok')

    def residual(self, key):
        if self.status == 'unavailable':
            return None, 'pose_probe_unavailable'
        if self.status == 'not_found':
            return None, 'probe_residual_invalid'
        number, state = self.values[key]
        if state == 'missing':
            return None, 'probe_residual_not_reported'
        if state == 'invalid':
            return None, 'probe_residual_invalid'
        return number, None


def _violation(pose, lift):
    if pose.radius is None or pose.height is None:
        return None
    if pose.radius > REACH_MAX_M + EPS:
        return 'beyond_max_reach'
    if pose.radius < REACH_MIN_M - EPS:
        return 'inside_min_reach'
    if pose.height < TCP_MIN_ABOVE_BASE_M - EPS:
        return 'below_min_tcp_height'
    if lift.remaining is not None and pose.height > ARM_MAX_ABOVE_BASE_M + lift.remaining + EPS:
        return 'joint4_headroom_insufficient'
    return None


def _base_shift(pose, violation, budget):
    if pose.target is None or pose.radius is None or pose.radius <= EPS:
        return None
    bound = REACH_MAX_M if violation == 'beyond_max_reach' else REACH_MIN_M
    step = abs(pose.radius - bound)
    sign = 1.0 if pose.radius > bound else -1.0
    within = budget is not None and step <= budget + EPS
    return {'kind': 'base_translation',
            'base_translation_robot_m': [sign * step * pose.forward / pose.radius,
                                         sign * step * pose.lateral / pose.radius],
            'retract_along_approach_m': None,
            'resulting_target_position_world_m': [pose.target[0], pose.target[1], pose.target[2]],
            'resulting_radius_m': bound,
            'within_limits': bool(within)}


def _retract(pose, violation, inset, min_depth):
    if violation != 'beyond_max_reach':
        return None
    axis = pose.approach()
    if pose.target is None or pose.base is None or axis is None:
        return None
    ax, ay, az = axis
    horizontal_sq = ax * ax + ay * ay
    if horizontal_sq < MIN_APPROACH_HORIZONTAL * MIN_APPROACH_HORIZONTAL - EPS:
        return None
    rel_x = pose.target[0] - pose.base['x']
    rel_y = pose.target[1] - pose.base['y']
    projection = rel_x * ax + rel_y * ay
    if projection <= 0.0:
        return None
    norm_sq = rel_x * rel_x + rel_y * rel_y
    discriminant = projection * projection - horizontal_sq * (norm_sq - REACH_MAX_M * REACH_MAX_M)
    if discriminant < 0.0:
        if discriminant < -EPS:
            return None
        discriminant = 0.0
    travel = (projection - math.sqrt(discriminant)) / horizontal_sq
    if travel <= 0.0:
        return None
    within = False
    if inset is not None and min_depth is not None:
        within = travel <= max(0.0, inset - min_depth) + EPS
    return {'kind': 'approach_retract',
            'base_translation_robot_m': None,
            'retract_along_approach_m': travel,
            'resulting_target_position_world_m': [pose.target[0] - travel * ax,
                                                  pose.target[1] - travel * ay,
                                                  pose.target[2] - travel * az],
            'resulting_radius_m': REACH_MAX_M,
            'within_limits': bool(within)}


def _choose(candidates, payload_held):
    if payload_held:
        order = ('approach_retract', 'base_translation')
    else:
        order = ('base_translation', 'approach_retract')
    available = [candidates[key] for key in order if candidates.get(key) is not None]
    for candidate in available:
        if candidate['within_limits']:
            return candidate
    return available[0] if available else None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    pose = _Pose(data)
    lift = _Lift(data.get('joint4_position_m'))
    probe = _Probe(data.get('pose_probe'))
    violation = _violation(pose, lift)

    limits = data.get('correction_limits')
    limits = limits if isinstance(limits, dict) else {}
    budget = _scalar(limits.get('base_translation_max_m'))
    min_depth = _scalar(limits.get('min_inset_depth_m'))
    inset = _scalar(data.get('commanded_inset_depth_m'))

    candidates = {}
    if violation in ('beyond_max_reach', 'inside_min_reach'):
        candidates['base_translation'] = _base_shift(pose, violation, budget)
        candidates['approach_retract'] = _retract(pose, violation, inset, min_depth)
    correction = _choose(candidates, _truth(data.get('payload_held')))

    residual_position, position_reason = probe.residual('position_error_m')
    residual_orientation, orientation_reason = probe.residual('orientation_error_deg')

    if violation in ('beyond_max_reach', 'inside_min_reach'):
        if correction is not None and correction['within_limits']:
            status = 'correction_required'
        else:
            status = 'infeasible'
    elif violation is not None:
        status = 'infeasible'
    elif pose.target is None or pose.quat is None or pose.base is None:
        status = 'unknown'
    elif lift.remaining is None:
        status = 'unknown'
    elif probe.status == 'unavailable':
        status = 'unknown'
    elif probe.status == 'not_found':
        status = 'infeasible'
    else:
        status = 'feasible'

    if violation is not None:
        binding = violation
    elif status == 'infeasible':
        binding = 'pose_probe_not_found'
    else:
        binding = None

    reachable = None
    if status == 'feasible':
        reachable = {'position_world_m': [pose.target[0], pose.target[1], pose.target[2]],
                     'quaternion_xyzw': list(pose.quat_raw)}

    if status == 'feasible':
        reachable_reason = None
    elif pose.target is None or pose.quat is None:
        reachable_reason = 'target_pose_unavailable'
    elif pose.base is None:
        reachable_reason = 'base_pose_unavailable'
    elif violation is not None:
        reachable_reason = 'envelope_violation'
    elif lift.remaining is None:
        reachable_reason = 'joint_state_unavailable'
    elif probe.status == 'unavailable':
        reachable_reason = 'pose_probe_unavailable'
    else:
        reachable_reason = 'pose_probe_not_found'

    return {
        'status': status,
        'binding_limit': binding,
        'joint4_travel_remaining_m': lift.remaining,
        'target_radius_m': pose.radius,
        'tcp_height_above_base_m': pose.height,
        'reachable_pose': reachable,
        'residual_position_error_m': residual_position,
        'residual_orientation_error_deg': residual_orientation,
        'correction': correction,
        'unavailable_reason': {
            'target_radius_m': pose.frame_reason(),
            'tcp_height_above_base_m': pose.frame_reason(),
            'joint4_travel_remaining_m': lift.reason,
            'reachable_pose': reachable_reason,
            'residual_position_error_m': position_reason,
            'residual_orientation_error_deg': orientation_reason,
            'correction': None if correction is not None else 'no_admissible_correction',
        },
    }
