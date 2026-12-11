"""Graded pinch engagement + articulated displacement from one public window.

candidate_02 -- normalised per-pad deflection and release (decay) bookkeeping.

Frozen contract (metres, radians, world frame; a SMALLER gap_public_calls is a
LATER public call, anchor gap 0):

  in : arm, aperture_start_rad[2], aperture_end_rad[2], aperture_start_gap,
       tcp_reference, tcp_end, motion_command, part_start, part_end.
  out: engagement, not_decided_reason, aperture_change_rad, per_pad,
       commanded_displacement_m, achieved_displacement_m, displacement_ratio,
       joint_rotation_deg, joint_rotation_uncertainty_deg, unavailable.

Method
------
Instead of comparing raw radians against constant bands, this candidate maps
each pad into the pad's own physical travel and reasons about *deflection
fractions*:

    f = (aperture - closed_limit) / (open_limit - closed_limit)

so f == 0 is the mechanical closed limit, f == 1 is the fully open limit and
0 < f < 1 is a pad held off both limits by material.  That makes "the pad was
carrying material", "the pad is parked open" and "the pad is shut on nothing"
statements about the same dimensionless coordinate at the start and at the end
of the window, and the grade is read off the decay of the start deflection:

  * a start deflection that has decayed to the open limit is a lost contact
    (slipping) -- the pad let the part go during the pull;
  * two surviving deflections are a bilateral pinch (engaged_on_part);
  * one surviving deflection is a one-pad pinch (one_pad_only);
  * two pads parked open under a recorded command closed on nothing at all,
    which is its own reason (no_closure_commanded), not a missing reading;
  * otherwise no pad carried material at the window end (empty_closed).

A commanded target that coincides with the reference reading (same gap, or an
earlier gap than the start reading) is fully attributable: attribution is the
presence of a finite commanded target, never a strict gap ordering, so the
close window that begins at the command is decidable.  A pad parked at its
open limit is a pad without contact, never an unusable aperture.  Every
quantity is either measured or null with a named reason; no state survives
between calls, so the answer is a pure function of the window.
"""

import math

CLOSED_LIMIT_RAD = 0.0015
OPEN_LIMIT_RAD = 0.0435
SPAN_RAD = OPEN_LIMIT_RAD - CLOSED_LIMIT_RAD
SANE_MIN_RAD = -1.0e-06
SANE_MAX_RAD = 0.0500
FRACTION_EPS = 1.0e-06
RATIO_MIN_COMMANDED_M = 0.001
PER_PART_ROT_DEG = 1.5
ROT_UNCERTAINTY_MAX_DEG = 10.0

PARKED = "parked_open"
SHUT = "at_closed_limit"
HELD = "contact"


# ----------------------------- decoding ------------------------------------
def _num(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _list2(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    a, b = _num(items[0]), _num(items[1])
    if a is None or b is None:
        return None
    return (a, b)


def _vec(block, key, size):
    if not isinstance(block, dict):
        return None
    raw = block.get(key)
    if raw is None:
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != size:
        return None
    values = []
    for item in items:
        v = _num(item)
        if v is None:
            return None
        values.append(v)
    return tuple(values)


def _gap(block):
    if not isinstance(block, dict):
        return None
    gap = _num(block.get("gap_public_calls"))
    if gap is None or gap < 0.0:
        return None
    return gap


def _quat(block):
    raw = _vec(block, "quaternion_wxyz", 4)
    if raw is None:
        return None
    n = math.sqrt(sum(v * v for v in raw))
    if n <= 0.0:
        return None
    return tuple(v / n for v in raw)


# ---------------------- deflection coordinate ------------------------------
def fraction(aperture):
    """Dimensionless pad travel: 0 at the closed limit, 1 at the open limit."""
    if aperture is None:
        return None
    return (aperture - CLOSED_LIMIT_RAD) / SPAN_RAD


def pad_state(aperture):
    f = fraction(aperture)
    if f is None:
        return HELD
    if f >= 1.0:
        return PARKED
    if f <= 0.0:
        return SHUT
    return HELD


def _in_sane_range(aperture):
    return (aperture is not None and SANE_MIN_RAD <= aperture <= SANE_MAX_RAD)


# ------------------------- geometry helpers --------------------------------
def _yaw_deg(q):
    w, x, y, z = q
    return math.degrees(math.atan2(2.0 * (w * z + x * y),
                                   1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(a):
    out = math.fmod(a + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _quat_angle_deg(a, b):
    dot = abs(sum(p * q for p, q in zip(a, b)))
    return math.degrees(2.0 * math.acos(min(1.0, max(-1.0, dot))))


def _dist(p, q):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


# --------------------------- the decision ----------------------------------
def decide(start, end, command):
    """Grade the window from the decay of the per-pad start deflection."""
    if start is None or end is None:
        return "insufficient_evidence", "aperture_unavailable"
    if not all(_in_sane_range(v) for v in (start[0], start[1], end[0], end[1])):
        return "insufficient_evidence", "aperture_unavailable"

    # Command precondition: a finite target in the window is attributable no
    # matter whether its gap equals the start gap or lands inside the window.
    if _vec(command, "target_position_world", 3) is None:
        return "insufficient_evidence", "no_motion_commanded"

    fs = (fraction(start[0]), fraction(start[1]))
    fe = (fraction(end[0]), fraction(end[1]))

    released = 0
    held = 0
    parked = 0
    shut = 0
    for i in (0, 1):
        was_held = fs[i] > FRACTION_EPS and fs[i] < 1.0 - FRACTION_EPS
        now_open = fe[i] >= 1.0                # at or past the open limit
        now_shut = fe[i] <= 0.0
        now_held = not now_open and not now_shut
        if was_held and now_open and fe[i] - fs[i] > FRACTION_EPS:
            released += 1
        held += 1 if now_held else 0
        parked += 1 if now_open else 0
        shut += 1 if now_shut else 0

    if released >= 1:
        # A deflection decayed back to the open limit: contact was lost during
        # the pull, whatever the other pad happens to be touching now.
        return "slipping", None
    if held == 2:
        return "engaged_on_part", None
    if held == 1:
        return "one_pad_only", None
    if parked == 2:
        return "insufficient_evidence", "no_closure_commanded"
    return "empty_closed", None


# --------------------- measured quantities and reasons ---------------------
def measured(data):
    """All four quantities as (value, named reason) pairs plus their ratio."""
    tcp = data.get("tcp_reference")
    command = data.get("motion_command")
    tcp_end = data.get("tcp_end")
    part_start = data.get("part_start")
    part_end = data.get("part_end")

    # commanded displacement: |target - measured reference|
    target = _vec(command, "target_position_world", 3)
    ref = _vec(tcp, "position_world", 3)
    if target is None:
        commanded, why_commanded = None, "command_not_attributable"
    elif ref is None:
        commanded, why_commanded = None, "no_tcp_reference"
    else:
        commanded, why_commanded = _dist(ref, target), None

    # achieved displacement: needs a second TCP sample strictly later
    later = _vec(tcp_end, "position_world", 3)
    ref_gap, end_gap = _gap(tcp), _gap(tcp_end)
    if ref is None:
        achieved, why_achieved = None, "no_tcp_reference"
    elif later is None:
        achieved, why_achieved = None, "no_second_tcp_sample"
    elif ref_gap is None or end_gap is None or not end_gap < ref_gap:
        achieved, why_achieved = None, "no_second_tcp_sample"
    else:
        achieved, why_achieved = _dist(ref, later), None

    # ratio: only meaningful when both distances are measured and the command
    # actually asked for travel
    ratio, why_ratio = None, None
    if achieved is None:
        why_ratio = why_achieved
    elif commanded is None:
        why_ratio = why_commanded
    elif commanded > RATIO_MIN_COMMANDED_M:
        ratio = float(achieved / commanded)
    else:
        why_ratio = "zero_commanded_displacement"

    # articulated rotation: signed world-Z yaw change of two ordered estimates
    rotation = rotation_unc = None
    why_rotation = None
    if not isinstance(part_start, dict) and not isinstance(part_end, dict):
        why_rotation = "no_part_observation"
    elif not isinstance(part_start, dict) or not isinstance(part_end, dict):
        why_rotation = "no_second_part_observation"
    else:
        q0, q1 = _quat(part_start), _quat(part_end)
        g0, g1 = _gap(part_start), _gap(part_end)
        if q0 is None or q1 is None:
            why_rotation = "no_part_orientation"
        elif g0 is None or g1 is None or g0 == g1 or not g1 < g0:
            why_rotation = "part_order_unknown"
        else:
            delta = _wrap_deg(_yaw_deg(q1) - _yaw_deg(q0))
            if not math.isfinite(delta):
                why_rotation = "no_part_orientation"
            else:
                rotation = delta
                tilt = max(0.0, _quat_angle_deg(q0, q1) - abs(delta))
                uncert = math.sqrt(2.0 * PER_PART_ROT_DEG * PER_PART_ROT_DEG
                                   + 0.0625 * tilt * tilt)
                rotation_unc = min(ROT_UNCERTAINTY_MAX_DEG, uncert)

    return (commanded, why_commanded, achieved, why_achieved,
            ratio, why_ratio, rotation, rotation_unc, why_rotation)


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    start = _list2(data.get("aperture_start_rad"))
    end = _list2(data.get("aperture_end_rad"))

    if start is not None and end is not None:
        change = (float(end[0] - start[0]), float(end[1] - start[1]))
        states = (pad_state(end[0]), pad_state(end[1]))
    else:
        change = (0.0, 0.0)
        raw = end if end is not None else (None, None)
        states = (pad_state(raw[0]), pad_state(raw[1]))

    engagement, reason = decide(start, end, data.get("motion_command"))

    (commanded, why_commanded, achieved, why_achieved,
     ratio, why_ratio, rotation, rotation_unc, why_rotation) = measured(data)

    return {
        "engagement": engagement,
        "not_decided_reason": reason,
        "aperture_change_rad": {"left": change[0], "right": change[1]},
        "per_pad": {
            "left": {"aperture_change_rad": change[0], "state": states[0]},
            "right": {"aperture_change_rad": change[1], "state": states[1]},
        },
        "commanded_displacement_m": commanded,
        "achieved_displacement_m": achieved,
        "displacement_ratio": ratio,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "unavailable": {
            "commanded_displacement_m": why_commanded,
            "achieved_displacement_m": why_achieved,
            "displacement_ratio": why_ratio,
            "joint_rotation_deg": why_rotation,
        },
    }
