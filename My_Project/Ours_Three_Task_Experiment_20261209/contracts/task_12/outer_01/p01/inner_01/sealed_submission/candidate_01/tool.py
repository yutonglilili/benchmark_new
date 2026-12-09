"""candidate_01 - principal-axis pinch frame from one segmented world point patch.

Estimator for the frozen perception problem p01 (``pinch_frame``).  It consumes
exactly the fourth return value of ``lift2.get_object_pose`` (world points in
metres) plus the SAM3 prompt label and the recorded camera frame index, and
answers with either a validated parallel-jaw pinch frame or an explicit
rejection.

Method (single pass, contract geometry):
  1. hard input validation - a patch with fewer than 12 samples, a non-finite
     value or zero spatial spread is *missing evidence*, not a rejection, so it
     raises ValueError;
  2. centred covariance of the patch, symmetric eigen-decomposition, principal
     directions ordered by decreasing variance;
  3. the bar axis is the largest principal direction, the cross-section span is
     the 2nd-98th percentile span along the smallest principal direction and the
     secondary span is the span along the middle direction (all three from the
     same public cloud, no private truth and no OBB centre);
  4. the declared feasibility rule decides accept vs reject: at least 12
     samples, axial span >= 0.03 m, cross-section inside [0.004, 0.035] m and
     secondary span <= 0.05 m;
  5. the seat point is the patch centroid projected onto its own bar axis and
     clipped into the 2nd-98th percentile axial window, so the pinch centre sits
     on the visible bar rather than on an extrapolated line;
  6. the approach direction is the patch surface normal (smallest principal
     direction) made exactly transversal to the bar axis; its sign follows the
     third moment of the surface-normal projection, i.e. it points away from the
     observed surface bulge, so the TCP approaches the bar from outside;
  7. frame_quality is a bounded geometric mean of four normalised margins (bar
     length, cross-section conditioning, secondary-width tightness, sample
     count) and never feeds the accept/reject decision.

Units/frame: metres, world frame as returned by get_object_pose.  Axis signs are
free by contract; a deterministic sign convention is used so repeated calls on
the same patch are stable.
"""

import math

import numpy as np

MIN_POINTS = 12
MIN_AXIAL_M = 0.03
MIN_CROSS_M = 0.004
MAX_CROSS_M = 0.035
MAX_SECONDARY_M = 0.05
SPAN_PCT = (2.0, 98.0)
IDEAL_CROSS_M = 0.016
CROSS_HALF_BAND_M = 0.020
SATURATED_AXIAL_M = 0.12
SATURATED_POINTS = 100.0


def _clip01(value):
    if not math.isfinite(value):
        return 0.0
    return float(min(1.0, max(0.0, value)))


def _unit(vec, name):
    v = np.asarray(vec, dtype=float).reshape(3)
    norm = float(np.linalg.norm(v))
    if not math.isfinite(norm) or norm < 1e-12:
        raise ValueError("degenerate patch: zero-length %s" % name)
    return v / norm


def _perp_any(axis):
    """A deterministic unit vector transversal to ``axis``."""
    for ref in ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)):
        r = np.asarray(ref, dtype=float)
        v = r - float(r @ axis) * axis
        nv = float(np.linalg.norm(v))
        if nv > 1e-6:
            return v / nv
    raise ValueError("degenerate patch: cannot build a transverse approach")


def _read_points(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("input_contract_error: inputs must be an object with "
                         "points_world/target_entity/input_frame")
    if "points_world" not in inputs:
        raise ValueError("input_contract_error: points_world is required")
    try:
        pts = np.asarray(inputs["points_world"], dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("input_contract_error: points_world is not a numeric "
                         "(N,3) array: %s" % exc)
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise ValueError("input_contract_error: points_world must be (N,3), got "
                         "%s" % (tuple(pts.shape),))
    if not bool(np.all(np.isfinite(pts))):
        raise ValueError("input_contract_error: points_world contains "
                         "non-finite coordinates")
    if pts.shape[0] < MIN_POINTS:
        raise ValueError("required evidence unavailable: %d world samples < %d"
                         % (pts.shape[0], MIN_POINTS))
    extent = pts.max(axis=0) - pts.min(axis=0)
    if float(np.max(extent)) < 1e-9:
        raise ValueError("required evidence unavailable: points_world has zero "
                         "spatial spread")
    return pts


def _span(pts, direction):
    proj = pts @ direction
    lo, hi = np.percentile(proj, list(SPAN_PCT))
    return float(hi - lo), float(lo), float(hi)


def _label(inputs):
    raw = inputs.get("target_entity", "")
    if isinstance(raw, str):
        text = raw.strip()
        if text:
            return text
    return "unknown entity"


def run(inputs):
    pts = _read_points(inputs)
    label = _label(inputs)
    n_pts = int(pts.shape[0])

    centroid = pts.mean(axis=0)
    centred = pts - centroid
    cov = (centred.T @ centred) / float(n_pts - 1)
    if not bool(np.all(np.isfinite(cov))):
        raise ValueError("required evidence unavailable: non-finite covariance")

    eigvals, eigvecs = np.linalg.eigh(cov)
    order = np.argsort(eigvals)[::-1]
    bar_axis = _unit(eigvecs[:, order[0]], "bar axis")
    second_axis = _unit(eigvecs[:, order[1]], "secondary axis")
    normal_axis = _unit(eigvecs[:, order[2]], "cross-section axis")

    axial_span, axial_lo, axial_hi = _span(pts, bar_axis)
    secondary_span, _, _ = _span(pts, second_axis)
    cross_span, _, _ = _span(pts, normal_axis)

    failures = []
    if axial_span < MIN_AXIAL_M:
        failures.append("axial span %.4f m below %.3f m" % (axial_span, MIN_AXIAL_M))
    if cross_span < MIN_CROSS_M:
        failures.append("cross-section %.4f m below %.3f m"
                        % (cross_span, MIN_CROSS_M))
    elif cross_span > MAX_CROSS_M:
        failures.append("cross-section %.4f m above %.3f m"
                        % (cross_span, MAX_CROSS_M))
    if secondary_span > MAX_SECONDARY_M:
        failures.append("secondary span %.4f m above %.3f m"
                        % (secondary_span, MAX_SECONDARY_M))

    if failures:
        return {
            "accepted": False,
            "reason": "rejected '%s' patch (N=%d): %s"
                      % (label, n_pts, "; ".join(failures)),
        }

    # Seat: centroid projected on the bar axis and clipped into the visible
    # axial window, so the pinch centre stays on the observed bar.
    centroid_proj = float(centroid @ bar_axis)
    seat_proj = min(max(centroid_proj, axial_lo), axial_hi)
    seat = centroid + bar_axis * (seat_proj - centroid_proj)

    # Approach: surface normal made exactly transversal to the bar axis, sign
    # chosen against the observed surface bulge.
    normal_proj = centred @ normal_axis
    skew = float(np.mean(normal_proj ** 3))
    approach = -normal_axis if skew > 0.0 else normal_axis
    approach = approach - float(approach @ bar_axis) * bar_axis
    if float(np.linalg.norm(approach)) < 1e-6:
        approach = _perp_any(bar_axis)
    else:
        approach = _unit(approach, "approach axis")

    s_len = _clip01((axial_span - MIN_AXIAL_M) / (SATURATED_AXIAL_M - MIN_AXIAL_M))
    s_cross = _clip01(1.0 - abs(cross_span - IDEAL_CROSS_M) / CROSS_HALF_BAND_M)
    s_sec = _clip01(1.0 - secondary_span / MAX_SECONDARY_M)
    s_pts = _clip01((n_pts - MIN_POINTS) / (SATURATED_POINTS - MIN_POINTS))
    quality = _clip01((s_len ** 0.35) * (s_cross ** 0.25)
                      * (s_sec ** 0.20) * (s_pts ** 0.20))

    return {
        "accepted": True,
        "bar_axis_world": [float(bar_axis[0]), float(bar_axis[1]), float(bar_axis[2])],
        "pinch_width_m": float(cross_span),
        "seat_point_world": [float(seat[0]), float(seat[1]), float(seat[2])],
        "approach_dir_world": [float(approach[0]), float(approach[1]), float(approach[2])],
        "frame_quality": float(quality),
        "reason": ("accepted '%s' bar (N=%d): axial span %.3f m, cross-section "
                   "%.3f m in [%.3f, %.3f], secondary %.3f m <= %.3f; seat at the "
                   "visible bar centre, closing axis across the bar axis"
                   % (label, n_pts, axial_span, cross_span, MIN_CROSS_M,
                      MAX_CROSS_M, secondary_span, MAX_SECONDARY_M)),
    }
