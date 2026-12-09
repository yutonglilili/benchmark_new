"""Signed pad-pair pinch geometry and retention decision from one Lift2 read.

Candidate 02 -- discrete pad-region pair resolved through complete tables.

Method
------
Each measured pad aperture is first quantised into one of three declared regions
of the caller's finger model:

    "closed"   aperture <= finger_contact_epsilon_rad   (closed past the object)
    "in_band"  epsilon < aperture <= tight_pad_limit_rad (stopped on the object)
    "wide"     aperture >  tight_pad_limit_rad          (never seated)

The ORDERED pair of regions (left first) is the key of a complete 3x3 table,
PAIR_TABLE, which already encodes the frozen priority rule (any 'wide' pad is
pads_not_seated_wide before anything else; two closed pads are closed_empty;
exactly one closed pad is single_pad). Only the (in_band, in_band) entry needs
one further table, SPAN_TABLE[(span_ok)], which separates seated_bilateral from
off_centre with the inclusive span tolerance.

Because the region classification is done before any arithmetic, the strict band
boundaries and the inclusive usability limits cannot drift apart: the aperture
strings never leak into the span decision. SIDE_TABLE and CORRECTION_TABLE then
emit the sign ('left' / 'right' from comparing the two measured values in the
gripper's own pad order), 'centre' / 'unknown' and the correction label.

Validation is a declarative normalisation stage: every declared field carries a
descriptor (kind plus requirement), the descriptors are applied generically, and
all defects are collected into one rejection. Nothing is repaired or defaulted; a
null joint read is declared missing measurement, and an unusable model or
telemetry read produces no decision field at all.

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

# ---- discrete pad regions ---------------------------------------------------
R_CLOSED = "closed"
R_IN_BAND = "in_band"
R_WIDE = "wide"

SEATED = "seated_bilateral"
OFF_CENTRE = "off_centre"
SINGLE_PAD = "single_pad"
CLOSED_EMPTY = "closed_empty"
WIDE = "pads_not_seated_wide"

_SPAN_DECIDES = "span_decides"

# (left region, right region) -> pinch_state, or _SPAN_DECIDES for the pair that
# both stopped inside the usable band.  The priority rule lives in this table.
PAIR_TABLE = {
    (R_WIDE, R_WIDE): WIDE,
    (R_WIDE, R_IN_BAND): WIDE,
    (R_WIDE, R_CLOSED): WIDE,
    (R_IN_BAND, R_WIDE): WIDE,
    (R_IN_BAND, R_IN_BAND): _SPAN_DECIDES,
    (R_IN_BAND, R_CLOSED): SINGLE_PAD,
    (R_CLOSED, R_WIDE): WIDE,
    (R_CLOSED, R_IN_BAND): SINGLE_PAD,
    (R_CLOSED, R_CLOSED): CLOSED_EMPTY,
}

# (span_ok) for two in-band pads -> pinch_state (span exactly at tolerance is OK)
SPAN_TABLE = {
    True: SEATED,
    False: OFF_CENTRE,
}

# pinch_state -> correction label
CORRECTION_TABLE = {
    SEATED: "hold",
    OFF_CENTRE: "shift_lateral",
    SINGLE_PAD: "shift_lateral",
    CLOSED_EMPTY: "deepen",
    WIDE: "deepen",
}

# pinch_state -> retain flag (true only for a seated bilateral pair)
RETAIN_TABLE = {
    SEATED: True,
    OFF_CENTRE: False,
    SINGLE_PAD: False,
    CLOSED_EMPTY: False,
    WIDE: False,
}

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


def _finite_vector(value):
    if isinstance(value, _NOT_A_VECTOR):
        return None
    if isinstance(value, (list, tuple)):
        items = list(value)
    else:
        tolist = getattr(value, "tolist", None)
        if callable(tolist):
            try:
                items = tolist()
            except Exception:
                return None
            if not isinstance(items, list):
                return None
        elif hasattr(value, "__len__") and hasattr(value, "__getitem__"):
            try:
                items = [value[i] for i in range(len(value))]
            except Exception:
                return None
        else:
            return None
    out = []
    for item in items:
        number = _real(item)
        if number is None:
            return None
        out.append(number)
    return out


# ---- declarative field descriptors -----------------------------------------
# Each descriptor is (field name, how to read it, requirement description,
# requirement predicate).  The predicates are applied in _normalise().
SCALAR_FIELDS = (
    ("finger_contact_epsilon_rad",
     "the fully closed pad floor",
     lambda v: v > 0.0),
    ("finger_open_limit_rad",
     "the fully open pad limit",
     lambda v: v > 0.0),
    ("tight_pad_limit_rad",
     "the widest usable pinch aperture",
     lambda v: v > 0.0),
    ("pad_span_tolerance_rad",
     "the largest admissible pad span",
     lambda v: v > 0.0),
)

MODEL_ORDER = (
    ("finger_contact_epsilon_rad", "tight_pad_limit_rad",
     "finger_contact_epsilon_rad is not strictly below tight_pad_limit_rad, so "
     "the usable band is empty"),
    ("tight_pad_limit_rad", "finger_open_limit_rad",
     "tight_pad_limit_rad is not strictly below finger_open_limit_rad, so a "
     "never-closed pad could be counted as usable"),
    ("finger_contact_epsilon_rad", "finger_open_limit_rad",
     "finger_contact_epsilon_rad is not strictly below finger_open_limit_rad, "
     "so the contact band is empty"),
)


def _normalise(inputs):
    """Apply the declared field descriptors; return the usable measurement."""
    if not isinstance(inputs, dict):
        raise _Unusable("inputs must be a mapping of the five declared fields")

    defects = []
    for name in REQUIRED_FIELDS:
        if name not in inputs:
            defects.append("missing required field: " + name)
    if defects:
        raise _Unusable("; ".join(defects))

    model = {}
    for name, description, requirement in SCALAR_FIELDS:
        value = _real(inputs[name])
        if value is None:
            defects.append("%s must be a finite number (%s)" % (name, description))
        elif not requirement(value):
            defects.append("%s must be strictly positive (it is %s), got %r"
                           % (name, description, value))
        else:
            model[name] = value

    for low, high, message in MODEL_ORDER:
        if low in model and high in model and not model[low] < model[high]:
            defects.append("degenerate finger model: " + message)

    raw = inputs["joint_positions_20"]
    if raw is None:
        raise _Unusable("; ".join(defects + [
            "joint_positions_20 is null: the joint read produced no measurement, "
            "so no measured pad pair exists (declared missing evidence, "
            "unscorable offline; the consumer must re-read state, not pull)"]))

    joints = _finite_vector(raw)
    if joints is None:
        raise _Unusable("; ".join(defects + [
            "joint_positions_20 is not a finite 20-number joint state, so the "
            "measured pad pair is unusable"]))
    if len(joints) != JOINT_COUNT:
        raise _Unusable("; ".join(defects + [
            "joint_positions_20 must contain exactly %d entries, got %d"
            % (JOINT_COUNT, len(joints))]))

    left = joints[LEFT_APERTURE_INDEX]
    right = joints[RIGHT_APERTURE_INDEX]
    if left < 0.0:
        defects.append("entry 16 (left pad aperture) is negative, which is not a "
                       "physical pad aperture")
    if right < 0.0:
        defects.append("entry 17 (right pad aperture) is negative, which is not "
                       "a physical pad aperture")

    if defects:
        raise _Unusable("; ".join(defects))

    return {
        "left": left,
        "right": right,
        "epsilon": model["finger_contact_epsilon_rad"],
        "open_limit": model["finger_open_limit_rad"],
        "tight": model["tight_pad_limit_rad"],
        "span_tolerance": model["pad_span_tolerance_rad"],
    }


def _region(aperture, epsilon, tight):
    """Quantise one measured pad aperture into its declared region."""
    if aperture > tight:
        return R_WIDE
    if aperture > epsilon:
        return R_IN_BAND
    return R_CLOSED


def _side(state, left, right):
    """Signed pad side in the gripper's own pad order."""
    if state == SEATED:
        return "centre"
    if state in (OFF_CENTRE, SINGLE_PAD):
        return "left" if left > right else "right"
    return "unknown"


def _decide(measured):
    left = measured["left"]
    right = measured["right"]

    region_left = _region(left, measured["epsilon"], measured["tight"])
    region_right = _region(right, measured["epsilon"], measured["tight"])
    state = PAIR_TABLE[(region_left, region_right)]
    if state == _SPAN_DECIDES:
        span_ok = abs(left - right) <= measured["span_tolerance"]
        state = SPAN_TABLE[span_ok]

    return {
        "pinch_state": state,
        "retain": bool(RETAIN_TABLE[state]),
        "bar_side": _side(state, left, right),
        "pad_apertures_rad": [float(left), float(right)],
        "pad_span_rad": float(abs(left - right)),
        "correction": CORRECTION_TABLE[state],
    }


def run(inputs):
    """Pure decision over one measured Lift2 joint read (no robot call)."""
    try:
        measured = _normalise(inputs)
    except _Unusable as problem:
        return {"rejected": True, "reason": str(problem)}
    return _decide(measured)
