"""Closed-form corrective grasp retry for the Lift2 TCP.

Decision problem: given the public record of one failed ``lift2.grasp_object``
attempt (attempted TCP pregrasp/grasp pose pair in the ``lift2_tcp`` world
frame, the returned ``failure_code``/``failure_phase`` and the returned
``pregrasp_reached``/``grasp_reached``/``contact_at_grasp``/``object_retained``
facts) return one corrective retry TCP grasp pose, its pregrasp pose, a
``correction_kind`` and a ``reason``.

Method (this candidate): a single closed-form correction per recorded failure
class, followed by an analytic repair cascade. Nothing is enumerated and no
candidate set is scored.

  1. The failure is classified from the phase flags. Each class admits exactly
     the correction family the contract names for it; this candidate uses the
     primary member of each family: approach-direction change for a planning
     failure before pregrasp, grasp-point change for a grasp-execution failure
     after pregrasp, contact-depth change for a post-lift retention loss, and a
     jaw re-clocking (orientation change about the approach axis) for a reached
     grasp without observed contact, which is the one correction admissible
     under either class reading.
  2. The correction magnitude is solved in closed form from the declared
     margins: the declared 3x separation cap is the target, the declared
     minimum is the required lower bound, and for an approach-direction change
     the admissible interval is the intersection of the escape interval with
     the downward cone and with the tilt the failed attempt already carries.
     The tilt sense is solved by comparing the two available intervals (lean
     toward the vertical when it can carry the required separation, otherwise
     lean away inside the cone allowance).
  3. An analytic repair cascade runs on the produced pair: a cone projection
     (rotate about the same perpendicular axis toward the vertical until the
     cone allowance is met), an escape extension (grow the primitive along its
     own axis until the required separation is reached), and a standoff clamp
     into the declared band. No rejection branch exists; the last repair result
     is the answer.

No motion, planning, collision, contact or task-outcome claim is made.
"""

from __future__ import annotations

import math

import numpy as np

_CONE_SAFETY_DEG = 0.5
_TARGET_FACTOR = 3.02
_REQUIRED_FACTOR = 1.10
_ESCAPE_CAP = 3.0
_REL_EPS = 1e-9

_PLANNING = "planning_failure_before_pregrasp"
_GRASP_EXEC = "grasp_execution_failure_after_pregrasp"
_RETENTION = "post_lift_retention_loss"
_UNCONTACTED = "reached_grasp_without_contact"
_UNRECOGNISED = "unrecognised_failure"

# Primary correction per recorded failure class (documented judgment: the
# frozen metric does not publish which admissible kind is preferred).
_KIND_BY_CLASS = {
    _PLANNING: "tilt_shift",
    _GRASP_EXEC: "lateral_shift",
    _RETENTION: "approach_deepen",
    _UNCONTACTED: "roll_about_approach",
    _UNRECOGNISED: "tilt_shift",
}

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
    quat = _array(inputs["failed_grasp_quaternion_xyzw"], 4, "failed_grasp_quaternion_xyzw")
    p_pregrasp = _array(inputs["failed_pregrasp_position"], 3, "failed_pregrasp_position")
    norm = float(np.linalg.norm(quat))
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

    rotation = _rot_from_quat(quat / norm)
    approach = rotation[:, 0]
    failed_standoff = float(np.dot(p_grasp - p_pregrasp, approach))
    pad = min(0.001, 0.05 * (stand_hi - stand_lo))
    lo = stand_lo + pad
    hi = stand_hi - pad
    if not (hi > lo):
        lo, hi = stand_lo, stand_hi
    if math.isfinite(failed_standoff) and failed_standoff > 0.0:
        standoff = float(min(max(failed_standoff, lo), hi))
    else:
        standoff = 0.5 * (lo + hi)

    return {
        "p_grasp": p_grasp,
        "p_pregrasp": p_pregrasp,
        "quat": quat / norm,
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
        "standoff": standoff,
        "tilt0_deg": _tilt_deg(approach),
    }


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
    horizontal = closing - float(np.dot(closing, _DOWN)) * _DOWN
    norm = float(np.linalg.norm(horizontal))
    lean = horizontal / norm if norm > 1e-9 else np.array([1.0, 0.0, 0.0])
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
# closed-form tilt interval
# --------------------------------------------------------------------------- #
def _tilt_solution(case):
    """Solve the admissible tilt interval in closed form and pick one angle."""
    tilt0 = case["tilt0_deg"]
    allowance = case["cone"] - _CONE_SAFETY_DEG
    target = _TARGET_FACTOR * case["min_deg"]
    required = _REQUIRED_FACTOR * case["min_deg"]
    # leaning toward the vertical reduces the tilt; the cone repair term is the
    # amount that must be removed when the failed approach already leaves it
    toward_lo = max(required, tilt0 - allowance)
    toward_hi = tilt0
    away_lo = required
    away_hi = allowance - tilt0
    options = []
    if toward_hi >= toward_lo - _REL_EPS:
        angle = min(max(target, toward_lo), toward_hi)
        options.append((1.0, angle, toward_hi >= required))
    if away_hi >= away_lo - _REL_EPS:
        angle = min(max(target, away_lo), away_hi)
        options.append((-1.0, angle, away_hi >= required))
    if not options:  # pragma: no cover - requires an exotic cone/tilt combination
        angle = max(0.0, min(target, tilt0))
        return 1.0, angle, False
    # prefer a sense that carries the required separation, then the larger
    # achieved separation, then leaning toward the vertical
    options.sort(key=lambda item: (0 if item[2] else 1, -item[1], 0 if item[0] > 0 else 1))
    sense, angle, ok = options[0]
    return sense, angle, ok


# --------------------------------------------------------------------------- #
# analytic repair cascade
# --------------------------------------------------------------------------- #
def _cone_repair(rotation, case):
    approach = rotation[:, 0]
    tilt = _tilt_deg(approach)
    allowance = case["cone"] - _CONE_SAFETY_DEG
    if tilt <= allowance:
        return rotation
    axis = _tilt_axis(approach, rotation[:, 1])
    return _rot_about(axis, math.radians(tilt - allowance)) @ rotation


def run(inputs):
    """Return one corrective retry TCP grasp/pregrasp pair and its rationale."""
    case = _read_inputs(inputs)
    rotation = _orthonormalize(case["rotation"])
    approach = rotation[:, 0]
    closing = rotation[:, 1]
    binormal = rotation[:, 2]
    p_grasp = case["p_grasp"]
    standoff = case["standoff"]

    failure_class = _classify(case)
    kind = _KIND_BY_CLASS[failure_class]
    target_deg = _TARGET_FACTOR * case["min_deg"]
    target_pos = _TARGET_FACTOR * case["min_pos"]
    required_deg = _REQUIRED_FACTOR * case["min_deg"]
    required_pos = _REQUIRED_FACTOR * case["min_pos"]

    sense_note = ""
    if kind == "tilt_shift":
        sense, delta_deg, ok = _tilt_solution(case)
        axis = _tilt_axis(approach, closing)
        if sense < 0.0:
            axis = -axis
        retry_rotation = _rot_about(axis, math.radians(delta_deg)) @ rotation
        retry_position = p_grasp.copy()
        magnitude = delta_deg
        sense_note = "toward the vertical" if sense > 0.0 else "further from the vertical"
        if not ok:
            sense_note += " (largest cone-admissible tilt the recorded geometry allows)"
    elif kind == "roll_about_approach":
        roll = min(target_deg, 90.0)
        retry_rotation = _rot_about(approach, math.radians(roll)) @ rotation
        retry_position = p_grasp.copy()
        magnitude = roll
    elif kind == "lateral_shift":
        retry_rotation = rotation.copy()
        retry_position = p_grasp + target_pos * binormal
        magnitude = target_pos
    elif kind == "approach_deepen":
        retry_rotation = rotation.copy()
        retry_position = p_grasp + target_pos * approach
        magnitude = target_pos
    else:  # pragma: no cover - defensive
        raise ValueError("internal: unknown correction kind " + str(kind))

    # repair 1: cone projection on the produced pair
    retry_rotation = _cone_repair(_orthonormalize(retry_rotation), case)

    # repair 2: escape extension along the same primitive axis
    separation_deg = _angle_deg(rotation, retry_rotation)
    separation_pos = float(np.linalg.norm(retry_position - p_grasp))
    if separation_deg < required_deg and separation_pos < required_pos:
        if kind in ("tilt_shift", "roll_about_approach"):
            axis = _tilt_axis(retry_rotation[:, 0], retry_rotation[:, 1])
            if kind == "roll_about_approach":
                axis = retry_rotation[:, 0]
            elif sense_note.startswith("further"):
                axis = -axis
            retry_rotation = _rot_about(axis, math.radians(required_deg - separation_deg)) @ retry_rotation
            retry_rotation = _cone_repair(_orthonormalize(retry_rotation), case)
        else:
            direction = binormal if kind == "lateral_shift" else approach
            deficit = required_pos - separation_pos
            retry_position = retry_position + deficit * direction

    retry_rotation = _orthonormalize(retry_rotation)
    quat = _quat_from_rot(retry_rotation)
    retry_rotation = _rot_from_quat(quat)
    retry_axis = retry_rotation[:, 0]
    retry_axis = retry_axis / float(np.linalg.norm(retry_axis))

    # repair 3: standoff clamp into the declared band
    standoff = float(min(max(standoff, case["stand_lo"]), case["stand_hi"]))
    pregrasp_position = retry_position - standoff * retry_axis

    separation_deg = _angle_deg(rotation, retry_rotation)
    separation_pos = float(np.linalg.norm(retry_position - p_grasp))
    cone_deg = _tilt_deg(retry_axis)

    if kind == "tilt_shift":
        detail = (
            "solved a %.1f deg approach-direction change %s in closed form (retry cone angle "
            "%.1f deg, cone allowance %.1f deg)"
            % (magnitude, sense_note, cone_deg, case["cone"])
        )
    elif kind == "roll_about_approach":
        detail = (
            "solved a %.1f deg jaw re-clocking about the failed approach axis, the orientation "
            "correction that is admissible under both the grasp-execution and the retention "
            "reading of this record" % magnitude
        )
    elif kind == "lateral_shift":
        detail = (
            "solved a %.4f m grasp-point translation along the failed TCP binormal at the "
            "unchanged failed orientation" % magnitude
        )
    else:
        detail = (
            "solved a %.4f m contact-depth change along the failed approach axis at the "
            "unchanged failed orientation" % magnitude
        )

    reason = (
        "%s (%s at %s): %s; requested pregrasp standoff %.3f m inside [%.3f, %.3f] m; "
        "orientation separation %.1f deg, grasp-point separation %.4f m."
        % (
            failure_class,
            case["failure_code"],
            case["failure_phase"],
            detail,
            standoff,
            case["stand_lo"],
            case["stand_hi"],
            separation_deg,
            separation_pos,
        )
    )

    if not (standoff > 0.0) or not math.isfinite(standoff):
        raise ValueError("internal: non-positive retry standoff")
    if not np.all(np.isfinite(retry_position)) or not np.all(np.isfinite(pregrasp_position)):
        raise ValueError("internal: non-finite retry position")

    return {
        "grasp_position": [float(v) for v in retry_position],
        "grasp_quaternion_xyzw": [float(v) for v in quat],
        "approach_axis": [float(v) for v in retry_axis],
        "pregrasp_position": [float(v) for v in pregrasp_position],
        "pregrasp_standoff_m": float(standoff),
        "correction_kind": str(kind),
        "reason": reason,
    }
