"""Failure-class-conditioned corrective grasp retry for the Lift2 TCP.

Decision problem: given the public record of one failed ``lift2.grasp_object``
attempt (the attempted TCP pregrasp/grasp pose pair in the ``lift2_tcp`` world
frame, the returned ``failure_code``/``failure_phase`` and the returned
``pregrasp_reached``/``grasp_reached``/``contact_at_grasp``/``object_retained``
facts) return one corrective retry TCP grasp pose, its pregrasp pose, a
``correction_kind`` and a ``reason``.

Method (this candidate): a bounded, typed *correction bank* with
generate-and-test selection.

  1. The recorded failure is classified from its phase flags into one of
     planning-before-pregrasp, grasp-execution-after-pregrasp,
     post-lift retention loss, reached-grasp-without-contact, or unrecognised.
  2. Only the correction kinds that are admissible for that class are
     enumerated (planning -> approach-direction change / standoff;
     grasp execution -> grasp-point / orientation change; retention loss ->
     jaw alignment / contact depth).
  3. For every kind the bank holds discrete magnitudes on a ladder of the
     declared necessary margins (1.1x .. 3.02x) and both geometric senses of
     the primitive. Each bank entry is instantiated as a concrete rotation of
     the failed TCP frame (Rodrigues about the failed approach axis, about the
     failed binormal, or about a horizontal axis in the vertical plane
     containing the failed approach) plus a grasp-point translation.
  4. Entries are filtered by the declared hard gates (self-consistent frame,
     standoff inside the declared band, material escape from the failed
     attempt, downward cone). The survivor set is ranked lexicographically by
     "is the preferred correction for the recorded class", then by separation
     from the failed pose (capped at the declared 3x margin), then by the
     smallest ladder magnitude, then by enumeration order.

No motion, planning, collision, contact or task-outcome claim is made.
"""

from __future__ import annotations

import math

import numpy as np

_CONE_SAFETY_DEG = 0.5
_TARGET_FACTOR = 3.02
_REQUIRED_FACTOR = 1.10
_ESCAPE_CAP = 3.0
_MARGIN_EPS = 1e-9

_PLANNING = "planning_failure_before_pregrasp"
_GRASP_EXEC = "grasp_execution_failure_after_pregrasp"
_RETENTION = "post_lift_retention_loss"
_UNCONTACTED = "reached_grasp_without_contact"
_UNRECOGNISED = "unrecognised_failure"

# Preferred correction per recorded failure class (documented judgment: the
# frozen metric does not publish which of the two admissible kinds is
# preferred, see card limitations).
_KIND_BY_CLASS = {
    _PLANNING: "tilt_shift",
    _GRASP_EXEC: "roll_about_approach",
    _RETENTION: "roll_about_approach",
    _UNCONTACTED: "roll_about_approach",
    _UNRECOGNISED: "tilt_shift",
}

# Admissible correction kinds per class (contract language:
# "a planning failure before pregrasp requires changing approach direction or
# standoff, a grasp-execution failure after pregrasp requires changing the
# grasp point/orientation, a post-lift retention loss after bilateral contact
# requires changing jaw alignment or contact depth, never the reverse").
_KIND_FAMILY = {
    _PLANNING: ("tilt_shift", "standoff_retreat"),
    _GRASP_EXEC: ("lateral_shift", "roll_about_approach"),
    _RETENTION: ("approach_deepen", "roll_about_approach"),
    # a reached grasp without observed contact is inside both readings, so only
    # the kind that is admissible under either one is offered
    _UNCONTACTED: ("roll_about_approach",),
    _UNRECOGNISED: ("tilt_shift", "roll_about_approach", "standoff_retreat",
                    "lateral_shift", "approach_deepen"),
}

_SENSES = {
    "tilt_shift": (1.0, -1.0),
    "roll_about_approach": (1.0, -1.0),
    "lateral_shift": (1.0, -1.0),
    "approach_deepen": (1.0, -1.0),
    "standoff_retreat": (1.0, -1.0),
}

_FACTORS = (3.02, 2.6, 2.2, 1.8, 1.5, 1.25, 1.1)

_DOWN = np.array([0.0, 0.0, -1.0])

_REQUIRED_KEYS = (
    "failed_grasp_position",
    "failed_grasp_quaternion_xyzw",
    "failed_pregrasp_position",
    "failure_code",
    "failure_phase",
    "pregrasp_reached",
    "grasp_reached",
    "contact_at_grasp",
    "object_retained",
    "target_label",
    "min_orientation_change_deg",
    "min_position_change_m",
    "max_cone_angle_deg",
    "standoff_min_m",
    "standoff_max_m",
)


# --------------------------------------------------------------------------- #
# input handling
# --------------------------------------------------------------------------- #
def _array(value, size, name):
    try:
        arr = np.asarray(value, dtype=float)
    except (TypeError, ValueError) as exc:  # pragma: no cover - defensive
        raise ValueError(name + ": expected a numeric array") from exc
    if arr.shape != (size,):
        raise ValueError(name + ": expected shape (%d,), got %s" % (size, arr.shape))
    if not np.all(np.isfinite(arr)):
        raise ValueError(name + ": expected finite values")
    return arr


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise ValueError(name + ": expected a number")
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(name + ": expected a finite number")
    return out


def _positive(value, name):
    out = _number(value, name)
    if not (out > 0.0):
        raise ValueError(name + ": expected a positive number")
    return out


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(name + ": expected a non-empty string")
    return value


def _flag(value, name):
    if not isinstance(value, (bool, np.bool_)):
        raise ValueError(name + ": expected a bool")
    return bool(value)


def _read_inputs(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("inputs: expected a mapping")
    missing = [key for key in _REQUIRED_KEYS if key not in inputs]
    if missing:
        raise ValueError("inputs: missing required field(s) " + ", ".join(sorted(missing)))

    p_grasp = _array(inputs["failed_grasp_position"], 3, "failed_grasp_position")
    q_failed = _array(inputs["failed_grasp_quaternion_xyzw"], 4, "failed_grasp_quaternion_xyzw")
    p_pregrasp = _array(inputs["failed_pregrasp_position"], 3, "failed_pregrasp_position")
    norm = float(np.linalg.norm(q_failed))
    if not (norm > 0.0) or not math.isfinite(norm):
        raise ValueError("failed_grasp_quaternion_xyzw: zero-norm quaternion")

    min_deg = _positive(inputs["min_orientation_change_deg"], "min_orientation_change_deg")
    min_pos = _positive(inputs["min_position_change_m"], "min_position_change_m")
    cone = _positive(inputs["max_cone_angle_deg"], "max_cone_angle_deg")
    if not (cone < 180.0):
        raise ValueError("max_cone_angle_deg: expected a value below 180 degrees")
    stand_lo = _positive(inputs["standoff_min_m"], "standoff_min_m")
    stand_hi = _positive(inputs["standoff_max_m"], "standoff_max_m")
    if not (stand_hi > stand_lo):
        raise ValueError("standoff_max_m: expected a value above standoff_min_m")

    rotation = _rot_from_quat(q_failed / norm)
    approach = rotation[:, 0]
    failed_standoff = float(np.dot(p_grasp - p_pregrasp, approach))
    pad = min(0.001, 0.05 * (stand_hi - stand_lo))
    lo = stand_lo + pad
    hi = stand_hi - pad
    if not (hi > lo):
        lo, hi = stand_lo, stand_hi

    case = {
        "p_grasp": p_grasp,
        "p_pregrasp": p_pregrasp,
        "quaternion": q_failed,
        "rotation": rotation,
        "failure_code": _text(inputs["failure_code"], "failure_code"),
        "failure_phase": _text(inputs["failure_phase"], "failure_phase"),
        "pregrasp_reached": _flag(inputs["pregrasp_reached"], "pregrasp_reached"),
        "grasp_reached": _flag(inputs["grasp_reached"], "grasp_reached"),
        "contact_at_grasp": _flag(inputs["contact_at_grasp"], "contact_at_grasp"),
        "object_retained": _flag(inputs["object_retained"], "object_retained"),
        "target_label": _text(inputs["target_label"], "target_label"),
        "min_deg": min_deg,
        "min_pos": min_pos,
        "cone": cone,
        "stand_lo": stand_lo,
        "stand_hi": stand_hi,
        "stand_lo_pad": lo,
        "stand_hi_pad": hi,
        "failed_standoff": failed_standoff,
    }
    case["tilt0_deg"] = _tilt_deg(rotation[:, 0])
    case["standoff"] = _pick_standoff(case)
    return case


def _pick_standoff(case):
    lo = case["stand_lo_pad"]
    hi = case["stand_hi_pad"]
    failed = case["failed_standoff"]
    if not math.isfinite(failed) or failed <= 0.0:
        return 0.5 * (lo + hi)
    return float(min(max(failed, lo), hi))


# --------------------------------------------------------------------------- #
# rotation helpers
# --------------------------------------------------------------------------- #
def _rot_from_quat(quat_xyzw):
    x, y, z, w = (float(v) for v in quat_xyzw)
    return np.array(
        [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
            [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
            [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
        ]
    )


def _quat_from_rot(rot):
    m00, m01, m02 = float(rot[0, 0]), float(rot[0, 1]), float(rot[0, 2])
    m10, m11, m12 = float(rot[1, 0]), float(rot[1, 1]), float(rot[1, 2])
    m20, m21, m22 = float(rot[2, 0]), float(rot[2, 1]), float(rot[2, 2])
    trace = m00 + m11 + m22
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        w = 0.25 * s
        x = (m21 - m12) / s
        y = (m02 - m20) / s
        z = (m10 - m01) / s
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        w = (m21 - m12) / s
        x = 0.25 * s
        y = (m01 + m10) / s
        z = (m02 + m20) / s
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        w = (m02 - m20) / s
        x = (m01 + m10) / s
        y = 0.25 * s
        z = (m12 + m21) / s
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        w = (m10 - m01) / s
        x = (m02 + m20) / s
        y = (m12 + m21) / s
        z = 0.25 * s
    quat = np.array([x, y, z, w], dtype=float)
    quat /= np.linalg.norm(quat)
    if quat[3] < 0.0:
        quat = -quat
    return quat


def _rot_about(axis, angle_rad):
    unit = np.asarray(axis, dtype=float)
    norm = float(np.linalg.norm(unit))
    if not (norm > 1e-12):
        raise ValueError("internal: degenerate correction axis")
    unit = unit / norm
    skew = np.array(
        [[0.0, -unit[2], unit[1]], [unit[2], 0.0, -unit[0]], [-unit[1], unit[0], 0.0]]
    )
    return (
        np.eye(3) * math.cos(angle_rad)
        + math.sin(angle_rad) * skew
        + (1.0 - math.cos(angle_rad)) * np.outer(unit, unit)
    )


def _orthonormalize(rot):
    x_axis = np.asarray(rot[:, 0], dtype=float)
    norm = float(np.linalg.norm(x_axis))
    if not (norm > 1e-12):
        raise ValueError("internal: degenerate approach axis")
    x_axis = x_axis / norm
    y_axis = np.asarray(rot[:, 1], dtype=float)
    y_axis = y_axis - float(np.dot(y_axis, x_axis)) * x_axis
    norm = float(np.linalg.norm(y_axis))
    if not (norm > 1e-9):
        reference = np.array([0.0, 0.0, 1.0])
        if abs(float(np.dot(reference, x_axis))) > 0.9:
            reference = np.array([1.0, 0.0, 0.0])
        y_axis = np.cross(reference, x_axis)
        norm = float(np.linalg.norm(y_axis))
    y_axis = y_axis / norm
    z_axis = np.cross(x_axis, y_axis)
    return np.column_stack((x_axis, y_axis, z_axis))


def _tilt_deg(axis):
    return math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(axis, _DOWN))))))


def _angle_deg(rot_a, rot_b):
    relative = rot_b @ rot_a.T
    cosine = (float(np.trace(relative)) - 1.0) * 0.5
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def _tilt_axis(approach, closing):
    axis = np.cross(approach, _DOWN)
    norm = float(np.linalg.norm(axis))
    if norm > 1e-9:
        return axis / norm
    # the failed approach is (anti)parallel to world -Z: lean in the plane
    # spanned by the failed closing axis when that is horizontal
    horizontal = closing - float(np.dot(closing, _DOWN)) * _DOWN
    norm = float(np.linalg.norm(horizontal))
    if norm > 1e-9:
        lean = horizontal / norm
    else:
        lean = np.array([1.0, 0.0, 0.0])
    axis = np.cross(approach, lean)
    norm = float(np.linalg.norm(axis))
    if norm > 1e-9:
        return axis / norm
    return np.array([1.0, 0.0, 0.0])


# --------------------------------------------------------------------------- #
# failure classification
# --------------------------------------------------------------------------- #
def _classify(case):
    if not case["pregrasp_reached"]:
        return _PLANNING
    if not case["grasp_reached"]:
        return _GRASP_EXEC
    if case["contact_at_grasp"] and not case["object_retained"]:
        return _RETENTION
    if not case["contact_at_grasp"]:
        return _UNCONTACTED
    return _UNRECOGNISED


# --------------------------------------------------------------------------- #
# correction bank
# --------------------------------------------------------------------------- #
def _build_entry(kind, sense, factor, case, rotation, approach, closing, binormal):
    mag_deg = factor * case["min_deg"]
    mag_pos = factor * case["min_pos"]
    if kind == "tilt_shift":
        tilt0 = case["tilt0_deg"]
        if sense > 0.0:
            available = tilt0
        else:
            available = max(0.0, case["cone"] - _CONE_SAFETY_DEG - tilt0)
        delta = min(mag_deg, available)
        if not (delta > _MARGIN_EPS):
            return None
        axis = _tilt_axis(approach, closing)
        if sense < 0.0:
            axis = -axis
        new_rotation = _rot_about(axis, math.radians(delta)) @ rotation
        return {"kind": kind, "rotation": new_rotation, "position": case["p_grasp"].copy(),
                "standoff": case["standoff"], "magnitude": delta, "sense": sense, "factor": factor}
    if kind == "roll_about_approach":
        roll = min(mag_deg, 90.0)
        new_rotation = _rot_about(approach, math.radians(roll) * sense) @ rotation
        return {"kind": kind, "rotation": new_rotation, "position": case["p_grasp"].copy(),
                "standoff": case["standoff"], "magnitude": roll, "sense": sense, "factor": factor}
    if kind == "lateral_shift":
        offset = sense * mag_pos * binormal
        return {"kind": kind, "rotation": rotation.copy(), "position": case["p_grasp"] + offset,
                "standoff": case["standoff"], "magnitude": mag_pos, "sense": sense, "factor": factor}
    if kind == "approach_deepen":
        offset = sense * mag_pos * approach
        return {"kind": kind, "rotation": rotation.copy(), "position": case["p_grasp"] + offset,
                "standoff": case["standoff"], "magnitude": mag_pos, "sense": sense, "factor": factor}
    if kind == "standoff_retreat":
        target = case["standoff"] + sense * mag_pos
        standoff = float(min(max(target, case["stand_lo_pad"]), case["stand_hi_pad"]))
        return {"kind": kind, "rotation": rotation.copy(), "position": case["p_grasp"].copy(),
                "standoff": standoff, "magnitude": mag_pos, "sense": sense, "factor": factor}
    raise ValueError("internal: unknown correction kind " + str(kind))


def _measure(entry, case):
    rotation = _orthonormalize(entry["rotation"])
    approach = rotation[:, 0]
    cone_deg = _tilt_deg(approach)
    separation_deg = _angle_deg(case["rotation"], rotation)
    separation_m = float(np.linalg.norm(entry["position"] - case["p_grasp"]))
    standoff = float(entry["standoff"])
    ratio = max(separation_deg / case["min_deg"], separation_m / case["min_pos"])
    ratio = min(_ESCAPE_CAP, ratio)
    feasible = (
        case["stand_lo"] <= standoff <= case["stand_hi"]
        and (separation_deg >= case["min_deg"] or separation_m >= case["min_pos"])
        and cone_deg <= case["cone"] - 1e-9
        and math.isfinite(separation_deg)
        and math.isfinite(separation_m)
    )
    entry.update(
        {
            "rotation": rotation,
            "approach": approach,
            "cone_deg": cone_deg,
            "separation_deg": separation_deg,
            "separation_m": separation_m,
            "standoff": standoff,
            "ratio": ratio,
            "feasible": feasible,
        }
    )
    return entry


def _reason(case, failure_class, entry):
    code = case["failure_code"]
    phase = case["failure_phase"]
    kind = entry["kind"]
    standoff = entry["standoff"]
    separation = "orientation separation %.1f deg, grasp-point separation %.4f m" % (
        entry["separation_deg"],
        entry["separation_m"],
    )
    if kind == "tilt_shift":
        sense = "toward the vertical" if entry["sense"] > 0.0 else "further from the vertical"
        detail = (
            "rotated the failed TCP approach %.1f deg %s (retry cone angle %.1f deg) so the "
            "next pregrasp plan is not re-entered with the direction that failed"
            % (entry["magnitude"], sense, entry["cone_deg"])
        )
    elif kind == "roll_about_approach":
        detail = (
            "kept the failed approach direction and re-clocked the jaws %.1f deg about it so the "
            "closing axis and contact geometry of the retry differ from the failed attempt"
            % entry["magnitude"]
        )
    elif kind == "lateral_shift":
        detail = (
            "kept the failed orientation and moved the grasp point %.4f m along the failed TCP "
            "binormal so the jaws address a different part of the target"
            % entry["magnitude"]
        )
    elif kind == "approach_deepen":
        direction = "deeper along" if entry["sense"] > 0.0 else "shallower along"
        detail = (
            "kept the failed orientation and moved the grasp point %.4f m %s the failed approach "
            "axis to change the contact depth behind the fingertip plane"
            % (entry["magnitude"], direction)
        )
    else:
        detail = "changed the requested pregrasp standoff to %.4f m" % entry["magnitude"]
    return (
        "%s (%s at %s): %s; requested pregrasp standoff %.3f m inside [%.3f, %.3f] m; %s."
        % (failure_class, code, phase, detail, standoff, case["stand_lo"], case["stand_hi"], separation)
    )


def run(inputs):
    """Return one corrective retry TCP grasp/pregrasp pair and its rationale."""
    case = _read_inputs(inputs)
    rotation = case["rotation"]
    approach = rotation[:, 0]
    closing = rotation[:, 1]
    binormal = rotation[:, 2]

    failure_class = _classify(case)
    preferred = _KIND_BY_CLASS[failure_class]
    family = _KIND_FAMILY[failure_class]

    entries = []
    for kind in family:
        for factor in _FACTORS:
            for sense in _SENSES[kind]:
                entry = _build_entry(kind, sense, factor, case, rotation, approach, closing, binormal)
                if entry is not None:
                    entries.append(_measure(entry, case))

    if not entries:  # pragma: no cover - every family has at least one primitive
        raise ValueError("internal: empty correction bank")

    feasible = [entry for entry in entries if entry["feasible"]]
    pool = feasible if feasible else entries
    # lexicographic: preferred kind first, then the largest achievable (capped)
    # separation, then the smallest ladder magnitude, then enumeration order
    ranked = sorted(
        enumerate(pool),
        key=lambda item: (
            0 if item[1]["kind"] == preferred else 1,
            -item[1]["ratio"],
            item[1]["factor"],
            item[0],
        ),
    )
    best = ranked[0][1]
    best_feasible = bool(feasible)

    quat = _quat_from_rot(best["rotation"])
    retry_rotation = _rot_from_quat(quat)
    retry_axis = retry_rotation[:, 0]
    retry_axis = retry_axis / float(np.linalg.norm(retry_axis))
    standoff = float(best["standoff"])
    grasp_position = np.asarray(best["position"], dtype=float)
    pregrasp_position = grasp_position - standoff * retry_axis

    reason = _reason(case, failure_class, best)
    if not best_feasible:
        reason += (
            " Best-effort retry: the recorded geometry admits no correction inside every declared "
            "gate for this class, so the class-admissible correction with the largest separation "
            "was returned."
        )

    if not (standoff > 0.0) or not math.isfinite(standoff):
        raise ValueError("internal: non-positive retry standoff")
    if not np.all(np.isfinite(grasp_position)) or not np.all(np.isfinite(pregrasp_position)):
        raise ValueError("internal: non-finite retry position")

    return {
        "grasp_position": [float(v) for v in grasp_position],
        "grasp_quaternion_xyzw": [float(v) for v in quat],
        "approach_axis": [float(v) for v in retry_axis],
        "pregrasp_position": [float(v) for v in pregrasp_position],
        "pregrasp_standoff_m": standoff,
        "correction_kind": str(best["kind"]),
        "reason": reason,
    }
