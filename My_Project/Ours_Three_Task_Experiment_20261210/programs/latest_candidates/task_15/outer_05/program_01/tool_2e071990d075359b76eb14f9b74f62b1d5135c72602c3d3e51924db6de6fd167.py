"""Dual-evidence corrective grasp retry for the Lift2 TCP.

Decision problem: given the public record of one failed ``lift2.grasp_object``
attempt (the attempted TCP pregrasp/grasp pose pair in the ``lift2_tcp`` world
frame, the returned ``failure_code``/``failure_phase`` and the returned
``pregrasp_reached``/``grasp_reached``/``contact_at_grasp``/``object_retained``
facts) return one corrective retry TCP grasp pose, its pregrasp pose, a
``correction_kind`` and a ``reason``.

Method (this candidate): dual-evidence failure attribution plus a
utility-maximising continuous magnitude search.

  1. The recorded failure is attributed twice, independently: once from the
     returned ``failure_code`` tokens and once from the returned phase flags.
     Each attribution contributes its admissible correction family
     (planning before pregrasp -> approach direction / standoff;
     grasp execution after pregrasp -> grasp point / orientation;
     post-lift retention loss -> jaw alignment / contact depth;
     an unrecognised code admits every kind). The gate-admissible family is the
     intersection of the two attributions; when the two attributions are
     disjoint the code attribution wins, because the frozen metric keys the
     admissible set on the recorded failure code. This resolves the real
     ambiguity of a retention-coded attempt that never reported contact at
     grasp: the surviving intersection there is the jaw-alignment /
     orientation kind.
  2. Every kind in the gate-admissible family is described as a continuous
     elementary motion of the failed TCP frame: a tilt about the perpendicular
     to the vertical plane containing the failed approach, a roll about the
     failed approach axis, a translation along the failed binormal, a
     translation along the failed approach, or a standoff change. The feasible
     magnitude interval of each motion is derived from the declared gates.
  3. The magnitude is chosen by maximising one scalar utility over that
     interval with a golden-section search: the declared escape is rewarded up
     to the declared cap and a smooth locality penalty discourages corrections
     far beyond it. Kinds are then compared with the same scalarised currency -
     a dual-evidence correction preference weight plus the magnitude utility -
     and the argmax is returned.

No motion, planning, collision, contact or task-outcome claim is made.
"""

from __future__ import annotations

import math

import numpy as np

_CONE_SAFETY_DEG = 0.5
_ESCAPE_CAP = 3.0
_REQUIRED_SAFETY = 1.02
_MAX_LINEAR_FACTOR = 3.05
_MAX_ROLL_DEG = 90.0
_W_PREFERENCE = 1.0
_W_ESCAPE = 0.7
_W_LOCALITY = 0.3
_GOLDEN_ITERS = 80

_PLANNING = "planning_failure_before_pregrasp"
_GRASP_EXEC = "grasp_execution_failure_after_pregrasp"
_POST_LIFT = "post_lift_retention_loss"
_UNRECOGNISED = "unrecognised_failure"

_KIND_ORDER = (
    "tilt_shift",
    "roll_about_approach",
    "standoff_retreat",
    "lateral_shift",
    "approach_deepen",
)

_ADMISSIBLE = {
    _PLANNING: ("tilt_shift", "standoff_retreat"),
    _GRASP_EXEC: ("lateral_shift", "roll_about_approach"),
    _POST_LIFT: ("roll_about_approach", "approach_deepen"),
    _UNRECOGNISED: _KIND_ORDER,
}

# Preferred correction per failure class: a documented judgment, the frozen
# metric does not publish which admissible kind it prefers (see card).
_PREFERRED = {
    _PLANNING: "tilt_shift",
    _GRASP_EXEC: "lateral_shift",
    _POST_LIFT: "roll_about_approach",
    _UNRECOGNISED: "tilt_shift",
}

_ANGULAR_KINDS = ("tilt_shift", "roll_about_approach")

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
    """Unit axis whose positive rotation moves the approach toward world -Z."""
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
# dual-evidence failure attribution
# --------------------------------------------------------------------------- #
def _class_from_code(code):
    token = code.upper()
    if "PLANNING" in token:
        return _PLANNING
    if "GRASP_EXECUTION" in token or ("GRASP" in token and "EXEC" in token):
        return _GRASP_EXEC
    if "RETAIN" in token or "POSTGRASP" in token or "LIFT" in token:
        return _POST_LIFT
    return _UNRECOGNISED


def _class_from_flags(pregrasp_reached, grasp_reached, contact_at_grasp, object_retained):
    if not pregrasp_reached:
        return _PLANNING
    if not grasp_reached:
        return _GRASP_EXEC
    if contact_at_grasp and not object_retained:
        return _POST_LIFT
    if not contact_at_grasp:
        # the grasp pose was reached but no contact was sampled: a
        # grasp-execution reading of the same record
        return _GRASP_EXEC
    return _UNRECOGNISED


def _preference_weight(kind, failure_class):
    if kind == _PREFERRED[failure_class]:
        return 1.0
    if kind in _ADMISSIBLE[failure_class]:
        return 0.5
    return 0.0


def _attribute(case):
    code_class = _class_from_code(case["failure_code"])
    flag_class = _class_from_flags(
        case["pregrasp_reached"],
        case["grasp_reached"],
        case["contact_at_grasp"],
        case["object_retained"],
    )
    code_set = _ADMISSIBLE[code_class]
    flag_set = _ADMISSIBLE[flag_class]

    if code_class != _UNRECOGNISED and flag_class != _UNRECOGNISED:
        shared = tuple(kind for kind in _KIND_ORDER if kind in code_set and kind in flag_set)
        gate_family = shared if shared else code_set
        evidence = (code_class, flag_class)
    elif code_class != _UNRECOGNISED:
        gate_family = code_set
        evidence = (code_class,)
    elif flag_class != _UNRECOGNISED:
        gate_family = flag_set
        evidence = (flag_class,)
    else:
        gate_family = _KIND_ORDER
        evidence = ()

    preference = {}
    for kind in gate_family:
        if evidence:
            preference[kind] = sum(_preference_weight(kind, cls) for cls in evidence) / len(evidence)
        else:
            preference[kind] = 1.0 if kind == "tilt_shift" else 0.5

    return {
        "code_class": code_class,
        "flag_class": flag_class,
        "gate_family": gate_family,
        "evidence": evidence,
        "preference": preference,
    }


# --------------------------------------------------------------------------- #
# input parsing
# --------------------------------------------------------------------------- #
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
    quat = quat / norm

    min_deg = _positive(inputs["min_orientation_change_deg"], "min_orientation_change_deg")
    min_pos = _positive(inputs["min_position_change_m"], "min_position_change_m")
    cone = _positive(inputs["max_cone_angle_deg"], "max_cone_angle_deg")
    if not (cone < 180.0):
        raise ValueError("max_cone_angle_deg: expected a value below 180 degrees")
    stand_lo = _positive(inputs["standoff_min_m"], "standoff_min_m")
    stand_hi = _positive(inputs["standoff_max_m"], "standoff_max_m")
    if not (stand_hi > stand_lo):
        raise ValueError("standoff_max_m: expected a value above standoff_min_m")

    rotation = _orthonormalize(_rot_from_quat(quat))
    approach = rotation[:, 0]
    closing = rotation[:, 1]
    failed_standoff = float(np.dot(p_grasp - p_pregrasp, approach))
    pad = min(0.001, 0.05 * (stand_hi - stand_lo))
    lo_pad = stand_lo + pad
    hi_pad = stand_hi - pad
    if not (hi_pad > lo_pad):
        lo_pad, hi_pad = stand_lo, stand_hi
    if math.isfinite(failed_standoff) and failed_standoff > 0.0:
        standoff = float(min(max(failed_standoff, lo_pad), hi_pad))
    else:
        standoff = 0.5 * (lo_pad + hi_pad)

    return {
        "p_grasp": p_grasp,
        "p_pregrasp": p_pregrasp,
        "quat": quat,
        "rot": rotation,
        "approach": approach,
        "closing": closing,
        "binormal": rotation[:, 2],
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
        "cone_allow": cone - _CONE_SAFETY_DEG,
        "stand_lo": stand_lo,
        "stand_hi": stand_hi,
        "standoff": standoff,
        "tilt0_deg": _tilt_deg(approach),
        "tilt_axis": _tilt_axis(approach, closing),
    }


# --------------------------------------------------------------------------- #
# continuous elementary motions and their gate-feasible magnitude intervals
# --------------------------------------------------------------------------- #
def _unit_of(kind, case):
    return case["min_deg"] if kind in _ANGULAR_KINDS else case["min_pos"]


def _pose_at(kind, sense, magnitude, case):
    """Pose of the parameterised elementary motion at the given magnitude."""
    rotation = case["rot"]
    position = case["p_grasp"]
    standoff = case["standoff"]
    if kind == "tilt_shift":
        axis = case["tilt_axis"] * (1.0 if sense > 0 else -1.0)
        rotation = _rot_about(axis, math.radians(magnitude)) @ rotation
    elif kind == "roll_about_approach":
        axis = case["approach"]
        rotation = _rot_about(axis, math.radians(magnitude) * (1.0 if sense > 0 else -1.0)) @ rotation
    elif kind == "lateral_shift":
        offset = case["binormal"] * (magnitude if sense > 0 else -magnitude)
        position = position + offset
    elif kind == "approach_deepen":
        offset = case["approach"] * (magnitude if sense > 0 else -magnitude)
        position = position + offset
    elif kind == "standoff_retreat":
        target = standoff + (magnitude if sense > 0 else -magnitude)
        standoff = float(min(max(target, case["stand_lo"]), case["stand_hi"]))
    else:  # pragma: no cover - defensive
        raise ValueError("internal: unknown correction kind " + str(kind))
    return rotation, position, standoff


def _measure(kind, sense, magnitude, case):
    rotation, position, standoff = _pose_at(kind, sense, magnitude, case)
    rotation = _orthonormalize(rotation)
    axis = rotation[:, 0]
    axis = axis / float(np.linalg.norm(axis))
    separation_deg = _angle_deg(case["rot"], rotation)
    separation_m = float(np.linalg.norm(position - case["p_grasp"]))
    ratio = max(separation_deg / case["min_deg"], separation_m / case["min_pos"])
    ratio = min(_ESCAPE_CAP, max(0.0, ratio))
    cone_deg = _tilt_deg(axis)
    feasible = (
        math.isfinite(separation_deg)
        and math.isfinite(separation_m)
        and case["stand_lo"] <= standoff <= case["stand_hi"]
        and (separation_deg >= case["min_deg"] or separation_m >= case["min_pos"])
        and cone_deg <= case["cone"]
    )
    return {
        "kind": kind,
        "sense": sense,
        "magnitude": float(magnitude),
        "rotation": rotation,
        "axis": axis,
        "position": np.asarray(position, dtype=float),
        "standoff": float(standoff),
        "separation_deg": separation_deg,
        "separation_m": separation_m,
        "ratio": float(ratio),
        "cone_deg": cone_deg,
        "feasible": bool(feasible),
    }


def _feasible_interval(kind, sense, case):
    """Magnitude interval in which every declared gate can hold."""
    lower = _REQUIRED_SAFETY * _unit_of(kind, case)
    if kind == "tilt_shift":
        if sense > 0:
            upper = case["tilt0_deg"]
        else:
            upper = case["cone_allow"] - case["tilt0_deg"]
    elif kind == "roll_about_approach":
        upper = _MAX_ROLL_DEG
    elif kind == "standoff_retreat":
        upper = _MAX_LINEAR_FACTOR * case["min_pos"]
        lower = upper + 1.0  # a standoff change alone cannot meet the escape gate
    else:
        upper = _MAX_LINEAR_FACTOR * case["min_pos"]
    upper = min(upper, _ESCAPE_CAP * _unit_of(kind, case) + 0.05 * _unit_of(kind, case))
    if not (upper >= lower):
        return None
    return lower, upper


def _utility(ratio, magnitude, reference):
    escape = _W_ESCAPE * min(ratio / _ESCAPE_CAP, 1.0)
    scaled = magnitude / reference
    locality = _W_LOCALITY / (1.0 + scaled * scaled)
    return escape + locality


def _golden_max(function, lower, upper):
    """Golden-section maximisation of a unimodal scalar function."""
    if not (upper > lower):
        return lower, function(lower)
    ratio = (math.sqrt(5.0) - 1.0) * 0.5
    a, b = lower, upper
    c = b - ratio * (b - a)
    d = a + ratio * (b - a)
    fc = function(c)
    fd = function(d)
    for _ in range(_GOLDEN_ITERS):
        if fc > fd:
            b, d, fd = d, c, fc
            c = b - ratio * (b - a)
            fc = function(c)
        else:
            a, c, fc = c, d, fd
            d = a + ratio * (b - a)
            fd = function(d)
        if (b - a) <= 1e-12 * (1.0 + abs(lower) + abs(upper)):
            break
    point = 0.5 * (a + b)
    return point, function(point)


def _best_magnitude(kind, sense, case):
    interval = _feasible_interval(kind, sense, case)
    if interval is None:
        return None
    lower, upper = interval
    reference = min(upper, _ESCAPE_CAP * _unit_of(kind, case))

    def utility_at(magnitude):
        measured = _measure(kind, sense, magnitude, case)
        return _utility(measured["ratio"], magnitude, reference)

    magnitude, _ = _golden_max(utility_at, lower, upper)
    measured = _measure(kind, sense, magnitude, case)
    if not measured["feasible"]:
        # deterministic repair: the largest admissible magnitude of the move
        measured = _measure(kind, sense, upper, case)
    return measured


def _best_effort(kind, sense, case):
    interval = _feasible_interval(kind, sense, case)
    if interval is None:
        return None
    return _measure(kind, sense, interval[1], case)


def _reason(case, attribution, measured):
    kind = measured["kind"]
    class_label = attribution["code_class"] if attribution["evidence"] else _UNRECOGNISED
    if attribution["code_class"] == attribution["flag_class"]:
        attribution_text = "both the failure code and the phase flags read this as %s" % (
            attribution["code_class"],
        )
    else:
        attribution_text = (
            "the failure code reads %s while the phase flags read %s, so the admissible "
            "correction family is their intersection %s"
            % (
                attribution["code_class"],
                attribution["flag_class"],
                "/".join(attribution["gate_family"]),
            )
        )
    if kind == "tilt_shift":
        sense_text = "toward the vertical" if measured["sense"] > 0 else "further from the vertical"
        detail = (
            "tilted the failed TCP approach %.1f deg %s (retry cone angle %.1f deg of %.1f deg "
            "allowed), so the retry no longer requests the approach direction that failed"
            % (measured["magnitude"], sense_text, measured["cone_deg"], case["cone"])
        )
    elif kind == "roll_about_approach":
        detail = (
            "kept the failed approach direction and re-clocked the jaws %.1f deg about it, "
            "changing the closing-axis alignment and contact geometry of the retry"
            % measured["magnitude"]
        )
    elif kind == "lateral_shift":
        detail = (
            "kept the failed orientation and moved the grasp point %.4f m along the failed TCP "
            "binormal so the jaws address a different part of the %s"
            % (measured["magnitude"], case["target_label"])
        )
    elif kind == "approach_deepen":
        sense_text = "deeper along" if measured["sense"] > 0 else "shallower along"
        detail = (
            "kept the failed orientation and moved the grasp point %.4f m %s the failed approach "
            "axis to change the contact depth behind the fingertip plane"
            % (measured["magnitude"], sense_text)
        )
    else:  # pragma: no cover - the escape gate excludes a standoff-only answer
        detail = "changed the requested pregrasp standoff by %.4f m" % measured["magnitude"]
    return (
        "%s: recorded %s at %s; %s; %s. Requested pregrasp standoff %.3f m inside the declared "
        "[%.3f, %.3f] m band; orientation separation %.1f deg, grasp-point separation %.4f m, "
        "escape %.2f of the declared capped 3.0."
        % (
            class_label,
            case["failure_code"],
            case["failure_phase"],
            attribution_text,
            detail,
            measured["standoff"],
            case["stand_lo"],
            case["stand_hi"],
            measured["separation_deg"],
            measured["separation_m"],
            measured["ratio"],
        )
    )


def run(inputs):
    """Return one corrective retry TCP grasp/pregrasp pair and its rationale."""
    case = _read_inputs(inputs)
    attribution = _attribute(case)

    scored = []
    for kind in attribution["gate_family"]:
        for sense in (1.0, -1.0):
            measured = _best_magnitude(kind, sense, case)
            if measured is None or not measured["feasible"]:
                continue
            score = _W_PREFERENCE * attribution["preference"][kind] + _utility(
                measured["ratio"], measured["magnitude"], _ESCAPE_CAP * _unit_of(kind, case)
            )
            scored.append((score, measured))

    best_effort = False
    if not scored:
        for kind in attribution["gate_family"]:
            for sense in (1.0, -1.0):
                measured = _best_effort(kind, sense, case)
                if measured is None:
                    continue
                score = _W_PREFERENCE * attribution["preference"][kind] + _W_ESCAPE * (
                    measured["ratio"] / _ESCAPE_CAP
                )
                scored.append((score, measured))
        best_effort = True
    if not scored:  # pragma: no cover - every family holds at least one motion
        raise ValueError("internal: empty correction family")

    best_score, best = max(
        scored,
        key=lambda item: (
            item[0],
            item[1]["ratio"],
            -abs(item[1]["magnitude"]),
            -_KIND_ORDER.index(item[1]["kind"]),
            1.0 if item[1]["sense"] > 0 else 0.0,
        ),
    )

    quat = _quat_from_rot(best["rotation"])
    retry_rotation = _orthonormalize(_rot_from_quat(quat))
    retry_axis = retry_rotation[:, 0]
    retry_axis = retry_axis / float(np.linalg.norm(retry_axis))
    standoff = float(best["standoff"])
    grasp_position = np.asarray(best["position"], dtype=float)
    pregrasp_position = grasp_position - standoff * retry_axis

    reason = _reason(case, attribution, best)
    if best_effort:
        reason += (
            " Best-effort answer: the recorded geometry admits no correction of this family inside "
            "every declared gate, so the family member with the largest separation is returned."
        )

    if not (standoff > 0.0) or not math.isfinite(standoff):
        raise ValueError("internal: non-positive retry standoff")
    if not np.all(np.isfinite(grasp_position)) or not np.all(np.isfinite(pregrasp_position)):
        raise ValueError("internal: non-finite retry position")
    if float(np.linalg.norm(retry_axis)) < 0.5:
        raise ValueError("internal: degenerate retry approach axis")

    return {
        "grasp_position": [float(v) for v in grasp_position],
        "grasp_quaternion_xyzw": [float(v) for v in quat],
        "approach_axis": [float(v) for v in retry_axis],
        "pregrasp_position": [float(v) for v in pregrasp_position],
        "pregrasp_standoff_m": standoff,
        "correction_kind": str(best["kind"]),
        "reason": reason,
    }
