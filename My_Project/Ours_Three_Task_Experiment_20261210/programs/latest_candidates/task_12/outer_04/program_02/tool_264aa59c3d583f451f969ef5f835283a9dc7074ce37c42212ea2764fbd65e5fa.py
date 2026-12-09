"""Pinch decision + failure attribution from one recorded Lift2 close attempt.

Candidate 03 - discrete pad-class symbols resolved through lookup tables.

Method
------
Rather than comparing margins arithmetically, each measured pad aperture is
first quantised into one of three discrete pad classes, using the caller's
declared finger model as the classifier:

    "open"     aperture >= finger_open_limit_rad   (never touched anything)
    "stopped"  epsilon < aperture < open limit     (stopped inside the band)
    "closed"   aperture <= epsilon                 (closed past the object)

The unordered pair of pad classes is turned into a canonical key (the two
symbols sorted, so left/right order cannot change the state), and that key is
resolved through PAIR_TABLE into (grip_state, pinch_sides).  The decision is a
second layer of lookup tables:

    two stopped pads  -> TWO_STOPPED_TABLE[(tight_ok, span_ok)]
    one stopped pad   -> ONE_STOPPED
    no stopped pad    -> NO_STOPPED_TABLE[(both_closed, close_report, in_hand)]

Every table enumerates all of its keys explicitly, so the attribution is a
total function of the discrete state: there is no residual branch that could
silently produce a partial label.  Usability is decided by two inclusive
predicates (widest aperture <= tight_pad_limit_rad, |left - right| <=
pad_span_tolerance_rad); the band edges stay strict because they live in the
pad classifier.  Boolean reports never enter the two-stopped-pad tables, so a
report can never upgrade a held pair to a commit; they appear only in the
residual no-stopped-pad table where they distinguish slipped_past /
unattributed_contact / no_object.

Validation is a normalisation stage: a declared field specification table is
applied, every defect is collected, and any defect raises one private error
whose message names all of them.  run() converts that error into the declared
rejection object, so an uninterpretable telemetry set never yields a decision.

Pure function of the declared inputs: no robot call, no I/O, no randomness.
"""

import math
import numbers

JOINT_COUNT = 20
LEFT_APERTURE_INDEX = 16
RIGHT_APERTURE_INDEX = 17

FIELDS = (
    "joint_positions_20",
    "finger_contact_epsilon_rad",
    "finger_open_limit_rad",
    "tight_pad_limit_rad",
    "pad_span_tolerance_rad",
    "close_command_contact",
    "in_hand_reported",
)

# ---- discrete pad classes ---------------------------------------------------
PAD_OPEN = "open"
PAD_STOPPED = "stopped"
PAD_CLOSED = "closed"

# Ascending order used only to build the canonical (order-insensitive) pair key.
PAD_CLASS_ORDER = (PAD_CLOSED, PAD_OPEN, PAD_STOPPED)

# (canonical class pair) -> (grip_state, pinch_sides)
PAIR_TABLE = {
    (PAD_CLOSED, PAD_CLOSED): ("empty", 0),
    (PAD_CLOSED, PAD_OPEN): ("empty", 0),
    (PAD_CLOSED, PAD_STOPPED): ("unilateral", 1),
    (PAD_OPEN, PAD_OPEN): ("open", 0),
    (PAD_OPEN, PAD_STOPPED): ("unilateral", 1),
    (PAD_STOPPED, PAD_STOPPED): ("bilateral", 2),
}

# (tight_ok, span_ok) for two stopped pads -> (action, failure_attribution)
TWO_STOPPED_TABLE = {
    (True, True): ("commit", "none"),
    (False, True): ("reseat", "wide_pair"),
    (True, False): ("reseat", "asymmetric_pair"),
    (False, False): ("reseat", "wide_pair"),
}

# exactly one stopped pad
ONE_STOPPED = ("reseat", "unilateral_miss")

# (both pads closed past the bar, close_command_contact, in_hand_reported)
NO_STOPPED_TABLE = {
    (True, True, True): ("reseat", "slipped_past"),
    (True, True, False): ("reseat", "slipped_past"),
    (True, False, True): ("reseat", "unattributed_contact"),
    (True, False, False): ("abandon", "no_object"),
    (False, True, True): ("reseat", "unattributed_contact"),
    (False, True, False): ("reseat", "unattributed_contact"),
    (False, False, True): ("reseat", "unattributed_contact"),
    (False, False, False): ("abandon", "no_object"),
}

_NON_SEQUENCE = (str, bytes, bytearray, dict, set, frozenset)


class _Unusable(Exception):
    """Private signal: the recorded telemetry cannot be normalised."""


def _number(value):
    if isinstance(value, (bool, str, bytes, bytearray)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if math.isfinite(out) else None


def _bool(value):
    if isinstance(value, bool):
        return value
    if type(value).__name__ in ("bool_", "bool"):
        try:
            return bool(value)
        except Exception:
            return None
    if isinstance(value, numbers.Integral):
        try:
            flagged = int(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if flagged in (0, 1):
            return bool(flagged)
    return None


def _vector(value):
    if isinstance(value, _NON_SEQUENCE):
        return None
    if isinstance(value, (list, tuple)):
        return list(value)
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        try:
            data = tolist()
        except Exception:
            return None
        return data if isinstance(data, list) else None
    if hasattr(value, "__len__") and hasattr(value, "__getitem__"):
        try:
            return [value[index] for index in range(len(value))]
        except Exception:
            return None
    return None


def _normalise(inputs):
    """Field-specification driven normalisation of the seven declared fields."""
    defects = []
    if not isinstance(inputs, dict):
        raise _Unusable("inputs must be a mapping of the seven declared fields")
    for name in FIELDS:
        if name not in inputs:
            defects.append("missing required field: " + name)
    if defects:
        raise _Unusable("; ".join(defects))

    epsilon = _number(inputs["finger_contact_epsilon_rad"])
    open_limit = _number(inputs["finger_open_limit_rad"])
    tight = _number(inputs["tight_pad_limit_rad"])
    span_tolerance = _number(inputs["pad_span_tolerance_rad"])
    close_contact = _bool(inputs["close_command_contact"])
    in_hand = _bool(inputs["in_hand_reported"])

    if epsilon is None or epsilon <= 0.0:
        defects.append("finger_contact_epsilon_rad must be a finite positive number")
    if open_limit is None or open_limit <= 0.0:
        defects.append("finger_open_limit_rad must be a finite positive number")
    if (epsilon is not None and open_limit is not None
            and not (epsilon < open_limit)):
        defects.append("degenerate finger model: finger_contact_epsilon_rad is not "
                       "strictly below finger_open_limit_rad, so the contact band "
                       "is empty")
    if tight is None or tight <= 0.0:
        defects.append("tight_pad_limit_rad must be a finite positive number")
    elif open_limit is not None and not (tight < open_limit):
        defects.append("tight_pad_limit_rad must be strictly below "
                       "finger_open_limit_rad, otherwise a never-closed pad could "
                       "be counted as pinching")
    if span_tolerance is None or span_tolerance <= 0.0:
        defects.append("pad_span_tolerance_rad must be a finite positive number")
    if close_contact is None:
        defects.append("close_command_contact is not a boolean report")
    if in_hand is None:
        defects.append("in_hand_reported is not a boolean report")

    joints = _vector(inputs["joint_positions_20"])
    left = right = None
    if joints is None:
        defects.append("joint_positions_20 is null or not a fixed-order sequence: "
                       "no measured pad aperture is available")
    elif len(joints) != JOINT_COUNT:
        defects.append("joint_positions_20 must contain exactly %d entries, got %d"
                       % (JOINT_COUNT, len(joints)))
    else:
        left = _number(joints[LEFT_APERTURE_INDEX])
        if left is None:
            defects.append("entry 16 (left pad aperture) is not a finite number")
        right = _number(joints[RIGHT_APERTURE_INDEX])
        if right is None:
            defects.append("entry 17 (right pad aperture) is not a finite number")

    if defects:
        raise _Unusable("; ".join(defects))

    return {"left": left, "right": right, "epsilon": epsilon,
            "open_limit": open_limit, "tight": tight, "span": span_tolerance,
            "close": bool(close_contact), "in_hand": bool(in_hand)}


def _pad_class(aperture, epsilon, open_limit):
    """Quantise one measured pad aperture into its discrete class."""
    if aperture >= open_limit:
        return PAD_OPEN
    if aperture > epsilon:
        return PAD_STOPPED
    return PAD_CLOSED


def _pair_key(class_left, class_right):
    """Order-insensitive canonical key of the two pad classes."""
    if PAD_CLASS_ORDER.index(class_left) <= PAD_CLASS_ORDER.index(class_right):
        return (class_left, class_right)
    return (class_right, class_left)


def _decide(record):
    left = record["left"]
    right = record["right"]
    epsilon = record["epsilon"]
    open_limit = record["open_limit"]

    class_left = _pad_class(left, epsilon, open_limit)
    class_right = _pad_class(right, epsilon, open_limit)
    grip_state, sides = PAIR_TABLE[_pair_key(class_left, class_right)]

    if sides == 2:
        widest = left if left >= right else right
        gap = (left - right) if left >= right else (right - left)
        tight_ok = widest <= record["tight"]
        span_ok = gap <= record["span"]
        action, attribution = TWO_STOPPED_TABLE[(tight_ok, span_ok)]
    elif sides == 1:
        action, attribution = ONE_STOPPED
    else:
        both_closed = (class_left == PAD_CLOSED and class_right == PAD_CLOSED)
        action, attribution = NO_STOPPED_TABLE[
            (both_closed, record["close"], record["in_hand"])]

    trustworthy = not (record["in_hand"] and sides == 0 and not record["close"])
    return action, grip_state, sides, attribution, trustworthy


def run(inputs):
    """Pure decision over one recorded close attempt (no robot call)."""
    try:
        record = _normalise(inputs)
    except _Unusable as problem:
        return {"rejected": True, "reason": str(problem)}

    action, grip_state, sides, attribution, trustworthy = _decide(record)
    return {
        "action": action,
        "grip_state": grip_state,
        "pinch_sides": int(sides),
        "pad_apertures_rad": [float(record["left"]), float(record["right"])],
        "hand_report_trustworthy": bool(trustworthy),
        "failure_attribution": attribution,
    }
