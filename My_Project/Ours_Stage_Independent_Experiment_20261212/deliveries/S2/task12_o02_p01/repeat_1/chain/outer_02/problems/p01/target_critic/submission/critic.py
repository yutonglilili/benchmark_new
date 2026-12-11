"""Independent evaluation of the graded pinch / articulated-motion estimator.

The critic rebuilds every reference value from the public window alone (the two
per-pad apertures and their public gaps, the recorded arm/gripper commands, the
measured TCP poses and the segmented part estimates).  It never reads a candidate
output to define the reference and never uses hidden robot or simulator state.

Necessary consumer function: a decided engagement grade for a window that ends at
a commanded close or pull, the per-pad aperture change behind that grade, the
commanded/achieved hand displacement when the window carries the poses to measure
them, and an honest unmeasured-versus-zero discipline for every other quantity.
The final score is the minimum of those necessary component qualities, so a wrong
or missing necessary result cannot be compensated by other correct fields.
"""
import math

_QUANTITIES = ("aperture_change_rad.left", "aperture_change_rad.right",
               "commanded_displacement_m", "achieved_displacement_m",
               "displacement_ratio", "joint_rotation_deg")

# The consumer action each grade selects in reach_and_grasp / pull_door.
_DECISION = {
    "engaged_on_part": "keep_pulling",
    "one_pad_only": "reseat",
    "slipping": "reseat",
    "empty_closed": "withdraw",
    "insufficient_evidence": "fallback_threshold",
}


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _vector(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    out = [_number(item) for item in value]
    return None if any(item is None for item in out) else out


def _dict(value):
    return value if isinstance(value, dict) else {}


def _case_inputs(case):
    """Decoded inputs of a prepared case object or a plain case mapping."""
    if isinstance(case, dict):
        value = case.get("inputs")
    else:
        value = getattr(case, "inputs", None)
    return _dict(value)


def _samples(inputs, key):
    out = []
    for item in _dict(inputs).get(key) or []:
        if not isinstance(item, dict):
            continue
        out.append(item)
    return out


def _gap(sample):
    gap = _dict(sample).get("gap_public_calls")
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return gap


def _seq(sample):
    seq = _dict(sample).get("order_seq")
    if isinstance(seq, bool) or not isinstance(seq, int):
        return None
    return seq


def _earlier(first, second):
    """True/False when the public order is known, None when it is not."""
    gap_a, gap_b = _gap(first), _gap(second)
    if gap_a is not None and gap_b is not None and gap_a != gap_b:
        return gap_a > gap_b
    seq_a, seq_b = _seq(first), _seq(second)
    if seq_a is not None and seq_b is not None and seq_a != seq_b:
        return seq_a < seq_b
    if gap_a is not None and gap_b is not None and seq_a is not None and seq_b is not None:
        return False
    return None


def _inside(sample, start_gap):
    gap = _gap(sample)
    return None if gap is None else 0 <= gap <= start_gap


def _apertures(inputs):
    start = _vector(_dict(inputs).get("aperture_start_rad"), 2)
    end = _vector(_dict(inputs).get("aperture_end_rad"), 2)
    return start, end


def _grade_reference(start, end, inside, params):
    """Independent engagement grade from the per-pad aperture response."""
    if start is None or end is None:
        return None, "aperture reading missing"
    high = params["aperture_max_rad"]
    if any(value < 0.0 or value > high for value in list(start) + list(end)):
        return ("insufficient_evidence", "contradictory_evidence"), None
    open_limit = params["open_limit_rad"]
    closed_limit = params["closed_limit_rad"]
    released = [start[i] < open_limit and end[i] >= open_limit for i in range(2)]
    if any(released):
        return ("slipping", None), None
    at_open = [end[i] >= open_limit for i in range(2)]
    if all(at_open):
        reason = "no_closure_under_command" if inside else "no_commanded_motion"
        return ("insufficient_evidence", reason), None
    if any(at_open):
        return ("one_pad_only", None), None
    at_closed = [end[i] <= closed_limit for i in range(2)]
    if all(at_closed):
        return ("empty_closed", None), None
    if any(at_closed):
        pad = 0 if at_closed[0] else 1
        held = start[pad] <= closed_limit
        return ("one_pad_only" if held else "slipping", None), None
    return ("engaged_on_part", None), None


def _displacement_reference(inputs):
    """Commanded/achieved hand displacement and their ratio from the TCP poses."""
    command = _dict(inputs).get("motion_command")
    target = _vector(_dict(command).get("target_position_world"), 3)
    samples = []
    for item in _samples(inputs, "tcp_samples"):
        position = _vector(item.get("position_world"), 3)
        if position is not None:
            samples.append(dict(item, position=position))
    pre = post = None
    if isinstance(command, dict) and target is not None:
        for sample in samples:
            order = _earlier(sample, command)
            if order is True and (pre is None or _earlier(pre, sample) is True):
                pre = sample
            elif order is False and _earlier(command, sample) is True:
                if post is None or _earlier(post, sample) is True:
                    post = sample
    commanded = achieved = ratio = None
    reasons = {}
    if target is None:
        reasons["commanded_displacement_m"] = "no_command_target"
        reasons["achieved_displacement_m"] = "no_command_target"
        reasons["displacement_ratio"] = "no_command_target"
        return (None, None, None), reasons
    if pre is None:
        reasons["commanded_displacement_m"] = "no_pre_command_tcp_sample"
        reasons["achieved_displacement_m"] = "no_pre_command_tcp_sample"
        reasons["displacement_ratio"] = "no_pre_command_tcp_sample"
        return (None, None, None), reasons
    commanded = math.dist(target, pre["position"])
    if post is None:
        reasons["achieved_displacement_m"] = "no_post_command_tcp_sample"
        reasons["displacement_ratio"] = "no_post_command_tcp_sample"
        return (commanded, None, None), reasons
    achieved = math.dist(post["position"], pre["position"])
    if commanded <= 1e-6:
        reasons["displacement_ratio"] = "zero_commanded_displacement"
        return (commanded, achieved, None), reasons
    ratio = achieved / commanded
    return (commanded, achieved, ratio), reasons


def _yaw_deg(quaternion):
    w, x, y, z = quaternion
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm <= 0.0:
        return None
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(angle):
    while angle <= -180.0:
        angle += 360.0
    while angle > 180.0:
        angle -= 360.0
    return angle


def _rotation_reference(inputs):
    """Signed yaw change of the part estimate between the window's two ends."""
    good = []
    for item in _samples(inputs, "part_samples"):
        quaternion = _vector(item.get("quaternion_wxyz"), 4)
        if quaternion is not None and _yaw_deg(quaternion) is not None:
            good.append(dict(item, yaw=_yaw_deg(quaternion)))
    if len(good) < 2:
        return None
    first = last = None
    for sample in good:
        if first is None or _earlier(sample, first) is True:
            first = sample
        if last is None or _earlier(last, sample) is True:
            last = sample
    if first is None or last is None:
        return None
    order = _earlier(first, last)
    if order is not True:
        return None
    return _wrap_deg(last["yaw"] - first["yaw"])


def _deadband_quality(error, tolerance, scale):
    error = abs(error)
    if error <= tolerance:
        return 1.0
    return max(0.0, 1.0 - (error - tolerance) / scale)


def _measure(output, inputs, params):
    """Return (score, measurements) for one window."""
    measurements = {}
    start, end = _apertures(inputs)
    try:
        start_gap = int(_dict(inputs).get("aperture_start_gap"))
    except (TypeError, ValueError):
        start_gap = None

    if start is None or end is None or start_gap is None or start_gap < 1:
        return 0.0, {"engagement_agreement": 0.0, "availability_discipline": 0.0}

    inside = False
    for key in ("motion_command", "grip_command"):
        command = _dict(inputs).get(key)
        if isinstance(command, dict) and _inside(command, start_gap) is True:
            inside = True
    grade, grade_reason = _grade_reference(start, end, inside, params)
    (commanded, achieved, ratio), _reasons = _displacement_reference(inputs)
    rotation = _rotation_reference(inputs)
    reference = {
        "aperture_change_rad.left": end[0] - start[0],
        "aperture_change_rad.right": end[1] - start[1],
        "commanded_displacement_m": commanded,
        "achieved_displacement_m": achieved,
        "displacement_ratio": ratio,
        "joint_rotation_deg": rotation,
    }

    result = _dict(output)
    engagement = result.get("engagement")
    reason = result.get("not_decided_reason")
    changes = _dict(result.get("aperture_change_rad"))
    reported = {
        "aperture_change_rad.left": _number(changes.get("left")),
        "aperture_change_rad.right": _number(changes.get("right")),
        "commanded_displacement_m": _number(result.get("commanded_displacement_m")),
        "achieved_displacement_m": _number(result.get("achieved_displacement_m")),
        "displacement_ratio": _number(result.get("displacement_ratio")),
        "joint_rotation_deg": _number(result.get("joint_rotation_deg")),
    }
    uncertainty = _dict(result.get("uncertainty"))
    unavailable = _dict(result.get("unavailable"))

    # 1. The decided grade and its named-reason discipline.
    decided = grade[0] != "insufficient_evidence"
    reason_ok = isinstance(reason, str) and bool(reason.strip()) if not decided else reason is None
    grade_quality = 0.0
    if reason_ok:
        if engagement == grade[0]:
            grade_quality = 1.0
        elif (grade[0] != "insufficient_evidence"
              and _DECISION.get(engagement) == _DECISION.get(grade[0])):
            # one_pad_only and slipping lead the consumer to the same re-seat
            # action; a swap between them keeps the decision right but still
            # costs quality because the two physical outcomes are named apart.
            grade_quality = 0.6
    measurements["engagement_agreement"] = 1.0 if engagement == grade[0] else 0.0

    # 2. Per-pad aperture change, the evidence behind the grade.
    aperture_errors = []
    for key in ("aperture_change_rad.left", "aperture_change_rad.right"):
        value = reported[key]
        aperture_errors.append(abs(value - reference[key]) if value is not None else 1.0)
    measurements["aperture_change_error_rad"] = max(aperture_errors)
    aperture_quality = min(
        _deadband_quality(error, params["aperture_tolerance_rad"], params["aperture_scale_rad"])
        for error in aperture_errors)

    # 3. Measured-versus-unmeasured discipline over every output quantity.
    discipline = 1.0
    for key in _QUANTITIES:
        value, expected = reported[key], reference[key]
        if expected is None:
            named = unavailable.get(key)
            ok = value is None and isinstance(named, str) and bool(named.strip())
        else:
            sigma = _number(uncertainty.get(key))
            ok = value is not None and sigma is not None and sigma > 0.0
        if not ok:
            discipline = 0.0
    measurements["availability_discipline"] = discipline

    # 4. Hand displacement where the window carries the poses to measure it.
    displacement = []
    for key, tolerance, scale in (
            ("commanded_displacement_m", params["displacement_tolerance_m"],
             params["displacement_scale_m"]),
            ("achieved_displacement_m", params["displacement_tolerance_m"],
             params["displacement_scale_m"]),
            ("displacement_ratio", params["ratio_tolerance"], params["ratio_scale"])):
        expected, value = reference[key], reported[key]
        if expected is None and value is None:
            displacement.append(1.0)
            continue
        if expected is None or value is None:
            displacement.append(0.0)
            continue
        error = abs(value - expected)
        measurements[key[: -2] + "_error_m" if key.endswith("_m") else key + "_error"] = error
        displacement.append(_deadband_quality(error, tolerance, scale))
    displacement_quality = min(displacement)

    # Diagnostic only: articulated rotation, when both ends were observed.
    if rotation is not None and reported["joint_rotation_deg"] is not None:
        measurements["joint_rotation_error_deg"] = abs(
            _wrap_deg(reported["joint_rotation_deg"] - rotation))

    score = min(grade_quality, aperture_quality, discipline, displacement_quality)
    return max(0.0, min(1.0, score)), measurements


def classify_case(case, api):
    inputs = _case_inputs(case)
    start, end = _apertures(inputs)
    gap = inputs.get("aperture_start_gap")
    if start is None or end is None:
        return {"evaluation_status": "unscorable",
                "reason": "window carries no usable per-pad aperture pair"}
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 1:
        return {"evaluation_status": "unscorable",
                "reason": "window start and end are not ordered public calls"}
    return {"evaluation_status": "quality",
            "reason": "public per-pad aperture window with its recorded command history"}


def evaluate(output, case, api):
    score, measurements = _measure(output, _case_inputs(case), api.parameters)
    return {"score": score, "measurements": measurements}


def check_effect(event, api):
    subject = event.subjects[0]
    if not getattr(event.checkpoint, "reached", True):
        return {"status": "unknown", "measurements": {},
                "reason": "subject output is not available at the declared checkpoint"}
    score, measurements = _measure(subject.output, _dict(subject.inputs), api.parameters)
    status = "pass" if score >= api.parameters["effect_min_quality"] else "fail"
    return {"status": status, "measurements": measurements,
            "reason": "independent per-pad aperture grade, aperture change, measured hand "
                      "displacement and unmeasured-versus-zero discipline of the window"}
