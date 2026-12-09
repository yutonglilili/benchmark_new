"""Decode one recorded lift2.get_object_pose context into the cup-admissibility input.

Only recorded public values are copied: the recorded prompt/entity, the recorded number
of filtered surface points, the recorded OBB extent and a deterministic stride subsample
of the recorded world-frame points. Nothing is re-measured, repaired or defaulted; a
context that did not record a cup detection is refused instead of being filled with an
invented value.
"""
import math

try:  # published public signal, shared with the Host
    from ours_public_api import InputUnavailable
except ImportError:  # offline copy so the preparer stays importable on its own
    class InputUnavailable(ValueError):
        pass

OPERATION = "get_object_pose"
TARGET = "orange cup"
MAX_ROWS = 192


def _rows(value, name):
    if value is None:
        raise InputUnavailable("recorded " + name + " is missing")
    try:
        rows = [[float(item) for item in row] for row in value]
    except (TypeError, ValueError):
        raise InputUnavailable("recorded " + name + " is not a numeric array")
    for row in rows:
        if len(row) != 3 or any(not math.isfinite(item) for item in row):
            raise InputUnavailable("recorded " + name + " has a malformed row")
    return rows


def _triple(value, name):
    if value is None:
        raise InputUnavailable("recorded " + name + " is missing")
    try:
        items = [float(item) for item in value]
    except (TypeError, ValueError):
        raise InputUnavailable("recorded " + name + " is not numeric")
    if len(items) != 3 or any(not math.isfinite(item) for item in items):
        raise InputUnavailable("recorded " + name + " is not a finite 3-vector")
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
    if entity.lower() != TARGET:
        raise InputUnavailable("recorded detection is not the cup prompt: " + entity)
    observation = context.get("observation")
    if not isinstance(observation, (list, tuple)) or len(observation) < 5:
        raise InputUnavailable("recorded observation is not a 5-value detection tuple")
    if observation[0] is None or observation[3] is None:
        raise InputUnavailable("recorded detection returned no surface points")
    points = _rows(observation[3], "points")
    if not points:
        raise InputUnavailable("recorded detection has an empty cloud")
    extent = _triple(observation[2], "OBB extent")
    step = max(1, int(math.ceil(len(points) / float(MAX_ROWS))))
    return {
        "target_entity": entity,
        "point_count": int(len(points)),
        "extent_m": extent,
        "points_world": points[::step],
    }
