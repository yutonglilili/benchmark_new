"""Extract one recorded Lift2 head-camera calibration/depth context into the declared input.

Only values already present in the decoded public initial_observation context are
used: the recorded intrinsics, camera pose in the world and robot-base frames and
the recorded metric depth image. No capture, pose or depth value is synthesised.
"""
import numpy as np

try:
    from ours_public_api import InputUnavailable
except ImportError:  # same ValueError base if the published module is absent
    class InputUnavailable(ValueError):
        pass

PATCH = 24
DEPTH_MIN_M = 0.05
DEPTH_MAX_M = 6.0


def _observation(context):
    if not isinstance(context, dict):
        raise InputUnavailable("decoded public context must be an object")
    observation = context.get("observation")
    if not isinstance(observation, dict):
        raise InputUnavailable("initial_observation context has no decoded observation mapping")
    return observation


def _head_camera(observation):
    camera = observation.get("head_camera")
    if not isinstance(camera, dict):
        raise InputUnavailable("recorded observation has no head_camera calibration")
    for key in ("images", "intrinsics", "pose_mat_base", "pose_mat_world"):
        if key not in camera:
            raise InputUnavailable("head_camera lacks recorded field: " + key)
    if not isinstance(camera["images"], dict) or "depth" not in camera["images"]:
        raise InputUnavailable("head_camera has no recorded metric depth stream")
    return camera


def _matrix(value, shape, label):
    try:
        array = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        raise InputUnavailable("recorded " + label + " is not numeric")
    if array.shape != shape or not np.isfinite(array).all():
        raise InputUnavailable("recorded " + label + " is not a finite " + str(shape) + " matrix")
    return array


def prepare_inputs(context):
    camera = _head_camera(_observation(context))
    try:
        depth = np.asarray(camera["images"]["depth"], dtype=np.float64)
    except (TypeError, ValueError):
        raise InputUnavailable("recorded depth stream is not numeric")
    if depth.ndim == 3 and depth.shape[-1] == 1:
        depth = depth[..., 0]
    if depth.ndim != 2:
        raise InputUnavailable("recorded depth image is not two dimensional")
    intrinsics = _matrix(camera["intrinsics"], (3, 3), "intrinsics")
    pose_world = _matrix(camera["pose_mat_world"], (4, 4), "camera_pose_world")
    pose_base = _matrix(camera["pose_mat_base"], (4, 4), "camera_pose_base")
    if not np.isfinite(intrinsics[0, 0]) or not np.isfinite(intrinsics[1, 1]) or intrinsics[0, 0] <= 0 or intrinsics[1, 1] <= 0:
        raise InputUnavailable("recorded intrinsics have no positive focal length")
    height, width = depth.shape
    row0, row1 = height // 6, height - height // 6
    col0, col1 = width // 8, width - width // 8
    window = depth[row0:row1, col0:col1]
    valid = np.isfinite(window) & (window > DEPTH_MIN_M) & (window < DEPTH_MAX_M)
    if not valid.any():
        raise InputUnavailable("no usable recorded metric depth in the central window")
    nearest = np.unravel_index(int(np.argmin(np.where(valid, window, np.inf))), window.shape)
    v = int(row0 + nearest[0])
    u = int(col0 + nearest[1])
    if not (np.isfinite(depth[v, u]) and DEPTH_MIN_M < float(depth[v, u]) < DEPTH_MAX_M):
        raise InputUnavailable("recorded depth at the queried pixel is not a usable metric sample")
    v0 = int(min(max(v - PATCH // 2, 0), height - PATCH))
    u0 = int(min(max(u - PATCH // 2, 0), width - PATCH))
    patch = np.array(depth[v0:v0 + PATCH, u0:u0 + PATCH], dtype=np.float64)
    patch[~np.isfinite(patch)] = 0.0
    patch[patch < 0.0] = 0.0
    return {
        "camera": "head_camera",
        "image_size_uv": [int(width), int(height)],
        "focal_and_centre": {
            "fx": float(intrinsics[0, 0]),
            "fy": float(intrinsics[1, 1]),
            "cx": float(intrinsics[0, 2]),
            "cy": float(intrinsics[1, 2]),
        },
        "camera_pose_world": [[float(x) for x in row] for row in pose_world],
        "camera_pose_base": [[float(x) for x in row] for row in pose_base],
        "depth_patch_origin_uv": [int(u0), int(v0)],
        "depth_patch_m": [[float(x) for x in row] for row in patch],
        "query_pixel_uv": [int(u), int(v)],
    }
