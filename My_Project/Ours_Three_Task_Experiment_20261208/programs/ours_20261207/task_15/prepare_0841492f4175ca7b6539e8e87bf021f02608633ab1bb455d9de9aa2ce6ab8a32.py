"""Extract one recorded get_object_pose detection into the frozen p01 inputs.

Only extraction and representation conversion happen here: the recorded world-frame
point cloud is emitted as a list of [x, y, z] metre rows, the recorded OBB centre and
side-length extents are emitted as 3-element lists, and the exact recorded prompt text
is passed through unchanged. No admissibility rule, descriptor statistic or reference
value is computed here.
"""


def _as_float_list(value):
    """Flatten one recorded numeric vector into plain Python floats, else None."""
    if value is None:
        return None
    try:
        rows = list(value)
    except TypeError:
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


def _cloud(value):
    """Recorded (N, 3) world cloud -> list of finite [x, y, z] rows, else None."""
    if value is None:
        return None
    try:
        rows = list(value)
    except TypeError:
        return None
    cloud = []
    for row in rows:
        point = _as_float_list(row)
        if point is None or len(point) != 3:
            return None
        cloud.append(point)
    return cloud or None


def _label(context):
    candidate = context.get("target_entity")
    if isinstance(candidate, str) and candidate.strip():
        return candidate.strip()
    for key in ("object_name", "label", "prompt", "text_prompt"):
        candidate = context.get(key)
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    for key in ("kwargs", "keyword_arguments"):
        block = context.get(key)
        if isinstance(block, dict):
            for name in ("object_name", "label", "prompt", "text_prompt"):
                candidate = block.get(name)
                if isinstance(candidate, str) and candidate.strip():
                    return candidate.strip()
    block = context.get("args")
    if isinstance(block, (list, tuple)) and block and isinstance(block[0], str) and block[0].strip():
        return block[0].strip()
    return "unknown"


def _observation(context):
    observation = context.get("observation")
    if isinstance(observation, dict):
        return [observation.get("position"), observation.get("quaternion_wxyz"),
                observation.get("extent"), observation.get("points"), observation.get("obb")]
    if isinstance(observation, (list, tuple)):
        return list(observation)
    return []


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise ValueError("recorded get_object_pose context must be an object")
    operation = context.get("operation")
    if operation not in (None, "get_object_pose"):
        raise ValueError("p01 consumes recorded get_object_pose contexts, got: " + str(operation))
    label = _label(context)
    fields = _observation(context)
    points = _cloud(fields[3]) if len(fields) > 3 else None
    if points is None:
        return {"label": label, "points": None, "obb_center_world": None, "obb_extent_m": None}
    center = _as_float_list(fields[0]) if len(fields) > 0 else None
    extent = _as_float_list(fields[2]) if len(fields) > 2 else None
    if center is not None and len(center) != 3:
        center = None
    if extent is not None and len(extent) != 3:
        extent = None
    if center is None or extent is None:
        return {"label": label, "points": None, "obb_center_world": None, "obb_extent_m": None}
    return {"label": label, "points": points, "obb_center_world": center, "obb_extent_m": extent}
