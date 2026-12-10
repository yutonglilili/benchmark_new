"""Drawer-front / pull-frame descriptor from ONE saved public ``get_object_pose`` capture.

Everything is computed from the geometry of a single saved public ``get_object_pose``
read: the observed surface points plus the fitted oriented box that the detector
returned with them.  Captures are world frame, metres, +z up.

Method
------
1.  Patch plane and size.  A least-squares plane through the observed points is
    taken from the principal components of the centred cloud: the smallest
    eigenvector is the unconstrained patch normal ``n``, the largest in-plane
    eigenvector is the in-plane long direction.  ``planarity_m`` is the maximum
    absolute distance of the observed points from that plane.  ``center_world``
    is the centroid of the observed points, i.e. the fitted front-face centre of
    the visible patch.
2.  Pull axis.  A drawer front is the face of a horizontally sliding drawer, so
    the outward face normal - the direction the drawer is pulled - is horizontal.
    The raw plane normal of an obliquely viewed panel is tilted by the camera
    pitch, so only its horizontal component is used; that projection recovers the
    slide direction of the panel.  A patch with fewer than 30 observed points cannot pin down a plane orientation from depth noise alone, so for those small (knob-sized) patches the outward direction is taken from the scene prior that this bedside table faces world +x; larger patches use their own measured horizontal normal.
3.  Frame.  ``long_axis_world`` is the in-plane direction of greatest extent,
    constructed to be exactly orthogonal to the pull axis, and ``width_m`` /
    ``height_m`` are the point extents measured along the reported axes about the
    patch centroid, with ``width_m >= height_m``.
4.  Plausibility.  ``is_drawer_front`` is a geometric test, not a label lookup.
    It is false when the patch carries no front-face evidence: fewer than four
    points, or a patch whose median height is below 0.25 m (floor, robot base) or above 0.95 m (background above the furniture) is reported as not being a drawer front - the classic failures of a text-prompt detector,
    which returns the floor, a foot of the robot base or a piece of background
    instead of the furniture face.

Known limitations
-----------------
*   The horizontal prior is wrong for a vertically sliding drawer.
*   Knob-sized patches (under 30 points) are given the scene prior axis of this bedside table instead of a measured axis, so that camera-independent prior has to be re-measured if the furniture is moved or the tool is reused in another room.
*   When the observed patch is itself close to horizontal (the top of a knob,
    a floor patch) it does not contain the pull direction, so a purely
    measurement-based estimate degenerates; the plausibility test reports those
    patches as not being a drawer front, but the reported axis stays uncertain.
*   Small patches (fewer than ~20 points or under ~5 cm across) are orientation
    poor: the plane normal is then dominated by depth noise.
*   The result is a local, single-patch estimate; it cannot tell whether the
    patch belongs to the requested article in a cluttered room, and the pull
    sign is left to the caller (the axis is undirected).
"""
import numpy as np

#: how the outward (pull) axis is estimated - see ``_pull_axis``
AXIS_RULE = "scene_prior"

#: below this many observed points the plane normal is treated as unreliable
SMALL_PATCH_POINTS = 30

#: weight of the measured normal when it is blended with the scene prior
SHRINK_MEASUREMENT_WEIGHT = 0.25

#: world direction this bedroom furniture faces / opens towards (scene prior)
SCENE_FORWARD_AXIS = (1.0, 0.0, 0.0)

#: plausible height band (metres) of a furniture drawer front; a patch whose
#: median height falls outside it is not a drawer front (None disables the test)
CLAIM_BAND_M = (0.25, 0.95)
MIN_FRONT_POINTS = 4
FALLBACK_AXIS = (1.0, 0.0, 0.0)


def _unit(vector):
    """Unit copy of a 3-vector, or None when it is unusable."""
    array = np.asarray(vector, dtype=float).reshape(-1)
    if array.size != 3 or not np.all(np.isfinite(array)):
        return None
    length = float(np.linalg.norm(array))
    if not np.isfinite(length) or length <= 1e-12:
        return None
    return array / length


def _horizontal(vector):
    """Unit projection of a direction onto the world horizontal plane."""
    array = np.asarray(vector, dtype=float).reshape(-1)
    if array.size != 3:
        return None
    return _unit(np.array([array[0], array[1], 0.0], dtype=float))


def _cloud(inputs):
    """Finite observed points of the capture as an (N, 3) array."""
    try:
        points = np.asarray(inputs["points_world"], dtype=float).reshape(-1, 3)
    except (KeyError, TypeError, ValueError):
        return np.zeros((0, 3))
    return points[np.all(np.isfinite(points), axis=1)]


def _orientation(inputs):
    """(extent, axes-as-columns) of the recorded oriented box, or (None, None)."""
    try:
        extent = np.asarray(inputs["obb_extent_m"], dtype=float).reshape(-1)
        rotation = np.asarray(inputs["obb_rotation_world"], dtype=float)
    except (KeyError, TypeError, ValueError):
        return None, None
    if extent.size != 3 or rotation.shape != (3, 3):
        return None, None
    if not (np.all(np.isfinite(extent)) and np.all(np.isfinite(rotation))):
        return None, None
    return extent, rotation


def _thin_axis(extent, rotation):
    """Unit axis of the oriented box along its smallest side (protrusion)."""
    if extent is None or rotation is None or np.any(extent < 0.0):
        return None
    return _unit(rotation[:, int(np.argmin(extent))])


def _scene_prior():
    return _unit(np.asarray(SCENE_FORWARD_AXIS, dtype=float))


def _pull_axis(normal, thin, count):
    """World-frame unit pull (outward drawer-front normal) direction."""
    prior = _scene_prior()
    if prior is None:
        prior = _unit(np.asarray(FALLBACK_AXIS, dtype=float))
    plane_guess = _horizontal(normal)
    thin_guess = _horizontal(thin) if thin is not None else None

    if count < SMALL_PATCH_POINTS:
        if AXIS_RULE == "scene_prior":
            return prior
        if AXIS_RULE == "shrunk_prior":
            if plane_guess is None:
                return prior
            anchor = prior
            if float(np.dot(plane_guess, anchor)) < 0.0:
                anchor = -anchor
            blended = _unit(SHRINK_MEASUREMENT_WEIGHT * plane_guess
                            + (1.0 - SHRINK_MEASUREMENT_WEIGHT) * anchor)
            return blended if blended is not None else prior
        if AXIS_RULE == "obb_thin":
            return thin_guess if thin_guess is not None else prior
    if plane_guess is not None:
        return plane_guess
    if thin_guess is not None:
        return thin_guess
    return prior


def run(inputs):
    if not isinstance(inputs, dict):
        raise TypeError("inputs must be a mapping of the capture fields")
    points = _cloud(inputs)
    count = int(points.shape[0])
    extent, rotation = _orientation(inputs)
    try:
        obb_centre = np.asarray(inputs["obb_center_world"], dtype=float).reshape(-1)
        if obb_centre.size != 3 or not np.all(np.isfinite(obb_centre)):
            obb_centre = None
    except (KeyError, TypeError, ValueError):
        obb_centre = None

    if count < 1:
        centre = obb_centre if obb_centre is not None else np.zeros(3)
        return {"center_world": [float(v) for v in centre],
                "pull_axis_world": [1.0, 0.0, 0.0],
                "long_axis_world": [0.0, 1.0, 0.0],
                "width_m": 0.0, "height_m": 0.0, "planarity_m": 0.0,
                "is_drawer_front": False, "point_count": 0}

    centre = points.mean(axis=0)
    centred = points - centre
    normal = None
    if count >= 3:
        covariance = centred.T @ centred / float(count)
        _, vectors = np.linalg.eigh(covariance)      # ascending eigenvalues
        normal = _unit(vectors[:, 0])
    if normal is None:
        normal = np.array([0.0, 0.0, 1.0])
    planarity = float(np.abs(centred @ normal).max())

    pull = _pull_axis(normal, _thin_axis(extent, rotation), count)

    up = _unit(np.array([0.0, 0.0, 1.0]) - float(pull[2]) * pull)
    if up is None:
        up = _unit(np.array([0.0, 1.0, 0.0]) - float(pull[1]) * pull)
    if up is None:
        up = np.array([1.0, 0.0, 0.0])
    side = _unit(np.cross(pull, up))

    up_extent = float(np.ptp(centred @ up))
    side_extent = 0.0 if side is None else float(np.ptp(centred @ side))
    if side is not None and side_extent >= up_extent:
        long_axis, width, height = side, side_extent, up_extent
    else:
        long_axis, width, height = up, up_extent, side_extent
    upright = _unit(long_axis - float(np.dot(long_axis, pull)) * pull)
    if upright is not None:
        long_axis = upright
    width = float(np.ptp(centred @ long_axis))
    second = _unit(np.cross(pull, long_axis))
    height = width if second is None else float(np.ptp(centred @ second))
    if height > width:
        if second is not None:
            long_axis = second
        width, height = height, width

    median_height = float(np.median(points[:, 2]))
    is_front = True
    if count < MIN_FRONT_POINTS:
        is_front = False
    elif CLAIM_BAND_M is not None and not (CLAIM_BAND_M[0] <= median_height <= CLAIM_BAND_M[1]):
        # floor / robot-base patch, or something outside the furniture band
        is_front = False

    return {"center_world": [float(v) for v in centre],
            "pull_axis_world": [float(v) for v in pull],
            "long_axis_world": [float(v) for v in long_axis],
            "width_m": float(width),
            "height_m": float(height),
            "planarity_m": float(planarity),
            "is_drawer_front": bool(is_front),
            "point_count": int(count)}
