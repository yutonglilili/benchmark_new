"""Independent evaluation of the graded pinch / articulated-window estimator.

Every reference below is recomputed from the public window inputs only
(aperture_start_rad, aperture_end_rad, aperture_start_gap, tcp_reference,
tcp_end, motion_command, part_start, part_end and their public call gaps).
No field of the candidate output is ever used as a reference for another field,
so a self-consistent but wrong answer earns nothing.

Window ordering: gap_public_calls counts public calls back from the window end,
so a SMALLER gap is a LATER call and the window end has gap 0.  A commanded
motion whose gap equals aperture_start_gap was issued at the window start and is
part of the window; only a command older than the window (gap > start gap) is
non-attributable.

Pad states at window end: PARKED (>= open limit, no contact on that pad),
CLOSED (<= closed limit, nothing between pad and part) or HELD (deflected).
The pad limits are tried over a small band so a knife-edge aperture is not a
mistake, and every grade a plausible reading supports is accepted at full
credit.  Genuinely ambiguous shapes (one pad shut while the other never left
the open limit) accept either a decided grade or a named contradiction, because
the public window does not distinguish them.
"""

import math

GRADES = ("engaged_on_part", "one_pad_only", "empty_closed", "slipping")
ACTION = {"engaged_on_part": "hold", "one_pad_only": "reseat",
          "slipping": "reseat", "empty_closed": "withdraw"}
REJECT_REASONS = ("no_motion_commanded", "aperture_unavailable",
                  "contradictory_evidence", "no_closure_recorded")

QUANTITY_REASONS = {
    "commanded_displacement_m": ("no_motion_command", "no_tcp_reference",
                                 "tcp_reference_after_command"),
    "achieved_displacement_m": ("no_end_tcp_sample", "no_tcp_reference"),
    "displacement_ratio": ("no_end_tcp_sample", "no_tcp_reference",
                           "no_motion_command", "tcp_reference_after_command",
                           "zero_commanded_displacement"),
    "joint_rotation_deg": ("fewer_than_two_part_observations",
                           "part_estimates_not_ordered"),
    "hinge_radius_m": ("hinge_radius_not_identifiable",),
}
UNCERTAINTY_OF = {
    "commanded_displacement_m": "commanded_displacement_uncertainty_m",
    "achieved_displacement_m": "achieved_displacement_uncertainty_m",
    "displacement_ratio": "displacement_ratio_uncertainty",
    "joint_rotation_deg": "joint_rotation_uncertainty_deg",
    "hinge_radius_m": None,
}

METRIC_NAMES = ("decision_quality", "aperture_change_quality",
                "commanded_displacement_quality", "achieved_displacement_quality",
                "displacement_ratio_quality", "joint_rotation_quality",
                "hinge_radius_quality", "unavailability_discipline")

DEFAULTS = {
    "open_limit_rad": 0.0435,
    "open_limit_band_rad": 0.0010,
    "closed_limit_rad": 0.0015,
    "closed_limit_band_rad": 0.0003,
    "aperture_sane_rad": [-1.0e-6, 0.05],
    "aperture_change_good_rad": 0.0002,
    "aperture_change_zero_rad": 0.002,
    "commanded_rel_tol": 0.02,
    "commanded_abs_tol_m": 0.005,
    "ratio_rel_tol": 0.25,
    "ratio_abs_tol": 0.10,
    "rotation_good_deg": 3.0,
    "rotation_zero_deg": 18.0,
    "hinge_rel_good": 0.5,
    "hinge_rel_zero": 1.0,
    "hinge_min_rotation_deg": 2.0,
    "uncertainty_max_m": 0.2,
    "ratio_uncertainty_max": 1.0,
    "rotation_uncertainty_max_deg": 20.0,
    "decision_partial_quality": 0.5,
    "refusal_on_decided_quality": 0.2,
    "wrong_reason_quality": 0.4,
    "effect_min_quality": 0.85,
}


# --------------------------------------------------------------------------
# small parsing helpers
# --------------------------------------------------------------------------
def _params(api):
    out = dict(DEFAULTS)
    params = None
    if isinstance(api, dict):
        params = api.get("parameters")
    else:
        params = getattr(api, "parameters", None)
    if isinstance(params, dict):
        out.update(params)
    return out


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _as_dict(value):
    """Accept a plain mapping or the attribute-style objects the Host supplies."""
    if isinstance(value, dict):
        return value
    if value is None or isinstance(value, (list, tuple, str, bytes, int, float, bool)):
        return {}
    try:
        return dict(vars(value))
    except TypeError:
        return {}


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _int(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value) and float(value).is_integer():
        return int(value)
    return None


def _vec(value, size):
    if isinstance(value, (str, bytes)) or value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for item in items:
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _pair(value):
    return _vec(value, 2)


def _block(value):
    return value if isinstance(value, dict) else None


def _gap_of(block):
    if not isinstance(block, dict):
        return None
    gap = _int(block.get("gap_public_calls"))
    return gap if gap is not None and gap >= 0 else None


def _quat_wxyz(block):
    if not isinstance(block, dict):
        return None
    raw = _vec(block.get("quaternion_wxyz"), 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(v * v for v in raw))
    if norm <= 0.0:
        return None
    return tuple(v / norm for v in raw)


def _dist(a, b):
    return math.sqrt(sum((p - q) ** 2 for p, q in zip(a, b)))


def _yaw_deg(quat_wxyz):
    w, x, y, z = quat_wxyz
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(siny, cosy))


def _wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _linear(err, good, zero):
    if err <= good:
        return 1.0
    if err >= zero or zero <= good:
        return 0.0
    return (zero - err) / (zero - good)


# --------------------------------------------------------------------------
# independent decision reference
# --------------------------------------------------------------------------
def _grade_rule(start, end, open_thr, closed_thr):
    """('labels', [grades], tolerated_reject_reason) or ('reject', reason, None)."""
    def state(value):
        if value >= open_thr:
            return "P"
        if value <= closed_thr:
            return "C"
        return "H"

    st = (state(start[0]), state(start[1]))
    en = (state(end[0]), state(end[1]))
    parked = [i for i in (0, 1) if en[i] == "P"]
    closed = [i for i in (0, 1) if en[i] == "C"]
    loaded_start = [i for i in (0, 1) if st[i] == "H"]

    if len(parked) == 2:
        if loaded_start:
            return ("labels", ["slipping"], None)      # prior deflection released
        return ("reject", "no_closure_recorded", None)  # nothing ever closed on
    if len(parked) == 1:
        pad = parked[0]
        other = 1 - pad
        if st[pad] == "H":
            return ("labels", ["slipping"], None)      # this pad lost its contact
        if en[other] == "H":
            return ("labels", ["one_pad_only"], None)  # one parked, one deflected
        # one pad fully shut while the other never left the open limit: the
        # public window cannot separate a one-sided contact from an empty close
        # from a contradictory finger pair.
        return ("labels", ["one_pad_only", "empty_closed"], "contradictory_evidence")
    if len(closed) == 2:
        if loaded_start:
            return ("labels", ["slipping"], None)
        return ("labels", ["empty_closed"], None)
    if len(closed) == 1:
        return ("labels", ["one_pad_only"], None)
    return ("labels", ["engaged_on_part"], None)


def _reference(inputs, params):
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    start_gap = _int(inputs.get("aperture_start_gap"))
    command = _block(inputs.get("motion_command"))
    tcp_ref = _block(inputs.get("tcp_reference"))
    tcp_end = _block(inputs.get("tcp_end"))
    part_start = _block(inputs.get("part_start"))
    part_end = _block(inputs.get("part_end"))

    ref = {"decision": "unscorable", "labels": [], "decision_reason": None,
           "accept_reject": [], "aperture_change": None,
           "commanded": {"value": None, "reason": None},
           "achieved": {"value": None, "reason": None},
           "ratio": {"value": None, "reason": None},
           "rotation": {"value": None, "reason": None},
           "hinge": {"value": None, "reason": None}}

    if start is None or end is None:
        ref["decision"], ref["decision_reason"] = "reject", "aperture_unavailable"
        return ref
    ref["aperture_change"] = (end[0] - start[0], end[1] - start[1])

    cmd_gap = _gap_of(command)
    cmd_pos = _vec(command.get("target_position_world"), 3) if command else None
    tcp_gap = _gap_of(tcp_ref)
    tcp_pos = _vec(tcp_ref.get("position_world"), 3) if tcp_ref else None
    end_gap = _gap_of(tcp_end)
    end_pos = _vec(tcp_end.get("position_world"), 3) if tcp_end else None

    if command is None or cmd_pos is None or cmd_gap is None:
        ref["commanded"] = {"value": None, "reason": "no_motion_command"}
    elif tcp_ref is None or tcp_pos is None or tcp_gap is None:
        ref["commanded"] = {"value": None, "reason": "no_tcp_reference"}
    elif tcp_gap < cmd_gap:
        ref["commanded"] = {"value": None, "reason": "tcp_reference_after_command"}
    else:
        ref["commanded"] = {"value": _dist(tcp_pos, cmd_pos), "reason": None}

    if tcp_end is None or end_pos is None or end_gap is None:
        ref["achieved"] = {"value": None, "reason": "no_end_tcp_sample"}
    elif tcp_ref is None or tcp_pos is None or tcp_gap is None:
        ref["achieved"] = {"value": None, "reason": "no_tcp_reference"}
    elif end_gap >= tcp_gap:
        ref["achieved"] = {"value": None, "reason": "no_end_tcp_sample"}
    else:
        ref["achieved"] = {"value": _dist(end_pos, tcp_pos), "reason": None}

    if ref["achieved"]["value"] is None:
        ref["ratio"] = {"value": None, "reason": ref["achieved"]["reason"]}
    elif ref["commanded"]["value"] is None:
        ref["ratio"] = {"value": None, "reason": ref["commanded"]["reason"]}
    elif ref["commanded"]["value"] <= 1.0e-9:
        ref["ratio"] = {"value": None, "reason": "zero_commanded_displacement"}
    else:
        ref["ratio"] = {"value": ref["achieved"]["value"] / ref["commanded"]["value"],
                        "reason": None}

    quat_start, quat_end = _quat_wxyz(part_start), _quat_wxyz(part_end)
    gap_start, gap_end = _gap_of(part_start), _gap_of(part_end)
    inside = (start_gap is not None and gap_start is not None and gap_end is not None
              and gap_start <= start_gap and gap_end <= start_gap)
    if part_start is None or part_end is None or quat_start is None or quat_end is None \
            or not inside:
        ref["rotation"] = {"value": None, "reason": "fewer_than_two_part_observations"}
    elif gap_end >= gap_start:
        ref["rotation"] = {"value": None, "reason": "part_estimates_not_ordered"}
    else:
        ref["rotation"] = {"value": _wrap_deg(_yaw_deg(quat_end) - _yaw_deg(quat_start)),
                           "reason": None}

    achieved = ref["achieved"]["value"]
    rotation = ref["rotation"]["value"]
    if achieved is None or rotation is None or abs(rotation) < params["hinge_min_rotation_deg"]:
        ref["hinge"] = {"value": None, "reason": "hinge_radius_not_identifiable"}
    else:
        ref["hinge"] = {"value": achieved / abs(math.radians(rotation)), "reason": None}

    lo, hi = params["aperture_sane_rad"]
    if any(v < lo or v > hi for v in list(start) + list(end)):
        ref["decision"], ref["decision_reason"] = "reject", "contradictory_evidence"
        return ref
    if start_gap is None or start_gap <= 0:
        ref["decision"], ref["decision_reason"] = "reject", "contradictory_evidence"
        return ref
    if command is None or cmd_gap is None or cmd_gap > start_gap:
        ref["decision"], ref["decision_reason"] = "reject", "no_motion_commanded"
        return ref

    open_limits = (params["open_limit_rad"] - params["open_limit_band_rad"],
                   params["open_limit_rad"])
    closed_limits = (params["closed_limit_rad"] - params["closed_limit_band_rad"],
                     params["closed_limit_rad"],
                     params["closed_limit_rad"] + params["closed_limit_band_rad"])
    labels, reasons, allows = [], [], []
    for open_thr in open_limits:
        for closed_thr in closed_limits:
            kind, value, allow = _grade_rule(start, end, open_thr, closed_thr)
            if kind == "labels":
                for item in value:
                    if item not in labels:
                        labels.append(item)
                if allow is not None and allow not in allows:
                    allows.append(allow)
            elif value not in reasons:
                reasons.append(value)
    if labels:
        ref["decision"], ref["labels"] = "decided", labels
        ref["accept_reject"] = allows
    else:
        ref["decision"] = "reject"
        ref["decision_reason"] = reasons[0] if reasons else "contradictory_evidence"
    return ref


# --------------------------------------------------------------------------
# measurement shared by evaluate and check_effect
# --------------------------------------------------------------------------
def _discipline(output):
    table = output.get("unavailability")
    if not isinstance(table, dict):
        return 0.0
    for name, reason in table.items():
        if name not in QUANTITY_REASONS:
            return 0.0
        if not isinstance(reason, str) or reason not in QUANTITY_REASONS[name]:
            return 0.0
        if _num(output.get(name)) is not None:
            return 0.0
        uncertainty = UNCERTAINTY_OF.get(name)
        if uncertainty is not None and _num(output.get(uncertainty)) is not None:
            return 0.0
    for name in QUANTITY_REASONS:
        if _num(output.get(name)) is None and name not in table:
            return 0.0
        if _num(output.get(name)) is not None and name in table:
            return 0.0
    return 1.0


def _uncertainty_quality(output, name, params):
    field = UNCERTAINTY_OF.get(name)
    if field is None:
        return 1.0
    value = _num(output.get(field))
    if value is None:
        return 0.0
    if name == "joint_rotation_deg":
        return 1.0 if 0.0 < value <= params["rotation_uncertainty_max_deg"] else 0.0
    if name == "displacement_ratio":
        return 1.0 if 0.0 < value <= params["ratio_uncertainty_max"] else 0.0
    return 1.0 if 0.0 < value <= params["uncertainty_max_m"] else 0.0


REF_KEY = {"commanded_displacement_m": "commanded",
           "achieved_displacement_m": "achieved",
           "displacement_ratio": "ratio",
           "joint_rotation_deg": "rotation"}


def _quantity_quality(output, ref, name, params, good, zero):
    entry = ref[REF_KEY.get(name, name)]
    candidate = _num(output.get(name))
    if entry["value"] is None:
        if candidate is not None:
            return 0.0
        table = output.get("unavailability")
        reason = table.get(name) if isinstance(table, dict) else None
        if reason == entry["reason"]:
            return 1.0
        if isinstance(reason, str) and reason in QUANTITY_REASONS[name]:
            return params["wrong_reason_quality"]
        return 0.0
    if candidate is None:
        return 0.0
    quality = _linear(abs(candidate - entry["value"]), good, zero)
    return min(quality, _uncertainty_quality(output, name, params))


def _hinge_quality(output, ref, params):
    """Hinge radius is weakly identified from one arc: a named unavailability is
    as acceptable as a radius that agrees with achieved/rotation."""
    table = output.get("unavailability")
    reason = table.get("hinge_radius_m") if isinstance(table, dict) else None
    candidate = _num(output.get("hinge_radius_m"))
    entry = ref["hinge"]["value"]
    if candidate is None:
        return 1.0 if entry is None and reason == "hinge_radius_not_identifiable" else 0.0
    if reason is not None:
        return 0.0
    if entry is None or entry <= 0.0:
        return 0.0
    return _linear(abs(candidate - entry) / entry, params["hinge_rel_good"],
                   params["hinge_rel_zero"])


def _measure(output, inputs, params):
    output = _as_dict(output)
    inputs = _as_dict(inputs)
    ref = _reference(inputs, params)
    metrics = dict((name, 0.0) for name in METRIC_NAMES)
    if not isinstance(output, dict) or ref["decision"] == "unscorable":
        return 0.0, metrics

    engagement = output.get("engagement")
    decided = engagement in GRADES
    refused = engagement == "insufficient_evidence"

    if ref["decision"] == "reject":
        if refused:
            reason = output.get("not_decided_reason")
            if reason == ref["decision_reason"] or reason in ref["accept_reject"]:
                decision = 1.0
            elif reason in REJECT_REASONS:
                decision = params["wrong_reason_quality"]
            else:
                decision = 0.0
        else:
            decision = 0.0
        metrics["decision_quality"] = decision
        metrics["unavailability_discipline"] = 1.0
        return decision, metrics

    if refused:
        if output.get("not_decided_reason") in ref["accept_reject"]:
            metrics["decision_quality"] = 1.0
            metrics["unavailability_discipline"] = 1.0
            return 1.0, metrics
        metrics["decision_quality"] = params["refusal_on_decided_quality"]
        return params["refusal_on_decided_quality"], metrics
    if not decided:
        return 0.0, metrics

    labels = ref["labels"]
    if engagement in labels:
        decision = 1.0
    elif any(ACTION.get(engagement) == ACTION.get(label) for label in labels):
        decision = params["decision_partial_quality"]
    else:
        decision = 0.0
    if output.get("not_decided_reason") is not None:
        decision = min(decision, params["decision_partial_quality"])

    change = output.get("aperture_change_rad")
    left = _num(change.get("left")) if isinstance(change, dict) else None
    right = _num(change.get("right")) if isinstance(change, dict) else None
    ref_change = ref["aperture_change"]
    if left is None or right is None or ref_change is None:
        aperture = 0.0
    else:
        error = max(abs(left - ref_change[0]), abs(right - ref_change[1]))
        aperture = _linear(error, params["aperture_change_good_rad"],
                           params["aperture_change_zero_rad"])

    commanded_ref = ref["commanded"]["value"]
    good = (params["commanded_rel_tol"] * abs(commanded_ref)
            + params["commanded_abs_tol_m"]) if commanded_ref is not None else 0.0
    commanded = _quantity_quality(output, ref, "commanded_displacement_m", params,
                                  good, 3.0 * good + 1.0e-9)

    achieved_ref = ref["achieved"]["value"]
    good = (params["commanded_rel_tol"] * abs(achieved_ref)
            + params["commanded_abs_tol_m"]) if achieved_ref is not None else 0.0
    achieved = _quantity_quality(output, ref, "achieved_displacement_m", params,
                                 good, 3.0 * good + 1.0e-9)

    ratio_ref = ref["ratio"]["value"]
    good = max(params["ratio_abs_tol"], params["ratio_rel_tol"] * abs(ratio_ref)) \
        if ratio_ref is not None else 0.0
    ratio = _quantity_quality(output, ref, "displacement_ratio", params, good,
                              3.0 * good + 1.0e-9)

    rotation = _quantity_quality(output, ref, "joint_rotation_deg", params,
                                 params["rotation_good_deg"], params["rotation_zero_deg"])
    hinge = _hinge_quality(output, ref, params)
    discipline = _discipline(output)

    metrics.update({
        "decision_quality": decision,
        "aperture_change_quality": aperture,
        "commanded_displacement_quality": commanded,
        "achieved_displacement_quality": achieved,
        "displacement_ratio_quality": ratio,
        "joint_rotation_quality": rotation,
        "hinge_radius_quality": hinge,
        "unavailability_discipline": discipline,
    })
    if discipline <= 0.0:
        return 0.0, metrics
    score = min(decision, aperture, commanded, achieved, ratio, rotation, hinge)
    return score, metrics


# --------------------------------------------------------------------------
# fixed interfaces
# --------------------------------------------------------------------------
def classify_case(case, api):
    params = _params(api)
    inputs = _as_dict(_get(case, "inputs"))
    if not inputs:
        return {"evaluation_status": "unscorable", "reason": "no public window inputs"}
    ref = _reference(inputs, params)
    if ref["decision"] == "unscorable":
        return {"evaluation_status": "unscorable",
                "reason": "public window does not carry two finger apertures"}
    if ref["decision"] == "reject":
        return {"evaluation_status": "expected_rejection",
                "reason": "public window is non-attributable: %s" % ref["decision_reason"]}
    return {"evaluation_status": "quality",
            "reason": "public window decides %s" % "/".join(ref["labels"])}


def evaluate(output, case, api):
    params = _params(api)
    inputs = _as_dict(_get(case, "inputs"))
    score, metrics = _measure(output, inputs, params)
    return {"score": float(score),
            "measurements": dict((name, float(value)) for name, value in metrics.items())}


def check_effect(event, api):
    params = _params(api)
    subjects = _get(event, "subjects") or []
    if not isinstance(subjects, (list, tuple)) or not subjects:
        return {"status": "unknown", "measurements": {},
                "reason": "no subject output attached to this call"}
    subject = subjects[0]
    inputs = _as_dict(_get(subject, "inputs"))
    output = _as_dict(_get(subject, "output"))
    if not inputs or not output:
        return {"status": "unknown", "measurements": {},
                "reason": "subject inputs or output unavailable"}
    score, metrics = _measure(output, inputs, params)
    status = "pass" if score >= params["effect_min_quality"] else "fail"
    return {"status": status,
            "measurements": dict((name, float(value)) for name, value in metrics.items()),
            "reason": "independent window measurement scored %.3f against %.3f"
                      % (score, params["effect_min_quality"])}
