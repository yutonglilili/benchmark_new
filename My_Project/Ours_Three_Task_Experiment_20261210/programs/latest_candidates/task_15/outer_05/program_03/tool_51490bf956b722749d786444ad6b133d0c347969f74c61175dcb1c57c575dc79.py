"""candidate_02 -- discrete legal placement grid with lexicographic selection.

Decision method (one construct: enumerate a bounded discrete legal set built
from the measured surface, then select it lexicographically):

  * the height ladder is the declared clearance ladder
    {0.030, 0.035, 0.040, 0.045, 0.050, 0.055, 0.060} m above the observed
    bottom, plus the exact top-limited level (observed top minus a 1 mm margin)
    when it is admissible.  Every level is at or below the observed top and at
    or above the necessary 0.03 m bottom clearance; levels that violate either
    bound are dropped instead of being clipped into an illegal pose;
  * the horizontal candidate set is a 7 x 7 grid over the observed axis-aligned
    footprint (1 mm inset) plus the measured horizontal centroid and the
    published visible OBB centre, each clamped into the same inset footprint;
  * every (height, horizontal) pair is a legal candidate; the selected member is
    the lexicographic minimum of (larger bottom clearance, smaller horizontal
    centering offset to the observed centroid, smaller distance to the nearest
    observed surface point, deterministic x/y order).  No scalar cost is used;
  * the approach is the world -Z direction (downward); the closing axis is the
    observed OBB axis that is not parallel to the approach and has the smallest
    measured extent along it, projected into the plane orthogonal to the
    approach.  The quaternion is built from the resulting orthonormal columns
    and the pregrasp point is backed off by exactly the requested standoff.

Contract handling: malformed, non-finite, wrong-shaped or out-of-band inputs are
contract errors (ValueError).  A valid but uninformative surface -- fewer than
six observed points, or a largest observed spread below 2 cm -- or a surface
too short to admit the declared clearance band returns the explicit
``no_geometry`` refusal; no pose is invented for it.
"""

from __future__ import annotations

import base64
import io
import math

import numpy as np

_STANDOFF_MIN_M = 0.03
_STANDOFF_MAX_M = 0.18
_MIN_POINTS = 6
_MIN_SPREAD_M = 0.02
_DEGENERATE_SPREAD_M = 1.0e-9

# declared placement band (the frozen evaluation's public parameters)
_REQUIRED_CLEARANCE_M = 0.03    # bottom_clearance_min_m gate
_PREFERRED_CLEARANCE_M = 0.06   # clearance_scale_m: full raised-weight credit
_TOP_MARGIN_M = 1.0e-3          # keep the pose strictly at or below the observed top
_FOOTPRINT_INSET_M = 1.0e-3     # keep the centre strictly inside the observed footprint
_CENTERING_SCALE_M = 0.05
_GAP_SCALE_M = 0.05
_CHUNK = 512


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
    if pts.shape[0] > 1 and float(np.max(np.ptp(pts, axis=0))) < _DEGENERATE_SPREAD_M:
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


def _unit(vec, name):
    arr = np.asarray(vec, dtype=float).reshape(3)
    norm = float(np.linalg.norm(arr))
    if not math.isfinite(norm) or norm < 1.0e-12:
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


def _nearest_gap(positions, cloud):
    """Distance from every position to the nearest observed surface point."""
    gaps = np.empty(positions.shape[0], dtype=float)
    for start in range(0, positions.shape[0], _CHUNK):
        stop = min(start + _CHUNK, positions.shape[0])
        delta = positions[start:stop, None, :] - cloud[None, :, :]
        gaps[start:stop] = np.sqrt(np.einsum("ijk,ijk->ij", delta, delta)).min(axis=1)
    return gaps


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


def _sparse_reason(label, points):
    span = np.ptp(points, axis=0)
    return {
        "status": "no_geometry",
        "reason": (
            "observed surface for %r is too sparse or too small for an admissible grasp "
            "(points=%d, largest observed spread=%.4f m)"
            % (label, int(points.shape[0]), float(np.max(span)))
        ),
    }


def _short_surface_reason(label, z_lo, z_hi):
    return {
        "status": "no_geometry",
        "reason": (
            "observed surface for %r is too short to place the gripper centre at least "
            "%.3f m above the observed bottom while staying at or below the observed top "
            "(observed height=%.4f m)"
            % (label, _REQUIRED_CLEARANCE_M, float(z_hi) - float(z_lo))
        ),
    }


def _footprint(points):
    low = points[:, :2].min(axis=0)
    high = points[:, :2].max(axis=0)
    inset = np.minimum(_FOOTPRINT_INSET_M, 0.2 * np.maximum(high - low, 0.0))
    return low + inset, high - inset


def _clamp_xy(xy, low, high):
    xy = np.asarray(xy, dtype=float).reshape(2)
    out = np.empty(2, dtype=float)
    for axis in range(2):
        if low[axis] <= high[axis]:
            out[axis] = float(np.clip(xy[axis], low[axis], high[axis]))
        else:
            out[axis] = 0.5 * (float(low[axis]) + float(high[axis]))
    return out


def _band_height(points):
    """Largest admissible clearance while staying at or below the observed top."""
    z_lo = float(points[:, 2].min())
    z_hi = float(points[:, 2].max())
    height = z_hi - z_lo
    margin = min(_TOP_MARGIN_M, 0.05 * max(height, 0.0))
    z = min(z_lo + _PREFERRED_CLEARANCE_M, z_hi - margin)
    return z, z - z_lo, z_lo, z_hi


def _obb_extents(points, obb):
    return np.array([float(np.ptp(points @ obb[:, axis])) for axis in range(3)], dtype=float)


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


_CLEARANCE_LADDER_M = (0.060, 0.055, 0.050, 0.045, 0.040, 0.035, 0.030)
_GRID_SAMPLES = 7


def _obb_closing(points, obb, approach):
    """Observed OBB axis that is not parallel to the approach and is narrowest."""
    extents = _obb_extents(points, obb)
    alignment = np.array([abs(float(np.dot(obb[:, axis], approach))) for axis in range(3)])
    chosen = None
    chosen_extent = None
    for axis in np.argsort(alignment):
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


def run(inputs):
    points, center, obb, label, standoff = _parse(inputs)
    span = np.ptp(points, axis=0)
    if points.shape[0] < _MIN_POINTS or float(np.max(span)) < _MIN_SPREAD_M:
        return _sparse_reason(label, points)

    z_lo = float(points[:, 2].min())
    z_hi = float(points[:, 2].max())
    height = z_hi - z_lo
    margin = min(_TOP_MARGIN_M, 0.05 * max(height, 0.0))
    top_limit = z_hi - margin

    levels = []
    for value in _CLEARANCE_LADDER_M:
        z = z_lo + float(value)
        if z <= top_limit and z - z_lo >= _REQUIRED_CLEARANCE_M:
            levels.append(z)
    # add the exact top-limited level only when the observed top is closer than
    # the largest credited clearance (the 0.06 m scale saturates the objective)
    if (_REQUIRED_CLEARANCE_M <= top_limit - z_lo < _PREFERRED_CLEARANCE_M
            and all(abs(top_limit - z) > 1.0e-9 for z in levels)):
        levels.append(top_limit)
    if not levels:
        return _short_surface_reason(label, z_lo, z_hi)

    low, high = _footprint(points)
    xs = (np.linspace(low[0], high[0], _GRID_SAMPLES) if high[0] > low[0]
          else np.array([0.5 * (low[0] + high[0])]))
    ys = (np.linspace(low[1], high[1], _GRID_SAMPLES) if high[1] > low[1]
          else np.array([0.5 * (low[1] + high[1])]))
    centroid_xy = points.mean(axis=0)[:2]
    xy_candidates = [np.array([float(x), float(y)]) for x in xs for y in ys]
    xy_candidates.append(np.asarray(centroid_xy, dtype=float))
    xy_candidates.append(_clamp_xy(center[:2], low, high))

    rows = []
    for z in levels:
        for xy in xy_candidates:
            clamped = _clamp_xy(xy, low, high)
            rows.append([clamped[0], clamped[1], float(z)])
    positions = np.asarray(rows, dtype=float)

    gaps = _nearest_gap(positions, points)
    centering = np.linalg.norm(positions[:, :2] - centroid_xy.reshape(1, 2), axis=1)
    clearance = positions[:, 2] - z_lo

    best = None
    for index in range(positions.shape[0]):
        key = (
            -round(float(clearance[index]), 9),
            round(float(centering[index]), 12),
            round(float(gaps[index]), 12),
            float(positions[index, 0]),
            float(positions[index, 1]),
            index,
        )
        if best is None or key < best[0]:
            best = (key, index)
    grasp = positions[int(best[1])].copy()
    approach = np.array([0.0, 0.0, -1.0])
    closing = _obb_closing(points, obb, approach)
    return _pose(grasp, approach, closing, standoff)
