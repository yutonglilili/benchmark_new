"""Signed pad-pair pinch geometry and retention decision from one Lift2 read.

Candidate 03 -- signed margin vector plus an ordered, data-driven rule list.

Method
------
Instead of branching directly on the aperture values, this revision turns the
measurement into four signed margins against the caller's finger model:

    wide_margin   = tight_pad_limit_rad - max(L, R)     (>= 0: no pad is too wide)
    closed_margin = max(L, R) - epsilon                 (>  0: not both closed)
    narrow_margin = epsilon - min(L, R)                 (>= 0: the narrower pad is
                                                         at or past the closed floor)
    span_margin   = pad_span_tolerance_rad - |L - R|    (>= 0: the pair is seated)

Zero is folded onto the contract's inclusive/exclusive side once, in the margin
predicates, so the rest of the decision never repeats a boundary comparison. The
margin signs are collapsed into a small flag mapping and an ORDERED rule list
(RULES) is evaluated in the frozen priority order; the first rule whose predicate
holds names the state through STATE_BY_RULE. Emission of `retain`, `bar_side` and
`correction` is likewise table-driven, with the sign taken by comparing the two
measured apertures in the gripper's own pad order.

Validation is a table-driven check stage: field converters are looked up by name,
then a list of (predicate, message) checks is applied and every failure is
collected. A call with any defect returns the declared rejection branch and no
decision field; nothing is clamped, defaulted or repaired, and a null joint read
stays a declared missing measurement rather than a fabricated pad pair.

Pure function of the declared inputs: no robot call, no I/O, no randomness.
"""

import math

JOINT_COUNT = 20
LEFT_APERTURE_INDEX = 16
RIGHT_APERTURE_INDEX = 17

REQUIRED_FIELDS = (
    "joint_positions_20",
    "finger_contact_epsilon_rad",
    "finger_open_limit_rad",
    "tight_pad_limit_rad",
    "pad_span_tolerance_rad",
)

SEATED = "seated_bilateral"
OFF_CENTRE = "off_centre"
SINGLE_PAD = "single_pad"
CLOSED_EMPTY = "closed_empty"
WIDE = "pads_not_seated_wide"

_NOT_A_VECTOR = (str, bytes, bytearray, dict, set, frozenset)


class _Unusable(Exception):
    """Private signal: the declared inputs cannot be interpreted."""


def _real(value):
    if isinstance(value, (bool, str, bytes, bytearray)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if math.isfinite(out) else None


def _sequence(value):
    if isinstance(value, _NOT_A_VECTOR):
        return None
    if isinstance(value, (list, tuple)):
        return list(value)
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        try:
            items = tolist()
        except Exception:
            return None
        return items if isinstance(items, list) else None
    if hasattr(value, "__len__") and hasattr(value, "__getitem__"):
        try:
            return [value[i] for i in range(len(value))]
        except Exception:
            return None
    return None


# ---------------------------------------------------------------------------
# field conversion and checks
# ---------------------------------------------------------------------------
def _convert_scalar(value):
    return _real(value)


def _convert_joint_state(value):
    items = _sequence(value)
    if items is None:
        return None
    out = []
    for item in items:
        number = _real(item)
        if number is None:
            return None
        out.append(number)
    return out


CONVERTERS = {
    "joint_positions_20": _convert_joint_state,
    "finger_contact_epsilon_rad": _convert_scalar,
    "finger_open_limit_rad": _convert_scalar,
    "tight_pad_limit_rad": _convert_scalar,
    "pad_span_tolerance_rad": _convert_scalar,
}

SCALAR_DESCRIPTIONS = {
    "finger_contact_epsilon_rad": "the fully closed pad floor",
    "finger_open_limit_rad": "the fully open pad limit",
    "tight_pad_limit_rad": "the widest usable pinch aperture",
    "pad_span_tolerance_rad": "the largest admissible pad span",
}

STATE_BY_RULE = {
    "pads_not_seated_wide": WIDE,
    "closed_empty": CLOSED_EMPTY,
    "single_pad": SINGLE_PAD,
    "seated_bilateral": SEATED,
    "off_centre": OFF_CENTRE,
}

# Ordered rule list: (rule id, predicate over the margin flags).  First match
# wins, which is exactly the frozen priority order.
RULES = (
    ("pads_not_seated_wide", lambda f: f["too_wide"]),
    ("closed_empty", lambda f: f["both_closed"]),
    ("single_pad", lambda f: f["one_closed"]),
    ("seated_bilateral", lambda f: f["span_ok"]),
    ("off_centre", lambda f: True),
)


def _normalise(inputs):
    """Table-driven validation; returns the usable measurement or raises."""
    if not isinstance(inputs, dict):
        raise _Unusable("inputs must be a mapping of the five declared fields")

    defects = []
    for name in REQUIRED_FIELDS:
        if name not in inputs:
            defects.append("missing required field: " + name)
    if defects:
        raise _Unusable("; ".join(defects))

    if inputs["joint_positions_20"] is None:
        raise _Unusable("joint_positions_20 is null: the joint read produced no "
                        "measurement, so there is no measured pad pair to decide "
                        "on (declared missing evidence; unscorable offline, and "
                        "online the consumer must re-read state instead of "
                        "pulling)")

    converted = {}
    for name in REQUIRED_FIELDS:
        value = CONVERTERS[name](inputs[name])
        if value is None:
            defects.append("%s is missing, non-finite or not a fixed-order "
                           "number sequence" % name)
        converted[name] = value

    epsilon = converted["finger_contact_epsilon_rad"]
    open_limit = converted["finger_open_limit_rad"]
    tight = converted["tight_pad_limit_rad"]
    span_tolerance = converted["pad_span_tolerance_rad"]
    for name, value in (("finger_contact_epsilon_rad", epsilon),
                        ("finger_open_limit_rad", open_limit),
                        ("tight_pad_limit_rad", tight),
                        ("pad_span_tolerance_rad", span_tolerance)):
        if value is not None and value <= 0.0:
            defects.append("%s must be strictly positive (%s), got %r"
                           % (name, SCALAR_DESCRIPTIONS[name], value))

    joints = converted["joint_positions_20"]
    left = right = None
    if joints is not None:
        if len(joints) != JOINT_COUNT:
            defects.append("joint_positions_20 must contain exactly %d entries, "
                           "got %d" % (JOINT_COUNT, len(joints)))
            joints = None
        else:
            left = joints[LEFT_APERTURE_INDEX]
            right = joints[RIGHT_APERTURE_INDEX]
            if left < 0.0:
                defects.append("entry 16 (left pad aperture) is negative, which "
                               "is not a physical pad aperture")
            if right < 0.0:
                defects.append("entry 17 (right pad aperture) is negative, which "
                               "is not a physical pad aperture")

    # finger-model ordering, expressed as margin checks on the declared limits
    ordering = (
        ("finger_contact_epsilon_rad", epsilon, "tight_pad_limit_rad", tight,
         None),
        ("tight_pad_limit_rad", tight, "finger_open_limit_rad", open_limit,
         "the usable band would be empty or would overlap the open limit"),
        ("finger_contact_epsilon_rad", epsilon, "finger_open_limit_rad",
         open_limit, "the contact band would be empty"),
    )
    for low_name, low, high_name, high, note in ordering:
        if low is None or high is None:
            continue
        margin = high - low
        if not margin > 0.0:
            defects.append("degenerate finger model: %s is not strictly below "
                           "%s%s" % (low_name, high_name,
                                     "" if note is None else " (" + note + ")"))

    if defects:
        raise _Unusable("; ".join(defects))

    return {
        "left": left,
        "right": right,
        "epsilon": epsilon,
        "open_limit": open_limit,
        "tight": tight,
        "span_tolerance": span_tolerance,
    }


def _margins(measured):
    """Signed margins of the measured pair against the declared finger model."""
    left = measured["left"]
    right = measured["right"]
    widest = left if left >= right else right
    narrowest = right if left >= right else left
    epsilon = measured["epsilon"]
    return {
        "wide_margin": measured["tight"] - widest,
        "closed_margin": widest - epsilon,
        "narrow_margin": epsilon - narrowest,
        "span_margin": measured["span_tolerance"] - abs(left - right),
    }


def _flags(margins):
    """Collapse the margin signs onto the contract's inclusive boundaries."""
    too_wide = margins["wide_margin"] < 0.0
    both_closed = margins["closed_margin"] <= 0.0
    narrower_at_floor = margins["narrow_margin"] >= 0.0
    return {
        "too_wide": too_wide,
        "both_closed": both_closed,
        "one_closed": narrower_at_floor and not both_closed,
        "span_ok": margins["span_margin"] >= 0.0,
    }


def _emit(state, left, right):
    if state == SEATED:
        side = "centre"
        correction = "hold"
    elif state in (OFF_CENTRE, SINGLE_PAD):
        side = "left" if left > right else "right"
        correction = "shift_lateral"
    else:
        side = "unknown"
        correction = "deepen"
    return {
        "pinch_state": state,
        "retain": state == SEATED,
        "bar_side": side,
        "pad_apertures_rad": [float(left), float(right)],
        "pad_span_rad": float(abs(left - right)),
        "correction": correction,
    }


def _decide(measured):
    flags = _flags(_margins(measured))
    state = None
    for rule_id, predicate in RULES:
        if predicate(flags):
            state = STATE_BY_RULE[rule_id]
            break
    return _emit(state, measured["left"], measured["right"])


def run(inputs):
    """Pure decision over one measured Lift2 joint read (no robot call)."""
    try:
        measured = _normalise(inputs)
    except _Unusable as problem:
        return {"rejected": True, "reason": str(problem)}
    return _decide(measured)
