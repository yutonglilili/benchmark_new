"""Extract one recorded Lift2 head-camera calibration/depth context into the declared input.

Only values already present in the public initial_observation context are used:
intrinsics, camera pose in the world and in the robot-base frame, and the metric
depth image. No capture, pose or depth value is synthesised.
"""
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
    return camera


def prepare_inputs(context):
    camera = _head_camera(_observation(context))
    depth = np.asarray(camera["images"]["depth"], dtype=np.float64)
    if depth.ndim == 3:
        depth = depth[..., 0]
    if depth.ndim != 2:
        raise ValueError("recorded depth image is not two dimensional")
    intrinsics = np.asarray(camera["intrinsics"], dtype=np.float64).reshape(3, 3)
    height, width = depth.shape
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
    return {
        "camera": "head_camera",
        "image_size_uv": [int(width), int(height)],
        "focal_and_centre": {
            "fx": float(intrinsics[0, 0]),
            "fy": float(intrinsics[1, 1]),
            "cx": float(intrinsics[0, 2]),
            "cy": float(intrinsics[1, 2]),
        },
        "camera_pose_world": np.asarray(camera["pose_mat_world"], dtype=np.float64).reshape(4, 4),
        "camera_pose_base": np.asarray(camera["pose_mat_base"], dtype=np.float64).reshape(4, 4),
        "depth_patch_origin_uv": [u0, v0],
        "depth_patch_m": patch,
        "query_pixel_uv": [u, v],
    }
