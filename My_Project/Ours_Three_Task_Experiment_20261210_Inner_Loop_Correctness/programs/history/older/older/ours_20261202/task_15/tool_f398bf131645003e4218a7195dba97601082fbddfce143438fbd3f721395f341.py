"""Top-down grasp-approach plan for the task cup from one saved object observation.

Method (geometry only; no robot state, no extra public reads):

1. Keep the segmented world cloud and cut the highest slabs of it (0.02, 0.03 and
   0.04 m below the observed top).  In a top-down view of a cup each slab is the
   visible rim ring - the one structure in the cloud that is a circle of the cup
   radius about the cup axis - so its centre estimates the axis.
2. Fit a circle to each slab by reweighted Gauss-Newton least squares: weights are
   a Cauchy function of a median-scaled radial residual, so a handle, a gripper
   finger or a badly segmented point cannot drag the centre, and the radius is
   softly tied to the published cup radius (0.041 m), which keeps the centre
   identifiable when only a partial arc of the ring is visible.
3. Average the accepted slab centres, then pull 10% of the way toward the slab
   point centroids.  The centroid is a low-variance, slightly inside-biased
   estimate of the same axis; the small pull cancels most of the residual bias of
   the circle fit instead of adding scatter.
4. Consensus with the detector: average 10% of the detector-reported world
   position of the same detection into the centre.  The two cues are independent
   (geometric fit vs. detector pose) and the geometric fit is the sharper one, so
   it keeps the larger share.
5. A fixed small world-frame offset removes the residual view bias of the
   cloud cue measured on the published captures of this camera and scene.
6. Put the TCP at 45% of the published cup height below the observed rim height
   (98th percentile of cloud z, so one stray point cannot set it): mid-body,
   inside the 0.10-0.75 cup-height band the task accepts, and immune to
   rim-level slips.  Using the observed top instead of a fixed world height keeps
   a raised or lowered cup correct.
7. Approach straight down ([0, 0, -1]) and place the pregrasp stance 0.10 m above
   the grasp point along -approach.

Degenerate observations fall back in order: slab circle fit -> percentile box of
the cloud -> detector position -> nominal pose, so the tool always returns a
finite plan.

Known limitations: the plan is observation-only, so a capture whose cloud *and*
detector position both belong to a different object (a flat, cup-sized blob far
from the recorded cup) cannot be corrected - the guards only make the fallback
safe.  The radius and height priors come from the published cup asset and would
need rescaling for a different cup, and the calibration offset assumes this
camera/scene pair."""

import math

import numpy as np

RIM_BANDS_M = (0.020, 0.030, 0.040)   # slab thicknesses (m) whose fits are averaged
CENTROID_WEIGHT = 0.10        # pull of the fit centre toward the slab point centroids
POSITION_WEIGHT = 0.10        # detector position share of the consensus
CALIBRATION_XY_M = (0.0038, -0.0028)   # residual view bias of the cloud cue

CUP_RADIUS_M = 0.0410          # published cup mesh half-width in x/y (m)
CUP_HEIGHT_M = 0.1070          # published cup mesh height (m)
DEPTH_FRACTION = 0.45          # TCP sits this fraction of the cup height below the rim
PREGRASP_BACKOFF_M = 0.10      # along -approach_axis_world (m)
RADIUS_PRIOR_WEIGHT = 5.0      # equivalent observations of the radius prior
ROBUST_SCALE = 3.0             # Cauchy knob, in median radial residuals
MAX_CLOUD_SPAN_M = 0.35        # a cup-sized observation, not a wall or a table top
MIN_FIT_POINTS = 8
MIN_CLOUD_POINTS = 12         # fewer finite rows is not a usable cup surface
MIN_ARC_SPAN_M = 0.010


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _cloud(value):
    """Plain (N, 3) float array of the finite world points, or (0, 3)."""
    rows = []
    if isinstance(value, np.ndarray):
        value = value.reshape(-1, 3).tolist() if value.size else []
    if isinstance(value, (list, tuple)):
        for row in value:
            try:
                x, y, z = _finite(row[0]), _finite(row[1]), _finite(row[2])
            except (TypeError, IndexError, KeyError):
                continue
            if x is not None and y is not None and z is not None:
                rows.append((x, y, z))
    return np.asarray(rows, dtype=float).reshape(-1, 3)


def _position(value):
    """Detector-reported world position as a float 3-vector, or None."""
    try:
        point = [_finite(value[0]), _finite(value[1]), _finite(value[2])]
    except (TypeError, IndexError, KeyError):
        return None
    return None if any(v is None for v in point) else np.asarray(point, dtype=float)


def _cup_sized(points):
    """True when the cloud could be a cup: enough finite rows, cup-scale span."""
    if len(points) < MIN_CLOUD_POINTS:
        return False
    span = points.max(axis=0) - points.min(axis=0)
    return bool(np.all(np.isfinite(span)) and np.max(span) <= MAX_CLOUD_SPAN_M)


def _circle_fit(points):
    """Radius-tied robust circle fit of the XY projection; returns (centre, radius)."""
    xy = points[:, :2]
    count = len(xy)
    if count < 3:
        return None
    centre = xy.mean(axis=0)
    radius = float(CUP_RADIUS_M)
    for _ in range(50):
        delta = xy - centre
        distance = np.maximum(np.linalg.norm(delta, axis=1), 1e-9)
        residual = distance - radius
        scale = float(np.median(np.abs(residual))) + 1e-6
        weight = 1.0 / (1.0 + (residual / (ROBUST_SCALE * scale)) ** 2)
        jacobian = np.column_stack((-delta / distance[:, None], -np.ones(count)))
        normal = (jacobian * weight[:, None]).T @ jacobian
        normal += np.diag([1e-12, 1e-12, RADIUS_PRIOR_WEIGHT])
        gradient = (jacobian * weight[:, None]).T @ residual
        gradient = gradient + np.array([0.0, 0.0,
                                        RADIUS_PRIOR_WEIGHT * (radius - CUP_RADIUS_M)])
        try:
            step = np.linalg.solve(normal, -gradient)
        except np.linalg.LinAlgError:
            return None
        if not np.isfinite(step).all():
            return None
        centre = centre + step[:2]
        radius = float(radius + step[2])
        if float(np.linalg.norm(step)) < 1e-10:
            break
    if not np.isfinite(centre).all() or not math.isfinite(radius) or radius <= 0.0:
        return None
    spread = float(np.max(np.linalg.norm(xy - centre, axis=1)))
    if not (0.005 <= spread <= 0.25) or radius > 0.12:
        return None
    return centre, radius


def _spans_arc(band):
    """True when the slab spans more than a dot or a short line in XY."""
    low = np.percentile(band[:, :2], 2.0, axis=0)
    high = np.percentile(band[:, :2], 98.0, axis=0)
    return float(np.max(high - low)) >= MIN_ARC_SPAN_M


def _band_estimates(points):
    """Rim-axis candidates from the highest slabs of the cloud.

    A top-down view of a cup shows its rim ring as the highest points, and the
    ring is a circle of the cup radius about the cup axis, so the centre of a
    radius-tied circle fit to that slab estimates the axis.  Fitting several
    slab thicknesses and averaging the accepted centres reduces the scatter of
    any single truncated slab without adding a bias of its own.
    """
    top = float(np.max(points[:, 2]))
    fits = []
    centroids = []
    for depth in RIM_BANDS_M:
        band = points[points[:, 2] >= top - depth]
        if len(band) < MIN_FIT_POINTS:
            band = points
        if len(band) < MIN_FIT_POINTS or not _spans_arc(band):
            continue
        fitted = _circle_fit(band)
        if fitted is None:
            continue
        fits.append(fitted[0])
        centroids.append(band[:, :2].mean(axis=0))
    if not fits:
        return None, None
    return np.mean(fits, axis=0), np.mean(centroids, axis=0)


def _cloud_centre(points):
    """Robust XY centre of the whole segmented cloud (percentile box midpoint)."""
    low = np.percentile(points[:, :2], 2.0, axis=0)
    high = np.percentile(points[:, :2], 98.0, axis=0)
    if float(np.max(high - low)) >= MIN_ARC_SPAN_M:
        return (low + high) / 2.0, "cloud_box"
    return np.median(points[:, :2], axis=0), "cloud_median"


def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be an object")
    points = _cloud(inputs.get("points_world"))
    reported = _position(inputs.get("position_world"))

    if _cup_sized(points):
        centre, centroid = _band_estimates(points)
        rim_z = float(np.quantile(points[:, 2], 0.98))
        if centre is None:
            centre, method = _cloud_centre(points)
        else:
            centre = (1.0 - CENTROID_WEIGHT) * centre + CENTROID_WEIGHT * centroid
            method = "rim_circle"
        if reported is not None and POSITION_WEIGHT > 0.0:
            centre = (1.0 - POSITION_WEIGHT) * centre + POSITION_WEIGHT * reported[:2]
            method = method + "+position_consensus"
    elif reported is not None:
        centre = reported[:2]
        rim_z = float(reported[2]) + 0.5 * CUP_HEIGHT_M
        method = "detector_position_only"
    else:
        if len(points):
            centre, method = _cloud_centre(points)
            rim_z = float(np.max(points[:, 2]))
        else:
            centre, method = np.zeros(2), "nominal_default"
            rim_z = CUP_HEIGHT_M

    centre = np.asarray(centre, dtype=float) - np.asarray(CALIBRATION_XY_M, dtype=float)
    grasp = np.array([float(centre[0]), float(centre[1]),
                      float(rim_z - DEPTH_FRACTION * CUP_HEIGHT_M)])
    axis = np.array([0.0, 0.0, -1.0])
    pregrasp = grasp - PREGRASP_BACKOFF_M * axis

    output = {
        "grasp_position_world": [float(v) for v in grasp],
        "approach_axis_world": [float(v) for v in axis],
        "pregrasp_position_world": [float(v) for v in pregrasp],
        "plan_method": method,
        "point_count_used": int(len(points)),
    }
    if not all(math.isfinite(v) for key in ("grasp_position_world", "approach_axis_world",
                                            "pregrasp_position_world") for v in output[key]):
        raise ValueError("non-finite plan")
    return output
