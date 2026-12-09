"""Pinch-commit decision from one recorded Lift2 close attempt.

Candidate 03 - signed-margin feasibility test plus a priority decision list.

Method
------
Instead of labelling each pad and then looking the pair up, this candidate
turns the frozen decision into a vector of CONTINUOUS SIGNED MARGINS and then
evaluates an ordered list of guarded rules over their signs:

    band margins per pad (positive = strictly inside the contact band)
        floor_margin_L = left  - epsilon
        floor_margin_R = right - epsilon
        open_margin_L  = open_limit - left
        open_margin_R  = open_limit - right

    usability margins (two stopped pads; positive = strictly admissible,
    zero = exactly on the caller's inclusive limit)
        tight_margin = tight_pad_limit_rad - max(left, right)
        span_margin  = pad_span_tolerance_rad - |left - right|

A pad is stopped on an object when BOTH of its band margins are positive, which
is the frozen strict band written in margin form.  The ordered decision list is

    R1  two stopped pads and tight_margin >= 0 and span_margin >= 0  -> commit
    R2  at least one stopped pad                                     -> reseat
    R3  both pads at or above the open limit                         -> abandon
    R4  anything else (no stopped pad, pair not open)                -> abandon

so 'usable pinching' is a single feasibility query on the usability margins and
the remaining branches are the unusable-pinch / no-contact fallbacks.  The
minimum of the two usability margins is the pinch's usable budget; it is kept
as an internal diagnostic because the frozen normal branch is a closed object,
and it is exactly the quantity the evaluation reports as ranking headroom
evidence, so it never replaces the decision itself.

grip_state is read from the same margin signs in priority order (bilateral,
unilateral, open, empty), and pinch_sides is the margin-form pad count.

Validation uses a fail-fast funnel: small ``_require`` guards raise one private
exception that run() converts into the declared rejection, so an uninterpretable
telemetry set can never leak a partial label.  Rejection reasons name the exact
field that made the close attempt uninterpretable.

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
    "close_command_contact",
    "in_hand_reported",
)


class _Uninterpretable(Exception):
    """Private signal: the recorded telemetry cannot support a decision."""


def _reject(reason):
    return {"rejected": True, "reason": str(reason)}


def _require(condition, reason):
    if not condition:
        raise _Uninterpretable(reason)


def _number(value):
    if isinstance(value, (bool, str, bytes, bytearray)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _flag(value):
    if isinstance(value, bool):
        return value
    if type(value).__name__ == "bool_":
        return bool(value)
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    return None


def _sequence(value):
    if isinstance(value, (str, bytes, bytearray, dict, set, frozenset)):
        return None
    if isinstance(value, (list, tuple)):
        return list(value)
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        try:
            data = tolist()
        except Exception:
            return None
        if isinstance(data, list):
            return data
    if hasattr(value, "__len__") and hasattr(value, "__getitem__"):
        try:
            return [value[index] for index in range(len(value))]
        except Exception:
            return None
    return None


def _margins(left, right, contact_floor, open_limit, tight, span_tolerance):
    """Signed margins of the measured pad pair against the declared model."""
    widest = left if left >= right else right
    return {
        "floor_L": left - contact_floor,
        "floor_R": right - contact_floor,
        "open_L": open_limit - left,
        "open_R": open_limit - right,
        "tight": tight - widest,
        "span": span_tolerance - (right - left if right >= left else left - right),
    }


def _decide(margins):
    """Priority decision list over the margin signs."""
    stopped_left = margins["floor_L"] > 0.0 and margins["open_L"] > 0.0
    stopped_right = margins["floor_R"] > 0.0 and margins["open_R"] > 0.0
    stopped = int(stopped_left) + int(stopped_right)
    both_open = margins["open_L"] <= 0.0 and margins["open_R"] <= 0.0

    if stopped == 2:
        grip_state = "bilateral"
    elif stopped == 1:
        grip_state = "unilateral"
    elif both_open:
        grip_state = "open"
    else:
        grip_state = "empty"

    usable = stopped == 2 and margins["tight"] >= 0.0 and margins["span"] >= 0.0
    if usable:
        action = "commit"
    elif stopped >= 1:
        action = "reseat"
    else:
        action = "abandon"

    usable_budget = min(margins["tight"], margins["span"]) if stopped == 2 else None
    return action, grip_state, stopped, usable_budget


def _evaluate(inputs):
    _require(isinstance(inputs, dict),
             "inputs must be a mapping of the seven declared fields")
    for name in REQUIRED_FIELDS:
        _require(name in inputs, "missing required field: " + name)

    contact_floor = _number(inputs["finger_contact_epsilon_rad"])
    _require(contact_floor is not None and contact_floor > 0.0,
             "finger_contact_epsilon_rad must be a finite positive number")
    open_limit = _number(inputs["finger_open_limit_rad"])
    _require(open_limit is not None and open_limit > 0.0,
             "finger_open_limit_rad must be a finite positive number")
    _require(contact_floor < open_limit,
             "degenerate finger model: the contact floor is not strictly below the "
             "open limit, so the contact band is empty")
    tight = _number(inputs["tight_pad_limit_rad"])
    _require(tight is not None and tight > 0.0,
             "tight_pad_limit_rad must be a finite positive number")
    _require(tight < open_limit,
             "tight_pad_limit_rad must be strictly below finger_open_limit_rad, "
             "otherwise a never-closed finger could be counted as pinching")
    span_tolerance = _number(inputs["pad_span_tolerance_rad"])
    _require(span_tolerance is not None and span_tolerance > 0.0,
             "pad_span_tolerance_rad must be a finite positive number")

    close_contact = _flag(inputs["close_command_contact"])
    _require(close_contact is not None,
             "close_command_contact must be a boolean report")
    in_hand = _flag(inputs["in_hand_reported"])
    _require(in_hand is not None, "in_hand_reported must be a boolean report")

    joints = _sequence(inputs["joint_positions_20"])
    _require(joints is not None,
             "joint_positions_20 is null or not a fixed-order sequence: no measured "
             "pad aperture is available")
    _require(len(joints) == JOINT_COUNT,
             "joint_positions_20 must contain exactly %d entries, got %d"
             % (JOINT_COUNT, len(joints)))
    left = _number(joints[LEFT_APERTURE_INDEX])
    _require(left is not None, "entry 16 (left pad aperture) is not a finite number")
    right = _number(joints[RIGHT_APERTURE_INDEX])
    _require(right is not None, "entry 17 (right pad aperture) is not a finite number")

    margins = _margins(left, right, contact_floor, open_limit, tight, span_tolerance)
    action, grip_state, stopped, usable_budget = _decide(margins)

    # Internal diagnostics only (the frozen normal branch is a closed object).
    _ = (close_contact, usable_budget)

    return {
        "action": action,
        "grip_state": grip_state,
        "pinch_sides": int(stopped),
        "pad_apertures_rad": [float(left), float(right)],
        "hand_report_trustworthy": bool((not in_hand) or stopped == 2),
    }


def run(inputs):
    try:
        return _evaluate(inputs)
    except _Uninterpretable as problem:
        return _reject(str(problem))
