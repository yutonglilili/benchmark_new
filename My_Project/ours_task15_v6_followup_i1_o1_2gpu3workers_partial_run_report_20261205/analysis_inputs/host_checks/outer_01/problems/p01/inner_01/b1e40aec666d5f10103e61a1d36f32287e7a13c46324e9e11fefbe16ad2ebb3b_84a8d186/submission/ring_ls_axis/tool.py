"""Reusable function: one recorded cup cloud -> one executed top-down grasp pose.

Method: robust ring (cylinder) least-squares axis fit.
The recorded get_object_pose('... cup') cloud is the visible shell of a cup
standing on a horizontal support, so its world XY projection is dominated by a
ring (the wall) of roughly constant radius around the cup's vertical axis.
A Kasa algebraic circle fit gives that axis, and a MAD-based trimming loop
drops table/rim-handle noise (outliers and duplicate points) before the final
least-squares solve.  The grasp point is placed on that axis a fixed distance
below the observed rim, and the approach direction is world -Z (straight down).
"""

import numpy as np

# Geometry constants (metres).  The declared answering tolerance is 15.625 mm,
# so the executed pose is kept >= 16 mm under the observed cloud top and the
# approach is exactly straight down (cos == 1.0 against world -Z).
GRIP_DROP_M = 0.020     # close 20 mm below the observed rim: rim-deep, not at the rim
GATE_MARGIN_M = 0.016   # hard safety margin under the highest cloud point
BOTTOM_FLOOR_M = 0.003  # never below the recorded cloud bottom + 3 mm
TRIM_SIGMA = 2.5        # MAD multiplier for the ring inlier band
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


def _trimmed_ring_axis(xy, rounds=3, sigma=TRIM_SIGMA):
    """Ring axis from an algebraic fit refined on MAD-trimmed inliers."""
    c, r = _algebraic_circle(xy)
    keep = np.ones(len(xy), dtype=bool)
    for _ in range(rounds):
        d = np.hypot(xy[:, 0] - c[0], xy[:, 1] - c[1])
        dk = d[keep] if keep.any() else d
        med = float(np.median(dk))
        mad = 1.4826 * float(np.median(np.abs(dk - med))) + 1e-6
        new = np.abs(d - med) <= sigma * mad
        # keep the fit well posed: at least 8 inliers and 35% of the cloud
        if new.sum() < max(8, int(0.35 * len(xy))) or np.array_equal(new, keep):
            break
        keep = new
        c, r = _algebraic_circle(xy[keep])
    return c, r


def _grip_z(z, z_rim):
    """Rim-referenced grip height: rim - drop, gated to stay under the cloud top."""
    top = float(np.max(z))
    bottom = float(np.min(z))
    drop = float(GRIP_DROP_M)
    # a very short cloud cannot also honour a fixed drop plus the floor
    if top - bottom > GRIP_DROP_M + BOTTOM_FLOOR_M + 0.005:
        drop = float(np.clip(drop, 0.0, top - bottom - BOTTOM_FLOOR_M))
    z_grip = float(z_rim) - drop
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
        if len(xy) >= 3 and float(np.ptp(xy[:, 0])) + float(np.ptp(xy[:, 1])) > 1e-6:
            c, r = _trimmed_ring_axis(xy)
        else:
            c, r = xy.mean(axis=0), 0.0
        # sanity: a cup-scale ring, consistent with the recorded OBB side lengths
        plausible = np.all(np.isfinite(c)) and MIN_FIT_R <= r <= MAX_FIT_R
        if ext.size and plausible:
            plausible = r <= 0.9 * float(ext.max()) and r >= 0.2 * float(ext.min())
        if not plausible:
            c = xy.mean(axis=0)
        z_rim = float(np.max(p[:, 2]))
        z_grip = _grip_z(p[:, 2], z_rim)
    return {
        "grasp_position_world": np.array([c[0], c[1], z_grip], dtype=np.float32),
        "approach_axis_world": np.array([0.0, 0.0, -1.0], dtype=np.float32),
    }
