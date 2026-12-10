"""Candidate 03 - staged, class-based grip-and-pull budget reduction.

This candidate decomposes the declared reduction into small named stages
instead of one flat function:

    decode -> validate -> aperture stage -> lift stage -> pinch stage -> report

A ``Sample`` object owns the recorded float64 vector, the ``Aperture`` stage
owns the two active and two idle finger coordinates plus their extremes, and
the ``PinchDecision`` stage resolves the ordered three-way class together
with its declared next action.  The final report is assembled once, in the
frozen output order, from those stages.

The implementation deliberately keeps the recorded numbers unchanged: the
vector is only reshaped, never clamped, re-ordered or filled with defaults.
A sample that is not exactly 20 finite entries is unavailable evidence and is
reported as an input error; an intact sample always yields the normal branch.
"""

import math

import numpy as np

OPERATION = "get_current_joint_positions"
JOINT_COUNT = 20
LIFT_INDEX = 3
ACTIVE_INDICES = (16, 17)
IDLE_INDICES = (18, 19)

CONTACT_FLOOR_RAD = 0.003
CLOSED_LIMIT_RAD = 0.006
OPEN_LIMIT_RAD = 0.0435
LIFT_LOWER_M = 0.0
LIFT_UPPER_M = 0.46
PULL_STROKE_M = 0.10

ACTION_BY_STATE = {
    "held": "continue_pull",
    "marginal": "watch_and_continue",
    "empty": "release_and_reseat",
}


class Sample(object):
    """One recorded 20D articulation vector in published joint order."""

    def __init__(self, vector):
        self.vector = vector
        self.size = int(vector.size)

    @classmethod
    def decode(cls, value):
        if value is None:
            raise ValueError("InputUnavailable: joint_positions is null")
        if isinstance(value, dict):
            if value.get("__ours_array__") is False:
                raise ValueError("unsupported joint_positions container")
            kind = value.get("__ours_type__")
            if kind not in (None, "ndarray"):
                raise ValueError("unsupported joint_positions container: %r" % (kind,))
            if "items" in value:
                value = value["items"]
            elif "tolist" in value:
                value = value["tolist"]
            else:
                raise ValueError("InputUnavailable: joint_positions has no item sequence")
        try:
            vector = np.asarray(value, dtype=np.float64).reshape(-1)
        except (TypeError, ValueError) as exc:
            raise ValueError("joint_positions must be a numeric vector") from exc
        return cls(vector)

    def validate(self, declared_count):
        if self.size != JOINT_COUNT:
            raise ValueError(
                "InputUnavailable: expected %d joint entries, got %d"
                % (JOINT_COUNT, self.size)
            )
        if not bool(np.all(np.isfinite(self.vector))):
            raise ValueError("InputUnavailable: joint vector contains non-finite entries")
        try:
            declared_count = int(declared_count)
        except (TypeError, ValueError) as exc:
            raise ValueError("joint_count must be an integer") from exc
        if declared_count != self.size:
            raise ValueError(
                "InputUnavailable: joint_count %d disagrees with %d recorded entries"
                % (declared_count, self.size)
            )
        return self

    def at(self, index):
        return float(self.vector[index])


class Aperture(object):
    """Active/idle finger coordinates and the active aperture extremes."""

    def __init__(self, sample):
        self.active = [sample.at(ACTIVE_INDICES[0]), sample.at(ACTIVE_INDICES[1])]
        self.idle = [sample.at(IDLE_INDICES[0]), sample.at(IDLE_INDICES[1])]
        self.maximum = max(self.active)
        self.minimum = min(self.active)
        self.contact_margin = self.minimum - CONTACT_FLOOR_RAD


class PinchDecision(object):
    """Ordered-rule pinch class and its declared recommended next action."""

    def __init__(self, aperture):
        hi = aperture.maximum
        lo = aperture.minimum
        if hi >= OPEN_LIMIT_RAD:
            state = "marginal"
        elif hi < CLOSED_LIMIT_RAD:
            state = "empty"
        elif lo < CONTACT_FLOOR_RAD:
            state = "marginal"
        else:
            state = "held"
        self.state = state
        self.action = ACTION_BY_STATE[state]


class LiftBudget(object):
    """Joint4 lift height and the remaining whole-pull-stroke budget."""

    def __init__(self, sample):
        self.lift = sample.at(LIFT_INDEX)
        self.remaining = LIFT_UPPER_M - self.lift
        self.within_limits = bool(LIFT_LOWER_M <= self.lift <= LIFT_UPPER_M)
        self.stroke_possible = bool(self.remaining >= PULL_STROKE_M)
        self.whole_strokes = int(max(0, math.floor(self.remaining / PULL_STROKE_M)))


def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be a mapping")
    if str(inputs.get("operation")) != OPERATION:
        raise ValueError("unsupported operation: %r" % (inputs.get("operation"),))

    sample = Sample.decode(inputs.get("joint_positions"))
    sample.validate(inputs.get("joint_count", JOINT_COUNT))
    aperture = Aperture(sample)
    lift = LiftBudget(sample)
    pinch = PinchDecision(aperture)

    return {
        "joint_count": sample.size,
        "active_fingers_rad": [aperture.active[0], aperture.active[1]],
        "idle_fingers_rad": [aperture.idle[0], aperture.idle[1]],
        "max_aperture_rad": aperture.maximum,
        "min_aperture_rad": aperture.minimum,
        "contact_margin_rad": aperture.contact_margin,
        "lift_joint_m": lift.lift,
        "remaining_lift_m": lift.remaining,
        "lift_within_limits": lift.within_limits,
        "pull_stroke_possible": lift.stroke_possible,
        "whole_pull_strokes": lift.whole_strokes,
        "pinch_state": pinch.state,
        "recommendation": pinch.action,
    }
