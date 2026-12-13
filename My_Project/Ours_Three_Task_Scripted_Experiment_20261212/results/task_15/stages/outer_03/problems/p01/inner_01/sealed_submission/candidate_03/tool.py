import math

import numpy as np

APERTURE_LIMIT_M = 0.100
CLAMP_INSET_M = 0.004
HOLD_THRESHOLD_M = 0.030
NO_CHANGE_M = 0.003
NO_CHANGE_DEG = 2.0
DEFAULT_LIFT_M = 0.10
LIFT_TOL_M = 1e-9
DEFAULT_BOUNDS = (0.0, 0.46)

FAILURE_CLASSES = (
    "pregrasp_trajectory_infeasible",
    "approach_blocked",
    "closed_empty",
    "closed_then_lost_in_lift",
    "unknown",
)

# Ordered classification rules: (failure_class, classification_reason, predicate).
# The last entry is the catch-all, so the table always terminates.
CLASSIFICATION_RULES = (
    (
        "pregrasp_trajectory_infeasible",
        "pregrasp_not_reached",
        lambda a: a.get("pregrasp_reached") is False,
    ),
    (
        "approach_blocked",
        "grasp_not_reached_after_pregrasp",
        lambda a: a.get("pregrasp_reached") is True and a.get("grasp_reached") is False,
    ),
    (
        "closed_empty",
        "no_contact_at_close",
        lambda a: (
            a.get("grasp_reached") is True
            and a.get("contact_mode_at_grasp") == "none"
            and a.get("contact_mode_after_lift") in (None, "none")
            and a.get("object_retained") is not True
        ),
    ),
    (
        "closed_then_lost_in_lift",
        "contact_lost_during_lift",
        lambda a: (
            a.get("grasp_reached") is True
            and a.get("contact_mode_at_grasp") in ("unilateral", "bilateral")
            and (
                a.get("object_retained") is False
                or a.get("contact_mode_after_lift") in (None, "none")
            )
        ),
    ),
    (
        "unknown",
        "successful_attempt_reported",
        lambda a: (
            a.get("object_retained") is True
            and a.get("contact_mode_after_lift") in ("unilateral", "bilateral")
        ),
    ),
    ("unknown", "phase_evidence_missing", lambda a: True),
)

# failure_class -> (dz_m along world +Z, pregrasp standoff increase m, closing rotation deg)
CORRECTION_TABLE = {
    "pregrasp_trajectory_infeasible": (0.0, 0.040, 0.0),
    "approach_blocked": (0.020, 0.020, 0.0),
    "closed_empty": (-0.015, 0.0, 0.0),
    "closed_then_lost_in_lift": (-0.010, 0.0, 45.0),
    "unknown": None,
}

REFUSAL_ORDER = (
    "grip_width_exceeds_aperture",
    "attempted_pose_unavailable",
    "malformed_candidate",
    "no_correction_for_class",
    "object_extent_unavailable",
    "failed_class_repeated_unchanged",
    "joint4_travel_exceeded",
)


def _to_float(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isfinite(number):
        return number
    return None


def _as_position(value):
    if isinstance(value, (list, tuple)) and len(value) == 3:
        numbers = [_to_float(item) for item in value]
        if all(item is not None for item in numbers):
            return numbers
    return None


def _as_quaternion(value):
    if isinstance(value, (list, tuple)) and len(value) == 4:
        numbers = [_to_float(item) for item in value]
        if all(item is not None for item in numbers):
            return numbers
    return None


def _pose_parts(value):
    if not isinstance(value, dict):
        return None
    position = _as_position(value.get("position_m"))
    quaternion = _as_quaternion(value.get("quaternion_xyzw"))
    if position is None or quaternion is None:
        return None
    return position, quaternion


def _classify(attempt):
    for failure_class, reason, predicate in CLASSIFICATION_RULES:
        if predicate(attempt):
            return failure_class, reason
    return "unknown", "phase_evidence_missing"


def _aperture(grip_width):
    if grip_width is None or grip_width <= 0.0:
        return "not_evaluated"
    if grip_width > APERTURE_LIMIT_M:
        return "exceeded"
    return "within"


def _percentiles(points):
    """(5th, 98th) numpy linear percentiles of the finite Z coordinates, else None."""
    if not isinstance(points, (list, tuple)):
        return None
    zs = []
    for point in points:
        triple = _as_position(point)
        if triple is not None:
            zs.append(triple[2])
    if len(zs) < 3:
        return None
    values = np.asarray(zs, dtype=float)
    try:
        low = float(np.percentile(values, 5.0, method="linear"))
        high = float(np.percentile(values, 98.0, method="linear"))
    except TypeError:
        low = float(np.percentile(values, 5.0, interpolation="linear"))
        high = float(np.percentile(values, 98.0, interpolation="linear"))
    return low, high


def _clamped_dz(z_grasp, requested_dz, points):
    """(dz_applied, refusal_reason)."""
    if requested_dz == 0.0:
        return 0.0, None
    window = _percentiles(points)
    if window is None:
        return None, "object_extent_unavailable"
    low = window[0] + CLAMP_INSET_M
    high = window[1] - CLAMP_INSET_M
    if low > high:
        return None, "object_extent_unavailable"
    clipped = float(np.clip(np.float64(z_grasp + requested_dz), low, high))
    return clipped - z_grasp, None


def _rotated_quaternion(quaternion, degrees):
    q = [float(v) for v in quaternion]
    magnitude = math.sqrt(sum(v * v for v in q))
    if not math.isfinite(magnitude) or magnitude <= 0.0:
        return q
    x, y, z, w = [v / magnitude for v in q]
    approach = (
        1.0 - 2.0 * (y * y + z * z),
        2.0 * (x * y + w * z),
        2.0 * (x * z - w * y),
    )
    half = math.radians(float(degrees)) / 2.0
    s = math.sin(half)
    c = math.cos(half)
    rx, ry, rz, rw = approach[0] * s, approach[1] * s, approach[2] * s, c
    nx = rw * x + rx * w + ry * z - rz * y
    ny = rw * y - rx * z + ry * w + rz * x
    nz = rw * z + rx * y - ry * x + rz * w
    nw = rw * w - rx * x - ry * y - rz * z
    norm = math.sqrt(nx * nx + ny * ny + nz * nz + nw * nw)
    if not math.isfinite(norm) or norm <= 0.0:
        return [x, y, z, w]
    return [nx / norm, ny / norm, nz / norm, nw / norm]


def _joint4_bounds(raw):
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        low = _to_float(raw[0])
        high = _to_float(raw[1])
        if low is not None and high is not None and low <= high:
            return low, high
    return DEFAULT_BOUNDS


def _calibration_summary(calibration, failure_class, lift_m):
    comparable = [
        entry for entry in calibration
        if isinstance(entry, dict) and entry.get("failure_class") == failure_class
    ]
    used = []
    for entry in comparable:
        rise = _to_float(entry.get("lift_rise_m"))
        distance = _to_float(entry.get("lift_distance_m"))
        if rise is not None and distance is not None and distance > 0.0:
            used.append((rise, distance, _to_float(entry.get("lift_rise_sigma_m"))))

    margin = None
    sigma = None
    margin_reason = None
    sigma_reason = None

    if not comparable:
        margin_reason = "no_comparable_calibration_attempt"
    elif any(_to_float(entry.get("lift_rise_m")) is None for entry in comparable):
        margin_reason = "calibration_rise_missing"
    elif any(
        _to_float(entry.get("lift_distance_m")) is None
        or _to_float(entry.get("lift_distance_m")) <= 0.0
        for entry in comparable
    ):
        margin_reason = "calibration_lift_not_positive"

    sigma_reason = margin_reason

    if margin_reason is None:
        rescaled = []
        for rise, distance, uncertainty in used:
            factor = lift_m / distance
            rescaled.append((rise * factor - HOLD_THRESHOLD_M, None if uncertainty is None else abs(uncertainty) * factor))
        margin = float(np.mean(np.asarray([item[0] for item in rescaled], dtype=float)))
        if any(item[1] is None for item in rescaled):
            sigma_reason = "calibration_sigma_missing"
        elif len(rescaled) == 1:
            sigma_reason = "single_calibration_attempt"
        else:
            squares = np.asarray([item[1] * item[1] for item in rescaled], dtype=float)
            sigma = float(np.sqrt(np.sum(squares)) / len(rescaled))

    modes = sorted(
        set(
            entry.get("failure_class") for entry in calibration
            if isinstance(entry, dict) and entry.get("failure_class") in FAILURE_CLASSES
        )
    )
    return margin, sigma, margin_reason, sigma_reason, len(used), modes


def run(inputs):
    inputs = inputs if isinstance(inputs, dict) else {}
    attempt = inputs.get("attempt") if isinstance(inputs.get("attempt"), dict) else {}
    candidate = inputs.get("candidate") if isinstance(inputs.get("candidate"), dict) else {}
    calibration = inputs.get("calibration")
    if not isinstance(calibration, list):
        calibration = []

    lift_distance_m = _to_float(inputs.get("commanded_lift_m"))
    if lift_distance_m is None or lift_distance_m <= 0.0:
        lift_distance_m = DEFAULT_LIFT_M

    failure_class, classification_reason = _classify(attempt)
    aperture_check = _aperture(_to_float(candidate.get("grip_width_m")))

    requested = CORRECTION_TABLE.get(failure_class)
    if requested is None:
        requested_dz = requested_standoff = requested_rotation = None
    else:
        requested_dz, requested_standoff, requested_rotation = requested
        if failure_class == "closed_then_lost_in_lift":
            unilateral = attempt.get("contact_mode_at_grasp") == "unilateral"
            requested_rotation = 45.0 if unilateral else 0.0

    pregrasp = _pose_parts(candidate.get("pregrasp_pose"))
    grasp = _pose_parts(candidate.get("grasp_pose"))

    # ---- sequential refusal chain C1..C7 (first match refuses)
    reason = None
    if aperture_check == "exceeded":
        reason = REFUSAL_ORDER[0]
    if reason is None and (pregrasp is None or grasp is None):
        reason = REFUSAL_ORDER[1]
    if reason is None:
        separation = math.dist(pregrasp[0], grasp[0])
        if separation <= 1e-9:
            reason = REFUSAL_ORDER[2]
    if reason is None and failure_class == "unknown":
        reason = REFUSAL_ORDER[3]

    dz_applied = None
    if reason is None:
        dz_applied, extent_reason = _clamped_dz(
            grasp[0][2], requested_dz, inputs.get("object_points_m")
        )
        if extent_reason is not None:
            reason = extent_reason

    if reason is None:
        if (
            abs(dz_applied) < NO_CHANGE_M
            and requested_standoff < NO_CHANGE_M
            and requested_rotation < NO_CHANGE_DEG
        ):
            reason = REFUSAL_ORDER[5]

    tcp = _pose_parts(inputs.get("current_tcp"))
    z_tcp = tcp[0][2] if tcp is not None else None
    travel_remaining_m = _to_float(inputs.get("joint4_travel_remaining_m"))
    bound_low, bound_high = _joint4_bounds(inputs.get("joint4_bounds_m"))
    travel_evaluable = (
        travel_remaining_m is not None and bound_low <= travel_remaining_m <= bound_high
    )

    target_z = None
    if reason is None or reason == "joint4_travel_exceeded":
        target_z = grasp[0][2] + dz_applied

    required_rise = None
    if target_z is not None and z_tcp is not None:
        required_rise = target_z + lift_distance_m - z_tcp

    if (
        reason is None
        and required_rise is not None
        and travel_evaluable
        and required_rise > travel_remaining_m + LIFT_TOL_M
    ):
        reason = REFUSAL_ORDER[6]

    corrected_pregrasp = None
    corrected_grasp = None
    offset_z = offset_standoff = offset_rotation = None

    if reason is None:
        offset_z = float(dz_applied)
        offset_standoff = float(requested_standoff)
        offset_rotation = float(requested_rotation)

        grasp_position = [grasp[0][0], grasp[0][1], grasp[0][2] + dz_applied]
        pregrasp_position = [pregrasp[0][0], pregrasp[0][1], pregrasp[0][2] + dz_applied]
        if requested_standoff != 0.0:
            direction = [
                pregrasp[0][0] - grasp[0][0],
                pregrasp[0][1] - grasp[0][1],
                pregrasp[0][2] - grasp[0][2],
            ]
            length = math.sqrt(sum(component * component for component in direction))
            pregrasp_position = [
                pregrasp_position[index] + requested_standoff * direction[index] / length
                for index in range(3)
            ]

        corrected_pregrasp = {
            "position_m": [float(value) for value in pregrasp_position],
            "quaternion_xyzw": _rotated_quaternion(pregrasp[1], requested_rotation),
        }
        corrected_grasp = {
            "position_m": [float(value) for value in grasp_position],
            "quaternion_xyzw": _rotated_quaternion(grasp[1], requested_rotation),
        }

    if required_rise is None or not travel_evaluable:
        joint4_status = "not_evaluated"
    elif required_rise > travel_remaining_m + LIFT_TOL_M:
        joint4_status = "exceeded"
    else:
        joint4_status = "within"

    if target_z is None:
        rise_reason = "no_target_grasp"
    elif z_tcp is None:
        rise_reason = "current_tcp_unavailable"
    else:
        rise_reason = None

    margin, sigma, margin_reason, sigma_reason, used_count, modes = _calibration_summary(
        calibration, failure_class, lift_distance_m
    )

    return {
        "failure_class": failure_class,
        "classification_reason": classification_reason,
        "candidate_index": inputs.get("candidate_index"),
        "aperture_check": aperture_check,
        "correction_status": "refused" if reason is not None else "applied",
        "rejection_reason": reason,
        "offset_world_z_m": offset_z,
        "pregrasp_standoff_increase_m": offset_standoff,
        "closing_axis_rotation_deg": offset_rotation,
        "corrected_pregrasp": corrected_pregrasp,
        "corrected_grasp": corrected_grasp,
        "joint4": {
            "required_joint4_rise_m": required_rise,
            "travel_remaining_m": travel_remaining_m,
            "status": joint4_status,
        },
        "retention_margin_m": margin,
        "retention_margin_sigma_m": sigma,
        "calibration_n": used_count,
        "calibration_failure_modes": modes,
        "unavailable_reason": {
            "retention_margin_m": margin_reason,
            "retention_margin_sigma_m": sigma_reason,
            "required_joint4_rise_m": rise_reason,
        },
    }
