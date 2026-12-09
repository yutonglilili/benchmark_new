"""candidate_01 -- discrete measured-anchor grasp bank with combined-cost ranking.

Decision method (one construct: generate a legal candidate bank from the measured
surface, then rank it):

  * the candidate bank is built from the *measured* segmented surface.  Every
    observed surface point is a possible surface anchor; each anchor is extended
    along a candidate approach axis by a bounded depth step (0 %, 50 % or 100 % of
    at most 20 mm and at most a quarter of the observed height), so every
    generated gripper centre stays at or below the observed top.  Two medial
    lines (the observed horizontal centroid and the visible OBB centre axis,
    sampled over the observed height) are added so the bank also contains
    medial, well-centred candidates that are not tied to one surface point;
  * the approach bank is not a single fixed family: the vertical approach is
    combined with 20 deg and 35 deg tilts toward the horizontal principal axes of
    the observed cloud and toward the observed (visible) side of the object.  All
    members keep a strictly positive downward component, so no candidate ever
    comes from below the observed support;
  * every candidate is projected into the observed horizontal footprint (with a
    2 mm inset) and capped 1 mm below the observed top, so each bank member is a
    legal grasp under the declared gates;
  * bank members are ranked by the declared comparative objective, the sum of the
    surface gap (distance from the gripper centre to the nearest observed surface
    point) and the centering offset (horizontal distance from the gripper centre
    to the observed horizontal centroid of the surface), each normalised by its
    declared 0.05 m scale.  The lowest-cost legal candidate is returned, with
    deterministic ordering for ties;
  * the TCP +Y closing axis is the narrow in-plane direction of the measured
    points in a height band around the chosen gripper centre (this is the
    cross-section the jaws have to straddle), sign-aligned with the published OBB
    axis of smallest observed extent;
  * the pregrasp point is the grasp point backed off by exactly the requested
    standoff along the returned approach axis (published Lift2 TCP semantics,
    p_pregrasp = p_grasp - standoff * R[:, 0]).

Contract handling: malformed, non-finite, wrong-shaped or out-of-band inputs are
contract errors (ValueError).  A valid but uninformative surface -- fewer than six
observed points, or a largest observed spread below 2 cm -- returns the explicit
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

_MAX_DEPTH_M = 0.02
_DEPTH_FRACTIONS = (0.0, 0.5, 1.0)
_TILT_DEGREES = (20.0, 35.0)
_Z_MARGIN_M = 1.0e-3
_FOOTPRINT_INSET_M = 2.0e-3

_GAP_SCALE_M = 0.05        # declared gap_scale_m of the frozen evaluation
_CENTERING_SCALE_M = 0.05  # declared centering_scale_m of the frozen evaluation

_MAX_ANCHORS = 240
_MEDIAL_SAMPLES = 21
_DIRECTION_DEDUPE_COS = math.cos(math.radians(10.0))
_CHUNK = 512


# --------------------------------------------------------------------------- #
# input decoding / hard contract checks
# --------------------------------------------------------------------------- #
def _decode(value):
    """Accept plain values, the public array envelope, or a raw replay payload."""
    if isinstance(value, dict):
        if "npy" in value:
            try:
                return np.load(io.BytesIO(base64.b64decode(value["npy"])), allow_pickle=False)
            except Exception as exc:  # pragma: no cover - defensive
                raise ValueError("input_contract_error: undecodable array payload") from exc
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


# --------------------------------------------------------------------------- #
# small geometry helpers
# --------------------------------------------------------------------------- #
def _plane_basis(approach):
    helper = np.array([1.0, 0.0, 0.0])
    if abs(float(np.dot(approach, helper))) > 0.9:
        helper = np.array([0.0, 1.0, 0.0])
    b1 = _unit(np.cross(approach, helper), "plane basis")
    b2 = np.cross(approach, b1)
    return b1, _unit(b2, "plane basis")


def _dedupe_directions(directions):
    out = []
    for direction in directions:
        vec = np.asarray(direction, dtype=float).reshape(3)
        norm = float(np.linalg.norm(vec))
        if not math.isfinite(norm) or norm < 1.0e-9:
            continue
        vec = vec / norm
        if any(float(np.dot(vec, kept)) > _DIRECTION_DEDUPE_COS for kept in out):
            continue
        out.append(vec)
    return out


def _nearest_gap(positions, cloud):
    """Distance from every position to the nearest observed surface point."""
    gaps = np.empty(positions.shape[0], dtype=float)
    for start in range(0, positions.shape[0], _CHUNK):
        stop = min(start + _CHUNK, positions.shape[0])
        delta = positions[start:stop, None, :] - cloud[None, :, :]
        gaps[start:stop] = np.sqrt(np.einsum("ijk,ijk->ij", delta, delta)).min(axis=1)
    return gaps


def _narrow_in_plane_direction(local_points, approach):
    """Narrow in-plane direction of the measured points around the grasp centre."""
    b1, b2 = _plane_basis(approach)
    centred = local_points - local_points.mean(axis=0)
    coords = np.column_stack([centred @ b1, centred @ b2])
    if coords.shape[0] >= 2:
        cov = (coords.T @ coords) / float(coords.shape[0])
        cov = cov + 1.0e-12 * np.eye(2)
        values, vectors = np.linalg.eigh(cov)
        minor = vectors[:, int(np.argmin(values))]
        candidate = minor[0] * b1 + minor[1] * b2
        norm = float(np.linalg.norm(candidate))
        if math.isfinite(norm) and norm > 1.0e-9:
            return candidate / norm
    return b1


# --------------------------------------------------------------------------- #
# decision
# --------------------------------------------------------------------------- #
def run(inputs):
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
    if count < _MIN_POINTS or float(np.max(span)) < _MIN_SPREAD_M:
        return {
            "status": "no_geometry",
            "reason": (
                "observed surface for %r is too sparse or too small for an admissible grasp "
                "(points=%d, largest observed spread=%.4f m)"
                % (label.strip(), count, float(np.max(span)))
            ),
        }

    centroid = points.mean(axis=0)
    centroid_xy = centroid[:2]
    z_top = float(points[:, 2].max())
    z_bottom = float(points[:, 2].min())
    height = max(z_top - z_bottom, 1.0e-9)

    low = points[:, :2].min(axis=0)
    high = points[:, :2].max(axis=0)
    inset = np.minimum(_FOOTPRINT_INSET_M, 0.15 * np.maximum(high - low, 0.0))
    low_in = low + inset
    high_in = high - inset

    # --- approach bank: vertical plus bounded tilts (always downward) -------- #
    down = np.array([0.0, 0.0, -1.0])
    horizontal = points[:, :2] - centroid_xy
    cov = (horizontal.T @ horizontal) / float(count)
    values, vectors = np.linalg.eigh(cov + 1.0e-12 * np.eye(2))
    major = vectors[:, int(np.argmax(values))]
    minor = vectors[:, int(np.argmin(values))]
    side = centroid_xy - center[:2]
    side_norm = float(np.linalg.norm(side))
    if side_norm > 4.0e-3:
        side = side / side_norm
    else:
        side = minor

    horiz_dirs = _dedupe_directions(
        [
            np.array([major[0], major[1], 0.0]),
            np.array([-major[0], -major[1], 0.0]),
            np.array([minor[0], minor[1], 0.0]),
            np.array([-minor[0], -minor[1], 0.0]),
            np.array([side[0], side[1], 0.0]),
            np.array([-side[0], -side[1], 0.0]),
        ]
    )

    approaches = [down]
    for tilt in _TILT_DEGREES:
        angle = math.radians(float(tilt))
        for horiz in horiz_dirs:
            candidate = math.cos(angle) * down + math.sin(angle) * horiz
            approaches.append(_unit(candidate, "approach axis"))

    # --- candidate bank ----------------------------------------------------- #
    depth_cap = min(_MAX_DEPTH_M, 0.25 * height)
    stride = max(1, count // _MAX_ANCHORS)
    anchors = points[::stride]
    medial_z = np.linspace(z_bottom, z_top, _MEDIAL_SAMPLES)

    positions = []
    approach_index = []
    for index, approach in enumerate(approaches):
        for anchor in anchors:
            for fraction in _DEPTH_FRACTIONS:
                positions.append(anchor + float(fraction) * depth_cap * approach)
                approach_index.append(index)
        for z_value in medial_z:
            positions.append(np.array([centroid_xy[0], centroid_xy[1], float(z_value)]))
            approach_index.append(index)
            positions.append(np.array([center[0], center[1], float(z_value)]))
            approach_index.append(index)

    bank = np.asarray(positions, dtype=float)
    bank_index = np.asarray(approach_index, dtype=int)

    # --- make every bank member legal, then rank --------------------------- #
    bank[:, 0] = np.clip(bank[:, 0], low_in[0], high_in[0])
    bank[:, 1] = np.clip(bank[:, 1], low_in[1], high_in[1])
    bank[:, 2] = np.minimum(bank[:, 2], z_top - _Z_MARGIN_M)

    gaps = _nearest_gap(bank, points)
    centering = np.linalg.norm(bank[:, :2] - centroid_xy.reshape(1, 2), axis=1)
    cost = gaps / _GAP_SCALE_M + centering / _CENTERING_SCALE_M
    chosen = int(np.argmin(cost))

    approach = approaches[int(bank_index[chosen])]
    grasp = bank[chosen].copy()

    # --- closing axis: narrow measured cross-section around the grasp ------- #
    band = max(0.008, 0.2 * height)
    local = points[np.abs(points[:, 2] - float(grasp[2])) <= band]
    if local.shape[0] < 4:
        local = points
    closing = _narrow_in_plane_direction(local, approach)
    closing = _unit(closing - float(np.dot(closing, approach)) * approach, "closing axis")

    obb_extents = []
    for axis in range(3):
        projection = points @ obb_rotation[:, axis]
        obb_extents.append(float(projection.max() - projection.min()))
    narrow_obb = obb_rotation[:, int(np.argmin(obb_extents))]
    if float(np.dot(closing, narrow_obb)) < 0.0:
        closing = -closing

    binormal = _unit(np.cross(approach, closing), "binormal axis")
    closing = np.cross(binormal, approach)
    closing = _unit(closing, "closing axis")

    rotation = np.column_stack([approach, closing, binormal])
    quaternion = _quaternion_xyzw(rotation)
    pregrasp = grasp - standoff * approach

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
