"""Decode one recorded lift2.grasp_object context into the frozen retention-audit input.

Only recorded public values are copied from the recorded observation: the
post-grasp contact flags, the recorded contact-mode labels, the recorded
object_retained flag and the recorded failure_code/failure_phase. Nothing is
re-measured, repaired or defaulted; a recording that does not supply a
required key, or supplies a non-boolean/non-string value, is refused instead of
being filled with an invented value.
"""

try:  # published public signal, shared with the Host
    from ours_public_api import InputUnavailable
except ImportError:  # offline copy so the preparer stays importable on its own
    class InputUnavailable(ValueError):
        pass

OPERATION = "grasp_object"

REQUIRED_FLAGS = (
    "grasp_reached",
    "gripper_closed",
    "contact_at_grasp",
    "contact_after_lift",
    "object_retained",
)
REQUIRED_TEXT = (
    "contact_mode_at_grasp",
    "contact_mode_after_lift",
    "failure_code",
    "failure_phase",
)


def _observation(context):
    if not isinstance(context, dict):
        raise InputUnavailable("public context must be an object")
    if context.get("operation") != OPERATION:
        raise InputUnavailable("context is not a recorded " + OPERATION + " call")
    observation = context.get("observation")
    if not isinstance(observation, dict):
        raise InputUnavailable("recorded " + OPERATION + " result is not a mapping")
    return observation


def _flag(observation, name):
    """Recorded boolean flag, or None when the recording says null."""
    if name not in observation:
        raise InputUnavailable("recorded " + name + " is missing from the grasp result")
    value = observation[name]
    if value is None:
        return None
    if not isinstance(value, bool):
        raise InputUnavailable("recorded " + name + " is not a boolean")
    return value


def _label(observation, name):
    """Recorded label, copied lowercased; None stays None (not 'none')."""
    if name not in observation:
        raise InputUnavailable("recorded " + name + " is missing from the grasp result")
    value = observation[name]
    if value is None:
        return None
    if not isinstance(value, str):
        raise InputUnavailable("recorded " + name + " is not text")
    return value.strip().lower()


def prepare_inputs(context):
    observation = _observation(context)
    inputs = {}
    for name in REQUIRED_FLAGS:
        inputs[name] = _flag(observation, name)
    for name in REQUIRED_TEXT:
        inputs[name] = _label(observation, name)
    return {
        "grasp_reached": inputs["grasp_reached"],
        "gripper_closed": inputs["gripper_closed"],
        "contact_at_grasp": inputs["contact_at_grasp"],
        "contact_mode_at_grasp": inputs["contact_mode_at_grasp"],
        "contact_after_lift": inputs["contact_after_lift"],
        "contact_mode_after_lift": inputs["contact_mode_after_lift"],
        "object_retained": inputs["object_retained"],
        "failure_code": inputs["failure_code"],
        "failure_phase": inputs["failure_phase"],
    }
