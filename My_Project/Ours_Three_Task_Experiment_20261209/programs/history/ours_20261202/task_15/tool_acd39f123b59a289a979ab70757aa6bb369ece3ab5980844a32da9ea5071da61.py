"""Schema-tolerant docking-pose adapter: normalize the capture, then plan.

The planner core is the same gate-matched +Y standoff rule used by the
consuming program:

    goal = (anchor_x, anchor_y + 0.44)
    yaw  = wrapped atan2(anchor_y - goal_y, anchor_x - goal_x) = -pi/2

What this tool adds is input normalization.  One saved get_object_pose capture
may arrive as the prepared schema_01 mapping, as a mapping with alias keys, as
a nested observation record, as a JSON/CSV-like string, as numpy arrays, or as
a dict with x/y/z sub-keys.  ``normalize_observation`` turns all of those into
one canonical record, and ``plan_docking_pose`` consumes that record.

Known limitations
-----------------
* Normalization is structural, not semantic: it never decides that a different
  entity or a different frame was captured.  A coordinate labelled as an anchor
  is trusted as the observed world anchor.
* OBB extents remain axis-unknown and are reported, never added to the standoff;
  the consumer recomputes its desired pose from the same anchor.
* No vertical or collision planning; a missing anchor yields a finite
  last-resort pose with anchor_available=false.
"""
import json
import math

STANDOFF_M = 0.44
MAX_HALF_EXTENT_M = 3.0
CENTER_KEYS = (
    "object_center_world", "object_centre_world", "object_center",
    "object_centre", "center_world", "centre_world", "anchor_world",
    "anchor_center_world", "position_world", "obb_center", "center", "centre",
    "position", "anchor",
)
EXTENT_KEYS = ("object_extent_m", "object_extent", "extent_m", "extent", "obb_extent")
NAME_KEYS = ("object_name", "target_entity", "entity", "label", "name")
FRAME_KEYS = ("observation_frame", "frame", "input_frame", "camera_frame")
CAMERA_KEYS = ("observation_camera", "camera", "input_camera", "camera_name")
NESTED_KEYS = ("observation", "observed_geometry", "observed", "capture", "measurement")
NESTED_CENTER_KEYS = ("position", "center", "centre", "position_world", "obb_center")


def _get(container, key, default=None):
    if isinstance(container, dict):
        return container.get(key, default)
    getter = getattr(container, "get", None)
    if callable(getter):
        try:
            return getter(key, default)
        except TypeError:
            try:
                return getter(key)
            except Exception:
                return default
        except Exception:
            return default
    return getattr(container, key, default)


def _scalar(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, (str, bytes)):
        text = value.decode("utf-8", "ignore") if isinstance(value, bytes) else value
        try:
            number = float(text.strip())
        except (TypeError, ValueError):
            return None
    else:
        item = getattr(value, "item", None)
        if callable(item):
            try:
                return _scalar(item())
            except (TypeError, ValueError):
                return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
    return number if math.isfinite(number) else None


def _vector(value, length=3):
    """Finite float vector of ``length`` entries from many encodings, else None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (str, bytes)):
        text = value.decode("utf-8", "ignore") if isinstance(value, bytes) else value
        text = text.strip()
        if not text:
            return None
        try:
            value = json.loads(text)
        except ValueError:
            inner = text.strip("()[]{}")
            parts = [part for part in inner.replace(";", ",").split(",") if part.strip()]
            if len(parts) != length:
                return None
            value = parts
    if isinstance(value, dict):
        names = ("x", "y", "z") if length == 3 else tuple(str(i) for i in range(length))
        if all(name in value for name in names):
            numbers = [_scalar(value[name]) for name in names]
            if all(number is not None for number in numbers):
                return numbers
        try:
            value = [value[index] for index in range(length)]
        except (KeyError, TypeError):
            return None
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        try:
            value = tolist()
        except (TypeError, ValueError):
            return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) == 1 and not isinstance(items[0], (int, float, str, bytes)):
        try:
            items = list(items[0])
        except TypeError:
            return None
    if len(items) != length:
        return None
    numbers = [_scalar(item) for item in items]
    if any(number is None for number in numbers):
        return None
    return numbers


def _first_vector(container, keys, length=3):
    for key in keys:
        vector = _vector(_get(container, key), length)
        if vector is not None:
            return key, vector
    return None, None


def _rows(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        try:
            value = tolist()
        except (TypeError, ValueError):
            return None
    try:
        return [row for row in value]
    except TypeError:
        return None


def _centroid(points):
    rows = _rows(points)
    if not rows:
        return None
    total = [0.0, 0.0, 0.0]
    count = 0
    for row in rows:
        vector = _vector(row, 3)
        if vector is None:
            continue
        total = [a + b for a, b in zip(total, vector)]
        count += 1
    if not count:
        return None
    return [value / count for value in total]


def _nested(container):
    """(source, centre) from a nested observation-shaped record, else (None, None)."""
    value = None
    for key in NESTED_KEYS:
        candidate = _get(container, key)
        if candidate is not None:
            value = candidate
            source = key
            break
    if value is None:
        return None, None
    if isinstance(value, dict):
        key, vector = _first_vector(value, NESTED_CENTER_KEYS)
        if vector is not None:
            return source + "." + key, vector
        for points_key in ("points", "points_world", "surface_points"):
            if value.get(points_key) is not None:
                vector = _centroid(value.get(points_key))
                if vector is not None:
                    return source + ".centroid", vector
        return None, None
    items = _rows(value)
    if not items:
        return None, None
    vector = _vector(items[0], 3)
    if vector is not None:
        return source + ".position", vector
    if len(items) >= 5 and isinstance(items[4], dict):
        key, vector = _first_vector(items[4], NESTED_CENTER_KEYS)
        if vector is not None:
            return source + "." + key, vector
    return None, None


def _as_mapping(inputs):
    """Mapping view of the raw tool input, parsing a JSON string if needed."""
    if isinstance(inputs, dict):
        return inputs
    if isinstance(inputs, (str, bytes)):
        text = inputs.decode("utf-8", "ignore") if isinstance(inputs, bytes) else inputs
        try:
            value = json.loads(text)
        except ValueError:
            return {}
        return value if isinstance(value, dict) else {}
    if hasattr(inputs, "keys"):
        try:
            return {key: inputs[key] for key in inputs.keys()}
        except Exception:
            return {}
    return {}


def normalize_observation(inputs):
    """Canonical ``{center_world, extent_m, name, frame, camera, source}`` record."""
    data = _as_mapping(inputs)
    record = {"center_world": None, "extent_m": None, "name": None,
              "frame": None, "camera": None, "source": None,
              "normalized_keys": []}

    key, vector = _first_vector(data, CENTER_KEYS)
    if vector is not None:
        record["center_world"] = vector
        record["source"] = key
        record["normalized_keys"].append("center:" + key)
    else:
        source, vector = _nested(data)
        if vector is not None:
            record["center_world"] = vector
            record["source"] = source
            record["normalized_keys"].append("center:" + source)
        else:
            for points_key in ("points", "points_world", "surface_points", "segmented_points"):
                points = _get(data, points_key)
                if points is None:
                    continue
                vector = _centroid(points)
                if vector is not None:
                    record["center_world"] = vector
                    record["source"] = "centroid:" + points_key
                    record["normalized_keys"].append("center:centroid:" + points_key)
                    break

    key, extent = _first_vector(data, EXTENT_KEYS)
    if extent is not None:
        record["extent_m"] = extent
        record["normalized_keys"].append("extent:" + key)

    for key in NAME_KEYS:
        value = _get(data, key)
        if isinstance(value, str) and value.strip():
            record["name"] = value.strip()
            record["normalized_keys"].append("name:" + key)
            break
    for key in FRAME_KEYS:
        value = _get(data, key)
        number = _scalar(value)
        if number is not None and float(number).is_integer():
            record["frame"] = int(number)
            record["normalized_keys"].append("frame:" + key)
            break
    for key in CAMERA_KEYS:
        value = _get(data, key)
        if isinstance(value, str) and value.strip():
            record["camera"] = value.strip()
            record["normalized_keys"].append("camera:" + key)
            break
    return record


def _wrap(angle):
    if not math.isfinite(angle):
        return -math.pi / 2.0
    return math.atan2(math.sin(angle), math.cos(angle))


def plan_from_record(record):
    """Gate-matched pose from a normalized observation record."""
    anchor = record.get("center_world") if isinstance(record, dict) else None
    if anchor is None:
        output = {
            "goal_pose_world_xyyaw": [0.0, STANDOFF_M, -math.pi / 2.0],
            "standoff_m": STANDOFF_M,
            "anchor_available": False,
            "status": "normalized observation carries no finite world anchor",
            "approach_side": "+Y",
        }
        if isinstance(record, dict) and record.get("name"):
            output["object_name"] = record["name"]
        return output

    anchor_x, anchor_y = anchor[0], anchor[1]
    goal_x = anchor_x
    goal_y = anchor_y + STANDOFF_M
    yaw = _wrap(math.atan2(anchor_y - goal_y, anchor_x - goal_x))

    output = {
        "goal_pose_world_xyyaw": [goal_x, goal_y, yaw],
        "standoff_m": math.hypot(anchor_x - goal_x, anchor_y - goal_y),
        "anchor_available": True,
        "anchor_source": record.get("source"),
        "anchor_world_xy": [anchor_x, anchor_y],
        "approach_side": "+Y",
        "expected_yaw_rad": yaw,
        "extent_compensation_applied_m": 0.0,
        "normalized_keys": list(record.get("normalized_keys") or []),
    }
    extent = record.get("extent_m")
    if extent is not None:
        halves = [min(abs(value) / 2.0, MAX_HALF_EXTENT_M) for value in extent]
        output["observed_half_extent_m"] = halves
        output["docking_regime"] = ("object-scale" if max(halves[0], halves[1]) <= 0.60
                                    else "fixture-scale")
    if record.get("name"):
        output["object_name"] = record["name"]
    if record.get("frame") is not None:
        output["observation_frame"] = record["frame"]
    if record.get("camera"):
        output["observation_camera"] = record["camera"]
    return output


def plan_docking_pose(inputs):
    """Normalize one capture and plan its gate-matched +Y docking pose."""
    return plan_from_record(normalize_observation(inputs))


def run(inputs):
    """Plan one docking pose from one saved public entity observation."""
    return plan_docking_pose(inputs)
