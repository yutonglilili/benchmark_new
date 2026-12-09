"""Candidate 01 - scalar (straight-line) pre-execution audit of one recorded
lift2.solve_ik joint target.

For one already-decoded public solve_ik context this tool reads the shared
prismatic lift entry (20-D index 3, joint4, metres), compares it with the
documented move_lift admissible range [0.0, 0.46] m, reports the remaining
upper headroom (negative when the recorded target sits above the documented
limit), the two finger entries at indices 18 and 19 that
move_to_joint_positions ignores, the norm defect of the requested wxyz goal
quaternion and the target length, then decides whether the returned 20-D
target may be forwarded unchanged.

The recorded values are read, never repaired: no normalisation, no clamping
into range, no reordering and no re-solving.  Pure standard-library scalar
arithmetic (math only), so no array library is imported or required.
"""

from __future__ import annotations

import math

# ---------------------------------------------------------------------------
# Documented limits, indices and interface constants (frozen contract values).
# ---------------------------------------------------------------------------
LIFT_LOWER_LIMIT_M = 0.0          # move_lift admissible lower joint4 position
LIFT_UPPER_LIMIT_M = 0.46         # move_lift admissible upper joint4 position
LIFT_INDEX = 3                    # absolute shared lift (joint4) in the 20-D target
LEFT_FINGER_INDEX = 18            # ignored by move_to_joint_positions
RIGHT_FINGER_INDEX = 19           # ignored by move_to_joint_positions
LIMIT_TOLERANCE = 1e-9            # "at the upper limit" comparison tolerance
QUATERNION_NORM_TOLERANCE = 1e-3  # accepted | ||q_wxyz|| - 1 |
REQUIRED_TARGET_LENGTH = 20       # complete lift2 joint target
REJECTION_ERROR = "unusable_solve_ik_result"


class UnusableSolveIKResult(ValueError):
    """The recorded solve_ik result cannot carry a forwardable joint target."""

    def __init__(self, reason):
        text = str(reason).strip() or "recorded solve_ik result is unusable"
        super().__init__(text)
        self.reason = text

    def branch(self):
        """Fixed rejection branch: no numbers, so nothing downstream executes."""
        return {"error": REJECTION_ERROR, "reason": self.reason}


def _number(value, what):
    """Coerce one recorded scalar to a finite float or reject the result."""
    if isinstance(value, bool):
        raise UnusableSolveIKResult("%s is a boolean, not a plain number" % what)
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise UnusableSolveIKResult("%s is not a plain number" % what)
    if not math.isfinite(out):
        raise UnusableSolveIKResult("%s is not finite" % what)
    return out


def _entries(raw, what):
    """Copy a recorded joint/quaternion sequence entry by entry, in order."""
    if raw is None or isinstance(raw, (str, bytes, dict)):
        raise UnusableSolveIKResult("%s is not a sequence of numbers" % what)
    try:
        items = list(raw)
    except TypeError:
        raise UnusableSolveIKResult("%s is not a sequence of numbers" % what)
    return [_number(value, "%s[%d]" % (what, index))
            for index, value in enumerate(items)]


def _target(raw):
    """Return the recorded joint target when it is a complete 20-D target."""
    entries = _entries(raw, "target_joint_positions")
    if len(entries) < REQUIRED_TARGET_LENGTH:
        raise UnusableSolveIKResult(
            "recorded joint target has %d entries; a complete %d-D lift2 target "
            "is required to read the lift and both finger entries"
            % (len(entries), REQUIRED_TARGET_LENGTH))
    return entries


def _quaternion(raw):
    """Return the recorded w, x, y, z goal quaternion exactly as requested."""
    entries = _entries(raw, "quaternion_wxyz")
    if len(entries) != 4:
        raise UnusableSolveIKResult(
            "quaternion_wxyz has %d entries; the solve_ik interface order is w, x, y, z"
            % len(entries))
    return entries


def run(inputs):
    """Audit one recorded solve_ik target; return the normal or rejection branch."""
    if not isinstance(inputs, dict):
        return UnusableSolveIKResult(
            "inputs must be a mapping of the frozen audit fields").branch()

    try:
        target = _target(inputs.get("target_joint_positions"))
        w, x, y, z = _quaternion(inputs.get("quaternion_wxyz"))
    except UnusableSolveIKResult as exc:
        return exc.branch()

    lift = target[LIFT_INDEX]                     # absolute joint4 position, metres
    fingers = [target[LEFT_FINGER_INDEX], target[RIGHT_FINGER_INDEX]]

    lift_within_limits = (lift >= LIFT_LOWER_LIMIT_M) and (lift <= LIFT_UPPER_LIMIT_M)
    lift_at_upper_limit = abs(lift - LIFT_UPPER_LIMIT_M) <= LIMIT_TOLERANCE
    headroom = LIFT_UPPER_LIMIT_M - lift          # negative above the limit

    norm = math.hypot(w, x, y, z)                 # ||q_wxyz||, recorded value
    norm_error = abs(norm - 1.0)
    length = len(target)

    admissible = bool(lift_within_limits
                      and length == REQUIRED_TARGET_LENGTH
                      and norm_error <= QUATERNION_NORM_TOLERANCE)

    return {
        "lift_joint_position_m": lift,
        "lift_within_limits": bool(lift_within_limits),
        "lift_at_upper_limit": bool(lift_at_upper_limit),
        "lift_upper_headroom_m": headroom,
        "finger_entries": fingers,
        "quaternion_norm_error": norm_error,
        "target_length": length,
        "execution_admissible": admissible,
    }
