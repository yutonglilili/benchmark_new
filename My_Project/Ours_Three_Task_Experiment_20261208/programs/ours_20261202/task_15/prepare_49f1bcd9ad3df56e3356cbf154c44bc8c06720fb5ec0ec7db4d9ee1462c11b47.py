"""Preparer: one saved RGB-D observation -> calibrated perception tool input.

Only the saved public context is used.  The tool this input feeds is expected to
localize the task target (the orange cup) in the world frame; this preparer only
extracts, validates and passes the calibrated RGB-D frame, so the perception
work is done by the tool itself.

Accepted context operation: 'initial_observation' (see target.json
context_operations).  Every other operation is reported as unavailable.
"""
import numpy as np

from ours_public_api import InputUnavailable

# Task-level constants: the label the policy asks for and the scene entity id
# verified for this task (stage_context scene_entity_names: "orange cup"->"cup").
TARGET_LABEL = "orange cup"
REFERENCE_ENTITY = "cup"

# Preference order: the head camera sees the whole table, wrists are fallback.
CAMERA_ORDER = ("head_camera", "left_wrist_camera", "right_wrist_camera")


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


def _rgb(image):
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
    # The simulator reports metres; a millimetre-scaled frame would be absurd
    # for a table-top scene and is rejected instead of being rescaled blindly.
    if float(np.median(values[finite])) > 100.0:
        return None
    values = np.where(finite, values, 0.0).astype(np.float32)
    return np.ascontiguousarray(values)


def _camera(camera):
    if not isinstance(camera, dict):
        return None
    images = camera.get("images")
    if not isinstance(images, dict):
        return None
    rgb = _rgb(images.get("rgb"))
    depth = _depth(images.get("depth"))
    if rgb is None or depth is None or rgb.shape[:2] != depth.shape[:2]:
        return None
    intrinsics = _finite_array(camera.get("intrinsics"), shape=(3, 3))
    if intrinsics is None:
        return None
    if not (intrinsics[0, 0] > 0.0 and intrinsics[1, 1] > 0.0):
        return None
    pose = None
    for key in ("pose_mat_world", "pose_mat"):
        pose = _finite_array(camera.get(key), shape=(4, 4))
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
    return dict(rgb_uint8=rgb, depth_m=depth,
                intrinsic_matrix=np.ascontiguousarray(intrinsics, dtype=np.float64),
                camera_to_world=np.ascontiguousarray(pose, dtype=np.float64))


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("saved context is not an object")
    operation = context.get("operation")
    if operation != "initial_observation":
        raise InputUnavailable("operation %r does not carry a calibrated RGB-D frame" % (operation,))
    observation = context.get("observation")
    if not isinstance(observation, dict):
        raise InputUnavailable("initial_observation payload is not a camera mapping")
    names = [name for name in CAMERA_ORDER if name in observation]
    names += [name for name in observation if name not in CAMERA_ORDER]
    for name in names:
        frame = _camera(observation.get(name))
        if frame is None:
            continue
        stamp = context.get("capture_stamp")
        episode_step = None
        if isinstance(stamp, dict):
            step = stamp.get("episode_step")
            if isinstance(step, (int, np.integer)) and not isinstance(step, bool):
                episode_step = int(step)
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
            "episode_step": episode_step,
        }
    raise InputUnavailable("no camera in this observation carries rgb+depth+intrinsics+camera pose")
