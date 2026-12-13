import math
import numbers

_REASON_KEYS = (
    "datum_offset_m",
    "datum_offset_spread_m",
    "unclamped_joint4_m",
    "required_joint4_m",
    "required_joint4_sigma_m",
    "predicted_vertical_residual_m",
    "joint4_in_range",
)

_TAGS = {
    "requested_seat_height_m": "commanded_request",
    "datum_offset_m": "measured",
    "datum_offset_spread_m": "measured",
    "datum_slope": "model_assumption",
    "unclamped_joint4_m": "model_predicted",
    "required_joint4_m": "model_predicted",
    "required_joint4_sigma_m": "model_predicted",
    "predicted_vertical_residual_m": "model_predicted",
}

_DETAIL = {
    "tcp_pose_unavailable": "No calibration sample carries a finite measured TCP position, so no measured TCP height above the base exists and no datum is formed.",
    "base_pose_unavailable": "A finite measured TCP exists but no sample pairs it with a finite measured base position, so the TCP height above the measured base origin is unknown.",
    "arm_mismatch": "Every sample carrying a finite TCP and base was measured on the other arm; the joint4 datum is never transferred across arms.",
    "datum_unsupported": "No usable measured pair of joint4_m and TCP height above the measured base origin from one arm configuration exists, so no datum value is substituted.",
    "joint4_range": "The measured datum exists, but the requested seat height demands joint4 outside the published travel range; the unclamped demand is reported instead of a clamped target being called a reached seat.",
    "none": "The measured datum supports the requested seat height inside the published joint4 travel range; one bounded absolute move_lift may be issued, after which joint4, TCP and base must be re-read and the datum recomputed.",
}


def _num(value):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _vec3(value):
    if not isinstance(value, (list, tuple)) or len(value) < 3:
        return None
    xs = _num(value[0])
    ys = _num(value[1])
    zs = _num(value[2])
    if xs is None or ys is None or zs is None:
        return None
    return (xs, ys, zs)


def _arm_value(value):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return None
    return int(value)


def _joint_block(value):
    if not isinstance(value, (list, tuple)) or len(value) != 6:
        return None
    angles = []
    for item in value:
        angle = _num(item)
        if angle is None:
            return None
        angles.append(angle)
    return tuple(angles)


def _travel_range(value):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        low = _num(value[0])
        high = _num(value[1])
        if low is not None and high is not None and low < high:
            return low, high
    return 0.0, 0.46


def _unavailable(name, detail, n_total, n_valid, n_used, seat_z):
    reasons = {}
    for key in _REASON_KEYS:
        reasons[key] = name
    return {
        "datum_offset_m": None,
        "datum_offset_spread_m": None,
        "datum_sample_count": n_total,
        "datum_valid_sample_count": n_valid,
        "datum_used_sample_count": n_used,
        "datum_slope": 1.0,
        "slope_source": "assumed_unit_rigid_lift",
        "requested_seat_height_m": seat_z,
        "unclamped_joint4_m": None,
        "required_joint4_m": None,
        "required_joint4_sigma_m": None,
        "predicted_vertical_residual_m": None,
        "joint4_in_range": None,
        "measured_vs_model_verdict": "unavailable",
        "binding_constraint": {
            "name": name,
            "detail": detail,
            "required_value": None,
            "allowed_range_m": None,
            "unit": None,
        },
        "unavailable_reason": reasons,
        "quantity_tags": dict(_TAGS),
    }


def _poses_consistent(joint_sets, limit):
    i = 0
    while i < len(joint_sets):
        j = i + 1
        while j < len(joint_sets):
            first = joint_sets[i]
            second = joint_sets[j]
            worst = 0.0
            for k in range(6):
                gap = abs(first[k] - second[k])
                if gap > worst:
                    worst = gap
            if worst > limit:
                return False
            j += 1
        i += 1
    return True


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    arm = _arm_value(data.get("arm"))
    if arm is None:
        arm = 0

    seat = _vec3(data.get("requested_seat_position_m"))
    seat_z = seat[2] if seat is not None else 0.0

    low, high = _travel_range(data.get("joint4_travel_range_m"))

    raw_samples = data.get("calibration_samples")
    if not isinstance(raw_samples, (list, tuple)):
        raw_samples = []
    samples = []
    for item in raw_samples:
        if isinstance(item, dict):
            samples.append(item)
        else:
            samples.append({})

    n_total = len(samples)
    n_valid = 0
    for item in samples:
        if item.get("validity") == "valid":
            n_valid += 1

    with_tcp = []
    for item in samples:
        tcp = _vec3(item.get("tcp_position_m"))
        if tcp is not None:
            with_tcp.append((item, tcp))

    with_base = []
    for item, tcp in with_tcp:
        base = _vec3(item.get("base_position_m"))
        if base is not None:
            with_base.append((item, tcp, base))

    same_arm = []
    for item, tcp, base in with_base:
        if _arm_value(item.get("arm")) == arm:
            same_arm.append((item, tcp, base))

    if not with_tcp:
        return _unavailable("tcp_pose_unavailable", _DETAIL["tcp_pose_unavailable"], n_total, n_valid, 0, seat_z)
    if not with_base:
        return _unavailable("base_pose_unavailable", _DETAIL["base_pose_unavailable"], n_total, n_valid, 0, seat_z)
    if not same_arm:
        other_arm_present = False
        for item, tcp, base in with_base:
            if _arm_value(item.get("arm")) is not None:
                other_arm_present = True
        if other_arm_present:
            return _unavailable("arm_mismatch", _DETAIL["arm_mismatch"], n_total, n_valid, 0, seat_z)
        return _unavailable("datum_unsupported", _DETAIL["datum_unsupported"], n_total, n_valid, 0, seat_z)

    used = []
    for item, tcp, base in same_arm:
        if item.get("validity") != "valid":
            continue
        joint4 = _num(item.get("joint4_m"))
        if joint4 is None:
            continue
        used.append({
            "tcp_z": tcp[2],
            "base_z": base[2],
            "joint4": joint4,
            "joints": _joint_block(item.get("arm_joints_rad")),
        })

    if not used:
        return _unavailable("datum_unsupported", _DETAIL["datum_unsupported"], n_total, n_valid, 0, seat_z)

    joint_sets = []
    for entry in used:
        if entry["joints"] is not None:
            joint_sets.append(entry["joints"])
    if len(joint_sets) >= 2 and not _poses_consistent(joint_sets, 0.02):
        return _unavailable("datum_unsupported", _DETAIL["datum_unsupported"], n_total, n_valid, 0, seat_z)

    n_used = len(used)
    residuals = []
    for entry in used:
        residuals.append(entry["tcp_z"] - entry["base_z"] - entry["joint4"])

    total_res = 0.0
    total_base = 0.0
    for entry in used:
        total_base += entry["base_z"]
    for value in residuals:
        total_res += value
    offset = total_res / n_used
    mean_base_z = total_base / n_used

    spread = None
    if n_used >= 2:
        acc = 0.0
        for value in residuals:
            diff = value - offset
            acc += diff * diff
        spread = math.sqrt(max(acc / (n_used - 1), 0.0))

    unclamped = seat_z - mean_base_z - offset
    in_range = bool(unclamped >= low and unclamped <= high)

    sigma = None
    if spread is not None and n_used >= 2:
        sigma = spread / math.sqrt(n_used)

    if unclamped < low:
        clamped = low
    elif unclamped > high:
        clamped = high
    else:
        clamped = unclamped
    residual = seat_z - (mean_base_z + offset + clamped)

    reasons = {}
    for key in _REASON_KEYS:
        reasons[key] = None
    if spread is None:
        reasons["datum_offset_spread_m"] = "spread_requires_two_samples"
        reasons["required_joint4_sigma_m"] = "spread_requires_two_samples"

    if in_range:
        name = "none"
        verdict = "in_range_from_measured_datum"
        required = unclamped
    else:
        name = "joint4_range"
        verdict = "out_of_range_from_measured_datum"
        required = None
        reasons["required_joint4_m"] = "out_of_range"

    return {
        "datum_offset_m": offset,
        "datum_offset_spread_m": spread,
        "datum_sample_count": n_total,
        "datum_valid_sample_count": n_valid,
        "datum_used_sample_count": n_used,
        "datum_slope": 1.0,
        "slope_source": "assumed_unit_rigid_lift",
        "requested_seat_height_m": seat_z,
        "unclamped_joint4_m": unclamped,
        "required_joint4_m": required,
        "required_joint4_sigma_m": sigma,
        "predicted_vertical_residual_m": residual,
        "joint4_in_range": in_range,
        "measured_vs_model_verdict": verdict,
        "binding_constraint": {
            "name": name,
            "detail": _DETAIL[name],
            "required_value": unclamped,
            "allowed_range_m": [low, high],
            "unit": "m",
        },
        "unavailable_reason": reasons,
        "quantity_tags": dict(_TAGS),
    }
