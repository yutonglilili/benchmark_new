"""Candidate 01 - scalar (pure-Python) grasp-attempt table builder.

Recovers, for one recorded lift2.sample_grasp_pose observation, per-candidate
Lift2 TCP approach axes (+X of the reported XYZW grasp quaternion in the world
frame), re-derives the pregrasp pose with the documented standoff relation
p_pregrasp = p_grasp - distance_m * R[:, 0], reports the measured standoff, the
residual against the recorded pregrasp, the quaternion norm defect, decides
per-candidate admissibility from the declared downward-approach criterion and
selects the lowest admissible recorded index.

Pure scalar arithmetic (math only): the rotation matrix column is expanded
explicitly from the normalised quaternion, so no array library is required.
"""

from __future__ import annotations

import math

# Declared admissibility threshold on the downward cosine (approach axis vs -Z).
ADMISSIBILITY_COSINE = 0.62


class InputDataError(ValueError):
    """Raised for malformed / non-finite / zero-length input data."""


def _num(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputDataError("%s must be a number, got %r" % (what, type(value).__name__))
    out = float(value)
    if not math.isfinite(out):
        raise InputDataError("%s must be finite, got %r" % (what, out))
    return out


def _vec(raw, size, what):
    if isinstance(raw, (str, bytes)) or not isinstance(raw, (list, tuple)):
        raise InputDataError("%s must be a sequence of %d numbers" % (what, size))
    if len(raw) != size:
        raise InputDataError("%s must have %d entries, got %d" % (what, size, len(raw)))
    return [_num(v, "%s[%d]" % (what, i)) for i, v in enumerate(raw)]


def _unit_quaternion(raw, what):
    """Return (x, y, z, w) normalised plus |norm - 1| of the recorded value."""
    x, y, z, w = _vec(raw, 4, what)
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm <= 0.0 or not math.isfinite(norm):
        raise InputDataError("%s has zero or non-finite length; a zero quaternion is a data error" % what)
    norm_error = abs(norm - 1.0)
    return (x / norm, y / norm, z / norm, w / norm), norm_error


def _approach_axis(unit_quat):
    """First column R[:, 0] of the rotation matrix of the unit quaternion (xyzw)."""
    x, y, z, w = unit_quat
    # R maps TCP-local vectors to world; column 0 is the image of local +X (approach).
    ax = 1.0 - 2.0 * (y * y + z * z)
    ay = 2.0 * (x * y + z * w)
    az = 2.0 * (x * z - y * w)
    norm = math.sqrt(ax * ax + ay * ay + az * az)
    if norm <= 0.0 or not math.isfinite(norm):
        raise InputDataError("degenerate rotation matrix column; cannot recover an approach axis")
    return (ax / norm, ay / norm, az / norm)


def _clip(value, low, high):
    return low if value < low else (high if value > high else value)


def _distance(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def run(inputs):
    if not isinstance(inputs, dict):
        raise InputDataError("inputs must be a mapping")

    object_name = inputs.get("object_name")
    if not isinstance(object_name, str) or not object_name:
        raise InputDataError("object_name must be a non-empty string")

    standoff_m = _num(inputs.get("standoff_m"), "standoff_m")
    if standoff_m <= 0.0:
        raise InputDataError("standoff_m must be strictly positive")

    candidates = inputs.get("candidates")
    if candidates is None or isinstance(candidates, (str, bytes)) or not isinstance(candidates, (list, tuple)):
        raise InputDataError("candidates must be a list of candidate records")

    if len(candidates) == 0:
        return {
            "status": "no_candidates",
            "reason": (
                "sample_grasp_pose returned no candidate pose for '%s' (low-score detection); "
                "re-localize the object and resample, nothing is executed" % object_name
            ),
        }

    records = []
    selected_index = None

    for position, candidate in enumerate(candidates):
        if not isinstance(candidate, dict):
            raise InputDataError("candidate %d must be an object" % position)

        raw_index = candidate.get("index", position)
        if isinstance(raw_index, bool) or not isinstance(raw_index, int):
            raise InputDataError("candidate %d index must be an integer" % position)

        what = "candidates[%d]" % position
        pregrasp_pos = _vec(candidate.get("pregrasp_position_world"), 3, what + ".pregrasp_position_world")
        grasp_pos = _vec(candidate.get("grasp_position_world"), 3, what + ".grasp_position_world")
        pregrasp_quat = _vec(candidate.get("pregrasp_quaternion_xyzw"), 4, what + ".pregrasp_quaternion_xyzw")
        unit_quat, norm_error = _unit_quaternion(
            candidate.get("grasp_quaternion_xyzw"), what + ".grasp_quaternion_xyzw"
        )

        axis = _approach_axis(unit_quat)
        downward_cosine = _clip(-axis[2], -1.0, 1.0)

        recomputed = [
            grasp_pos[0] - standoff_m * axis[0],
            grasp_pos[1] - standoff_m * axis[1],
            grasp_pos[2] - standoff_m * axis[2],
        ]
        standoff_distance = _distance(grasp_pos, pregrasp_pos)
        residual = _distance(pregrasp_pos, recomputed)
        admissible = bool(downward_cosine >= ADMISSIBILITY_COSINE)

        if admissible and (selected_index is None or raw_index < selected_index):
            selected_index = raw_index

        records.append(
            {
                "index": int(raw_index),
                "approach_axis_world": [axis[0], axis[1], axis[2]],
                "downward_cosine": downward_cosine,
                "standoff_distance_m": standoff_distance,
                "pregrasp_residual_m": residual,
                "recomputed_pregrasp_position_world": recomputed,
                "pregrasp_quaternion_xyzw": [
                    pregrasp_quat[0],
                    pregrasp_quat[1],
                    pregrasp_quat[2],
                    pregrasp_quat[3],
                ],
                "quaternion_norm_error": norm_error,
                "admissible": admissible,
            }
        )

    return {
        "status": "planned",
        "candidate_count": len(records),
        "selected_index": selected_index,
        "candidates": records,
    }
