"""Reusable function: one recorded cup cloud -> one executed top-down grasp pose.

Method: outer-envelope (support-function) axis fit.
A cup standing on a support presents its outer silhouette as the extreme points
of the cloud in every horizontal direction, while the interior wall, the rim
annulus, the bottom and any table spill sit inside that silhouette.  For K
horizontal directions the outermost points are averaged (a support-function
sample), which yields a thin convex outline, and a circle fitted to that outline
gives the cup axis without being dragged by the interior/exterior mixture of the
raw cloud.  The grasp point sits on that axis a fixed distance under the
observed rim; the approach direction is world -Z (straight down).
"""

import numpy as np

# Geometry constants (metres); the declared lateral tolerance is 15.625 mm.
GRIP_DROP_M = 0.022     # close 22 mm below the observed rim
GATE_MARGIN_M = 0.016   # hard safety margin under the highest cloud point
BOTTOM_FLOOR_M = 0.003
N_DIRECTIONS = 36       # support directions around the vertical axis
EXTREME_FRACTION = 0.12  # share of the cloud averaged per direction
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


def _support_points(xy, directions=N_DIRECTIONS, fraction=EXTREME_FRACTION):
    """Mean of the outermost `fraction` of points seen along each of K directions."""
    n = len(xy)
    m = max(1, int(round(fraction * n)))
    angles = np.linspace(0.0, 2.0 * np.pi, directions, endpoint=False)
    out = np.empty((directions, 2), dtype=float)
    for i, a in enumerate(angles):
        proj = xy[:, 0] * np.cos(a) + xy[:, 1] * np.sin(a)
        out[i] = xy[np.argsort(proj)[-m:]].mean(axis=0)
    return out


def _outline_axis(xy):
    """Circle fit on the support outline, refined on its MAD-trimmed inliers."""
    hull = _support_points(xy)
    c, r = _algebraic_circle(hull)
    keep = np.ones(len(hull), dtype=bool)
    for _ in range(3):
        d = np.hypot(hull[:, 0] - c[0], hull[:, 1] - c[1])
        dk = d[keep] if keep.any() else d
        med = float(np.median(dk))
        mad = 1.4826 * float(np.median(np.abs(dk - med))) + 1e-6
        new = np.abs(d - med) <= 2.5 * mad
        if new.sum() < 4 or np.array_equal(new, keep):
            break
        keep = new
        c, r = _algebraic_circle(hull[keep])
    return c, r, hull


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
        xy = p[:, :2]
        z = p[:, 2]
        spread = float(np.ptp(xy[:, 0])) + float(np.ptp(xy[:, 1]))
        c, r = xy.mean(axis=0), 0.0
        if len(xy) >= 3 and spread > 1e-6:
            c_fit, r, hull = _outline_axis(xy)
            if np.all(np.isfinite(c_fit)) and MIN_FIT_R <= r <= MAX_FIT_R:
                c = c_fit
        # rim proxy: ignore a single stray high point, keep the mass of the top rim
        z_rim = float(np.percentile(z, 98.0))
        z_rim = min(z_rim, float(np.max(z)))
        z_grip = _grip_z(z, z_rim)
    return {
        "grasp_position_world": np.array([c[0], c[1], z_grip], dtype=np.float32),
        "approach_axis_world": np.array([0.0, 0.0, -1.0], dtype=np.float32),
    }
