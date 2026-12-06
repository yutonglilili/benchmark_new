"""Convert ONE saved public sample_grasp_pose capture into the p01 case input.

Only the recorded public operation, its arguments and its returned observation
are used.  No other case, no private reference and no candidate algorithm is
read here.  An incompatible capture raises InputUnavailable so that the Host
excludes it instead of fabricating geometry.
"""
import math

from ours_public_api import InputUnavailable
from public_codec import restore_public


def _as_capture(value):
    """A capture is an operation record; accept plain dicts or attribute records."""
    if isinstance(value, dict):
        return value
    if hasattr(value, "__dict__"):
        return dict(vars(value))
    return None


def _captures(context):
    """One context may be a single capture or a small bundle of recorded reads."""
    single = _as_capture(context)
    if single is not None:
        for key in ("calls", "captures", "observations", "reads", "records"):
            rows = single.get(key)
            if isinstance(rows, (list, tuple)) and rows and all(_as_capture(row) is not None for row in rows):
                return [_as_capture(row) for row in rows]
        return [single]
    if isinstance(context, (list, tuple)):
        rows = [_as_capture(row) for row in context]
        if rows and all(row is not None for row in rows):
            return rows
    raise InputUnavailable("p01 needs a recorded sample_grasp_pose capture")


def _vector(value, size, label):
    restored = restore_public(value)
    try:
        flat = [float(x) for x in restored]
    except (TypeError, ValueError) as exc:
        raise InputUnavailable("p01 " + label + " is not a numeric vector") from exc
    if len(flat) != size or not all(math.isfinite(x) for x in flat):
        raise InputUnavailable("p01 " + label + " is not a finite " + str(size) + "-vector")
    return flat


def _pose(pair, label):
    restored = restore_public(pair)
    if not isinstance(restored, (list, tuple)) or len(restored) != 2:
        raise InputUnavailable("p01 " + label + " is not a (position, quaternion) pair")
    return _vector(restored[0], 3, label + " position"), _vector(restored[1], 4, label + " quaternion")


def _sample_capture(rows):
    """Prefer the last recorded sample_grasp_pose call that carries a usable return."""
    chosen, empty = None, None
    for row in rows:
        if row.get("operation") != "sample_grasp_pose":
            continue
        observation = restore_public(row.get("observation"))
        if observation is None:
            continue
        if (isinstance(observation, (list, tuple)) and len(observation) == 2
                and all(item is None for item in observation)):
            empty = row
            continue
        chosen = row
    if chosen is None:
        if empty is not None:
            return empty, None, None
        raise InputUnavailable("p01 capture has no recorded sample_grasp_pose return")
    observation = restore_public(chosen.get("observation"))
    if not isinstance(observation, (list, tuple)) or len(observation) != 2:
        raise InputUnavailable("p01 sample_grasp_pose return is not a pregrasp/grasp pair")
    pregrasps, grasps = observation
    if pregrasps is None or grasps is None:
        return chosen, None, None
    if not isinstance(pregrasps, (list, tuple)) or not isinstance(grasps, (list, tuple)):
        raise InputUnavailable("p01 sample_grasp_pose return lists are not sequences")
    if len(pregrasps) != len(grasps):
        raise InputUnavailable("p01 pregrasp and grasp lists differ in length")
    return chosen, list(pregrasps), list(grasps)


def _positive(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def prepare(context):
    rows = _captures(context)
    capture, pregrasps, grasps = _sample_capture(rows)
    args = restore_public(capture.get("args")) or []
    if not isinstance(args, (list, tuple)) or not args or not isinstance(args[0], str) or not args[0].strip():
        raise InputUnavailable("p01 recorded sample_grasp_pose call lacks its object name argument")
    candidates = []
    if pregrasps is not None:
        for index, (pregrasp, grasp) in enumerate(zip(pregrasps, grasps)):
            position, quaternion = _pose(pregrasp, "candidate %d pregrasp" % index)
            grasp_position, _ = _pose(grasp, "candidate %d grasp" % index)
            candidates.append({"index": index, "pregrasp_position": position,
                               "grasp_position": grasp_position,
                               "quaternion_xyzw": quaternion})
    inputs = {"candidates": candidates, "object_name": args[0].strip(),
              "operation": "sample_grasp_pose"}
    distance = _positive(args[1]) if len(args) > 1 else None
    if distance is not None:
        inputs["pregrasp_distance_m"] = distance
    if isinstance(capture.get("capture_id"), str):
        inputs["capture_id"] = capture["capture_id"]
    stamp = restore_public(capture.get("capture_stamp"))
    if isinstance(stamp, dict):
        inputs["capture_stamp"] = {str(k): v for k, v in stamp.items()
                                   if isinstance(v, (int, float, str, bool)) or v is None}
    # The Host may consume either the returned mapping itself or its "inputs"
    # entry; both carry exactly the declared public fields.
    return dict(inputs, inputs=inputs,
                context={"operation": "sample_grasp_pose",
                         "capture_id": inputs.get("capture_id"),
                         "capture_stamp": inputs.get("capture_stamp")})



def prepare_inputs(context):
    return prepare(context)
