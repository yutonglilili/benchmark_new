import math
import numbers
import statistics

_REASONS = [
    "datum_offset_m",
    "datum_offset_spread_m",
    "unclamped_joint4_m",
    "required_joint4_m",
    "required_joint4_sigma_m",
    "predicted_vertical_residual_m",
    "joint4_in_range",
]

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

_PROSE = {
    "tcp_pose_unavailable": "No sample holds a finite measured TCP, so the measured TCP height above the base is unknown and no datum is formed.",
    "base_pose_unavailable": "A finite measured TCP is present but no sample pairs it with a finite measured base origin, so the height above the base is unknown.",
    "arm_mismatch": "The finite TCP/base samples all belong to the other arm; the joint4 datum is never borrowed across arms.",
    "datum_unsupported": "No usable same-arm measured pair of joint4_m and TCP height above the base at one arm configuration exists, so no datum is substituted.",
    "joint4_range": "The datum is measured but the requested seat height needs joint4 outside the published travel; the unclamped demand is returned instead of a clamped target presented as a seat.",
    "none": "The measured datum supports the requested seat height inside [0.0, 0.46] m; one bounded absolute move_lift may be issued, then joint4, TCP and base must be re-read before any further lift or base decision.",
}


def _real(value):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _point(value):
    if not isinstance(value, (list, tuple)) or len(value) < 3:
        return None
    coords = [_real(value[0]), _real(value[1]), _real(value[2])]
    if coords[0] is None or coords[1] is None or coords[2] is None:
        return None
    return coords


def _arm_of(value):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return None
    return int(value)


def _angles(value):
    if not isinstance(value, (list, tuple)) or len(value) != 6:
        return None
    out = []
    for item in value:
        angle = _real(item)
        if angle is None:
            return None
        out.append(angle)
    return out


def _bounds(value):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        low = _real(value[0])
        high = _real(value[1])
        if low is not None and high is not None and low < high:
            return low, high
    return 0.0, 0.46


def _empty(name, n_total, n_valid, n_used, seat_z):
    reasons = {}
    for key in _REASONS:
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
            "detail": _PROSE[name],
            "required_value": None,
            "allowed_range_m": None,
            "unit": None,
        },
        "unavailable_reason": reasons,
        "quantity_tags": dict(_TAGS),
    }


def _record(item):
    tcp = _point(item.get("tcp_position_m"))
    base = _point(item.get("base_position_m"))
    return {
        "arm": _arm_of(item.get("arm")),
        "tcp_z": None if tcp is None else tcp[2],
        "base_z": None if base is None else base[2],
        "joint4": _real(item.get("joint4_m")),
        "angles": _angles(item.get("arm_joints_rad")),
        "valid": item.get("validity") == "valid",
    }


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    arm = _arm_of(data.get("arm"))
    if arm is None:
        arm = 0

    seat = _point(data.get("requested_seat_position_m"))
    seat_z = 0.0 if seat is None else seat[2]
    low, high = _bounds(data.get("joint4_travel_range_m"))

    raw = data.get("calibration_samples")
    if not isinstance(raw, (list, tuple)):
        raw = []
    records = []
    n_valid = 0
    for entry in raw:
        if not isinstance(entry, dict):
            entry = {}
        record = _record(entry)
        if record["valid"]:
            n_valid += 1
        records.append(record)
    n_total = len(records)

    has_tcp = [r for r in records if r["tcp_z"] is not None]
    has_pair = [r for r in has_tcp if r["base_z"] is not None]
    mine = [r for r in has_pair if r["arm"] == arm]
    foreign = [r for r in has_pair if r["arm"] is not None]

    gates = [
        ("tcp_pose_unavailable", len(has_tcp) == 0),
        ("base_pose_unavailable", len(has_pair) == 0),
        ("arm_mismatch", len(mine) == 0 and len(foreign) > 0),
        ("datum_unsupported", len(mine) == 0),
    ]
    for name, hit in gates:
        if hit:
            return _empty(name, n_total, n_valid, 0, seat_z)

    usable = [r for r in mine if r["valid"] and r["joint4"] is not None]
    if not usable:
        return _empty("datum_unsupported", n_total, n_valid, 0, seat_z)

    poses = [r["angles"] for r in usable if r["angles"] is not None]
    if len(poses) > 1:
        for i in range(len(poses)):
            for j in range(i + 1, len(poses)):
                widest = 0.0
                for k in range(6):
                    gap = abs(poses[i][k] - poses[j][k])
                    if gap > widest:
                        widest = gap
                if widest > 0.02:
                    return _empty("datum_unsupported", n_total, n_valid, 0, seat_z)

    heights = [r["tcp_z"] - r["base_z"] - r["joint4"] for r in usable]
    base_heights = [r["base_z"] for r in usable]
    n_used = len(usable)

    offset = statistics.fmean(heights)
    mean_base_z = statistics.fmean(base_heights)
    spread = statistics.stdev(heights) if n_used >= 2 else None

    unclamped = seat_z - mean_base_z - offset
    in_range = bool(low <= unclamped <= high)
    sigma = None if spread is None else spread / math.sqrt(n_used)
    clamped = min(max(unclamped, low), high)
    residual = seat_z - (mean_base_z + offset + clamped)

    reasons = {}
    for key in _REASONS:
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
            "detail": _PROSE[name],
            "required_value": unclamped,
            "allowed_range_m": [low, high],
            "unit": "m",
        },
        "unavailable_reason": reasons,
        "quantity_tags": dict(_TAGS),
    }
