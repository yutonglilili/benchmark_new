import math
import numbers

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

_QUANTITIES = [
    "datum_offset_m",
    "datum_offset_spread_m",
    "unclamped_joint4_m",
    "required_joint4_m",
    "required_joint4_sigma_m",
    "predicted_vertical_residual_m",
    "joint4_in_range",
]

_TEXT = {
    "tcp_pose_unavailable": "No calibration sample supplies a finite measured TCP position, so the measured TCP height above the base origin cannot be formed and the datum stays undefined.",
    "base_pose_unavailable": "A finite measured TCP exists but the measured base origin is absent from every such sample, so the TCP height above the base origin is unmeasured.",
    "arm_mismatch": "All finite TCP/base samples come from the other arm; a joint4 datum is arm specific and is therefore refused rather than substituted.",
    "datum_unsupported": "No usable same-arm measured pair of joint4_m and TCP height above the measured base origin at one arm configuration exists, so no datum value is invented.",
    "joint4_range": "A measured datum exists but the requested seat height requires a joint4 demand outside the published travel range; the unclamped demand is reported and no clamped move is presented as a reached seat.",
    "none": "The measured datum places the requested seat height inside the published joint4 travel range; exactly one bounded absolute move_lift is worth issuing, followed by fresh joint4, TCP and base reads before any further lift or base step.",
}


def _f(value):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _p3(value):
    if not isinstance(value, (list, tuple)) or len(value) < 3:
        return None
    xs = _f(value[0])
    ys = _f(value[1])
    zs = _f(value[2])
    if xs is None or ys is None or zs is None:
        return None
    return (xs, ys, zs)


def _ai(value):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return None
    return int(value)


def _j6(value):
    if not isinstance(value, (list, tuple)) or len(value) != 6:
        return None
    block = []
    for item in value:
        angle = _f(item)
        if angle is None:
            return None
        block.append(angle)
    return block


def _nulls(reason, n_total, n_valid, n_used, seat_z):
    keyed = dict.fromkeys(_QUANTITIES, reason)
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
            "name": reason,
            "detail": _TEXT[reason],
            "required_value": None,
            "allowed_range_m": None,
            "unit": None,
        },
        "unavailable_reason": keyed,
        "quantity_tags": dict(_TAGS),
    }


def _mixed_arm_poses(blocks, limit=0.02):
    if len(blocks) < 2:
        return False
    index = 0
    while index < len(blocks):
        other = index + 1
        while other < len(blocks):
            gap = 0.0
            joint = 0
            while joint < 6:
                delta = abs(blocks[index][joint] - blocks[other][joint])
                if delta > gap:
                    gap = delta
                joint += 1
            if gap > limit:
                return True
            other += 1
        index += 1
    return False


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    arm_raw = data.get("arm")
    arm = _ai(arm_raw)
    if arm is None:
        arm = 0

    seat = _p3(data.get("requested_seat_position_m"))
    seat_z = 0.0 if seat is None else float(seat[2])

    low = 0.0
    high = 0.46
    span = data.get("joint4_travel_range_m")
    if isinstance(span, (list, tuple)) and len(span) == 2:
        span_lo = _f(span[0])
        span_hi = _f(span[1])
        if span_lo is not None and span_hi is not None and span_lo < span_hi:
            low = span_lo
            high = span_hi

    supplied = data.get("calibration_samples")
    if not isinstance(supplied, (list, tuple)):
        supplied = []

    rows = []
    n_valid = 0
    for element in supplied:
        if isinstance(element, dict):
            entry = element
        else:
            entry = {}
        tcp = _p3(entry.get("tcp_position_m"))
        base = _p3(entry.get("base_position_m"))
        is_valid = entry.get("validity") == "valid"
        if is_valid:
            n_valid += 1
        rows.append({
            "arm": _ai(entry.get("arm")),
            "tcp": None if tcp is None else tcp[2],
            "base": None if base is None else base[2],
            "lift": _f(entry.get("joint4_m")),
            "block": _j6(entry.get("arm_joints_rad")),
            "valid": is_valid,
        })
    n_total = len(rows)

    tcp_rows = [row for row in rows if row["tcp"] is not None]
    if not tcp_rows:
        return _nulls("tcp_pose_unavailable", n_total, n_valid, 0, seat_z)

    paired_rows = [row for row in tcp_rows if row["base"] is not None]
    if not paired_rows:
        return _nulls("base_pose_unavailable", n_total, n_valid, 0, seat_z)

    own_rows = [row for row in paired_rows if row["arm"] == arm]
    if not own_rows:
        other_arm = False
        for row in paired_rows:
            if row["arm"] is not None:
                other_arm = True
        if other_arm:
            return _nulls("arm_mismatch", n_total, n_valid, 0, seat_z)
        return _nulls("datum_unsupported", n_total, n_valid, 0, seat_z)

    usable = []
    for row in own_rows:
        if not row["valid"]:
            continue
        if row["lift"] is None:
            continue
        usable.append(row)
    if not usable:
        return _nulls("datum_unsupported", n_total, n_valid, 0, seat_z)

    blocks = [row["block"] for row in usable if row["block"] is not None]
    if _mixed_arm_poses(blocks):
        return _nulls("datum_unsupported", n_total, n_valid, len(usable), seat_z)

    n_used = len(usable)
    sum_lift_height = 0.0
    sum_base = 0.0
    for row in usable:
        sum_lift_height += row["tcp"] - row["base"] - row["lift"]
        sum_base += row["base"]
    offset = sum_lift_height / float(n_used)
    mean_base = sum_base / float(n_used)

    spread = None
    if n_used > 1:
        variance_sum = 0.0
        for row in usable:
            deviation = (row["tcp"] - row["base"] - row["lift"]) - offset
            variance_sum += deviation * deviation
        spread = math.sqrt(max(variance_sum / float(n_used - 1), 0.0))

    unclamped = seat_z - mean_base - offset
    inside = bool(unclamped >= low and unclamped <= high)

    sigma = None
    if spread is not None:
        sigma = spread / math.sqrt(float(n_used))

    if unclamped < low:
        clamped = low
    elif unclamped > high:
        clamped = high
    else:
        clamped = unclamped
    residual = seat_z - (mean_base + offset + clamped)

    reasons = dict.fromkeys(_QUANTITIES, None)
    if spread is None:
        reasons["datum_offset_spread_m"] = "spread_requires_two_samples"
        reasons["required_joint4_sigma_m"] = "spread_requires_two_samples"

    if inside:
        label = "none"
        verdict = "in_range_from_measured_datum"
        required = unclamped
    else:
        label = "joint4_range"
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
        "joint4_in_range": inside,
        "measured_vs_model_verdict": verdict,
        "binding_constraint": {
            "name": label,
            "detail": _TEXT[label],
            "required_value": unclamped,
            "allowed_range_m": [low, high],
            "unit": "m",
        },
        "unavailable_reason": reasons,
        "quantity_tags": dict(_TAGS),
    }
