"""Grasp decision by maximising the worst-case gate margin (maximin slack).

Input is one recorded lift2.sample_grasp_pose proposal bundle (world frame,
metres, xyzw).  Output is one candidate index plus that candidate's recorded
grasp/pregrasp poses copied verbatim.

Instead of a first-match scan, every proposal is scored by how much room it
keeps inside the frozen gates:

  slack_tilt     = (35 deg - approach_tilt_deg) / 35 deg
  slack_standoff = (2 mm - |standoff - pregrasp_distance_m| in mm) / 2 mm
  worst_slack    = min(slack_tilt, slack_standoff)

and the candidate with the largest worst_slack is chosen, so a small modelling
error in the gate model cannot flip the decision from ready to not-ready.  The
approach axis is the Lift2 TCP +X axis (first rotation-matrix column), i.e. the
axis face_down_quat() aligns with world -Z.  Ties fall back to the smallest
approach tilt, then to the lowest recorded index, which keeps the decision
deterministic and inside the recorded proposal list.  If no proposal keeps a
positive worst-case slack, the largest-slack (least-bad) recorded index is
still emitted; the tool never invents a pose and never refuses to decide.
"""

import math

TILT_LIMIT_DEG = 35.0
STANDOFF_LIMIT_MM = 2.0


def _read(values, count):
    numbers = [float(v) for v in list(values)]
    if len(numbers) != count:
        raise ValueError("recorded value does not have %d components" % count)
    for number in numbers:
        if not math.isfinite(number):
            raise ValueError("recorded value has a non-finite component")
    return numbers


def _rotation_first_column(quaternion):
    """Unit-normalised quaternion (xyzw) -> first column of its rotation."""
    x, y, z, w = quaternion
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    return (1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + z * w),
            2.0 * (x * z - y * w))


def _tilt(quaternion):
    column = _rotation_first_column(quaternion)
    if column is None:
        return float("inf")
    length = math.sqrt(column[0] ** 2 + column[1] ** 2 + column[2] ** 2)
    if length <= 0.0:
        return float("inf")
    return math.degrees(math.acos(max(-1.0, min(1.0, -column[2] / length))))


def _standoff_error_mm(grasp, pregrasp, reference):
    gap = math.sqrt((grasp[0] - pregrasp[0]) ** 2
                    + (grasp[1] - pregrasp[1]) ** 2
                    + (grasp[2] - pregrasp[2]) ** 2)
    return 1000.0 * abs(gap - reference)


def _slacks(tilt, standoff_mm):
    tilt_slack = (TILT_LIMIT_DEG - tilt) / TILT_LIMIT_DEG
    standoff_slack = (STANDOFF_LIMIT_MM - standoff_mm) / STANDOFF_LIMIT_MM
    if not math.isfinite(tilt_slack):
        tilt_slack = -1.0e6
    if not math.isfinite(standoff_slack):
        standoff_slack = -1.0e6
    return tilt_slack, standoff_slack, min(tilt_slack, standoff_slack)


def run(inputs):
    proposals = list(inputs["candidates"])
    if not proposals:
        raise ValueError("recorded sample_grasp_pose bundle has no proposals")
    reference = float(inputs["pregrasp_distance_m"])

    best = None
    for index, proposal in enumerate(proposals):
        grasp_position = _read(proposal["grasp_position_world"], 3)
        pregrasp_position = _read(proposal["pregrasp_position_world"], 3)
        grasp_quaternion = _read(proposal["grasp_quaternion_xyzw"], 4)
        pregrasp_quaternion = _read(proposal["pregrasp_quaternion_xyzw"], 4)
        tilt = _tilt(grasp_quaternion)
        standoff_mm = _standoff_error_mm(grasp_position, pregrasp_position, reference)
        tilt_slack, standoff_slack, worst_slack = _slacks(tilt, standoff_mm)
        key = (-worst_slack, -min(tilt_slack, 1.0e6), tilt, standoff_mm, index)
        record = {
            "key": key,
            "index": index,
            "grasp_position": grasp_position,
            "pregrasp_position": pregrasp_position,
            "grasp_quaternion": grasp_quaternion,
            "pregrasp_quaternion": pregrasp_quaternion,
        }
        if best is None or record["key"] < best["key"]:
            best = record

    return {
        "selected_index": int(best["index"]),
        "grasp_pose": {"position_world": [float(c) for c in best["grasp_position"]],
                       "quaternion_xyzw": [float(c) for c in best["grasp_quaternion"]]},
        "pregrasp_pose": {"position_world": [float(c) for c in best["pregrasp_position"]],
                          "quaternion_xyzw": [float(c) for c in best["pregrasp_quaternion"]]},
    }
