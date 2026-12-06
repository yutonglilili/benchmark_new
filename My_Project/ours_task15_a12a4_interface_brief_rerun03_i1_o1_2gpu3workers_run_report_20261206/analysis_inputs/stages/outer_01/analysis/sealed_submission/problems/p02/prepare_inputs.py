"""Extract one recorded public get_room_context observation into the frozen p02 input.

The Host calls prepare_inputs(context) once per saved public context. This module
only copies recorded values (numpy arrays or replay-encoded values) into ordinary
JSON numbers. It never derives a goal, never runs the candidate algorithm, never
fabricates a destination and never reads another case.
"""
import math


def _plain(value):
    """Decode one recorded public value into plain JSON-able Python objects."""
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            import base64
            import io
            import numpy as np
            return np.load(io.BytesIO(base64.b64decode(value["npy"])), allow_pickle=False)
        if kind == "float":
            return float(value["value"])
        if kind == "dict":
            return {k: _plain(v) for k, v in value["items"].items()}
        if kind in ("list", "tuple"):
            items = [_plain(v) for v in value["items"]]
            return tuple(items) if kind == "tuple" else items
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "tolist"):
        return value.tolist()
    return value


def _floats(value, length):
    data = _plain(value)
    if hasattr(data, "tolist"):
        data = data.tolist()
    if not isinstance(data, (list, tuple)) or len(data) != length:
        raise ValueError("expected %d recorded numbers" % length)
    out = []
    for item in data:
        item = _plain(item)
        if isinstance(item, (list, tuple)):
            if len(item) != 1:
                raise ValueError("expected a scalar recorded number")
            item = item[0]
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError("expected a recorded number")
        item = float(item)
        if not math.isfinite(item):
            raise ValueError("recorded number is not finite")
        out.append(item)
    return out


def _get(container, name):
    if isinstance(container, dict):
        return container.get(name)
    return getattr(container, name, None)


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    entry = context
    inner = _get(entry, "context")
    if inner is not None and _get(inner, "observation") is not None:
        entry = inner
    operation = _get(entry, "operation") or "get_room_context"
    if operation != "get_room_context":
        raise InputUnavailable("recorded context is not a get_room_context observation")
    observation = _plain(_get(entry, "observation"))
    if not isinstance(observation, dict):
        raise InputUnavailable("recorded get_room_context observation is not a mapping")
    base = _floats(observation.get("base_pose_world_xyyaw"), 3)
    table = observation.get("destinations_world_xyyaw")
    if not isinstance(table, dict) or not table:
        raise InputUnavailable("recorded destination table is missing or empty")
    destinations = {}
    for room, points in table.items():
        points = _plain(points)
        if not isinstance(room, str) or not room or not isinstance(points, dict) or not points:
            raise InputUnavailable("recorded destination table has an unusable room entry")
        destinations[room] = {}
        for point, pose in points.items():
            if not isinstance(point, str) or not point:
                raise InputUnavailable("recorded destination table has an unusable point name")
            try:
                destinations[room][point] = _floats(pose, 3)
            except (TypeError, ValueError) as exc:
                raise InputUnavailable("recorded destination pose is not [x, y, yaw]: " + str(exc))
    requested = "kitchen.observation_1"
    room, _, point = requested.partition(".")
    if room not in destinations or point not in destinations[room]:
        raise InputUnavailable("recorded destination table has no " + requested)
    return {
        "base_pose_world_xyyaw": base,
        "destinations_world_xyyaw": destinations,
        "requested_destination": requested,
    }
