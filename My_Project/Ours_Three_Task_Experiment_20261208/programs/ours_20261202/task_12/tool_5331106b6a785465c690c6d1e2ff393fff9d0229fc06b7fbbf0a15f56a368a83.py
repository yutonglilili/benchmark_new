"""Two-sided mobile-base docking plan from ONE get_object_pose face capture.

Canonical reference implementation of the docking-plan geometry:

1. Face axis.  Orthogonal-distance plane fit of ``face_points_world`` (SVD of the
   centred world cloud; smallest singular direction).  The observed door / panel
   face is near vertical, so the fitted normal is projected onto the horizontal
   plane and re-normalised: that horizontal axis is the direction the base can
   actually approach along.  A fit is only trusted as a vertical panel when the
   cloud is thin (planarity ratio S3/S2 <= 0.30) and the fitted normal is not
   nearly vertical (|n_z| <= 0.60); otherwise the observed OBB thin axis (third
   column of the WXYZ ``face_quaternion_wxyz``) is used, because no horizontal
   docking direction can be read off a bulky / table-top cloud.  If neither
   estimator yields a horizontal direction a deterministic world +X is used so
   the plan stays well formed.
2. Sign.  A single surface patch cannot identify which side faces the room, so
   the fitted normal is flipped to agree with the OBB thin axis when available
   (same face plane, either sign) and both docking sides are always returned.
3. Poses.  ``dock_pose_world`` sits at face_center + standoff * axis and
   ``dock_pose_mirror_world`` at face_center - standoff * axis (horizontal
   offset only, no lateral slide); each yaw is the base +X heading about world
   +Z pointing from the dock position toward the anchor, i.e.
   atan2(anchor_y - y, anchor_x - x).  ``face_anchor_world`` is the observed face
   centre the plan is built around and ``standoff_m`` echoes the requested value.

Frames/units: world metres, radians, WXYZ quaternions; yaw is a heading about
world +Z.

Known limitations
-----------------
* The outward (vs inward) side of the face is not identifiable from one visible
  patch; the returned plan therefore always carries both sides.
* A single plane cannot represent a curved face or a bar side; a partially
  segmented panel gives a locally correct normal only.
* Fewer than 12 finite surface points, a collinear cloud, or a missing /
  degenerate quaternion forces the fallback ladder (OBB axis, then +X).
"""

import math

import numpy as np

DEFAULT_STANDOFF_M = 0.45
MIN_POINTS = 12
PLANARITY_MAX = 0.30        # S3/S2: thin (panel-like) cloud
VERTICAL_MAX_TILT = 0.60    # |n_z|: near-vertical panel
AXIS_EPS = 1e-9


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vector(value, size):
    """Finite float vector of at least `size` entries, else None."""
    if value is None:
        return None
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if arr.size < size:
        return None
    head = arr[:size]
    if not np.all(np.isfinite(head)):
        return None
    return head.copy()


def _unit(vector):
    if vector is None:
        return None
    norm = float(np.linalg.norm(vector))
    if not math.isfinite(norm) or norm <= AXIS_EPS:
        return None
    return vector / norm


def _horizontal(vector):
    """Unit horizontal (x, y) part of a 3-vector, or None when vertical."""
    if vector is None:
        return None
    horiz = np.array([float(vector[0]), float(vector[1])])
    norm = float(np.linalg.norm(horiz))
    if not math.isfinite(norm) or norm <= 1e-6:
        return None
    return horiz / norm


def _cloud(points):
    """Finite (N, 3) float cloud with at least MIN_POINTS rows, else None."""
    if points is None:
        return None
    try:
        cloud = np.asarray(points, dtype=float)
    except (TypeError, ValueError):
        return None
    if cloud.ndim != 2 or cloud.shape[1] < 3:
        return None
    cloud = cloud[:, :3]
    cloud = cloud[np.all(np.isfinite(cloud), axis=1)]
    if cloud.shape[0] < MIN_POINTS:
        return None
    return cloud


def _plane_fit(cloud):
    """Orthogonal-distance plane normal and planarity ratio S3/S2."""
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


def _obb_thin_axis(quaternion):
    """Third column of the WXYZ OBB rotation: the observed patch thin axis."""
    q = _vector(quaternion, 4)
    if q is None:
        return None
    norm = float(np.linalg.norm(q))
    if not math.isfinite(norm) or norm <= AXIS_EPS:
        return None
    w, x, y, z = (value / norm for value in q)
    axis = np.array([
        2.0 * (x * z + y * w),
        2.0 * (y * z - x * w),
        1.0 - 2.0 * (x * x + y * y),
    ])
    return _unit(axis)


def face_axis(points, quaternion):
    """Horizontal docking axis of the observed face and its estimator name."""
    cloud = _cloud(points)
    fit_normal, planarity = (None, None) if cloud is None else _plane_fit(cloud)
    obb_axis = _obb_thin_axis(quaternion)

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


def _standoff(inputs):
    value = _finite(inputs.get("standoff_m"))
    if value is None or value <= 0.0:
        return DEFAULT_STANDOFF_M
    return value


def _pose(center, axis, sign, standoff):
    """[x, y, yaw] on the sign*axis side; yaw aims base +X at the anchor."""
    x = float(center[0]) + sign * standoff * float(axis[0])
    y = float(center[1]) + sign * standoff * float(axis[1])
    yaw = math.atan2(float(center[1]) - y, float(center[0]) - x)
    return [float(x), float(y), float(yaw)]


def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("docking plan input must be a mapping")
    center = _vector(inputs.get("face_center_world"), 3)
    if center is None:
        cloud = _cloud(inputs.get("face_points_world"))
        if cloud is None:
            raise ValueError("face_center_world is missing or malformed")
        center = cloud.mean(axis=0)
    standoff = _standoff(inputs)
    axis, source = face_axis(inputs.get("face_points_world"),
                             inputs.get("face_quaternion_wxyz"))
    return {
        "face_normal_world": [float(axis[0]), float(axis[1]), 0.0],
        "dock_pose_world": _pose(center, axis, 1.0, standoff),
        "dock_pose_mirror_world": _pose(center, axis, -1.0, standoff),
        "face_anchor_world": [float(center[0]), float(center[1]), float(center[2])],
        "standoff_m": float(standoff),
        "normal_source": source,
    }
