"""Decision-list pinch classifier for the Lift2 left gripper.

Method: the frozen ordering is stored as an explicit ordered list of
(label, predicate) pairs and the first satisfied predicate wins.  The rule is
therefore data rather than control flow: the list order is the priority and the
final catch-all entry has no condition, which makes the four classes exhaustive
and mutually exclusive by construction.

Units are radians of finger-joint displacement (get_current_joint_positions
entries 16 and 17).  The function is pure and order-independent in the pair.
"""
from numbers import Real

OPEN_LIMIT_RAD = 0.040
CLOSED_LIMIT_RAD = 0.0015
BILATERAL_BAND_RAD = 0.006


def _finite(value, index):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("finger_positions[%d] must be a real number" % index)
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError("finger_positions[%d] must be finite" % index)
    return number


def _pair(inputs):
    if isinstance(inputs, dict):
        if "finger_positions" not in inputs:
            raise ValueError("inputs is missing 'finger_positions'")
        values = inputs["finger_positions"]
    elif isinstance(inputs, (list, tuple)):
        values = inputs
    else:
        raise ValueError("inputs must be an object containing 'finger_positions'")
    if isinstance(values, (str, bytes)) or not hasattr(values, "__len__"):
        raise ValueError("finger_positions must be a two-element numeric array")
    if len(values) != 2:
        raise ValueError("finger_positions must hold exactly two values")
    return _finite(values[0], 0), _finite(values[1], 1)


# Ordered rule table: first satisfied predicate selects the state, evaluated
# with (lo, hi, asym) = (min, max, hi - lo) in radians.
RULE_TABLE = (
    ("open", lambda lo, hi, asym: lo >= OPEN_LIMIT_RAD),
    ("closed_empty", lambda lo, hi, asym: hi <= CLOSED_LIMIT_RAD),
    ("bilateral_contact",
     lambda lo, hi, asym: lo > CLOSED_LIMIT_RAD and hi < OPEN_LIMIT_RAD and asym <= BILATERAL_BAND_RAD),
    ("single_pad_contact", None),
)


def _measure(first, second):
    if first <= second:
        return first, second, second - first
    return second, first, first - second


def classify_pinch_state(finger_positions):
    """Score the ordered rule table on one radian finger pair."""
    first, second = _pair({"finger_positions": finger_positions})
    lo, hi, asym = _measure(first, second)
    for label, predicate in RULE_TABLE:
        if predicate is None or predicate(lo, hi, asym):
            return {
                "state": label,
                "max_pad_displacement_rad": hi,
                "pad_asymmetry_rad": asym,
            }
    raise AssertionError("rule table is not exhaustive")  # unreachable


def run(inputs):
    """Classify one public joint capture into the frozen four-way pinch state."""
    return classify_pinch_state(_pair(inputs))
