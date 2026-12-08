"""Independent geometry critic for the frozen p01 grasp-attempt table contract.

Every reported quantity is recomputed from the prepared inputs with the
documented Lift2 TCP convention (quaternion XYZW, +X approach axis, world
frame). The critic never imports candidate code and never reads private
references: all declared inputs are public recorded values.
"""
import math

import numpy as np

try:
    from critic_math import direction_error, distance3, orientation_error_xyzw, score_result, effect_result
except ImportError:  # pragma: no cover - package import form
    from .critic_math import direction_error, distance3, orientation_error_xyzw, score_result, effect_result

TOL_ANGLE_RAD = 1e-6
TOL_LENGTH_M = 1e-9
TOL_COSINE = 1e-9
TOL_NORM_ERROR = 1e-12
ADMISSIBLE_DOWNWARD_COSINE = 0.62


def _field(case, name):
    if isinstance(case, dict):
        return case[name]
    return getattr(case, name)


def _vector(value, size, label):
    array = np.asarray(value, dtype=float).reshape(-1)
    if array.shape != (size,) or not np.isfinite(array).all():
        raise ValueError(label + " must be " + str(size) + " finite numbers")
    return array


def _rotation_xyzw(quaternion):
    """Rotation matrix R mapping TCP-local vectors to world for an XYZW quaternion."""
    q = _vector(quaternion, 4, "quaternion")
    norm = float(np.linalg.norm(q))
    if norm == 0.0:
        raise ValueError("zero quaternion")
    x, y, z, w = q / norm
    return np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
        [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
        [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
    ])


def _reference(candidates, standoff):
    """Independent per-candidate answer table derived only from the prepared inputs."""
    rows = []
    for position, recorded in enumerate(candidates):
        grasp_position = _vector(recorded["grasp_position_world"], 3, "grasp position")
        pregrasp_position = _vector(recorded["pregrasp_position_world"], 3, "pregrasp position")
        grasp_quaternion = _vector(recorded["grasp_quaternion_xyzw"], 4, "grasp quaternion")
        pregrasp_quaternion = _vector(recorded["pregrasp_quaternion_xyzw"], 4, "pregrasp quaternion")
        axis = _rotation_xyzw(grasp_quaternion)[:, 0]
        axis = axis / float(np.linalg.norm(axis))
        downward = float(np.clip(-axis[2], -1.0, 1.0))
        recomputed = grasp_position - standoff * axis
        rows.append(dict(
            position=position,
            axis=axis,
            downward_cosine=downward,
            standoff_m=float(np.linalg.norm(pregrasp_position - grasp_position)),
            pregrasp_residual_m=float(np.linalg.norm(pregrasp_position - recomputed)),
            recomputed_pregrasp=recomputed,
            pregrasp_quaternion=pregrasp_quaternion,
            quaternion_norm_error=abs(float(np.linalg.norm(grasp_quaternion)) - 1.0),
            admissible=downward >= ADMISSIBLE_DOWNWARD_COSINE,
        ))
    return rows


def _rejected(output, reason, measurements):
    measurements = dict(measurements)
    measurements["rejection_contract_ok"] = 1 if (
        isinstance(output, dict) and output.get("status") == "no_candidates"
        and isinstance(output.get("reason"), str) and output["reason"].strip()) else 0
    return score_result(0.0, False, measurements)


def evaluate(output, case, api):
    inputs = _field(case, "inputs")
    candidates = list(inputs.get("candidates") or [])
    standoff = float(inputs.get("standoff_m"))
    if not isinstance(output, dict):
        return _rejected(None, "output is not an object", {})
    if output.get("status") == "no_candidates":
        measurements = {"rejection_reason_characters": float(len(str(output.get("reason") or "")))}
        result = _rejected(output, "declared no-candidate rejection branch", measurements)
        return result
    if not candidates:  # a pose table was emitted for a case with no recorded candidate
        return score_result(0.0, False, {"rejection_contract_ok": 0,
                                         "candidate_count_error": 1.0 if output.get("candidate_count") else 0.0})
    reference = _reference(candidates, standoff)
    records = output.get("candidates")
    records = list(records) if isinstance(records, list) else []
    measurements = {}

    # structure: table length, emitted record count and recorded index order
    count_error = 0 if output.get("candidate_count") == len(reference) else 1
    if len(records) != len(reference):
        count_error += 1
    for position, record in enumerate(records[:len(reference)]):
        if not isinstance(record, dict) or record.get("index") != reference[position]["position"]:
            count_error += 1
    measurements["candidate_count_error"] = float(count_error)

    # geometry: every reported field against the independent recomputation
    geometry_error = 0
    compared = min(len(records), len(reference))
    for position in range(compared):
        record, expected = records[position], reference[position]
        if not isinstance(record, dict):
            geometry_error += 1
            continue
        try:
            if direction_error(record["approach_axis_world"], expected["axis"]) > TOL_ANGLE_RAD:
                geometry_error += 1
                continue
            if abs(float(record["downward_cosine"]) - expected["downward_cosine"]) > TOL_COSINE:
                geometry_error += 1
                continue
            if abs(float(record["standoff_distance_m"]) - expected["standoff_m"]) > TOL_LENGTH_M:
                geometry_error += 1
                continue
            if abs(float(record["pregrasp_residual_m"]) - expected["pregrasp_residual_m"]) > TOL_LENGTH_M:
                geometry_error += 1
                continue
            if distance3(record["recomputed_pregrasp_position_world"], expected["recomputed_pregrasp"]) > TOL_LENGTH_M:
                geometry_error += 1
                continue
            if orientation_error_xyzw(record["pregrasp_quaternion_xyzw"], expected["pregrasp_quaternion"]) > TOL_ANGLE_RAD:
                geometry_error += 1
                continue
            if abs(float(record["quaternion_norm_error"]) - expected["quaternion_norm_error"]) > TOL_NORM_ERROR:
                geometry_error += 1
        except (KeyError, TypeError, ValueError):
            geometry_error += 1
    geometry_error += abs(len(records) - len(reference))
    measurements["geometry_error_count"] = float(geometry_error)

    # decision: declared downward-approach admissibility and lowest-index selection
    decision_error = 0
    for position in range(compared):
        record, expected = records[position], reference[position]
        if not isinstance(record, dict) or record.get("admissible") is not expected["admissible"]:
            decision_error += 1
    admissible = [row["admissible"] for row in reference]
    selected = next((row["position"] for row in reference if row["admissible"]), None)
    if output.get("selected_index") != selected:
        decision_error += 1
    measurements["decision_error_count"] = float(decision_error)

    if selected is not None:
        measurements["selected_downward_cosine"] = float(reference[selected]["downward_cosine"])
    measurements["max_pregrasp_residual_m"] = float(max(row["pregrasp_residual_m"] for row in reference))
    measurements["admissible_candidate_fraction"] = float(sum(admissible) / len(admissible))

    structure_ok = count_error == 0
    geometry_ok = geometry_error == 0
    decision_ok = decision_error == 0
    total = len(reference)
    geometry_credit = max(0.0, 1.0 - geometry_error / float(total))
    score = 0.6 * geometry_credit + 0.2 * (1.0 if structure_ok else 0.0) + 0.2 * (1.0 if decision_ok else 0.0)
    ready = bool(structure_ok and geometry_ok and decision_ok and compared == total)
    return score_result(round(score, 12), ready, measurements)


def classify_case(case, api):
    inputs = _field(case, "inputs")
    candidates = inputs.get("candidates") if isinstance(inputs, dict) else None
    if not isinstance(candidates, list):
        return dict(evaluation_status="unscorable",
                    reason="prepared input does not declare a candidate array")
    if not candidates:
        return dict(evaluation_status="expected_rejection",
                    reason="recorded sample_grasp_pose observation returned no candidate pose, so the "
                           "documented no_candidates branch is the only admissible output")
    return dict(evaluation_status="quality",
                reason="recorded sample_grasp_pose observation carries " + str(len(candidates)) +
                       " aligned world-frame candidate pairs that are fully determined by public values")


def check_effect(event, api):
    checkpoint = getattr(event, "checkpoint", None)
    if checkpoint is None or getattr(checkpoint, "reached", None) is not True:
        return effect_result("unknown", {}, "checkpoint was not reached, so no pose table was available")
    subjects = [s for s in getattr(event, "subjects", []) if getattr(s, "subject_role", None) == "output"]
    if len(subjects) != 1:
        return effect_result("unknown", {}, "exactly one output subject is required to score the table")
    result = evaluate(getattr(subjects[0], "output", None),
                      dict(inputs=getattr(subjects[0], "inputs", None), context=getattr(event, "public_context", {})), api)
    measurements = {k: result["measurements"].get(k) for k in
                    ("candidate_count_error", "geometry_error_count", "decision_error_count")
                    if result["measurements"].get(k) is not None}
    status = "pass" if result["ready"] else "fail"
    return effect_result(status, measurements,
                         "recomputed pose table matches the declared interface" if result["ready"]
                         else "emitted pose table disagrees with the independent recomputation")
