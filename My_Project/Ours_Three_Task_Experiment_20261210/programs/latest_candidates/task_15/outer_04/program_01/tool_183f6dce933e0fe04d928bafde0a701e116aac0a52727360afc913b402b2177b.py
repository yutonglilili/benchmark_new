"""candidate_03 -- continuous downward-cone fit of the balanced fingertip plane.

Decision method (one construct: a robust continuous search over the admissible
approach direction, followed by the exact-extrema placement rule):

  * the decision is parameterised by the approach direction rather than fixed to
    a ladder or to a published frame.  The search set is a lattice over the
    downward cone that the consuming policy admits: tilt 0..35 degrees from
    world -Z in 5 degree rings with 24 azimuths, plus each principal direction of
    the observed cloud that falls inside that cone.  Every member keeps the
    approach substantially downward (world z component <= -cos(35 deg)), so the
    returned frame stays inside the consumer's static +X/+Y admission slack and
    the pregrasp stays geometrically above the grasp;
  * each direction is scored with a robust statistic of the same public cloud:
    half of the 1st-99th percentile axial span of the observed points.  The
    trimmed span keeps single-view depth spikes and isolated segment pixels from
    deciding the direction, which is the failure mode of an untrimmed axial
    estimate on a partial view;
  * the direction with the largest robust margin is then refined locally in
    tilt (+-3 degrees in 1 degree steps) and azimuth (+-15 degrees in 7.5 degree
    steps), and the best member of (both declared bounds satisfied by the exact
    placement, larger robust margin, larger measured placement balance, smaller
    tilt, deterministic order) is selected.  The declared bound on the
    support-side clearance is therefore always applied to the *exact* extremes
    of the observed cloud, never to a quantile: the robust statistic only
    chooses the direction, while the plane level is chosen with the exact
    first-order statistics;
  * for the selected direction the plane level is the constrained maximin of the
    two declared margins, support_clearance = max(t) - t_p and
    grip_band = t_p - min(t): the mid level projected onto the interval where
    both necessary bounds hold, and the frozen support bound alone when the
    observed axial extent is too short for both.  Neither margin is saturated on
    a fixed clearance rung;
  * the horizontal placement is the observed horizontal centroid of the same
    cloud (zero transverse centering, always inside the observed footprint) and
    the grasp depth solves dot(grasp, approach) = t_p exactly;
  * the closing axis is the dominant in-plane direction of the observed cloud
    projected orthogonal to the approach, so the jaws open across the widest
    observed span and close on opposite walls.  The quaternion is built from the
    orthonormal columns [+X approach, +Y closing, +Z binormal] and the pregrasp
    point is backed off by exactly the requested standoff.

Contract handling: a missing, wrong-shaped, non-finite or out-of-band input
field is a contract error (ValueError) - no default is invented.  A valid but
uninformative surface (fewer than eight observed points, a near-planar surface
whose thinnest observed extent is below the declared 5 mm minimum, or a surface
too small to admit a grasp) returns the explicit ``no_geometry`` refusal.

This is a placement-geometry decision only.  The declared evaluation does not
measure IK, collision, jaw contact or retention, and this tool makes no
reachability, grasp-success, retention or task-completion claim.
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

_MAX_TILT_DEG = 35.0                # downward cone the consumer admits
_TILT_STEP_DEG = 5.0
_AZIMUTHS = 24
_REFINE_TILT_DEG = (-3.0, -2.0, -1.0, 1.0, 2.0, 3.0)
_REFINE_AZIMUTH_DEG = (-15.0, -7.5, 7.5, 15.0)
_TRIM_PERCENT = 1.0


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


def _principal_frame(points, centroid):
    centred = points - centroid
    try:
        _u, _s, vt = np.linalg.svd(centred, full_matrices=False)
    except np.linalg.LinAlgError as exc:  # pragma: no cover - defensive
        raise ValueError("grasp_decision_error: observed surface is degenerate") from exc
    axes = []
    extents = []
    for index in range(3):
        axis = np.asarray(vt[index], dtype=float)
        proj = centred @ axis
        axes.append(axis)
        extents.append(float(np.max(proj) - np.min(proj)))
    return axes, extents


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


# ---- downward cone ------------------------------------------------------------
def _direction(tilt_deg, azimuth_rad):
    theta = math.radians(tilt_deg)
    return np.array(
        [
            math.sin(theta) * math.cos(azimuth_rad),
            math.sin(theta) * math.sin(azimuth_rad),
            -math.cos(theta),
        ],
        dtype=float,
    )


def _lattice():
    pairs = [(0.0, 0.0)]
    tilt = _TILT_STEP_DEG
    while tilt <= _MAX_TILT_DEG + 1.0e-9:
        for index in range(_AZIMUTHS):
            pairs.append((tilt, 2.0 * math.pi * index / _AZIMUTHS))
        tilt += _TILT_STEP_DEG
    return [_direction(tilt, azimuth) for tilt, azimuth in pairs]


def _cone_clipped(axis):
    """The given cloud direction oriented downward, or None outside the cone."""
    vec = np.asarray(axis, dtype=float).reshape(3)
    if float(vec[2]) > 0.0:
        vec = -vec
    norm = float(np.linalg.norm(vec))
    if not math.isfinite(norm) or norm < _NUMERIC_EPS:
        return None
    vec = vec / norm
    tilt = math.degrees(math.acos(min(1.0, max(-1.0, -float(vec[2])))))
    if tilt > _MAX_TILT_DEG + 1.0e-9:
        return None
    return vec


# ---- declared placement rule on one axis --------------------------------------
def _evaluate(points, approach):
    """Exact-extrema placement on one axis plus its robust direction statistic."""
    axial = points @ approach
    t_lo = float(np.min(axial))
    t_hi = float(np.max(axial))
    trimmed_lo = float(np.percentile(axial, _TRIM_PERCENT))
    trimmed_hi = float(np.percentile(axial, 100.0 - _TRIM_PERCENT))
    robust = 0.5 * (trimmed_hi - trimmed_lo)
    lower = t_lo + _GRIP_MIN_M + _GATE_EPS_M
    upper = t_hi - _SUPPORT_MIN_M - _GATE_EPS_M
    mid = 0.5 * (t_lo + t_hi)
    if lower <= upper:
        level = float(min(max(mid, lower), upper))
    else:
        level = float(upper)
    support = t_hi - level
    grip = level - t_lo
    legal = bool(support >= _SUPPORT_MIN_M and grip >= _GRIP_MIN_M)
    balance = min(support, grip)
    tilt = math.degrees(math.acos(min(1.0, max(-1.0, -float(approach[2])))))
    return {
        "level": level,
        "support": support,
        "grip": grip,
        "legal": legal,
        "balance": float(balance),
        "robust": float(robust),
        "tilt": float(tilt),
        "extent": float(t_hi - t_lo),
    }


def _key(record, index):
    return (
        0 if record["legal"] else 1,
        -round(record["robust"], 9),
        -round(record["balance"], 9),
        round(record["tilt"], 6),
        index,
    )


def _dominant_in_plane(points, approach):
    """Dominant observed in-plane direction, orthogonal to the approach."""
    centred = points - points.mean(axis=0)
    projected = centred - np.outer(centred @ approach, approach)
    cov = projected.T @ projected
    try:
        _values, vectors = np.linalg.eigh(cov)
        major = np.asarray(vectors[:, -1], dtype=float).reshape(3)
    except np.linalg.LinAlgError:  # pragma: no cover - defensive
        b1, _b2 = _plane_basis(approach)
        return b1
    major = major - float(np.dot(major, approach)) * approach
    if float(np.linalg.norm(major)) < 0.2:
        b1, _b2 = _plane_basis(approach)
        return b1
    return major


def run(inputs):
    points, center, obb, label, standoff = _parse(inputs)
    count = int(points.shape[0])
    if count < _MIN_POINTS:
        return _rejection(
            "observed surface for %r has %d points, below the declared %d-point "
            "minimum for a geometric grasp decision" % (label, count, _MIN_POINTS)
        )

    centroid = points.mean(axis=0)
    principal_axes, extents = _principal_frame(points, centroid)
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

    search = _lattice()
    for axis in principal_axes:
        clipped = _cone_clipped(axis)
        if clipped is not None:
            search.append(clipped)

    best = None
    for index, approach in enumerate(search):
        record = _evaluate(points, approach)
        if record["extent"] < _MIN_AXIAL_EXTENT_M:
            continue
        key = _key(record, index)
        if best is None or key < best[0]:
            best = (key, np.asarray(approach, dtype=float), record)
    if best is None:
        return _rejection(
            "no admissible downward approach of the surface of %r reaches the "
            "declared %.3f m axial-extent minimum" % (label, _MIN_AXIAL_EXTENT_M)
        )

    # local continuous refinement around the best lattice member
    winner = np.asarray(best[1], dtype=float)
    winner_record = best[2]
    winner_key = best[0]
    winner_tilt = winner_record["tilt"]
    winner_azimuth = math.atan2(float(winner[1]), float(winner[0]))
    for tilt_step in _REFINE_TILT_DEG:
        tilt = winner_tilt + tilt_step
        if tilt < 0.0 or tilt > _MAX_TILT_DEG + 1.0e-9:
            continue
        for azimuth_step in _REFINE_AZIMUTH_DEG:
            azimuth = winner_azimuth + math.radians(azimuth_step)
            approach = _direction(tilt, azimuth)
            record = _evaluate(points, approach)
            if record["extent"] < _MIN_AXIAL_EXTENT_M:
                continue
            key = _key(record, 0)
            if key < winner_key:
                winner = approach
                winner_record = record
                winner_key = key

    approach = _unit(winner, "approach axis")
    if abs(float(approach[2])) < 0.2:  # pragma: no cover - cone keeps |a_z| >= 0.819
        return _rejection(
            "the refined approach of the surface of %r is not downward enough for "
            "the consuming policy" % (label,)
        )
    level = float(winner_record["level"])
    depth = (level - float(approach[0]) * float(centroid[0])
             - float(approach[1]) * float(centroid[1])) / float(approach[2])
    grasp = np.array([float(centroid[0]), float(centroid[1]), float(depth)], dtype=float)
    closing = _dominant_in_plane(points, approach)
    return _pose(grasp, approach, closing, standoff)
