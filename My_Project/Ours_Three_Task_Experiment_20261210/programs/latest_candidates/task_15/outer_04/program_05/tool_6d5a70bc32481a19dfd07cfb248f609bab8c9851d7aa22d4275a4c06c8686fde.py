"""candidate_01 -- measured-surface medial top-down parallel-jaw grasp decision.

Decision method (one construct, no proposal ranking):
  * the TCP approach (+X) is fixed straight down, world (0, 0, -1): the object rests
    on a horizontal support and only its upper surface is observed, so a top-down
    approach is the reachable family and never points upward;
  * among the *measured* surface points, the grasp point is chosen as the one that,
    after a bounded depth step along the approach (at most 20 mm and at most a
    quarter of the observed height), lands closest to the observed medial point
    (the centroid of the segmented surface).  The depth step is the physically
    meaningful "how far past the first surface contact the gripper centre stops",
    so the returned gripper centre stays within a few millimetres of a measured
    surface point and strictly below the observed top and above the observed
    bottom;
  * the TCP closing (+Y) is the horizontal direction of *smallest* horizontal
    spread of the observed cloud (2-D principal-axis analysis of the horizontal
    projection), sign-aligned with the published OBB axis of smallest observed
    extent, so the jaws straddle the narrow cross-section;
  * the pregrasp point is the grasp point backed off by exactly the requested
    standoff along the approach axis (published Lift2 TCP pregrasp semantics:
    p_pregrasp = p_grasp - standoff * R[:, 0]).

Contract handling: malformed / non-finite / out-of-frame / numerically degenerate
observations are contract errors (ValueError); a valid but uninformative surface
(fewer than six points, or an observed spread below two centimetres) returns the
explicit ``no_geometry`` refusal branch.
"""

from __future__ import annotations

import math

import numpy as np

_APPROACH = np.array([0.0, 0.0, -1.0], dtype=float)  # Lift2 TCP +X in the world frame
_STANDOFF_MIN_M = 0.03
_STANDOFF_MAX_M = 0.18
_MIN_POINTS = 6
_MIN_SPAN_M = 0.02
_DEGENERATE_SPAN_M = 1.0e-6
_MAX_DEPTH_M = 0.02
_MIN_DEPTH_M = 0.001


# --------------------------------------------------------------------------- #
# input decoding / hard contract checks
# --------------------------------------------------------------------------- #
def _numeric(value, name):
    if isinstance(value, dict) and value.get("__ours_array__"):
        value = value.get("items")
    try:
        return np.asarray(value, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("input_contract_error: %s must be numeric" % name) from exc


def _points(value):
    pts = _numeric(value, "object_points")
    if pts.ndim != 2 or pts.shape[1] != 3 or pts.shape[0] < 1:
        raise ValueError("input_contract_error: object_points must be (N>=1, 3)")
    if not np.all(np.isfinite(pts)):
        raise ValueError("input_contract_error: object_points contains non-finite values")
    span = float(np.max(np.ptp(pts, axis=0))) if pts.shape[0] > 1 else 0.0
    if span < _DEGENERATE_SPAN_M:
        raise ValueError("input_contract_error: object_points is numerically degenerate")
    return pts


def _vector(value, size, name):
    vec = _numeric(value, name).reshape(-1)
    if vec.size != size:
        raise ValueError("input_contract_error: %s must have %d entries" % (name, size))
    if not np.all(np.isfinite(vec)):
        raise ValueError("input_contract_error: %s contains non-finite values" % name)
    return vec


def _rotation_wxyz(value):
    quat = _vector(value, 4, "object_orientation_wxyz")
    norm = float(np.linalg.norm(quat))
    if norm < 1.0e-9:
        raise ValueError("input_contract_error: object_orientation_wxyz has zero norm")
    w, x, y, z = (quat / norm).tolist()
    return np.array(
        [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
            [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
            [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
        ],
        dtype=float,
    )


def _quaternion_xyzw(rot):
    """Unit quaternion (x, y, z, w) of a proper rotation matrix."""
    r = np.asarray(rot, dtype=float)
    trace = float(r[0, 0] + r[1, 1] + r[2, 2])
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        w, x, y, z = 0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2.0
        w, x, y, z = (r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s
    elif r[1, 1] > r[2, 2]:
        s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2.0
        w, x, y, z = (r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s
    else:
        s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2.0
        w, x, y, z = (r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s
    quat = np.array([x, y, z, w], dtype=float)
    norm = float(np.linalg.norm(quat))
    if not math.isfinite(norm) or norm < 1.0e-9:
        raise ValueError("grasp_decision_error: could not build a unit TCP quaternion")
    quat = quat / norm
    if quat[3] < 0.0:  # canonical sign, w >= 0
        quat = -quat
    return quat


def _unit(vec, name):
    vec = np.asarray(vec, dtype=float).reshape(3)
    norm = float(np.linalg.norm(vec))
    if not math.isfinite(norm) or norm < 1.0e-9:
        raise ValueError("grasp_decision_error: degenerate %s" % name)
    return vec / norm


def _surface_grasp_point(points, target, approach, depth_cap, z_bottom):
    """Measured surface anchor plus the bounded approach depth closest to target.

    The approach direction has a strictly negative world-z component, so the
    returned point is never above the chosen measured point and the per-point cap
    keeps it at or above the observed bottom of the cloud.
    """
    offsets = points - target
    residual = -(offsets @ approach)  # (target - p) . approach
    caps = np.full(points.shape[0], max(depth_cap, 0.0), dtype=float)
    caps = np.minimum(caps, (points[:, 2] - z_bottom) / max(-float(approach[2]), 1.0e-9))
    caps = np.maximum(caps, 0.0)
    depth = np.clip(residual, 0.0, caps)
    depth = np.maximum(depth, np.minimum(_MIN_DEPTH_M, caps))
    grasp = points + depth[:, None] * approach
    distance = np.linalg.norm(grasp - target, axis=1)
    order = np.lexsort((np.arange(points.shape[0]), distance))
    chosen = int(order[0])
    return grasp[chosen], float(depth[chosen])


# --------------------------------------------------------------------------- #
# decision
# --------------------------------------------------------------------------- #
def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("input_contract_error: inputs must be an object")

    points = _points(inputs.get("object_points"))
    center = _vector(inputs.get("object_center_world"), 3, "object_center_world")
    obb_rotation = _rotation_wxyz(inputs.get("object_orientation_wxyz"))

    label = inputs.get("target_label")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("input_contract_error: target_label must be a non-empty string")

    try:
        standoff = float(inputs.get("pregrasp_standoff_m"))
    except (TypeError, ValueError) as exc:
        raise ValueError("input_contract_error: pregrasp_standoff_m must be a number") from exc
    if not math.isfinite(standoff) or standoff < _STANDOFF_MIN_M or standoff > _STANDOFF_MAX_M:
        raise ValueError("input_contract_error: pregrasp_standoff_m outside [0.03, 0.18]")

    count = int(points.shape[0])
    span = np.ptp(points, axis=0)
    if count < _MIN_POINTS or float(np.max(span)) < _MIN_SPAN_M:
        return {
            "status": "no_geometry",
            "reason": (
                "observed surface for %r is too sparse or too small to decide a grasp "
                "(points=%d, max observed spread=%.4f m)"
                % (label.strip(), count, float(np.max(span)) if count else 0.0)
            ),
        }

    z_bottom = float(points[:, 2].min())
    z_top = float(points[:, 2].max())
    height = z_top - z_bottom
    centroid = points.mean(axis=0)

    # --- grasp point: measured anchor + bounded depth toward the medial point - #
    depth_cap = min(_MAX_DEPTH_M, 0.25 * height)
    grasp, _depth = _surface_grasp_point(points, centroid, _APPROACH, depth_cap, z_bottom)
    if grasp[2] > z_top:  # construction already guarantees this; keep it explicit
        grasp[2] = z_top

    # --- closing axis: narrow horizontal principal direction ----------------- #
    horizontal = points[:, :2] - points[:, :2].mean(axis=0)
    covariance = (horizontal.T @ horizontal) / float(count)
    eigenvalues, eigenvectors = np.linalg.eigh(covariance + 1.0e-15 * np.eye(2))
    minor = eigenvectors[:, int(np.argmin(eigenvalues))]
    closing = np.array([minor[0], minor[1], 0.0], dtype=float)
    if float(np.linalg.norm(closing)) < 1.0e-9:
        closing = np.array([1.0, 0.0, 0.0], dtype=float)
    closing = _unit(closing, "closing axis")

    # sign convention: agree with the published OBB axis of smallest observed extent
    extents = []
    for axis_index in range(3):
        projections = points @ obb_rotation[:, axis_index]
        extents.append(float(projections.max() - projections.min()))
    narrow_axis = obb_rotation[:, int(np.argmin(extents))]
    if float(np.dot(closing, narrow_axis)) < 0.0:
        closing = -closing

    # --- TCP frame, quaternion and pregrasp --------------------------------- #
    closing = _unit(closing - float(np.dot(closing, _APPROACH)) * _APPROACH, "closing axis")
    binormal = _unit(np.cross(_APPROACH, closing), "binormal axis")
    quaternion = _quaternion_xyzw(np.column_stack([_APPROACH, closing, binormal]))
    pregrasp = grasp - standoff * _APPROACH

    values = np.concatenate([grasp, quaternion, _APPROACH, closing, pregrasp])
    if not np.all(np.isfinite(values)):
        raise ValueError("grasp_decision_error: non-finite decision value")

    return {
        "grasp_position": [float(v) for v in grasp],
        "grasp_quaternion_xyzw": [float(v) for v in quaternion],
        "approach_axis": [float(v) for v in _APPROACH],
        "closing_axis": [float(v) for v in closing],
        "pregrasp_position": [float(v) for v in pregrasp],
        "pregrasp_standoff_m": float(standoff),
    }
