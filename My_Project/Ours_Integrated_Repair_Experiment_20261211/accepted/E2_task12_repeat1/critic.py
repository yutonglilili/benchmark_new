"""Independent critic for the one-window per-pad pinch engagement contract.

Everything is recomputed from the public prepared inputs: the two per-pad
aperture readings at window start and window end, the measured TCP reference
pose with its public-call gap, the recorded motion command with its gap, and the
optional part observations. The candidate output is judged against that
recomputation, never against a candidate-reported confidence or provenance.

Grade rule (frozen in target.json output_description, identical whether the
command lands strictly inside the window or exactly at its start):
  1. slipping          - a pad deflected at start is back at the open limit at end
  2. engaged_on_part   - both pads end deflected
  3. one_pad_only      - exactly one pad ends deflected
  4. empty_closed      - neither pad ends deflected
Pad end state: open_limit (>= 0.0435 rad), closed_limit (<= 0.0030 rad),
deflected (strictly between).
"""
import math

try:
    from critic_math import distance3, effect_result
except ImportError:  # pragma: no cover - package-relative import
    from .critic_math import distance3, effect_result

OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0030
APERTURE_MAX_RAD = 0.06
APERTURE_TOL_RAD = 1e-4
APERTURE_SCALE_RAD = 5e-3
COMMANDED_TOL_M = 2e-3
COMMANDED_SCALE_M = 5e-2
DEFAULT_PASS_SCORE = 0.85

WEIGHT_ENGAGEMENT = 0.40
WEIGHT_PAD_STATE = 0.20
WEIGHT_APERTURE = 0.10
WEIGHT_DISCIPLINE = 0.20
WEIGHT_COMMANDED = 0.10

# A named unavailability must not be a placeholder that hides "not measured".
PLACEHOLDER_REASONS = {"", "0", "0.0", "none", "null", "nan", "n/a", "na", "unknown",
                       "measured", "measured_zero", "zero", "not_measured"}

SIDES = ("left", "right")


def _inputs(case):
    if isinstance(case, dict):
        value = case.get("inputs")
    else:
        value = getattr(case, "inputs", None)
    return value if isinstance(value, dict) else {}


def _is_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _vector(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    items = [float(x) for x in value] if all(_is_number(float(x)) for x in value) else None
    if items is None or not all(math.isfinite(x) for x in items):
        return None
    return items


def _named_reason(value):
    if not isinstance(value, str):
        return False
    token = value.strip().lower()
    return bool(token) and token not in PLACEHOLDER_REASONS


def pad_state(value):
    if value >= OPEN_LIMIT_RAD:
        return "open_limit"
    if value <= CLOSED_LIMIT_RAD:
        return "closed_limit"
    return "deflected"


def _apertures(inputs):
    start = _vector(inputs.get("aperture_start_rad"), 2)
    end = _vector(inputs.get("aperture_end_rad"), 2)
    if start is None or end is None:
        return None
    if not all(0.0 <= v <= APERTURE_MAX_RAD for v in list(start) + list(end)):
        return None
    return start, end


def expected_grade(start, end):
    for before, after in zip(start, end):
        if pad_state(before) == "deflected" and pad_state(after) == "open_limit":
            return "slipping"
    states = [pad_state(v) for v in end]
    if all(state == "deflected" for state in states):
        return "engaged_on_part"
    if sum(state == "deflected" for state in states) == 1:
        return "one_pad_only"
    return "empty_closed"


def _two_part_observations(inputs):
    start, end = inputs.get("part_start"), inputs.get("part_end")
    for observation in (start, end):
        if not isinstance(observation, dict):
            return False
        center = _vector(observation.get("center_world"), 3)
        quaternion = _vector(observation.get("quaternion_wxyz"), 4)
        if center is None or quaternion is None or not any(quaternion):
            return False
    first, second = start.get("gap_public_calls"), end.get("gap_public_calls")
    return _is_number(first) and _is_number(second) and second > first


def _commanded(inputs, command):
    unmeasured = {"kind": "unmeasured", "uncertainty": "uncertainty_m"}
    reference = inputs.get("tcp_reference")
    if not isinstance(reference, dict):
        return unmeasured
    position = _vector(reference.get("position_world"), 3)
    target = _vector(command.get("target_position_world"), 3)
    if position is None or target is None:
        return unmeasured
    reference_gap = reference.get("gap_public_calls")
    command_gap = command.get("gap_public_calls")
    if not (_is_number(reference_gap) and _is_number(command_gap)) or reference_gap > command_gap:
        return unmeasured
    return {"kind": "measured", "uncertainty": "uncertainty_m",
            "value": float(distance3(position, target))}


def case_spec(inputs):
    """Recompute the expected grade, pad states, changes and quantity discipline."""
    apertures = _apertures(inputs)
    if apertures is None:
        return {"rejection": "contradictory_aperture_readings",
                "reason": "missing, non-finite or out-of-range per-pad aperture reading"}
    start, end = apertures
    command = inputs.get("motion_command")
    if not isinstance(command, dict) or _vector(command.get("target_position_world"), 3) is None:
        return {"rejection": "no_commanded_motion_in_window",
                "reason": "the window carries no recorded commanded target"}
    quantities = {
        "commanded_displacement_m": _commanded(inputs, command),
        "achieved_displacement_m": {"kind": "unmeasured", "uncertainty": "uncertainty_m"},
        "displacement_ratio": {"kind": "unmeasured", "uncertainty": "uncertainty"},
        "joint_rotation_deg": ({"kind": "measured", "uncertainty": "uncertainty_deg",
                                "sign_convention": True}
                               if _two_part_observations(inputs) else
                               {"kind": "unmeasured", "uncertainty": "uncertainty_deg"}),
        "hinge_radius_m": {"kind": "unmeasured", "uncertainty": "uncertainty_m"},
    }
    return {
        "rejection": None,
        "grade": expected_grade(start, end),
        "states": {side: pad_state(end[index]) for index, side in enumerate(SIDES)},
        "changes": {side: end[index] - start[index] for index, side in enumerate(SIDES)},
        "quantities": quantities,
    }


def quantity_ok(entry, spec):
    if not isinstance(entry, dict):
        return False
    value = entry.get("value")
    uncertainty = entry.get(spec["uncertainty"])
    if spec["kind"] == "unmeasured":
        return value is None and uncertainty is None and _named_reason(entry.get("reason"))
    if not _is_number(value) or not _is_number(uncertainty) or uncertainty <= 0.0:
        return False
    if entry.get("reason") is not None:
        return False
    if spec.get("sign_convention") and not _named_reason(entry.get("sign_convention")):
        return False
    return True


def _aperture_score(output, spec):
    change = output.get("aperture_change_rad")
    per_pad, errors = [], []
    for side in SIDES:
        value = change.get(side) if isinstance(change, dict) else None
        if not _is_number(value):
            per_pad.append(0.0)
            continue
        error = abs(value - spec["changes"][side])
        errors.append(error)
        if error <= APERTURE_TOL_RAD:
            per_pad.append(1.0)
        else:
            per_pad.append(max(0.0, 1.0 - error / APERTURE_SCALE_RAD))
    return sum(per_pad) / len(per_pad), (max(errors) if len(errors) == len(SIDES) else None)


def score_normal(output, inputs, spec):
    """Score one decidable window; a refusal or an unusable object scores near zero."""
    if not isinstance(output, dict):
        output = {}
    measurements = {}

    grade_ok = 1.0 if output.get("engagement") == spec["grade"] else 0.0
    measurements["engagement_agreement"] = grade_ok

    pads = output.get("pads")
    correct = 0
    for side in SIDES:
        entry = pads.get(side) if isinstance(pads, dict) else None
        if isinstance(entry, dict) and entry.get("end_state") == spec["states"][side]:
            correct += 1
    measurements["pad_state_agreement"] = correct / len(SIDES)

    aperture, aperture_error = _aperture_score(output, spec)
    measurements["aperture_change_agreement"] = aperture
    measurements["aperture_change_error_rad"] = aperture_error

    discipline = [1.0 if quantity_ok(output.get(name), quantity) else 0.0
                  for name, quantity in spec["quantities"].items()]
    measurements["quantity_discipline"] = sum(discipline) / len(discipline)

    commanded = spec["quantities"]["commanded_displacement_m"]
    if commanded["kind"] == "measured":
        entry = output.get("commanded_displacement_m")
        value = entry.get("value") if isinstance(entry, dict) else None
        if _is_number(value):
            error = abs(value - commanded["value"])
            measurements["commanded_displacement_error_m"] = error
            commanded_score = (1.0 if error <= COMMANDED_TOL_M else
                               max(0.0, 1.0 - error / COMMANDED_SCALE_M))
        else:
            measurements["commanded_displacement_error_m"] = None
            commanded_score = 0.0
    else:
        measurements["commanded_displacement_error_m"] = None
        commanded_score = 1.0 if quantity_ok(output.get("commanded_displacement_m"),
                                             commanded) else 0.0
    measurements["commanded_displacement_agreement"] = commanded_score

    score = (WEIGHT_ENGAGEMENT * grade_ok
             + WEIGHT_PAD_STATE * measurements["pad_state_agreement"]
             + WEIGHT_APERTURE * aperture
             + WEIGHT_DISCIPLINE * measurements["quantity_discipline"]
             + WEIGHT_COMMANDED * commanded_score)
    return float(score), measurements


def rejection_ok(output, spec):
    return isinstance(output, dict) and output.get("rejected_reason") == spec["rejection"]


def classify_case(case, api):
    spec = case_spec(_inputs(case))
    if spec["rejection"] is not None:
        return {"evaluation_status": "expected_rejection", "reason": spec["reason"]}
    return {"evaluation_status": "quality",
            "reason": "a recorded command and two per-pad aperture readings window the "
                      "same public captures, so the engagement grade is decidable from "
                      "the per-pad end states"}


def evaluate(output, case, api):
    inputs = _inputs(case)
    spec = case_spec(inputs)
    if spec["rejection"] is not None:
        ok = rejection_ok(output, spec)
        return {"score": 1.0 if ok else 0.0,
                "measurements": {"rejection_agreement": 1.0 if ok else 0.0}}
    score, measurements = score_normal(output, inputs, spec)
    return {"score": score, "measurements": measurements}


def check_effect(event, api):
    subject = event.subjects[0]
    inputs = _inputs(subject)
    output = subject.get("output") if isinstance(subject, dict) else subject.output
    spec = case_spec(inputs)
    if spec["rejection"] is not None:
        ok = rejection_ok(output, spec)
        score, measurements = (1.0 if ok else 0.0), {"rejection_agreement": 1.0 if ok else 0.0}
    else:
        score, measurements = score_normal(output, inputs, spec)
    parameters = getattr(api, "parameters", None) or {}
    threshold = parameters.get("functional_pass_score", DEFAULT_PASS_SCORE)
    status = "pass" if score >= threshold else "fail"
    reason = ("decided engagement grade, per-pad open/closed/deflected decode and named "
              "per-quantity unavailability agree with the public window"
              if status == "pass" else
              "returned output disagrees with the recomputed pad response or hides an "
              "unmeasured quantity behind a bare null")
    return effect_result(status, measurements, reason)
