"""p01 candidate: closed-form WXYZ rotation matrix with a scalar projection pass.

Frozen rule implemented here (world frame, metres, unit directions):

  R is the rotation matrix of obb_quaternion_wxyz normalised to unit norm; its
  columns are the three OBB axes in world coordinates.  With up = (0, 0, 1),
  align_i = |dot(R[:, i], up)| and k = argmax_i align_i (lowest index on ties).
  vertical_axis_world = R[:, k], negated when dot(R[:, k], up) < 0, so it points
  up.  For every supplied point p, s(p) = dot(p - obb_center_world,
  vertical_axis_world); surface_height_m = max s - min s and top_point_world =
  obb_center_world + max s * vertical_axis_world.

  A missing OBB centre, a missing quaternion, or an empty point list means the
  recorded detection returned no geometry: all three fields are null.

This candidate is dependency-free: one closed-form WXYZ -> 3x3 matrix evaluation
and one explicit scalar loop over the at-most-64 recorded points.  It never
copies the OBB centre or quaternion as an answer.
"""
import math

_FIELDS = ("top_point_world", "vertical_axis_world", "surface_height_m")


def _get(inputs, name):
    """Read one input field from a mapping or an attribute-style record."""
    if hasattr(inputs, "get"):
        try:
            return inputs.get(name)
        except TypeError:
            pass
    return getattr(inputs, name, None)


def _null():
    return {name: None for name in _FIELDS}


def _vec(value, size):
    """Finite float list of exactly `size` entries, else None."""
    try:
        out = [float(value[i]) for i in range(size)]
    except (TypeError, IndexError, KeyError, ValueError):
        return None
    if not all(math.isfinite(x) for x in out):
        return None
    return out


def _unit_quaternion(quat):
    w, x, y, z = quat
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return (w / norm, x / norm, y / norm, z / norm)


def _axes_world(q):
    """Columns of the rotation matrix of the unit WXYZ quaternion q."""
    w, x, y, z = q
    axis0 = (1.0 - 2.0 * (y * y + z * z),
             2.0 * (x * y + w * z),
             2.0 * (x * z - w * y))
    axis1 = (2.0 * (x * y - w * z),
             1.0 - 2.0 * (x * x + z * z),
             2.0 * (y * z + w * x))
    axis2 = (2.0 * (x * z + w * y),
             2.0 * (y * z - w * x),
             1.0 - 2.0 * (x * x + y * y))
    return (axis0, axis1, axis2)


def _vertical_axis(axes):
    """OBB axis most aligned with world +Z, sign corrected to point up."""
    best = 0
    best_align = abs(axes[0][2])
    for index in (1, 2):
        align = abs(axes[index][2])
        if align > best_align:
            best = index
            best_align = align
    axis = axes[best]
    if axis[2] < 0.0:
        axis = (-axis[0], -axis[1], -axis[2])
    return axis


def run(inputs):
    centre = _get(inputs, "obb_center_world")
    quat = _get(inputs, "obb_quaternion_wxyz")
    points = _get(inputs, "surface_points_world")
    if centre is None or quat is None or points is None:
        return _null()
    try:
        point_count = len(points)
    except TypeError:
        return _null()
    if point_count == 0:
        return _null()

    centre = _vec(centre, 3)
    quat = _vec(quat, 4)
    if centre is None or quat is None:
        return _null()
    unit = _unit_quaternion(quat)
    if unit is None:
        return _null()

    axis = _vertical_axis(_axes_world(unit))

    low = None
    high = None
    for point in points:
        p = _vec(point, 3)
        if p is None:
            continue
        s = ((p[0] - centre[0]) * axis[0]
             + (p[1] - centre[1]) * axis[1]
             + (p[2] - centre[2]) * axis[2])
        if high is None or s > high:
            high = s
        if low is None or s < low:
            low = s
    if high is None:
        return _null()

    height = high - low
    if height < 0.0:
        height = 0.0
    top = (centre[0] + high * axis[0],
           centre[1] + high * axis[1],
           centre[2] + high * axis[2])
    return {
        "top_point_world": [float(top[0]), float(top[1]), float(top[2])],
        "vertical_axis_world": [float(axis[0]), float(axis[1]), float(axis[2])],
        "surface_height_m": float(height),
    }
