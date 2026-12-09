"""Frozen evaluation of the revised lift2.decide_object_grasp decision.

Everything is measured from public evidence only: the frozen case's segmented
world point cloud (object_points) and the candidate's returned Lift2 TCP pose.
No private reference, task outcome, seed or scorer state is read, and the
declared effect is the default output-quality checkpoint.

All reported cosines and lengths are rounded to a 1e-6 resolution, which is the
declared measurement resolution of this evaluation (1 micrometre, 1e-6 cosine).

Necessary conditions (gates), all in the world frame and metres/cosines:
  * the rotation recovered from grasp_quaternion_xyzw must agree with the
    reported approach_axis (+X, dot >= 0.98) and closing_axis (+Y, dot >= 0.98)
    and its approach column must point downward (-R[2,0] >= 0.2); these are the
    consuming policy's own read_decision admission conditions, so a pose that
    fails here is never executed;
  * the gripper centre must sit strictly inside a measured, object-relative
    height band: at least bottom_clearance_min_m above the lowest observed
    surface point, at or below the highest observed point (top_clearance_m >= 0)
    and inside the observed horizontal footprint (footprint_inside_margin_m >= 0).

Comparative (ranking) measurements prefer a larger bottom clearance, then a
smaller horizontal centering offset and then a smaller distance to the observed
surface. The composite score is 0 whenever a necessary condition fails, because a
pose that cannot be executed or that sits on the observed support is not a
usable decision.
"""
import math

import numpy as np

try:  # published helper, inputs/ is on PYTHONPATH
    from critic_math import rotate_vector_xyzw, score_result, effect_result
except ImportError:  # pragma: no cover - package-relative resolution
    from .critic_math import rotate_vector_xyzw, score_result, effect_result

TARGET_LABELS = frozenset(("orange cup", "cup"))
STANDOFF_MIN_M, STANDOFF_MAX_M = 0.03, 0.18
MIN_POINTS = 8
MIN_INFORMATIVE_SPREAD_M = 0.02
VALUE_GRID = 6  # cosines and lengths are reported to 1e-6 resolution
POSE_KEYS = ("grasp_position", "grasp_quaternion_xyzw", "approach_axis",
             "closing_axis", "pregrasp_position", "pregrasp_standoff_m")
GATE_NAMES = ("approach_rotation_consistency", "closing_rotation_consistency",
              "downward_component", "bottom_clearance_m",
              "footprint_inside_margin_m", "top_clearance_m")
GATE_PARAMETERS = (("approach_rotation_consistency", "cosine_min"),
                   ("closing_rotation_consistency", "cosine_min"),
                   ("downward_component", "downward_min"),
                   ("bottom_clearance_m", "bottom_clearance_min_m"))
NONNEGATIVE_GATES = ("footprint_inside_margin_m", "top_clearance_m")


# --------------------------------------------------------------------------- #
# public value decoding
# --------------------------------------------------------------------------- #
def _decode(value):
    if isinstance(value, dict):
        if "__ours_array__" in value:
            rows = [_decode(item) for item in value.get("items") or []]
            return np.asarray(rows, dtype=float).reshape(tuple(int(d) for d in value.get("shape", ())))
        if "items" in value:
            return [_decode(item) for item in value["items"]]
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def _vector(value, size):
    try:
        array = np.asarray(_decode(value), dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if array.size != size or not np.isfinite(array).all():
        return None
    return array


def _points(value):
    try:
        array = np.asarray(_decode(value), dtype=float)
    except (TypeError, ValueError):
        return None
    if array.ndim != 2 or array.shape[1] != 3 or not np.isfinite(array).all():
        return None
    return array


def _field(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# --------------------------------------------------------------------------- #
# measurement
# --------------------------------------------------------------------------- #
def _observed_geometry(inputs):
    """Decode and validate the public observation; None when unusable."""
    points = _points(_field(inputs, "object_points"))
    center = _vector(_field(inputs, "object_center_world"), 3)
    quaternion = _vector(_field(inputs, "object_orientation_wxyz"), 4)
    label = _field(inputs, "target_label")
    try:
        standoff = float(_field(inputs, "pregrasp_standoff_m"))
    except (TypeError, ValueError):
        return None
    if points is None or center is None or quaternion is None:
        return None
    if not isinstance(label, str) or label.strip().lower() not in TARGET_LABELS:
        return None
    if float(np.linalg.norm(quaternion)) <= 0.0:
        return None
    if not math.isfinite(standoff) or standoff < STANDOFF_MIN_M or standoff > STANDOFF_MAX_M:
        return None
    return dict(points=points, center=center, quaternion=quaternion, label=label.strip(), standoff=standoff)


def measure(output, inputs, parameters):
    """All declared measurements; raises ValueError on an unusable output pose."""
    geometry = _observed_geometry(inputs)
    if geometry is None:
        raise ValueError("case_input_error: the public observation of the target is unusable")
    points = geometry["points"]
    if not isinstance(output, dict) or any(key not in output for key in POSE_KEYS):
        raise ValueError("output_contract_error: missing pose fields for the normal branch")
    grasp = _vector(output["grasp_position"], 3)
    quaternion = _vector(output["grasp_quaternion_xyzw"], 4)
    approach = _vector(output["approach_axis"], 3)
    closing = _vector(output["closing_axis"], 3)
    pregrasp = _vector(output["pregrasp_position"], 3)
    try:
        standoff = float(output["pregrasp_standoff_m"])
    except (TypeError, ValueError):
        raise ValueError("output_contract_error: pregrasp_standoff_m is not numeric")
    if any(item is None for item in (grasp, quaternion, approach, closing, pregrasp)) or not math.isfinite(standoff):
        raise ValueError("output_contract_error: non-finite or mis-shaped normal-branch pose value")
    for name, axis in (("approach_axis", approach), ("closing_axis", closing)):
        if float(np.linalg.norm(axis)) <= 0.0:
            raise ValueError("output_contract_error: zero " + name)
    if float(np.linalg.norm(quaternion)) <= 0.0:
        raise ValueError("output_contract_error: zero grasp_quaternion_xyzw")

    rotation = np.column_stack([rotate_vector_xyzw(quaternion, [1.0, 0.0, 0.0]),
                                rotate_vector_xyzw(quaternion, [0.0, 1.0, 0.0]),
                                rotate_vector_xyzw(quaternion, [0.0, 0.0, 1.0])])
    approach_cos = float(np.dot(rotation[:, 0], approach / np.linalg.norm(approach)))
    closing_cos = float(np.dot(rotation[:, 1], closing / np.linalg.norm(closing)))
    low = points[:, :2].min(axis=0)
    high = points[:, :2].max(axis=0)
    centroid = points.mean(axis=0)
    margin = min(float(grasp[0] - low[0]), float(high[0] - grasp[0]),
                 float(grasp[1] - low[1]), float(high[1] - grasp[1]))
    delta = points - grasp.reshape(1, 3)
    gap = float(np.sqrt(np.einsum("ij,ij->i", delta, delta)).min())
    return {
        "approach_rotation_consistency": round(approach_cos, VALUE_GRID),
        "closing_rotation_consistency": round(closing_cos, VALUE_GRID),
        "downward_component": round(-float(rotation[2, 0]), VALUE_GRID),
        "bottom_clearance_m": round(float(grasp[2] - points[:, 2].min()), VALUE_GRID),
        "footprint_inside_margin_m": round(float(margin), VALUE_GRID),
        "top_clearance_m": round(float(points[:, 2].max() - grasp[2]), VALUE_GRID),
        "centering_offset_m": round(float(np.linalg.norm(grasp[:2] - centroid[:2])), VALUE_GRID),
        "surface_gap_m": round(gap, VALUE_GRID),
        "pregrasp_offset_error_m": round(abs(float(np.linalg.norm(grasp - pregrasp)) - standoff), VALUE_GRID),
        "observed_height_m": round(float(points[:, 2].max() - points[:, 2].min()), VALUE_GRID),
    }


def _clamp(value):
    return max(0.0, min(1.0, float(value)))


def classify_case(case, api):
    inputs = _field(case, "inputs")
    if not isinstance(inputs, dict):
        return {"evaluation_status": "unscorable", "reason": "case carries no public input dictionary"}
    geometry = _observed_geometry(inputs)
    if geometry is None:
        return {"evaluation_status": "unscorable",
                "reason": "public segmented observation, target label or pregrasp standoff is missing or unusable"}
    points = geometry["points"]
    if points.shape[0] < MIN_POINTS:
        return {"evaluation_status": "unscorable",
                "reason": "observed segmentation has fewer than the declared usable minimum of points"}
    if float(np.max(np.ptp(points, axis=0))) < MIN_INFORMATIVE_SPREAD_M:
        return {"evaluation_status": "expected_rejection",
                "reason": "observed surface is too small in extent; the declared no_geometry refusal is the correct output"}
    return {"evaluation_status": "quality",
            "reason": "public segmented observation of the target is available and geometrically informative"}


def evaluate(output, case, api):
    inputs = _field(case, "inputs")
    geometry = _observed_geometry(inputs)
    if geometry is None:
        raise ValueError("case_input_error: the public observation of the target is unusable")
    if isinstance(output, dict) and output.get("status") == "no_geometry":
        measurements = {"observed_height_m": round(float(np.ptp(geometry["points"][:, 2])), VALUE_GRID)}
        return score_result(0.0, False, measurements)
    measurements = measure(output, inputs, api.parameters)
    failed = [name for name, parameter in GATE_PARAMETERS
              if float(measurements[name]) < float(api.parameters[parameter])]
    failed += [name for name in NONNEGATIVE_GATES if float(measurements[name]) < 0.0]
    ready = not failed
    raised = _clamp(measurements["bottom_clearance_m"] / api.parameters["clearance_scale_m"])
    centered = 1.0 - _clamp(measurements["centering_offset_m"] / api.parameters["centering_scale_m"])
    contacted = 1.0 - _clamp(measurements["surface_gap_m"] / api.parameters["gap_scale_m"])
    composite = (api.parameters["raised_weight"] * raised
                 + api.parameters["centered_weight"] * centered
                 + api.parameters["contacted_weight"] * contacted)
    score = float(composite) if ready else 0.0
    if not math.isfinite(score) or score < 0.0:
        raise ValueError("evaluation_error: non-finite or negative score")
    return score_result(score, ready, measurements)


def check_effect(event, api):
    """Default output-quality checkpoint: a well-formed decision output exists."""
    if event.goal_kind != "output_quality":
        return effect_result("unknown", reason="no execution-effect checkpoint is declared for this capability")
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return effect_result("unknown", reason="no decision output is bound to the checkpoint")
    status = []
    for subject in subjects:
        output = _field(subject, "output")
        inputs = _field(subject, "inputs")
        geometry = _observed_geometry(inputs) if inputs is not None else None
        if isinstance(output, dict) and output.get("status") == "no_geometry":
            status.append("pass")
            continue
        try:
            measurements = measure(output, inputs, api.parameters) if geometry is not None else None
        except ValueError:
            measurements = None
        status.append("pass" if measurements is not None else "fail")
    verdict = "pass" if status and all(item == "pass" for item in status) else "fail"
    return effect_result(verdict, {"subject_count": float(len(status))},
                         "public decision output availability at the declared checkpoint")
