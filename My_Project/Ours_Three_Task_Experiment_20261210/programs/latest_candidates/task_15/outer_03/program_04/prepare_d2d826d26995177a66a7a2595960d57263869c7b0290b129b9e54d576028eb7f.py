"""Extract the public decision-point inputs of lift2.decide_object_grasp.

One decoded anchor public context is the recorded get_object_pose observation of
the task target. Its five-tuple (position, quaternion_wxyz, extent, points, obb)
is the only evidence used: the segmented world point cloud, the visible OBB centre,
the WXYZ OBB orientation and the observed target label. The requested pregrasp
standoff is the value the consuming policy asks for at this call site (0.08 m,
inside the declared [0.03, 0.18] m bound). Missing, empty, mis-shaped or non-finite
segmentation is reported through InputUnavailable; nothing is replaced with a
fabricated default and no candidate algorithm is implemented here.
"""
import base64
import io

import numpy as np

try:  # published module, inputs/ is on PYTHONPATH
    from ours_public_api import InputUnavailable
except ImportError:  # pragma: no cover - package-relative resolution
    from inputs.ours_public_api import InputUnavailable

TARGET_LABELS = frozenset(("orange cup", "cup"))
PREGRASP_STANDOFF_M = 0.08
MIN_POINTS = 8


def _decode(value):
    """Tolerant public-value decode: replay codec, canonical projection or plain."""
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            return np.load(io.BytesIO(base64.b64decode(value["npy"], validate=True)), allow_pickle=False)
        if kind in ("list", "tuple"):
            return [_decode(item) for item in value["items"]]
        if kind == "dict":
            return {key: _decode(item) for key, item in value["items"].items()}
        if kind in ("pointcloud", "oriented_box"):
            return {key: _decode(item) for key, item in value.items() if key != "__ours_type__"}
        if kind == "float":
            return float(value["value"])
        if value.get("__ours_array__"):
            rows = [_decode(item) for item in value["items"]]
            return np.asarray(rows, dtype=float).reshape(tuple(int(d) for d in value["shape"]))
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def _array(value):
    value = _decode(value)
    if isinstance(value, np.ndarray):
        array = np.array(value, dtype=float, copy=True)
    else:
        try:
            array = np.asarray(value, dtype=float)
        except (TypeError, ValueError):
            return None
    return array if array.dtype.kind == "f" else None


def _field(context, name, default=None):
    if isinstance(context, dict):
        return context.get(name, default)
    return getattr(context, name, default)


def prepare_inputs(context):
    label = _field(context, "target_entity")
    if not isinstance(label, str) or not label.strip():
        raise InputUnavailable("anchor context records no target_entity; the decision target is unknown")
    if label.strip().lower() not in TARGET_LABELS:
        raise InputUnavailable("anchor context observes %r, not the task target" % (label,))
    observation = _field(context, "observation")
    if observation is None and isinstance(context, (dict, list, tuple)):
        observation = context.get("observation") if isinstance(context, dict) else context
    observation = _decode(observation)
    if not isinstance(observation, (list, tuple)) or len(observation) < 4:
        raise InputUnavailable("anchor context carries no get_object_pose observation tuple")
    points = _array(observation[3])
    position = _array(observation[0])
    quaternion = _array(observation[1])
    if points is None or points.ndim != 2 or points.shape[1] != 3:
        raise InputUnavailable("recorded segmentation returned no usable (N, 3) world point cloud")
    if points.shape[0] < MIN_POINTS:
        raise InputUnavailable("recorded segmentation has %d points, fewer than the usable minimum" % points.shape[0])
    if position is None or position.shape != (3,):
        raise InputUnavailable("recorded OBB centre is not a finite (3,) world position")
    if quaternion is None or quaternion.shape != (4,):
        raise InputUnavailable("recorded OBB orientation is not a finite (4,) WXYZ quaternion")
    if not (np.isfinite(points).all() and np.isfinite(position).all() and np.isfinite(quaternion).all()):
        raise InputUnavailable("recorded observation contains non-finite geometry")
    if float(np.linalg.norm(quaternion)) <= 0.0:
        raise InputUnavailable("recorded OBB orientation is a zero quaternion")
    return {
        "object_points": np.ascontiguousarray(points, dtype=np.float64),
        "object_center_world": np.ascontiguousarray(position, dtype=np.float64),
        "object_orientation_wxyz": np.ascontiguousarray(quaternion, dtype=np.float64),
        "target_label": label.strip(),
        "pregrasp_standoff_m": float(PREGRASP_STANDOFF_M),
    }
