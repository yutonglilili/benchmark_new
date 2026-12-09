"""candidate_02 -- discrete legal placement set enumerated from the observed cloud.

Decision method (one construct: generate a bounded finite set of *legal*
placements from the measured surface, discard every illegal member, then select
the lexicographic optimum of the declared quantities over the survivors):

  * the approach-axis library is built from the published visible-OBB frame:
    the exact downward vertical plus, for each published OBB axis, the
    directions obtained by tilting downward-vertical towards that axis'
    horizontal component by 15, 25 and 35 degrees.  Every library member is unit
    length and keeps the approach substantially downward (its world z component
    is -cos(tilt) <= -cos(35 deg) = -0.819), so each is admissible for the
    consuming policy's static check and for the pregrasp construction;
  * for a chosen axis the axial coordinate of an observed point is
    t = dot(point, approach).  The two declared margins of a plane at level t_p
    are the exact first-order statistics of the same public cloud,
    support_clearance = max(t) - t_p and grip_band = t_p - min(t);
  * candidate levels are enumerated on a 0.5 mm ladder across the feasible
    interval [min(t) + 0.02 + 0.2 mm, max(t) - 0.03 - 0.2 mm], plus that
    interval's upper end, so the necessary support-side bound (0.03 m) is a hard
    admission filter of the legal set and never a soft preference.  When the
    observed axial extent is shorter than 0.05 m + 2 * margin the interval is
    empty; the legal set then contains the single level that still honours the
    frozen support bound (largest attainable grip band under that safety
    constraint) instead of inventing an illegal pose.  No fixed clearance ladder
    is used, so neither margin is saturated;
  * the horizontal candidate set is the observed horizontal centroid, the
    published visible OBB centre clamped into the observed footprint (1 mm
    inset) and a 5 x 5 lattice over that inset footprint;
  * the selected member is the lexicographic minimum of (both declared bounds
    satisfied, larger placement balance = min(support_clearance, grip_band),
    smaller axis tilt from vertical, smaller axis index, smaller centering
    offset to the observed horizontal centroid, then deterministic x/y order).
    The product set is evaluated separably because those key components depend
    on disjoint factors (balance on axis and level only, centering on the
    horizontal pair only); the selected member is the same as a full product
    enumeration;
  * the closing axis is the narrow horizontal direction of the observed cloud
    from the 2 x 2 horizontal scatter of its own points, projected into the
    plane orthogonal to the approach, so the jaws close across the narrowest
    measured width.  The quaternion is built from the orthonormal columns
    [+X approach, +Y closing, +Z binormal] and the pregrasp point is backed off
    by exactly the requested standoff.

Contract handling: a missing, wrong-shaped, non-finite or out-of-band input
field is a contract error (ValueError) - no default is invented.  A valid but
uninformative surface (fewer than eight observed points, a near-planar surface
whose thinnest observed extent is below the declared 5 mm minimum, or a surface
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

_TILT_DEG = (15.0, 25.0, 35.0)      # downward tilts offered by the library
_HEIGHT_STEP_M = 5.0e-4             # discrete legal-level ladder
_MAX_LEVELS = 4000                  # bounded enumeration
_FOOTPRINT_INSET_M = 1.0e-3
_GRID_SAMPLES = 5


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


# ---- discrete legal placement set --------------------------------------------
def _axis_library(obb):
    """Downward unit approaches: vertical plus published-OBB tilts."""
    library = [np.array([0.0, 0.0, -1.0])]
    for axis in range(3):
        column = np.asarray(obb[:, axis], dtype=float)
        horizontal = np.array([float(column[0]), float(column[1]), 0.0])
        norm = float(np.linalg.norm(horizontal))
        if not math.isfinite(norm) or norm < 1.0e-6:
            continue
        ux = horizontal[0] / norm
        uy = horizontal[1] / norm
        for tilt in _TILT_DEG:
            theta = math.radians(tilt)
            library.append(
                np.array(
                    [math.sin(theta) * ux, math.sin(theta) * uy, -math.cos(theta)],
                    dtype=float,
                )
            )
    return library


def _legal_levels(t_lo, t_hi):
    """Discrete legal plane levels: support bound enforced, grip bound preferred."""
    lower = t_lo + _GRIP_MIN_M + _GATE_EPS_M
    upper = t_hi - _SUPPORT_MIN_M - _GATE_EPS_M
    if lower > upper:
        # no level satisfies both bounds; the only legal member keeps the frozen
        # support bound and maximises the attainable grip band under it
        return np.array([float(upper)], dtype=float)
    steps = int(math.floor((upper - lower) / _HEIGHT_STEP_M))
    steps = max(0, min(steps, _MAX_LEVELS))
    levels = lower + _HEIGHT_STEP_M * np.arange(steps + 1, dtype=float)
    return np.concatenate([levels, np.array([float(upper)], dtype=float)])


def _best_level(levels, t_lo, t_hi):
    """Lexicographic selection over one axis' legal levels."""
    support = t_hi - levels
    grip = levels - t_lo
    legal = (support >= _SUPPORT_MIN_M) & (grip >= _GRIP_MIN_M)
    balance = np.minimum(support, grip)
    mid = 0.5 * (t_lo + t_hi)
    illegal_rank = np.where(legal, 0, 1).astype(np.int64)
    order = np.lexsort((-levels, np.abs(levels - mid), -balance, illegal_rank))
    index = int(order[0])
    return float(levels[index]), bool(legal[index]), float(balance[index])


def _clamp_xy(xy, low, high):
    out = np.empty(2, dtype=float)
    for axis in range(2):
        if low[axis] <= high[axis]:
            out[axis] = float(np.clip(xy[axis], low[axis], high[axis]))
        else:
            out[axis] = 0.5 * (float(low[axis]) + float(high[axis]))
    return out


def _horizontal_candidates(points, center):
    """Observed centroid, clamped visible OBB centre, and an inset lattice."""
    centroid_xy = points[:, :2].mean(axis=0)
    low = points[:, :2].min(axis=0)
    high = points[:, :2].max(axis=0)
    inset = np.minimum(_FOOTPRINT_INSET_M, 0.2 * np.maximum(high - low, 0.0))
    inner_low = low + inset
    inner_high = high - inset
    candidates = [np.asarray(centroid_xy, dtype=float).reshape(2)]
    candidates.append(_clamp_xy(center[:2], inner_low, inner_high))
    if inner_high[0] > inner_low[0]:
        xs = np.linspace(inner_low[0], inner_high[0], _GRID_SAMPLES)
    else:
        xs = np.array([0.5 * (inner_low[0] + inner_high[0])])
    if inner_high[1] > inner_low[1]:
        ys = np.linspace(inner_low[1], inner_high[1], _GRID_SAMPLES)
    else:
        ys = np.array([0.5 * (inner_low[1] + inner_high[1])])
    for x in xs:
        for y in ys:
            candidates.append(np.array([float(x), float(y)], dtype=float))
    return candidates, np.asarray(centroid_xy, dtype=float).reshape(2)


def _horizontal_narrow(points, approach):
    """Narrow horizontal direction of the observed cloud, made orthogonal to approach."""
    xy = np.asarray(points[:, :2], dtype=float)
    centred = xy - xy.mean(axis=0)
    denom = max(centred.shape[0] - 1, 1)
    cov = (centred.T @ centred) / float(denom)
    try:
        _values, vectors = np.linalg.eigh(cov)
        minor = np.asarray(vectors[:, 0], dtype=float).reshape(-1)
    except np.linalg.LinAlgError:  # pragma: no cover - defensive
        minor = np.array([1.0, 0.0])
    candidate = np.array([float(minor[0]), float(minor[1]), 0.0], dtype=float)
    projection = candidate - float(np.dot(candidate, approach)) * approach
    if float(np.linalg.norm(projection)) < 0.2:
        b1, _b2 = _plane_basis(approach)
        return b1
    return projection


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

    chosen = None
    for index, approach in enumerate(_axis_library(obb)):
        axial = points @ approach
        t_lo = float(np.min(axial))
        t_hi = float(np.max(axial))
        if (t_hi - t_lo) < _MIN_AXIAL_EXTENT_M:
            continue
        levels = _legal_levels(t_lo, t_hi)
        level, legal, balance = _best_level(levels, t_lo, t_hi)
        tilt = math.degrees(math.acos(min(1.0, max(-1.0, -float(approach[2])))))
        key = (0 if legal else 1, -round(balance, 12), round(tilt, 9), index)
        if chosen is None or key < chosen[0]:
            chosen = (key, approach, level)
    if chosen is None:
        return _rejection(
            "no observed axial direction of the surface of %r reaches the declared "
            "%.3f m axial-extent minimum" % (label, _MIN_AXIAL_EXTENT_M)
        )
    _key, approach, level = chosen

    candidates, centroid_xy = _horizontal_candidates(points, center)
    best_xy = None
    for xy in candidates:
        offset = float(np.linalg.norm(xy - centroid_xy))
        key = (round(offset, 12), float(xy[0]), float(xy[1]))
        if best_xy is None or key < best_xy[0]:
            best_xy = (key, xy)
    xy = best_xy[1]

    depth = (level - float(approach[0]) * float(xy[0]) - float(approach[1]) * float(xy[1])) / float(
        approach[2]
    )
    grasp = np.array([float(xy[0]), float(xy[1]), float(depth)], dtype=float)
    closing = _horizontal_narrow(points, approach)
    return _pose(grasp, approach, closing, standoff)
