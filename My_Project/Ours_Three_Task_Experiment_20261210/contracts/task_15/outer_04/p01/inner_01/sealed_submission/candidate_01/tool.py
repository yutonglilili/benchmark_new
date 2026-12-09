"""candidate_01 -- closed-form balanced fingertip plane on a downward approach.

Decision method (one construct: solve the declared two-sided placement problem
in closed form on the measured axis):

  * the approach is the world -Z direction, so the axial coordinate of an
    observed point is t = -z and the returned fingertip plane sits at one scalar
    level t_p = -grasp_z.  The two declared margins of that placement are then
    the exact first-order statistics of the same public cloud,
        support_clearance = max(t) - t_p        (observed material below the plane)
        grip_band         = t_p - min(t)        (observed material above the plane);
  * the necessary bounds are treated as hard constraints of the placement
    problem (support_clearance >= 0.03 m, grip_band >= 0.02 m, each with a
    0.2 mm policy margin) and the strict maximin of the two margins is solved
    analytically: the unconstrained optimum is the mid level
    (min(t)+max(t))/2, and the constrained optimum is that mid level projected
    onto the feasible interval, which is exactly the maximin point whenever the
    interval contains it.  The level is never clipped onto a fixed clearance
    ladder, so neither margin is saturated;
  * when the observed axial extent is too short for both bounds (extent below
    0.05 m + 2 * margin) no legal placement exists.  The rule then keeps the
    frozen support bound (the necessary bottom clearance) and puts the plane at
    the lowest level that still honours it, which is the best attainable
    grip-band under that safety constraint; it does not pretend to satisfy a
    bound the observation cannot support;
  * the horizontal placement is the observed horizontal centroid of the same
    cloud, which minimizes the transverse centering offset and always lies
    inside the observed footprint;
  * the closing axis is the published visible-OBB axis that is not near-parallel
    to the approach and has the smallest measured extent along itself, projected
    into the plane orthogonal to the approach; the quaternion is built from the
    orthonormal columns [+X approach, +Y closing, +Z binormal] and the pregrasp
    point is backed off by exactly the requested standoff.

Contract handling: a missing, wrong-shaped, non-finite or out-of-band input
field is a contract error (ValueError) - no default is invented.  A valid but
uninformative surface (fewer than eight observed points, a near-planar surface
whose thickness is below the declared 5 mm axial-extent minimum, or a surface
too small to admit a grasp) returns the explicit ``no_geometry`` refusal.

This is a placement-geometry decision only.  It makes no reachability, grasp
success, retention or task-completion claim.
"""

from __future__ import annotations

import base64
import io
import math

import numpy as np

# ---- declared contract and frozen placement constants -------------------------
_STANDOFF_MIN_M = 0.03
_STANDOFF_MAX_M = 0.18
_MIN_POINTS = 8                     # declared input minimum / rejection floor
_MIN_AXIAL_EXTENT_M = 0.005         # frozen near-planar rejection parameter
_MIN_MAJOR_EXTENT_M = 0.02          # surface too small to straddle with jaws
_SUPPORT_MIN_M = 0.03               # frozen necessary support-side clearance
_GRIP_MIN_M = 0.02                  # frozen necessary grip-side band
_GATE_EPS_M = 2.0e-4                # policy margin so a bound is met, not tied
_NUMERIC_EPS = 1.0e-12


# ---- public input decoding ----------------------------------------------------
def _decode(value):
    """Accept plain values, the public array projection, or a raw replay payload."""
    if isinstance(value, dict):
        if "npy" in value:
            payload = value["npy"]
            data = base64.b64decode(payload) if isinstance(payload, str) else bytes(payload)
            return np.load(io.BytesIO(data), allow_pickle=False)
        if "items" in value:
            return _decode(value["items"])
    return value


def _numeric(value, name):
    try:
        return np.asarray(_decode(value), dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("input_contract_error: %s must be numeric" % name) from exc


def _points(value):
    pts = _numeric(value, "object_points")
    if pts.ndim != 2 or pts.shape[1] != 3 or pts.shape[0] < 1:
        raise ValueError("input_contract_error: object_points must be (N>=1, 3)")
    if not np.all(np.isfinite(pts)):
        raise ValueError("input_contract_error: object_points contains non-finite values")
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
    if not math.isfinite(norm) or norm < 1.0e-9:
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


def _parse(inputs):
    """Decode and hard-check the five declared input fields."""
    if not isinstance(inputs, dict):
        raise ValueError("input_contract_error: inputs must be an object")
    for key in (
        "object_points",
        "object_center_world",
        "object_orientation_wxyz",
        "target_label",
        "pregrasp_standoff_m",
    ):
        if key not in inputs:
            raise ValueError("input_contract_error: missing %s" % key)
    points = _points(inputs.get("object_points"))
    center = _vector(inputs.get("object_center_world"), 3, "object_center_world")
    obb = _rotation_wxyz(inputs.get("object_orientation_wxyz"))
    label = inputs.get("target_label")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("input_contract_error: target_label must be a non-empty string")
    try:
        standoff = float(inputs.get("pregrasp_standoff_m"))
    except (TypeError, ValueError) as exc:
        raise ValueError("input_contract_error: pregrasp_standoff_m must be a number") from exc
    if not math.isfinite(standoff) or standoff < _STANDOFF_MIN_M or standoff > _STANDOFF_MAX_M:
        raise ValueError("input_contract_error: pregrasp_standoff_m outside [0.03, 0.18]")
    return points, center, obb, label.strip(), standoff


# ---- small geometry helpers ---------------------------------------------------
def _unit(vec, name):
    arr = np.asarray(vec, dtype=float).reshape(3)
    norm = float(np.linalg.norm(arr))
    if not math.isfinite(norm) or norm < _NUMERIC_EPS:
        raise ValueError("grasp_decision_error: degenerate %s" % name)
    return arr / norm


def _quaternion_xyzw(rot):
    """Unit quaternion (x, y, z, w) of a proper rotation matrix."""
    r = np.asarray(rot, dtype=float)
    trace = float(r[0, 0] + r[1, 1] + r[2, 2])
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        w = 0.25 * s
        x = (r[2, 1] - r[1, 2]) / s
        y = (r[0, 2] - r[2, 0]) / s
        z = (r[1, 0] - r[0, 1]) / s
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2.0
        w = (r[2, 1] - r[1, 2]) / s
        x = 0.25 * s
        y = (r[0, 1] + r[1, 0]) / s
        z = (r[0, 2] + r[2, 0]) / s
    elif r[1, 1] > r[2, 2]:
        s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2.0
        w = (r[0, 2] - r[2, 0]) / s
        x = (r[0, 1] + r[1, 0]) / s
        y = 0.25 * s
        z = (r[1, 2] + r[2, 1]) / s
    else:
        s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2.0
        w = (r[1, 0] - r[0, 1]) / s
        x = (r[0, 2] + r[2, 0]) / s
        y = (r[1, 2] + r[2, 1]) / s
        z = 0.25 * s
    quat = np.array([x, y, z, w], dtype=float)
    norm = float(np.linalg.norm(quat))
    if not math.isfinite(norm) or norm < 1.0e-9:
        raise ValueError("grasp_decision_error: could not build a unit TCP quaternion")
    quat = quat / norm
    if quat[3] < 0.0:
        quat = -quat
    return quat


def _plane_basis(approach):
    helper = np.array([1.0, 0.0, 0.0])
    if abs(float(np.dot(approach, helper))) > 0.9:
        helper = np.array([0.0, 1.0, 0.0])
    b1 = _unit(np.cross(approach, helper), "plane basis")
    b2 = _unit(np.cross(approach, b1), "plane basis")
    return b1, b2


def _principal_extents(points, centroid):
    """Full observed extents along the descending principal axes of the cloud."""
    centred = points - centroid
    try:
        _u, _s, vt = np.linalg.svd(centred, full_matrices=False)
    except np.linalg.LinAlgError as exc:  # pragma: no cover - defensive
        raise ValueError("grasp_decision_error: observed surface is degenerate") from exc
    extents = []
    for index in range(3):
        axis = np.asarray(vt[index], dtype=float)
        proj = centred @ axis
        extents.append(float(np.max(proj) - np.min(proj)))
    return extents


def _obb_extents(points, obb):
    return np.array([float(np.ptp(points @ obb[:, axis])) for axis in range(3)], dtype=float)


def _obb_closing(points, obb, approach):
    """Observed OBB axis that is not parallel to the approach and is narrowest."""
    extents = _obb_extents(points, obb)
    alignment = np.array([abs(float(np.dot(obb[:, axis], approach))) for axis in range(3)])
    chosen = None
    chosen_extent = None
    for axis in np.argsort(alignment, kind="stable"):
        axis = int(axis)
        candidate = obb[:, axis] - float(np.dot(obb[:, axis], approach)) * approach
        if float(np.linalg.norm(candidate)) < 0.2:
            continue
        if chosen_extent is None or float(extents[axis]) < chosen_extent:
            chosen = candidate
            chosen_extent = float(extents[axis])
    if chosen is None:
        b1, _b2 = _plane_basis(approach)
        chosen = b1
    return chosen


def _pose(grasp, approach, closing, standoff):
    """Assemble and validate the normal branch from an orthonormal TCP frame."""
    approach = _unit(approach, "approach axis")
    closing = np.asarray(closing, dtype=float).reshape(3)
    closing = closing - float(np.dot(closing, approach)) * approach
    closing = _unit(closing, "closing axis")
    binormal = _unit(np.cross(approach, closing), "binormal axis")
    closing = _unit(np.cross(binormal, approach), "closing axis")
    rotation = np.column_stack([approach, closing, binormal])
    quaternion = _quaternion_xyzw(rotation)
    grasp = np.asarray(grasp, dtype=float).reshape(3)
    pregrasp = grasp - float(standoff) * approach
    values = np.concatenate([grasp, quaternion, approach, closing, pregrasp])
    if not np.all(np.isfinite(values)):
        raise ValueError("grasp_decision_error: non-finite decision value")
    return {
        "grasp_position": [float(value) for value in grasp],
        "grasp_quaternion_xyzw": [float(value) for value in quaternion],
        "approach_axis": [float(value) for value in approach],
        "closing_axis": [float(value) for value in closing],
        "pregrasp_position": [float(value) for value in pregrasp],
        "pregrasp_standoff_m": float(standoff),
    }


def _rejection(reason):
    return {"status": "no_geometry", "reason": reason}


def run(inputs):
    points, center, obb, label, standoff = _parse(inputs)
    count = int(points.shape[0])
    if count < _MIN_POINTS:
        return _rejection(
            "observed surface for %r has %d points, below the declared %d-point "
            "minimum for a geometric grasp decision" % (label, count, _MIN_POINTS)
        )

    centroid = points.mean(axis=0)
    extents = _principal_extents(points, centroid)
    if extents[2] < _MIN_AXIAL_EXTENT_M:
        return _rejection(
            "observed surface for %r is near-planar: its thinnest observed extent "
            "(%.4f m) is below the declared %.3f m axial-extent minimum, so no "
            "fingertip plane can be placed on it" % (label, extents[2], _MIN_AXIAL_EXTENT_M)
        )
    if extents[0] < _MIN_MAJOR_EXTENT_M:
        return _rejection(
            "observed surface for %r is too small to straddle: its largest observed "
            "extent (%.4f m) is below %.3f m" % (label, extents[0], _MIN_MAJOR_EXTENT_M)
        )

    approach = np.array([0.0, 0.0, -1.0])
    axial = points @ approach                      # t_i = -z_i
    t_lo = float(np.min(axial))
    t_hi = float(np.max(axial))
    extent = t_hi - t_lo
    if extent < _MIN_AXIAL_EXTENT_M:
        return _rejection(
            "observed surface for %r is near-planar along the downward approach: its "
            "axial extent (%.4f m) is below the declared %.3f m minimum"
            % (label, extent, _MIN_AXIAL_EXTENT_M)
        )

    # hard bounds as constraints on the plane level t_p:
    #   grip_band = t_p - t_lo >= 0.02   ->  t_p >= t_lo + 0.02
    #   support   = t_hi - t_p >= 0.03   ->  t_p <= t_hi - 0.03
    lower = t_lo + _GRIP_MIN_M + _GATE_EPS_M
    upper = t_hi - _SUPPORT_MIN_M - _GATE_EPS_M
    mid = 0.5 * (t_lo + t_hi)
    if lower <= upper:
        # closed-form constrained maximin: project the unconstrained mid level
        # onto the feasible interval
        plane = float(min(max(mid, lower), upper))
    else:
        # no legal placement exists on this observation: keep the frozen support
        # bound and take the largest attainable grip band under it
        plane = float(upper)

    # the grasp point keeps the observed horizontal centroid (zero transverse
    # centering) and solves dot(grasp, approach) = plane exactly
    grasp = np.array([float(centroid[0]), float(centroid[1]), -plane], dtype=float)
    closing = _obb_closing(points, obb, approach)
    return _pose(grasp, approach, closing, standoff)
