"""Pinch commit decision from recorded Lift2 gripper telemetry.

Candidate 03 - per-pad evidence records with dual-boundary margins, logical
propositions and a material-implication trust judgement.

Method
------
For each measured left-gripper pad aperture (20D joint-state entries 16 and 17)
an evidence record is built that carries the two signed boundary margins of the
declared finger model:

    floor_margin_rad = aperture - finger_contact_epsilon_rad
    open_margin_rad  = finger_open_limit_rad - aperture

A pad "stopped on an object" exactly when both margins are strictly positive
(aperture strictly above the contact floor and strictly below the open limit);
a pad with floor_margin_rad <= 0 closed to the empty-closed position, and a pad
with open_margin_rad <= 0 is at or beyond the fully open limit.  Because a
difference of two finite floats keeps the sign of the exact difference, these
strict margin tests reproduce the frozen strict interval membership exactly; no
tolerance band is applied.

From those records the candidate evaluates predicates over the evidence set
(any_stopped, all_stopped, all_at_open) and resolves grip_state with the
contract's precedence ladder open > bilateral > unilateral > empty.  The action
follows the frozen count ladder and the reported in-hand flag is judged with the
material implication "reported in-hand implies both pads stopped on an object",
evaluated as a small truth table so a report is only trusted when measurement
supports it.  A final consistency check verifies that the number of stopped
evidence records matches both the ladder state and the reported pinch count;
because the checks are equivalent for finite inputs this can only fire on
uninterpretable values.
"""

REQUIRED_FIELDS = (
    "joint_positions_20",
    "finger_contact_epsilon_rad",
    "finger_open_limit_rad",
    "close_command_contact",
    "in_hand_reported",
)

JOINT_COUNT = 20
FINGER_INDEX = {"left": 16, "right": 17}

PINCH_COUNT_BY_STATE = {"open": 0, "empty": 0, "unilateral": 1, "bilateral": 2}
ACTION_LADDER = ("abandon", "reseat", "commit")  # indexed by pinch count 0, 1, 2


def _reject(reason):
    return {"rejected": True, "reason": str(reason)}


def _finite(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _flag(value):
    if isinstance(value, bool):
        return value
    if type(value).__name__ == "bool_":
        return bool(value)
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    return None


def _sequence(value):
    if isinstance(value, (list, tuple)):
        return list(value)
    if type(value).__name__ == "ndarray" and getattr(value, "ndim", None) == 1:
        return list(value)
    return None


def _pad_evidence(side, aperture, contact_floor, open_limit):
    floor_margin = aperture - contact_floor
    open_margin = open_limit - aperture
    if floor_margin > 0.0 and open_margin > 0.0:
        status = "stopped_on_object"
    elif floor_margin <= 0.0:
        status = "empty_closed"
    else:
        status = "never_touched"
    return {
        "side": side,
        "index": FINGER_INDEX[side],
        "aperture_rad": aperture,
        "floor_margin_rad": floor_margin,
        "open_margin_rad": open_margin,
        "status": status,
        "stopped": status == "stopped_on_object",
        "at_or_above_open_limit": open_margin <= 0.0,
    }


def _state_from_predicates(stopped_flags, at_open_flags):
    all_stopped = all(stopped_flags)
    any_stopped = any(stopped_flags)
    all_at_open = all(at_open_flags)
    if all_at_open:
        return "open"
    if all_stopped:
        return "bilateral"
    if any_stopped:
        return "unilateral"
    return "empty"


def _trust_truth_table(in_hand_reported, all_stopped):
    """Compatibility of the reported in-hand flag with the measured evidence."""
    table = {
        (False, False): True,   # nothing reported, nothing measured: compatible
        (False, True): True,    # nothing reported although both pads touched: compatible
        (True, False): False,   # in-hand reported without two stopped pads: not compatible
        (True, True): True,     # in-hand reported and both pads stopped: compatible
    }
    return table[(bool(in_hand_reported), bool(all_stopped))]


def run(inputs):
    if not isinstance(inputs, dict):
        return _reject("inputs must be a mapping of the declared fields")

    absent = [name for name in REQUIRED_FIELDS if name not in inputs]
    if absent:
        return _reject("missing required field(s): " + ", ".join(absent))

    contact_floor = _finite(inputs["finger_contact_epsilon_rad"])
    if contact_floor is None or contact_floor <= 0.0:
        return _reject("finger_contact_epsilon_rad must be a finite positive number")
    open_limit = _finite(inputs["finger_open_limit_rad"])
    if open_limit is None or open_limit <= 0.0:
        return _reject("finger_open_limit_rad must be a finite positive number")
    if contact_floor >= open_limit:
        return _reject(
            "uninterpretable finger model: finger_contact_epsilon_rad is not strictly "
            "below finger_open_limit_rad, so the contact band is empty"
        )

    close_contact = _flag(inputs["close_command_contact"])
    if close_contact is None:
        return _reject("close_command_contact must be a boolean report")
    in_hand_reported = _flag(inputs["in_hand_reported"])
    if in_hand_reported is None:
        return _reject("in_hand_reported must be a boolean report")

    raw_joints = inputs["joint_positions_20"]
    if raw_joints is None:
        return _reject(
            "joint_positions_20 is null: the joint read is unavailable, so the pads "
            "carry no measured evidence"
        )
    joints = _sequence(raw_joints)
    if joints is None:
        return _reject("joint_positions_20 must be a fixed-order sequence of 20 numbers")
    if len(joints) != JOINT_COUNT:
        return _reject(
            "joint_positions_20 must contain exactly %d entries, got %d"
            % (JOINT_COUNT, len(joints))
        )

    apertures = {}
    for side in ("left", "right"):
        index = FINGER_INDEX[side]
        aperture = _finite(joints[index])
        if aperture is None:
            return _reject(
                "joint entry %d (%s finger aperture) is not a finite number" % (index, side)
            )
        apertures[side] = aperture

    evidence = [
        _pad_evidence("left", apertures["left"], contact_floor, open_limit),
        _pad_evidence("right", apertures["right"], contact_floor, open_limit),
    ]
    stopped_flags = [record["stopped"] for record in evidence]
    at_open_flags = [record["at_or_above_open_limit"] for record in evidence]

    pinch_sides = sum(1 for flag in stopped_flags if flag)
    all_stopped = all(stopped_flags)
    grip_state = _state_from_predicates(stopped_flags, at_open_flags)

    expected = PINCH_COUNT_BY_STATE[grip_state]
    if expected != pinch_sides or all_stopped != (pinch_sides == 2):
        return _reject(
            "internal inconsistency: evidence predicates give state %r / %d pads but "
            "the pad margins give %d stopped pads" % (grip_state, expected, pinch_sides)
        )

    action = ACTION_LADDER[pinch_sides]
    hand_report_trustworthy = _trust_truth_table(in_hand_reported, all_stopped)
    # close_command_contact describes the close command, not the measured pad
    # geometry; the frozen decision contract derives the action from the pads.
    _ = close_contact

    return {
        "action": action,
        "grip_state": grip_state,
        "pinch_sides": int(pinch_sides),
        "pad_apertures_rad": [float(apertures["left"]), float(apertures["right"])],
        "hand_report_trustworthy": bool(hand_report_trustworthy),
    }
