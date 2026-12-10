"""Ordered threshold pinch classifier for the Lift2 left gripper.

Method: direct ordered guard-clause evaluation of the frozen four-class rule.
Each branch returns immediately, so the rule order itself (open, closed_empty,
bilateral_contact, otherwise single_pad_contact) is the decision procedure.

All quantities are finger-joint displacements in radians taken from entries 16
and 17 of lift2.get_current_joint_positions().  No robot call is made here and
no hidden state is used.
"""
from numbers import Real

# Frozen rule constants (radians of finger-joint displacement).
OPEN_LIMIT_RAD = 0.040
CLOSED_LIMIT_RAD = 0.0015
BILATERAL_BAND_RAD = 0.006

STATES = ("bilateral_contact", "single_pad_contact", "open", "closed_empty")


def _as_displacement(value, index):
    """Return one finite finger displacement as float, or raise ValueError."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(
            "finger_positions[%d] is not a real number (got %r)" % (index, type(value).__name__)
        )
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError("finger_positions[%d] is not finite" % index)
    return number


def _finger_positions(inputs):
    """Extract the two-element finger displacement pair from the public input."""
    if isinstance(inputs, dict):
        if "finger_positions" not in inputs:
            raise ValueError("inputs is missing the required field 'finger_positions'")
        pair = inputs["finger_positions"]
    elif isinstance(inputs, (list, tuple)):
        pair = inputs
    else:
        raise ValueError("inputs must be an object with 'finger_positions'")
    if isinstance(pair, (str, bytes)) or not hasattr(pair, "__len__"):
        raise ValueError("finger_positions must be a two-element numeric array")
    if len(pair) != 2:
        raise ValueError("finger_positions must contain exactly two values, got %d" % len(pair))
    return _as_displacement(pair[0], 0), _as_displacement(pair[1], 1)


def classify_pinch_state(finger_positions):
    """Apply the frozen ordered rule to a two-element radian pair."""
    first, second = _finger_positions({"finger_positions": finger_positions})
    lo = first if first <= second else second
    hi = second if first <= second else first
    asym = hi - lo

    if lo >= OPEN_LIMIT_RAD:
        state = "open"
    elif hi <= CLOSED_LIMIT_RAD:
        state = "closed_empty"
    elif lo > CLOSED_LIMIT_RAD and hi < OPEN_LIMIT_RAD and asym <= BILATERAL_BAND_RAD:
        state = "bilateral_contact"
    else:
        state = "single_pad_contact"

    return {
        "state": state,
        "max_pad_displacement_rad": hi,
        "pad_asymmetry_rad": asym,
    }


def run(inputs):
    """Classify one public joint capture into the frozen four-way pinch state."""
    return classify_pinch_state(_finger_positions(inputs))
