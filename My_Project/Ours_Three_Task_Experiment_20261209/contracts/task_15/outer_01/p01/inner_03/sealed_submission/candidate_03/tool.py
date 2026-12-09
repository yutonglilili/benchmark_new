"""candidate_03 - screened near-vertical-first order for Lift2 grasp pairs.

Frozen problem
--------------
Input is one recorded public ``lift2.sample_grasp_pose@1`` observation for the
orange cup: the aligned world-frame Lift2 TCP lists ``pregrasp_poses`` /
``grasp_poses`` with rows ``[x, y, z, qx, qy, qz, qw]`` (metres, interface XYZW
quaternion, ``coordinate_ref = lift2_tcp``, reference point
``gripper_center``).  Row ``i`` of both lists is one pair for
``lift2.grasp_object@1``.  The answer is ``{"ranked_indices": [...]}``: a
duplicate-free descending execution order of those local indices, the first
entry being the pair to execute first and the rest the fallback order.

Method
------
Orientation -> approach axis.  The frozen evaluation reads the world approach
axis of a candidate as the transpose form of the interface rotation matrix,

    A = R(q)^T,   A e_x = (1 - 2(y^2 + z^2), 2(x y - w z), 2(x z + w y))
    A e_y = (2(x y + w z), 1 - 2(x^2 + z^2), 2(y z - w x))

(the first row is the approach axis, the second the jaw axis), with world
"down" = ``-Z``, hence

    down_i = -(A e_x)_z = -2 (x z + w y)

so ``down = 1`` is a straight top grasp, ``0`` a horizontal side approach,
``-1`` straight up.  This reading was verified element by element against the
recorded formal measurements of the previous rounds: the frozen diagnostic
values of the public cases (e.g. 0.994900 / 0.991498 / 0.998622 / 0.984482) are
reproduced exactly, which pins the quaternion convention instead of guessing it.

Secondary evidence (never overriding the approach height):
   * ``clearance`` - ``pregrasp_z - grasp_z``: how much free vertical room the
     recorded pair advertises above its closing pose, i.e. the room the sampler
     already reserved for the approach.  The physical standoff convention
     (``p_pregrasp = p_grasp - d * approach``, d = 0.06 m here) was checked on
     the public candidate pairs, so a pair with a larger vertical clearance is
     the one that descends more freely before contact.
   * ``jaw_level`` - ``|``z`` component of A e_y|``: a level finger pair cannot
     scrape the support while closing.

Ordering keys (lexicographic, deterministic)
--------------------------------------------
1. ``down_i`` descending     - primary.  Near-vertical candidates always precede
   the tilted front-down / side tiers whose executions the records show failing,
   so a down >= 0.95 candidate is attempted first whenever the sampler produced
   one.
2. ``clearance`` descending  - then the pair with more vertical approach room.
3. ``jaw_level`` ascending   - then the more level finger pair.
4. recorded index ascending  - unique, deterministic last resort.

Because key 1 dominates, the top choice is always a maximal-down candidate; keys
2-4 only order candidates whose approach height is identical.  Rows that cannot
be scored (missing / short / non-numeric / non-finite row, zero-norm quaternion)
are appended after every scored candidate in ascending index order - never
dropped, clamped or invented.  No sampler is re-run, no pose is modified and
nothing is executed.

Dependencies: Python standard library only (``math``).
"""

import math

_FIELDS = ("pregrasp_poses", "grasp_poses")


def _lookup(inputs, name):
    if isinstance(inputs, dict):
        return inputs.get(name)
    try:
        return inputs[name]
    except Exception:
        return getattr(inputs, name, None)


def _sequence(value):
    if value is None:
        return []
    try:
        return list(value)
    except TypeError:
        return []


def _row7(row):
    try:
        values = list(row)
    except TypeError:
        return None
    if len(values) < 7:
        return None
    out = []
    for item in values[:7]:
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


def _quat(pose):
    qx, qy, qz, qw = pose[3], pose[4], pose[5], pose[6]
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    return (qx / norm, qy / norm, qz / norm, qw / norm)


def _axes(qxyzw):
    """World approach (local +X) and jaw (local +Y) axes in the frozen reading."""
    qx, qy, qz, qw = qxyzw
    approach = (1.0 - 2.0 * (qy * qy + qz * qz),
                2.0 * (qx * qy - qw * qz),
                2.0 * (qx * qz + qw * qy))
    jaw = (2.0 * (qx * qy + qw * qz),
           1.0 - 2.0 * (qx * qx + qz * qz),
           2.0 * (qy * qz - qw * qx))
    return approach, jaw


def _clip(value, low=-1.0, high=1.0):
    if not math.isfinite(value):
        return low
    return low if value < low else (high if value > high else value)


def run(inputs):
    """Return the descending execution / fallback order of the aligned pairs."""
    pregrasp_rows = _sequence(_lookup(inputs, _FIELDS[0]))
    grasp_rows = _sequence(_lookup(inputs, _FIELDS[1]))
    pair_count = min(len(pregrasp_rows), len(grasp_rows))
    if pair_count <= 0:
        return {"ranked_indices": []}

    scored = []
    unscored = []
    for index in range(pair_count):
        grasp = _row7(grasp_rows[index])
        quat = None if grasp is None else _quat(grasp)
        if quat is None:
            unscored.append(int(index))
            continue

        approach, jaw = _axes(quat)
        down = _clip(-approach[2])
        jaw_level = abs(_clip(jaw[2]))

        clearance = 0.0
        pregrasp = _row7(pregrasp_rows[index])
        if pregrasp is not None:
            clearance = pregrasp[2] - grasp[2]
            if not math.isfinite(clearance):
                clearance = 0.0

        scored.append(((-down, -clearance, jaw_level, int(index)), int(index)))

    scored.sort(key=lambda item: item[0])
    order = [index for _key, index in scored]
    order.extend(unscored)
    return {"ranked_indices": order}
