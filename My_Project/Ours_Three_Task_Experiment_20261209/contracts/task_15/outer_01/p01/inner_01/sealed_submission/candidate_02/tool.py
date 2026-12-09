"""candidate_02 - Lift2 grasp-candidate order by explicit quaternion rotation.

Method
------
Each aligned pair ``i`` of the recorded public ``lift2.sample_grasp_pose@1``
return contributes the world XYZW quaternion of ``grasp_poses[i]`` (coordinate
ref ``lift2_tcp``, reference point ``gripper_center``, metres).  The quaternion
is first normalized explicitly (``math.hypot``) and then the TCP approach axis
``R[:, 0]`` is obtained by rotating the local tool axis ``(1, 0, 0)`` with the
quaternion sandwich product ``v' = v + 2*w*(u x v) + 2*(u x (u x v))`` for
``u = (x, y, z)``, which gives

    R[:, 0] = (1 - 2*(y^2 + z^2), 2*(x*y + w*z), 2*(x*z - w*y))

and hence the world-frame "down" cosine of the approach axis

    down_i = -(R[:, 0])_z = 2 * (w*y - x*z)

(the same rotation is used for the jaw axis ``+Y``:
``(R[:, 1])_z = 2*(y*z + w*x)``).

Ordering keys, applied in this order:

1. ``down_i`` descending - exact primary key, a straight top-down approach
   (``down = 1``) is preferred over any tilted side approach;
2. ``|jaw_z|`` ascending - among equally vertical approaches prefer the ones
   whose jaw opening direction ``+Y`` is closer to horizontal, i.e. the fingers
   close across a vertical surface instead of driving vertically;
3. grasp-point world ``z`` descending - among those, prefer the higher closing
   pose (more fingertip clearance from the support surface);
4. the top-down standoff ``pregrasp_z - grasp_z`` descending - prefer the pair
   with more room above the cup before closing;
5. recorded candidate index ascending (deterministic final tie-break).

Keys 2-4 are secondary hypotheses that only apply to near-exact ties in key 1,
so they can never replace a more vertical approach with a less vertical one.
The ranking uses public sampler geometry only (no cup pose, no scene truth, no
previous execution outcome, no re-sampling).
"""

import math

_TIE_DECIMALS = 9


def _read_field(inputs, name):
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


def _pose(row):
    """[x, y, z, qx, qy, qz, qw] as floats, or None when unusable."""
    try:
        values = list(row)
    except TypeError:
        return None
    if len(values) < 7:
        return None
    out = []
    for item in values[:7]:
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _unit(quat_xyzw):
    qx, qy, qz, qw = quat_xyzw
    norm = math.hypot(qx, qy, qz, qw)
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    return (qx / norm, qy / norm, qz / norm, qw / norm)


def _approach_and_jaw(quat_xyzw):
    """((R[:,0])_z, (R[:,1])_z) of the TCP rotation, or None for a degenerate quaternion."""
    unit = _unit(quat_xyzw)
    if unit is None:
        return None
    qx, qy, qz, qw = unit
    approach_z = 2.0 * (qx * qz - qw * qy)
    jaw_z = 2.0 * (qy * qz + qw * qx)
    if not (math.isfinite(approach_z) and math.isfinite(jaw_z)):
        return None
    return (approach_z, jaw_z)


def _clamp(value):
    return max(-1.0, min(1.0, value))


def run(inputs):
    """Return {"ranked_indices": [...]} - descending top-down preference order."""
    pregrasp_rows = _rows(_read_field(inputs, "pregrasp_poses"))
    grasp_rows = _rows(_read_field(inputs, "grasp_poses"))
    count = min(len(pregrasp_rows), len(grasp_rows))
    if count <= 0:
        return {"ranked_indices": []}

    entries = []
    for index in range(count):
        grasp = _pose(grasp_rows[index])
        pregrasp = _pose(pregrasp_rows[index])
        axes = None if grasp is None else _approach_and_jaw(grasp[3:7])
        if axes is None:
            entries.append(((1, 0.0, 0.0, 0.0, 0.0, index), index))
            continue
        approach_z, jaw_z = axes
        down = _clamp(-approach_z)
        grasp_z = 0.0 if grasp is None else grasp[2]
        standoff_z = 0.0
        if pregrasp is not None and grasp is not None:
            standoff_z = pregrasp[2] - grasp[2]
            if not math.isfinite(standoff_z):
                standoff_z = 0.0
        key = (0,
               -round(down, _TIE_DECIMALS),
               round(abs(jaw_z), _TIE_DECIMALS),
               -round(grasp_z, _TIE_DECIMALS),
               -round(standoff_z, _TIE_DECIMALS),
               index)
        entries.append((key, index))

    entries.sort(key=lambda item: item[0])
    return {"ranked_indices": [index for _key, index in entries]}
