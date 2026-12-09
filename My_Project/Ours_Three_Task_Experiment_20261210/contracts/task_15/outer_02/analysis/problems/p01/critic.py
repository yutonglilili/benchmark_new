"""Output-quality critic for one decided Lift2 grasp.

Declared goal: geometric output quality of lift2.decide_object_grasp, measured
only from the public decision input (segmented world point cloud, visible OBB
centre, WXYZ OBB orientation, target label, requested pregrasp standoff) and the
returned pose. Four necessary gates must hold for READY; two comparative
rankings order legal outputs. This critic never claims reachability, pregrasp
planning success, grasp retention, target identity or task outcome.
"""
import math

import numpy as np

try:  # published module directory is on PYTHONPATH for the isolated worker
    from critic_math import effect_result, score_result
except ImportError:  # pragma: no cover - package-relative resolution
    from .critic_math import effect_result, score_result

MIN_USABLE_POINTS = 6
MIN_SPREAD_M = 0.02
MIN_FOOTPRINT_POINTS = 3
STANDOFF_MIN, STANDOFF_MAX = 0.03, 0.18

REQUIRED_INPUTS = ("object_points", "object_center_world", "object_orientation_wxyz",
                   "target_label", "pregrasp_standoff_m")
GATES = ("approach_down_component", "grasp_below_observed_top",
         "grasp_inside_footprint", "pregrasp_consistency_m")


def _decode(value):
    """Tolerant public value decode: replay codec, canonical projection or plain."""
    import base64
    import io

    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            return np.load(io.BytesIO(base64.b64decode(value["npy"], validate=True)), allow_pickle=False)
        if kind in ("list", "tuple"):
            return [_decode(item) for item in value["items"]]
        if kind == "dict":
            return {key: _decode(item) for key, item in value["items"].items()}
        if kind in ("pointcloud", "oriented_box"):
            return {key: _decode(item) for key, item in value.items() if key != "__ours_type__"}
        if kind == "float":
            return float(value["value"])
        if value.get("__ours_array__"):
            rows = [_decode(item) for item in value.get("items", [])]
            shape = tuple(int(d) for d in value.get("shape", []))
            try:
                return np.asarray(rows, dtype=float).reshape(shape)
            except (TypeError, ValueError):
                return None
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def _field(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _array(value, shape=None):
    value = _decode(value)
    if isinstance(value, np.ndarray):
        array = np.array(value, dtype=float, copy=True)
    else:
        try:
            array = np.asarray(value, dtype=float)
        except (TypeError, ValueError):
            return None
    if array.dtype.kind != "f" or not np.isfinite(array).all():
        return None
    if shape is not None and array.shape != tuple(shape):
        return None
    return array


def _inputs(case):
    value = _field(case, "inputs", {})
    return value if isinstance(value, dict) else {}


def _points(inputs):
    points = _array(inputs.get("object_points"))
    if points is None or points.ndim != 2 or points.shape[1] != 3 or points.shape[0] < 1:
        return None
    return points


def _scalar(value):
    value = _decode(value)
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _footprint_distance(grasp_xy, points_xy):
    low = points_xy.min(axis=0)
    high = points_xy.max(axis=0)
    outside = np.maximum(np.maximum(low - grasp_xy, grasp_xy - high), 0.0)
    if float(np.linalg.norm(outside)) > 0.0:
        return float(np.linalg.norm(outside))
    return -float(np.min(np.minimum(grasp_xy - low, high - grasp_xy)))


def measure_output(output, inputs):
    """All geometric measurements; a value is absent when its evidence is absent."""
    output = _decode(output)
    if not isinstance(output, dict):
        raise ValueError("subject output is not an object")
    measurements = {}
    if output.get("status") == "no_geometry":
        return measurements
    grasp = _array(output.get("grasp_position"), (3,))
    approach = _array(output.get("approach_axis"), (3,))
    pregrasp = _array(output.get("pregrasp_position"), (3,))
    reported = _scalar(output.get("pregrasp_standoff_m"))
    requested = _scalar(inputs.get("pregrasp_standoff_m"))
    points = _points(inputs)
    direction = None
    if approach is not None:
        length = float(np.linalg.norm(approach))
        if length > 0.0:
            direction = approach / length
            measurements["approach_down_component"] = float(-direction[2])
    if points is not None and points.shape[0] >= MIN_FOOTPRINT_POINTS and grasp is not None:
        measurements["grasp_below_observed_top"] = float(grasp[2] - float(points[:, 2].max()))
        measurements["grasp_inside_footprint"] = _footprint_distance(grasp[:2], points[:, :2])
    if points is not None and grasp is not None:
        measurements["surface_gap_m"] = float(np.min(np.linalg.norm(points - grasp, axis=1)))
        centroid = points[:, :2].mean(axis=0)
        measurements["centering_offset_m"] = float(np.hypot(grasp[0] - centroid[0], grasp[1] - centroid[1]))
    if direction is not None and grasp is not None and pregrasp is not None and reported is not None:
        implied = grasp - reported * direction
        measurements["pregrasp_consistency_m"] = float(np.linalg.norm(pregrasp - implied))
    if reported is not None and requested is not None:
        measurements["pregrasp_standoff_error_m"] = float(abs(reported - requested))
    return measurements


def _gate_passed(name, value, parameters):
    if name == "approach_down_component":
        return value >= parameters["approach_down_min"]
    if name == "grasp_below_observed_top":
        return value <= parameters["grasp_top_margin_max"]
    if name == "grasp_inside_footprint":
        return value <= parameters["grasp_footprint_margin_max"]
    if name == "pregrasp_consistency_m":
        return value <= parameters["pregrasp_tolerance_m"]
    raise KeyError(name)


def _ready(measurements, parameters):
    for name in GATES:
        value = measurements.get(name)
        if value is None or not _gate_passed(name, value, parameters):
            return False
    return True


def _score(measurements, parameters):
    gap = measurements.get("surface_gap_m")
    centering = measurements.get("centering_offset_m")
    if gap is None or centering is None:
        return 0.0
    penalty = gap / parameters["gap_scale_m"] + centering / parameters["centering_scale_m"]
    if penalty < 0.0 or not math.isfinite(penalty):
        raise ValueError("invalid ranking penalty")
    return float(1.0 / (1.0 + penalty))


def classify_case(case, api):
    inputs = _inputs(case)
    if any(name not in inputs for name in REQUIRED_INPUTS):
        return {"evaluation_status": "unscorable",
                "reason": "public decision inputs are incomplete; no geometric statement is possible"}
    label = inputs.get("target_label")
    if not isinstance(label, str) or not label.strip():
        return {"evaluation_status": "unscorable", "reason": "target_label is not a nonempty public label"}
    standoff = _scalar(inputs.get("pregrasp_standoff_m"))
    if standoff is None or not STANDOFF_MIN <= standoff <= STANDOFF_MAX:
        return {"evaluation_status": "unscorable",
                "reason": "requested pregrasp standoff is outside the declared [0.03, 0.18] m bound"}
    points = _points(inputs)
    centre = _array(inputs.get("object_center_world"), (3,))
    orientation = _array(inputs.get("object_orientation_wxyz"), (4,))
    if points is None or centre is None or orientation is None or float(np.linalg.norm(orientation)) <= 0.0:
        return {"evaluation_status": "unscorable",
                "reason": "recorded public geometry is malformed or nonfinite; it is not a refusal case"}
    if points.shape[0] < MIN_USABLE_POINTS:
        return {"evaluation_status": "expected_rejection",
                "reason": "only %d finite surface points were observed, fewer than the usable minimum of %d"
                          % (points.shape[0], MIN_USABLE_POINTS)}
    spread = float(np.max(np.ptp(points, axis=0)))
    if spread < MIN_SPREAD_M:
        return {"evaluation_status": "expected_rejection",
                "reason": "largest observed surface spread %.4f m is below the usable minimum %.3f m"
                          % (spread, MIN_SPREAD_M)}
    return {"evaluation_status": "quality",
            "reason": "usable public surface (%d points, spread %.3f m) supports a geometric grasp judgment"
                      % (points.shape[0], spread)}


def evaluate(output, case, api):
    parameters = api.parameters
    measurements = measure_output(output, _inputs(case))
    ready = _ready(measurements, parameters)
    return score_result(_score(measurements, parameters), ready, measurements)


def check_effect(event, api):
    parameters = api.parameters
    if getattr(event, "goal_kind", None) != "output_quality":
        return effect_result("unknown", {}, "no execution-effect checkpoint is declared for this problem")
    subjects = getattr(event, "subjects", []) or []
    if not subjects:
        return effect_result("unknown", {}, "checkpoint carries no subject output")
    subject = subjects[0]
    try:
        measurements = measure_output(_field(subject, "output"), _inputs(subject))
    except ValueError:
        return effect_result("unknown", {}, "subject output is not a decodable object at this checkpoint")
    passed = _ready(measurements, parameters)
    return effect_result("pass" if passed else "fail", measurements,
                         "declared output-quality gates on the available subject output")
