"""Preparer: ONE saved initial RGB-D observation -> calibrated perception tool input.

Only the saved public context is used.  The tool this input feeds localizes the
task target (the orange cup) in the simulator world frame; this preparer only
extracts, validates and passes the calibrated RGB-D frame, so the perception
work itself is done by the tool.

Accepted context operation: ``initial_observation`` (see target.json
``context_operations``).  Every other operation is reported as unavailable: a
``get_object_pose`` context carries a detection tuple, not a calibrated image.
"""

import numpy as np

from ours_public_api import InputUnavailable
from public_codec import restore_public

SUPPORTED_OPERATIONS = ("initial_observation",)

# Task-level constants (stage_context scene_entity_names: "orange cup" -> "cup").
TARGET_LABEL = "orange cup"
REFERENCE_ENTITY = "cup"

# The head camera sees the whole table; wrist cameras are a fallback only.
CAMERA_ORDER = ("head_camera", "left_wrist_camera", "right_wrist_camera")

# Key aliases seen for the same calibrated quantities.
RGB_KEYS = ("rgb", "rgb_uint8", "color", "image")
DEPTH_KEYS = ("depth", "depth_m", "range")
INTRINSIC_KEYS = ("intrinsics", "intrinsic_matrix", "K", "camera_matrix")
# Camera-to-WORLD only: never the camera-to-base matrix of the same payload.
POSE_KEYS = ("pose_mat_world", "camera_to_world", "pose_world", "extrinsics_world", "pose_mat")


def _finite_array(value, shape=None, ndim=None):
    try:
        array = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if array.dtype.kind not in "biuf" or array.size == 0:
        return None
    if ndim is not None and array.ndim != ndim:
        return None
    if shape is not None and array.shape != tuple(shape):
        return None
    if not np.isfinite(array).all():
        return None
    return array


def _first(mapping, keys):
    if not isinstance(mapping, dict):
        return None
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _rgb(image):
    if isinstance(image, dict):
        image = _first(image, ("array", "data", "value", "image"))
    if image is None:
        return None
    array = np.asarray(image)
    if array.dtype.kind not in "biuf" or array.ndim != 3:
        return None
    if array.shape[2] not in (3, 4):
        return None
    array = array[:, :, :3]
    if array.dtype == np.uint8:
        return np.ascontiguousarray(array)
    values = array.astype(float)
    if not np.isfinite(values).all():
        return None
    if values.max() <= 1.0 + 1e-6 and values.min() >= -1e-6:
        values = values * 255.0
    return np.ascontiguousarray(np.clip(np.rint(values), 0, 255).astype(np.uint8))


def _depth(image):
    if isinstance(image, dict):
        image = _first(image, ("array", "data", "value", "depth"))
    if image is None:
        return None
    array = np.asarray(image)
    if array.dtype.kind not in "biuf":
        return None
    if array.ndim == 3 and array.shape[2] == 1:
        array = array[:, :, 0]
    if array.ndim != 2:
        return None
    values = np.asarray(array, dtype=np.float32)
    finite = np.isfinite(values) & (values > 0.0)
    if int(finite.sum()) < 16:
        return None
    # The simulator reports metres; a millimetre-scaled frame is not rescaled
    # blindly but rejected as incompatible.
    if float(np.median(values[finite])) > 100.0:
        return None
    values = np.where(finite, values, 0.0).astype(np.float32)
    return np.ascontiguousarray(values)


def _camera(entry):
    """Validated rgb/depth/intrinsics/camera-to-world frame, or None."""
    if not isinstance(entry, dict):
        return None
    images = entry.get("images") if isinstance(entry.get("images"), dict) else entry
    rgb = _rgb(_first(images, RGB_KEYS))
    depth = _depth(_first(images, DEPTH_KEYS))
    if rgb is None or depth is None or rgb.shape[:2] != depth.shape[:2]:
        return None
    intrinsics = _finite_array(_first(entry, INTRINSIC_KEYS), shape=(3, 3))
    if intrinsics is None:
        intrinsics = _finite_array(_first(images, INTRINSIC_KEYS), shape=(3, 3))
    if intrinsics is None:
        return None
    if not (intrinsics[0, 0] > 0.0 and intrinsics[1, 1] > 0.0):
        return None
    pose = None
    for key in POSE_KEYS:
        pose = _finite_array(entry.get(key), shape=(4, 4))
        if pose is not None:
            break
    if pose is None:
        return None
    rotation = pose[:3, :3]
    if not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-3):
        return None
    if not (abs(float(np.linalg.det(rotation)) - 1.0) <= 1e-3):
        return None
    if not np.allclose(pose[3], np.array([0.0, 0.0, 0.0, 1.0]), atol=1e-6):
        return None
    return dict(
        rgb_uint8=rgb,
        depth_m=depth,
        intrinsic_matrix=np.ascontiguousarray(intrinsics, dtype=np.float64),
        camera_to_world=np.ascontiguousarray(pose, dtype=np.float64),
    )


def _camera_candidates(observation):
    """Ordered (name, payload) candidates from a camera mapping."""
    if not isinstance(observation, dict):
        return []
    nested = observation.get("cameras") if isinstance(observation.get("cameras"), dict) else {}
    pool = dict(nested)
    pool.update({k: v for k, v in observation.items() if k != "cameras"})
    names = [name for name in CAMERA_ORDER if name in pool]
    names += [name for name in pool if name not in CAMERA_ORDER]
    candidates = [(name, pool[name]) for name in names if isinstance(pool[name], dict)]
    # A single frame stored without a camera-name level.
    candidates.append(("head_camera", observation))
    return candidates


def _stamp(context):
    stamp = context.get("capture_stamp")
    step = None
    if isinstance(stamp, dict):
        step = stamp.get("episode_step")
    elif isinstance(stamp, (int, np.integer)) and not isinstance(stamp, bool):
        step = stamp
    if isinstance(step, (int, np.integer)) and not isinstance(step, bool):
        return int(step)
    return None


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("saved context is not an object")
    operation = context.get("operation")
    if operation not in SUPPORTED_OPERATIONS:
        raise InputUnavailable(
            "operation %r does not carry a calibrated RGB-D frame" % (operation,))
    observation = restore_public(context.get("observation"))
    if isinstance(observation, (list, tuple)) and len(observation) == 1:
        observation = restore_public(observation[0])
    if not isinstance(observation, dict):
        raise InputUnavailable("initial_observation payload is not a camera mapping")

    candidates = _camera_candidates(observation)
    if not candidates:
        raise InputUnavailable("initial_observation payload is not a camera mapping")
    preferred = context.get("input_camera")
    if isinstance(preferred, str) and preferred:
        candidates = [c for c in candidates if c[0] == preferred] + [c for c in candidates if c[0] != preferred]

    for name, entry in candidates:
        frame = _camera(entry)
        if frame is None:
            continue
        return {
            "operation": str(operation),
            "camera": str(name),
            "rgb_uint8": frame["rgb_uint8"],
            "depth_m": frame["depth_m"],
            "intrinsic_matrix": frame["intrinsic_matrix"],
            "camera_to_world": frame["camera_to_world"],
            "target_label": TARGET_LABEL,
            "reference_entity": REFERENCE_ENTITY,
            "capture_id": str(context.get("capture_id") or ""),
            "episode_step": _stamp(context),
        }
    raise InputUnavailable(
        "no camera in this observation carries rgb+depth+3x3 intrinsics+a rigid camera-to-world pose")
