"""Independent expected output for observation-only post-docking seat verification.

Rigid-pose arithmetic on the public inputs only; never on a candidate output.
"""
import math

AXIS_ORDER = ("position_norm", "seat_depth", "roll", "pitch", "yaw")
LIMIT_KEY = {"position_norm": "position_m", "seat_depth": "seat_depth_m",
             "roll": "orientation_rad", "pitch": "orientation_rad",
             "yaw": "orientation_rad"}


def classify_case(case, api):
    return {"evaluation_status": "quality",
            "reason": "public measured TCP pose, requested seat pose and joint4; "
                      "rigid-pose residual with closed unavailable reasons"}


def _sequence(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    try:
        out = [float(item) for item in items]
    except (TypeError, ValueError):
        return None
    if any(not math.isfinite(item) for item in out):
        return None
    return out


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _arm(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
        if float(value) != float(number):
            return None
    except (TypeError, ValueError):
        return None
    return number


def _unit_quaternion(value):
    quaternion = _sequence(value, 4)
    if quaternion is None:
        return None
    norm = math.sqrt(sum(component * component for component in quaternion))
    if norm == 0.0:
        return None
    return [component / norm for component in quaternion]


def _quat_product(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return [aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw]


def _rotation_vector(q_requested, q_measured):
    relative = _quat_product([q_requested[0], -q_requested[1],
                              -q_requested[2], -q_requested[3]], q_measured)
    norm = math.sqrt(sum(component * component for component in relative))
    if norm == 0.0:
        return None
    relative = [component / norm for component in relative]
    if relative[0] < 0.0:
        relative = [-component for component in relative]
    vector = relative[1:]
    length = math.sqrt(sum(component * component for component in vector))
    angle = 2.0 * math.atan2(length, relative[0])
    if length == 0.0:
        return [0.0, 0.0, 0.0], 0.0
    return [angle * component / length for component in vector], angle


def _approach_axis(quaternion):
    w, x, y, z = quaternion
    return [1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + z * w),
            2.0 * (x * z - y * w)]


def expected_output(case, api):
    inputs = case.inputs
    request = inputs["requested_seat_pose"]
    measured = inputs["measured_tcp_pose"]
    limits = inputs["limits"]
    limit_of = {name: float(limits[LIMIT_KEY[name]]) for name in AXIS_ORDER}

    requested_position = _sequence(request.get("position_m"), 3)
    measured_position = _sequence(measured.get("position_m"), 3)
    requested_quaternion = _unit_quaternion(request.get("quaternion_wxyz"))
    measured_quaternion = _unit_quaternion(measured.get("quaternion_wxyz"))
    requested_arm = _arm(request.get("arm"))
    measured_arm = _arm(measured.get("arm"))
    arm_mismatch = (requested_arm is not None and measured_arm is not None
                    and requested_arm != measured_arm)

    delta = None
    position_residual = None
    seat_depth = None
    rotation = None
    total = None
    position_reason = None
    depth_reason = None
    orientation_reason = None

    if arm_mismatch:
        position_reason = "arm_mismatch"
        depth_reason = "arm_mismatch"
        orientation_reason = "arm_mismatch"
    else:
        if requested_position is None:
            position_reason = "requested_seat_pose_unavailable"
        elif measured_position is None:
            position_reason = "measured_tcp_position_unavailable"
        else:
            delta = [measured_position[i] - requested_position[i]
                     for i in range(3)]
            position_residual = math.sqrt(sum(value * value for value in delta))

        if requested_position is None or requested_quaternion is None:
            depth_reason = "requested_seat_pose_unavailable"
        elif measured_position is None:
            depth_reason = "measured_tcp_position_unavailable"
        else:
            axis = _approach_axis(requested_quaternion)
            seat_depth = sum(delta[i] * axis[i] for i in range(3))

        if requested_quaternion is None:
            orientation_reason = "requested_seat_pose_unavailable"
        elif measured_quaternion is None:
            orientation_reason = "measured_tcp_orientation_unavailable"
        else:
            rotation, total = _rotation_vector(requested_quaternion,
                                               measured_quaternion)

    joint4 = _number(inputs.get("joint4_m"))
    requested_joint4 = _number(inputs.get("requested_joint4_m"))
    joint4_delta = (None if joint4 is None or requested_joint4 is None
                    else joint4 - requested_joint4)
    if joint4 is None:
        joint4_ok = None
        joint4_reason = "joint_state_unavailable"
    else:
        lower, upper = [float(bound) for bound in limits["joint4_range_m"]]
        joint4_ok = lower <= joint4 <= upper
        joint4_reason = None
    requested_joint4_reason = (None if requested_joint4 is not None
                               else "requested_joint4_unavailable")
    if joint4 is None:
        joint4_delta_reason = "joint_state_unavailable"
    elif requested_joint4 is None:
        joint4_delta_reason = "requested_joint4_unavailable"
    else:
        joint4_delta_reason = None

    values = {"position_norm": position_residual,
              "seat_depth": seat_depth,
              "roll": None if rotation is None else rotation[0],
              "pitch": None if rotation is None else rotation[1],
              "yaw": None if rotation is None else rotation[2]}
    available = [(name, values[name]) for name in AXIS_ORDER
                 if values[name] is not None]
    outside = [name for name, value in available
               if abs(value) > limit_of[name]]
    if outside:
        verdict = "not_seated"
    elif len(available) == len(AXIS_ORDER):
        verdict = "seated"
    else:
        verdict = "indeterminate"

    binding = None
    if available:
        best_name = None
        best_value = None
        best_ratio = None
        for name, value in available:
            ratio = abs(value) / limit_of[name]
            if best_ratio is None or ratio > best_ratio:
                best_name, best_value, best_ratio = name, value, ratio
        binding = {
            "axis": best_name,
            "residual": float(best_value),
            "limit": limit_of[best_name],
            "unit": ("m" if best_name in ("position_norm", "seat_depth")
                     else "rad"),
            "signed_margin": limit_of[best_name] - abs(float(best_value))}

    return {
        "verdict": verdict,
        "position_delta_world_m": {
            "x_m": None if delta is None else delta[0],
            "y_m": None if delta is None else delta[1],
            "z_m": None if delta is None else delta[2]},
        "position_residual_m": position_residual,
        "seat_depth_delta_m": seat_depth,
        "orientation_delta_rad": {
            "roll_rad": None if rotation is None else rotation[0],
            "pitch_rad": None if rotation is None else rotation[1],
            "yaw_rad": None if rotation is None else rotation[2],
            "total_rad": total},
        "joint4_m": joint4,
        "requested_joint4_m": requested_joint4,
        "joint4_delta_m": joint4_delta,
        "joint4_limit_ok": joint4_ok,
        "binding": binding,
        "unavailable_reason": {
            "position_residual_m": position_reason,
            "seat_depth_delta_m": depth_reason,
            "orientation_delta_rad": orientation_reason,
            "joint4_m": joint4_reason,
            "requested_joint4_m": requested_joint4_reason,
            "joint4_delta_m": joint4_delta_reason},
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'required': ['verdict', 'position_delta_world_m', 'position_residual_m', 'seat_depth_delta_m', 'orientation_delta_rad', 'joint4_m', 'requested_joint4_m', 'joint4_delta_m', 'joint4_limit_ok', 'binding', 'unavailable_reason'], 'properties': {'verdict': {'enum': ['seated', 'not_seated', 'indeterminate']}, 'position_delta_world_m': {'type': 'object', 'required': ['x_m', 'y_m', 'z_m'], 'properties': {'x_m': {'type': ['number', 'null']}, 'y_m': {'type': ['number', 'null']}, 'z_m': {'type': ['number', 'null']}}, 'additionalProperties': False}, 'position_residual_m': {'type': ['number', 'null']}, 'seat_depth_delta_m': {'type': ['number', 'null']}, 'orientation_delta_rad': {'type': 'object', 'required': ['roll_rad', 'pitch_rad', 'yaw_rad', 'total_rad'], 'properties': {'roll_rad': {'type': ['number', 'null']}, 'pitch_rad': {'type': ['number', 'null']}, 'yaw_rad': {'type': ['number', 'null']}, 'total_rad': {'type': ['number', 'null']}}, 'additionalProperties': False}, 'joint4_m': {'type': ['number', 'null']}, 'requested_joint4_m': {'type': ['number', 'null']}, 'joint4_delta_m': {'type': ['number', 'null']}, 'joint4_limit_ok': {'type': ['boolean', 'null']}, 'binding': {'oneOf': [{'type': 'null'}, {'type': 'object', 'required': ['axis', 'residual', 'limit', 'unit', 'signed_margin'], 'properties': {'axis': {'enum': ['position_norm', 'seat_depth', 'roll', 'pitch', 'yaw']}, 'residual': {'type': 'number'}, 'limit': {'type': 'number'}, 'unit': {'enum': ['m', 'rad']}, 'signed_margin': {'type': 'number'}}, 'additionalProperties': False}]}, 'unavailable_reason': {'type': 'object', 'required': ['position_residual_m', 'seat_depth_delta_m', 'orientation_delta_rad', 'joint4_m', 'requested_joint4_m', 'joint4_delta_m'], 'properties': {'position_residual_m': {'enum': [None, 'arm_mismatch', 'requested_seat_pose_unavailable', 'measured_tcp_position_unavailable']}, 'seat_depth_delta_m': {'enum': [None, 'arm_mismatch', 'requested_seat_pose_unavailable', 'measured_tcp_position_unavailable']}, 'orientation_delta_rad': {'enum': [None, 'arm_mismatch', 'requested_seat_pose_unavailable', 'measured_tcp_orientation_unavailable']}, 'joint4_m': {'enum': [None, 'joint_state_unavailable']}, 'requested_joint4_m': {'enum': [None, 'requested_joint4_unavailable']}, 'joint4_delta_m': {'enum': [None, 'joint_state_unavailable', 'requested_joint4_unavailable']}}, 'additionalProperties': False}}, 'additionalProperties': False}, 'rejection': None}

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
