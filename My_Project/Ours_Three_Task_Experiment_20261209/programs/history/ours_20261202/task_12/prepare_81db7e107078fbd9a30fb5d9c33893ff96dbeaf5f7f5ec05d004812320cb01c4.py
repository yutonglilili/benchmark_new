"""Prepare one door-cloud input from a single saved public observation.

The tool goal needs the world points of the segmented door of the brown
bedside table.  Only a ``get_object_pose`` capture carries that geometry, so a
context is accepted when

  * the operation is ``get_object_pose`` and the observation still has its
    world point array (element 3 of the documented five-tuple), and
  * the saved text prompt / target entity names the door (not the handle, the
    tabletop, the table body, a drawer or the support), and
  * the cleaned cloud has enough points and a size compatible with one door
    panel of a bedside table (loose sanity gates only), and
  * the capture carries the public camera id and frame of the saved view, so
    the same-frame visible geometry of that door can be checked.

Anything else raises ``InputUnavailable`` so the preparer never invents a door
cloud out of an unrelated capture.
"""

import numpy as np

from ours_public_api import InputUnavailable

MIN_POINTS = 20
MAX_POINTS = 40000       # keeps the saved input small without changing the fit
MAX_SPAN_M = 1.20        # one bedside-table door panel is ~0.38 m wide
MAX_Z_SPAN_M = 0.90      # ... and ~0.33 m tall

DOOR_WORDS = ("door", "panel")
# A prompt naming one of these parts is not the door panel itself.
NOT_DOOR_WORDS = ("handle", "knob", "drawer", "tabletop", "table top", "table",
                  "desk", "shelf", "leg", "wheel", "support", "surface",
                  "floor", "box", "body", "nightstand", "top")
# Benign scene wording that may sit next to the door word in a door prompt.
BENIGN_PHRASES = ("bedside table", "side table", "brown", "white", "wooden",
                  "cabinet", "ikea", "musken")


def _label(context):
    """The saved text prompt / entity name of this capture, lower-cased."""
    parts = []
    entity = context.get("target_entity")
    if isinstance(entity, str):
        parts.append(entity)
    args = context.get("args")
    if isinstance(args, (list, tuple)):
        for value in args:
            if isinstance(value, str):
                parts.append(value)
    kwargs = context.get("kwargs")
    if isinstance(kwargs, dict):
        for value in kwargs.values():
            if isinstance(value, str):
                parts.append(value)
    return " ".join(parts).strip().lower()


def _names_the_door(label):
    if not label:
        return False
    if not any(word in label for word in DOOR_WORDS):
        return False
    remainder = label
    for phrase in BENIGN_PHRASES:
        remainder = remainder.replace(phrase, " ")
    return not any(word in remainder for word in NOT_DOOR_WORDS)


def _cloud(observation):
    """World points of a get_object_pose observation, or None."""
    points = None
    if isinstance(observation, (list, tuple)):
        if len(observation) >= 4:
            points = observation[3]
    elif isinstance(observation, dict):
        for key in ("points", "points_world"):
            if key in observation:
                points = observation[key]
                break
    if points is None:
        return None
    try:
        array = np.asarray(points, dtype=float)
    except (TypeError, ValueError):
        return None
    if array.ndim != 2 or array.shape[1] != 3:
        return None
    array = array[np.all(np.isfinite(array), axis=1)]
    if len(array) < MIN_POINTS:
        return None
    if len(array) > MAX_POINTS:
        # deterministic thinning keeps the input small without changing the fit
        step = int(np.ceil(len(array) / float(MAX_POINTS)))
        array = array[::step]
    return array


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("context is not an object")
    operation = context.get("operation")
    if operation != "get_object_pose":
        raise InputUnavailable("operation %r does not carry segmented geometry" % (operation,))

    label = _label(context)
    if not label:
        raise InputUnavailable("no saved prompt or target entity to identify the door")
    if not _names_the_door(label):
        raise InputUnavailable("prompt %r does not name the door panel" % label)

    camera = context.get("input_camera")
    frame = context.get("input_frame")
    if not isinstance(camera, str) or not camera:
        raise InputUnavailable("capture carries no public camera id")
    if isinstance(frame, bool) or not isinstance(frame, int):
        raise InputUnavailable("capture carries no integer public frame id")

    points = _cloud(context.get("observation"))
    if points is None:
        raise InputUnavailable("observation has no usable world point cloud for the door")

    span = points.max(axis=0) - points.min(axis=0)
    if float(np.max(span)) > MAX_SPAN_M or float(span[2]) > MAX_Z_SPAN_M:
        raise InputUnavailable("cloud spans %.2f x %.2f x %.2f m, not one door panel"
                               % (span[0], span[1], span[2]))

    return {"points_world": [[float(v) for v in row] for row in points],
            "point_count": int(len(points))}
