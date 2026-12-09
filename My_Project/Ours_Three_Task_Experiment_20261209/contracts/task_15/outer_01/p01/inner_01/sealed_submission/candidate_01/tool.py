"""candidate_01 - Lift2 grasp-candidate order by closed-form approach descent.

Method
------
Input is one recorded public ``lift2.sample_grasp_pose@1`` return: two aligned
lists of world-frame Lift2 TCP poses ``[x, y, z, qx, qy, qz, qw]`` (metres,
xyzw quaternion, coordinate_ref ``lift2_tcp``, reference point
``gripper_center``).  For candidate index ``i`` the grasp quaternion defines the
TCP rotation ``R``; the TCP approach (tool) axis is ``R[:, 0]`` and the world
"down" direction is ``-Z``, therefore

    down_i = -(R(q_i)[:, 0])_z

with, for a quaternion ``(x, y, z, w)`` and ``s = x^2 + y^2 + z^2 + w^2``,

    (R[:, 0])_z = 2 * (x*z - y*w) / s
    down_i      = -2 * (x*z - y*w) / s

The right-hand form is the homogeneous closed form used here: the quaternion is
never normalized explicitly because the rotation-matrix element and ``s`` are
both quadratic in the components, so a non-unit quaternion gives the same
cosine.  ``down_i = 1`` is a straight top-down approach, ``0`` a horizontal side
approach, ``-1`` an upward approach.

The returned order is the exact descending order of ``down_i`` over the aligned
pairs, so ``ranked_indices[0]`` is the most nearly vertical approach present in
the recorded sampler output and the remaining entries are the execution
fallbacks.  Exact ties (``|down_a - down_b| <= 1e-12``) are resolved by the
recorded candidate order, lower index first.  No other quantity is consulted.

Only public sampler geometry is used: no cup pose, no scene truth, no previous
execution outcome and no fixture model.  The sampler is never re-run.
"""

import math

_TIE_DECIMALS = 9  # down-components closer than ~1e-9 are treated as tied
_FIELDS = ("pregrasp_poses", "grasp_poses")


def _read_field(inputs, name):
    """Read one required field from a mapping or a plain object container."""
    if inputs is None:
        return None
    if isinstance(inputs, dict):
        return inputs.get(name)
    try:
        return inputs[name]
    except Exception:
        return getattr(inputs, name, None)


def _rows(value):
    """List of raw pose rows, or [] when the field is absent / not a sequence."""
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


def _down_component(quat_xyzw):
    """-(R[:, 0])_z for the TCP rotation of an XYZW quaternion, clipped to [-1, 1]."""
    qx, qy, qz, qw = quat_xyzw
    norm_sq = qx * qx + qy * qy + qz * qz + qw * qw
    if norm_sq <= 1e-18:
        return None
    down = -2.0 * (qx * qz - qy * qw) / norm_sq
    if not math.isfinite(down):
        return None
    return max(-1.0, min(1.0, down))


def run(inputs):
    """Return {"ranked_indices": [...]} - descending approach-descent order."""
    pregrasp_rows = _rows(_read_field(inputs, _FIELDS[0]))
    grasp_rows = _rows(_read_field(inputs, _FIELDS[1]))
    # A consumer pair needs both halves; an empty list means the sampler returned
    # no candidates for that view, so there is nothing to order.
    count = min(len(pregrasp_rows), len(grasp_rows))
    if count <= 0:
        return {"ranked_indices": []}

    scored = []
    for index in range(count):
        grasp = _pose(grasp_rows[index])
        down = None if grasp is None else _down_component(grasp[3:7])
        if down is None:
            # Unusable quaternion: kept as a last-resort fallback entry only.
            scored.append((1, 0.0, index))
        else:
            scored.append((0, -down, index))

    scored.sort(key=_order_key)
    return {"ranked_indices": [entry[2] for entry in scored]}


def _order_key(entry):
    """Group valid candidates first (descending down), then malformed ones by index."""
    bad, negative_down, index = entry
    if bad:
        return (1, 0.0, index)
    # Rounding to _TIE_DECIMALS groups approaches that differ only by float
    # noise, so equal approaches fall back to the recorded candidate order.
    return (0, round(negative_down, _TIE_DECIMALS), index)
