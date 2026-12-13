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

# (dz_m along world +Z, pregrasp standoff increase m, closing-axis rotation deg)
CORRECTION_TABLE = {
    "pregrasp_trajectory_infeasible": (0.0, 0.040, 0.0),
    "approach_blocked": (0.020, 0.020, 0.0),
    "closed_empty": (-0.015, 0.0, 0.0),
    "closed_then_lost_in_lift": (-0.010, 0.0, 45.0),
    "unknown": None,
}


def _num(value):
    """Finite float or None; null/bool/garbage never become 0.0."""
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _triple(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    vals = [_num(v) for v in value]
    if any(v is None for v in vals):
        return None
    return vals


def _quad(value):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    vals = [_num(v) for v in value]
    if any(v is None for v in vals):
        return None
    return vals


def _pose(value):
    if not isinstance(value, dict):
        return None
    pos = _triple(value.get("position_m"))
    quat = _quad(value.get("quaternion_xyzw"))
    if pos is None or quat is None:
        return None
    return (pos, quat)


def _classify(attempt):
    pre = attempt.get("pregrasp_reached")
    grasp = attempt.get("grasp_reached")
    contact_at = attempt.get("contact_mode_at_grasp")
    contact_after = attempt.get("contact_mode_after_lift")
    retained = attempt.get("object_retained")

    if pre is False:
        return ("pregrasp_trajectory_infeasible", "pregrasp_not_reached")
    if pre is True and grasp is False:
        return ("approach_blocked", "grasp_not_reached_after_pregrasp")
    if (
        grasp is True
        and contact_at == "none"
        and contact_after in (None, "none")
        and retained is not True
    ):
        return ("closed_empty", "no_contact_at_close")
    if (
        grasp is True
        and contact_at in ("unilateral", "bilateral")
        and (retained is False or contact_after in (None, "none"))
    ):
        return ("closed_then_lost_in_lift", "contact_lost_during_lift")
    if retained is True and contact_after in ("unilateral", "bilateral"):
        return ("unknown", "successful_attempt_reported")
    return ("unknown", "phase_evidence_missing")


def _z_window(points):
    """(z_p5 + inset, z_p98 - inset) or None when the clamp window is empty."""
    if not isinstance(points, (list, tuple)):
        return None
    zs = []
    for point in points:
        triple = _triple(point)
        if triple is not None:
            zs.append(triple[2])
    if len(zs) < 3:
        return None
    arr = np.asarray(zs, dtype=float)
    try:
        p5 = float(np.percentile(arr, 5.0, method="linear"))
        p98 = float(np.percentile(arr, 98.0, method="linear"))
    except TypeError:  # numpy < 1.22 keyword spelling
        p5 = float(np.percentile(arr, 5.0, interpolation="linear"))
        p98 = float(np.percentile(arr, 98.0, interpolation="linear"))
    lo = p5 + CLAMP_INSET_M
    hi = p98 - CLAMP_INSET_M
    if lo > hi:
        return None
    return (lo, hi)


def _rotate_about_tcp_x(quat, deg):
    """Normalize the XYZW quaternion, then rotate it by deg about its own TCP +X axis."""
    q = [float(v) for v in quat]
    norm = math.sqrt(sum(v * v for v in q))
    if not math.isfinite(norm) or norm <= 0.0:
        return q
    x, y, z, w = [v / norm for v in q]
    axis = [
        1.0 - 2.0 * (y * y + z * z),
        2.0 * (x * y + w * z),
        2.0 * (x * z - w * y),
    ]
    half = math.radians(float(deg)) * 0.5
    s = math.sin(half)
    c = math.cos(half)
    dx, dy, dz, dw = axis[0] * s, axis[1] * s, axis[2] * s, c
    nx = dw * x + dx * w + dy * z - dz * y
    ny = dw * y - dx * z + dy * w + dz * x
    nz = dw * z + dx * y - dy * x + dz * w
    nw = dw * w - dx * x - dy * y - dz * z
    nn = math.sqrt(nx * nx + ny * ny + nz * nz + nw * nw)
    if not math.isfinite(nn) or nn <= 0.0:
        return [x, y, z, w]
    return [nx / nn, ny / nn, nz / nn, nw / nn]


def run(inputs):
    inputs = inputs if isinstance(inputs, dict) else {}
    attempt = inputs.get("attempt") if isinstance(inputs.get("attempt"), dict) else {}
    candidate = inputs.get("candidate") if isinstance(inputs.get("candidate"), dict) else {}
    calibration = inputs.get("calibration")
    if not isinstance(calibration, list):
        calibration = []

    lift_m = _num(inputs.get("commanded_lift_m"))
    if lift_m is None or lift_m <= 0.0:
        lift_m = DEFAULT_LIFT_M

    failure_class, classification_reason = _classify(attempt)

    grip_m = _num(candidate.get("grip_width_m"))
    if grip_m is None or grip_m <= 0.0:
        aperture_check = "not_evaluated"
    elif grip_m > APERTURE_LIMIT_M:
        aperture_check = "exceeded"
    else:
        aperture_check = "within"

    requested = CORRECTION_TABLE.get(failure_class)
    req_dz = req_standoff = req_rot = None
    if requested is not None:
        req_dz, req_standoff, req_rot = requested
        if failure_class == "closed_then_lost_in_lift" and attempt.get("contact_mode_at_grasp") != "unilateral":
            req_rot = 0.0

    preg = _pose(candidate.get("pregrasp_pose"))
    grasp = _pose(candidate.get("grasp_pose"))

    rejection = None
    z_grasp = None
    dz_applied = None
    window = None

    # C1
    if aperture_check == "exceeded":
        rejection = "grip_width_exceeds_aperture"
    # C2
    if rejection is None and (preg is None or grasp is None):
        rejection = "attempted_pose_unavailable"
    # C3
    if rejection is None:
        seg = math.sqrt(sum((preg[0][i] - grasp[0][i]) ** 2 for i in range(3)))
        if seg <= 1e-9:
            rejection = "malformed_candidate"
    # C4
    if rejection is None and failure_class == "unknown":
        rejection = "no_correction_for_class"
    # C5
    if rejection is None and req_dz != 0.0:
        window = _z_window(inputs.get("object_points_m"))
        if window is None:
            rejection = "object_extent_unavailable"
    # dz_applied + C6
    if rejection is None:
        z_grasp = grasp[0][2]
        dz_applied = 0.0
        if req_dz != 0.0:
            dz_applied = min(max(z_grasp + req_dz, window[0]), window[1]) - z_grasp
        if (
            abs(dz_applied) < NO_CHANGE_M
            and req_standoff < NO_CHANGE_M
            and req_rot < NO_CHANGE_DEG
        ):
            rejection = "failed_class_repeated_unchanged"

    tcp_pose = _pose(inputs.get("current_tcp"))
    z_tcp = tcp_pose[0][2] if tcp_pose is not None else None

    travel_m = _num(inputs.get("joint4_travel_remaining_m"))
    bounds = inputs.get("joint4_bounds_m")
    b_lo = b_hi = None
    if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
        b_lo = _num(bounds[0])
        b_hi = _num(bounds[1])
    if b_lo is None or b_hi is None or b_lo > b_hi:
        b_lo, b_hi = DEFAULT_BOUNDS
    travel_ok = travel_m is not None and b_lo <= travel_m <= b_hi

    target_z = None
    if rejection is None or rejection == "joint4_travel_exceeded":
        target_z = z_grasp + dz_applied

    rise = None
    if target_z is not None and z_tcp is not None:
        rise = target_z + lift_m - z_tcp

    # C7
    if rejection is None and rise is not None and travel_ok and rise > travel_m + LIFT_TOL_M:
        rejection = "joint4_travel_exceeded"

    corrected_pregrasp = None
    corrected_grasp = None
    offset_z = offset_standoff = offset_rot = None
    if rejection is None:
        offset_z = float(dz_applied)
        offset_standoff = float(req_standoff)
        offset_rot = float(req_rot)
        p_pre, q_pre = preg
        p_gr, q_gr = grasp
        new_gr_pos = [p_gr[0], p_gr[1], p_gr[2] + dz_applied]
        new_pre_pos = [p_pre[0], p_pre[1], p_pre[2] + dz_applied]
        if req_standoff != 0.0:
            d = [p_pre[i] - p_gr[i] for i in range(3)]
            norm = math.sqrt(sum(c * c for c in d))
            new_pre_pos = [new_pre_pos[i] + req_standoff * (d[i] / norm) for i in range(3)]
        corrected_pregrasp = {
            "position_m": [float(v) for v in new_pre_pos],
            "quaternion_xyzw": _rotate_about_tcp_x(q_pre, req_rot),
        }
        corrected_grasp = {
            "position_m": [float(v) for v in new_gr_pos],
            "quaternion_xyzw": _rotate_about_tcp_x(q_gr, req_rot),
        }

    if rise is None or not travel_ok:
        j4_status = "not_evaluated"
    elif rise > travel_m + LIFT_TOL_M:
        j4_status = "exceeded"
    else:
        j4_status = "within"

    if target_z is None:
        rise_reason = "no_target_grasp"
    elif z_tcp is None:
        rise_reason = "current_tcp_unavailable"
    else:
        rise_reason = None

    comparable = [
        entry for entry in calibration
        if isinstance(entry, dict) and entry.get("failure_class") == failure_class
    ]
    used = []
    for entry in comparable:
        r = _num(entry.get("lift_rise_m"))
        d = _num(entry.get("lift_distance_m"))
        if r is not None and d is not None and d > 0.0:
            used.append((r, d, _num(entry.get("lift_rise_sigma_m"))))

    margin = None
    sigma = None
    margin_reason = None
    sigma_reason = None
    if not comparable:
        margin_reason = "no_comparable_calibration_attempt"
        sigma_reason = "no_comparable_calibration_attempt"
    elif any(_num(e.get("lift_rise_m")) is None for e in comparable):
        margin_reason = "calibration_rise_missing"
        sigma_reason = "calibration_rise_missing"
    elif any(
        _num(e.get("lift_distance_m")) is None or _num(e.get("lift_distance_m")) <= 0.0
        for e in comparable
    ):
        margin_reason = "calibration_lift_not_positive"
        sigma_reason = "calibration_lift_not_positive"
    else:
        scaled = []
        for r, d, s in used:
            scale = lift_m / d
            scaled.append((r * scale - HOLD_THRESHOLD_M, None if s is None else abs(s) * scale))
        margin = sum(item[0] for item in scaled) / len(scaled)
        if any(item[1] is None for item in scaled):
            sigma_reason = "calibration_sigma_missing"
        elif len(scaled) == 1:
            sigma_reason = "single_calibration_attempt"
        else:
            sigma = math.sqrt(sum(item[1] * item[1] for item in scaled)) / len(scaled)

    modes = sorted(
        set(
            entry.get("failure_class") for entry in calibration
            if isinstance(entry, dict) and entry.get("failure_class") in FAILURE_CLASSES
        )
    )

    return {
        "failure_class": failure_class,
        "classification_reason": classification_reason,
        "candidate_index": inputs.get("candidate_index"),
        "aperture_check": aperture_check,
        "correction_status": "refused" if rejection is not None else "applied",
        "rejection_reason": rejection,
        "offset_world_z_m": offset_z,
        "pregrasp_standoff_increase_m": offset_standoff,
        "closing_axis_rotation_deg": offset_rot,
        "corrected_pregrasp": corrected_pregrasp,
        "corrected_grasp": corrected_grasp,
        "joint4": {
            "required_joint4_rise_m": rise,
            "travel_remaining_m": travel_m,
            "status": j4_status,
        },
        "retention_margin_m": margin,
        "retention_margin_sigma_m": sigma,
        "calibration_n": len(used),
        "calibration_failure_modes": modes,
        "unavailable_reason": {
            "retention_margin_m": margin_reason,
            "retention_margin_sigma_m": sigma_reason,
            "required_joint4_rise_m": rise_reason,
        },
    }
