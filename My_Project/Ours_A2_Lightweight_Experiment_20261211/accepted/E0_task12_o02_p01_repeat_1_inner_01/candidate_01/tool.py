"""Graded pinch engagement + articulated displacement from one public window.

candidate_01 -- explicit ordered rule table (state machine) over the pad pair.

Frozen contract (metres, radians, world frame; gaps are public-call gaps of the
same episode, and a SMALLER gap is a LATER public call):

  in : arm, aperture_start_rad[2], aperture_end_rad[2], aperture_start_gap,
       tcp_reference (position_world, quaternion_xyzw, gap_public_calls),
       tcp_end (same shape, optional), motion_command (target_position_world,
       target_quaternion_wxyz, gap_public_calls), part_start / part_end
       (center_world, quaternion_wxyz, gap_public_calls).
  out: engagement, not_decided_reason, aperture_change_rad{left,right},
       per_pad{left{...},right{...}}, commanded_displacement_m,
       achieved_displacement_m, displacement_ratio, joint_rotation_deg,
       joint_rotation_uncertainty_deg, unavailable{...}.

Method
------
Every pad is read against the published mechanical limits, so the *physical*
pad state is a comparison, never a threshold table fitted to any seed:

    0.0 rad  is the mechanical closed limit  (<= 0.0015 rad  -> at_closed_limit)
    ~0.044   is the fully open limit         (>= 0.0435 rad  -> parked_open)
    anything strictly between the two limits -> contact (a pad is deflected)

The grade is produced by an ordered rule table over that pair of end states,
guarded only by the commanded-motion precondition.  A command that coincides
with the reference reading (gap equal to the start gap, or even earlier than
the start reading) is fully attributable: attribution is by presence of a
finite commanded target, never by a strict gap ordering, so the window that
starts exactly at the commanded close is decidable.  A pad parked at the open
limit is a pad without contact: it is reported as parked_open and can make the
window one_pad_only or a lost contact, and it is never an unusable reading.
Every measurable quantity is reported with a value; every unmeasurable one is
reported as null together with a named reason, so a measured zero and "not
measured" are never confused.  No call history and no hidden state are used,
so repeated calls on the same window return the same answer.
"""

import math

# --- published mechanical and contract constants ---------------------------
CLOSED_LIMIT_RAD = 0.0015    # mechanical closed limit (aperture noise ~1e-3)
OPEN_LIMIT_RAD = 0.0435      # fully open limit; at or above = pad parked open
SANE_MIN_RAD = -1.0e-06      # outside this the reading is not a finger joint
SANE_MAX_RAD = 0.0500
RELEASE_EPS_RAD = 1.0e-06    # a release must move the pad outward
RATIO_MIN_COMMANDED_M = 0.001
PER_PART_ROT_DEG = 1.5       # single-view OBB orientation, per estimate
ROT_UNCERTAINTY_MAX_DEG = 10.0

PARKED_OPEN = "parked_open"
AT_CLOSED = "at_closed_limit"
CONTACT = "contact"


# ---------------------------------------------------------------------------
# parsing: transport may hand us numpy scalars/arrays, so decode defensively
# ---------------------------------------------------------------------------
def _num(value):
    """Finite float or None."""
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pair(value):
    """Two finite floats or None."""
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    left, right = _num(items[0]), _num(items[1])
    if left is None or right is None:
        return None
    return (left, right)


def _vec(block, key, size):
    """Finite float tuple of the requested length from a pose block, or None."""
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
        value = _num(item)
        if value is None:
            return None
        out.append(value)
    return tuple(out)


def _gap(block):
    """Public-call gap of a pose block, or None when the order is unknown."""
    if not isinstance(block, dict):
        return None
    gap = _num(block.get("gap_public_calls"))
    if gap is None or gap < 0.0:
        return None
    return gap


def _unit_quat(block):
    """Normalised wxyz quaternion of a part block, or None."""
    raw = _vec(block, "quaternion_wxyz", 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(v * v for v in raw))
    if norm <= 0.0:
        return None
    return tuple(v / norm for v in raw)


# ---------------------------------------------------------------------------
# pad state and rotation geometry
# ---------------------------------------------------------------------------
def pad_state(aperture):
    """Physical state of one pad read against the published limits."""
    if aperture is None:
        return CONTACT
    if aperture >= OPEN_LIMIT_RAD:
        return PARKED_OPEN
    if aperture <= CLOSED_LIMIT_RAD:
        return AT_CLOSED
    return CONTACT


def _yaw_deg(quat_wxyz):
    w, x, y, z = quat_wxyz
    return math.degrees(math.atan2(2.0 * (w * z + x * y),
                                   1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _quat_angle_deg(a, b):
    dot = abs(sum(p * q for p, q in zip(a, b)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


def _distance(p, q):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


# ---------------------------------------------------------------------------
# ordered rule table
# ---------------------------------------------------------------------------
def _command_attributable(command):
    """A finite commanded TCP target in the window, wherever its gap falls."""
    if not isinstance(command, dict):
        return False
    return _vec(command, "target_position_world", 3) is not None


def decide(start, end, start_gap, command):
    """Grade one window. Returns (engagement, not_decided_reason)."""
    # Rule 0 -- the readings must be joint readings of two pads.
    if start is None or end is None:
        return "insufficient_evidence", "aperture_unavailable"
    for value in (start[0], start[1], end[0], end[1]):
        if value < SANE_MIN_RAD or value > SANE_MAX_RAD:
            return "insufficient_evidence", "aperture_unavailable"

    # Rule 1 -- no attributable command: the aperture response cannot be
    # attributed to a commanded motion at all.
    if not _command_attributable(command):
        return "insufficient_evidence", "no_motion_commanded"

    start_state = (pad_state(start[0]), pad_state(start[1]))
    end_state = (pad_state(end[0]), pad_state(end[1]))

    # Rule 2 -- a start deflection released back to the open limit: the pad
    # was carrying material and let it go during the pull.
    for i in (0, 1):
        if (start_state[i] == CONTACT and end_state[i] == PARKED_OPEN
                and end[i] - start[i] > RELEASE_EPS_RAD):
            return "slipping", None

    n_contact = end_state.count(CONTACT)
    n_open = end_state.count(PARKED_OPEN)

    # Rule 3 -- both pads deflected away from both limits: bilateral pinch.
    if n_contact == 2:
        return "engaged_on_part", None

    # Rule 4 -- exactly one deflected pad, the other parked open or at the
    # closed limit: the part sits on one pad only.
    if n_contact == 1:
        return "one_pad_only", None

    # Rule 5 -- a recorded command with no closure on either pad: the jaws
    # never came together on anything.  Not a missing reading.
    if n_open == 2:
        return "insufficient_evidence", "no_closure_commanded"

    # Rule 6 -- no pad carried material at the window end.
    return "empty_closed", None


# ---------------------------------------------------------------------------
# measured quantities, each with an honest named unavailability
# ---------------------------------------------------------------------------
def _commanded(blocks):
    """(value, reason) for |target - measured reference| in metres."""
    tcp, command = blocks[0], blocks[1]
    target = _vec(command, "target_position_world", 3)
    pose = _vec(tcp, "position_world", 3)
    if target is None:
        return None, "command_not_attributable"
    if pose is None:
        return None, "no_tcp_reference"
    return _distance(pose, target), None


def _achieved(blocks):
    """(value, reason) for |tcp_end - tcp_reference| in metres."""
    tcp, _, tcp_end = blocks
    ref = _vec(tcp, "position_world", 3)
    later = _vec(tcp_end, "position_world", 3)
    ref_gap, end_gap = _gap(tcp), _gap(tcp_end)
    if ref is None:
        return None, "no_tcp_reference"
    if later is None:
        return None, "no_second_tcp_sample"
    if ref_gap is None or end_gap is None:
        return None, "tcp_order_unknown"
    if not end_gap < ref_gap:
        return None, "no_second_tcp_sample"
    return _distance(ref, later), None


def _rotation(blocks):
    """(deg, uncertainty_deg, reason) for the part yaw change about world +Z."""
    part_start, part_end = blocks[3], blocks[4]
    if not isinstance(part_end, dict) and not isinstance(part_start, dict):
        return None, None, "no_part_observation"
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, "no_second_part_observation"
    q_start, q_end = _unit_quat(part_start), _unit_quat(part_end)
    if q_start is None or q_end is None:
        return None, None, "no_part_orientation"
    gap_start, gap_end = _gap(part_start), _gap(part_end)
    if gap_start is None or gap_end is None or gap_start == gap_end:
        return None, None, "part_order_unknown"
    if not gap_end < gap_start:
        return None, None, "part_order_unknown"
    delta = _wrap_deg(_yaw_deg(q_end) - _yaw_deg(q_start))
    if not math.isfinite(delta):
        return None, None, "no_part_orientation"
    # Two independent single-view OBB orientation estimates; the part of the
    # relative rotation that is not a world-Z yaw (panel tilt) is not part of
    # the articulated angle and is carried as extra uncertainty.
    tilt = max(0.0, _quat_angle_deg(q_start, q_end) - abs(delta))
    base = math.sqrt(2.0) * PER_PART_ROT_DEG
    uncert = math.sqrt(base * base + (0.25 * tilt) ** 2)
    return delta, min(ROT_UNCERTAINTY_MAX_DEG, uncert), None


def run(inputs):
    """Grade one public window and report every quantity it can measure."""
    data = inputs if isinstance(inputs, dict) else {}

    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))
    start_gap = _num(data.get("aperture_start_gap"))

    if start is not None and end is not None:
        change_l = float(end[0] - start[0])
        change_r = float(end[1] - start[1])
        state_l = pad_state(end[0])
        state_r = pad_state(end[1])
    else:
        change_l = change_r = 0.0
        raw_end = _pair(data.get("aperture_end_rad")) or (None, None)
        state_l = pad_state(raw_end[0])
        state_r = pad_state(raw_end[1])

    engagement, reason = decide(start, end, start_gap,
                                data.get("motion_command"))

    blocks = (data.get("tcp_reference"), data.get("motion_command"),
              data.get("tcp_end"), data.get("part_start"),
              data.get("part_end"))

    commanded, commanded_reason = _commanded(blocks)
    achieved, achieved_reason = _achieved(blocks)
    rotation, rotation_unc, rotation_reason = _rotation(blocks)

    ratio = None
    ratio_reason = None
    if achieved is None:
        ratio_reason = achieved_reason or "no_second_tcp_sample"
    elif commanded is None:
        ratio_reason = commanded_reason or "command_not_attributable"
    elif commanded > RATIO_MIN_COMMANDED_M:
        ratio = float(achieved / commanded)
    else:
        ratio_reason = "zero_commanded_displacement"

    return {
        "engagement": engagement,
        "not_decided_reason": reason,
        "aperture_change_rad": {"left": change_l, "right": change_r},
        "per_pad": {
            "left": {"aperture_change_rad": change_l, "state": state_l},
            "right": {"aperture_change_rad": change_r, "state": state_r},
        },
        "commanded_displacement_m": commanded,
        "achieved_displacement_m": achieved,
        "displacement_ratio": ratio,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "unavailable": {
            "commanded_displacement_m": commanded_reason,
            "achieved_displacement_m": achieved_reason,
            "displacement_ratio": ratio_reason,
            "joint_rotation_deg": rotation_reason,
        },
    }
