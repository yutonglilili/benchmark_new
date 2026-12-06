"""Reusable function: one recorded cup cloud -> one executed top-down grasp pose.

Method: radial-band consensus (parameter-space voting) axis search.
Instead of solving a least-squares problem, the axis is voted for: for every
trial centre on a coarse-to-fine grid around the cloud centroid, the radial
distances are histogrammed, and a centre scores by the number of points that
fall inside the densest annulus plus a reward for the angular spread those
inliers cover.  Ring-shaped structure (the cup wall) therefore wins against
interior patches, table spill or the handle, because those cannot produce many
points at one radius from many directions.  The winning annulus is then refined
by a least-squares circle through its inliers.  The grasp point sits on that
axis a fixed distance under the observed rim (taken from rim-consistent points),
and the approach direction is world -Z (straight down).
"""

import numpy as np

# Geometry constants (metres); the declared lateral tolerance is 15.625 mm.
GRIP_DROP_M = 0.024     # close 24 mm below the observed rim
GATE_MARGIN_M = 0.016   # hard safety margin under the highest cloud point
BOTTOM_FLOOR_M = 0.003
SEARCH_SPAN_M = 0.035   # half-width of the centre search around the centroid
SEARCH_STEP_M = 0.0025
RING_BAND_M = 0.003     # half-width of a candidate annulus
R_STEP_M = 0.001
SECTOR_COUNT = 24
SECTOR_REWARD = 4.0
MIN_FIT_R = 0.005
MAX_FIT_R = 0.12


def _points(inputs):
    """World cloud as float64 (N,3) with non-finite and exact duplicates removed."""
    p = np.asarray(inputs["cup_cloud_world"], dtype=np.float64).reshape(-1, 3)
    p = p[np.isfinite(p).all(axis=1)]
    if len(p) > 1:
        p = np.unique(p, axis=0)
    return p


def _algebraic_circle(xy):
    """Kasa algebraic circle fit; returns centre (2,) and radius."""
    x, y = xy[:, 0], xy[:, 1]
    a = np.column_stack((2.0 * x, 2.0 * y, np.ones(len(x))))
    b = x * x + y * y
    sol, *_ = np.linalg.lstsq(a, b, rcond=None)
    c = np.array([sol[0], sol[1]], dtype=float)
    r2 = sol[2] + c[0] * c[0] + c[1] * c[1]
    return c, float(np.sqrt(max(r2, 1e-12)))


def _radius_range(ext, xy):
    """Plausible wall radius interval from the OBB side lengths and the cloud size."""
    lo, hi = 0.018, 0.055
    if ext.size:
        lo = max(0.012, min(lo, 0.25 * float(ext.min())))
        hi = min(0.090, max(hi, 0.75 * float(ext.max())))
    span = 0.5 * float(np.hypot(np.ptp(xy[:, 0]), np.ptp(xy[:, 1])))
    hi = min(hi, max(lo + 2.0 * R_STEP_M, span))
    if hi <= lo:
        lo, hi = 0.018, 0.055
    return lo, hi


def _vote_axis(xy, r_lo, r_hi):
    """Coarse grid search for the centre whose densest annulus holds the most widely spread points."""
    ref = xy.mean(axis=0)
    radii = np.arange(r_lo, r_hi + 1e-12, R_STEP_M)
    if radii.size < 3:
        radii = np.arange(0.018, 0.055 + 1e-12, R_STEP_M)
    offsets = np.arange(-SEARCH_SPAN_M, SEARCH_SPAN_M + 1e-12, SEARCH_STEP_M)
    width = int(round(2.0 * RING_BAND_M / R_STEP_M)) + 1
    sector = 2.0 * np.pi / SECTOR_COUNT
    best_c, best_r, best_score = ref.copy(), None, -1.0
    for dx in offsets:
        for dy in offsets:
            c = ref + np.array([dx, dy])
            d = np.hypot(xy[:, 0] - c[0], xy[:, 1] - c[1])
            hist, _ = np.histogram(d, bins=np.append(radii - 0.5 * R_STEP_M,
                                                    radii[-1] + 0.5 * R_STEP_M))
            smooth = np.convolve(hist, np.ones(width), mode="same")
            k = int(np.argmax(smooth))
            r = float(radii[k])
            inside = np.abs(d - r) <= RING_BAND_M
            n_in = int(inside.sum())
            sectors = 0
            if n_in:
                ang = np.arctan2(xy[inside, 1] - c[1], xy[inside, 0] - c[0])
                sectors = int(np.unique(np.floor((ang + np.pi) / sector).astype(int)).size)
            score = n_in + SECTOR_REWARD * sectors
            if score > best_score:
                best_c, best_r, best_score = c, r, score
    return best_c, best_r


def _refine(xy, c, r):
    """Least-squares circle through the winning annulus (falls back to the voted centre)."""
    d = np.hypot(xy[:, 0] - c[0], xy[:, 1] - c[1])
    keep = np.abs(d - r) <= 1.5 * RING_BAND_M
    if int(keep.sum()) >= 8 and float(np.ptp(xy[keep, 0])) + float(np.ptp(xy[keep, 1])) > 1e-6:
        c2, r2 = _algebraic_circle(xy[keep])
        if np.all(np.isfinite(c2)) and MIN_FIT_R <= r2 <= MAX_FIT_R:
            return c2
    return c


def _grip_z(z, z_rim):
    """Rim-referenced grip height: rim - drop, gated to stay under the cloud top."""
    top = float(np.max(z))
    bottom = float(np.min(z))
    z_grip = float(z_rim) - GRIP_DROP_M
    z_grip = max(z_grip, bottom + BOTTOM_FLOOR_M)
    # final assertion of the answering margin: >= 16 mm under the observed top
    z_grip = min(z_grip, top - GATE_MARGIN_M)
    return z_grip


def run(inputs):
    """Return the world-frame top-down grasp point and approach direction."""
    p = _points(inputs if isinstance(inputs, dict) else {})
    if len(p) == 0:  # not representable per contract; still answer, never reject
        c = np.zeros(2)
        z_grip = 0.0
    else:
        ext = np.asarray(inputs.get("cup_obb_extent_m", np.zeros(3)), dtype=np.float64).reshape(-1)
        ext = ext[np.isfinite(ext) & (ext > 0.0)]
        xy = p[:, :2]
        z = p[:, 2]
        spread = float(np.ptp(xy[:, 0])) + float(np.ptp(xy[:, 1]))
        c = xy.mean(axis=0)
        r_wall = None
        if len(xy) >= 3 and spread > 1e-6:
            r_lo, r_hi = _radius_range(ext, xy)
            c_vote, r_wall = _vote_axis(xy, r_lo, r_hi)
            c = _refine(xy, c_vote, r_wall)
        # rim proxy: highest point that also sits on the fitted wall ring
        z_rim = float(np.percentile(z, 99.0))
        if r_wall is not None:
            d = np.hypot(xy[:, 0] - c[0], xy[:, 1] - c[1])
            band = np.abs(d - r_wall) <= max(0.008, 0.25 * r_wall)
            if int(band.sum()) >= 3:
                z_rim = float(z[band].max())
        z_rim = min(z_rim, float(np.max(z)))
        z_grip = _grip_z(z, z_rim)
    return {
        "grasp_position_world": np.array([c[0], c[1], z_grip], dtype=np.float32),
        "approach_axis_world": np.array([0.0, 0.0, -1.0], dtype=np.float32),
    }
