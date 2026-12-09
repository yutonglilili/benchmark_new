"""candidate_02 -- continuous cost-volume search over the observed grasp region.

Decision method (one construct: search the admissible space, then refine):

  * the admissible set is the observed grasp volume: the axis-aligned horizontal
    footprint of the measured surface inset by 2 mm, and the observed height range
    capped 1 mm below the observed top.  Every point of that set is legal under
    the declared gates (inside the observed footprint, at or below the observed
    top), so no gate is enforced after the fact;
  * the approach is swept over a bank that is derived from the world frame, not
    from one fixed family: the vertical approach plus 15, 30 and 45 degree tilts
    toward eight world azimuths.  Every member keeps a strictly positive downward
    component (cos(45 deg) at worst), so no approach comes from below the observed
    support surface;
  * the objective is evaluated on an 8 mm lattice over the admissible volume, and
    the best lattice point is refined by a bounded pattern search (4 mm, 2 mm,
    1 mm and 0.5 mm steps) on the full-resolution cloud, so the returned centre is
    a locally optimal legal grasp rather than a lattice artefact.  The objective is
    the declared comparative one: the surface gap (distance from the gripper centre
    to the nearest observed surface point) plus the centering offset (horizontal
    distance to the observed horizontal centroid), each normalised by its declared
    0.05 m scale;
  * the approach axis is then selected from that bank at the chosen centre by
    measured approach-corridor obstruction: the member whose corridor behind the
    gripper centre (1.2 cm to 6 cm back, within 2 cm of the axis) contains the
    fewest observed points wins, with the more vertical member as the deterministic
    tie-break.  The returned tilt is therefore driven by the observed material
    distribution rather than being one fixed family;
  * the TCP +Y closing axis is the narrow tangent direction of the measured
    points in the local neighbourhood of the chosen centre (plane fit through its
    nearest measured neighbours), orthogonalised against the approach axis and
    sign-aligned with the published OBB axis of smallest observed extent;
  * the pregrasp point is the grasp point backed off by exactly the requested
    standoff along the returned approach axis (p_pregrasp = p_grasp - standoff *
    R[:, 0]).

Contract handling: malformed, non-finite, wrong-shaped or out-of-band inputs are
contract errors (ValueError).  A valid but uninformative surface -- fewer than six
observed points, or a largest observed spread below 2 cm -- returns the explicit
``no_geometry`` refusal instead of a fabricated pose.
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

_Z_MARGIN_M = 1.0e-3
_FOOTPRINT_INSET_M = 2.0e-3

_GAP_SCALE_M = 0.05        # declared gap_scale_m of the frozen evaluation
_CENTERING_SCALE_M = 0.05  # declared centering_scale_m of the frozen evaluation

_LATTICE_M = 0.008
_MAX_LATTICE = 13
_TILT_DEGREES = (15.0, 30.0, 45.0)
_AZIMUTH_COUNT = 8
_COARSE_CLOUD = 160
_REFINE_STEPS_M = (0.004, 0.002, 0.001, 0.0005)
_REFINE_ROUNDS = 24
_KNN = 30
_CHUNK = 256


# --------------------------------------------------------------------------- #
# input decoding / hard contract checks
# --------------------------------------------------------------------------- #
def _decode(value):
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
# objective and search helpers
# --------------------------------------------------------------------------- #
def _gaps(positions, cloud):
    gaps = np.empty(positions.shape[0], dtype=float)
    for start in range(0, positions.shape[0], _CHUNK):
        stop = min(start + _CHUNK, positions.shape[0])
        delta = positions[start:stop, None, :] - cloud[None, :, :]
        gaps[start:stop] = np.sqrt(np.einsum("ijk,ijk->ij", delta, delta)).min(axis=1)
    return gaps


def _cost(positions, cloud, centroid_xy):
    gaps = _gaps(positions, cloud)
    centering = np.linalg.norm(positions[:, :2] - centroid_xy.reshape(1, 2), axis=1)
    return gaps / _GAP_SCALE_M + centering / _CENTERING_SCALE_M


def _point_cost(position, cloud, centroid_xy):
    gap = float(np.min(np.linalg.norm(cloud - position.reshape(1, 3), axis=1)))
    centering = float(np.linalg.norm(position[:2] - centroid_xy))
    return gap / _GAP_SCALE_M + centering / _CENTERING_SCALE_M


def _clamp(position, low, high, z_ceiling):
    out = np.array(position, dtype=float)
    out[0] = min(max(out[0], low[0]), high[0])
    out[1] = min(max(out[1], low[1]), high[1])
    out[2] = min(max(out[2], low[2]), z_ceiling)
    return out


def _axes_from_world(count):
    out = []
    for index in range(count):
        angle = 2.0 * math.pi * float(index) / float(count)
        out.append(np.array([math.cos(angle), math.sin(angle), 0.0]))
    return out


def _narrow_tangent(cloud, grasp, approach):
    distances = np.linalg.norm(cloud - grasp.reshape(1, 3), axis=1)
    order = np.argsort(distances, kind="stable")[: min(_KNN, cloud.shape[0])]
    local = cloud[order]
    helper = np.array([1.0, 0.0, 0.0])
    if abs(float(np.dot(approach, helper))) > 0.9:
        helper = np.array([0.0, 1.0, 0.0])
    b1 = _unit(np.cross(approach, helper), "plane basis")
    b2 = _unit(np.cross(approach, b1), "plane basis")
    centred = local - local.mean(axis=0)
    coords = np.column_stack([centred @ b1, centred @ b2])
    if coords.shape[0] >= 2:
        cov = (coords.T @ coords) / float(coords.shape[0]) + 1.0e-12 * np.eye(2)
        values, vectors = np.linalg.eigh(cov)
        minor = vectors[:, int(np.argmin(values))]
        candidate = minor[0] * b1 + minor[1] * b2
        norm = float(np.linalg.norm(candidate))
        if math.isfinite(norm) and norm > 1.0e-9:
            return candidate / norm
    return b1


def _corridor_obstruction(cloud, grasp, approach, near_m=0.012, far_m=0.060, radius_m=0.020):
    """Measured material inside the approach corridor behind the gripper centre.

    Points closer than near_m along the corridor are the material being grasped and
    are not obstructions; points between near_m and far_m within radius_m of the
    corridor axis are (they sit where the open jaws and the wrist travel).
    """
    axis_back = -np.asarray(approach, dtype=float).reshape(3)
    delta = cloud - grasp.reshape(1, 3)
    along = delta @ axis_back
    perp = np.linalg.norm(delta - np.outer(along, axis_back), axis=1)
    blocked = (along > near_m) & (along <= far_m) & (perp < radius_m)
    return int(np.count_nonzero(blocked))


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
    _center = _vector(inputs.get("object_center_world"), 3, "object_center_world")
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
                "observed surface for %r is too sparse or too small to search an admissible grasp "
                "(points=%d, largest observed spread=%.4f m)"
                % (label.strip(), count, float(np.max(span)))
            ),
        }

    centroid = points.mean(axis=0)
    centroid_xy = centroid[:2]
    z_top = float(points[:, 2].max())
    z_bottom = float(points[:, 2].min())
    height = max(z_top - z_bottom, 1.0e-9)
    z_ceiling = z_top - _Z_MARGIN_M

    raw_low = points[:, :2].min(axis=0)
    raw_high = points[:, :2].max(axis=0)
    inset = np.minimum(_FOOTPRINT_INSET_M, 0.15 * np.maximum(raw_high - raw_low, 0.0))
    low = np.array([raw_low[0] + inset[0], raw_low[1] + inset[1], z_bottom])
    high = np.array([raw_high[0] - inset[0], raw_high[1] - inset[1], z_ceiling])

    stride = max(1, count // _COARSE_CLOUD)
    coarse = points[::stride]

    # --- approach bank: vertical plus bounded world-azimuth tilts ----------- #
    down = np.array([0.0, 0.0, -1.0])
    approaches = [down]
    for tilt in _TILT_DEGREES:
        angle = math.radians(float(tilt))
        for axis in _axes_from_world(_AZIMUTH_COUNT):
            approaches.append(_unit(math.cos(angle) * down + math.sin(angle) * axis, "approach axis"))

    # --- coarse lattice over the admissible volume -------------------------- #
    def lattice(low_v, high_v):
        n_x = int(min(_MAX_LATTICE, max(3, math.floor((high_v[0] - low_v[0]) / _LATTICE_M) + 1)))
        n_y = int(min(_MAX_LATTICE, max(3, math.floor((high_v[1] - low_v[1]) / _LATTICE_M) + 1)))
        n_z = int(min(_MAX_LATTICE, max(3, math.floor((high_v[2] - low_v[2]) / _LATTICE_M) + 1)))
        xs = np.linspace(low_v[0], high_v[0], n_x)
        ys = np.linspace(low_v[1], high_v[1], n_y)
        zs = np.linspace(low_v[2], high_v[2], n_z)
        grid = np.stack(np.meshgrid(xs, ys, zs, indexing="ij"), axis=-1)
        return grid.reshape(-1, 3)

    lattice_points = lattice(low, high)
    cost_lattice = _cost(lattice_points, coarse, centroid_xy)
    best_index = int(np.argmin(cost_lattice))
    best_position = lattice_points[best_index].copy()
    best_cost = float(cost_lattice[best_index])

    # --- bounded pattern refinement on the full-resolution cloud ------------ #
    best_cost = _point_cost(best_position, points, centroid_xy)
    directions = [
        np.array([1.0, 0.0, 0.0]),
        np.array([-1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, -1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
        np.array([0.0, 0.0, -1.0]),
    ]
    for step in _REFINE_STEPS_M:
        for _round in range(_REFINE_ROUNDS):
            improved = False
            for direction in directions:
                trial = _clamp(best_position + step * direction, low, high, z_ceiling)
                trial_cost = _point_cost(trial, points, centroid_xy)
                if trial_cost < best_cost - 1.0e-12:
                    best_position = trial
                    best_cost = trial_cost
                    improved = True
            if not improved:
                break

    grasp = _clamp(best_position, low, high, z_ceiling)

    # --- approach axis: least-obstructed member of the measured bank -------- #
    best_approach = approaches[0]
    best_key = None
    for candidate in approaches:
        obstruction = _corridor_obstruction(points, grasp, candidate)
        down_component = -float(candidate[2])
        key = (obstruction, -down_component)
        if best_key is None or key < best_key:
            best_key = key
            best_approach = candidate
    approach = best_approach

    # --- TCP frame ---------------------------------------------------------- #
    closing = _narrow_tangent(points, grasp, approach)
    closing = _unit(closing - float(np.dot(closing, approach)) * approach, "closing axis")
    obb_extents = []
    for axis in range(3):
        projection = points @ obb_rotation[:, axis]
        obb_extents.append(float(projection.max() - projection.min()))
    narrow_obb = obb_rotation[:, int(np.argmin(obb_extents))]
    if float(np.dot(closing, narrow_obb)) < 0.0:
        closing = -closing

    binormal = _unit(np.cross(approach, closing), "binormal axis")
    closing = _unit(np.cross(binormal, approach), "closing axis")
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
