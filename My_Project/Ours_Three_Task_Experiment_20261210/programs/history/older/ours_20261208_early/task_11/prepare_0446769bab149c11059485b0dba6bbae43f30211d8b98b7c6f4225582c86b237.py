"""Extract one recorded Lift2 head-camera calibration/depth context into the input.

Only values already present in the public initial_observation context are used:
intrinsics, the camera pose in the world and in the robot-base frame, and the
metric depth image. No capture, pose or depth value is synthesised, and the
returned dictionary is the declared input_schema itself (no wrapper).
"""
import math

import numpy as np

PATCH = 24
DEPTH_MIN_M = 0.05
DEPTH_MAX_M = 6.0


def _observation(context):
    if not isinstance(context, dict):
        raise ValueError("decoded public context must be an object")
    observation = context.get("observation")
    if not isinstance(observation, dict):
        raise ValueError("initial_observation context has no decoded observation mapping")
    return observation


def _head_camera(observation):
    camera = observation.get("head_camera")
    if not isinstance(camera, dict):
        raise ValueError("recorded observation has no head_camera calibration")
    for key in ("images", "intrinsics", "pose_mat_base", "pose_mat_world"):
        if key not in camera:
            raise ValueError("head_camera lacks recorded field: " + key)
    images = camera["images"]
    if not isinstance(images, dict) or "depth" not in images:
        raise ValueError("head_camera has no recorded depth image")
    return camera


def _matrix(value, label):
    array = np.asarray(value, dtype=np.float64).reshape(4, 4)
    if not np.isfinite(array).all():
        raise ValueError("recorded " + label + " is not finite")
    return [[float(entry) for entry in row] for row in array]


def prepare_inputs(context):
    camera = _head_camera(_observation(context))
    depth = np.asarray(camera["images"]["depth"], dtype=np.float64)
    if depth.ndim == 3:
        depth = depth[..., 0]
    if depth.ndim != 2:
        raise ValueError("recorded depth image is not two dimensional")
    intrinsics = np.asarray(camera["intrinsics"], dtype=np.float64).reshape(3, 3)
    if not np.isfinite(intrinsics).all():
        raise ValueError("recorded intrinsics are not finite")
    if float(intrinsics[0, 0]) == 0.0 or float(intrinsics[1, 1]) == 0.0:
        raise ValueError("recorded focal lengths are zero")
    height, width = depth.shape
    if height < PATCH or width < PATCH:
        raise ValueError("recorded depth image is smaller than the depth patch")
    row0, row1 = height // 6, height - height // 6
    col0, col1 = width // 8, width - width // 8
    window = depth[row0:row1, col0:col1]
    valid = np.isfinite(window) & (window > DEPTH_MIN_M) & (window < DEPTH_MAX_M)
    if not valid.any():
        raise ValueError("no usable recorded metric depth in the central window")
    nearest = np.unravel_index(int(np.argmin(np.where(valid, window, np.inf))), window.shape)
    v = int(row0 + nearest[0])
    u = int(col0 + nearest[1])
    v0 = int(min(max(v - PATCH // 2, 0), height - PATCH))
    u0 = int(min(max(u - PATCH // 2, 0), width - PATCH))
    patch = np.array(depth[v0:v0 + PATCH, u0:u0 + PATCH], dtype=np.float64)
    patch[~np.isfinite(patch)] = 0.0
    patch[patch < 0.0] = 0.0
    # The patch value actually consumed by the queried pixel must be usable.
    sample = float(patch[v - v0, u - u0])
    if not (math.isfinite(sample) and sample > 0.0):
        raise ValueError("recorded depth at the queried pixel is not usable")
    return {
        "camera": "head_camera",
        "image_size_uv": [int(width), int(height)],
        "focal_and_centre": {
            "fx": float(intrinsics[0, 0]),
            "fy": float(intrinsics[1, 1]),
            "cx": float(intrinsics[0, 2]),
            "cy": float(intrinsics[1, 2]),
        },
        "camera_pose_world": _matrix(camera["pose_mat_world"], "camera_pose_world"),
        "camera_pose_base": _matrix(camera["pose_mat_base"], "camera_pose_base"),
        "depth_patch_origin_uv": [int(u0), int(v0)],
        "depth_patch_m": [[float(entry) for entry in row] for row in patch],
        "query_pixel_uv": [int(u), int(v)],
    }
