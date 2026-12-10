"""Door panel frame (centre, lateral, normal) from one segmented world cloud.

Method
------
1. Sanitize: keep finite (N,3) world points in metres.
2. Robust plane fit: PCA smallest-eigenvector normal refined by
   median/MAD-signed-distance trimming (a thin handle bar or a few stray
   depth points are dropped instead of tilting the panel).
3. Panel frame: ``normal`` is the fitted plane normal; ``lateral`` is the
   principal direction of the in-plane horizontal spread (a vertical revolute
   door's width axis is horizontal), orthogonalised against the normal and
   re-orthogonalised as a right-handed triad, so lateral and normal are exactly
   perpendicular.
4. Centre: mid-range (oriented bounding box) centre of the cloud along that
   triad with a light 2 % quantile trim at both ends, so a couple of stray
   points or the handle bar cannot drag the box centre.

Everything is computed from the supplied cloud only: no camera pose, no
robot pose and no closed-door template is assumed.  Known limitation: if the
visible surface is a narrow edge-on sliver the plane normal is poorly
constrained, and a heavily mis-segmented cloud is simply described as it is
(the frame follows the points that were actually given).
"""
import numpy as np

UP = np.array([0.0, 0.0, 1.0])
TRIM_PERCENT = 2.0


def _as_points(inputs):
    raw = None
    if isinstance(inputs, dict):
        raw = inputs.get("points_world")
        if raw is None:
            for key in ("points", "world_points", "cloud", "door_points"):
                if inputs.get(key) is not None:
                    raw = inputs[key]
                    break
    if raw is None:
        return None
    try:
        points = np.asarray(raw, dtype=float)
    except (TypeError, ValueError):
        return None
    points = np.atleast_2d(points)
    if points.ndim != 2 or points.shape[1] < 3 or len(points) < 3:
        return None
    points = points[:, :3]
    points = points[np.all(np.isfinite(points), axis=1)]
    return points if len(points) >= 3 else None


def _smallest_axis(points):
    centre = points.mean(axis=0)
    centred = points - centre
    cov = (centred.T @ centred) / float(len(points))
    values, vectors = np.linalg.eigh(cov)
    axis = vectors[:, 0]
    norm = float(np.linalg.norm(axis))
    if not norm > 1e-12:
        return None, centre
    return axis / norm, centre


def _robust_plane(points, iterations=6, gate=3.0):
    normal, centre = _smallest_axis(points)
    if normal is None:
        return None, None, points
    inliers = points
    for _ in range(iterations):
        signed = (points - centre) @ normal
        median = float(np.median(signed))
        mad = float(np.median(np.abs(signed - median)))
        sigma = max(1.4826 * mad, 0.002)
        keep = np.abs(signed - median) <= gate * sigma
        if int(keep.sum()) < max(6, int(0.3 * len(points))):
            break
        candidate = points[keep]
        new_normal, new_centre = _smallest_axis(candidate)
        if new_normal is None:
            break
        if float(new_normal @ normal) < 0.0:
            new_normal = -new_normal
        moved = np.linalg.norm(new_normal - normal) + np.linalg.norm(new_centre - centre)
        normal, centre, inliers = new_normal, new_centre, candidate
        if moved < 1e-7:
            break
    return normal, centre, inliers


def _lateral(normal, inliers):
    planar = inliers[:, :2] - inliers[:, :2].mean(axis=0)
    cov = (planar.T @ planar) / float(len(inliers))
    values, vectors = np.linalg.eigh(cov)
    spread = np.abs(values)
    lateral = np.array([vectors[0, -1], vectors[1, -1], 0.0])
    lateral = lateral - float(lateral @ normal) * normal
    if not np.linalg.norm(lateral) > 1e-9 or spread[-1] < 1e-9:
        lateral = np.cross(UP, normal)
    if not np.linalg.norm(lateral) > 1e-9:
        lateral = np.cross(np.array([1.0, 0.0, 0.0]), normal)
    return lateral


def _triad(normal, lateral):
    normal = normal / np.linalg.norm(normal)
    lateral = lateral - float(lateral @ normal) * normal
    if not np.linalg.norm(lateral) > 1e-9:
        lateral = np.cross(UP, normal)
    lateral = lateral / np.linalg.norm(lateral)
    up = np.cross(normal, lateral)
    up = up / np.linalg.norm(up)
    if float(up @ UP) < 0.0:
        up = -up
        lateral = -lateral
    return lateral, up, normal


def _trimmed_box_centre(points, triad, trim=TRIM_PERCENT):
    centre = np.zeros(3)
    for axis in triad:
        projection = points @ axis
        if trim and trim > 0.0 and len(projection) >= 8:
            low = float(np.percentile(projection, trim))
            high = float(np.percentile(projection, 100.0 - trim))
        else:
            low, high = float(np.min(projection)), float(np.max(projection))
        centre = centre + (0.5 * (low + high)) * axis
    return centre


def _fallback(points):
    centre = points.mean(axis=0) if points is not None else np.zeros(3)
    return dict(center_world=[float(v) for v in centre],
                lateral_world=[1.0, 0.0, 0.0],
                normal_world=[0.0, 1.0, 0.0])


def run(inputs):
    points = _as_points(inputs)
    if points is None:
        return _fallback(None)
    if len(points) < 4:
        return _fallback(points)
    normal, _centre, inliers = _robust_plane(points)
    if normal is None:
        return _fallback(points)
    try:
        lateral = _lateral(normal, inliers)
        triad = _triad(normal, lateral)
        centre = _trimmed_box_centre(points, triad)
    except (ValueError, FloatingPointError):
        return _fallback(points)
    if not np.all(np.isfinite(centre)):
        return _fallback(points)
    return dict(center_world=[float(v) for v in centre],
                lateral_world=[float(v) for v in triad[0]],
                normal_world=[float(v) for v in triad[2]])
