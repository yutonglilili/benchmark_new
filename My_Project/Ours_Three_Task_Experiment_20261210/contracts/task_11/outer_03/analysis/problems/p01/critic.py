"""Offline evaluation of a drawer-front probe ladder for the Lift2 TCP.

The unit of evaluation is one public ``get_object_pose`` capture (the segmented
world-frame ``points_world`` cloud plus its partial OBB metadata) and one
candidate output: an outward normal and an ordered list of 2-4 contact probes
(``position_world``, ``quaternion_xyzw``) in the declared ``lift2_tcp`` frame
(+X approach, +Y finger opening, +Z binormal, gripper centre, world metres).

Every measurement is recomputed here from the public cloud and the declared
output; nothing is taken from a candidate-reported score, confidence or plan.
The necessary gates reject a ladder that is not plane-locked, not measured on
the segmented surface, not separated, not approached from outside, or not a
unit-normal/unit-quaternion contact proposal. The two ranking metrics score a
ladder that already passed the gates: how distinguishable its wrist rolls are
about the approach axis, and how much of the measured front band it covers.
Abstention (null normal and null probes with a reason) is legal, is never
READY, and yields no gate measurements at all.
"""
import math

import numpy as np

from critic_math import effect_result, finite_array, rotate_vector_xyzw, score_result

APPROACH_AXIS = np.array([1.0, 0.0, 0.0])
FINGER_AXIS = np.array([0.0, 1.0, 0.0])
_MINIMUM_GATE = ("probe_count", "min_probe_separation_m", "min_approach_cosine")
_MAXIMUM_GATE = ("max_probe_plane_offset_m", "max_probe_surface_distance_m",
                 "normal_unit_error_ppm", "max_probe_quaternion_unit_error_ppm")
_GATE_PARAMETER = {"probe_count": "min_probe_count",
                   "min_probe_separation_m": "min_probe_separation_m",
                   "max_probe_plane_offset_m": "max_probe_plane_offset_m",
                   "min_approach_cosine": "min_approach_cosine",
                   "max_probe_surface_distance_m": "max_probe_surface_distance_m",
                   "normal_unit_error_ppm": "normal_unit_error_ppm",
                   "max_probe_quaternion_unit_error_ppm": "max_probe_quaternion_unit_error_ppm"}


def _parameter(api, name):
    """Read a caller-declared literal; no Python default threshold exists."""
    value = api.parameters[name]
    if type(value) not in (int, float) or not math.isfinite(float(value)):
        raise ValueError("declared parameter is not a finite number: " + name)
    return float(value)


def _unit(vector):
    value = finite_array(vector, (3,))
    length = float(np.linalg.norm(value))
    if length == 0.0:
        raise ValueError("zero direction")
    return value / length


def _case_inputs(case):
    """Read the public inputs from the Host case object or a plain public dict."""
    inputs = case.get("inputs") if isinstance(case, dict) else getattr(case, "inputs", None)
    return inputs if isinstance(inputs, dict) else None


def _cloud(inputs):
    points = finite_array(inputs["points_world"])
    if points.ndim != 2 or points.shape[1] != 3 or points.shape[0] < 1:
        raise ValueError("points_world must be a nonempty (N, 3) array")
    return points


def _offsets(positions, origin, axis):
    delta = np.asarray(positions, dtype=float) - np.asarray(origin, dtype=float)
    return delta @ axis


def _surface_distances(positions, cloud):
    distances = []
    for position in positions:
        point = finite_array(position, (3,))
        distances.append(float(np.min(np.linalg.norm(cloud - point, axis=1))))
    return distances


def _finger_axes(quaternions, axis):
    """Probe +Y (finger) axes projected perpendicular to the declared normal."""
    result = []
    for quaternion in quaternions:
        finger = rotate_vector_xyzw(quaternion, FINGER_AXIS)
        finger = finger - float(np.dot(finger, axis)) * axis
        length = float(np.linalg.norm(finger))
        if length > 1e-6:
            result.append(finger / length)
    return result


def _roll_diversity_deg(axes):
    """Smallest pairwise finger-axis angle; a flipped finger axis is symmetric."""
    if len(axes) < 2:
        return 0.0
    worst = 90.0
    for first in range(len(axes)):
        for second in range(first + 1, len(axes)):
            cosine = abs(float(np.dot(axes[first], axes[second])))
            worst = min(worst, math.degrees(math.acos(min(1.0, max(-1.0, cosine)))))
    return round(worst, 6)


def measure_output(output, case, api):
    """Recompute the declared metrics, or return None for a legal abstention."""
    if not isinstance(output, dict):
        raise ValueError("candidate output must be an object")
    normal, probes = output.get("outward_normal_world"), output.get("probes")
    if normal is None or probes is None:
        return None
    if not isinstance(probes, list) or not probes:
        return None
    axis = _unit(normal)
    positions = [finite_array(probe["position_world"], (3,)) for probe in probes]
    quaternions = [finite_array(probe["quaternion_xyzw"], (4,)) for probe in probes]
    inputs = _case_inputs(case)
    if inputs is None:
        raise ValueError("the case carries no public get_object_pose inputs object")
    cloud = _cloud(inputs)

    measurements = {
        "probe_count": float(len(positions)),
        "normal_unit_error_ppm": round(abs(float(np.linalg.norm(finite_array(normal, (3,)))) - 1.0) * 1e6, 6),
        "max_probe_quaternion_unit_error_ppm": round(
            max(abs(float(np.linalg.norm(quaternion)) - 1.0) for quaternion in quaternions) * 1e6, 6),
        "max_probe_plane_offset_m": round(
            float(max(abs(value) for value in _offsets(positions, positions[0], axis))), 9),
        "max_probe_surface_distance_m": round(max(_surface_distances(positions, cloud)), 9),
        "min_approach_cosine": round(min(
            float(np.dot(_unit(rotate_vector_xyzw(quaternion, APPROACH_AXIS)), -axis))
            for quaternion in quaternions), 6),
    }
    if len(positions) >= 2:
        separations = [float(np.linalg.norm(positions[first] - positions[second]))
                       for first in range(len(positions))
                       for second in range(first + 1, len(positions))]
        measurements["min_probe_separation_m"] = round(min(separations), 9)
        measurements["contact_spread_m"] = round(float(np.mean(separations)), 9)
        measurements["probe_roll_diversity_deg"] = _roll_diversity_deg(_finger_axes(quaternions, axis))

    cloud_offsets = _offsets(cloud, positions[0], axis)
    tolerance = _parameter(api, "max_probe_plane_offset_m")
    measurements["outward_side_occupancy"] = round(float(np.mean(cloud_offsets > 0.05)), 6)
    measurements["probe_plane_point_count"] = float(np.count_nonzero(np.abs(cloud_offsets) <= tolerance))
    return measurements


def _gate_failures(measurements, api):
    """Every necessary gate must be present and pass; a missing value fails."""
    failures = []
    for metric, parameter in _GATE_PARAMETER.items():
        limit = _parameter(api, parameter)
        value = measurements.get(metric)
        if value is None:
            failures.append(metric)
            continue
        passed = value <= limit if metric in _MAXIMUM_GATE else value >= limit
        if not passed:
            failures.append(metric)
    return failures


def _score(measurements):
    """Bounded comparative quality of an already gate-passing ladder."""
    roll = float(measurements.get("probe_roll_diversity_deg") or 0.0)
    spread = float(measurements.get("contact_spread_m") or 0.0)
    if roll < 0.0 or spread < 0.0:
        raise ValueError("nonnegative ranking metric expected")
    return 0.75 * roll / (roll + 60.0) + 0.25 * spread / (spread + 0.10)


def classify_case(case, api):
    """A case is scorable only when the public capture can support a ladder."""
    inputs = _case_inputs(case)
    if inputs is None:
        return {"evaluation_status": "unscorable",
                "reason": "the case carries no public get_object_pose inputs object"}
    try:
        cloud = _cloud(inputs)
        finite_array(inputs["obb_center_world"], (3,))
        extent = finite_array(inputs["obb_extent_m"], (3,))
        finite_array(inputs["obb_quaternion_wxyz"], (4,))
    except (KeyError, TypeError, ValueError):
        return {"evaluation_status": "unscorable",
                "reason": "the capture lacks finite points_world, OBB centre, extent or WXYZ quaternion"}
    if cloud.shape[0] < 60:
        return {"evaluation_status": "unscorable",
                "reason": "only %d measured surface points; fewer than the 60 needed for a "
                          "front-band ladder" % cloud.shape[0]}
    if float(np.max(extent)) < 0.10:
        return {"evaluation_status": "unscorable",
                "reason": "partial visible extent is below 0.10 m, too small to place a "
                          "separated contact ladder"}
    entity, camera, frame = inputs.get("target_entity"), inputs.get("input_camera"), inputs.get("input_frame")
    if not isinstance(entity, str) or not entity.strip():
        return {"evaluation_status": "unscorable", "reason": "the capture names no target entity"}
    if not isinstance(camera, str) or not camera.strip():
        return {"evaluation_status": "unscorable", "reason": "the capture names no input camera"}
    if type(frame) is not int:
        return {"evaluation_status": "unscorable", "reason": "the capture has no integer frame index"}
    return {"evaluation_status": "quality",
            "reason": "%d measured front-band points with a usable OBB and capture metadata"
                      % cloud.shape[0]}


def evaluate(output, case, api):
    """READY only for a ladder that passes every necessary gate."""
    measurements = measure_output(output, case, api)
    if measurements is None:
        return score_result(0.0, False, {})
    failures = _gate_failures(measurements, api)
    if failures:
        return score_result(0.0, False, measurements)
    return score_result(_score(measurements), True, measurements)


def check_effect(event, api):
    """Only the declared output-quality checkpoint is evaluated."""
    if getattr(event, "goal_kind", None) != "output_quality":
        return effect_result("unknown", reason="this critic declares no execution_effect checkpoint")
    subjects = [subject for subject in (getattr(event, "subjects", None) or [])
                if getattr(subject, "subject_role", None) == "output"]
    if not subjects:
        return effect_result("unknown", reason="no subject output is visible at this checkpoint")
    output, inputs = subjects[0].output, subjects[0].inputs
    if not isinstance(output, dict) or not isinstance(inputs, dict) or "points_world" not in inputs:
        return effect_result("unknown",
                             reason="the subject output or its public capture is absent at this checkpoint")
    measurements = measure_output(output, {"inputs": inputs}, api)
    if measurements is None:
        return effect_result("fail", {},
                             "the tool abstained: it produced no outward normal and no probe ladder")
    failures = _gate_failures(measurements, api)
    if failures:
        return effect_result("fail", measurements,
                             "necessary probe-ladder gates failed: " + ", ".join(failures))
    return effect_result("pass", measurements,
                         "every necessary probe-ladder gate passed at the output-quality checkpoint")
