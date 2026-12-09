"""Evaluation of the drawer-front contact-ladder capability (problem p01).

Only declared, independently observable geometry of one public segmented front
cloud and the candidate ladder built from it is measured. The critic never runs
the candidate and never claims grasp contact, drawer motion or task success.

Frames/units follow the declared interfaces: points and positions are world
metres, ``outward_normal_world`` is a world direction and probe quaternions are
Lift2 TCP XYZW rotations whose local +X is the approach axis. An active
right-handed rotation maps TCP-local vectors into the world frame.
"""
import math
from types import SimpleNamespace

import numpy as np

from critic_math import (direction_error, distance3, effect_result, finite_array,
                         rotate_vector_xyzw, score_result)

# name, comparison, parameter: every entry is a necessary condition.
GATES = (("probe_count", "ge", "min_probe_count"),
         ("normal_unit_error", "le", "unit_error_tolerance"),
         ("max_probe_plane_offset_m", "le", "plane_tolerance_m"),
         ("min_probe_separation_m", "ge", "min_separation_m"),
         ("min_probe_approach_cosine", "ge", "approach_cosine_min"),
         ("max_probe_quaternion_unit_error", "le", "quaternion_unit_tolerance"),
         ("max_probe_surface_distance_m", "le", "surface_distance_tolerance_m"))

# A quaternion with no direction cannot define an approach axis; the cosine is
# reported below every admissible threshold instead of raising.
NO_AXIS_COSINE = -2.0


def _case_inputs(case):
    inputs = getattr(case, "inputs", None)
    if not isinstance(inputs, dict):
        raise ValueError("case inputs are not a dictionary")
    return inputs


def _points(inputs):
    points = finite_array(inputs["points_world"], None)
    if points.ndim != 2 or points.shape[1] != 3 or points.shape[0] < 3:
        raise ValueError("points_world must be a finite cloud of shape (N>=3, 3)")
    return points


def _probes(output):
    if not isinstance(output, dict):
        raise ValueError("output is not an object")
    probes = output.get("probes")
    if probes is None:
        return None
    if not isinstance(probes, list) or len(probes) > 4:
        raise ValueError("probes must be null or a list of at most four poses")
    positions, quaternions = [], []
    for probe in probes:
        if not isinstance(probe, dict):
            raise ValueError("each probe must be an object")
        positions.append(finite_array(probe["position_world"], (3,)))
        quaternions.append(finite_array(probe["quaternion_xyzw"], (4,)))
    return positions, quaternions


def _normal(output):
    if not isinstance(output, dict):
        raise ValueError("output is not an object")
    value = output.get("outward_normal_world")
    return None if value is None else finite_array(value, (3,))


def _unit(value):
    if value is None:
        return None
    length = float(np.linalg.norm(value))
    return None if length <= 0.0 else value / length


def _approach(quaternion):
    """TCP +X approach direction in world coordinates, or None for no axis."""
    try:
        axis = rotate_vector_xyzw(quaternion, (1.0, 0.0, 0.0))
    except ValueError:
        return None
    length = float(np.linalg.norm(axis))
    return None if length <= 0.0 else axis / length


def measure(output, case, api):
    parameters = api.parameters
    points = _points(_case_inputs(case))
    probes = _probes(output)
    normal = _normal(output)
    unit = _unit(normal)
    measurements = {}
    measurements["normal_unit_error"] = (None if normal is None
                                         else abs(float(np.linalg.norm(normal)) - 1.0))
    if probes is None:
        positions, quaternions = None, None
        measurements["probe_count"] = None
    else:
        positions, quaternions = probes
        measurements["probe_count"] = float(len(positions))
    if positions is None:
        separation = spread = None
    elif len(positions) < 2:
        separation = spread = 0.0
    else:
        pair = [distance3(positions[i], positions[j])
                for i in range(len(positions)) for j in range(i + 1, len(positions))]
        separation, spread = min(pair), max(pair)
    measurements["min_probe_separation_m"] = separation
    measurements["contact_spread_m"] = spread
    origin = positions[0] if positions else None
    into_panel = None if unit is None else -unit
    if origin is None or unit is None or into_panel is None:
        measurements["max_probe_plane_offset_m"] = None
        measurements["min_probe_approach_cosine"] = None
        measurements["max_approach_axis_error_deg"] = None
        measurements["outward_side_occupancy"] = None
        measurements["probe_plane_point_count"] = None
    else:
        projections = [float(np.dot(position - origin, unit)) for position in positions]
        measurements["max_probe_plane_offset_m"] = max(abs(value) for value in projections)
        cosines = []
        for quaternion in quaternions:
            axis = _approach(quaternion)
            cosines.append(NO_AXIS_COSINE if axis is None
                           else float(np.dot(axis, into_panel)))
        smallest = min(cosines)
        measurements["min_probe_approach_cosine"] = smallest
        measurements["max_approach_axis_error_deg"] = math.degrees(
            math.acos(min(1.0, max(-1.0, smallest))))
        profile = (points - origin) @ unit
        tolerance = parameters["plane_tolerance_m"]
        measurements["outward_side_occupancy"] = (float(np.count_nonzero(profile > tolerance))
                                                  / float(points.shape[0]))
        measurements["probe_plane_point_count"] = float(np.count_nonzero(np.abs(profile) <= tolerance))
    if quaternions is None:
        measurements["max_probe_quaternion_unit_error"] = None
        measurements["max_probe_surface_distance_m"] = None
    else:
        measurements["max_probe_quaternion_unit_error"] = max(
            abs(float(np.linalg.norm(quaternion)) - 1.0) for quaternion in quaternions)
        measurements["max_probe_surface_distance_m"] = max(
            min(distance3(position, point) for point in points) for position in positions)
    for name, value in measurements.items():
        if value is not None and not math.isfinite(float(value)):
            raise ValueError("non-finite measurement: " + name)
    return measurements


def ready_from(measurements, parameters):
    ready = True
    for name, operator, parameter in GATES:
        value = measurements.get(name)
        if value is None:
            ready = False
            continue
        limit = parameters[parameter]
        passed = float(value) >= limit if operator == "ge" else float(value) <= limit
        ready = ready and passed
    return bool(ready)


def classify_case(case, api):
    inputs = getattr(case, "inputs", None)
    try:
        if not isinstance(inputs, dict):
            raise ValueError("case inputs are not a dictionary")
        _points(inputs)
        finite_array(inputs["obb_center_world"], (3,))
        finite_array(inputs["obb_quaternion_wxyz"], (4,))
        finite_array(inputs["obb_extent_m"], (3,))
    except (ValueError, KeyError, TypeError) as exc:
        return {"evaluation_status": "unscorable",
                "reason": "public front-cloud inputs unusable: " + str(exc)}
    return {"evaluation_status": "quality",
            "reason": "public segmented front cloud with finite pose fields is available"}


def evaluate(output, case, api):
    measurements = measure(output, case, api)
    ready = ready_from(measurements, api.parameters)
    occupancy = measurements.get("outward_side_occupancy")
    spread = measurements.get("contact_spread_m")
    score = 0.0
    if occupancy is not None and spread is not None:
        target = api.parameters["spread_target_m"]
        score = 0.6 * (1.0 - occupancy) + 0.4 * min(1.0, spread / target)
        score = max(0.0, min(1.0, float(score)))
    return score_result(score, ready, measurements)


def check_effect(event, api):
    if getattr(event, "goal_kind", None) != "output_quality":
        return effect_result("unknown", reason="only the declared output_quality checkpoint is evaluated")
    subjects = getattr(event, "subjects", None) or []
    if len(subjects) != 1:
        return effect_result("unknown", reason="exactly one declared output subject is required")
    subject = subjects[0]
    case = SimpleNamespace(inputs=subject.inputs, context={})
    measurements = measure(subject.output, case, api)
    ready = ready_from(measurements, api.parameters)
    return effect_result("pass" if ready else "fail", measurements,
                         "same ladder measurements as evaluate at subject_output_available")
