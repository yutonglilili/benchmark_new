"""Pinch commit decision from recorded Lift2 gripper telemetry.

Candidate 02 - pairwise order-statistics derivation of the grip state.

Method
------
Instead of classifying each pad in isolation, this candidate reduces the two
measured left-gripper finger apertures (20D joint-state entries 16 and 17) to
the order statistics lo = min(apertures), hi = max(apertures) and derives the
state from the geometry of the pair against the declared finger model:

    both pads at or above the open limit   <=>  lo >= open_limit         -> open
    both pads strictly inside the band     <=>  lo >  eps and hi < lim   -> bilateral
    exactly one pad inside the band        <=>  (eps < hi < lim and lo <= eps)
                                                or (eps < lo < lim and hi >= lim)
                                                                        -> unilateral
    otherwise (no pad inside the band, and the pair is not open)        -> empty

Every comparison is strict exactly where the frozen contract is strict, so no
tolerance, dead zone or hysteresis is introduced.  As an independent guard the
candidate also counts the contact pads one by one and rejects its own output if
the order-statistic derivation and the per-pad count ever disagree (they agree by
construction for finite inputs, so this only fires on uninterpretable values).

pinch_sides is the per-pad count; the action follows the frozen count table
(2 -> commit, 1 -> reseat, 0 -> abandon); the reported in-hand flag is
trustworthy when nothing was reported or when both pads stopped on an object.
The measured shortfall of each pad from the open limit is kept as an internal
diagnostic only (the frozen output branch has no field for it, and
additionalProperties is closed).

Pure function of the declared inputs: no robot calls, no I/O, no randomness.
"""

REQUIRED_FIELDS = (
    "joint_positions_20",
    "finger_contact_epsilon_rad",
    "finger_open_limit_rad",
    "close_command_contact",
    "in_hand_reported",
)

JOINT_COUNT = 20
LEFT_FINGER_INDEX = 16
RIGHT_FINGER_INDEX = 17

ACTION_BY_PINCH = {0: "abandon", 1: "reseat", 2: "commit"}


def _reject(reason):
    return {"rejected": True, "reason": str(reason)}


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out or out in (float("inf"), float("-inf")):
        return None
    return out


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


def _in_band(aperture, contact_floor, open_limit):
    """True when a pad strictly stopped on an object between floor and limit."""
    return contact_floor < aperture < open_limit


def _derive_state(lo, hi, contact_floor, open_limit):
    """Order-statistic derivation of grip_state and the implied pinch count."""
    at_open = lo >= open_limit
    bilateral = (lo > contact_floor) and (hi < open_limit)
    one_from_open_side = (contact_floor < hi < open_limit) and (lo <= contact_floor)
    one_from_floor_side = (contact_floor < lo < open_limit) and (hi >= open_limit)
    if at_open:
        # lo >= open_limit also rules out bilateral, so no pad is inside the band.
        return "open", 0
    if bilateral:
        return "bilateral", 2
    if one_from_open_side or one_from_floor_side:
        return "unilateral", 1
    return "empty", 0


def run(inputs):
    if not isinstance(inputs, dict):
        return _reject("inputs must be a mapping of the declared fields")

    missing = [name for name in REQUIRED_FIELDS if name not in inputs]
    if missing:
        return _reject("missing required field(s): " + ", ".join(missing))

    contact_floor = _number(inputs["finger_contact_epsilon_rad"])
    if contact_floor is None or contact_floor <= 0.0:
        return _reject("finger_contact_epsilon_rad must be a finite positive number")
    open_limit = _number(inputs["finger_open_limit_rad"])
    if open_limit is None or open_limit <= 0.0:
        return _reject("finger_open_limit_rad must be a finite positive number")
    if not contact_floor < open_limit:
        return _reject(
            "degenerate finger model: the contact floor is not strictly below the open "
            "limit, so the contact band is empty and the pads cannot be classified"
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
            "joint_positions_20 is null: no measured pad aperture is available, so no "
            "pinch decision can be supported"
        )
    joints = _sequence(raw_joints)
    if joints is None:
        return _reject("joint_positions_20 must be a fixed-order sequence of 20 numbers")
    if len(joints) != JOINT_COUNT:
        return _reject(
            "joint_positions_20 must contain exactly %d entries, got %d"
            % (JOINT_COUNT, len(joints))
        )

    left = _number(joints[LEFT_FINGER_INDEX])
    if left is None:
        return _reject("entry 16 (left finger aperture) is not a finite number")
    right = _number(joints[RIGHT_FINGER_INDEX])
    if right is None:
        return _reject("entry 17 (right finger aperture) is not a finite number")

    lo, hi = (left, right) if left <= right else (right, left)
    grip_state, pinch_from_state = _derive_state(lo, hi, contact_floor, open_limit)

    # Independent per-pad count used as a self-consistency guard.
    pinch_sides = int(_in_band(left, contact_floor, open_limit)) + int(
        _in_band(right, contact_floor, open_limit)
    )
    expected_count = {"open": 0, "empty": 0, "unilateral": 1, "bilateral": 2}[grip_state]
    if pinch_sides != expected_count or pinch_from_state != expected_count:
        return _reject(
            "internal inconsistency: order-statistic grip_state %r implies %d stopped "
            "pads but the measured pads give %d"
            % (grip_state, expected_count, pinch_sides)
        )

    # Internal reseat diagnostic (not part of the closed output branch): how far
    # each pad still is from the fully open limit.
    _shortfall_rad = [float(open_limit - left), float(open_limit - right)]
    _ = close_contact

    action = ACTION_BY_PINCH[pinch_sides]
    hand_report_trustworthy = (not in_hand_reported) or (pinch_sides == 2)

    return {
        "action": action,
        "grip_state": grip_state,
        "pinch_sides": int(pinch_sides),
        "pad_apertures_rad": [float(left), float(right)],
        "hand_report_trustworthy": bool(hand_report_trustworthy),
    }
