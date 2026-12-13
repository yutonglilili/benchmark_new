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
    out = []
    for item in items:
        try:
            number = float(item)
        except Exception:
            return None
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _length(values):
    total = 0.0
    for value in values:
        total += value * value
    return math.sqrt(total)


def _quaternion_product(left, right):
    lx, ly, lz, lw = left
    rx, ry, rz, rw = right
    return [
        lw * rx + lx * rw + ly * rz - lz * ry,
        lw * ry - lx * rz + ly * rw + lz * rx,
        lw * rz + lx * ry - ly * rx + lz * rw,
        lw * rw - lx * rx - ly * ry - lz * rz,
    ]


def _quaternion_unit(value):
    if value is None:
        return None
    length = _length(value)
    if length <= 0.0:
        return None
    return [component / length for component in value]


def _quaternion_sign(value):
    if value[3] < 0.0:
        return [-component for component in value]
    return list(value)


def _quaternion_conjugate(value):
    return [-value[0], -value[1], -value[2], value[3]]


def _quaternion_angle(value):
    return 2.0 * math.atan2(_length(value[:3]), value[3])


def _pads_strictly_inside(leg):
    angles = _vector(leg.get("finger_joint_angles_rad"), 2)
    if angles is None:
        return False
    for angle in angles:
        if not (_PAD_LOW < angle < _PAD_HIGH):
            return False
    return True


def _scalar_or(value, default):
    parsed = _vector([value], 1)
    return parsed[0] if parsed is not None else default


def _cosine(left, right):
    left_length = _length(left)
    right_length = _length(right)
    if left_length <= _DIRECTION_EPS or right_length <= _DIRECTION_EPS:
        return 1.0
    return sum(a * b for a, b in zip(left, right)) / (left_length * right_length)


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    raw_legs = data.get("legs")
    try:
        raw_legs = list(raw_legs)
    except Exception:
        raw_legs = []
    legs = [leg if isinstance(leg, dict) else {} for leg in raw_legs]
    total_legs = len(legs)
    tolerance_position = _scalar_or(data.get("position_tolerance_m"), _DEFAULT_POSITION_TOLERANCE)
    tolerance_orientation = _scalar_or(data.get("orientation_tolerance_rad"), _DEFAULT_ORIENTATION_TOLERANCE)

    residuals = []
    residual_legs = []
    deltas = []
    delta_angles = []
    measured_count = 0
    any_measured_position = False
    any_measured_rotation = False

    for leg in legs:
        measured_position = _vector(leg.get("measured_after_position_m"), 3)
        commanded_position = _vector(leg.get("commanded_position_m"), 3)
        if measured_position is not None:
            measured_count += 1
            any_measured_position = True
        if measured_position is not None and commanded_position is not None:
            residuals.append([measured_position[k] - commanded_position[k] for k in range(3)])
            residual_legs.append(leg)
        measured_rotation = _quaternion_unit(_vector(leg.get("measured_after_quaternion_xyzw"), 4))
        if measured_rotation is not None:
            any_measured_rotation = True
        commanded_rotation = _quaternion_unit(_vector(leg.get("commanded_quaternion_xyzw"), 4))
        if measured_rotation is not None and commanded_rotation is not None:
            delta = _quaternion_product(measured_rotation, _quaternion_conjugate(commanded_rotation))
            delta = _quaternion_sign(_quaternion_unit(delta))
            deltas.append(delta)
            delta_angles.append(_quaternion_angle(delta))

    if total_legs == 0:
        position_reason = "no_legs"
    elif not any_measured_position:
        position_reason = "no_measured_leg"
    elif not residuals:
        position_reason = "nonfinite_commanded_goal"
    else:
        position_reason = None

    last_position_xyz = None
    last_position_length = None
    mean_position_xyz = None
    position_scatter = None
    base_translation = None
    corrected_position = None
    corrected_position_reason = position_reason

    if residuals:
        count = len(residuals)
        last_position_xyz = list(residuals[-1])
        last_position_length = _length(residuals[-1])
        mean_position_xyz = [sum(residual[k] for residual in residuals) / count for k in range(3)]
        if count >= 2:
            squared = 0.0
            for residual in residuals:
                deviation = [residual[k] - mean_position_xyz[k] for k in range(3)]
                squared += _length(deviation) ** 2
            position_scatter = math.sqrt(squared / count)
        if math.hypot(mean_position_xyz[0], mean_position_xyz[1]) >= _BASE_MIN:
            base_translation = [-mean_position_xyz[0], -mean_position_xyz[1], 0.0]
        else:
            base_translation = [0.0, 0.0, 0.0]
        reference_position = _vector(legs[-1].get("commanded_position_m"), 3)
        if reference_position is None:
            corrected_position_reason = "nonfinite_commanded_goal"
        else:
            corrected_position = [reference_position[k] - mean_position_xyz[k] for k in range(3)]

    if total_legs == 0:
        orientation_reason = "no_legs"
    elif not any_measured_rotation:
        orientation_reason = "quaternion_missing"
    elif not deltas:
        orientation_reason = "nonfinite_commanded_goal"
    else:
        summed = [sum(delta[k] for delta in deltas) for k in range(4)]
        if _length(summed) <= _MEAN_ROTATION_EPS:
            orientation_reason = "mean_rotation_undefined"
        else:
            orientation_reason = None

    last_orientation = None
    mean_orientation_angle = None
    mean_orientation_axis = None
    orientation_scatter = None
    corrected_quaternion = None

    if orientation_reason is None:
        summed = [sum(delta[k] for delta in deltas) for k in range(4)]
        mean_delta = _quaternion_sign(_quaternion_unit(summed))
        mean_orientation_angle = _quaternion_angle(mean_delta)
        axis_length = _length(mean_delta[:3])
        if mean_orientation_angle > _ZERO_AXIS_EPS:
            mean_orientation_axis = [
                mean_delta[0] / axis_length,
                mean_delta[1] / axis_length,
                mean_delta[2] / axis_length,
            ]
        last_orientation = delta_angles[-1]
        if len(delta_angles) >= 2:
            squared = 0.0
            for angle in delta_angles:
                squared += (angle - mean_orientation_angle) ** 2
            orientation_scatter = math.sqrt(squared / len(delta_angles))
        reference_rotation = _quaternion_unit(_vector(legs[-1].get("commanded_quaternion_xyzw"), 4))
        if reference_rotation is not None:
            corrected = _quaternion_product(_quaternion_conjugate(mean_delta), reference_rotation)
            corrected_quaternion = _quaternion_sign(_quaternion_unit(corrected))

    unavailable = {
        "last_position_residual_xyz_m": position_reason,
        "last_position_residual_m": position_reason,
        "mean_position_residual_xyz_m": position_reason,
        "suggested_base_translation_m": position_reason,
        "corrected_goal_position_m": corrected_position_reason,
        "predicted_position_residual_m": (
            "insufficient_legs" if (position_reason is None and len(residuals) == 1) else position_reason
        ),
        "last_orientation_residual_rad": orientation_reason,
        "mean_orientation_error_rad": orientation_reason,
        "mean_orientation_axis_unit": (
            "axis_undefined_zero_rotation"
            if (orientation_reason is None and mean_orientation_axis is None)
            else orientation_reason
        ),
        "corrected_goal_quaternion_xyzw": (
            "nonfinite_commanded_goal"
            if (orientation_reason is None and corrected_quaternion is None)
            else orientation_reason
        ),
        "predicted_orientation_residual_rad": (
            "insufficient_orientation"
            if (orientation_reason is None and len(deltas) == 1)
            else orientation_reason
        ),
    }

    if total_legs == 0:
        classification, classification_reason = "unknown", "no_legs"
    elif legs[-1].get("ik_target_available") is False:
        classification, classification_reason = "pose_infeasible", "ik_solver_no_target"
    elif not residuals:
        if any_measured_position:
            classification, classification_reason = "unknown", "nonfinite_commanded_goal"
        else:
            classification, classification_reason = "unknown", "no_measured_leg"
    else:
        last_length = _length(residuals[-1])
        last_angle = delta_angles[-1] if delta_angles else None
        if last_length <= tolerance_position and last_angle is None:
            classification, classification_reason = "unknown", "orientation_unmeasured"
        elif last_length <= tolerance_position and last_angle <= tolerance_orientation:
            classification, classification_reason = "reached", "within_tolerance"
        elif last_length <= tolerance_position:
            classification, classification_reason = "tracking_shortfall", "orientation_dominant"
        elif len(residuals) == 1:
            classification, classification_reason = "unknown", "insufficient_legs"
        else:
            previous_length = _length(residuals[-2])
            cosine = _cosine(residuals[-1], residuals[-2])
            pads_inside = (
                legs[-1].get("gripper_command") == "closed"
                and _pads_strictly_inside(residual_legs[-1])
                and _pads_strictly_inside(residual_legs[-2])
            )
            if (
                pads_inside
                and last_length > tolerance_position
                and previous_length > tolerance_position
                and cosine >= _COSINE_MIN
            ):
                classification, classification_reason = "contact_blocked", "pad_contact_inside_stroke"
            elif previous_length > tolerance_position and cosine >= _COSINE_MIN:
                classification, classification_reason = "tracking_shortfall", "repeated_directional_shortfall"
            else:
                classification, classification_reason = "tracking_shortfall", "inconsistent_shortfall"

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
        "legs_commanded": total_legs,
        "legs_measured": measured_count,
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
        "unavailable_reason": unavailable,
    }
