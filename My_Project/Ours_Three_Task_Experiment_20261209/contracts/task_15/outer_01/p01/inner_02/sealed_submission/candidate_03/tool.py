"""candidate_03 - Lift2 grasp order by explicit Hamilton quaternion products.

Method
------
Input: one recorded public ``lift2.sample_grasp_pose@1`` observation - the two
aligned world-frame Lift2-TCP lists ``pregrasp_poses`` / ``grasp_poses`` with
rows ``[x, y, z, qx, qy, qz, qw]`` (metres, interface XYZW unit quaternion,
coordinate_ref ``lift2_tcp``, reference point ``gripper_center``).
Output: ``{"ranked_indices": [...]}``, a duplicate-free descending execution
order; ``ranked_indices[0]`` is the aligned pair index the consumer passes to
``lift2.grasp_object@1`` first and the rest is the fallback order.

This implementation never builds a rotation matrix.  It embeds the local tool
axis ``+X`` as the pure quaternion ``v = (1, 0, 0, 0)`` and rotates it with two
explicit Hamilton products

    v' = q* (x) v (x) q ,        q* = (-qx, -qy, -qz, qw)

which is the convention in which the interface's +X approach axis is read as
``R^T[:, 0]`` (the reference used by the frozen ``top_choice_down_component``
metric).  For ``q = (x, y, z, w)`` this yields exactly

    v' = ( 1 - 2(y^2 + z^2),  2(x*y - w*z),  2(x*z + w*y) )

and, since world down is ``-Z``,

    down_i = -(v')_z = -2 * (x*z + w*y)          (1.0 = straight top grasp)

For comparison the Hamiltonian local->world first column gives
``-2*(x*z - w*y)``; the two agree only for perfectly axis-aligned top grasps,
so the convention is resolved explicitly here and the alternative value is kept
as the first tie-break instead of being mixed into the primary key.

Ordering keys (lexicographic)
-----------------------------
1. ``down_i`` descending                  - primary approach-feasibility key.
2. ``down_hamilton_i`` descending         - only on exact primary ties: prefer
   the candidate that also looks vertical under the other matrix convention.
3. ``|jaw_z|`` ascending                  - prefer a horizontal jaw opening axis
   (fingers close across a vertical wall rather than driving vertically).
4. recorded candidate index ascending     - unique, deterministic last resort.

Robustness: rows shorter than 7 entries, non-finite numbers, booleans and
zero-norm quaternions are treated as unusable and appended after all usable
candidates in index order.  No index is dropped, duplicated, clamped or
invented, and no private object pose, scene truth or re-sampling is used.
"""

import math

_KEY_DIGITS = 12


def _read(inputs, name):
    if isinstance(inputs, dict):
        return inputs.get(name, [])
    try:
        return inputs[name]
    except Exception:
        return getattr(inputs, name, [])


def _sequence(value):
    if value is None:
        return []
    try:
        return list(value)
    except TypeError:
        return []


def _pose_row(row):
    try:
        values = list(row)
    except TypeError:
        return None
    if len(values) < 7:
        return None
    cleaned = []
    for item in values[:7]:
        if isinstance(item, bool):
            return None
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        cleaned.append(number)
    return cleaned


def _normalized(quat_xyzw):
    qx, qy, qz, qw = quat_xyzw
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    return (qx / norm, qy / norm, qz / norm, qw / norm)


def _hamilton(a, b):
    """Hamilton product a (x) b for quaternions stored as (x, y, z, w)."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def _approach_axis(quat_xyzw):
    """World approach axis of the grasp quaternion via two Hamilton products."""
    unit = _normalized(quat_xyzw)
    if unit is None:
        return None
    qx, qy, qz, qw = unit
    conjugate = (-qx, -qy, -qz, qw)
    tool_axis = (1.0, 0.0, 0.0, 0.0)
    rotated = _hamilton(_hamilton(conjugate, tool_axis), unit)
    if not all(math.isfinite(component) for component in rotated[:3]):
        return None
    return (rotated[0], rotated[1], rotated[2])


def run(inputs):
    """Return the descending execution/fallback order for the aligned pairs."""
    pregrasp_rows = _sequence(_read(inputs, "pregrasp_poses"))
    grasp_rows = _sequence(_read(inputs, "grasp_poses"))
    count = min(len(pregrasp_rows), len(grasp_rows))
    if count <= 0:
        return {"ranked_indices": []}

    ranked, unusable = [], []
    for index in range(count):
        grasp = _pose_row(grasp_rows[index])
        axis = None if grasp is None else _approach_axis(grasp[3:7])
        if axis is None:
            unusable.append(int(index))
            continue
        unit = _normalized(grasp[3:7])
        qx, qy, qz, qw = unit
        down = -axis[2]
        down = max(-1.0, min(1.0, down)) if math.isfinite(down) else -1.0
        down_hamilton = 2.0 * (qw * qy - qx * qz)
        down_hamilton = (max(-1.0, min(1.0, down_hamilton))
                         if math.isfinite(down_hamilton) else -1.0)
        jaw_z = 2.0 * (qy * qz + qw * qx)
        jaw_z = jaw_z if math.isfinite(jaw_z) else 1.0
        key = (-round(down, _KEY_DIGITS),
               -round(down_hamilton, _KEY_DIGITS),
               round(abs(jaw_z), _KEY_DIGITS),
               int(index))
        ranked.append((key, int(index)))

    ranked.sort(key=lambda item: item[0])
    order = [index for _key, index in ranked]
    order.extend(unusable)
    return {"ranked_indices": order}
