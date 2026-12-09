"""Offline geometric evaluation of a sparse-capture roll-diversified knob-front ladder.

The critic measures only what the public capture and the candidate output contain:
the declared outward normal, the returned seats, the measured point cloud and the
declared Lift2 TCP convention (+X approach, +Y fingers, +Z binormal; probe
quaternions are world-frame XYZW).  It never claims grasp contact, IK feasibility,
a collision-free approach or an opened drawer, and an abstention is never READY.

Every numeric constant comes from api.parameters; the literal thresholds are
declared in critic.json.  Nothing here inspects a task outcome, a seed or a trace.
"""
import math

import numpy as np

from critic_math import distance3, rotate_vector_xyzw, score_result, effect_result

COLLAPSE_AREA_M2 = 1e-8
UNIT_EPS = 1e-9
TCP_APPROACH = np.array([1.0, 0.0, 0.0])
TCP_FINGERS = np.array([0.0, 1.0, 0.0])
# necessary gates; a result can only be READY when all of them are measured and hold
GATES = ("probe_count", "min_probe_separation_m", "max_probe_surface_distance_m",
         "max_probe_plane_offset_m", "normal_unit_error",
         "probe_quaternion_unit_error", "max_approach_cosine")


def _array(value, shape=None):
    raw = np.asarray(value)
    if raw.dtype.kind not in "biuf":
        raise ValueError("expected a real numeric array")
    array = np.array(raw, dtype=float, copy=True)
    if shape is not None and array.shape != tuple(shape):
        raise ValueError("expected shape " + str(shape))
    if not np.isfinite(array).all():
        raise ValueError("non-finite numeric value")
    return array


def _cloud(case):
    inputs = getattr(case, "inputs", None)
    if not isinstance(inputs, dict):
        raise ValueError("case inputs must be an object")
    points = _array(inputs.get("points_world"))
    if points.ndim != 2 or points.shape[1] != 3 or points.shape[0] < 1:
        raise ValueError("points_world must be a non-empty (N,3) array")
    return points


def _collapsed(points):
    """True when the measured points span no area (a point or a line)."""
    centred = points - points.mean(axis=0)
    first = centred[int(np.argmax(np.einsum("ij,ij->i", centred, centred)))]
    if float(np.linalg.norm(first)) == 0.0:
        return True
    crosses = np.cross(centred, first)
    return float(np.max(np.linalg.norm(crosses, axis=1))) < COLLAPSE_AREA_M2


def classify_case(case, api):
    try:
        points = _cloud(case)
    except (ValueError, TypeError, KeyError):
        return {"evaluation_status": "unscorable",
                "reason": "public points_world is missing, non-numeric or not an (N,3) cloud"}
    if points.shape[0] < 3:
        return {"evaluation_status": "expected_rejection",
                "reason": "fewer than three measured points cannot define a knob front; "
                          "the honest tool output is an abstention, never a seat ladder"}
    if _collapsed(points):
        return {"evaluation_status": "expected_rejection",
                "reason": "the measured points collapse to a point/line, so no front plane "
                          "and no seat spread exist; abstention is the honest output"}
    return {"evaluation_status": "quality",
            "reason": "at least three non-collinear measured points define a knob front"}


def _probes(output):
    normal = output.get("outward_normal_world")
    probes = output.get("probes")
    if normal is None and probes is None:
        return None, None
    if normal is None or probes is None:
        raise ValueError("output mixes the normal and rejection branches")
    n = _array(normal, (3,))
    if not isinstance(probes, list) or not probes:
        raise ValueError("probes must be a non-empty list on the normal branch")
    positions, quaternions = [], []
    for probe in probes:
        if not isinstance(probe, dict):
            raise ValueError("each probe must be an object")
        positions.append(_array(probe.get("position_world"), (3,)))
        quaternions.append(_array(probe.get("quaternion_xyzw"), (4,)))
    return n, (positions, quaternions)


def measure_output(output, case, api=None):
    """Geometric measurements in metres/degrees, or None for an explicit abstention."""
    if not isinstance(output, dict):
        raise ValueError("output must be an object")
    normal, probes = _probes(output)
    if normal is None:
        return None
    points = _cloud(case)
    centroid = points.mean(axis=0)
    measurements = {"point_count": int(points.shape[0])}
    measurements["cloud_radius_m"] = float(np.max(np.linalg.norm(points - centroid, axis=1)))

    norm = float(np.linalg.norm(normal))
    measurements["normal_unit_error"] = float(abs(norm - 1.0))
    if norm == 0.0:
        return measurements
    axis = normal / norm

    # Does the declared front normal follow the measured cloud's own thin direction?
    try:
        thin = np.linalg.svd(points - centroid, full_matrices=False)[2][-1]
        thin = thin / float(np.linalg.norm(thin))
        cosine = abs(float(np.dot(thin, axis)))
        measurements["normal_pca_alignment_deg"] = float(
            math.degrees(math.acos(min(1.0, max(-1.0, cosine)))))
    except np.linalg.LinAlgError:
        measurements["normal_pca_alignment_deg"] = 0.0

    positions, quaternions = probes
    measurements["probe_count"] = int(len(positions))
    surface = [min(distance3(position, point) for point in points) for position in positions]
    measurements["max_probe_surface_distance_m"] = float(max(surface))
    measurements["mean_probe_surface_distance_m"] = float(np.mean(surface))
    plane = [abs(float(np.dot(position - centroid, axis))) for position in positions]
    measurements["max_probe_plane_offset_m"] = float(max(plane))
    measurements["probe_quaternion_unit_error"] = float(max(
        abs(float(np.linalg.norm(quaternion)) - 1.0) for quaternion in quaternions))
    if len(positions) > 1:
        separations = [distance3(positions[i], positions[j])
                       for i in range(len(positions)) for j in range(i + 1, len(positions))]
        measurements["min_probe_separation_m"] = float(min(separations))
        measurements["contact_spread_m"] = float(max(separations))

    approaches, rolls = [], []
    for quaternion in quaternions:
        approach = rotate_vector_xyzw(quaternion, TCP_APPROACH)
        approaches.append(float(np.dot(approach / float(np.linalg.norm(approach)), axis)))
        fingers = rotate_vector_xyzw(quaternion, TCP_FINGERS)
        planar = fingers - float(np.dot(fingers, axis)) * axis
        length = float(np.linalg.norm(planar))
        if length > UNIT_EPS:
            rolls.append(planar / length)
    measurements["max_approach_cosine"] = float(max(approaches))
    measurements["min_approach_cosine"] = float(min(approaches))
    diversity = 0.0
    for i in range(len(rolls)):
        for j in range(i + 1, len(rolls)):
            cosine = float(np.dot(rolls[i], rolls[j]))
            diversity = max(diversity, math.degrees(math.acos(min(1.0, max(-1.0, cosine)))))
    measurements["probe_roll_diversity_deg"] = float(diversity)
    return measurements


def evaluate(output, case, api):
    parameters = api.parameters
    measurements = measure_output(output, case, api)
    if measurements is None:
        return score_result(0.0, False, {})
    if any(name not in measurements for name in GATES):
        return score_result(0.0, False, measurements)
    ready = bool(
        measurements["probe_count"] >= parameters["min_probes"]
        and measurements["min_probe_separation_m"] >= parameters["min_separation_m"]
        and measurements["max_probe_surface_distance_m"] <= parameters["seat_radius_m"]
        and measurements["max_probe_plane_offset_m"] <= parameters["plane_offset_m"]
        and measurements["normal_unit_error"] <= parameters["max_normal_unit_error"]
        and measurements["probe_quaternion_unit_error"] <= parameters["max_quaternion_unit_error"]
        and measurements["max_approach_cosine"] <= parameters["max_approach_cosine"])
    if not ready:
        return score_result(0.0, False, measurements)
    spread = min(1.0, measurements["contact_spread_m"] / parameters["spread_reference_m"])
    roll = min(1.0, measurements["probe_roll_diversity_deg"] / parameters["roll_reference_deg"])
    return score_result(0.5 * spread + 0.5 * roll, True, measurements)


def check_effect(event, api):
    if event.goal_kind != "output_quality":
        return effect_result("unknown", reason="no execution checkpoint is declared for this capability")
    subject = event.subjects[0]
    case = type("Case", (), {"inputs": subject.inputs, "context": event.public_context})()
    verdict = classify_case(case, api)
    if verdict["evaluation_status"] != "quality":
        return effect_result("unknown",
                             reason="measured evidence cannot define a front: " + verdict["reason"])
    result = evaluate(subject.output, case, api)
    status = "pass" if result["ready"] else "fail"
    return effect_result(status, result["measurements"],
                         "same declared-geometry ladder gates as evaluate; an abstention never passes")
