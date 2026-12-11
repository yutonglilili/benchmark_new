"""Pinch/articulated engagement estimator from one public window.

candidate_02 - per-pad deflection accounting with an explicit ordered
decision matrix.

The window is treated as one short experiment: two pads, a measured aperture
before it and after it, one measured TCP pose, one commanded TCP target and at
most two ordered part captures.  Metres and radians, world frame, gaps in
public calls of the same episode where a LARGER gap is an EARLIER call.

Method:

1. parse the window into readable numbers only (a missing reading stays None,
   it is never replaced by a zero);
2. account for each pad separately: its end deflection from the mechanical
   closed limit, its end state (closed / loaded / open against the published
   Lift2 finger limits 0.0-0.044 rad), and whether it released material that it
   held at the window start;
3. look the pair of end states up in an ordered decision matrix, with the two
   adaptive entries (closed+open, open+open) resolved by the release and
   command evidence;
4. report every quantity the window can measure and give each quantity it
   cannot measure its own name.

Nothing here depends on call history, on an internal model of the part or on
hidden contact state, so repeated calls on the same window return the same
grade and the same names.  A command recorded at the window start (gap equal
to the start reading's gap) is inside the window and is never a refusal; a pad
parked at the open limit is decisive ("no contact on that pad"), never an
unusable aperture reading.
"""

import math

# Published Lift2 finger limits (radians) and reading sanity band.
CLOSED_LIMIT = 0.0015
OPEN_LIMIT = 0.0435
READING_MIN = -0.000001
READING_MAX = 0.050000

PART_VIEW_UNCERTAINTY_DEG = 1.5
NON_YAW_PENALTY = 0.5

# --- ordered decision matrix over the pair of END pad states --------------
MATRIX = {
    ("closed", "closed"): ("empty_closed", None),
    ("closed", "loaded"): ("one_pad_only", None),
    ("loaded", "closed"): ("one_pad_only", None),
    ("loaded", "loaded"): ("engaged_on_part", None),
    ("open", "loaded"): ("one_pad_only", None),
    ("loaded", "open"): ("one_pad_only", None),
}
ADAPTIVE = (("closed", "open"), ("open", "closed"), ("open", "open"))

NAMED = {
    "achieved": ("no_second_ordered_tcp_sample_in_window: the frozen window "
                 "carries a single measured TCP pose, so travel cannot be "
                 "measured (null, never zero)"),
    "ratio": ("achieved_displacement_not_measurable: the ratio needs a measured "
              "achieved displacement, which one TCP sample cannot supply"),
    "hinge": ("hinge_radius_not_identifiable_from_one_window: one TCP sample "
              "and at most one distinct part capture cannot separate the hinge "
              "radius from pad compliance"),
}


# --- reading helpers ------------------------------------------------------
def number(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def pair(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    left, right = number(items[0]), number(items[1])
    if left is None or right is None:
        return None
    return (left, right)


def triple(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 3:
        return None
    out = []
    for item in items:
        got = number(item)
        if got is None:
            return None
        out.append(got)
    return tuple(out)


def quaternion(block):
    if not isinstance(block, dict):
        return None
    raw = block.get("quaternion_wxyz")
    if raw is None:
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != 4:
        return None
    values = []
    for item in items:
        got = number(item)
        if got is None:
            return None
        values.append(got)
    norm = math.sqrt(sum(v * v for v in values))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return tuple(v / norm for v in values)


def gap_of(block):
    if not isinstance(block, dict):
        return None
    return number(block.get("gap_public_calls"))


# --- pad accounting -------------------------------------------------------
def pad_state(aperture):
    """Publish-limit state of one pad at one reading."""
    if aperture <= CLOSED_LIMIT:
        return "closed"
    if aperture >= OPEN_LIMIT:
        return "open"
    return "loaded"


def pad_account(start_rad, end_rad):
    """Per-pad record: measured change, end state, release of earlier material."""
    state_start = pad_state(start_rad)
    state_end = pad_state(end_rad)
    return {
        "start": start_rad,
        "end": end_rad,
        "change": end_rad - start_rad,
        "deflection": end_rad - CLOSED_LIMIT,
        "from_limit": end_rad - OPEN_LIMIT,
        "state_end": state_end,
        "held_at_start": state_start == "loaded",
        "released": state_start == "loaded" and state_end != "loaded",
    }


def command_in_window(command, start_gap):
    """The recorded command belongs to this window (start-of-window counts)."""
    if not isinstance(command, dict):
        return False
    command_gap = gap_of(command)
    if command_gap is None or start_gap is None:
        return True
    return command_gap <= start_gap + 1e-9


def decide(left, right, start_gap, command):
    """Ordered decision over the end-state pair. Returns (grade, reason)."""
    states = (left["state_end"], right["state_end"])
    carried = left["held_at_start"] or right["held_at_start"]

    if states in MATRIX:
        grade, reason = MATRIX[states]
        # A closed pad next to a loaded pad is one-sided contact; a loaded pad
        # next to a closed pad is the same situation mirrored.  Nothing to add.
        return grade, reason

    if states in ADAPTIVE:
        if states == ("open", "open"):
            # Nothing is held between two open pads.
            if not command_in_window(command, start_gap):
                return "insufficient_evidence", "no_motion_commanded"
            if carried:
                return "slipping", None
            return "insufficient_evidence", "no_closure_under_command"
        # One pad shut on nothing, one pad parked open: nothing was gripped
        # unless a pad still carried material at the start and lost it here.
        if carried:
            return "slipping", None
        return "empty_closed", None

    # Unreachable for the three states above; keep the contract honest.
    return "insufficient_evidence", "contradictory_evidence"


def classify(start, end, start_gap, command):
    """Readability guard, then the ordered decision. Returns (grade, reason)."""
    if start is None or end is None:
        return "insufficient_evidence", "aperture_unavailable"

    readings = (start[0], start[1], end[0], end[1])
    if any(value < READING_MIN or value > READING_MAX for value in readings):
        return "insufficient_evidence", "contradictory_evidence"

    left = pad_account(start[0], end[0])
    right = pad_account(start[1], end[1])
    return decide(left, right, start_gap, command)


# --- displacement accounting ---------------------------------------------
def separation(p, q):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


def commanded_travel(tcp, command, start_gap):
    """(|measured TCP - commanded target|, None) or (None, named reason)."""
    if not isinstance(tcp, dict):
        return None, "no_measured_tcp_pose_in_window"
    pose = triple(tcp.get("position_world"))
    if pose is None:
        return None, "measured_tcp_pose_unreadable"
    if not isinstance(command, dict):
        return None, "no_commanded_target_in_window"
    target = triple(command.get("target_position_world"))
    if target is None:
        return None, "commanded_target_unreadable"

    tcp_gap, command_gap = gap_of(tcp), gap_of(command)
    if tcp_gap is None or command_gap is None:
        return None, "tcp_and_command_call_order_unknown"
    if start_gap is not None:
        if tcp_gap > start_gap + 1e-9 or command_gap > start_gap + 1e-9:
            return None, "tcp_or_command_recorded_before_the_window"
    if tcp_gap <= command_gap:
        return None, "measured_tcp_pose_does_not_precede_the_command"
    return separation(pose, target), None


# --- articulated rotation -------------------------------------------------
def rotation_matrix(quat_wxyz):
    """R (rows) mapping part-local vectors to world for a WXYZ quaternion."""
    w, x, y, z = quat_wxyz
    return (
        (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)),
        (2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)),
        (2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)),
    )


def heading_deg(matrix):
    """World +Z yaw of the part's first in-plane axis, in degrees."""
    return math.degrees(math.atan2(matrix[1][0], matrix[0][0]))


def wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def rotation_angle_deg(a, b):
    dot = abs(sum(p * q for p, q in zip(a, b)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


def articulated_rotation(part_start, part_end):
    """(deg, uncertainty_deg, None) or (None, None, named reason)."""
    first = quaternion(part_start)
    second = quaternion(part_end)
    if first is None and second is None:
        return None, None, "part_not_observed_in_window"
    if first is None or second is None:
        return None, None, "only_one_part_capture_in_window"

    first_gap, second_gap = gap_of(part_start), gap_of(part_end)
    if first_gap is None or second_gap is None:
        return None, None, "part_capture_order_unknown"
    if abs(first_gap - second_gap) <= 1e-9:
        return None, None, ("part_start_and_part_end_are_one_capture: the "
                            "window carries a single part estimate")

    if first_gap > second_gap:
        earlier, later = first, second
    else:
        earlier, later = second, first

    delta = wrap_deg(heading_deg(rotation_matrix(later))
                     - heading_deg(rotation_matrix(earlier)))
    off_axis = max(0.0, rotation_angle_deg(earlier, later) - abs(delta))
    uncertainty = math.sqrt((2.0 * PART_VIEW_UNCERTAINTY_DEG) ** 2
                            + (NON_YAW_PENALTY * off_axis) ** 2)
    return delta, uncertainty, None


# --- top level -----------------------------------------------------------
def unknown_window():
    """Schema-valid honest unknown used only when the window cannot be read."""
    reasons = {
        "commanded_displacement_m": "estimator_failed_to_read_the_window",
        "achieved_displacement_m": NAMED["achieved"],
        "displacement_ratio": NAMED["ratio"],
        "joint_rotation_deg": "estimator_failed_to_read_the_window",
        "joint_rotation_uncertainty_deg": "estimator_failed_to_read_the_window",
        "hinge_radius_m": NAMED["hinge"],
    }
    return {
        "engagement": "insufficient_evidence",
        "not_decided_reason": "contradictory_evidence",
        "aperture_change_rad": {"left": 0.0, "right": 0.0},
        "commanded_displacement_m": None,
        "achieved_displacement_m": None,
        "displacement_ratio": None,
        "joint_rotation_deg": None,
        "joint_rotation_uncertainty_deg": None,
        "commanded_displacement_reason": "estimator_failed_to_read_the_window",
        "achieved_displacement_reason": NAMED["achieved"],
        "displacement_ratio_reason": NAMED["ratio"],
        "joint_rotation_reason": "estimator_failed_to_read_the_window",
        "hinge_radius_m": None,
        "hinge_radius_reason": NAMED["hinge"],
        "unavailable_reasons": reasons,
    }


def estimate(data):
    start = pair(data.get("aperture_start_rad"))
    end = pair(data.get("aperture_end_rad"))
    start_gap = number(data.get("aperture_start_gap"))
    command = data.get("motion_command")

    engagement, reason = classify(start, end, start_gap, command)

    if start is None or end is None:
        change = {"left": 0.0, "right": 0.0}
    else:
        change = {"left": float(end[0] - start[0]),
                  "right": float(end[1] - start[1])}

    commanded, commanded_reason = commanded_travel(
        data.get("tcp_reference"), command, start_gap)
    achieved, achieved_reason = None, NAMED["achieved"]
    ratio, ratio_reason = None, NAMED["ratio"]
    rotation, rotation_unc, rotation_reason = articulated_rotation(
        data.get("part_start"), data.get("part_end"))
    hinge, hinge_reason = None, NAMED["hinge"]

    reasons = {}
    entries = (
        ("commanded_displacement_m", commanded, commanded_reason),
        ("achieved_displacement_m", achieved, achieved_reason),
        ("displacement_ratio", ratio, ratio_reason),
        ("joint_rotation_deg", rotation, rotation_reason),
        ("hinge_radius_m", hinge, hinge_reason),
    )
    for name, value, why in entries:
        if value is None and why is not None:
            reasons[name] = why
    if rotation is None and rotation_reason is not None:
        reasons["joint_rotation_uncertainty_deg"] = rotation_reason

    return {
        "engagement": engagement,
        "not_decided_reason": reason,
        "aperture_change_rad": change,
        "commanded_displacement_m": commanded,
        "achieved_displacement_m": achieved,
        "displacement_ratio": ratio,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "commanded_displacement_reason": commanded_reason,
        "achieved_displacement_reason": achieved_reason,
        "displacement_ratio_reason": ratio_reason,
        "joint_rotation_reason": rotation_reason,
        "hinge_radius_m": hinge,
        "hinge_radius_reason": hinge_reason,
        "unavailable_reasons": reasons,
    }


def run(inputs):
    """One object, no rejection branch: the graded decision plus measurements."""
    data = inputs if isinstance(inputs, dict) else {}
    try:
        return estimate(data)
    except Exception:
        return unknown_window()
