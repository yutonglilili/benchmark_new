"""Signed pad-pair pinch geometry and retention decision from one Lift2 read.

Candidate 01 -- ordered priority cascade (short-circuit predicates).

Method
------
The frozen rule is implemented literally as a short-circuit if/elif cascade over
the measured pad pair (L = joint_positions_20[16], R = joint_positions_20[17])
and the four caller-declared finger-model constants:

    band        I = (epsilon, tight]        fully closed  <= epsilon
    (1) max(L, R) >  tight              -> pads_not_seated_wide
    (2) max(L, R) <= epsilon            -> closed_empty
    (3) min(L, R) <= epsilon < max(L,R) -> single_pad
    (4) |L - R| <= span tolerance       -> seated_bilateral
    (5) otherwise                       -> off_centre

`retain` is true only for `seated_bilateral`; `bar_side` names the pad with the
larger aperture in the gripper's own pad order ('left' when L > R, 'right' when
R > L), is 'centre' for a seated pair and 'unknown' where no side is measured;
`correction` is 'hold' / 'shift_lateral' / 'deepen' per the frozen mapping.
`pad_apertures_rad` and `pad_span_rad` are pure echoes of the measured pair.

Validation runs before any decision. Each declared input is checked by its own
guard clause and every defect is collected, so one call reports all of them at
once; a call with any defect returns the declared rejection branch and produces
no decision field at all. Nothing is repaired, defaulted or clamped: a failed
joint read (JSON null) is a missing measurement, never a fabricated pad pair.

Pure function of the declared inputs: no robot call, no I/O, no randomness.
"""

import math
import numbers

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
    """Private signal: the declared telemetry cannot be interpreted."""


def _real(value):
    """Finite float for a real number, else None (booleans are not numbers)."""
    if isinstance(value, (bool, str, bytes, bytearray)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _finite_vector(value):
    """Fixed-length list of finite floats, else None."""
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


def _check(inputs):
    """Validate the five declared fields; raise one aggregated rejection."""
    if not isinstance(inputs, dict):
        raise _Unusable("inputs must be a mapping of the five declared fields")

    defects = []
    for name in REQUIRED_FIELDS:
        if name not in inputs:
            defects.append("missing required field: " + name)
    if defects:
        raise _Unusable("; ".join(defects))

    epsilon = _real(inputs["finger_contact_epsilon_rad"])
    open_limit = _real(inputs["finger_open_limit_rad"])
    tight = _real(inputs["tight_pad_limit_rad"])
    span_tolerance = _real(inputs["pad_span_tolerance_rad"])

    if epsilon is None or epsilon <= 0.0:
        defects.append("finger_contact_epsilon_rad must be a finite positive "
                       "number (the fully closed pad floor)")
    if open_limit is None or open_limit <= 0.0:
        defects.append("finger_open_limit_rad must be a finite positive number")
    if tight is None or tight <= 0.0:
        defects.append("tight_pad_limit_rad must be a finite positive number")
    if span_tolerance is None or span_tolerance <= 0.0:
        defects.append("pad_span_tolerance_rad must be a finite positive number")
    if (epsilon is not None and open_limit is not None
            and not epsilon < open_limit):
        defects.append("degenerate finger model: finger_contact_epsilon_rad is "
                       "not strictly below finger_open_limit_rad, so the "
                       "contact band is empty")
    elif (tight is not None and open_limit is not None
            and not tight < open_limit):
        defects.append("degenerate finger model: tight_pad_limit_rad is not "
                       "strictly below finger_open_limit_rad, so a never-closed "
                       "pad could be counted as usable")
    elif (epsilon is not None and tight is not None and not epsilon < tight):
        defects.append("degenerate finger model: tight_pad_limit_rad is not "
                       "strictly above finger_contact_epsilon_rad, so the "
                       "usable band is empty")

    if inputs["joint_positions_20"] is None:
        raise _Unusable("; ".join(defects + [
            "joint_positions_20 is null: the joint read returned no measurement, "
            "so there is no measured pad pair to decide on (missing evidence, "
            "unscorable offline; the consumer must re-read state instead of "
            "pulling)"]))

    joints = _finite_vector(inputs["joint_positions_20"])
    left = right = None
    if joints is None:
        raise _Unusable("; ".join(defects + [
            "joint_positions_20 is not a finite 20-number joint vector, so no "
            "measured pad aperture is available"]))
    if len(joints) != JOINT_COUNT:
        raise _Unusable("; ".join(defects + [
            "joint_positions_20 must contain exactly %d entries, got %d"
            % (JOINT_COUNT, len(joints))]))

    left = joints[LEFT_APERTURE_INDEX]
    right = joints[RIGHT_APERTURE_INDEX]
    if left < 0.0:
        defects.append("entry 16 (left pad aperture) is negative, which is not "
                       "a physical pad aperture")
    if right < 0.0:
        defects.append("entry 17 (right pad aperture) is negative, which is not "
                       "a physical pad aperture")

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


def _decide(measured):
    """Frozen priority cascade over one usable measured pad pair."""
    left = measured["left"]
    right = measured["right"]
    epsilon = measured["epsilon"]
    tight = measured["tight"]
    span_tolerance = measured["span_tolerance"]

    widest = left if left >= right else right
    narrowest = right if left >= right else left

    if widest > tight:
        state = WIDE
    elif widest <= epsilon:
        state = CLOSED_EMPTY
    elif narrowest <= epsilon:
        state = SINGLE_PAD
    elif abs(left - right) <= span_tolerance:
        state = SEATED
    else:
        state = OFF_CENTRE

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


def run(inputs):
    """Pure decision over one measured Lift2 joint read (no robot call)."""
    try:
        measured = _check(inputs)
    except _Unusable as problem:
        return {"rejected": True, "reason": str(problem)}
    return _decide(measured)
