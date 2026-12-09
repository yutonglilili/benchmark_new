"""Two-sided mobile-base docking plan from ONE saved get_object_pose read.

Pipeline
--------
1. Normal: orthogonal-distance plane fit (SVD of the centred world point cloud,
   smallest singular direction).  The observed door/panel is a near-vertical
   surface, so the fitted normal is projected onto the horizontal plane and
   re-normalised; that horizontal axis is what the base can actually face.
   When the fit is *not* identifiable as a vertical panel (planarity ratio
   S3/S2 > 0.30, i.e. the cloud is bulky, or the fitted normal is more than
   ~53 deg off horizontal, e.g. a table top) the observed thin axis of the
   recorded OBB quaternion is used instead, because a horizontal docking normal
   cannot be read off such a cloud.  If neither estimator is usable a
   deterministic world +X axis is returned so the plan stays well formed.
2. Sign: the fitted plane normal has an arbitrary sign, so it is flipped to
   agree with the OBB thin axis when that axis is available.  Either sign of
   the same axis describes the same face plane.
3. Poses: the base is placed at face_center_world[0:2] + standoff * axis (and
   the mirror at -standoff * axis) and yaw is set so the base +X axis points at
   the face centre (atan2 of the anchor minus the pose position).

Frames/units: world metres, radians; quaternions WXYZ; yaw is a heading about
world +Z.

Known limitations
-----------------
* The outward (vs inward) side of the face is not identifiable from one visible
  surface patch; the sign is a convention and the returned plan always carries
  both sides.
* A single-plane fit cannot represent a curved or multi-panel surface; a door
  panel that is only partially segmented gives a locally correct normal.
* Fewer than 12 valid surface points, or a degenerate/NaN cloud, forces the
  OBB-axis or world-axis fallback.
"""

import math

import numpy as np

DEFAULT_STANDOFF = 0.45
MIN_POINTS = 12
PLANARITY_MAX = 0.30        # S3/S2 below this is a thin surface
VERTICAL_MAX_TILT = 0.60    # |n_z| below this is a near-vertical panel


def _vec(value, size=3):
    """Finite float vector of at least `size` entries, else None."""
    if value is None:
        return None
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if arr.size < size or not np.all(np.isfinite(arr[:size])):
        return None
    return arr[:size].copy()


def _unit(vec):
    if vec is None:
        return None
    norm = float(np.linalg.norm(vec))
    if not math.isfinite(norm) or norm <= 1e-9:
        return None
    return vec / norm


def _quat_thin_axis(quat):
    """Third column of the WXYZ rotation: the OBB axis normal to the panel."""
    q = _vec(quat, 4)
    if q is None:
        return None
    norm = float(np.linalg.norm(q))
    if norm <= 1e-9:
        return None
    w, x, y, z = q / norm
    axis = np.array([
        2.0 * (x * z + y * w),
        2.0 * (y * z - x * w),
        1.0 - 2.0 * (x * x + y * y),
    ])
    return _unit(axis)


def _plane_fit(points):
    """Orthogonal-distance plane normal and planarity ratio S3/S2."""
    if points is None:
        return None, None
    try:
        cloud = np.asarray(points, dtype=float)
    except (TypeError, ValueError):
        return None, None
    if cloud.ndim != 2 or cloud.shape[1] < 3:
        return None, None
    cloud = cloud[:, :3]
    if not np.all(np.isfinite(cloud)):
        cloud = cloud[np.all(np.isfinite(cloud), axis=1)]
    if cloud.shape[0] < MIN_POINTS:
        return None, None
    centroid = cloud.mean(axis=0)
    try:
        _, singular, axes = np.linalg.svd(cloud - centroid, full_matrices=False)
    except np.linalg.LinAlgError:
        return None, None
    if singular.size < 3 or not math.isfinite(float(singular[1])) or singular[1] <= 0.0:
        return None, None
    normal = _unit(axes[2])
    if normal is None:
        return None, None
    return normal, float(singular[2] / singular[1])


def _horizontal(normal):
    """Horizontal part of a normal, unit length, or None if it is vertical."""
    if normal is None:
        return None
    horiz = np.array([float(normal[0]), float(normal[1])])
    norm = float(np.linalg.norm(horiz))
    if not math.isfinite(norm) or norm <= 1e-6:
        return None
    return horiz / norm


def _standoff(inputs):
    try:
        value = float(inputs.get("standoff_m", DEFAULT_STANDOFF))
    except (TypeError, ValueError):
        return DEFAULT_STANDOFF
    if not math.isfinite(value) or value <= 0.0:
        return DEFAULT_STANDOFF
    return value


def _pose(center, axis, sign, standoff):
    """[x, y, yaw] on the sign*axis side, yaw pointing base +X at the centre."""
    x = float(center[0]) + sign * standoff * float(axis[0])
    y = float(center[1]) + sign * standoff * float(axis[1])
    yaw = math.atan2(float(center[1]) - y, float(center[0]) - x)
    return [x, y, yaw]


def _face_axis(points, quat):
    """Horizontal docking axis plus the name of the estimator that produced it."""
    fit_normal, planarity = _plane_fit(points)
    obb_axis = _quat_thin_axis(quat)

    normal, source = None, "world_x"
    if fit_normal is not None:
        identifiable = (planarity is not None and planarity <= PLANARITY_MAX
                        and abs(float(fit_normal[2])) <= VERTICAL_MAX_TILT)
        if identifiable or _horizontal(obb_axis) is None:
            normal, source = fit_normal, "plane_fit"
        else:
            normal, source = obb_axis, "obb_axis"
    elif obb_axis is not None:
        normal, source = obb_axis, "obb_axis"

    if normal is not None and obb_axis is not None and float(np.dot(normal, obb_axis)) < 0.0:
        normal = -normal
    axis = _horizontal(normal)
    if axis is None:
        axis = _horizontal(obb_axis)
        source = "obb_axis" if axis is not None else "world_x"
    if axis is None:
        axis = np.array([1.0, 0.0])
    return axis, source


def run(inputs):
    center = _vec(inputs.get("face_center_world"))
    if center is None:
        raise ValueError("face_center_world is missing or malformed")
    standoff = _standoff(inputs)
    axis, _ = _face_axis(inputs.get("face_points_world"),
                         inputs.get("face_quaternion_wxyz"))
    return {
        "face_normal_world": [float(axis[0]), float(axis[1]), 0.0],
        "dock_pose_world": _pose(center, axis, 1.0, standoff),
        "dock_pose_mirror_world": _pose(center, axis, -1.0, standoff),
        "standoff_m": standoff,
    }
