"""Decode one recorded lift2.get_object_pose context into the insertion-frame input.

Only recorded public values are copied: the recorded prompt/entity, the recorded number
of filtered surface points, the recorded OBB quaternion (wxyz), extent and centre.
Nothing is re-estimated, repaired or defaulted; a context that did not record a cabinet
detection is refused instead of being filled with an invented value.
"""
import math

try:  # published public signal, shared with the Host
    from ours_public_api import InputUnavailable
except ImportError:  # offline copy so the preparer stays importable on its own
    class InputUnavailable(ValueError):
        pass

OPERATION = "get_object_pose"
TARGET = "open cabinet"


def _vector(value, name, size):
    if value is None:
        raise InputUnavailable("recorded " + name + " is missing")
    try:
        items = [float(item) for item in value]
    except (TypeError, ValueError):
        raise InputUnavailable("recorded " + name + " is not numeric")
    if len(items) != size or any(not math.isfinite(item) for item in items):
        raise InputUnavailable("recorded " + name + " is not a finite " + str(size) + "-vector")
    return items


def _entity(context):
    name = context.get("target_entity")
    if not isinstance(name, str) or not name.strip():
        args = context.get("args") or []
        name = args[0] if isinstance(args, (list, tuple)) and args else None
    if not isinstance(name, str) or not name.strip():
        raise InputUnavailable("recorded call has no target entity name")
    return name.strip()


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("public context must be an object")
    if context.get("operation") != OPERATION:
        raise InputUnavailable("context is not a recorded " + OPERATION + " call")
    entity = _entity(context)
    if entity.lower() not in (TARGET, "the " + TARGET):
        raise InputUnavailable("recorded detection is not the cabinet prompt: " + entity)
    observation = context.get("observation")
    if not isinstance(observation, (list, tuple)) or len(observation) < 5:
        raise InputUnavailable("recorded observation is not a 5-value detection tuple")
    if observation[0] is None or observation[3] is None:
        raise InputUnavailable("recorded detection returned no surface geometry")
    quaternion = _vector(observation[1], "OBB quaternion", 4)
    norm = math.sqrt(sum(item * item for item in quaternion))
    if not math.isfinite(norm) or norm <= 0.0:
        raise InputUnavailable("recorded OBB quaternion has zero norm")
    return {
        "target_entity": entity,
        "point_count": int(len(list(observation[3]))),
        "quaternion_wxyz": quaternion,
        "extent_m": _vector(observation[2], "OBB extent", 3),
        "center_world": _vector(observation[0], "OBB position", 3),
    }
