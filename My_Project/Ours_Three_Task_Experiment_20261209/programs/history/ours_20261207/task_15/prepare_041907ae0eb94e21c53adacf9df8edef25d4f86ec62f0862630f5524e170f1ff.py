"""Extract one recorded sample_grasp_pose candidate pair list into frozen p02 inputs.

Only extraction and representation conversion happen here: the two aligned candidate
lists of the recorded call are emitted as lists of {position, quaternion_xyzw} objects
with plain Python floats (world-frame metres, XYZW quaternions, metres for the recorded
pregrasp standoff). No standoff, tilt, viability decision or selection is computed here.
"""


def _floats(value, length):
    """One recorded numeric vector -> list of `length` finite floats, else None."""
    if value is None:
        return None
    try:
        rows = list(value)
    except TypeError:
        return None
    if len(rows) != length:
        return None
    out = []
    for item in rows:
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if number != number or number in (float("inf"), float("-inf")):
            return None
        out.append(number)
    return out


def _pose(value):
    """One recorded (position, quaternion) pair -> {"position", "quaternion_xyzw"}."""
    try:
        pair = list(value)
    except TypeError:
        return None
    if len(pair) != 2:
        return None
    position = _floats(pair[0], 3)
    quaternion = _floats(pair[1], 4)
    if position is None or quaternion is None:
        return None
    return {"position": position, "quaternion_xyzw": quaternion}


def _candidates(value):
    """One recorded candidate list -> list of decoded pose objects (best effort)."""
    if value is None:
        return []
    try:
        rows = list(value)
    except TypeError:
        return []
    out = []
    for row in rows:
        pose = _pose(row)
        if pose is not None:
            out.append(pose)
    return out


def _argument(context, index):
    """Recorded positional call argument, if the context carries the call arguments."""
    for key in ("args", "arguments", "positional_arguments"):
        block = context.get(key)
        if isinstance(block, (list, tuple)) and len(block) > index:
            return block[index]
    return None


def prepare_inputs(context):
    observation = context.get("observation") if isinstance(context, dict) else None
    if isinstance(observation, tuple):
        observation = list(observation)
    if not isinstance(observation, list) or len(observation) != 2:
        pregrasp, grasp = [], []
    else:
        pregrasp = _candidates(observation[0])
        grasp = _candidates(observation[1])
    label = _argument(context, 0)
    standoff = _argument(context, 1)
    try:
        standoff = float(standoff)
    except (TypeError, ValueError):
        standoff = None
    return {
        "label": label if isinstance(label, str) else "",
        "recorded_pregrasp_distance_m": standoff,
        "pregrasp_candidates": pregrasp,
        "grasp_candidates": grasp,
    }
