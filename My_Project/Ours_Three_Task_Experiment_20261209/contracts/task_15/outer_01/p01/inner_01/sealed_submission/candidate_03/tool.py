"""candidate_03 - Robust Lift2 grasp-candidate order from the TCP rotation matrix.

Method
------
Staged implementation over the aligned public ``lift2.sample_grasp_pose@1``
pairs (world XYZW quaternion, coordinate_ref ``lift2_tcp``, reference point
``gripper_center``, metres):

1. *Validation.* Each row must supply at least seven finite numbers; extra
   trailing entries are ignored.  Rows that fail validation stay in the result
   as last-resort fallbacks (a permutation of ``0..n-1`` is always returned) but
   can never precede a scored candidate.
2. *Canonicalization.* The quaternion is sign-canonicalized (``w >= 0``, which
   leaves the rotation unchanged), then normalized with ``math.hypot``.  If the
   grasp quaternion is degenerate (zero norm) the pregrasp quaternion of the
   same pair is used instead - the interface declares pregrasp and grasp to
   share one orientation - and the entry is demoted when that also fails.
3. *Rotation matrix.* ``R`` is built from the canonical quaternion (NumPy when
   importable, otherwise the identical closed form in pure Python) and the
   approach axis is its first column; the score is the world-frame descent

       down_i = dot(R[:, 0], [0, 0, -1]) = -(R[:, 0])_z

   clipped to ``[-1, 1]``, where ``1.0`` is a straight top-down approach and
   ``0.0`` a horizontal side approach.
4. *Order.* Descending ``down_i`` is the exact primary key (rounded to 1e-9 so
   float noise cannot reorder genuinely equal approaches).  Ties are broken by
   the vertical standoff ``pregrasp_z - grasp_z`` (descending: more room above
   the cup before closing), then the |jaw_z| component of the jaw axis ``+Y``
   (ascending: jaws closer to horizontal), then the recorded index.
5. *Determinism.* No randomness, no re-sampling, no cup pose, scene truth or
   previous execution outcome is read; the output depends only on the input
   pose lists.
"""

import math

_TIE_DECIMALS = 9

try:  # NumPy is part of the deployed image; the pure-Python path is identical.
    import numpy as _np
except Exception:  # pragma: no cover - exercised only without NumPy
    _np = None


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


def _numbers(row, needed):
    """First ``needed`` entries of one row as finite floats, or None."""
    if row is None:
        return None
    try:
        values = list(row)
    except TypeError:
        return None
    if len(values) < needed:
        return None
    out = []
    for item in values[:needed]:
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


def _canonical_unit(quat_xyzw):
    """Sign-canonical unit quaternion, or None when the norm is degenerate."""
    qx, qy, qz, qw = quat_xyzw
    norm = math.hypot(qx, qy, qz, qw)
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    if qw < 0.0:
        return (-qx / norm, -qy / norm, -qz / norm, -qw / norm)
    return (qx / norm, qy / norm, qz / norm, qw / norm)


def _approach_axis(unit_xyzw):
    """First column of the TCP rotation matrix R for a canonical unit quaternion."""
    qx, qy, qz, qw = unit_xyzw
    if _np is not None:
        q = _np.array([qw, qx, qy, qz], dtype=float)
        q = q / _np.linalg.norm(q)
        w, x, y, z = (float(v) for v in q)
        rot = _np.array([
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
            [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
            [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
        ], dtype=float)
        column = rot[:, 0]
        return float(column[0]), float(column[1]), float(column[2])
    return (1.0 - 2.0 * (qy * qy + qz * qz),
            2.0 * (qx * qy + qw * qz),
            2.0 * (qx * qz - qw * qy))


def _clamp(value):
    result = max(-1.0, min(1.0, value))
    return 0.0 if result == 0.0 else result  # normalise -0.0


def run(inputs):
    """Return {"ranked_indices": [...]} - descending approach-descent order."""
    pregrasp_rows = _rows(_read_field(inputs, "pregrasp_poses"))
    grasp_rows = _rows(_read_field(inputs, "grasp_poses"))
    count = min(len(pregrasp_rows), len(grasp_rows))
    if count <= 0:
        # No aligned sampler pairs: the consumer has nothing it could execute.
        return {"ranked_indices": []}

    entries = []
    for index in range(count):
        grasp = _numbers(grasp_rows[index], 7)
        pregrasp = _numbers(pregrasp_rows[index], 7)

        unit = None
        if grasp is not None:
            unit = _canonical_unit(grasp[3:7])
        if unit is None and pregrasp is not None:
            # Interface contract: pregrasp and grasp share one orientation.
            unit = _canonical_unit(pregrasp[3:7])
        if unit is None:
            entries.append(((1, 0.0, 0.0, 0.0, index), index))
            continue

        axis = _approach_axis(unit)
        down = _clamp(-axis[2])
        jaw_z = abs(_clamp(axis[1]))

        standoff_z = 0.0
        if pregrasp is not None and grasp is not None:
            gap = pregrasp[2] - grasp[2]
            if math.isfinite(gap):
                standoff_z = gap

        key = (0,
               -round(down, _TIE_DECIMALS),
               -round(standoff_z, _TIE_DECIMALS),
               round(jaw_z, _TIE_DECIMALS),
               index)
        entries.append((key, index))

    entries.sort(key=lambda item: item[0])
    return {"ranked_indices": [index for _key, index in entries]}
