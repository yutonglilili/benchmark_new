"""Independent evaluation of the graded pinch / articulated-motion estimator.

The reference is computed only from the public window inputs:

* the two per-pad start/end apertures decide the engagement grade, using the
  mechanical open limit (a parked pad = no contact) and the closed limit;
* a recorded motion command makes the window decidable even when its public-call
  gap equals the window-start gap (command issued at the window start);
* the per-pad aperture change is end-minus-start in radians;
* commanded displacement is the measured window-start TCP pose to commanded target
  distance, achieved displacement needs a distinct post-command measured TCP pose,
  and articulated rotation needs two ordered estimates of the same segmented part;
* hinge radius is not identifiable from one window.

Every quantity that the public window cannot measure must be null *and* carry a
named per-quantity unavailability; a fabricated number (including a zero) is a
functional defect, not a formatting detail.  Score is the minimum of the necessary
component qualities so a wrong decision or a wrong refusal can never be compensated
by correct side fields.
"""

import math

import numpy as np

GRADES = (
    "engaged_on_part",
    "one_pad_only",
    "empty_closed",
    "slipping",
    "insufficient_evidence",
)

QUANTITIES = (
    "commanded_displacement_m",
    "achieved_displacement_m",
    "displacement_ratio",
    "joint_rotation_deg",
    "hinge_radius_m",
)

DEFAULTS = {
    "open_limit_rad": 0.0415,
    "closed_limit_rad": 0.0035,
    "sane_min_rad": -1.0e-3,
    "sane_max_rad": 0.060,
    "aperture_change_tolerance_rad": 0.002,
    "commanded_displacement_tolerance_m": 0.010,
    "achieved_displacement_tolerance_m": 0.010,
    "ratio_tolerance": 0.25,
    "ratio_min_commanded_m": 0.02,
    "rotation_tolerance_deg": 10.0,
    "effect_min_quality": 0.85,
}


def _params(api):
    out = dict(DEFAULTS)
    given = getattr(api, "parameters", None) if api is not None else None
    if isinstance(given, dict):
        for key, value in given.items():
            if key in out:
                out[key] = value
    return out


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        item = float(value)
    except Exception:
        return None
    if not math.isfinite(item):
        return None
    return item


def _pads(value, n=2):
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    if array.size != n or not np.all(np.isfinite(array)):
        return None
    return array


def _pose(block, position_key, quaternion_key):
    if not isinstance(block, dict):
        return None
    position = _pads(block.get(position_key), 3)
    quaternion = _pads(block.get(quaternion_key), 4)
    if position is None or quaternion is None:
        return None
    norm = float(np.linalg.norm(quaternion))
    if not math.isfinite(norm) or norm < 1.0e-6:
        return None
    return position, quaternion / norm


def _gap(block):
    if not isinstance(block, dict):
        return None
    gap = block.get("gap_public_calls")
    if isinstance(gap, bool) or not isinstance(gap, (int, float)):
        return None
    if not math.isfinite(float(gap)) or float(gap) < 0:
        return None
    return int(gap)


def _yaw_deg(quaternion_wxyz):
    w, x, y, z = [float(v) for v in quaternion_wxyz]
    return math.degrees(math.atan2(2.0 * (w * z + x * y),
                                   1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(angle):
    while angle > 180.0:
        angle -= 360.0
    while angle <= -180.0:
        angle += 360.0
    return angle


def _pad_class(aperture, params):
    if aperture <= params["closed_limit_rad"]:
        return "closed"
    if aperture >= params["open_limit_rad"]:
        return "open"
    return "partial"


def _decision(inputs, params):
    """Independent engagement grade and quantity measurability from public inputs."""
    start = _pads(inputs.get("aperture_start_rad"))
    end = _pads(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return None

    truth = {
        "grade": None,
        "reason": None,
        "change": end - start,
        "commanded": None,
        "achieved": None,
        "ratio": None,
        "rotation": None,
        "measurable": {name: False for name in QUANTITIES},
    }

    low, high = params["sane_min_rad"], params["sane_max_rad"]
    if np.any(start < low) or np.any(start > high) or np.any(end < low) or np.any(end > high):
        truth["grade"] = "insufficient_evidence"
        truth["reason"] = "contradictory_evidence"
    else:
        command = _pose(inputs.get("motion_command"),
                        "target_position_world", "target_quaternion_wxyz")
        reference = _pose(inputs.get("tcp_reference"),
                          "position_world", "quaternion_xyzw")
        if command is None:
            truth["grade"] = "insufficient_evidence"
            truth["reason"] = "no_motion_commanded"
        else:
            end_class = [_pad_class(float(a), params) for a in end]
            start_class = [_pad_class(float(a), params) for a in start]
            open_n = end_class.count("open")
            closed_n = end_class.count("closed")
            if open_n == 2:
                if any(cls != "open" for cls in start_class):
                    truth["grade"] = "slipping"
                else:
                    truth["grade"] = "insufficient_evidence"
                    truth["reason"] = "no_pad_closure"
            elif open_n == 1:
                truth["grade"] = "one_pad_only"
            elif closed_n == 2:
                truth["grade"] = "empty_closed"
            else:
                truth["grade"] = "engaged_on_part"

    if command is not None and reference is not None:
        distance = float(np.linalg.norm(command[0] - reference[0]))
        if math.isfinite(distance):
            truth["commanded"] = distance
            truth["measurable"]["commanded_displacement_m"] = True

    if reference is not None:
        later = _pose(inputs.get("tcp_end"), "position_world", "quaternion_xyzw")
        if later is not None:
            later_gap = _gap(inputs.get("tcp_end"))
            ref_gap = _gap(inputs.get("tcp_reference"))
            if later_gap is not None and ref_gap is not None and later_gap < ref_gap:
                travelled = float(np.linalg.norm(later[0] - reference[0]))
                if math.isfinite(travelled):
                    truth["achieved"] = travelled
                    truth["measurable"]["achieved_displacement_m"] = True
                    if truth["commanded"] is not None and truth["commanded"] >= params["ratio_min_commanded_m"]:
                        truth["ratio"] = travelled / truth["commanded"]
                        truth["measurable"]["displacement_ratio"] = True

    first_part = _pose(inputs.get("part_start"), "center_world", "quaternion_wxyz")
    last_part = _pose(inputs.get("part_end"), "center_world", "quaternion_wxyz")
    if first_part is not None and last_part is not None:
        first_gap = _gap(inputs.get("part_start"))
        last_gap = _gap(inputs.get("part_end"))
        if first_gap is not None and last_gap is not None and first_gap > last_gap:
            truth["rotation"] = _wrap_deg(_yaw_deg(last_part[1]) - _yaw_deg(first_part[1]))
            truth["measurable"]["joint_rotation_deg"] = True

    return truth


def _change(value):
    if isinstance(value, dict):
        left = _num(value.get("left"))
        right = _num(value.get("right"))
        if left is None or right is None:
            return None
        return np.array([left, right], dtype=float)
    array = _pads(value)
    return array


def _named(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= 64


def _measure(output, inputs, params):
    """Shared functional measurement for evaluate() and check_effect()."""
    truth = _decision(inputs, params)
    if truth is None:
        raise ValueError("case inputs lack usable per-pad apertures")

    out = output if isinstance(output, dict) else {}
    grade = out.get("engagement")
    if not isinstance(grade, str) or grade not in GRADES:
        grade = None

    quality = {}
    quality["engagement_quality"] = 1.0 if grade == truth["grade"] else 0.0

    if truth["grade"] == "insufficient_evidence":
        reason = out.get("not_decided_reason")
        expected = truth["reason"]
        if grade != "insufficient_evidence":
            quality["refusal_reason_quality"] = 0.0
        elif isinstance(reason, str) and reason.strip().lower() == expected:
            quality["refusal_reason_quality"] = 1.0
        elif _named(reason):
            quality["refusal_reason_quality"] = 0.3
        else:
            quality["refusal_reason_quality"] = 0.0
    else:
        quality["refusal_reason_quality"] = 1.0

    candidate_change = _change(out.get("aperture_change_rad"))
    if candidate_change is None:
        quality["aperture_change_quality"] = 0.0
    else:
        error = float(np.max(np.abs(candidate_change - truth["change"])))
        quality["aperture_change_quality"] = max(
            0.0, 1.0 - error / float(params["aperture_change_tolerance_rad"]))

    accuracies = []
    if truth["measurable"]["commanded_displacement_m"]:
        value = _num(out.get("commanded_displacement_m"))
        accuracies.append(0.0 if value is None else max(
            0.0, 1.0 - abs(value - truth["commanded"])
            / float(params["commanded_displacement_tolerance_m"])))
    if truth["measurable"]["achieved_displacement_m"]:
        value = _num(out.get("achieved_displacement_m"))
        accuracies.append(0.0 if value is None else max(
            0.0, 1.0 - abs(value - truth["achieved"])
            / float(params["achieved_displacement_tolerance_m"])))
    if truth["measurable"]["displacement_ratio"]:
        value = _num(out.get("displacement_ratio"))
        accuracies.append(0.0 if value is None else max(
            0.0, 1.0 - abs(value - truth["ratio"]) / float(params["ratio_tolerance"])))
    if truth["measurable"]["joint_rotation_deg"]:
        value = _num(out.get("joint_rotation_deg"))
        accuracies.append(0.0 if value is None else max(
            0.0, 1.0 - abs(value - truth["rotation"])
            / float(params["rotation_tolerance_deg"])))
    quality["measured_quantity_accuracy"] = min(accuracies) if accuracies else 1.0

    unavailable = out.get("unavailable")
    if not isinstance(unavailable, dict):
        unavailable = {}
    states = []
    for name in QUANTITIES:
        value = _num(out.get(name))
        reason = unavailable.get(name)
        if truth["measurable"][name]:
            states.append(1.0 if (value is not None and not _named(reason)) else 0.0)
        elif value is not None:
            states.append(0.0)
        elif _named(reason):
            states.append(1.0)
        else:
            states.append(0.5)
    quality["unavailability_discipline"] = sum(states) / float(len(states))

    score = min(quality.values())
    details = dict(quality)
    details["reference_grade_code"] = float(GRADES.index(truth["grade"]))
    details["reference_commanded_displacement_m"] = (
        float(truth["commanded"]) if truth["commanded"] is not None else 0.0)
    details["reference_rotation_deg"] = (
        float(truth["rotation"]) if truth["rotation"] is not None else 0.0)
    return score, details, truth


def _case_inputs(case):
    if isinstance(case, dict):
        return case.get("inputs")
    return getattr(case, "inputs", None)


def classify_case(case, api):
    inputs = _case_inputs(case)
    if not isinstance(inputs, dict):
        return {"evaluation_status": "unscorable",
                "reason": "prepared case without decoded public inputs"}
    start = _pads(inputs.get("aperture_start_rad"))
    end = _pads(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return {"evaluation_status": "unscorable",
                "reason": "window without two per-pad aperture readings"}
    return {"evaluation_status": "quality",
            "reason": "per-pad start/end apertures with the recorded command and measured "
                      "TCP reference give an independent engagement grade and per-quantity "
                      "measurability; refusals are expressed in the normal schema"}


def evaluate(output, case, api):
    params = _params(api)
    inputs = _case_inputs(case)
    if not isinstance(inputs, dict):
        raise ValueError("case inputs unavailable")
    score, details, _truth = _measure(output, inputs, params)
    return {"score": float(score), "measurements": details}


def check_effect(event, api):
    params = _params(api)
    subjects = getattr(event, "subjects", None)
    if not subjects:
        return {"status": "unknown", "measurements": {}, "reason": "no subject output"}
    subject = subjects[0]
    output = getattr(subject, "output", None)
    inputs = getattr(subject, "inputs", None)
    if output is None or not isinstance(inputs, dict):
        return {"status": "unknown", "measurements": {},
                "reason": "no subject output or no public window inputs at this call"}
    score, details, truth = _measure(output, inputs, params)
    status = "pass" if score >= float(params["effect_min_quality"]) else "fail"
    return {"status": status,
            "measurements": details,
            "reason": "decided engagement/aperture/measured-quantity/unavailability quality "
                      "%.3f against the reference grade %s (score floor %.2f)"
                      % (score, truth["grade"], float(params["effect_min_quality"]))}
