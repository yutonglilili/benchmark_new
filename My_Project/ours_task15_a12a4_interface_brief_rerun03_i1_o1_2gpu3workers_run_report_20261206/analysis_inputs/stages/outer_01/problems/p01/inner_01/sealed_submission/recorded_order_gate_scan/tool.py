"""Grasp decision by recorded-order scan over physically gated proposals.

One recorded lift2.sample_grasp_pose proposal bundle comes in (world frame,
metres, xyzw quaternions); exactly one candidate index goes out, and the
emitted grasp/pregrasp poses are that candidate's recorded values copied
verbatim (no averaging, no re-derivation, no fabricated geometry).

Gate model (from the frozen measurement contract):
  * pregrasp standoff  ||grasp - pregrasp|| must match pregrasp_distance_m
    within 2 mm,
  * approach tilt must be at most 35 deg from straight down, where the
    physical Lift2 TCP approach axis is the first rotation-matrix column
    +X of the grasp quaternion (the recorded face_down_quat() convention
    maps TCP +X to world -Z).

Selection: keep the recorded proposal order (learned GraspNet proposals come
first, geometric templates after) and take the first candidate that passes
both gates.  When nothing passes, emit the least-bad recorded index instead of
omitting the decision, so the critic can report a not-ready score.
"""

import math

_TILT_GATE_DEG = 35.0
_STANDOFF_GATE_MM = 2.0


def _vector(value, length, label):
    out = []
    for item in list(value):
        out.append(float(item))
    if len(out) != length:
        raise ValueError("recorded %s must have %d components" % (label, length))
    if not all(math.isfinite(v) for v in out):
        raise ValueError("recorded %s has a non-finite component" % label)
    return out


def _unit_quaternion(q):
    norm = math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3])
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [c / norm for c in q]


def _approach_axis(quaternion_xyzw):
    """First column of R(q): the Lift2 TCP +X (approach) axis in world frame."""
    unit = _unit_quaternion(quaternion_xyzw)
    if unit is None:
        return None
    x, y, z, w = unit
    return [1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + z * w),
            2.0 * (x * z - y * w)]


def _tilt_deg(quaternion_xyzw):
    """Angle between the approach axis and world -Z; None for a zero quaternion."""
    axis = _approach_axis(quaternion_xyzw)
    if axis is None:
        return None
    norm = math.sqrt(axis[0] ** 2 + axis[1] ** 2 + axis[2] ** 2)
    if norm <= 0.0:
        return None
    cosine = -axis[2] / norm
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def _distance(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _pose(position, quaternion):
    return {"position_world": [float(c) for c in position],
            "quaternion_xyzw": [float(c) for c in quaternion]}


def run(inputs):
    candidates = list(inputs["candidates"])
    if not candidates:
        raise ValueError("recorded sample_grasp_pose bundle has no proposals")
    standoff_ref = float(inputs["pregrasp_distance_m"])

    rows = []
    for index, candidate in enumerate(candidates):
        grasp_position = _vector(candidate["grasp_position_world"], 3, "grasp position")
        pregrasp_position = _vector(candidate["pregrasp_position_world"], 3, "pregrasp position")
        grasp_quaternion = _vector(candidate["grasp_quaternion_xyzw"], 4, "grasp quaternion")
        pregrasp_quaternion = _vector(candidate["pregrasp_quaternion_xyzw"], 4, "pregrasp quaternion")
        tilt = _tilt_deg(grasp_quaternion)
        standoff_mm = 1000.0 * abs(_distance(grasp_position, pregrasp_position) - standoff_ref)
        feasible = (tilt is not None and tilt <= _TILT_GATE_DEG
                    and standoff_mm <= _STANDOFF_GATE_MM)
        if tilt is None:
            violation = 1.0 + standoff_mm / _STANDOFF_GATE_MM
        else:
            violation = (max(0.0, tilt - _TILT_GATE_DEG) / _TILT_GATE_DEG
                         + max(0.0, standoff_mm - _STANDOFF_GATE_MM) / _STANDOFF_GATE_MM)
        rows.append({"index": index, "feasible": feasible, "violation": violation,
                     "grasp_position": grasp_position,
                     "pregrasp_position": pregrasp_position,
                     "grasp_quaternion": grasp_quaternion,
                     "pregrasp_quaternion": pregrasp_quaternion})

    chosen = None
    for row in rows:                     # recorded order: first feasible wins
        if row["feasible"]:
            chosen = row
            break
    if chosen is None:                   # least-bad recorded index, never reject
        chosen = min(rows, key=lambda r: (r["violation"], r["index"]))

    return {
        "selected_index": int(chosen["index"]),
        "grasp_pose": _pose(chosen["grasp_position"], chosen["grasp_quaternion"]),
        "pregrasp_pose": _pose(chosen["pregrasp_position"], chosen["pregrasp_quaternion"]),
    }
