import math

_DEFAULTS = {
    'position_m': 0.020,
    'orientation_rad': 0.20944,
    'roll_rad': 0.34907,
    'pitch_rad': 0.55851,
    'yaw_rad': 0.08727,
    'seat_depth_m': 0.020,
}
_SLACK_M = 0.020
_ORDER = ('position', 'seat_depth', 'orientation', 'roll', 'pitch', 'yaw')
_KEYS = (
    'status', 'nominal_solved', 'joint_target', 'joint_target_source',
    'refined_pose', 'refined_target', 'position_residual_m',
    'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m',
    'achievable_position_residual_m', 'achievable_orientation_residual_rad',
    'target_shift_m', 'target_shift_rad', 'terms', 'limiting_term',
    'limiting_margin', 'action', 'reposition_delta_world_m',
)


class _Quaternion(object):
    __slots__ = ('w', 'x', 'y', 'z')

    def __init__(self, w, x, y, z):
        self.w = float(w)
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)

    def as_list(self):
        return [self.w, self.x, self.y, self.z]

    def product(self, other):
        aw, ax, ay, az = self.w, self.x, self.y, self.z
        bw, bx, by, bz = other.w, other.x, other.y, other.z
        return _Quaternion(
            aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
        )

    def conjugate(self):
        return _Quaternion(self.w, -self.x, -self.y, -self.z)

    def canonical(self):
        if self.w < 0.0:
            return _Quaternion(-self.w, -self.x, -self.y, -self.z)
        return _Quaternion(self.w, self.x, self.y, self.z)

    def log_vector(self):
        w, x, y, z = self.w, self.x, self.y, self.z
        if w < 0.0:
            w, x, y, z = -w, -x, -y, -z
        vector_norm = math.sqrt(x * x + y * y + z * z)
        if vector_norm <= 1e-15:
            return (0.0, 0.0, 0.0)
        angle = 2.0 * math.atan2(vector_norm, w)
        if angle > math.pi:
            angle = math.pi
        scale = angle / vector_norm
        return (x * scale, y * scale, z * scale)

    def columns(self):
        w, x, y, z = self.w, self.x, self.y, self.z
        first = [
            1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + w * z),
            2.0 * (x * z - w * y),
        ]
        second = [
            2.0 * (x * y - w * z),
            1.0 - 2.0 * (x * x + z * z),
            2.0 * (y * z + w * x),
        ]
        third = [
            2.0 * (x * z + w * y),
            2.0 * (y * z - w * x),
            1.0 - 2.0 * (x * x + y * y),
        ]
        return first, second, third

    @staticmethod
    def exponential(vector):
        a, b, c = [float(value) for value in vector]
        vector_norm = math.sqrt(a * a + b * b + c * c)
        if vector_norm <= 1e-15:
            return _Quaternion(1.0, 0.0, 0.0, 0.0)
        half = 0.5 * vector_norm
        scale = math.sin(half) / vector_norm
        return _Quaternion(math.cos(half), a * scale, b * scale, c * scale)

    @staticmethod
    def from_values(values):
        w, x, y, z = [float(value) for value in values]
        norm = math.sqrt(w * w + x * x + y * y + z * z)
        if not norm > 1e-12:
            return None
        return _Quaternion(w / norm, x / norm, y / norm, z / norm).canonical()


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _sequence(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for item in items:
        number = _finite(item)
        if number is None:
            return None
        out.append(number)
    return out


def _joint_target(value):
    if isinstance(value, dict):
        try:
            length = int(value.get('length'))
        except (TypeError, ValueError):
            return None
        if length != 20:
            return None
        value = value.get('sample')
    return _sequence(value, 20)


def _pose(value):
    if not isinstance(value, dict):
        return None, None, None
    position = _sequence(value.get('position_m'), 3)
    quaternion_values = _sequence(value.get('quaternion_wxyz'), 4)
    arm = value.get('arm')
    if isinstance(arm, bool):
        arm = None
    elif arm is not None:
        try:
            arm = int(arm)
        except (TypeError, ValueError):
            arm = None
    if position is None or quaternion_values is None:
        return None, None, arm
    quaternion = _Quaternion.from_values(quaternion_values)
    if quaternion is None:
        return None, None, arm
    return position, quaternion, arm


def _limit(limits, name):
    if isinstance(limits, dict):
        value = _finite(limits.get(name))
        if value is not None:
            return abs(value)
    return _DEFAULTS[name]


def _dot(left, right):
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def _norm(vector):
    return math.sqrt(_dot(vector, vector))


def _clip(value, low, high):
    if value < low:
        return low
    if value > high:
        return high
    return value


def _pose_fields(reason, solved_reason, target_reason, nominal_solved,
                 joint_target, joint_source):
    result = {
        'status': None,
        'nominal_solved': nominal_solved,
        'joint_target': joint_target,
        'joint_target_source': joint_source,
        'refined_pose': None,
        'refined_target': None,
        'position_residual_m': None,
        'orientation_residual_rad': None,
        'wrist_offset_rad': None,
        'seat_depth_m': None,
        'achievable_position_residual_m': None,
        'achievable_orientation_residual_rad': None,
        'target_shift_m': None,
        'target_shift_rad': None,
        'terms': None,
        'limiting_term': None,
        'limiting_margin': None,
        'action': None,
        'reposition_delta_world_m': None,
    }
    reasons = {key: None for key in _KEYS}
    for key in _KEYS:
        if key not in ('nominal_solved', 'joint_target', 'joint_target_source'):
            reasons[key] = reason
    reasons['nominal_solved'] = solved_reason
    reasons['joint_target'] = target_reason
    reasons['joint_target_source'] = target_reason
    result['unavailable_reason'] = reasons
    return result


def _evaluate(p_req, q_req, p_meas, q_meas, arm_req, arm_meas, limits,
              nominal_solved, joint_target, joint_source,
              solved_reason, target_reason):
    delta = [p_meas[index] - p_req[index] for index in range(3)]
    distance = _norm(delta)
    rotation = q_req.conjugate().product(q_meas).log_vector()
    first, second, third = q_req.columns()
    roll = _dot(rotation, first)
    pitch = _dot(rotation, second)
    yaw = _dot(rotation, third)
    depth = _dot(delta, first)
    orientation = _norm(rotation)

    limit_position = _limit(limits, 'position_m')
    limit_orientation = _limit(limits, 'orientation_rad')
    limit_roll = _limit(limits, 'roll_rad')
    limit_pitch = _limit(limits, 'pitch_rad')
    limit_yaw = _limit(limits, 'yaw_rad')
    limit_depth = _limit(limits, 'seat_depth_m')

    nominal = (distance <= limit_position
               and abs(depth) <= limit_depth
               and orientation <= limit_orientation
               and abs(roll) <= limit_roll
               and abs(pitch) <= limit_pitch
               and abs(yaw) <= limit_yaw)

    if nominal:
        residual = {
            'position': distance,
            'seat_depth': abs(depth),
            'orientation': orientation,
            'roll': abs(roll),
            'pitch': abs(pitch),
            'yaw': abs(yaw),
        }
        shift_vector = [0.0, 0.0, 0.0]
        shift_rotation = [0.0, 0.0, 0.0]
        shifted = _Quaternion(q_req.w, q_req.x, q_req.y, q_req.z)
        shift_distance = 0.0
        status = 'nominal_feasible'
    else:
        if distance > 0.0:
            fraction = min(_SLACK_M, distance) / distance
            shift_vector = [fraction * delta[index] for index in range(3)]
        else:
            shift_vector = [0.0, 0.0, 0.0]
        shifted_delta = [delta[index] - shift_vector[index] for index in range(3)]
        shift_rotation = [
            _clip(roll, -limit_roll, limit_roll),
            _clip(pitch, -limit_pitch, limit_pitch),
            _clip(yaw, -limit_yaw, limit_yaw),
        ]
        shifted = q_req.product(_Quaternion.exponential(shift_rotation)).canonical()
        first_t, second_t, third_t = shifted.columns()
        shifted_rotation = shifted.conjugate().product(q_meas).log_vector()
        residual = {
            'position': _norm(shifted_delta),
            'seat_depth': abs(_dot(shifted_delta, first_t)),
            'orientation': _norm(shifted_rotation),
            'roll': abs(_dot(shifted_rotation, first_t)),
            'pitch': abs(_dot(shifted_rotation, second_t)),
            'yaw': abs(_dot(shifted_rotation, third_t)),
        }
        shift_distance = _norm(shift_vector)
        inside = (residual['position'] <= limit_position
                  and residual['seat_depth'] <= limit_depth
                  and residual['orientation'] <= limit_orientation
                  and residual['roll'] <= limit_roll
                  and residual['pitch'] <= limit_pitch
                  and residual['yaw'] <= limit_yaw)
        status = 'refined_feasible' if inside else 'infeasible_within_cone'

    limit_by_term = {
        'position': limit_position,
        'seat_depth': limit_depth,
        'orientation': limit_orientation,
        'roll': limit_roll,
        'pitch': limit_pitch,
        'yaw': limit_yaw,
    }
    terms = {}
    for key in _ORDER:
        terms[key] = {
            'margin': limit_by_term[key] - residual[key],
            'pass': residual[key] <= limit_by_term[key],
        }
    limiting_term = _ORDER[0]
    best_ratio = -1.0
    for key in _ORDER:
        bound = limit_by_term[key]
        if bound > 0.0:
            ratio = residual[key] / bound
        else:
            ratio = 0.0 if residual[key] <= 0.0 else 1e300
        if ratio > best_ratio:
            best_ratio = ratio
            limiting_term = key
    limiting_margin = limit_by_term[limiting_term] - residual[limiting_term]

    if status == 'nominal_feasible':
        action = 'close_now'
    elif status == 'refined_feasible':
        action = 'close_and_verify'
    elif limiting_term in ('position', 'seat_depth'):
        action = 'reposition'
    else:
        action = 'reaim'

    if status == 'infeasible_within_cone':
        refined_pose = None
        refined_target = None
    else:
        refined_pose = {
            'position_m': list(p_meas),
            'quaternion_wxyz': q_meas.as_list(),
            'arm': arm_meas,
        }
        refined_target = {
            'position_m': [p_req[index] + shift_vector[index] for index in range(3)],
            'quaternion_wxyz': shifted.as_list(),
            'arm': arm_req,
        }

    reasons = {key: None for key in _KEYS}
    if status == 'infeasible_within_cone':
        reasons['refined_pose'] = 'no_admissible_pose'
        reasons['refined_target'] = 'no_admissible_pose'
    reasons['nominal_solved'] = solved_reason
    reasons['joint_target'] = target_reason
    reasons['joint_target_source'] = target_reason

    return {
        'status': status,
        'nominal_solved': nominal_solved,
        'joint_target': joint_target,
        'joint_target_source': joint_source,
        'refined_pose': refined_pose,
        'refined_target': refined_target,
        'position_residual_m': distance,
        'orientation_residual_rad': orientation,
        'wrist_offset_rad': {
            'roll_rad': roll,
            'pitch_rad': pitch,
            'yaw_rad': yaw,
        },
        'seat_depth_m': depth,
        'achievable_position_residual_m': residual['position'],
        'achievable_orientation_residual_rad': residual['orientation'],
        'target_shift_m': shift_distance,
        'target_shift_rad': {
            'roll_rad': shift_rotation[0],
            'pitch_rad': shift_rotation[1],
            'yaw_rad': shift_rotation[2],
        },
        'terms': terms,
        'limiting_term': limiting_term,
        'limiting_margin': limiting_margin,
        'action': action,
        'reposition_delta_world_m': [p_req[index] - p_meas[index] for index in range(3)],
        'unavailable_reason': reasons,
    }


def _decide(inputs):
    requested_target = _joint_target(inputs.get('requested_joint_target'))
    measured_target = _joint_target(inputs.get('measured_joint_positions'))
    if requested_target is not None:
        nominal_solved = True
        joint_target = requested_target
        joint_source = 'requested_ik'
    else:
        nominal_solved = None
        if measured_target is not None:
            joint_target = measured_target
            joint_source = 'measured_state'
        else:
            joint_target = None
            joint_source = None
    solved_reason = None if nominal_solved else 'target_unavailable'
    target_reason = None if joint_target is not None else 'target_unavailable'

    p_req, q_req, arm_req = _pose(inputs.get('seat_request'))
    p_meas, q_meas, arm_meas = _pose(inputs.get('measured_pose'))
    if p_req is None or q_req is None or p_meas is None or q_meas is None:
        return _pose_fields('pose_unavailable', solved_reason, target_reason,
                            nominal_solved, joint_target, joint_source)
    if arm_req is not None and arm_meas is not None and arm_req != arm_meas:
        return _pose_fields('arm_mismatch', solved_reason, target_reason,
                            nominal_solved, joint_target, joint_source)
    return _evaluate(p_req, q_req, p_meas, q_meas, arm_req, arm_meas,
                     inputs.get('limits'), nominal_solved, joint_target,
                     joint_source, solved_reason, target_reason)


def run(inputs):
    try:
        return _decide(inputs if isinstance(inputs, dict) else {})
    except Exception:
        return _pose_fields('pose_unavailable', 'target_unavailable',
                            'target_unavailable', None, None, None)
