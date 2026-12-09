"""candidate_01 - Lift2 grasp-candidate order from the TCP approach-axis matrix row.

What it does
------------
Consumes one recorded public ``lift2.sample_grasp_pose@1`` return for the orange
cup (two aligned world-frame Lift2-TCP pose lists, ``pregrasp_poses`` and
``grasp_poses``, each entry ``[x, y, z, qx, qy, qz, qw]`` in metres and the
interface XYZW unit quaternion, coordinate_ref ``lift2_tcp``, reference point
``gripper_center``) and returns ``{"ranked_indices": [...]}``: a duplicate-free
descending execution order.  ``ranked_indices[0]`` is the pair the consumer must
hand to ``lift2.grasp_object@1`` first; later entries are the fallback order.

Geometry
--------
The declared TCP approach axis is the local +X axis of the grasp quaternion.
For the unit quaternion ``q = (x, y, z, w)`` in XYZW order the approach axis in
the world frame is the first row of the interface rotation matrix

    row0 = ( 1 - 2(y^2 + z^2),  2(x*y - w*z),  2(x*z + w*y) )

(the row/column convention used by the frozen evaluation reference: the
approach direction is ``R^T[:, 0]`` = ``R[0, :]``).  The world "down" direction
is ``-Z``, so

    down_i = -(approach_axis)_z = -2 * (x*z + w*y)

with ``down = 1`` a straight top grasp and ``down <= 0`` a horizontal or upward
approach.  The same quaternion dot-products give the jaw axis ``+Y``
(``(R[1, :])_z = 2*(y*z + w*x)``), which is only used as a tie-break.

Ordering keys (applied in this order, lexicographic)
----------------------------------------------------
1. ``down_i`` descending   -> the primary key; a straight-down approach is
   always tried before any tilted side approach.
2. ``|jaw_z|`` ascending   -> among equally vertical approaches, prefer the one
   whose jaw opening axis is closer to horizontal (fingers close across a
   vertical wall instead of driving vertically).
3. world grasp ``z`` descending -> among those, prefer the higher closing pose
   (more fingertip clearance above the support surface).
4. recorded candidate index ascending -> deterministic, unique final tie-break.

Unusable entries (fewer than 7 finite numbers, or a zero-norm quaternion) rank
after every usable entry, in index order; they can never be silently clamped
onto another index.  No private cup pose, scene truth, past outcome or extra
sampler call is used: the ranking is a pure function of the supplied poses.
"""

import math

_FIELDS = ("pregrasp_poses", "grasp_poses")
_TIE_DECIMALS = 12


def _field(inputs, name):
    """Read one input field from a mapping or a light attribute object."""
    if inputs is None:
        return None
    if isinstance(inputs, dict):
        return inputs.get(name)
    try:
        return inputs[name]
    except Exception:
        return getattr(inputs, name, None)


def _rows(value):
    if value is None:
        return []
    try:
        return list(value)
    except TypeError:
        return []


def _floats(row, count=7):
    """First ``count`` values of a pose row as finite floats, or None."""
    try:
        items = list(row)
    except TypeError:
        return None
    if len(items) < count:
        return None
    out = []
    for item in items[:count]:
        if isinstance(item, bool):
            return None
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _unit_quaternion(quat_xyzw):
    qx, qy, qz, qw = quat_xyzw
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    return (qx / norm, qy / norm, qz / norm, qw / norm)


def _axes(quat_xyzw):
    """(down, jaw_z) from the interface rotation matrix, or None."""
    unit = _unit_quaternion(quat_xyzw)
    if unit is None:
        return None
    qx, qy, qz, qw = unit
    approach_z = 2.0 * (qx * qz + qw * qy)   # R[0, 2]
    jaw_z = 2.0 * (qy * qz + qw * qx)        # R[1, 2]
    if not (math.isfinite(approach_z) and math.isfinite(jaw_z)):
        return None
    down = max(-1.0, min(1.0, -approach_z))
    return (down, jaw_z)


def _bounded(value):
    if not math.isfinite(value):
        return 0.0
    return max(-1.0, min(1.0, value))


def run(inputs):
    """Return {"ranked_indices": [...]} - descending top-down execution order."""
    pregrasp_rows = _rows(_field(inputs, _FIELDS[0]))
    grasp_rows = _rows(_field(inputs, _FIELDS[1]))
    count = min(len(pregrasp_rows), len(grasp_rows))
    if count <= 0:
        return {"ranked_indices": []}

    usable, unusable = [], []
    for index in range(count):
        grasp = _floats(grasp_rows[index])
        axes = None if grasp is None else _axes(grasp[3:7])
        if axes is None:
            unusable.append(index)
            continue
        down, jaw_z = axes
        pregrasp = _floats(pregrasp_rows[index])
        grasp_z = 0.0 if grasp is None else _bounded(grasp[2])
        standoff_z = 0.0
        if pregrasp is not None:
            standoff_z = _bounded(pregrasp[2] - grasp[2])
        key = (-round(down, _TIE_DECIMALS),
               round(abs(jaw_z), _TIE_DECIMALS),
               -round(grasp_z, _TIE_DECIMALS),
               -round(standoff_z, _TIE_DECIMALS),
               index)
        usable.append((key, index))

    usable.sort(key=lambda item: item[0])
    order = [int(index) for _key, index in usable]
    order.extend(int(index) for index in unusable)
    return {"ranked_indices": order}
