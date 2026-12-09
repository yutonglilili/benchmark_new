"""Pinch-commit decision from one recorded Lift2 close attempt.

Candidate 02 - order-statistic region algebra with a self-consistency guard.

Method
------
The two measured left-gripper pad apertures (fixed-order 20D joint state
entries 16 and 17) are reduced to their order statistics

    lo = min(left, right)      hi = max(left, right)

and the state of the pad pair is derived from WHERE the pair sits relative to
the caller's contact band, not from two independent per-pad labels:

    lo >= open_limit                          -> open        (0 stopped)
    lo >  epsilon and hi <  open_limit        -> bilateral   (2 stopped)
    (epsilon < hi < open_limit and lo <= epsilon)
      or (epsilon < lo < open_limit and hi >= open_limit)
                                              -> unilateral  (1 stopped)
    otherwise (no pad inside the band, not open) -> empty    (0 stopped)

Because the band is a single open interval, each region is a rectangle in the
(lo, hi) plane, so membership is one conjunction of strict comparisons.  The
same strictness that the frozen contract applies to the band edges is applied
here exactly once.

The usability test is expressed on the same statistics: with two stopped pads,

    widest pad   = hi                     -> hi <= tight_pad_limit_rad
    asymmetry    = hi - lo                -> hi - lo <= pad_span_tolerance_rad

so 'usable pinch' is the intersection of two half-planes in (lo, hi).  A commit
requires both (inclusive, as the frozen contract states); failing either makes
the pinch present-but-unusable, i.e. reseat.

As an independent check the candidate also counts the pads one by one with a
plain per-pad predicate and rejects its own output if the region derivation and
that count ever disagree.  For finite apertures they agree by construction, so
the guard can only fire on telemetry that slipped past validation.

pinch_sides is the per-pad count and the action follows the frozen count table
(2 -> commit or reseat, 1 -> reseat, 0 -> abandon).  The recorded booleans are
validated and then used only for the declared trust rule; they never prove a
pinch.  The measured shortfall from the open limit is an internal diagnostic
only, because the frozen normal branch is a closed five-field object.

Uninterpretable telemetry is answered by sequential guard clauses that return
the declared rejection with a specific reason (no label is emitted).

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


def _reject(reason):
    return {"rejected": True, "reason": str(reason)}


def _number(value):
    if isinstance(value, (bool, str, bytes, bytearray)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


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


def _stopped(aperture, contact_floor, open_limit):
    """Plain per-pad predicate used for the independent re-count."""
    return contact_floor < aperture < open_limit


def _region(lo, hi, contact_floor, open_limit):
    """Derive (grip_state, stopped count) from the (lo, hi) region membership."""
    if lo >= open_limit:
        return "open", 0
    if lo > contact_floor and hi < open_limit:
        return "bilateral", 2
    upper_side_only = (contact_floor < hi < open_limit) and lo <= contact_floor
    lower_side_only = (contact_floor < lo < open_limit) and hi >= open_limit
    if upper_side_only or lower_side_only:
        return "unilateral", 1
    return "empty", 0


def run(inputs):
    if not isinstance(inputs, dict):
        return _reject("inputs must be a mapping of the seven declared fields")

    missing = [name for name in REQUIRED_FIELDS if name not in inputs]
    if missing:
        return _reject("missing required field(s): " + ", ".join(missing))

    contact_floor = _number(inputs["finger_contact_epsilon_rad"])
    if contact_floor is None or contact_floor <= 0.0:
        return _reject("finger_contact_epsilon_rad must be a finite positive number")
    open_limit = _number(inputs["finger_open_limit_rad"])
    if open_limit is None or open_limit <= 0.0:
        return _reject("finger_open_limit_rad must be a finite positive number")
    if not contact_floor < open_limit:
        return _reject(
            "degenerate finger model: the contact floor is not strictly below the "
            "open limit, so the contact band is empty"
        )
    tight = _number(inputs["tight_pad_limit_rad"])
    if tight is None or tight <= 0.0:
        return _reject("tight_pad_limit_rad must be a finite positive number")
    if not tight < open_limit:
        return _reject(
            "tight_pad_limit_rad must be strictly below finger_open_limit_rad, "
            "otherwise a never-closed finger could be counted as pinching"
        )
    span_tolerance = _number(inputs["pad_span_tolerance_rad"])
    if span_tolerance is None or span_tolerance <= 0.0:
        return _reject("pad_span_tolerance_rad must be a finite positive number")

    close_contact = _flag(inputs["close_command_contact"])
    if close_contact is None:
        return _reject("close_command_contact must be a boolean report")
    in_hand = _flag(inputs["in_hand_reported"])
    if in_hand is None:
        return _reject("in_hand_reported must be a boolean report")

    raw_joints = inputs["joint_positions_20"]
    joints = _sequence(raw_joints)
    if joints is None:
        return _reject(
            "joint_positions_20 is null or not a fixed-order sequence: no measured "
            "pad aperture is available"
        )
    if len(joints) != JOINT_COUNT:
        return _reject(
            "joint_positions_20 must contain exactly %d entries, got %d"
            % (JOINT_COUNT, len(joints))
        )
    left = _number(joints[LEFT_APERTURE_INDEX])
    if left is None:
        return _reject("entry 16 (left pad aperture) is not a finite number")
    right = _number(joints[RIGHT_APERTURE_INDEX])
    if right is None:
        return _reject("entry 17 (right pad aperture) is not a finite number")

    lo, hi = (left, right) if left <= right else (right, left)
    grip_state, stopped_from_region = _region(lo, hi, contact_floor, open_limit)

    stopped = int(_stopped(left, contact_floor, open_limit)) + int(
        _stopped(right, contact_floor, open_limit)
    )
    if stopped != stopped_from_region:
        return _reject(
            "internal inconsistency: (lo, hi) region %r implies %d stopped pad(s) "
            "but the per-pad count is %d"
            % (grip_state, stopped_from_region, stopped)
        )

    if stopped == 2:
        tight_margin = tight - hi
        span_margin = span_tolerance - (hi - lo)
        action = "commit" if (tight_margin >= 0.0 and span_margin >= 0.0) else "reseat"
    elif stopped == 1:
        action = "reseat"
    else:
        action = "abandon"

    # Internal diagnostics only: the frozen normal branch is a closed object.
    _shortfall_rad = (open_limit - left, open_limit - right)
    _ = (close_contact, _shortfall_rad)

    return {
        "action": action,
        "grip_state": grip_state,
        "pinch_sides": int(stopped),
        "pad_apertures_rad": [float(left), float(right)],
        "hand_report_trustworthy": bool((not in_hand) or stopped == 2),
    }
