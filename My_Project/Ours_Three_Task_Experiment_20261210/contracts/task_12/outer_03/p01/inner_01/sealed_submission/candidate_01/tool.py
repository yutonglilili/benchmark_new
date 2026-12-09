"""Pinch decision + failure attribution from one recorded Lift2 close attempt.

Candidate 01 - explicit per-pad predicate ladder.

Method
------
Each measured pad aperture (joint entries 16 and 17) is classified by two plain
comparisons against the caller's declared finger model, and the whole decision
is then a single ordered if/elif ladder written in the same order as the frozen
contract text:

    P1  both pads stopped  and widest <= tight_pad_limit_rad
                           and |left - right| <= pad_span_tolerance_rad  -> commit / none
    P2  both pads stopped, widest >  tight limit                        -> reseat / wide_pair
    P3  both pads stopped, tight but asymmetric                         -> reseat / asymmetric_pair
    P4  exactly one pad stopped                                         -> reseat / unilateral_miss
    P5  no pad stopped, both pads closed past the bar, close reported
        contact                                                         -> reseat / slipped_past
    P6  no pad stopped but either boolean report is True                -> reseat / unattributed_contact
    P7  no pad stopped and no report                                    -> abandon / no_object

A "stopped" pad is strictly inside the caller's contact band
(epsilon < aperture < open limit), so the band edges are strict and the two
usability limits are inclusive, exactly as the frozen contract states.  The
ladder is ordered so that every pad-count branch is decided before the
no-contact fallbacks are reached, which keeps the attribution total: every
interpretable measurement set receives exactly one label.

grip_state and pinch_sides are read independently from the same predicates
(bilateral / unilateral / open / empty, and the stopped-pad count), so the
action can be cross-checked against the counted pads.

Uninterpretable telemetry is funnelled through one private exception raised by
small fail-fast guards; run() converts it into the declared rejection object, so
a partial label can never escape.  Each guard names the exact field that made
the close attempt uninterpretable.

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
    "close_command_contact",
    "in_hand_reported",
)

_SEQUENCE_TYPES = (str, bytes, bytearray, dict, set, frozenset)


class _Uninterpretable(Exception):
    """Private signal: the recorded telemetry cannot support a decision."""


def _require(condition, reason):
    if not condition:
        raise _Uninterpretable(reason)


def _finite_number(value):
    """A finite real number, or None.  Booleans and text are never numbers."""
    if isinstance(value, (bool, str, bytes, bytearray)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _boolean(value):
    """A boolean report, or None.  Accepts bool, numpy bool and 0/1 integers."""
    if isinstance(value, bool):
        return value
    if type(value).__name__ in ("bool_", "bool"):
        try:
            return bool(value)
        except Exception:
            return None
    if isinstance(value, numbers.Integral):
        try:
            integer = int(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if integer in (0, 1):
            return bool(integer)
    return None


def _as_sequence(value):
    """A fixed-order sequence of the 20D joint read, or None."""
    if isinstance(value, _SEQUENCE_TYPES):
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


def _read(inputs):
    """Validate and unpack the seven declared fields (fail-fast funnel)."""
    _require(isinstance(inputs, dict),
             "inputs must be a mapping of the seven declared fields")
    for name in REQUIRED_FIELDS:
        _require(name in inputs, "missing required field: " + name)

    epsilon = _finite_number(inputs["finger_contact_epsilon_rad"])
    _require(epsilon is not None and epsilon > 0.0,
             "finger_contact_epsilon_rad must be a finite positive number")
    open_limit = _finite_number(inputs["finger_open_limit_rad"])
    _require(open_limit is not None and open_limit > 0.0,
             "finger_open_limit_rad must be a finite positive number")
    _require(epsilon < open_limit,
             "degenerate finger model: finger_contact_epsilon_rad is not strictly "
             "below finger_open_limit_rad, so the contact band is empty")

    tight = _finite_number(inputs["tight_pad_limit_rad"])
    _require(tight is not None and tight > 0.0,
             "tight_pad_limit_rad must be a finite positive number")
    _require(tight < open_limit,
             "tight_pad_limit_rad must be strictly below finger_open_limit_rad, "
             "otherwise a never-closed pad could be counted as pinching")

    span_tolerance = _finite_number(inputs["pad_span_tolerance_rad"])
    _require(span_tolerance is not None and span_tolerance > 0.0,
             "pad_span_tolerance_rad must be a finite positive number")

    close_contact = _boolean(inputs["close_command_contact"])
    _require(close_contact is not None,
             "close_command_contact is not a boolean report")
    in_hand = _boolean(inputs["in_hand_reported"])
    _require(in_hand is not None, "in_hand_reported is not a boolean report")

    joints = _as_sequence(inputs["joint_positions_20"])
    _require(joints is not None,
             "joint_positions_20 is null or not a fixed-order sequence: no "
             "measured pad aperture is available")
    _require(len(joints) == JOINT_COUNT,
             "joint_positions_20 must contain exactly %d entries, got %d"
             % (JOINT_COUNT, len(joints)))
    left = _finite_number(joints[LEFT_APERTURE_INDEX])
    _require(left is not None,
             "entry 16 (left pad aperture) is not a finite number")
    right = _finite_number(joints[RIGHT_APERTURE_INDEX])
    _require(right is not None,
             "entry 17 (right pad aperture) is not a finite number")

    return left, right, epsilon, open_limit, tight, span_tolerance, \
        close_contact, in_hand


def _decide(left, right, epsilon, open_limit, tight, span_tolerance,
            close_contact, in_hand):
    """The ordered predicate ladder: (action, grip_state, sides, attribution)."""
    # --- per-pad predicates over the declared finger model -------------------
    left_stopped = (left > epsilon) and (left < open_limit)
    right_stopped = (right > epsilon) and (right < open_limit)
    sides = int(left_stopped) + int(right_stopped)
    pair_open = (left >= open_limit) and (right >= open_limit)

    widest = left if left >= right else right
    gap = (left - right) if left >= right else (right - left)
    tight_ok = widest <= tight
    span_ok = gap <= span_tolerance
    contact_reported = bool(close_contact) or bool(in_hand)

    # --- pad-pair state ------------------------------------------------------
    if sides == 2:
        grip_state = "bilateral"
    elif sides == 1:
        grip_state = "unilateral"
    elif pair_open:
        grip_state = "open"
    else:
        grip_state = "empty"

    # --- ordered decision ladder --------------------------------------------
    if sides == 2 and tight_ok and span_ok:
        action = "commit"
        attribution = "none"
    elif sides == 2:
        action = "reseat"
        attribution = "wide_pair" if not tight_ok else "asymmetric_pair"
    elif sides == 1:
        action = "reseat"
        attribution = "unilateral_miss"
    elif contact_reported:
        action = "reseat"
        if bool(close_contact) and (left <= epsilon) and (right <= epsilon):
            attribution = "slipped_past"
        else:
            attribution = "unattributed_contact"
    else:
        action = "abandon"
        attribution = "no_object"

    # --- in-hand claim vs. measured geometry --------------------------------
    trustworthy = not (bool(in_hand) and sides == 0 and not bool(close_contact))

    return action, grip_state, sides, attribution, trustworthy


def run(inputs):
    """Pure decision over one recorded close attempt (no robot call)."""
    try:
        (left, right, epsilon, open_limit, tight, span_tolerance,
         close_contact, in_hand) = _read(inputs)
    except _Uninterpretable as problem:
        return {"rejected": True, "reason": str(problem)}

    action, grip_state, sides, attribution, trustworthy = _decide(
        left, right, epsilon, open_limit, tight, span_tolerance,
        close_contact, in_hand)
    return {
        "action": action,
        "grip_state": grip_state,
        "pinch_sides": int(sides),
        "pad_apertures_rad": [float(left), float(right)],
        "hand_report_trustworthy": bool(trustworthy),
        "failure_attribution": attribution,
    }
