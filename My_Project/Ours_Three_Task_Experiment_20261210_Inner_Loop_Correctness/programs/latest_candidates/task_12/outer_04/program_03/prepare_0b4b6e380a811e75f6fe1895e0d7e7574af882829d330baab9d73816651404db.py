"""Extract the two left-gripper finger displacements from one public joint capture.

The frozen input contract is a pair of finger-joint displacements in radians taken
from entries 16 and 17 of the fixed 20D lift2.get_current_joint_positions()
return. This preparer only decodes public transport values; it does not classify
the pinch, copy private references or invent a reading for an unusable capture.
"""
import base64
import io
import math

import numpy as np

try:
    from ours_public_api import InputUnavailable
except ImportError:  # published helper mounted as the inputs package
    from inputs.ours_public_api import InputUnavailable

LEFT_FINGER_INDICES = (16, 17)
JOINT_COUNT = 20


def _as_vector(value):
    """Decode one public joint-state return into a flat float vector, or None."""
    if isinstance(value, np.ndarray):
        array = np.asarray(value, dtype=float).reshape(-1)
        return array
    if isinstance(value, dict):
        if value.get("__ours_array__"):
            return np.asarray(value.get("items"), dtype=float).reshape(-1)
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            payload = base64.b64decode(value["npy"], validate=True)
            return np.asarray(np.load(io.BytesIO(payload), allow_pickle=False), dtype=float).reshape(-1)
        if kind in ("list", "tuple", "dict") and isinstance(value.get("items"), (list, dict)):
            items = value["items"]
            return _as_vector(list(items.values()) if isinstance(items, dict) else items)
        for key in ("joint_positions", "joints", "value"):
            if key in value:
                nested = _as_vector(value[key])
                if nested is not None:
                    return nested
        return None
    if isinstance(value, (list, tuple)):
        if len(value) and all(isinstance(item, (list, tuple, np.ndarray)) for item in value):
            if len(value) == 1:
                return _as_vector(value[0])
            return None
        try:
            return np.asarray(value, dtype=float).reshape(-1)
        except (TypeError, ValueError):
            return None
    return None


def prepare_inputs(context):
    if isinstance(context, dict):
        payload = context.get("observation")
        if payload is None:
            payload = context.get("joint_positions", context)
    else:
        payload = context
    vector = _as_vector(payload)
    if vector is None:
        raise InputUnavailable("this public capture holds no decodable joint-position vector")
    if vector.size != JOINT_COUNT:
        raise InputUnavailable("joint state is not the fixed 20D Lift2 vector (size %d)" % vector.size)
    if not np.isfinite(vector).all():
        raise InputUnavailable("joint state contains non-finite entries")
    return {"finger_positions": [float(vector[LEFT_FINGER_INDICES[0]]),
                                 float(vector[LEFT_FINGER_INDICES[1]])]}
