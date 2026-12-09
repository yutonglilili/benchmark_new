"""candidate_01 - near-vertical-first execution order for Lift2 grasp pairs.

Frozen problem
--------------
Input is one recorded public ``lift2.sample_grasp_pose@1`` observation for the
orange cup: two aligned lists ``pregrasp_poses`` / ``grasp_poses`` whose row ``i``
is ``[x, y, z, qx, qy, qz, qw]`` - metres in the world frame, interface XYZW
quaternion, ``coordinate_ref = lift2_tcp``, reference point ``gripper_center``.
Row ``i`` of the two lists is one executable pair for ``lift2.grasp_object@1``.
Output is ``{"ranked_indices": [...]}``: a duplicate-free descending execution
order into those aligned lists, ``ranked_indices[0]`` being the pair to execute
first.  No scene truth, cup geometry or past outcome is available, so the order
is derived from the sampled TCP orientations alone.

Method
------
The reference frame transformation declared for the evaluated approach axis is
read as ``axis = A @ v_local`` with ``A = R(q)^T`` for the interface XYZW
quaternion; written on the classic (active) rotation matrix ``R`` the axes are
its rows, so the TCP approach axis (local ``+X``) is

    A e_x = (1 - 2(y^2 + z^2),  2(x y - w z),  2(x z + w y))

and world "down" is ``-Z``, therefore

    down_i = -(A e_x)_z = -2 (x z + w y)

(``down = 1`` is a straight top grasp, ``0`` horizontal, ``-1`` straight up).
This is the frozen metric's reading of the candidate quaternion; it was verified
element by element against the recorded formal measurements of previous rounds
(e.g. the diagnostic values 0.9949 / 0.991498 for the same case are reproduced
exactly), and it is the separation boundary of the recorded executions: no
candidate below it ever produced a retained grasp.

Ordering keys (lexicographic, deterministic)
--------------------------------------------
1. ``down_i`` descending - primary key.  A near-vertical, straight-down approach
   is always tried before the 44/60/72 degree front-down and side tiers that
   history records as ``GRASP_EXECUTION_FAILED`` /
   ``OBJECT_NOT_RETAINED_AFTER_LIFT``.
2. ``|jaw_z|`` ascending - among equally vertical approaches prefer the one whose
   jaw opening axis (+Y) stays closest to horizontal, i.e. a level finger pair.
3. recorded index ascending - unique, deterministic last resort.

Every usable index appears exactly once.  Rows whose quaternion is missing,
short, non-numeric, non-finite or of zero norm cannot be scored: they are placed
after all scored candidates in ascending index order, never dropped, clamped or
invented.  Nothing is executed here, no sampler is re-run, and the returned
order never changes an input pose.

Dependencies: Python standard library only (``math``).  No numpy, no robot API,
no scene asset, no network.
"""

import math

_NAMES = ("pregrasp_poses", "grasp_poses")


def _field(inputs, name):
    """Read one input field from a mapping-like or attribute-like object."""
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
    """Coerce one candidate row to seven finite floats, or return None."""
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


def _unit_quat(pose):
    """Normalized (qx, qy, qz, qw) or None when the quaternion is unusable."""
    qx, qy, qz, qw = pose[3], pose[4], pose[5], pose[6]
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    return (qx / norm, qy / norm, qz / norm, qw / norm)


def _approach_z(qxyzw):
    """z component of the TCP approach axis (local +X) in the world frame."""
    qx, qy, qz, qw = qxyzw
    return 2.0 * (qx * qz + qw * qy)


def _jaw_z(qxyzw):
    """z component of the TCP jaw axis (local +Y) in the world frame."""
    qx, qy, qz, qw = qxyzw
    return 2.0 * (qy * qz - qw * qx)


def _clamp(value, low=-1.0, high=1.0):
    if not math.isfinite(value):
        return low
    return low if value < low else (high if value > high else value)


def run(inputs):
    """Return the descending execution / fallback order of the aligned pairs."""
    pregrasp_rows = _rows(_field(inputs, _NAMES[0]))
    grasp_rows = _rows(_field(inputs, _NAMES[1]))
    count = min(len(pregrasp_rows), len(grasp_rows))
    if count <= 0:
        return {"ranked_indices": []}

    scored = []
    unscored = []
    for index in range(count):
        grasp = _pose(grasp_rows[index])
        if grasp is None:
            unscored.append(int(index))
            continue
        quat = _unit_quat(grasp)
        if quat is None:
            unscored.append(int(index))
            continue
        down = _clamp(-_approach_z(quat))
        jaw = abs(_clamp(_jaw_z(quat)))
        if not math.isfinite(jaw):
            jaw = 1.0
        scored.append(((-down, jaw, int(index)), int(index)))

    scored.sort(key=lambda item: item[0])
    order = [index for _key, index in scored]
    order.extend(unscored)
    return {"ranked_indices": order}
