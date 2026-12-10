"""Priority-bitmask pinch classifier for the Lift2 left gripper.

Method: each of the three closed-form conditions is evaluated into an
independent membership bit, the bits are packed into one integer evidence code,
and a fixed priority scan over the bit values selects the class.  A code with no
membership bits is the catch-all single_pad_contact class.  After selection the
reported verdict is re-derived from the reported numbers (lo = hi - asym) and
compared with the verdict being returned, so a label can never contradict its
own numeric evidence.

Units: radians of finger-joint displacement.  Entries 16 and 17 of
lift2.get_current_joint_positions(); 0.0 is the closed limit, 0.044 the open
limit.  The decision is independent of the order of the pair.
"""
from numbers import Real

OPEN_LIMIT_RAD = 0.040
CLOSED_LIMIT_RAD = 0.0015
BILATERAL_BAND_RAD = 0.006

BIT_OPEN = 1
BIT_CLOSED_EMPTY = 2
BIT_BILATERAL = 4

# Priority scan: earliest entry whose bit is present in the evidence code wins.
PRIORITY = (
    (BIT_OPEN, "open"),
    (BIT_CLOSED_EMPTY, "closed_empty"),
    (BIT_BILATERAL, "bilateral_contact"),
)
FALLBACK_STATE = "single_pad_contact"
STATES = ("bilateral_contact", "single_pad_contact", "open", "closed_empty")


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


def _code(lo, hi, asym):
    """Pack independent condition memberships into one integer evidence code."""
    code = 0
    if lo >= OPEN_LIMIT_RAD:
        code |= BIT_OPEN
    if hi <= CLOSED_LIMIT_RAD:
        code |= BIT_CLOSED_EMPTY
    if lo > CLOSED_LIMIT_RAD and hi < OPEN_LIMIT_RAD and asym <= BILATERAL_BAND_RAD:
        code |= BIT_BILATERAL
    return code


def _select(code):
    for bit, label in PRIORITY:
        if code & bit:
            return label
    return FALLBACK_STATE


def classify_pinch_state(finger_positions):
    """Return the frozen four-way class plus the two measured radian fields."""
    first, second = _pair({"finger_positions": finger_positions})
    lo, hi = (first, second) if first <= second else (second, first)
    asym = hi - lo

    evidence = _code(lo, hi, asym)
    state = _select(evidence)

    # Consistency audit: the label must be reproducible from the numbers that
    # are actually reported (lo = max_pad_displacement - pad_asymmetry).
    reported_lo = hi - asym
    audit = _select(_code(reported_lo, hi, asym))
    if audit != state:
        raise AssertionError("pinch verdict inconsistent with reported evidence")

    return {
        "state": state,
        "max_pad_displacement_rad": hi,
        "pad_asymmetry_rad": asym,
    }


def run(inputs):
    """Classify one public joint capture into the frozen four-way pinch state."""
    return classify_pinch_state(_pair(inputs))
