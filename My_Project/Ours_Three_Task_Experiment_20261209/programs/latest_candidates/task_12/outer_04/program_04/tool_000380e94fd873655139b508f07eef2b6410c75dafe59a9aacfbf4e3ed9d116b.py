"""candidate_02 - SVD / consensus pinch frame with a horizontal approach.

Second independent implementation of the frozen p01 ``pinch_frame`` estimator.
Same public inputs (the fourth ``lift2.get_object_pose`` return value: world
points in metres, the SAM3 prompt label, the recorded camera frame index) and
the same declared feasibility rule, but a different pipeline and different
consumer-facing choices:

Method:
  1. defensive validation that separates *malformed* input (ValueError) from a
     *rejected* patch: fewer than 12 samples, non-finite coordinates or zero
     spread raise, because that is missing evidence and no branch may invent
     geometry for it;
  2. the principal directions come from a thin SVD of the centred point matrix
     instead of an eigen-decomposition of the covariance (algebraically the same
     subspace, computed without forming the covariance matrix), ordered by
     decreasing singular value;
  3. 2nd-98th percentile projection spans along the three principal directions:
     largest = axial span, middle = secondary span, smallest = cross-section
     thickness (the aperture the jaws must span);
  4. accept/reject follows the declared rule exactly: >=12 samples,
     axial >= 0.03 m, cross-section in [0.004, 0.035] m, secondary <= 0.05 m;
  5. a robust consensus pass is used only for diagnostics: the fraction of the
     patch inside a tube of radius 0.75 * cross-section around the fitted bar
     line measures how bar-like the cloud is and enters frame_quality, it never
     overrides the declared decision;
  6. seat point = axis line at the MEDIAN axial projection clipped into the
     visible 2nd-98th percentile window (median instead of mean, so one dense
     cluster of depth samples cannot drag the pinch off the segment centre);
  7. approach direction = the most horizontal unit direction transversal to the
     bar axis (the wrist rotates in yaw rather than pitching into the door
     face).  It is orthogonalised against the bar axis, so the finger-closing
     axis - built by the consumer as the cross product with the bar axis - is
     across the bar by construction;
  8. frame_quality is an additive weighted sum of margin scores in [0, 1].

Units/frame: metres in the tool's world frame; quaternion-free outputs.  Axis
sign is free by contract, a deterministic convention is applied.
"""

import math

import numpy as np

MIN_POINTS = 12
MIN_AXIAL_M = 0.03
MIN_CROSS_M = 0.004
MAX_CROSS_M = 0.035
MAX_SECONDARY_M = 0.05
SPAN_PCT = (2.0, 98.0)
CROSS_CENTRE_M = 0.5 * (MIN_CROSS_M + MAX_CROSS_M)
CROSS_HALF_SPAN_M = 0.5 * (MAX_CROSS_M - MIN_CROSS_M)
TUBE_RADIUS_FRACTION = 0.75
SATURATED_AXIAL_M = 0.13
SATURATED_POINTS = 90.0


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
    _, sing, vt = np.linalg.svd(centred, full_matrices=False)
    if not bool(np.all(np.isfinite(sing))):
        raise ValueError("required evidence unavailable: non-finite scatter")
    if vt.shape[0] < 3:
        raise ValueError("required evidence unavailable: patch rank below 3 "
                         "directions")

    # Row order of vt already follows decreasing singular value; re-sort for
    # clarity and to stay correct for numerically tied spectra.
    order = np.argsort(sing ** 2)[::-1]
    bar_axis = _unit(vt[order[0]], "bar axis")
    second_axis = _unit(vt[order[1]], "secondary axis")
    normal_axis = _unit(vt[order[2]], "cross-section axis")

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

    # Diagnostic consensus: radial distance to the fitted bar line.
    along = centred @ bar_axis
    radial = centred - np.outer(along, bar_axis)
    radius = np.linalg.norm(radial, axis=1)
    tube = max(TUBE_RADIUS_FRACTION * cross_span, 1e-3)
    inlier_fraction = float(np.mean(radius <= tube)) if n_pts else 0.0

    if failures:
        return {
            "accepted": False,
            "reason": "rejected '%s' patch (N=%d, bar consensus %.2f): %s"
                      % (label, n_pts, inlier_fraction, "; ".join(failures)),
        }

    proj_abs = pts @ bar_axis
    seat_proj = min(max(float(np.median(proj_abs)), axial_lo), axial_hi)
    seat = bar_axis * seat_proj + (centroid - bar_axis * float(centroid @ bar_axis))

    up = np.asarray([0.0, 0.0, 1.0])
    horizontal = up - float(up @ bar_axis) * bar_axis
    if float(np.linalg.norm(horizontal)) < 0.25:
        # A near-vertical bar: the surface normal is the usable transverse side.
        horizontal = normal_axis - float(normal_axis @ bar_axis) * bar_axis
    if float(np.linalg.norm(horizontal)) < 1e-6:
        horizontal = _transversal(bar_axis)
    approach = _unit(horizontal, "approach axis")
    dominant = int(np.argmax(np.abs(approach)))
    if approach[dominant] < 0.0:
        approach = -approach

    m_len = _clip01((axial_span - MIN_AXIAL_M) / (SATURATED_AXIAL_M - MIN_AXIAL_M))
    m_cross = _clip01(1.0 - abs(cross_span - CROSS_CENTRE_M) / CROSS_HALF_SPAN_M)
    m_sec = _clip01((MAX_SECONDARY_M - secondary_span) / (0.5 * MAX_SECONDARY_M))
    m_pts = _clip01((n_pts - MIN_POINTS) / (SATURATED_POINTS - MIN_POINTS))
    m_cons = _clip01(inlier_fraction)
    quality = _clip01(0.30 * m_len + 0.28 * m_cross + 0.18 * m_sec
                      + 0.10 * m_pts + 0.14 * m_cons)

    return {
        "accepted": True,
        "bar_axis_world": [float(bar_axis[0]), float(bar_axis[1]), float(bar_axis[2])],
        "pinch_width_m": float(cross_span),
        "seat_point_world": [float(seat[0]), float(seat[1]), float(seat[2])],
        "approach_dir_world": [float(approach[0]), float(approach[1]), float(approach[2])],
        "frame_quality": float(quality),
        "reason": ("accepted '%s' bar (N=%d, consensus %.2f): axial span %.3f m, "
                   "cross-section %.3f m, secondary %.3f m; horizontal transversal "
                   "approach, jaws close across the bar"
                   % (label, n_pts, inlier_fraction, axial_span, cross_span,
                      secondary_span)),
    }
