"""Extract one attributed pinch-close case from the frozen recorded public contexts.

The anchor is the recorded ``get_current_joint_positions`` read of a close attempt;
the two Host-bound earlier captures are the ``close_gripper`` contact report and the
``check_object_in_hand`` report of that same attempt.  No candidate logic lives
here: the returned inputs repeat exactly the public values the online consumer
would pass to the tool, including the caller-declared finger model it keeps next
to its own pad limits.
"""
import math

try:  # published rejection type; formal preparation supplies the same class
    from ours_public_api import InputUnavailable
except Exception:  # pragma: no cover - local import path only
    class InputUnavailable(ValueError):
        pass

FINGER_CONTACT_EPSILON_RAD = 0.002
FINGER_OPEN_LIMIT_RAD = 0.0435
TIGHT_PAD_LIMIT_RAD = 0.010875
PAD_SPAN_TOLERANCE_RAD = 0.0025
ANCHOR_OPERATION = "get_current_joint_positions"
JOINT_COUNT = 20


def _binding(context, role):
    for holder_key in ("public_bindings", "bindings"):
        holder = context.get(holder_key)
        if isinstance(holder, dict):
            entry = holder.get(role)
            if isinstance(entry, dict):
                return entry
    return None


def _bound_context(context, role):
    """Return the decoded public context of an earlier bound capture."""
    entry = _binding(context, role)
    if not isinstance(entry, dict):
        raise InputUnavailable("missing public binding: " + role)
    if entry.get("status") != "available":
        raise InputUnavailable("binding " + role + " status " + str(entry.get("status")))
    bound = entry.get("context")
    if not isinstance(bound, dict):
        raise InputUnavailable("binding " + role + " carries no decoded public context")
    return bound


def _boolean_observation(bound, role):
    value = bound.get("observation")
    if isinstance(value, bool):
        return value
    raise InputUnavailable("binding " + role + " has no boolean observation")


def _joint_vector(context):
    operation = context.get("operation")
    if operation is not None and operation != ANCHOR_OPERATION:
        raise InputUnavailable("anchor is not a recorded joint-state read")
    raw = context.get("observation")
    if raw is None:
        raise InputUnavailable("anchor joint read is unavailable")
    try:
        values = [float(x) for x in raw]
    except (TypeError, ValueError):
        raise InputUnavailable("anchor joint read is not a numeric vector")
    if len(values) != JOINT_COUNT:
        raise InputUnavailable("anchor joint read is not the 20D Lift2 state")
    if any(not math.isfinite(x) for x in values):
        raise InputUnavailable("anchor joint read contains non-finite entries")
    return values


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("anchor context is not a decoded public context")
    joints = _joint_vector(context)
    close_result = _boolean_observation(_bound_context(context, "close_command"), "close_command")
    hand_report = _boolean_observation(_bound_context(context, "hand_report"), "hand_report")
    if not FINGER_CONTACT_EPSILON_RAD < FINGER_OPEN_LIMIT_RAD:
        raise InputUnavailable("declared finger model has no contact band")
    if not TIGHT_PAD_LIMIT_RAD < FINGER_OPEN_LIMIT_RAD:
        raise InputUnavailable("declared tight-pad limit is not below the open limit")
    if not PAD_SPAN_TOLERANCE_RAD > 0.0:
        raise InputUnavailable("declared span tolerance is not positive")
    return {
        "joint_positions_20": joints,
        "finger_contact_epsilon_rad": FINGER_CONTACT_EPSILON_RAD,
        "finger_open_limit_rad": FINGER_OPEN_LIMIT_RAD,
        "tight_pad_limit_rad": TIGHT_PAD_LIMIT_RAD,
        "pad_span_tolerance_rad": PAD_SPAN_TOLERANCE_RAD,
        "close_command_contact": close_result,
        "in_hand_reported": hand_report,
    }
