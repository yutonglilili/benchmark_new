"""Extract the declared public inputs from one recorded sample_grasp_pose context.

The preparer receives one already-decoded real public context and returns the
input_schema dictionary directly (no inputs/context wrapper, no candidate work).
Only the public sampler return is used: the two aligned lists of world-frame
Lift2 TCP (position 3, quaternion xyzw 4) pairs.
"""


def _decode(value):
    """Decode public codec containers if the context is still encoded."""
    if isinstance(value, dict):
        if value.get("__ours_array__"):
            return [float(x) for x in value.get("items", [])]
        if "__ours_tuple__" in value:
            return [_decode(x) for x in value["__ours_tuple__"]]
        return {k: _decode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_decode(x) for x in value]
    if hasattr(value, "tolist"):
        return _decode(value.tolist())
    return value


def _observation(context):
    """Find the recorded tool return inside the decoded context."""
    current = context
    for _ in range(4):
        if isinstance(current, dict):
            for key in ("observation", "output", "return_value", "context", "material"):
                if key in current:
                    current = current[key]
                    break
            else:
                return None
            continue
        return current
    return current


def _rows(pairs):
    rows = []
    for pair in pairs or []:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            raise ValueError("candidate entry must be an aligned (position, quaternion_xyzw) pair")
        position, quaternion = pair[0], pair[1]
        if len(position) < 3 or len(quaternion) < 4:
            raise ValueError("candidate position needs 3 values and quaternion 4 values")
        rows.append([float(position[0]), float(position[1]), float(position[2]),
                     float(quaternion[0]), float(quaternion[1]),
                     float(quaternion[2]), float(quaternion[3])])
    return rows


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise ValueError("preparation context must be a decoded public context object")
    operation = context.get("operation")
    if operation is not None and operation != "sample_grasp_pose":
        raise ValueError("preparation context operation must be sample_grasp_pose: " + str(operation))
    observation = _decode(_observation(context))
    if isinstance(observation, dict):
        pregrasp = observation.get("pregrasp_candidates", observation.get("pregrasp_poses"))
        grasp = observation.get("grasp_candidates", observation.get("grasp_poses"))
    elif isinstance(observation, (list, tuple)) and len(observation) == 2:
        pregrasp, grasp = observation[0], observation[1]
    else:
        raise ValueError("unsupported sample_grasp_pose return structure")
    pregrasp_rows = _rows(pregrasp)
    grasp_rows = _rows(grasp)
    if len(pregrasp_rows) != len(grasp_rows):
        raise ValueError("sampler returned unaligned candidate lists")
    return {"pregrasp_poses": pregrasp_rows, "grasp_poses": grasp_rows}
