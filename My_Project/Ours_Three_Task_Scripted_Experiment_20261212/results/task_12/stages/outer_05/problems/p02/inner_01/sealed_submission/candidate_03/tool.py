import math

_PAD_LOW = 0.0005
_PAD_HIGH = 0.0435
_COSINE_MIN = 0.5
_BASE_MIN = 0.015
_DIRECTION_EPS = 1e-9
_MEAN_ROTATION_EPS = 1e-9
_ZERO_AXIS_EPS = 1e-12
_DEFAULT_POSITION_TOLERANCE = 0.015
_DEFAULT_ORIENTATION_TOLERANCE = 0.08726646259971647


def _vector(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except Exception:
        return None
    if len(items) != size:
        return None
    parsed = []
    for item in items:
        try:
            number = float(item)
        except Exception:
            return None
        if not math.isfinite(number):
            return None
        parsed.append(number)
    return parsed


def _length(values):
    total = 0.0
    for value in values:
        total += value * value
    return math.sqrt(total)


def _unit_quat(value):
    parsed = _vector(value, 4)
    if parsed is None:
        return None
    length = _length(parsed)
    if length <= 0.0:
        return None
    return [component / length for component in parsed]


def _product(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ]


def _conjugate(q):
    return [-q[0], -q[1], -q[2], q[3]]


def _canonical(q):
    if q[3] < 0.0:
        return [-component for component in q]
    return list(q)


def _theta(q):
    return 2.0 * math.atan2(_length(q[:3]), q[3])


def _cascade(entries):
    for reason, condition in entries:
        if condition:
            return reason
    return None


def _pads_strictly_inside(angles):
    if angles is None:
        return False
    for angle in angles:
        if not (_PAD_LOW < angle < _PAD_HIGH):
            return False
    return True


def _cosine(left, right):
    left_length = _length(left)
    right_length = _length(right)
    if left_length <= _DIRECTION_EPS or right_length <= _DIRECTION_EPS:
        return 1.0
    return sum(a * b for a, b in zip(left, right)) / (left_length * right_length)


def _records(legs):
    records = []
    for leg in legs:
        measured_position = _vector(leg.get("measured_after_position_m"), 3)
        commanded_position = _vector(leg.get("commanded_position_m"), 3)
        measured_rotation = _unit_quat(leg.get("measured_after_quaternion_xyzw"))
        commanded_rotation = _unit_quat(leg.get("commanded_quaternion_xyzw"))
        residual = None
        if measured_position is not None and commanded_position is not None:
            residual = [measured_position[k] - commanded_position[k] for k in range(3)]
        delta = None
        if measured_rotation is not None and commanded_rotation is not None:
            unit = _unit_quat(_product(measured_rotation, _conjugate(commanded_rotation)))
            if unit is not None:
                delta = _canonical(unit)
        records.append(
            {
                "commanded_position": commanded_position,
                "measured_position": measured_position,
                "commanded_rotation": commanded_rotation,
                "measured_rotation": measured_rotation,
                "residual": residual,
                "residual_length": _length(residual) if residual is not None else None,
                "delta": delta,
                "delta_angle": _theta(delta) if delta is not None else None,
                "pads": _vector(leg.get("finger_joint_angles_rad"), 2),
                "gripper": leg.get("gripper_command"),
                "ik": leg.get("ik_target_available"),
            }
        )
    return records


def _classify(records, tolerance_position, tolerance_orientation):
    total = len(records)
    position_records = [rec for rec in records if rec["residual"] is not None]
    orientation_records = [rec for rec in records if rec["delta"] is not None]
    if total == 0:
        return "unknown", "no_legs"
    if records[-1]["ik"] is False:
        return "pose_infeasible", "ik_solver_no_target"
    if not position_records:
        if any(rec["measured_position"] is not None for rec in records):
            return "unknown", "nonfinite_commanded_goal"
        return "unknown", "no_measured_leg"
    last = position_records[-1]
    last_angle = orientation_records[-1]["delta_angle"] if orientation_records else None
    if last["residual_length"] <= tolerance_position and last_angle is None:
        return "unknown", "orientation_unmeasured"
    if last["residual_length"] <= tolerance_position and last_angle <= tolerance_orientation:
        return "reached", "within_tolerance"
    if last["residual_length"] <= tolerance_position:
        return "tracking_shortfall", "orientation_dominant"
    if len(position_records) == 1:
        return "unknown", "insufficient_legs"
    previous = position_records[-2]
    cosine = _cosine(last["residual"], previous["residual"])
    pads_inside = (
        records[-1]["gripper"] == "closed"
        and _pads_strictly_inside(last["pads"])
        and _pads_strictly_inside(previous["pads"])
    )
    if (
        pads_inside
        and last["residual_length"] > tolerance_position
        and previous["residual_length"] > tolerance_position
        and cosine >= _COSINE_MIN
    ):
        return "contact_blocked", "pad_contact_inside_stroke"
    if previous["residual_length"] > tolerance_position and cosine >= _COSINE_MIN:
        return "tracking_shortfall", "repeated_directional_shortfall"
    return "tracking_shortfall", "inconsistent_shortfall"


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    raw_legs = data.get("legs")
    try:
        raw_legs = list(raw_legs)
    except Exception:
        raw_legs = []
    legs = [leg if isinstance(leg, dict) else {} for leg in raw_legs]
    tolerance_position = _vector([data.get("position_tolerance_m")], 1)
    tolerance_position = (
        tolerance_position[0] if tolerance_position is not None else _DEFAULT_POSITION_TOLERANCE
    )
    tolerance_orientation = _vector([data.get("orientation_tolerance_rad")], 1)
    tolerance_orientation = (
        tolerance_orientation[0] if tolerance_orientation is not None else _DEFAULT_ORIENTATION_TOLERANCE
    )

    records = _records(legs)
    position_records = [rec for rec in records if rec["residual"] is not None]
    rotation_records = [rec for rec in records if rec["delta"] is not None]
    measured_positions = sum(1 for rec in records if rec["measured_position"] is not None)
    measured_rotations = sum(1 for rec in records if rec["measured_rotation"] is not None)

    position_reason = _cascade(
        [
            ("no_legs", len(records) == 0),
            ("no_measured_leg", measured_positions == 0),
            ("nonfinite_commanded_goal", not position_records),
        ]
    )

    last_position_xyz = None
    last_position_length = None
    mean_position_xyz = None
    position_scatter = None
    base_translation = None
    corrected_position = None
    corrected_position_reason = position_reason

    if position_records:
        count = len(position_records)
        last_residual = position_records[-1]["residual"]
        last_position_xyz = list(last_residual)
        last_position_length = _length(last_residual)
        mean_position_xyz = [
            sum(rec["residual"][k] for rec in position_records) / count for k in range(3)
        ]
        if count >= 2:
            squared = 0.0
            for rec in position_records:
                deviation = [rec["residual"][k] - mean_position_xyz[k] for k in range(3)]
                squared += _length(deviation) ** 2
            position_scatter = math.sqrt(squared / count)
        if math.hypot(mean_position_xyz[0], mean_position_xyz[1]) >= _BASE_MIN:
            base_translation = [-mean_position_xyz[0], -mean_position_xyz[1], 0.0]
        else:
            base_translation = [0.0, 0.0, 0.0]
        reference = records[-1]["commanded_position"]
        if reference is None:
            corrected_position_reason = "nonfinite_commanded_goal"
        else:
            corrected_position = [reference[k] - mean_position_xyz[k] for k in range(3)]

    summed = None
    if rotation_records:
        summed = [sum(rec["delta"][k] for rec in rotation_records) for k in range(4)]

    orientation_reason = _cascade(
        [
            ("no_legs", len(records) == 0),
            ("quaternion_missing", measured_rotations == 0),
            ("nonfinite_commanded_goal", not rotation_records),
            ("mean_rotation_undefined", summed is not None and _length(summed) <= _MEAN_ROTATION_EPS),
        ]
    )

    last_orientation = None
    mean_orientation_angle = None
    mean_orientation_axis = None
    orientation_scatter = None
    corrected_quaternion = None
    axis_reason = orientation_reason
    corrected_quaternion_reason = orientation_reason
    predicted_orientation_reason = orientation_reason

    if orientation_reason is None:
        mean_delta = _canonical(_unit_quat(summed))
        mean_orientation_angle = _theta(mean_delta)
        last_orientation = rotation_records[-1]["delta_angle"]
        axis_length = _length(mean_delta[:3])
        if mean_orientation_angle > _ZERO_AXIS_EPS:
            mean_orientation_axis = [
                mean_delta[0] / axis_length,
                mean_delta[1] / axis_length,
                mean_delta[2] / axis_length,
            ]
        else:
            axis_reason = "axis_undefined_zero_rotation"
        if len(rotation_records) >= 2:
            squared = 0.0
            for rec in rotation_records:
                squared += (rec["delta_angle"] - mean_orientation_angle) ** 2
            orientation_scatter = math.sqrt(squared / len(rotation_records))
        else:
            predicted_orientation_reason = "insufficient_orientation"
        reference = records[-1]["commanded_rotation"]
        if reference is None:
            corrected_quaternion_reason = "nonfinite_commanded_goal"
        else:
            corrected_quaternion = _canonical(_unit_quat(_product(_conjugate(mean_delta), reference)))

    predicted_position_reason = position_reason
    if position_reason is None and len(position_records) == 1:
        predicted_position_reason = "insufficient_legs"

    classification, classification_reason = _classify(
        records, tolerance_position, tolerance_orientation
    )
    if classification == "reached":
        action = "close_gripper"
    elif classification == "pose_infeasible":
        action = "replan_ik"
    elif classification == "contact_blocked":
        action = "stop_and_verify"
    elif classification == "tracking_shortfall":
        if base_translation is not None and _length(base_translation) >= _BASE_MIN:
            action = "move_base"
        else:
            action = "retry_corrected_goal"
    else:
        action = "collect_more_legs"

    return {
        "classification": classification,
        "classification_reason": classification_reason,
        "legs_commanded": len(records),
        "legs_measured": measured_positions,
        "last_position_residual_xyz_m": last_position_xyz,
        "last_position_residual_m": last_position_length,
        "last_orientation_residual_rad": last_orientation,
        "mean_position_residual_xyz_m": mean_position_xyz,
        "mean_orientation_error_rad": mean_orientation_angle,
        "mean_orientation_axis_unit": mean_orientation_axis,
        "corrected_goal_position_m": corrected_position,
        "corrected_goal_quaternion_xyzw": corrected_quaternion,
        "predicted_position_residual_m": position_scatter,
        "predicted_orientation_residual_rad": orientation_scatter,
        "suggested_base_translation_m": base_translation,
        "recommended_action": action,
        "unavailable_reason": {
            "last_position_residual_xyz_m": position_reason,
            "last_position_residual_m": position_reason,
            "mean_position_residual_xyz_m": position_reason,
            "suggested_base_translation_m": position_reason,
            "corrected_goal_position_m": corrected_position_reason,
            "predicted_position_residual_m": predicted_position_reason,
            "last_orientation_residual_rad": orientation_reason,
            "mean_orientation_error_rad": orientation_reason,
            "mean_orientation_axis_unit": axis_reason,
            "corrected_goal_quaternion_xyzw": corrected_quaternion_reason,
            "predicted_orientation_residual_rad": predicted_orientation_reason,
        },
    }
