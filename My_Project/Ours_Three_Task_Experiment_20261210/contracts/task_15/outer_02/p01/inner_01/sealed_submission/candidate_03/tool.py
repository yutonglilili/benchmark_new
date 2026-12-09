"""candidate_03 -- fitted cross-section (medial-axis) rim grasp with straddle support.

Decision method (one construct: fit the observed cross-section, then place a
rim / wall grasp on the fitted medial axis):

  * the observed horizontal cross-section is summarised by an algebraic (Kasa)
    least-squares circle fitted to the *outer* measured ring of the segmented
    surface.  Its centre is the observed medial axis of the target, used instead of
    the raw point centroid, which is biased toward the visible side of a partial
    view.  The fit is validated (finite, positive radius, plausible magnitude) and
    falls back to the observed centroid when the visible arc is too partial to
    constrain a circle;
  * the grasp height is a rim grasp: one quarter of the observed height below the
    observed top, and never above it, so the gripper centre stays at or below the
    highest measured surface point and the jaws straddle the upper wall/rim rather
    than the interior floor of a hollow target;
  * the approach axis is tilted 25 degrees from straight down toward the *observed*
    (visible) side of the object, which is derived from the measured cloud (ring
    centroid minus fitted axis, with the visible OBB centre offset as fallback).
    The downward component stays cos(25 deg) = 0.91, so the approach never comes
    from below the observed support, but the returned family is geometry-dependent
    rather than always vertical;
  * the TCP +Y closing axis is chosen by measured straddle support: over a 5 degree
    azimuth sweep in a height band around the grasp centre, the direction whose two
    opposite sides both carry observed ring material (balanced support first, total
    support second) is the direction the jaws close across.  It is orthogonalised
    against the approach and sign-aligned with the published OBB axis of smallest
    observed extent;
  * the gripper centre is finally slid along the closing direction on a bounded
    grid (at most 30 % of the fitted radius) and kept only when the declared
    comparative objective -- surface gap plus centering offset, each normalised by
    its declared 0.05 m scale -- strictly improves; ties keep the smaller slide, so
    the fitted medial axis is the default;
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

_RIM_FRACTION = 0.25
_TILT_DEGREES = 25.0
_BAND_FRACTION = 0.35
_AZIMUTH_STEP_DEGREES = 5.0
_STRADDLE_HALF_ANGLE_DEGREES = 35.0
_MIN_RADIUS_M = 0.004
_MAX_RADIUS_M = 0.40
_SLIDE_FRACTIONS = (-0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3)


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
# cross-section fit and straddle analysis
# --------------------------------------------------------------------------- #
def _fit_circle(ring_xy, fallback_xy, fallback_radius):
    """Algebraic least-squares circle fit; returns (centre_xy, radius)."""
    if ring_xy.shape[0] >= 3:
        x = ring_xy[:, 0]
        y = ring_xy[:, 1]
        design = np.column_stack([x, y, np.ones_like(x)])
        rhs = -(x * x + y * y)
        try:
            solution, _residuals, rank, _singular = np.linalg.lstsq(design, rhs, rcond=None)
        except np.linalg.LinAlgError:
            solution = None
            rank = 0
        if solution is not None and rank == 3:
            d_term, e_term, f_term = float(solution[0]), float(solution[1]), float(solution[2])
            centre = np.array([-0.5 * d_term, -0.5 * e_term])
            squared = float(centre[0] ** 2 + centre[1] ** 2 - f_term)
            if math.isfinite(squared) and squared > 0.0:
                radius = math.sqrt(squared)
                if math.isfinite(radius) and _MIN_RADIUS_M <= radius <= _MAX_RADIUS_M:
                    return centre, radius
    return np.asarray(fallback_xy, dtype=float).reshape(2), float(fallback_radius)


def _straddle_direction(band_xy, grasp_xy, radius):
    """Horizontal direction with balanced observed ring material on both sides."""
    best_key = None
    best_direction = None
    count = int(round(360.0 / _AZIMUTH_STEP_DEGREES))
    outer = 1.45 * float(radius) + 0.01
    half_angle = math.radians(_STRADDLE_HALF_ANGLE_DEGREES)
    for index in range(count):
        angle = math.radians(index * _AZIMUTH_STEP_DEGREES)
        direction = np.array([math.cos(angle), math.sin(angle)], dtype=float)
        delta = band_xy - grasp_xy.reshape(1, 2)
        radial = np.linalg.norm(delta, axis=1)
        along = delta @ direction
        perp = np.abs(delta @ np.array([-direction[1], direction[0]]))
        ring_material = (radial <= outer) & (perp <= math.tan(half_angle) * np.maximum(radial, 1.0e-6))
        plus = int(np.count_nonzero(ring_material & (along > 4.0e-3)))
        minus = int(np.count_nonzero(ring_material & (along < -4.0e-3)))
        key = (-min(plus, minus), -(plus + minus), index)
        if best_key is None or key < best_key:
            best_key = key
            best_direction = direction
    if best_direction is None:
        return np.array([1.0, 0.0], dtype=float)
    return best_direction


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
                "observed surface for %r is too sparse or too small to fit a cross-section "
                "and place a grasp (points=%d, largest observed spread=%.4f m)"
                % (label.strip(), count, float(np.max(span)))
            ),
        }

    centroid = points.mean(axis=0)
    centroid_xy = centroid[:2]
    z_top = float(points[:, 2].max())
    z_bottom = float(points[:, 2].min())
    height = max(z_top - z_bottom, 1.0e-9)

    raw_low = points[:, :2].min(axis=0)
    raw_high = points[:, :2].max(axis=0)
    inset = np.minimum(_FOOTPRINT_INSET_M, 0.15 * np.maximum(raw_high - raw_low, 0.0))
    low_in = raw_low + inset
    high_in = raw_high - inset
    z_ceiling = z_top - _Z_MARGIN_M

    # --- observed cross-section: outer ring fit ----------------------------- #
    radial = np.linalg.norm(points[:, :2] - centroid_xy.reshape(1, 2), axis=1)
    ring_threshold = float(np.median(radial))
    ring = points[radial >= ring_threshold]
    if ring.shape[0] < 8:
        ring = points[radial >= 0.5 * float(np.max(radial))]
    if ring.shape[0] < 3:
        ring = points
    fallback_radius = float(np.median(radial)) if count else 0.0
    axis_xy, fitted_radius = _fit_circle(ring[:, :2], centroid_xy, fallback_radius)
    if not (math.isfinite(float(axis_xy[0])) and math.isfinite(float(axis_xy[1]))):
        axis_xy = centroid_xy.copy()
        fitted_radius = fallback_radius
    grasp_radius = max(float(fitted_radius), _MIN_RADIUS_M)

    # --- rim grasp height --------------------------------------------------- #
    z_grasp = z_top - _RIM_FRACTION * height
    z_grasp = min(max(z_grasp, z_bottom), z_ceiling)

    # --- approach axis: bounded tilt toward the observed side -------------- #
    down = np.array([0.0, 0.0, -1.0])
    side = centroid_xy - axis_xy
    side_norm = float(np.linalg.norm(side))
    if side_norm < 3.0e-3:
        side = centroid_xy - center[:2]
        side_norm = float(np.linalg.norm(side))
    if side_norm < 3.0e-3:
        horizontal = points[:, :2] - centroid_xy
        cov = (horizontal.T @ horizontal) / float(count)
        values, vectors = np.linalg.eigh(cov + 1.0e-12 * np.eye(2))
        side = vectors[:, int(np.argmax(values))]
        side_norm = float(np.linalg.norm(side))
    if side_norm < 1.0e-9:
        side = np.array([1.0, 0.0])
        side_norm = 1.0
    side = side / side_norm
    side_3d = np.array([side[0], side[1], 0.0])
    tilt = math.radians(_TILT_DEGREES)
    approach = _unit(math.cos(tilt) * down + math.sin(tilt) * side_3d, "approach axis")

    # --- closing axis: measured straddle support --------------------------- #
    band = max(0.010, _BAND_FRACTION * height)
    band_points = points[np.abs(points[:, 2] - float(z_grasp)) <= band]
    if band_points.shape[0] < 6:
        band_points = points
    straddle = _straddle_direction(band_points[:, :2], axis_xy, grasp_radius)
    closing = np.array([straddle[0], straddle[1], 0.0], dtype=float)
    closing = _unit(closing - float(np.dot(closing, approach)) * approach, "closing axis")

    obb_extents = []
    for axis in range(3):
        projection = points @ obb_rotation[:, axis]
        obb_extents.append(float(projection.max() - projection.min()))
    narrow_obb = obb_rotation[:, int(np.argmin(obb_extents))]
    if float(np.dot(closing, narrow_obb)) < 0.0:
        closing = -closing

    # --- bounded slide along the closing direction ------------------------- #
    horizontal_closing = np.array([closing[0], closing[1], 0.0], dtype=float)
    h_norm = float(np.linalg.norm(horizontal_closing))
    if h_norm > 1.0e-9:
        horizontal_closing = horizontal_closing / h_norm

    base = np.array([axis_xy[0], axis_xy[1], float(z_grasp)], dtype=float)
    best_cost = None
    best_position = None
    slide_limit = 0.3 * grasp_radius
    ordered = sorted(_SLIDE_FRACTIONS, key=lambda value: abs(float(value)))
    for fraction in ordered:
        candidate = base + float(fraction) * slide_limit * horizontal_closing
        candidate[0] = min(max(candidate[0], low_in[0]), high_in[0])
        candidate[1] = min(max(candidate[1], low_in[1]), high_in[1])
        candidate[2] = min(max(candidate[2], z_bottom), z_ceiling)
        distance = np.linalg.norm(points - candidate.reshape(1, 3), axis=1)
        gap = float(np.min(distance))
        centering = float(np.linalg.norm(candidate[:2] - centroid_xy))
        cost = gap / _GAP_SCALE_M + centering / _CENTERING_SCALE_M
        if best_cost is None or cost < best_cost - 1.0e-12:
            best_cost = cost
            best_position = candidate
    if best_position is None:  # pragma: no cover - defensive
        best_position = base
    grasp = np.array(best_position, dtype=float)

    # --- TCP frame and pregrasp -------------------------------------------- #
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
