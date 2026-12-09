"""Pinch commit decision from recorded Lift2 gripper telemetry.

Candidate 01 - direct strict tri-state pad classification with an explicit
decision table.

Method
------
Each of the two left-gripper finger joints (20D joint-state entries 16 and 17)
is classified into exactly one of three intervals defined by the two declared
finger-model constants:

    aperture <= finger_contact_epsilon_rad        -> "floor"    (stopped on nothing,
                                                                 empty-closed position)
    aperture >= finger_open_limit_rad             -> "open"     (never touched anything)
    finger_contact_epsilon_rad < aperture <
                       finger_open_limit_rad      -> "contact"  (stopped on an object)

Both interval tests are strict on the inside of the contact band, exactly as
the frozen contract states; no tolerance band, dead zone or hysteresis is added,
because the recorded apertures are compared as measured public joint values.

pinch_sides is the number of "contact" pads.  grip_state is read from an
explicit decision table keyed by (pinch_sides, both pads at-or-above the open
limit) with the contract's precedence (open first, then bilateral, unilateral,
empty).  action is read from the frozen count->action table.  The reported
in-hand flag is trustworthy exactly when no in-hand contact was reported or
both pads stopped on an object, i.e. the material implication
"reported implies bilateral".

Everything is a pure function of the declared inputs: no robot calls, no I/O,
no randomness, no clock.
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

FLOOR = "floor"
CONTACT = "contact"
OPEN = "open"

# grip_state decision table: (pinch_sides, both pads at/above open limit)
GRIP_STATE_TABLE = {
    (0, True): "open",
    (0, False): "empty",
    (1, True): "unilateral",   # unreachable: a pad at the limit is not a contact pad
    (1, False): "unilateral",
    (2, True): "bilateral",    # unreachable: contact pads are strictly below the limit
    (2, False): "bilateral",
}

# frozen count -> action table
ACTION_BY_PINCH = {0: "abandon", 1: "reseat", 2: "commit"}


def _reject(reason):
    """Rejection branch: no decision, carried reason only."""
    return {"rejected": True, "reason": str(reason)}


def _finite_float(value):
    """Return a finite Python float, or None when the value is not interpretable."""
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out:  # NaN
        return None
    if out == float("inf") or out == float("-inf"):
        return None
    return out


def _boolean(value):
    """Return a strict bool for recorded boolean reports, or None."""
    if isinstance(value, bool):
        return value
    if type(value).__name__ == "bool_":  # numpy.bool_, no numpy import needed
        return bool(value)
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    return None


def _as_sequence(value):
    if isinstance(value, (list, tuple)):
        return list(value)
    if type(value).__name__ == "ndarray" and getattr(value, "ndim", None) == 1:
        return [item for item in value]
    return None


def _classify_pad(aperture, contact_floor, open_limit):
    """Strict tri-state pad classification against the declared finger model."""
    if aperture <= contact_floor:
        return FLOOR
    if aperture >= open_limit:
        return OPEN
    return CONTACT


def run(inputs):
    if not isinstance(inputs, dict):
        return _reject("inputs must be a mapping of the declared fields")

    missing = [name for name in REQUIRED_FIELDS if name not in inputs]
    if missing:
        return _reject("missing required field(s): " + ", ".join(missing))

    contact_floor = _finite_float(inputs["finger_contact_epsilon_rad"])
    if contact_floor is None or contact_floor <= 0.0:
        return _reject("finger_contact_epsilon_rad must be a finite positive number")
    open_limit = _finite_float(inputs["finger_open_limit_rad"])
    if open_limit is None or open_limit <= 0.0:
        return _reject("finger_open_limit_rad must be a finite positive number")
    if contact_floor >= open_limit:
        return _reject(
            "degenerate finger model: finger_contact_epsilon_rad is not below "
            "finger_open_limit_rad, so no contact band can be interpreted"
        )

    close_contact = _boolean(inputs["close_command_contact"])
    if close_contact is None:
        return _reject("close_command_contact must be a boolean report")
    in_hand_reported = _boolean(inputs["in_hand_reported"])
    if in_hand_reported is None:
        return _reject("in_hand_reported must be a boolean report")

    raw_joints = inputs["joint_positions_20"]
    if raw_joints is None:
        return _reject(
            "joint_positions_20 is null: the joint read is unavailable, so there is "
            "no measured pad evidence to decide on"
        )
    joints = _as_sequence(raw_joints)
    if joints is None:
        return _reject("joint_positions_20 must be a fixed-order sequence of 20 numbers")
    if len(joints) != JOINT_COUNT:
        return _reject(
            "joint_positions_20 must contain exactly %d entries, got %d"
            % (JOINT_COUNT, len(joints))
        )

    left = _finite_float(joints[LEFT_FINGER_INDEX])
    if left is None:
        return _reject("entry 16 (left finger) is not a finite number")
    right = _finite_float(joints[RIGHT_FINGER_INDEX])
    if right is None:
        return _reject("entry 17 (right finger) is not a finite number")

    pad_apertures = [left, right]

    pad_classes = [
        _classify_pad(left, contact_floor, open_limit),
        _classify_pad(right, contact_floor, open_limit),
    ]
    pinch_sides = pad_classes.count(CONTACT)
    both_at_open_limit = pad_classes[0] == OPEN and pad_classes[1] == OPEN

    grip_state = GRIP_STATE_TABLE[(pinch_sides, both_at_open_limit)]
    action = ACTION_BY_PINCH[pinch_sides]
    # Reported in-hand flag is compatible with measurement when no in-hand
    # contact was reported, or when both pads actually stopped on an object.
    hand_report_trustworthy = (not in_hand_reported) or (pinch_sides == 2)

    # close_contact is a report about the close command, not measured evidence;
    # the frozen decision contract derives the action from the pad count only.
    _ = close_contact

    return {
        "action": action,
        "grip_state": grip_state,
        "pinch_sides": int(pinch_sides),
        "pad_apertures_rad": [float(left), float(right)],
        "hand_report_trustworthy": bool(hand_report_trustworthy),
    }
