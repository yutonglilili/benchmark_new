"""Independent critic for the p01 graded pinch / articulated-motion estimator.

The function under test receives one short public telemetry window of the Lift2
pinch on the brown bedside-table door and must return one engagement grade, the
per-pad aperture change, and the hand/articulation quantities it can actually
measure - each unmeasurable quantity carrying its own named reason.

Everything here is computed from ``case.inputs`` by a fixed public rule, never
from hidden state and never from the candidate's own claims:

* per-pad state at a reading: closed limit (aperture <= closed_limit_rad), open
  limit (aperture >= open_limit_rad) or deflected by part material in between;
* the grade follows one fixed precedence over the decoded end states with the
  start states only used for the lost-contact test (a pad that carried a
  deflection at the window start and is back at the open limit at the window end
  lost contact);
* a recorded commanded TCP target is attributable to the window whether it was
  issued inside the window, exactly at its start, or before its start: the Host
  resolves the nearest earlier command, so no newer command supersedes it and a
  window that starts after the command is that command's post-command settle;
* commanded displacement needs a measured TCP pose that strictly precedes the
  command, achieved displacement needs two ordered TCP samples, and the
  articulated rotation needs two ordered part estimates.  When the window does
  not carry them the only correct answer is null plus the named reason, so a
  fabricated number is a functional error, not a formatting detail.

The score is ``min`` over the necessary components because a correct grade
cannot compensate for a fabricated displacement and a measured displacement
cannot compensate for a wrong consumer decision.
"""
import math

GRADE_HELD = "engaged_on_part"
GRADE_ONE_PAD = "one_pad_only"
GRADE_EMPTY = "empty_closed"
GRADE_SLIP = "slipping"
GRADE_REFUSE = "insufficient_evidence"

GRADES = (GRADE_HELD, GRADE_ONE_PAD, GRADE_EMPTY, GRADE_SLIP, GRADE_REFUSE)

# The consumer's own vocabulary (grade_grip in the calling program): one_pad_only
# and slipping both select "one-pad" (open and re-seat), engaged_on_part selects
# "held" (keep pulling), empty_closed selects "empty" (withdraw and re-plan) and
# insufficient_evidence falls back to the legacy aperture threshold classifier.
ACTION_BUCKET = {GRADE_HELD: "held", GRADE_ONE_PAD: "one-pad",
                 GRADE_SLIP: "one-pad", GRADE_EMPTY: "empty",
                 GRADE_REFUSE: "legacy"}

SAME_ACTION_CREDIT = 0.7


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _items(value):
    """Element list of any finite numeric sequence (list, tuple or decoded array)."""
    if isinstance(value, (str, bytes, bytearray, dict)) or value is None:
        return None
    try:
        return list(value)
    except TypeError:
        return None


def _pair(value):
    items = _items(value)
    if items is None or len(items) != 2:
        return None
    out = []
    for item in items:
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return out


def _vec(value, length):
    items = _items(value)
    if items is None or len(items) != length:
        return None
    out = []
    for item in items:
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return out


def _gap(record):
    if not isinstance(record, dict):
        return None
    gap = record.get("gap_public_calls")
    if isinstance(gap, bool) or not isinstance(gap, (int, float)):
        return None
    if not math.isfinite(float(gap)) or gap < 0 or float(gap) != int(gap):
        return None
    return int(gap)


def _inputs_of(case):
    """case.inputs for both mapping-style and namespace-style cases."""
    if isinstance(case, dict):
        value = case.get("inputs")
    else:
        value = getattr(case, "inputs", None)
    return value if isinstance(value, dict) else None


def _record(value):
    return value if isinstance(value, dict) else None


def _distance(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _pad_state(aperture, parameters):
    if aperture is None:
        return "unknown"
    if aperture < parameters["sanity_min_rad"] or aperture > parameters["sanity_max_rad"]:
        return "unknown"
    if aperture <= parameters["closed_limit_rad"]:
        return "closed_limit"
    if aperture >= parameters["open_limit_rad"]:
        return "open_limit"
    return "deflected_part"


def _decide(inputs, parameters):
    """Expected (engagement, not_decided_reason) from the public window alone."""
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return GRADE_REFUSE, "aperture_unavailable", [None, None], [None, None]
    if any(a < parameters["sanity_min_rad"] or a > parameters["sanity_max_rad"]
           for a in start + end):
        # out-of-range readings: no attributable pad state at either end
        return GRADE_REFUSE, "contradictory_evidence", ["unknown", "unknown"], ["unknown", "unknown"]
    s0 = [_pad_state(a, parameters) for a in start]
    s1 = [_pad_state(a, parameters) for a in end]
    command = _record(inputs.get("motion_command"))
    if command is None:
        return GRADE_REFUSE, "no_motion_commanded", s0, s1
    lost = any(s0[i] == "deflected_part" and s1[i] == "open_limit" for i in (0, 1))
    if lost:
        return GRADE_SLIP, None, s0, s1
    if s1 == ["closed_limit", "closed_limit"]:
        return GRADE_EMPTY, None, s0, s1
    loaded = [i for i in (0, 1) if s1[i] == "deflected_part"]
    if len(loaded) == 1:
        return GRADE_ONE_PAD, None, s0, s1
    if len(loaded) == 2:
        return GRADE_HELD, None, s0, s1
    if sorted(s1) == ["closed_limit", "open_limit"]:
        return GRADE_REFUSE, "contradictory_evidence", s0, s1
    return GRADE_REFUSE, "no_pad_closure_under_command", s0, s1


def _rotation_deg(early, late):
    """Signed rotation of the part about world +Z in degrees, or None."""
    def matrix(record):
        quat = _vec(record.get("quaternion_wxyz") if isinstance(record, dict) else None, 4)
        if quat is None:
            return None
        w, x, y, z = quat
        norm = math.sqrt(w * w + x * x + y * y + z * z)
        if norm <= 0.0:
            return None
        w, x, y, z = w / norm, x / norm, y / norm, z / norm
        return [[1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
                [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
                [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)]]
    first, second = matrix(early), matrix(late)
    if first is None or second is None:
        return None
    # world-frame relative rotation R_late @ R_early^T, yaw component
    transpose = [[first[j][i] for j in range(3)] for i in range(3)]
    rel = [[sum(second[i][k] * transpose[k][j] for k in range(3)) for j in range(3)]
           for i in range(3)]
    return math.degrees(math.atan2(rel[1][0] - rel[0][1], rel[0][0] + rel[1][1]))


def _expected(inputs, parameters):
    """Every quantity a correct revision must return for this window."""
    grade, reason, s0, s1 = _decide(inputs, parameters)
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    change = None
    if start is not None and end is not None:
        change = {"left": end[0] - start[0], "right": end[1] - start[1]}
    command = _record(inputs.get("motion_command"))
    tcp_start = _record(inputs.get("tcp_start"))
    tcp_end = _record(inputs.get("tcp_end"))
    p_start = _vec(tcp_start.get("position_world"), 3) if tcp_start else None
    p_end = _vec(tcp_end.get("position_world"), 3) if tcp_end else None
    target = _vec(command.get("target_position_world"), 3) if command else None
    g_start = _gap(tcp_start)
    g_end = _gap(tcp_end)
    g_command = _gap(command)
    # commanded displacement: needs a measured pose strictly before the command
    commanded = None
    commanded_unc = None
    if command is None or target is None or g_command is None:
        commanded_reason = "no_motion_command"
    elif p_start is None or g_start is None:
        commanded_reason = "no_tcp_sample"
    elif g_start > g_command:
        commanded = _distance(p_start, target)
        commanded_unc = max(parameters["pose_resolution_m"], 0.002 * commanded)
        commanded_reason = None
    else:
        commanded_reason = "tcp_after_command"
    # achieved displacement: needs two ordered TCP samples
    achieved = None
    achieved_unc = None
    if p_start is None and p_end is None:
        achieved_reason = "no_tcp_sample"
    elif p_end is None or p_start is None:
        achieved_reason = "single_tcp_sample"
    elif g_start is None or g_end is None or g_start == g_end:
        achieved_reason = "tcp_order_unavailable"
    else:
        achieved = _distance(p_start, p_end)
        achieved_unc = max(parameters["pose_resolution_m"], 0.002 * achieved)
        achieved_reason = None
    if achieved is None:
        ratio, ratio_reason = None, "achieved_unavailable"
    elif commanded is None:
        ratio, ratio_reason = None, "commanded_unavailable"
    elif commanded <= 0.0:
        ratio, ratio_reason = None, "commanded_zero"
    else:
        ratio, ratio_reason = achieved / commanded, None
    # articulated rotation: needs two ordered part estimates
    part_start = _record(inputs.get("part_start"))
    part_end = _record(inputs.get("part_end"))
    rotation = None
    rotation_unc = None
    if part_start is None and part_end is None:
        rotation_reason = "part_not_observable"
    elif part_start is None or part_end is None:
        rotation_reason = "single_part_observation"
    elif _gap(part_start) is None or _gap(part_end) is None or _gap(part_start) == _gap(part_end):
        rotation_reason = "part_order_unavailable"
    else:
        early, late = ((part_start, part_end) if _gap(part_start) > _gap(part_end)
                       else (part_end, part_start))
        rotation = _rotation_deg(early, late)
        rotation_unc = parameters["rotation_uncertainty_deg"] if rotation is not None else None
        rotation_reason = None if rotation is not None else "part_not_observable"
    return {
        "engagement": grade,
        "not_decided_reason": reason,
        "pad_state": {"left": s1[0], "right": s1[1]},
        "aperture_change_rad": change,
        "aperture_change_reason": None,
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": commanded_unc,
        "commanded_displacement_reason": commanded_reason,
        "achieved_displacement_m": achieved,
        "achieved_displacement_uncertainty_m": achieved_unc,
        "achieved_displacement_reason": achieved_reason,
        "displacement_ratio": ratio,
        "displacement_ratio_reason": ratio_reason,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "joint_rotation_reason": rotation_reason,
        "hinge_radius_m": None,
        "hinge_radius_reason": "unidentifiable_from_single_window",
    }


def _value_quality(error, free, bad):
    """1 while the error is inside the published resolution, 0 at the bad scale."""
    if error is None:
        return 0.0
    if error <= free:
        return 1.0
    if error >= bad or bad <= free:
        return 0.0
    return 1.0 - (error - free) / (bad - free)


def _measured_quality(value, uncertainty, reason, truth, truth_unc, parameters):
    """Quality of one measured-or-declared-unavailable quantity."""
    if truth is not None:
        number = _num(value)
        if number is None:
            return 0.0
        quality = _value_quality(abs(number - truth),
                                 parameters["displacement_free_m"],
                                 parameters["displacement_bad_m"])
        given = _num(uncertainty)
        if given is None or given <= 0.0 or given > parameters["uncertainty_max_m"]:
            quality = min(quality, 0.5)
        if reason is not None:
            quality = min(quality, 0.5)
        return quality
    if _num(value) is not None:
        return 0.0
    if _num(uncertainty) is not None:
        return 0.0
    if reason == truth_unc:
        return 1.0
    if reason is None:
        return 0.4
    return 0.5


def _rotation_quality(value, uncertainty, reason, truth, truth_unc, parameters):
    if truth is not None:
        number = _num(value)
        if number is None:
            return 0.0
        quality = _value_quality(abs(number - truth),
                                 parameters["rotation_free_deg"],
                                 parameters["rotation_bad_deg"])
        given = _num(uncertainty)
        if given is None or given <= 0.0 or given > parameters["rotation_uncertainty_max_deg"]:
            quality = min(quality, 0.5)
        if reason is not None:
            quality = min(quality, 0.5)
        return quality
    if _num(value) is not None or _num(uncertainty) is not None:
        return 0.0
    if reason == truth_unc:
        return 1.0
    if reason is None:
        return 0.4
    return 0.5


def _ratio_quality(value, reason, truth, truth_reason, parameters):
    if truth is not None:
        number = _num(value)
        if number is None:
            return 0.0
        quality = _value_quality(abs(number - truth),
                                 parameters["ratio_free"], parameters["ratio_bad"])
        if reason is not None:
            quality = min(quality, 0.5)
        return quality
    if _num(value) is not None:
        return 0.0
    if reason == truth_reason:
        return 1.0
    if reason is None:
        return 0.4
    return 0.5


def _decision_quality(output, truth_grade, truth_reason):
    grade = output.get("engagement")
    reason = output.get("not_decided_reason")
    if grade == truth_grade:
        agrees = (reason == truth_reason)
        return 1.0 if agrees else SAME_ACTION_CREDIT
    if grade not in GRADES or truth_grade not in GRADES:
        return 0.0
    if ACTION_BUCKET.get(grade) == ACTION_BUCKET.get(truth_grade):
        return SAME_ACTION_CREDIT
    return 0.0


COMPONENTS = ("engagement_decision_quality", "pad_state_quality",
              "aperture_change_quality", "commanded_displacement_quality",
              "achieved_displacement_quality", "displacement_ratio_quality",
              "joint_rotation_quality", "hinge_radius_quality")


def measure(output, inputs, parameters):
    """Shared pure measurement used by evaluate and by the output-quality check."""
    if not isinstance(output, dict):
        blank = {name: 0.0 for name in COMPONENTS}
        blank["window_valid"] = 0.0
        return 0.0, blank
    truth = _expected(inputs, parameters)
    decision = _decision_quality(output, truth["engagement"], truth["not_decided_reason"])

    pads = output.get("pad_state")
    pads = pads if isinstance(pads, dict) else {}
    pad_hits = [1.0 if pads.get(side) == truth["pad_state"][side] else 0.0
                for side in ("left", "right")]
    pad_quality = sum(pad_hits) / 2.0

    change = truth["aperture_change_rad"]
    claimed = output.get("aperture_change_rad")
    claimed = claimed if isinstance(claimed, dict) else {}
    aperture_quality = 1.0
    if change is None:
        aperture_quality = 0.0
    else:
        for side in ("left", "right"):
            number = _num(claimed.get(side))
            if number is None:
                aperture_quality = 0.0
                continue
            error = abs(number - change[side])
            quality = _value_quality(error, parameters["aperture_free_tol_rad"],
                                     parameters["aperture_bad_rad"])
            aperture_quality = min(aperture_quality, quality)
        if output.get("aperture_change_reason") is not None:
            aperture_quality = min(aperture_quality, SAME_ACTION_CREDIT)

    commanded_quality = _measured_quality(
        output.get("commanded_displacement_m"),
        output.get("commanded_displacement_uncertainty_m"),
        output.get("commanded_displacement_reason"),
        truth["commanded_displacement_m"],
        truth["commanded_displacement_reason"], parameters)
    achieved_quality = _measured_quality(
        output.get("achieved_displacement_m"),
        output.get("achieved_displacement_uncertainty_m"),
        output.get("achieved_displacement_reason"),
        truth["achieved_displacement_m"],
        truth["achieved_displacement_reason"], parameters)
    ratio_quality = _ratio_quality(
        output.get("displacement_ratio"), output.get("displacement_ratio_reason"),
        truth["displacement_ratio"], truth["displacement_ratio_reason"], parameters)
    rotation_quality = _rotation_quality(
        output.get("joint_rotation_deg"), output.get("joint_rotation_uncertainty_deg"),
        output.get("joint_rotation_reason"),
        truth["joint_rotation_deg"], truth["joint_rotation_reason"], parameters)
    hinge_quality = _rotation_quality(
        output.get("hinge_radius_m"), None, output.get("hinge_radius_reason"),
        truth["hinge_radius_m"], truth["hinge_radius_reason"], parameters)

    components = {"engagement_decision_quality": decision,
                  "pad_state_quality": pad_quality,
                  "aperture_change_quality": aperture_quality,
                  "commanded_displacement_quality": commanded_quality,
                  "achieved_displacement_quality": achieved_quality,
                  "displacement_ratio_quality": ratio_quality,
                  "joint_rotation_quality": rotation_quality,
                  "hinge_radius_quality": hinge_quality}
    assert tuple(components) == COMPONENTS
    score = min(min(components.values()), 1.0)
    measurements = dict(components)
    # diagnostic only: the window itself parsed into two ordered per-pad readings
    measurements["window_valid"] = 1.0
    return score, measurements


def classify_case(case, api):
    inputs = _inputs_of(case)
    if not isinstance(inputs, dict):
        return {"evaluation_status": "unscorable",
                "reason": "decoded public window inputs are unavailable"}
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return {"evaluation_status": "unscorable",
                "reason": "no two per-pad aperture readings, so the engagement grade has no evidence"}
    start_gap = inputs.get("aperture_start_gap")
    end_gap = inputs.get("aperture_end_gap")
    if (isinstance(start_gap, bool) or not isinstance(start_gap, int)
            or isinstance(end_gap, bool) or not isinstance(end_gap, int)
            or start_gap <= end_gap):
        return {"evaluation_status": "unscorable",
                "reason": "the two aperture readings are not an ordered window"}
    return {"evaluation_status": "quality",
            "reason": "decoded per-pad aperture window with public gaps; every measured or "
                      "unavailable quantity is checkable from the public inputs"}


def evaluate(output, case, api):
    parameters = api.parameters
    inputs = _inputs_of(case)
    score, measurements = measure(output, inputs if isinstance(inputs, dict) else {},
                                  parameters)
    return {"score": score, "measurements": measurements}


def check_effect(event, api):
    subject = event.subjects[0]
    inputs = subject.inputs if isinstance(subject.inputs, dict) else {}
    score, measurements = measure(subject.output, inputs, api.parameters)
    passed = score >= api.parameters["effect_min_quality"]
    return {"status": "pass" if passed else "fail",
            "measurements": measurements,
            "reason": "graded pinch window: decision, per-pad aperture change and named "
                      "unavailabilities reproduced from the public inputs"}
