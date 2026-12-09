"""Candidate 01 - NumPy homogeneous-matrix pinhole grounding.

Method
------
1. Accept either the decoded public containers (lists, tuples, NumPy arrays)
   or the canonical ``__ours_*`` codec forms, and normalise everything to
   finite float64 values.
2. Sample the recorded metric depth patch at [row, col] =
   [v - v0, u - u0] (patch row is the vertical/image-v index).
3. Build the pixel-centre pinhole direction
   d = ((u - cx) / fx, (v - cy) / fy, 1) and the camera-frame point
   p_camera = depth * d (z along the optical axis, metres).
4. Map the homogeneous vector (p_camera, 1) through each recorded 4x4
   camera-to-world / camera-to-robot-base transform with one matrix-vector
   product per pose (direct composition, no inverse).
5. Rotate the normalised pinhole direction by the world rotation block and
   normalise again to obtain the unit world-frame viewing ray.

No robot/model/network call, no file or environment access, no random state.
"""

import base64
import io
import math

import numpy as np

__all__ = ["run"]


def _decode(value):
    """Restore canonical public containers / codec payloads to plain values."""
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            return np.load(io.BytesIO(base64.b64decode(value["npy"])), allow_pickle=False)
        if kind in ("list", "tuple"):
            return [_decode(item) for item in value.get("items", [])]
        if kind == "dict":
            return {key: _decode(item) for key, item in value.get("items", {}).items()}
        if kind == "float":
            return float(value["value"])
        if value.get("__ours_array__") is True:
            array = np.asarray(value.get("items", []), dtype=np.float64)
            shape = value.get("shape")
            if shape:
                array = array.reshape(tuple(int(n) for n in shape))
            return array
        if "__ours_tuple__" in value:
            return _decode(value["__ours_tuple__"])
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, np.ndarray):
        return value
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def _integer_pair(value, name):
    if isinstance(value, np.ndarray):
        value = value.reshape(-1).tolist()
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(name + " must contain exactly two integers")
    pair = []
    for item in value:
        if isinstance(item, np.generic):
            item = item.item()
        if isinstance(item, bool) or not isinstance(item, (int, float, np.integer, np.floating)):
            raise ValueError(name + " must contain integers")
        number = float(item)
        if not math.isfinite(number) or number != math.floor(number):
            raise ValueError(name + " must contain integers")
        pair.append(int(number))
    return pair[0], pair[1]


def _matrix(value, name):
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if isinstance(value, (list, tuple)) and len(value) == 16 and not isinstance(
        value[0], (list, tuple, np.ndarray)
    ):
        value = [list(value[row * 4:(row + 1) * 4]) for row in range(4)]
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError(name + " must be a 4x4 matrix")
    rows = []
    for row in value:
        if isinstance(row, np.ndarray):
            row = row.tolist()
        if not isinstance(row, (list, tuple)) or len(row) != 4:
            raise ValueError(name + " must be a 4x4 matrix")
        rows.append([float(item) for item in row])
    if not all(math.isfinite(item) for row in rows for item in row):
        raise ValueError(name + " contains a non-finite entry")
    return np.asarray(rows, dtype=np.float64)


def _patch(value):
    if isinstance(value, np.ndarray):
        if value.ndim != 2 or value.shape[0] == 0 or value.shape[1] == 0:
            raise ValueError("depth_patch_m must be a non-empty 2-D array")
        patch = np.asarray(value, dtype=np.float64)
    else:
        if not isinstance(value, (list, tuple)) or not value:
            raise ValueError("depth_patch_m must be a non-empty 2-D array")
        rows = []
        for row in value:
            if isinstance(row, np.ndarray):
                row = row.tolist()
            if not isinstance(row, (list, tuple)) or not row:
                raise ValueError("depth_patch_m must be a non-empty 2-D array")
            rows.append([float(item) for item in row])
        width = len(rows[0])
        if any(len(row) != width for row in rows):
            raise ValueError("depth_patch_m rows must have equal length")
        patch = np.asarray(rows, dtype=np.float64)
    return patch


def run(inputs):
    inputs = _decode(inputs)
    if not isinstance(inputs, dict):
        raise TypeError("inputs must be a mapping")

    if str(inputs["camera"]) != "head_camera":
        raise ValueError("unsupported camera stream: %r" % (inputs["camera"],))

    u, v = _integer_pair(inputs["query_pixel_uv"], "query_pixel_uv")
    u0, v0 = _integer_pair(inputs["depth_patch_origin_uv"], "depth_patch_origin_uv")
    width, height = _integer_pair(inputs["image_size_uv"], "image_size_uv")
    if width < 1 or height < 1:
        raise ValueError("image_size_uv must be positive")
    if not (0 <= u < width and 0 <= v < height):
        raise ValueError("query pixel lies outside the recorded image")

    centre = inputs["focal_and_centre"]
    if not isinstance(centre, dict):
        raise ValueError("focal_and_centre must be a mapping")
    fx = float(centre["fx"])
    fy = float(centre["fy"])
    cx = float(centre["cx"])
    cy = float(centre["cy"])
    if not all(math.isfinite(item) for item in (fx, fy, cx, cy)):
        raise ValueError("focal_and_centre must be finite")
    if fx <= 0.0 or fy <= 0.0:
        raise ValueError("focal lengths must be strictly positive")

    pose_world = _matrix(inputs["camera_pose_world"], "camera_pose_world")
    pose_base = _matrix(inputs["camera_pose_base"], "camera_pose_base")

    patch = _patch(inputs["depth_patch_m"])
    row = v - v0
    col = u - u0
    if row < 0 or col < 0 or row >= patch.shape[0] or col >= patch.shape[1]:
        raise ValueError("query pixel lies outside depth_patch_m")
    depth = float(patch[row, col])
    if not (math.isfinite(depth) and depth > 0.0):
        raise ValueError("query pixel has no finite positive recorded depth")

    direction = np.array([(u - cx) / fx, (v - cy) / fy, 1.0], dtype=np.float64)
    point_camera = depth * direction
    homogeneous = np.array(
        [point_camera[0], point_camera[1], point_camera[2], 1.0], dtype=np.float64
    )

    point_world = (pose_world @ homogeneous)[:3]
    point_base = (pose_base @ homogeneous)[:3]

    unit_camera_ray = direction / np.linalg.norm(direction)
    ray_world = pose_world[:3, :3] @ unit_camera_ray
    ray_world = ray_world / np.linalg.norm(ray_world)

    values = np.concatenate([point_camera, point_base, point_world, ray_world])
    if not np.isfinite(values).all():
        raise ValueError("non-finite geometric output")

    return {
        "pixel_uv": [int(u), int(v)],
        "depth_m": float(depth),
        "point_camera_m": [float(item) for item in point_camera],
        "point_base_m": [float(item) for item in point_base],
        "point_world_m": [float(item) for item in point_world],
        "ray_world": [float(item) for item in ray_world],
    }
