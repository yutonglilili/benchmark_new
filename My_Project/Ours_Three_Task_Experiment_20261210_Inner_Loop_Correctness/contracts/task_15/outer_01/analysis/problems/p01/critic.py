"""Offline assessment of one grasp-candidate ranking decision for the orange cup.

The decision under test is which aligned sample_grasp_pose pair the consumer
should execute first (and in which order to retry the rest), given only public
observations: the returned candidate tables and the current observed cup surface.

Local functional completion (READY) requires the ranking to be a well formed
best-first permutation that selects an in-range candidate, the selected pair's
pregrasp standoff to stay inside the public sample_grasp_pose window, and the
selected gripper centre to lie on the cup rather than in free space outside the
cup's conservative collider box.  Among legal rankings the score prefers a
gripper centre on the cup's own upright axis and a closing axis perpendicular to
it, which is what lets the jaws straddle the cup wall.

Required private references (cup origin, orientation, collider) are used only to
judge the decision; they never enter the consumer's inputs.
"""
import math

import numpy as np

from critic_math import (axial_transverse, boundary_distance, direction_error,
                         distance3,
                         effect_result, finite_array, rotate_vector_xyzw,
                         score_result)

CANDIDATE_FIELDS = ("pregrasp_positions", "pregrasp_quaternions_xyzw",
                    "grasp_positions", "grasp_quaternions_xyzw")
GATE_PARAMETERS = (("selection_index_violation", "selection_index_violation_max"),
                   ("standoff_violation_m", "standoff_violation_max_m"),
                   ("cup_volume_exterior_violation_m",
                    "cup_volume_exterior_violation_max_m"))


def _field(value, name):
    if isinstance(value, dict):
        return value.get(name)
    return getattr(value, name, None)


def _matrix(value, columns, label):
    array = finite_array(value)
    if array.size == 0 and array.ndim == 1:
        array = array.reshape((0, columns))
    if array.ndim != 2 or array.shape[1] != columns:
        raise ValueError(label + ": expected shape (K, " + str(columns) + ")")
    return array


def candidate_tables(inputs):
    """Validate and return the aligned candidate tables and the observed cloud."""
    if not isinstance(inputs, dict):
        raise ValueError("case inputs must be an object")
    tables = {name: _matrix(inputs[name], 4 if name.endswith("quaternions_xyzw") else 3, name)
              for name in CANDIDATE_FIELDS}
    cloud = _matrix(inputs["observed_cloud"], 3, "observed_cloud")
    if len({tables[name].shape[0] for name in CANDIDATE_FIELDS}) != 1:
        raise ValueError("aligned candidate tables have different lengths")
    return tables, cloud


def _resolve(api, name):
    try:
        reference = api.resolve(name)
    except (KeyError, ValueError):
        return None
    return reference if getattr(reference, "available", False) else None


def cup_geometry(api):
    """Cup origin (3,), XYZW orientation (4,) and collider AABB (2, 3), or None."""
    origin = _resolve(api, "cup_origin")
    orientation = _resolve(api, "cup_orientation")
    collider = _resolve(api, "cup_collider")
    if origin is None or orientation is None or collider is None:
        return None
    return (finite_array(origin.value, (3,)),
            finite_array(orientation.value, (4,)),
            finite_array(collider.value, (2, 3)))


def cup_axis(orientation_xyzw):
    """The cup's own upright body axis in world coordinates.

    The orientation maps cup-body vectors to world.  Its upright axis is the body
    axis whose world image is most nearly vertical, signed upward; the rotation
    matrix's third row cannot vanish, so this axis is always well defined.
    """
    images = np.stack([rotate_vector_xyzw(orientation_xyzw, direction)
                       for direction in np.eye(3)])
    upright = images[int(np.argmax(np.abs(images[:, 2])))]
    return upright if upright[2] >= 0 else -upright


def _branch(output):
    """Return the declared output branch, raising only for hard contract errors."""
    if not isinstance(output, dict):
        output = {name: _field(output, name)
                  for name in ("selection_index", "ranking", "status", "reason")
                  if _field(output, name) is not None}
    normal = "selection_index" in output or "ranking" in output
    rejection = "status" in output or "reason" in output
    if normal and rejection:
        raise ValueError("output mixes normal and rejection fields")
    if rejection:
        if output.get("status") != "no_candidate" or not isinstance(output.get("reason"), str) \
                or not output["reason"].strip():
            raise ValueError("rejection output requires status 'no_candidate' and a nonempty reason")
        return "rejection", output
    if not normal:
        raise ValueError("output is neither the normal nor the rejection branch")
    selection, ranking = output.get("selection_index"), output.get("ranking")
    if not isinstance(selection, int) or isinstance(selection, bool) or selection < 0:
        raise ValueError("selection_index must be a nonnegative integer")
    if not isinstance(ranking, list) or not ranking:
        raise ValueError("ranking must be a nonempty list of candidate indices")
    if any(not isinstance(index, int) or isinstance(index, bool) or index < 0 for index in ranking):
        raise ValueError("ranking must contain nonnegative integers")
    return "normal", output


def measure(inputs, output, api):
    """All applicable measurements for one output; hard contract errors raise."""
    tables, cloud = candidate_tables(inputs)
    count = tables["grasp_positions"].shape[0]
    geometry = cup_geometry(api)
    branch, payload = _branch(output)
    measurements = {"candidate_count": float(count),
                    "observed_cloud_points": float(cloud.shape[0])}
    if branch == "rejection":
        return measurements
    selection = payload["selection_index"]
    ranking = list(payload["ranking"])
    violation = 0.0
    if selection >= count:
        violation += 1.0
    if sorted(ranking) != list(range(count)):
        violation += 1.0
    if ranking[0] != selection:
        violation += 1.0
    measurements["selection_index_violation"] = violation
    if selection >= count:
        return measurements
    grasp = tables["grasp_positions"][selection]
    quaternion = tables["grasp_quaternions_xyzw"][selection]
    pregrasp = tables["pregrasp_positions"][selection]
    standoff = distance3(pregrasp, grasp)
    low = float(api.parameters["standoff_window_min_m"])
    high = float(api.parameters["standoff_window_max_m"])
    measurements["standoff_violation_m"] = max(0.0, low - standoff) + max(0.0, standoff - high)
    if geometry is None:
        return measurements
    origin, orientation, collider = geometry
    axis = cup_axis(orientation)
    _, lateral = axial_transverse(grasp, origin, axis)
    closing = rotate_vector_xyzw(quaternion, (0.0, 1.0, 0.0))
    approach = rotate_vector_xyzw(quaternion, (1.0, 0.0, 0.0))
    measurements["lateral_offset_from_cup_axis_m"] = float(lateral)
    measurements["closing_axis_perpendicular_error_deg"] = abs(
        90.0 - math.degrees(direction_error(closing, axis)))
    measurements["approach_axis_to_cup_axis_deg"] = math.degrees(
        direction_error(approach, axis))
    measurements["cup_volume_exterior_violation_m"] = max(
        0.0, boundary_distance(grasp, collider) - float(api.parameters["cup_volume_margin_m"]))
    if cloud.shape[0]:
        measurements["grasp_to_observed_cloud_m"] = float(
            min(distance3(grasp, point) for point in cloud))
    return measurements


def gate_ready(measurements, api):
    """Strict local functional completion from the declared necessary gates."""
    for metric, parameter in GATE_PARAMETERS:
        value = measurements.get(metric)
        if value is None:
            return False
        if float(value) > float(api.parameters[parameter]):
            return False
    return True


def rank_score(measurements, api):
    """Monotone preference over legal rankings; zero when nothing was ranked."""
    lateral = measurements.get("lateral_offset_from_cup_axis_m")
    perpendicular = measurements.get("closing_axis_perpendicular_error_deg")
    violation = measurements.get("selection_index_violation")
    if lateral is None or perpendicular is None or violation is None:
        return 0.0
    score = 1.0 / (1.0 + float(api.parameters["score_lateral_scale"]) * float(lateral))
    score *= 1.0 / (1.0 + float(api.parameters["score_perpendicular_scale"])
                    * float(perpendicular))
    return score / (1.0 + float(violation))


def classify_case(case, api):
    inputs = _field(case, "inputs")
    try:
        tables, _ = candidate_tables(inputs)
    except (KeyError, TypeError, ValueError) as exc:
        return {"evaluation_status": "unscorable",
                "reason": "public candidate tables are not decodable: " + str(exc)}
    if tables["grasp_positions"].shape[0] == 0:
        return {"evaluation_status": "expected_rejection",
                "reason": "sample_grasp_pose returned zero aligned candidate pairs, so the "
                          "no_candidate rejection is the only valid output for this view"}
    missing = [name for name in ("cup_origin", "cup_orientation", "cup_collider")
               if _resolve(api, name) is None]
    if missing:
        return {"evaluation_status": "unscorable",
                "reason": "required cup geometry unavailable: " + ", ".join(missing)}
    return {"evaluation_status": "quality",
            "reason": "aligned candidate pairs and the current view are available, and the "
                      "independent cup geometry needed to judge the choice is available"}


def evaluate(output, case, api):
    inputs = _field(case, "inputs")
    measurements = measure(inputs, output, api)
    if "selection_index_violation" not in measurements:
        correct = float(measurements["candidate_count"]) == 0.0
        return score_result(1.0 if correct else 0.0, False, measurements)
    return score_result(rank_score(measurements, api), gate_ready(measurements, api),
                        measurements)


def check_effect(event, api):
    if _field(event, "goal_kind") != "output_quality":
        return effect_result("unknown",
                            reason="this critic declares no execution checkpoint")
    subjects = _field(event, "subjects") or []
    subject = next((item for item in subjects
                    if _field(item, "subject_role") == "output"), None)
    if subject is None:
        return effect_result("unknown", reason="the checkpoint carries no output subject")
    measurements = measure(_field(subject, "inputs"), _field(subject, "output"), api)
    if "cup_volume_exterior_violation_m" not in measurements:
        return effect_result("fail", measurements,
                            "no ranked candidate with the required cup geometry is available "
                            "at this checkpoint")
    return effect_result("pass" if gate_ready(measurements, api) else "fail", measurements,
                        "same local gate assessment as evaluate, recomputed from the "
                        "checkpoint-visible inputs and output")
