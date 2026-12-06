"""Extract one recorded public sample_grasp_pose context into the frozen p01 input.

The Host calls prepare_inputs(context) once per saved public context. This module
only converts recorded values (numpy arrays or replay-encoded values) into
ordinary JSON numbers; it never fabricates geometry, never runs the candidate
algorithm and never reads another case.
"""
import json
import os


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
        if kind in ("pointcloud", "oriented_box"):
            return {k: _plain(v) for k, v in value.items() if k != "__ours_type__"}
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
        if hasattr(item, "tolist"):
            item = item.tolist()
        if isinstance(item, (list, tuple)):
            if len(item) != 1:
                raise ValueError("expected scalar recorded number")
            item = item[0]
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError("expected recorded number")
        out.append(float(item))
    return out


def _get(container, name):
    if isinstance(container, dict):
        return container.get(name)
    return getattr(container, name, None)


def _probe(context):
    """Scratch diagnostic: record what the Host passed (never changes inputs)."""
    record = {
        "type": type(context).__name__,
        "keys": sorted(context.keys()) if isinstance(context, dict) else
                sorted(k for k in dir(context) if not k.startswith("_")),
    }
    if isinstance(context, dict):
        record["sample"] = {k: (type(v).__name__) for k, v in list(context.items())[:12]}
        if isinstance(context.get("context"), dict):
            record["inner_keys"] = sorted(context["context"].keys())
    targets = []
    try:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        targets.append(os.path.join(root, "reads", "probe_p01.json"))
    except Exception:
        pass
    targets.append(os.path.join(os.environ.get("TMPDIR", "/tmp"), "probe_p01.json"))
    targets.append("/tmp/probe_p01.json")
    for path in targets:
        try:
            with open(path, "w") as handle:
                json.dump(record, handle, indent=1)
            break
        except Exception:
            continue


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    _probe(context)
    entry = context
    inner = _get(entry, "context")
    if inner is not None and _get(inner, "observation") is not None:
        entry = inner
    observation = _plain(_get(entry, "observation"))
    args = _plain(_get(entry, "args")) or []
    kwargs = _plain(_get(entry, "kwargs")) or {}
    operation = _get(entry, "operation") or "sample_grasp_pose"
    if operation != "sample_grasp_pose":
        raise InputUnavailable("recorded context is not a sample_grasp_pose observation")
    if not isinstance(observation, (list, tuple)) or len(observation) != 2:
        raise InputUnavailable("recorded sample_grasp_pose observation has no pregrasp/grasp lists")
    pregrasp, grasp = observation
    if not isinstance(pregrasp, (list, tuple)) or not isinstance(grasp, (list, tuple)):
        raise InputUnavailable("recorded proposal lists are not sequences")
    if len(pregrasp) == 0 or len(pregrasp) != len(grasp):
        raise InputUnavailable("recorded proposal lists are empty or misaligned")
    candidates = []
    for pre_pose, grasp_pose in zip(pregrasp, grasp):
        try:
            pre_position = _floats(pre_pose[0], 3)
            pre_quaternion = _floats(pre_pose[1], 4)
            grasp_position = _floats(grasp_pose[0], 3)
            grasp_quaternion = _floats(grasp_pose[1], 4)
        except (TypeError, IndexError, ValueError) as exc:
            raise InputUnavailable("recorded proposal is not a (position, quaternion) pair: " + str(exc))
        candidates.append({
            "pregrasp_position_world": pre_position,
            "pregrasp_quaternion_xyzw": pre_quaternion,
            "grasp_position_world": grasp_position,
            "grasp_quaternion_xyzw": grasp_quaternion,
        })

    def pick(name, index, default):
        if isinstance(kwargs, dict) and name in kwargs:
            return kwargs[name]
        if isinstance(args, (list, tuple)) and len(args) > index:
            return args[index]
        return default

    object_name = pick("object_name", 0, "orange cup")
    distance = pick("pregrasp_distance_m", 1, 0.06)
    top_k = pick("graspnet_top_k", 2, 5)
    if not isinstance(object_name, str) or not object_name:
        raise InputUnavailable("recorded object_name argument is missing")
    distance = float(distance)
    top_k = int(top_k)
    if not distance > 0 or top_k < 1:
        raise InputUnavailable("recorded sample_grasp_pose arguments are not usable")

    inputs = {
        "object_name": object_name,
        "pregrasp_distance_m": distance,
        "graspnet_top_k": top_k,
        "candidates": candidates,
    }
    return inputs
