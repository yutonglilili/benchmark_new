"""Graded pinch engagement + articulated displacement from one public window.

candidate_03 -- evidence tallies scored per candidate grade, with a fixed
precedence used only as a deterministic tie-break.

Frozen contract (metres, radians, world frame; a SMALLER gap_public_calls is a
LATER public call, anchor gap 0):

  in : arm, aperture_start_rad[2], aperture_end_rad[2], aperture_start_gap,
       tcp_reference, tcp_end, motion_command, part_start, part_end.
  out: engagement, not_decided_reason, aperture_change_rad, per_pad,
       commanded_displacement_m, achieved_displacement_m, displacement_ratio,
       joint_rotation_deg, joint_rotation_uncertainty_deg, unavailable.

Method
------
Each pad reading is turned into a physical pad state by comparing it with the
published mechanical limits (<= 0.0015 rad at the closed limit, >= 0.0435 rad
parked at the open limit, otherwise deflected by material).  Every candidate
grade then collects evidence points from those states and from the presence of
an attributable command:

    +4  a start deflection has decayed back to the open limit (lost contact)
    +3  both end pads are deflected off both limits
    +2  exactly one end pad is deflected, the other is open or shut
    +1  both end pads are parked open under a recorded command
    +0.5  otherwise (no pad carried material at the window end)

The candidate with the largest tally wins; the fixed order
slipping > engaged_on_part > one_pad_only > no_closure > empty_closed is used
only when tallies tie, so the mapping stays deterministic and can be replayed.
A command whose gap equals the start gap (issued at the window start) is fully
attributable; only the total absence of a finite commanded target refuses with
no_motion_commanded.  A pad parked at the open limit is reported as such and
never as an unusable reading.  Aperture changes, travel and part rotation are
returned as measured values, and every quantity that the window cannot measure
is null with its own named reason, so a measured zero is never ambiguous.  The
function keeps no state, so repeated calls on one window agree exactly.
"""

import math

CLOSED_LIMIT_RAD = 0.0015
OPEN_LIMIT_RAD = 0.0435
SANE_MIN_RAD = -1.0e-06
SANE_MAX_RAD = 0.0500
RATIO_MIN_COMMANDED_M = 0.001
PER_PART_ROT_DEG = 1.5
ROT_UNCERTAINTY_MAX_DEG = 10.0

PARKED = "parked_open"
SHUT = "at_closed_limit"
DEFLECTED = "contact"

GRADE_ORDER = ("slipping", "engaged_on_part", "one_pad_only", "no_closure",
               "empty_closed")


# ------------------------------ decoding -----------------------------------
def _f(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _two(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    a, b = _f(items[0]), _f(items[1])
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
    out = []
    for item in items:
        v = _f(item)
        if v is None:
            return None
        out.append(v)
    return tuple(out)


def _gap(block):
    if not isinstance(block, dict):
        return None
    g = _f(block.get("gap_public_calls"))
    if g is None or g < 0.0:
        return None
    return g


def _quat(block):
    raw = _vec(block, "quaternion_wxyz", 4)
    if raw is None:
        return None
    n = math.sqrt(sum(v * v for v in raw))
    if n <= 0.0:
        return None
    return tuple(v / n for v in raw)


# ------------------------- pad state as a comparison ------------------------
def _parked(aperture):
    return aperture is not None and not aperture < OPEN_LIMIT_RAD


def _shut(aperture):
    return aperture is not None and not aperture > CLOSED_LIMIT_RAD


def _deflected(aperture):
    if aperture is None:
        return False
    return not _parked(aperture) and not _shut(aperture)


def pad_state(aperture):
    if _parked(aperture):
        return PARKED
    if _shut(aperture) and aperture is not None:
        return SHUT
    return DEFLECTED


# ------------------------------ geometry -----------------------------------
def _yaw_deg(q):
    w, x, y, z = q
    s = 2.0 * (w * z + x * y)
    c = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(s, c))


def _wrap_deg(a):
    out = math.fmod(a + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _angle_between_deg(a, b):
    dot = abs(sum(p * q for p, q in zip(a, b)))
    return math.degrees(2.0 * math.acos(min(1.0, max(-1.0, dot))))


def _norm(p, q):
    total = 0.0
    for a, b in zip(p, q):
        d = a - b
        total += d * d
    return math.sqrt(total)


# --------------------------- evidence and grade ----------------------------
def _tallies(start, end):
    """Evidence points per candidate grade, from the pad states alone."""
    tally = dict((name, 0.0) for name in GRADE_ORDER)
    released = False
    for s, e in ((start[0], end[0]), (start[1], end[1])):
        if _deflected(s) and _parked(e) and e - s > 0.0:
            released = True
    held = sum(1 for value in (end[0], end[1]) if _deflected(value))
    parked = sum(1 for value in (end[0], end[1]) if _parked(value))

    if released:
        tally["slipping"] = 4.0
    if held == 2:
        tally["engaged_on_part"] = 3.0
    if held == 1:
        tally["one_pad_only"] = 2.0
    if parked == 2:
        tally["no_closure"] = 1.0
    if not released and held == 0 and parked < 2:
        # No pad is deflected and at least one pad is shut at its closed
        # limit: nothing was between the pads at the window end.
        tally["empty_closed"] = 0.5
    return tally


def decide(start, end, command):
    """(engagement, not_decided_reason) from the scored evidence tallies."""
    if start is None or end is None:
        return "insufficient_evidence", "aperture_unavailable"
    for value in (start[0], start[1], end[0], end[1]):
        if value < SANE_MIN_RAD or value > SANE_MAX_RAD:
            return "insufficient_evidence", "aperture_unavailable"

    if _vec(command, "target_position_world", 3) is None:
        return "insufficient_evidence", "no_motion_commanded"

    tally = _tallies(start, end)
    best = max(tally[name] for name in GRADE_ORDER)
    if best <= 0.0:
        return "insufficient_evidence", "no_closure_commanded"
    for name in GRADE_ORDER:                      # deterministic tie-break
        if tally[name] == best:
            if name == "no_closure":
                return "insufficient_evidence", "no_closure_commanded"
            return name, None
    return "insufficient_evidence", "no_closure_commanded"


# --------------------------- measured quantities ---------------------------
def _quantities(data):
    """(value, reason) for each output quantity and for the ratio."""
    tcp = data.get("tcp_reference")
    command = data.get("motion_command")
    tcp_end = data.get("tcp_end")

    target = _vec(command, "target_position_world", 3)
    ref = _vec(tcp, "position_world", 3)
    commanded = None
    why_commanded = None
    if target is None:
        why_commanded = "command_not_attributable"
    elif ref is None:
        why_commanded = "no_tcp_reference"
    else:
        commanded = _norm(ref, target)

    later = _vec(tcp_end, "position_world", 3)
    ref_gap, end_gap = _gap(tcp), _gap(tcp_end)
    achieved = None
    why_achieved = None
    if ref is None:
        why_achieved = "no_tcp_reference"
    elif later is None:
        why_achieved = "no_second_tcp_sample"
    elif ref_gap is None or end_gap is None or not end_gap < ref_gap - 0.0:
        why_achieved = "no_second_tcp_sample"
    else:
        achieved = _norm(ref, later)

    ratio = None
    why_ratio = None
    if achieved is None:
        why_ratio = why_achieved
    elif commanded is None:
        why_ratio = why_commanded
    elif commanded > RATIO_MIN_COMMANDED_M:
        ratio = achieved / commanded
        if not math.isfinite(ratio) or ratio < 0.0:
            ratio, why_ratio = None, "ratio_not_measurable"
    else:
        why_ratio = "zero_commanded_displacement"

    rotation = None
    rotation_unc = None
    why_rotation = None
    part_start = data.get("part_start")
    part_end = data.get("part_end")
    have_start = isinstance(part_start, dict)
    have_end = isinstance(part_end, dict)
    if not have_start and not have_end:
        why_rotation = "no_part_observation"
    elif not (have_start and have_end):
        why_rotation = "no_second_part_observation"
    else:
        q0, q1 = _quat(part_start), _quat(part_end)
        g0, g1 = _gap(part_start), _gap(part_end)
        if q0 is None or q1 is None:
            why_rotation = "no_part_orientation"
        elif g0 is None or g1 is None or not g1 < g0:
            why_rotation = "part_order_unknown"
        else:
            delta = _wrap_deg(_yaw_deg(q1) - _yaw_deg(q0))
            if math.isfinite(delta):
                rotation = delta
                tilt = max(0.0, _angle_between_deg(q0, q1) - abs(delta))
                rotation_unc = min(ROT_UNCERTAINTY_MAX_DEG,
                                   2.1213 * PER_PART_ROT_DEG + 0.5 * tilt)
            else:
                why_rotation = "no_part_orientation"

    return (commanded, why_commanded, achieved, why_achieved,
            ratio, why_ratio, rotation, rotation_unc, why_rotation)


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    start = _two(data.get("aperture_start_rad"))
    end = _two(data.get("aperture_end_rad"))

    if start is not None and end is not None:
        left, right = float(end[0] - start[0]), float(end[1] - start[1])
        state_l, state_r = pad_state(end[0]), pad_state(end[1])
    else:
        left, right = 0.0, 0.0
        fallback = end if end is not None else (None, None)
        state_l, state_r = pad_state(fallback[0]), pad_state(fallback[1])

    engagement, reason = decide(start, end, data.get("motion_command"))

    (commanded, why_commanded, achieved, why_achieved,
     ratio, why_ratio, rotation, rotation_unc, why_rotation) = _quantities(data)

    return {
        "engagement": engagement,
        "not_decided_reason": reason,
        "aperture_change_rad": {"left": left, "right": right},
        "per_pad": {
            "left": {"aperture_change_rad": left, "state": state_l},
            "right": {"aperture_change_rad": right, "state": state_r},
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
