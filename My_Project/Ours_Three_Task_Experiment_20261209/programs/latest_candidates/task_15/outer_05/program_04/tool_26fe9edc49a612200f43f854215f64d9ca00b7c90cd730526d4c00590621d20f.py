"""candidate_02 - Lift2 grasp order by rotating the tool axis with the conjugate quaternion.

Method
------
Input is one recorded public ``lift2.sample_grasp_pose@1`` observation: the two
aligned world-frame Lift2-TCP lists ``pregrasp_poses`` / ``grasp_poses``, each
row ``[x, y, z, qx, qy, qz, qw]`` (metres, XYZW unit quaternion,
coordinate_ref ``lift2_tcp``, reference point ``gripper_center``).  Output is
``{"ranked_indices": [...]}``: a duplicate-free descending execution order whose
first entry is the pair to pass to ``lift2.grasp_object@1`` first.

Instead of assembling a matrix, this candidate rotates the local tool axis
``v = (1, 0, 0)`` with the standard vector-rotation identity

    v' = v + 2*w*(u x v) + 2*(u x (u x v)),        u = (x, y, z)

evaluated for the conjugate rotation (``w -> -w``), which is the convention in
which the interface's +X approach axis is read as ``R^T[:, 0]`` (the frozen
evaluation reference for ``top_choice_down_component``):

    v' = (1 - 2*(y^2 + z^2),  2*(x*y - w*z),  2*(x*z + w*y))

World down is ``-Z``, therefore

    down_i = -(v')_z = -2 * (x*z + w*y)          (1.0 is a straight top grasp)

Every cross product is written out explicitly, so the file needs no third-party
import and no robot/scene access.  The sampled standoff is respected: the pair
stays intact, only its position in the execution order changes.

Ordering keys (lexicographic, deterministic)
--------------------------------------------
1. ``down_i`` descending    - primary; near-vertical approaches always precede
   the front-down / side tiers that history records as grasp failures.
2. ``|jaw_z|`` ascending    - among equally vertical approaches prefer the jaw
   axis closest to horizontal.
3. pregrasp-to-grasp standoff along ``-Z`` descending - among those, prefer the
   pair with the larger clear approach above the closing pose.
4. recorded index ascending - unique, deterministic last resort.

Duplicate-free by construction (each index appears exactly once).  Rows with an
unusable quaternion (missing/short/non-finite/zero-norm) are placed after every
usable candidate in index order; no index is dropped, clamped or invented.
"""

import math

_QUAT = slice(3, 7)


def _get(inputs, name):
    if isinstance(inputs, dict):
        return inputs.get(name)
    try:
        return inputs[name]
    except Exception:
        return getattr(inputs, name, None)


def _as_list(value):
    if value is None:
        return []
    try:
        return list(value)
    except TypeError:
        return []


def _pose(row):
    try:
        values = list(row)
    except TypeError:
        return None
    if len(values) < 7:
        return None
    pose = []
    for item in values[:7]:
        if isinstance(item, bool):
            return None
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        pose.append(number)
    return pose


def _rotate_approach(quat_xyzw):
    """World approach axis of the grasp quaternion, or None if degenerate."""
    qx, qy, qz, qw = quat_xyzw
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    qx, qy, qz, qw = qx / norm, qy / norm, qz / norm, qw / norm
    # u x v for u = (qx, qy, qz), v = (1, 0, 0)  ->  (0, qz, -qy)
    cx, cy, cz = 0.0, qz, -qy
    # u x (u x v)
    dx = qy * cz - qz * cy
    dy = qz * cx - qx * cz
    dz = qx * cy - qy * cx
    # conjugate rotation: v + 2*w*(u x v)  ->  v - 2*w*(u x v)
    ax = 1.0 - 2.0 * qw * cx + 2.0 * dx
    ay = 0.0 - 2.0 * qw * cy + 2.0 * dy
    az = 0.0 - 2.0 * qw * cz + 2.0 * dz
    if not (math.isfinite(ax) and math.isfinite(ay) and math.isfinite(az)):
        return None
    return (ax, ay, az)


def _jaw_z(quat_xyzw):
    qx, qy, qz, qw = quat_xyzw
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if not math.isfinite(norm) or norm <= 1e-12:
        return 0.0
    qx, qy, qz, qw = qx / norm, qy / norm, qz / norm, qw / norm
    value = 2.0 * (qy * qz + qw * qx)
    return value if math.isfinite(value) else 0.0


def run(inputs):
    """Return the descending execution/fallback order of the aligned pairs."""
    pregrasp_rows = _as_list(_get(inputs, "pregrasp_poses"))
    grasp_rows = _as_list(_get(inputs, "grasp_poses"))
    count = min(len(pregrasp_rows), len(grasp_rows))
    if count <= 0:
        return {"ranked_indices": []}

    ranked, skipped = [], []
    for index in range(count):
        grasp = _pose(grasp_rows[index])
        approach = None if grasp is None else _rotate_approach(grasp[_QUAT])
        if approach is None:
            skipped.append(int(index))
            continue
        down = -approach[2]
        down = max(-1.0, min(1.0, down)) if math.isfinite(down) else -1.0
        jaw = _jaw_z(grasp[_QUAT])
        pregrasp = _pose(pregrasp_rows[index])
        standoff = 0.0
        if pregrasp is not None:
            delta = pregrasp[2] - grasp[2]
            if math.isfinite(delta):
                standoff = delta
        ranked.append(((-down, abs(jaw), -standoff, int(index)), int(index)))

    ranked.sort(key=lambda item: item[0])
    order = [index for _key, index in ranked]
    order.extend(skipped)
    return {"ranked_indices": order}
