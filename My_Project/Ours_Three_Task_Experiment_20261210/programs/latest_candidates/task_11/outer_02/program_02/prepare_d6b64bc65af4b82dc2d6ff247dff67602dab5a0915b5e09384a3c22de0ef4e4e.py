"""Extract the declared probe-ladder inputs from one recorded public observation.

Input: a decoded public ``get_object_pose`` context of one sampled execution.
Output: the ``target.json`` ``input_schema`` dictionary directly (no wrapper).

Only recorded public fields are used.  Nothing is fabricated: an observation
whose public OBB fields or segmented world point cloud are absent, empty,
mis-shaped or nonfinite is reported through ``InputUnavailable`` so that the
Host classifies the evidence as unusable instead of inventing geometry.
"""
import base64
import io

import numpy as np

try:  # published signal type, when the runtime package is importable
    from ours_public_api import InputUnavailable
except Exception:  # pragma: no cover - fallback keeps the same public semantics
    class InputUnavailable(ValueError):
        """Required public observation fields are missing or unusable."""


_REQUIRED = ("surface_points_world", "observed_obb_center_world",
             "observed_obb_quaternion_wxyz", "observed_obb_extent_m",
             "observed_target_entity")


def _restore(value):
    """Decode one public-codec value into a detached float array, or None."""
    if value is None:
        return None
    if isinstance(value, np.ndarray):
        raw = value
    elif isinstance(value, dict):
        if value.get("__ours_array__") is True and "items" in value:
            raw = value["items"]
        elif isinstance(value.get("npy"), str):
            try:
                raw = np.load(io.BytesIO(base64.b64decode(value["npy"], validate=True)),
                              allow_pickle=False)
            except Exception:
                return None
        elif isinstance(value.get("items"), (list, dict)):
            try:
                from public_codec import restore_public
                raw = restore_public(value)
            except Exception:
                raw = value["items"]
        else:
            return None
    else:
        raw = value
    try:
        array = np.array(raw, dtype=float, copy=True)
    except (TypeError, ValueError):
        return None
    if array.dtype.kind not in "fiu" or not np.isfinite(array).all():
        return None
    return array


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("anchor context is not a decoded public context object")
    observation = context.get("observation")
    if not isinstance(observation, (list, tuple)) or len(observation) < 4:
        raise InputUnavailable("get_object_pose observation does not expose position/quaternion/"
                              "extent/points fields")
    center = _restore(observation[0])
    quaternion = _restore(observation[1])
    extent = _restore(observation[2])
    points = _restore(observation[3])
    if center is None or quaternion is None or extent is None or points is None:
        raise InputUnavailable("recorded get_object_pose returned no usable segmented geometry")
    if center.shape != (3,) or extent.shape != (3,) or quaternion.shape != (4,):
        raise InputUnavailable("recorded OBB fields have unexpected shapes")
    if points.ndim != 2 or points.shape[1] != 3 or points.shape[0] < 3:
        raise InputUnavailable("segmented world point cloud has fewer than three 3-D points")
    if not np.isfinite(center).all() or not np.isfinite(quaternion).all():
        raise InputUnavailable("recorded OBB centre/quaternion is nonfinite")
    if not np.any(quaternion):
        raise InputUnavailable("recorded OBB quaternion is degenerate")

    entity = context.get("target_entity")
    if not isinstance(entity, str) or not entity:
        entity = "unknown"

    return {"surface_points_world": np.ascontiguousarray(points, dtype=np.float64),
            "observed_obb_center_world": np.ascontiguousarray(center, dtype=np.float64),
            "observed_obb_quaternion_wxyz": np.ascontiguousarray(quaternion, dtype=np.float64),
            "observed_obb_extent_m": np.ascontiguousarray(extent, dtype=np.float64),
            "observed_target_entity": entity}
