"""Decode one recorded lift2.grasp_object context into the frozen triage input.

The public context is already decoded: args/kwargs are the recorded call
arguments (pregrasp pose, grasp pose, object label, arm) and observation is the
result dictionary returned by the recorded call. Only recorded values are
copied here; nothing is re-measured, repaired or inferred. A recorded call that
produced no result mapping is preserved as observation_available=False with
every flag and text field null, so the triage cannot invent a phase decision
from missing evidence.
"""
try:  # published public signal, shared with the Host
    from ours_public_api import InputUnavailable
except ImportError:  # offline copy so the preparer stays importable on its own
    class InputUnavailable(ValueError):
        pass

OPERATION = "grasp_object"

FLAGS = (
    "success",
    "pregrasp_reached",
    "grasp_reached",
    "postgrasp_lift_reached",
    "gripper_closed",
    "contact_at_grasp",
    "contact_after_lift",
    "object_retained",
    "retention_established",
)
TEXTS = ("failure_phase", "failure_code", "error", "exception_type")


def _argument(context, name, position):
    kwargs = context.get("kwargs") or {}
    if isinstance(kwargs, dict) and name in kwargs:
        return kwargs[name]
    args = context.get("args") or []
    if isinstance(args, (list, tuple)) and len(args) > position:
        return args[position]
    return None


def _flag(observation, name):
    """Recorded boolean copied unchanged; null when the result did not report it."""
    if not isinstance(observation, dict):
        return None
    value = observation.get(name)
    if isinstance(value, bool):
        return value
    return None


def _text(observation, name):
    if not isinstance(observation, dict):
        return None
    value = observation.get(name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise InputUnavailable("recorded " + name + " is not a string")
    return value


def _label(observation, name):
    if isinstance(observation, dict):
        value = observation.get(name)
        if isinstance(value, str) and value.strip():
            return value
    return None


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("public context must be an object")
    if context.get("operation") != OPERATION:
        raise InputUnavailable("context is not a recorded " + OPERATION + " call")
    observation = context.get("observation")
    available = isinstance(observation, dict)
    object_name = _label(observation, "object_name")
    if object_name is None:
        argument = _argument(context, "object_name", 2)
        if isinstance(argument, str) and argument.strip():
            object_name = argument
    arm = None
    if isinstance(observation, dict):
        recorded_arm = observation.get("arm")
        if isinstance(recorded_arm, int) and not isinstance(recorded_arm, bool):
            arm = int(recorded_arm)
    if arm is None:
        argument = _argument(context, "arm", 3)
        if isinstance(argument, int) and not isinstance(argument, bool):
            arm = int(argument)
    prepared = dict(object_name=object_name, arm=arm, observation_available=available)
    for name in FLAGS:
        prepared[name] = _flag(observation, name)
    for name in TEXTS:
        prepared[name] = _text(observation, name)
    return prepared
