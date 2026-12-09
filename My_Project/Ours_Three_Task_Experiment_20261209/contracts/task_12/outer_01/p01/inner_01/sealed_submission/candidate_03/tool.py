"""candidate_03 - conditioned-eigen pinch frame with a consensus-window seat.

Third independent implementation of the frozen p01 ``pinch_frame`` estimator.
Inputs are the same public values (world point patch = the fourth return of
``lift2.get_object_pose``, the SAM3 prompt label, the recorded camera frame
index); the declared feasibility rule and the declared geometry definitions are
honoured, but the pipeline, the seat/window policy, the approach construction
and the quality model differ from candidate_01 and candidate_02.

Method:
  1. validation first: malformed input (non-numeric, wrong rank, non-finite
     coordinates) and missing evidence (fewer than 12 samples, zero spread)
     raise ValueError - they are never converted into a rejection answer;
  2. the patch is re-expressed around its centroid and divided by its RMS radius
     before the scaled second-moment matrix is formed.  With world coordinates
     near 4-5 m the raw covariance is ~1e-4 m^2; the normalisation keeps the
     eigen-problem well conditioned without changing its eigenvectors;
  3. the bar axis is the largest eigenvector; the 2nd-98th percentile projection
     spans along the three eigenvectors give axial (largest), secondary (middle)
     and cross-section (smallest) width - the cross-section is the aperture the
     parallel jaws must span;
  4. accept/reject is the declared rule and nothing else: >= 12 samples,
     axial >= 0.03 m, cross-section in [0.004, 0.035] m, secondary <= 0.05 m;
  5. a consensus pass on the two transversal directions reports how much of the
     cloud lies inside a narrow ribbon around the bar axis and how symmetric the
     cross-section is; both feed frame_quality only;
  6. seat point = midpoint of the visible 2nd-98th percentile axial window,
     placed on the fitted bar line.  The window midpoint is the most stable
     seat when the patch is axially skewed (a partly occluded handle): it is
     always inside the segment the consumer checks against;
  7. approach direction = a blend of the outward surface normal (sign from the
     median radial offset of the visible shell) with the most horizontal
     transversal, then made exactly orthogonal to the bar axis and normalised.
     Being transversal, the jaw closing axis (approach x bar axis) lies across
     the bar, while the level component keeps the wrist from pitching into the
     door face;
  8. frame_quality = min-of-margins (worst-case conditioned) blended with the
     mean margin, so a single violated conditioning aspect cannot be hidden by
     the others.

Units/frame: metres, tool world frame.  Axis sign is free by contract; a
deterministic convention keeps repeated calls on the same patch identical.
"""

import math

import numpy as np

MIN_POINTS = 12
MIN_AXIAL_M = 0.03
MIN_CROSS_M = 0.004
MAX_CROSS_M = 0.035
MAX_SECONDARY_M = 0.05
SPAN_PCT = (2.0, 98.0)
RIBBON_FRACTION = 0.60
SATURATED_AXIAL_M = 0.11
SATURATED_POINTS = 120.0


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


def _transversal(axis):
    """A deterministic unit vector perpendicular to ``axis``."""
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
    if float(np.max(pts.max(axis=0) - pts.min(axis=0))) < 1e-9:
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
    radius = float(np.sqrt(np.mean(np.sum(centred ** 2, axis=1))))
    if not math.isfinite(radius) or radius < 1e-9:
        raise ValueError("required evidence unavailable: points_world has zero "
                         "spatial spread")
    scaled = centred / radius
    moment = (scaled.T @ scaled) / float(n_pts - 1)
    if not bool(np.all(np.isfinite(moment))):
        raise ValueError("required evidence unavailable: non-finite "
                         "second-moment matrix")

    eigvals, eigvecs = np.linalg.eigh(moment)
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

    # Diagnostic consensus around the fitted bar line (quality only).
    along = centred @ bar_axis
    across = centred - np.outer(along, bar_axis)
    radial = np.linalg.norm(across, axis=1)
    ribbon = max(RIBBON_FRACTION * cross_span, 0.5e-3)
    inlier_fraction = float(np.mean(radial <= ribbon))
    if cross_span > 1e-6:
        symmetry = float(1.0 - abs(float(np.median(across @ normal_axis))) / cross_span)
    else:
        symmetry = 0.0

    if failures:
        return {
            "accepted": False,
            "reason": "rejected '%s' patch (N=%d, ribbon consensus %.2f): %s"
                      % (label, n_pts, inlier_fraction, "; ".join(failures)),
        }

    seat_proj = 0.5 * (axial_lo + axial_hi)
    seat = centroid + bar_axis * (seat_proj - float(centroid @ bar_axis))

    # Outward normal sign from the median radial offset of the visible shell.
    outward = normal_axis
    if float(np.median(across @ normal_axis)) > 0.0:
        outward = -normal_axis
    up = np.asarray([0.0, 0.0, 1.0])
    level = up - float(up @ bar_axis) * bar_axis
    if float(np.linalg.norm(level)) < 0.25:
        level = second_axis - float(second_axis @ bar_axis) * bar_axis
    if float(np.linalg.norm(level)) < 1e-6:
        level = _transversal(bar_axis)
    level = _unit(level, "level transversal")
    # Blend the surface normal with the level transversal: the TCP still closes
    # across the bar but keeps a mostly horizontal approach so the wrist does
    # not have to pitch into the door face.
    approach = 0.65 * outward + 0.35 * level
    approach = approach - float(approach @ bar_axis) * bar_axis
    if float(np.linalg.norm(approach)) < 1e-6:
        approach = _transversal(bar_axis)
    else:
        approach = _unit(approach, "approach axis")
    normal_ok = abs(float(approach @ outward))

    g_len = _clip01((axial_span - MIN_AXIAL_M) / (SATURATED_AXIAL_M - MIN_AXIAL_M))
    g_cross = _clip01(1.0 - max(0.0, cross_span - MAX_CROSS_M) / MAX_CROSS_M
                      - max(0.0, MIN_CROSS_M - cross_span) / MIN_CROSS_M)
    g_sec = _clip01((MAX_SECONDARY_M - secondary_span) / MAX_SECONDARY_M)
    g_pts = _clip01((n_pts - MIN_POINTS) / (SATURATED_POINTS - MIN_POINTS))
    worst = min(g_len, g_cross, g_sec)
    mean_margin = 0.30 * g_len + 0.30 * g_cross + 0.20 * g_sec + 0.20 * g_pts
    quality = _clip01((worst ** 0.6) * (mean_margin ** 0.4)
                      * (0.55 + 0.45 * _clip01(inlier_fraction))
                      * (0.60 + 0.40 * _clip01(symmetry))
                      * (0.85 + 0.15 * normal_ok))

    return {
        "accepted": True,
        "bar_axis_world": [float(bar_axis[0]), float(bar_axis[1]), float(bar_axis[2])],
        "pinch_width_m": float(cross_span),
        "seat_point_world": [float(seat[0]), float(seat[1]), float(seat[2])],
        "approach_dir_world": [float(approach[0]), float(approach[1]), float(approach[2])],
        "frame_quality": float(quality),
        "reason": ("accepted '%s' bar (N=%d, ribbon consensus %.2f, "
                   "symmetry %.2f): axial span %.3f m, cross-section %.3f m, "
                   "secondary %.3f m; seat at the visible axial-window midpoint"
                   % (label, n_pts, inlier_fraction, _clip01(symmetry),
                      axial_span, cross_span, secondary_span)),
    }
