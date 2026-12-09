"""Placement-geometry critic for the pooled grasp decision (problem p01).

Every measurement below is taken from the same public evidence a consumer has at
this decision point: the five declared input fields of one ``get_object_pose``
observation of the target and the returned pose.  Nothing here calls the
candidate, a robot API or private state.

Declared necessary conditions (frozen in the problem's ``use_plan``):

``support_clearance_m``
    observed material on the support side: the largest signed distance, measured
    along the returned approach axis from the returned grasp plane to an observed
    point, clipped at zero when no material lies beyond the plane.  For the
    task's downward approach this is the clearance above the observed bottom.
``grip_band_m``
    observed material behind the grasp plane (opposite the approach direction):
    the largest such distance.  It is the observed wall the jaws can close on
    once the fingertip plane sits at the returned height.
``pregrasp_consistency_m``
    largest absolute component deviation of the returned pregrasp point from the
    declared geometry ``pregrasp = grasp - pregrasp_standoff_m * approach``.
``admission_margin``
    smallest slack of the consuming policy's static admission check on the
    returned TCP frame (recovered from the returned XYZW quaternion): ``+X`` must
    agree with the reported approach axis and ``+Y`` with the reported closing
    axis to within a cosine of 0.98, and the ``+X`` approach must be downward
    (``R[2,0] <= -0.2``).  Nonnegative means the frame is admissible.

Two comparative metrics separate legal outputs: ``placement_balance_m`` (the
smaller of the two measured margins, larger is better) and ``centering_offset_m``
(transverse offset from the returned grasp point to the observed horizontal
centroid, smaller is better).  ``standoff_request_error_m`` is diagnostic only.

The evaluation is placement geometry, not grasp success: it establishes neither
reachability, jaw contact, retention nor task completion.
"""
import numpy as np

try:  # published helper package, inputs/ on PYTHONPATH
    from critic_math import effect_result, rotate_vector_xyzw, score_result
except ImportError:  # pragma: no cover - package-relative resolution
    from .critic_math import effect_result, rotate_vector_xyzw, score_result

_TARGET_LABELS = ("orange cup", "cup")
_BASIS = (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0]))
# Fixed constants of the consuming policy's static admission guard; they are not
# tunable evaluation parameters.
_CONSUMER_AXIS_DOT_MIN = 0.98
_CONSUMER_DOWNWARD_MAX_Z = -0.2


def _field(container, name, default=None):
    if isinstance(container, dict):
        return container.get(name, default)
    return getattr(container, name, default)


def _decode(value):
    """Accept plain values, a public array projection or a replay-encoded array."""
    if isinstance(value, dict):
        if value.get("__ours_array__"):
            rows = [_decode(item) for item in value.get("items", [])]
            return np.asarray(rows, dtype=float).reshape(tuple(int(d) for d in value["shape"]))
        if "__ours_tuple__" in value:
            return [_decode(item) for item in value["__ours_tuple__"]]
        if "__ours_type__" in value:
            if value["__ours_type__"] == "ndarray":
                import base64
                import io
                return np.load(io.BytesIO(base64.b64decode(value["npy"], validate=True)),
                               allow_pickle=False)
            if value["__ours_type__"] in ("list", "tuple"):
                return [_decode(item) for item in value["items"]]
            return {key: _decode(item) for key, item in value.items() if key != "__ours_type__"}
        if "items" in value and "npy" not in value:
            return [_decode(item) for item in value["items"]]
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def _array(value, shape):
    """Finite float64 array of an exact shape, else None (never a substituted value)."""
    try:
        array = np.asarray(_decode(value), dtype=float)
    except (TypeError, ValueError):
        return None
    if shape is not None and array.shape != tuple(shape):
        return None
    if not np.isfinite(array).all():
        return None
    return array


def _points(inputs):
    array = _array(_field(inputs, "object_points"), None)
    if array is None or array.ndim != 2 or array.shape[1] != 3:
        return None
    return array


def _label_ok(inputs):
    label = _field(inputs, "target_label")
    return isinstance(label, str) and label.strip().lower() in _TARGET_LABELS


def _requested_standoff(inputs):
    try:
        value = float(_field(inputs, "pregrasp_standoff_m"))
    except (TypeError, ValueError):
        return None
    return value if np.isfinite(value) else None


def _axial_extent(points):
    """Observed vertical span, the axis the consuming policy approaches along."""
    return float(points[:, 2].max() - points[:, 2].min())


def classify_case(case, api):
    """Classify the observation itself; the candidate output is not consulted."""
    inputs = _field(case, "inputs") or {}
    points = _points(inputs)
    minimum = int(api.parameters["min_points"])
    if points is None or points.shape[0] < minimum:
        return {"evaluation_status": "unscorable",
                "reason": ("the case carries no usable world point cloud with at least "
                           "%d points, so no placement can be measured" % minimum)}
    if not _label_ok(inputs) or _requested_standoff(inputs) is None:
        return {"evaluation_status": "unscorable",
                "reason": "the case lacks the observed target label or a finite requested standoff"}
    extent = _axial_extent(points)
    floor = float(api.parameters["min_axial_extent_m"])
    if extent < floor:
        return {"evaluation_status": "expected_rejection",
                "reason": ("the observed surface spans %.4f m vertically, below the declared "
                           "%.3f m axial extent; the only admissible decision for this "
                           "observation is the explicit no_geometry refusal" % (extent, floor))}
    return {"evaluation_status": "quality",
            "reason": ("an informative single-view observation spanning %.4f m vertically with "
                       "%d points; a placement can be measured on it"
                       % (extent, int(points.shape[0])))}


def _measure(points, inputs, output, api):
    """Measurements of one normal-branch output, or (None, reason) when untakeable."""
    grasp = _array(_field(output, "grasp_position"), (3,))
    quaternion = _array(_field(output, "grasp_quaternion_xyzw"), (4,))
    pregrasp = _array(_field(output, "pregrasp_position"), (3,))
    approach = _array(_field(output, "approach_axis"), (3,))
    closing = _array(_field(output, "closing_axis"), (3,))
    if any(value is None for value in (grasp, quaternion, pregrasp, approach, closing)):
        return None, "the normal branch does not carry finite declared pose fields"
    norm_approach = float(np.linalg.norm(approach))
    norm_closing = float(np.linalg.norm(closing))
    if not norm_approach > 1e-9 or not norm_closing > 1e-9:
        return None, "a declared axis is degenerate, so the placement cannot be measured"
    axis = approach / norm_approach
    close_axis = closing / norm_closing
    try:
        rotation = np.column_stack([rotate_vector_xyzw(quaternion, basis) for basis in _BASIS])
    except ValueError:
        return None, "the returned XYZW quaternion is degenerate"
    axial = (points - grasp.reshape(1, 3)) @ axis
    support = max(0.0, float(axial.max()))
    grip = max(0.0, -float(axial.min()))
    try:
        reported = float(_field(output, "pregrasp_standoff_m"))
    except (TypeError, ValueError):
        reported = float("nan")
    if not np.isfinite(reported):
        return None, "the returned pregrasp standoff is not a finite number"
    consistency = float(np.max(np.abs(pregrasp - (grasp - reported * axis))))
    dot_approach = float(np.dot(rotation[:, 0], axis))
    dot_closing = float(np.dot(rotation[:, 1], close_axis))
    admission = float(min(dot_approach - _CONSUMER_AXIS_DOT_MIN,
                          dot_closing - _CONSUMER_AXIS_DOT_MIN,
                          _CONSUMER_DOWNWARD_MAX_Z - float(rotation[2, 0])))
    centering = float(np.linalg.norm(grasp[:2] - points.mean(axis=0)[:2]))
    requested = _requested_standoff(inputs)
    measurements = {
        "support_clearance_m": support,
        "grip_band_m": grip,
        "pregrasp_consistency_m": consistency,
        "admission_margin": admission,
        "placement_balance_m": min(support, grip),
        "centering_offset_m": centering,
        "standoff_request_error_m": abs(reported - requested) if requested is not None else None,
    }
    return measurements, ""


def _gates(measurements, api):
    limits = (("support_clearance_m", "ge", "support_clearance_min_m"),
              ("grip_band_m", "ge", "grip_band_min_m"),
              ("pregrasp_consistency_m", "le", "pregrasp_consistency_max_m"),
              ("admission_margin", "ge", "admission_violation_max"))
    failed = []
    for name, operator, parameter in limits:
        value = measurements[name]
        threshold = float(api.parameters[parameter])
        passed = value >= threshold if operator == "ge" else value <= threshold
        if not passed:
            failed.append(name)
    return failed


def _score(measurements, api):
    balance = measurements["placement_balance_m"] / float(api.parameters["balance_scale_m"])
    centering = measurements["centering_offset_m"] / float(api.parameters["centering_scale_m"])
    return float(balance + 0.5 * (1.0 - min(1.0, centering)))


def _result(score, ready, measurements, reason):
    result = score_result(score, ready, measurements)
    result["reason"] = reason
    return result


def evaluate(output, case, api):
    """Score one decision output against the frozen placement contract."""
    inputs = _field(case, "inputs") or {}
    classification = classify_case(case, api)
    status = classification["evaluation_status"]
    if status == "unscorable":
        return _result(0.0, False, {}, "unscorable case: " + classification["reason"])
    is_rejection = isinstance(output, dict) and _field(output, "status") == "no_geometry"
    if status == "expected_rejection":
        if is_rejection:
            return _result(1.0, False, {},
                           "explicit no_geometry refusal for an uninformative observation: "
                           + classification["reason"])
        return _result(0.0, False, {},
                       "a normal pose was emitted for an observation that admits no placement: "
                       + classification["reason"])
    if is_rejection:
        return _result(0.0, False, {},
                       "the decision refused an informative observation instead of placing the "
                       "gripper: " + classification["reason"])
    measurements, reason = _measure(_points(inputs), inputs, output, api)
    if measurements is None:
        return _result(0.0, False, {}, "no usable placement: " + reason)
    failed = _gates(measurements, api)
    if failed:
        return _result(0.0, False, measurements,
                       "necessary placement gate(s) failed: " + ", ".join(failed))
    return _result(_score(measurements, api), True, measurements,
                   "all four necessary placement gates hold")


def check_effect(event, api):
    """output_quality / subject_output_available: the subject produced a usable placement."""
    if _field(event, "goal_kind") != "output_quality":
        return effect_result("unknown", reason="only the declared output_quality checkpoint is implemented")
    checkpoint = _field(event, "checkpoint")
    if _field(checkpoint, "event") != "subject_output_available":
        return effect_result("unknown", reason="unexpected checkpoint name for this critic")
    if _field(checkpoint, "reached") is not True:
        return effect_result("unknown", reason="subject output is not available at this checkpoint")
    subjects = list(_field(event, "subjects") or [])
    if not subjects:
        return effect_result("unknown", reason="no subject output was supplied at this checkpoint")
    subject = subjects[0]
    case = {"inputs": _field(subject, "inputs") or {}, "context": {}}
    classification = classify_case(case, api)
    if classification["evaluation_status"] == "unscorable":
        return effect_result("unknown", reason="unscorable subject evidence: " + classification["reason"])
    result = evaluate(_field(subject, "output"), case, api)
    return effect_result("pass" if result["ready"] else "fail", result["measurements"],
                         result.get("reason") or "same placement measurement as evaluate")
