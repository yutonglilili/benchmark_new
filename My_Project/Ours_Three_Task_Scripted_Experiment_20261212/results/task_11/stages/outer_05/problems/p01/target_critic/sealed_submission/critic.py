"""Independent grader for the measured joint4-to-TCP-height datum planner.

Everything graded is recomputed from the public inputs alone: the datum is the
mean of (tcp_z - base_z - joint4_m) over used samples, the demand is
seat_z - mean(base_z) - datum_offset_m, the residual uses the demand clamped to
the published travel range, and the unavailable reasons follow the published
precedence. binding_constraint.detail is free prose in the published contract,
so only its non-emptiness is graded; all other fields are graded exactly, with
atol/rtol for numbers.
"""

_INF = float("inf")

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

_REASONS = (
    "datum_offset_m",
    "datum_offset_spread_m",
    "unclamped_joint4_m",
    "required_joint4_m",
    "required_joint4_sigma_m",
    "predicted_vertical_residual_m",
    "joint4_in_range",
)

_PROSE_PATH = "/binding_constraint/detail"


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    try:
        return getattr(obj, key)
    except (AttributeError, TypeError):
        return default


def _num(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    if x != x or x == _INF or x == -_INF:
        return None
    return x


def _vec(value, n):
    if value is None or isinstance(value, (bool, str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != n:
        return None
    out = []
    for item in items:
        x = _num(item)
        if x is None:
            return None
        out.append(x)
    return out


def _as_list(value):
    if isinstance(value, (list, tuple)):
        return list(value)
    if value is None or isinstance(value, (bool, str, bytes, dict)):
        return None
    try:
        return list(value)
    except TypeError:
        return None


def _sample(raw):
    return {
        "arm": _get(raw, "arm"),
        "tcp": _vec(_get(raw, "tcp_position_m"), 3),
        "base": _vec(_get(raw, "base_position_m"), 3),
        "joint4": _num(_get(raw, "joint4_m")),
        "joints": _vec(_get(raw, "arm_joints_rad"), 6),
        "validity": _get(raw, "validity"),
    }


def expected_output(inputs, api):
    params = _get(api, "parameters", {}) or {}
    tol_arm = _num(_get(params, "arm_pose_consistency_rad")) or 0.02
    arm_req = _get(inputs, "arm")
    seat = _vec(_get(inputs, "requested_seat_position_m"), 3)
    seat_z = seat[2] if seat is not None else None
    rng = _vec(_get(inputs, "joint4_travel_range_m"), 2) or [0.0, 0.46]
    lo = min(rng[0], rng[1])
    hi = max(rng[0], rng[1])
    raw_samples = _as_list(_get(inputs, "calibration_samples")) or []
    samples = [_sample(raw) for raw in raw_samples]

    n_valid = 0
    for s in samples:
        if (s["validity"] == "valid" and s["tcp"] is not None
                and s["base"] is not None and s["joint4"] is not None):
            n_valid += 1

    blocker = None
    used = []
    if not any(s["tcp"] is not None for s in samples):
        blocker = "tcp_pose_unavailable"
    elif not any(s["tcp"] is not None and s["base"] is not None for s in samples):
        blocker = "base_pose_unavailable"
    else:
        same_arm = [s for s in samples
                    if s["tcp"] is not None and s["base"] is not None
                    and s["arm"] is not None and s["arm"] == arm_req]
        if not same_arm:
            blocker = "arm_mismatch"
        else:
            used = [s for s in same_arm
                    if s["validity"] == "valid" and s["joint4"] is not None]
            reference = None
            consistent = True
            for s in used:
                if s["joints"] is None:
                    continue
                if reference is None:
                    reference = s["joints"]
                    continue
                for a, b in zip(reference, s["joints"]):
                    if abs(a - b) > tol_arm:
                        consistent = False
                        break
                if not consistent:
                    break
            if not consistent or not used:
                blocker = "datum_unsupported"
                used = []

    out = {
        "datum_slope": 1.0,
        "slope_source": "assumed_unit_rigid_lift",
        "datum_sample_count": len(samples),
        "datum_valid_sample_count": n_valid,
        "requested_seat_height_m": seat_z,
        "quantity_tags": dict(_TAGS),
    }

    if blocker is not None:
        out.update({
            "datum_offset_m": None,
            "datum_offset_spread_m": None,
            "datum_used_sample_count": 0,
            "unclamped_joint4_m": None,
            "required_joint4_m": None,
            "required_joint4_sigma_m": None,
            "predicted_vertical_residual_m": None,
            "joint4_in_range": None,
            "measured_vs_model_verdict": "unavailable",
            "binding_constraint": {
                "name": blocker,
                "detail": blocker,
                "required_value": None,
                "allowed_range_m": None,
                "unit": None,
            },
            "unavailable_reason": {key: blocker for key in _REASONS},
        })
        return out

    n_used = len(used)
    offsets = [s["tcp"][2] - s["base"][2] - s["joint4"] for s in used]
    datum = sum(offsets) / n_used
    base_z = sum(s["base"][2] for s in used) / n_used

    if n_used >= 2:
        variance = sum((o - datum) ** 2 for o in offsets) / (n_used - 1)
        spread = variance ** 0.5
        sigma = spread / (float(n_used) ** 0.5)
        spread_reason = None
    else:
        spread = None
        sigma = None
        spread_reason = "spread_requires_two_samples"

    unclamped = None if seat_z is None else seat_z - base_z - datum
    required = None
    required_reason = None
    in_range = None
    verdict = "unavailable"
    binding_name = None
    residual = None
    if unclamped is not None:
        clamped = min(max(unclamped, lo), hi)
        residual = seat_z - (base_z + datum + clamped)
        if lo <= unclamped <= hi:
            required = unclamped
            required_reason = None
            in_range = True
            verdict = "in_range_from_measured_datum"
            binding_name = "none"
        else:
            required = None
            required_reason = "out_of_range"
            in_range = False
            verdict = "out_of_range_from_measured_datum"
            binding_name = "joint4_range"

    out.update({
        "datum_offset_m": datum,
        "datum_offset_spread_m": spread,
        "datum_used_sample_count": n_used,
        "unclamped_joint4_m": unclamped,
        "required_joint4_m": required,
        "required_joint4_sigma_m": sigma,
        "predicted_vertical_residual_m": residual,
        "joint4_in_range": in_range,
        "measured_vs_model_verdict": verdict,
        "binding_constraint": {
            "name": binding_name,
            "detail": binding_name,
            "required_value": unclamped,
            "allowed_range_m": [lo, hi],
            "unit": "m",
        },
        "unavailable_reason": {
            "datum_offset_m": None,
            "datum_offset_spread_m": spread_reason,
            "unclamped_joint4_m": None,
            "required_joint4_m": required_reason,
            "required_joint4_sigma_m": spread_reason,
            "predicted_vertical_residual_m": None,
            "joint4_in_range": None,
        },
    })
    return out


def _close(candidate, reference, atol, rtol):
    x = _num(candidate)
    if x is None:
        return False
    return abs(x - reference) <= atol + rtol * max(abs(x), abs(reference))


def _diff(path, candidate, reference, atol, rtol, bad):
    if path == _PROSE_PATH:
        if not (isinstance(candidate, str) and candidate.strip()):
            bad.append(path)
        return
    if isinstance(reference, dict):
        if not isinstance(candidate, dict) or set(candidate.keys()) != set(reference.keys()):
            bad.append(path or "/")
            return
        for key in reference:
            _diff(path + "/" + key, candidate[key], reference[key], atol, rtol, bad)
        return
    if isinstance(reference, list):
        items = _as_list(candidate)
        if items is None or len(items) != len(reference):
            bad.append(path or "/")
            return
        for index, (item, ref) in enumerate(zip(items, reference)):
            _diff(path + "/" + str(index), item, ref, atol, rtol, bad)
        return
    if isinstance(reference, bool):
        if not (isinstance(candidate, bool) and candidate is reference):
            bad.append(path or "/")
        return
    if reference is None:
        if candidate is not None:
            bad.append(path or "/")
        return
    if isinstance(reference, str):
        if not (isinstance(candidate, str) and candidate == reference):
            bad.append(path or "/")
        return
    if not _close(candidate, float(reference), atol, rtol):
        bad.append(path or "/")


def _agreement(output, inputs, api):
    params = _get(api, "parameters", {}) or {}
    atol = _num(_get(params, "atol")) or 0.0
    rtol = _num(_get(params, "rtol")) or 0.0
    reference = expected_output(inputs, api)
    bad = []
    _diff("", output, reference, atol, rtol, bad)
    return (1.0 if not bad else 0.0), bad


def classify_case(case, api):
    inputs = _get(case, "inputs", {})
    if _get(inputs, "requested_seat_position_m") is None:
        return {"evaluation_status": "unscorable",
                "reason": "no requested seat height in the public inputs"}
    return {"evaluation_status": "quality",
            "reason": "public measured tcp/base/joint4 samples and the requested seat height determine the datum, the required joint4 target and every unavailable reason"}


def evaluate(output, case, api):
    inputs = _get(case, "inputs", {})
    agreement, bad = _agreement(output, inputs, api)
    return {"score": agreement, "measurements": {"agreement": agreement}}


def check_effect(event, api):
    params = _get(api, "parameters", {}) or {}
    minimum = _num(_get(params, "effect_min_quality"))
    if minimum is None:
        minimum = 1.0
    subjects = _get(event, "subjects", []) or []
    if not subjects:
        return {"status": "unknown", "measurements": {},
                "reason": "no subject output available"}
    subject = subjects[0]
    agreement, bad = _agreement(_get(subject, "output"), _get(subject, "inputs", {}), api)
    status = "pass" if agreement >= minimum else "fail"
    return {"status": status,
            "measurements": {"agreement": agreement},
            "reason": "measured datum, required joint4 target, residual and per-quantity unavailability agree with the independent recomputation"}
