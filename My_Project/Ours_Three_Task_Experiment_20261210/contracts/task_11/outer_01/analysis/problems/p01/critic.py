"""Offline evaluation of a reachability-constrained contact-probe ladder.

Only the declared public inputs of one recorded ``get_object_pose`` observation
(segmented world point cloud plus the partial-view OBB fields) and the declared
output (outward normal plus probe ladder) are used.  No task scorer, robot state,
scene truth or historical IK record is consulted, so the evaluation states
exactly what the public capture supports: whether the proposed ladder is a
supported, sufficiently diverse, on-surface set of contact probes whose TCP
approach direction opposes the measured surface normal.
"""
import math

import numpy as np

from critic_math import effect_result, rotate_vector_xyzw, score_result

_REQUIRED_INPUTS = ("surface_points_world", "observed_obb_center_world",
                    "observed_obb_quaternion_wxyz", "observed_obb_extent_m")

# Gate definitions: name -> (parameter name, comparison direction).
_GATES = (("probe_count", "min_probe_count", "ge"),
          ("min_probe_separation_m", "min_probe_separation_m", "ge"),
          ("max_probe_plane_offset_m", "max_probe_plane_offset_m", "le"))


def _array(value):
    """Decode one public value into a detached finite float array, or None."""
    if value is None:
        return None
    if isinstance(value, np.ndarray):
        raw = value
    elif isinstance(value, dict):
        if value.get("__ours_array__") is True and "items" in value:
            raw = value["items"]
        elif isinstance(value.get("npy"), str):
            import base64
            import io
            try:
                raw = np.load(io.BytesIO(base64.b64decode(value["npy"], validate=True)),
                              allow_pickle=False)
            except Exception:
                return None
        elif "items" in value:
            raw = value["items"]
        else:
            return None
    else:
        raw = value
    try:
        array = np.array(raw, dtype=float, copy=True)
    except (TypeError, ValueError):
        return None
    if array.dtype.kind not in "fiu" or array.size == 0 or not np.isfinite(array).all():
        return None
    return array


def _field(container, name):
    """Read one declared field from a mapping or from an object with attributes."""
    if isinstance(container, dict):
        return container.get(name)
    return getattr(container, name, None)


def _mapping(value):
    """The declared fields of a mapping or attribute-style record (else empty)."""
    if isinstance(value, dict):
        return value
    return dict(vars(value)) if hasattr(value, "__dict__") else {}


def _case_inputs(case):
    """The declared inputs mapping of a case object (or an empty mapping)."""
    return _mapping(_field(case, "inputs"))


def _inputs(inputs):
    """Decode the declared public inputs mapping into checked arrays."""
    inputs = _mapping(inputs)
    return dict(points=_shape(_array(inputs.get("surface_points_world")), (None, 3)),
                obb_center=_shape(_array(inputs.get("observed_obb_center_world")), (3,)),
                obb_quaternion=_shape(_array(inputs.get("observed_obb_quaternion_wxyz")), (4,)),
                obb_extent=_shape(_array(inputs.get("observed_obb_extent_m")), (3,)))


def _shape(array, shape):
    """Keep only arrays of the declared rank/shape (None rows means any positive N)."""
    if array is None:
        return None
    if array.ndim != len(shape):
        return None
    if shape[0] is None:
        if array.shape[0] < 3 or array.shape[1:] != shape[1:]:
            return None
        return array
    return array if array.shape == shape else None


def _plane_rank(array):
    """Two independent in-cloud directions; a line or a point cannot define a plane."""
    if array is None or array.shape[0] < 3:
        return 0.0
    centered = array - array.mean(axis=0)
    spread = np.linalg.svd(centered, compute_uv=False)
    if spread.size < 2 or not math.isfinite(float(spread[0])) or spread[0] <= 0.0:
        return 0.0
    return float(spread[1] / spread[0])


def _normal(output):
    value = _array(_field(output, "outward_normal_world"))
    if value is None or value.shape != (3,):
        return None
    length = float(np.linalg.norm(value))
    if not math.isfinite(length) or length <= 0.0:
        return None
    return value / length


def _probes(output):
    raw = _field(output, "probes")
    if not isinstance(raw, (list, tuple)):
        return None
    probes = []
    for item in raw:
        position = _array(_field(item, "position_world"))
        quaternion = _array(_field(item, "quaternion_xyzw"))
        if position is None or position.shape != (3,) or quaternion is None or quaternion.shape != (4,):
            continue
        probes.append((position, quaternion))
    return probes


def classify_case(case, api):
    """Public capture usability: geometry that can support a contact plane."""
    inputs = _inputs(_case_inputs(case))
    if any(inputs[name] is None for name in ("points", "obb_center", "obb_quaternion", "obb_extent")):
        return {"evaluation_status": "unscorable",
                "reason": "declared get_object_pose inputs are absent, mis-shaped or nonfinite"}
    if not np.any(inputs["obb_quaternion"]):
        return {"evaluation_status": "unscorable",
                "reason": "recorded OBB quaternion is degenerate, so no surface frame exists"}
    if _plane_rank(inputs["points"]) < 1e-6:
        return {"evaluation_status": "unscorable",
                "reason": "segmented world points are collinear, so no contact plane can be estimated"}
    return {"evaluation_status": "quality",
            "reason": "usable public segmented surface cloud and OBB fields are available"}


def _gate_status(measurements, parameters):
    status = {}
    for name, parameter, direction in _GATES:
        threshold = float(parameters[parameter])
        value = measurements.get(name)
        if value is None:
            status[name] = None
        elif direction == "ge":
            status[name] = value >= threshold
        else:
            status[name] = value <= threshold
    return status


def _measure(case_inputs, output, parameters):
    inputs = _inputs(case_inputs)
    points = inputs["points"]
    normal = _normal(output)
    probes = _probes(output)
    support_radius = float(parameters["support_radius_m"])
    measurements = {}
    centroid = None
    if points is not None and normal is not None:
        centroid = points.mean(axis=0)
        projected = (points - centroid) @ normal
        measurements["plane_residual_rms_m"] = float(math.sqrt(float(np.mean(projected * projected))))
    if points is not None and probes:
        gaps = np.stack([np.linalg.norm(points - position, axis=1)
                         for position, _ in probes])
        measurements["support_fraction"] = float(np.mean(np.min(gaps, axis=0) <= support_radius))
    if probes:
        measurements["probe_count"] = float(len(probes))
        positions = np.stack([position for position, _ in probes])
        if len(probes) >= 2:
            separations = [float(np.linalg.norm(positions[i] - positions[j]))
                           for i in range(len(positions)) for j in range(i + 1, len(positions))]
            measurements["min_probe_separation_m"] = min(separations)
            measurements["ladder_span_m"] = max(separations)
        if centroid is not None:
            measurements["max_probe_plane_offset_m"] = max(
                abs(float((position - centroid) @ normal)) for position in positions)
            try:
                approach = rotate_vector_xyzw(probes[0][1], (1.0, 0.0, 0.0))
            except ValueError:
                approach = None
            if approach is not None and np.linalg.norm(approach) > 0.0:
                cosine = float(np.dot(approach, -normal) / float(np.linalg.norm(approach)))
                measurements["approach_axis_error_deg"] = math.degrees(
                    math.acos(min(1.0, max(-1.0, cosine))))
    if normal is not None and inputs["obb_quaternion"] is not None:
        try:
            obb_axis = rotate_vector_xyzw(inputs["obb_quaternion"], (0.0, 0.0, 1.0))
        except ValueError:
            obb_axis = None
        if obb_axis is not None and np.linalg.norm(obb_axis) > 0.0:
            cosine = abs(float(np.dot(normal, obb_axis)) / float(np.linalg.norm(obb_axis)))
            measurements["normal_deviation_deg"] = math.degrees(math.acos(min(1.0, max(0.0, cosine))))
    return measurements


def _score(measurements, parameters, ready):
    """Comparative quality among legal ladders; necessary gates gate READY only."""
    if (measurements.get("probe_count") is None
            or "plane_residual_rms_m" not in measurements
            or "approach_axis_error_deg" not in measurements):
        return 0.0
    span = measurements.get("ladder_span_m")
    span_factor = 1.0 if span is None else min(1.0, span / float(parameters["ladder_span_target_m"]))
    count_factor = min(1.0, measurements["probe_count"] / float(parameters["min_probe_count"]))
    quality = (measurements.get("support_fraction", 0.0)
               * 1.0 / (1.0 + measurements["plane_residual_rms_m"] / float(parameters["plane_residual_scale_m"]))
               * 1.0 / (1.0 + measurements["approach_axis_error_deg"] / float(parameters["approach_axis_scale_deg"]))
               * span_factor * count_factor)
    return float(quality) if ready else 0.1 * float(quality)


def _assessment(case, output, parameters):
    measurements = _measure(_case_inputs(case), output, parameters)
    status = _gate_status(measurements, parameters)
    ready = bool(status) and all(value is True for value in status.values())
    return score_result(_score(measurements, parameters, ready), ready, measurements)


def evaluate(output, case, api):
    parameters = api.parameters
    try:
        return _assessment(case, output, parameters)
    except (ValueError, TypeError, KeyError):
        return score_result(0.0, False, {})


def check_effect(event, api):
    if _field(event, "goal_kind") != "output_quality":
        return effect_result("unknown", reason="no downstream public checkpoint is declared")
    subjects = list(_field(event, "subjects") or [])
    if not subjects:
        return effect_result("unknown", reason="no subject output is available at this checkpoint")
    subject = subjects[0]
    parameters = api.parameters
    try:
        measurements = _measure(_field(subject, "inputs"), _field(subject, "output"), parameters)
    except (ValueError, TypeError, KeyError):
        return effect_result("unknown", reason="declared probe-ladder measurements are not computable")
    status = _gate_status(measurements, parameters)
    if not status or any(value is None for value in status.values()):
        return effect_result("unknown", measurements,
                             "ladder is absent or its support plane is unmeasurable; no quality signal")
    verdict = "pass" if all(status.values()) else "fail"
    return effect_result(verdict, measurements,
                         "same declared on-plane separation gates as evaluate, applied to the "
                         "subject output available at this checkpoint")
