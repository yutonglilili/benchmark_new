"""Candidate 01 - scalar pinhole grounding with a transposed-rotation inverse.

Method
------
1. Decode the recorded payload to plain Python floats.
2. Sample the metric depth patch at [row, col] = [v - v0, u - u0].
3. Rebuild the camera-frame point as depth * ((u - cx) / fx, (v - cy) / fy, 1).
4. Map it into the Lift2 world frame with the recorded 4x4 camera_pose_world.
5. Express the base-frame point the way the frozen evaluation reference does:
   the recorded 4x4 camera_pose_base is inverted as a rigid transform
   (transpose of its rotation block) and applied to the world point.
6. Rotate camera +Z by the world rotation block and normalise it for ray_world.

All geometry after decoding uses scalar Python float arithmetic; NumPy is used
only to unpack the base64 NPY array payloads.  No robot call, model call,
network or file access.
"""

import base64
import io
import math

import numpy as np

__all__ = ["run"]


def _npy(value):
    return np.load(io.BytesIO(base64.b64decode(value["npy"])), allow_pickle=False)


def _ours_array(value):
    items = value.get("items", [])
    array = np.asarray(items, dtype=np.float64)
    shape = value.get("shape")
    if shape:
        array = array.reshape(tuple(int(n) for n in shape))
    return array


def decode(value):
    """Restore either the canonical public form or plain Python containers."""
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            return _npy(value)
        if kind in ("list", "tuple"):
            return [decode(item) for item in value.get("items", [])]
        if kind == "dict":
            return {key: decode(item) for key, item in value.get("items", {}).items()}
        if kind == "float":
            return float(value["value"])
        if value.get("__ours_array__") is True:
            return _ours_array(value)
        if "__ours_tuple__" in value:
            return decode(value["__ours_tuple__"])
        return {key: decode(item) for key, item in value.items()}
    if isinstance(value, np.ndarray):
        return value
    if isinstance(value, (list, tuple)):
        return [decode(item) for item in value]
    return value


def _floats(value, name):
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(name + " must be a non-empty numeric sequence")
    return [float(item) for item in value]


def _matrix(value, name):
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if isinstance(value, (list, tuple)) and len(value) == 16 and not isinstance(value[0], (list, tuple)):
        value = [list(value[row * 4:(row + 1) * 4]) for row in range(4)]
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError(name + " must be a 4x4 matrix")
    rows = [_floats(row, name) for row in value]
    if any(len(row) != 4 for row in rows):
        raise ValueError(name + " must be a 4x4 matrix")
    if not all(math.isfinite(entry) for row in rows for entry in row):
        raise ValueError(name + " contains a non-finite entry")
    return rows


def _pixel(value, name):
    if isinstance(value, np.ndarray):
        value = value.reshape(-1).tolist()
    sequence = _floats(value, name)
    if len(sequence) != 2:
        raise ValueError(name + " must contain exactly two integers")
    return int(round(sequence[0])), int(round(sequence[1]))


def _patch_rows(value):
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError("depth_patch_m must be a non-empty array")
    if isinstance(value[0], (list, tuple)):
        return [[float(entry) for entry in row] for row in value]
    return [[float(entry) for entry in value]]


def run(inputs):
    inputs = decode(inputs)
    if not isinstance(inputs, dict):
        raise TypeError("inputs must be a mapping")

    if str(inputs["camera"]) != "head_camera":
        raise ValueError("unsupported camera stream: %r" % (inputs["camera"],))

    u, v = _pixel(inputs["query_pixel_uv"], "query_pixel_uv")
    u0, v0 = _pixel(inputs["depth_patch_origin_uv"], "depth_patch_origin_uv")
    width, height = _pixel(inputs["image_size_uv"], "image_size_uv")
    if not (0 <= u < width and 0 <= v < height):
        raise ValueError("query pixel lies outside image_size_uv")

    intrinsics = inputs["focal_and_centre"]
    fx = float(intrinsics["fx"])
    fy = float(intrinsics["fy"])
    cx = float(intrinsics["cx"])
    cy = float(intrinsics["cy"])
    if not all(math.isfinite(entry) for entry in (fx, fy, cx, cy)):
        raise ValueError("intrinsics must be finite")
    if fx == 0.0 or fy == 0.0:
        raise ValueError("focal lengths must be non-zero")

    pose_world = _matrix(inputs["camera_pose_world"], "camera_pose_world")
    pose_base = _matrix(inputs["camera_pose_base"], "camera_pose_base")

    rows = _patch_rows(inputs["depth_patch_m"])
    row = v - v0
    col = u - u0
    if row < 0 or col < 0 or row >= len(rows) or col >= len(rows[row]):
        raise ValueError("query pixel lies outside depth_patch_m")
    depth = rows[row][col]
    if not (math.isfinite(depth) and depth > 0.0):
        raise ValueError("query pixel has no finite positive depth")

    # Pixel-centre pinhole ray, scaled by the sampled metric depth (z = depth).
    px = depth * ((u - cx) / fx)
    py = depth * ((v - cy) / fy)
    pz = depth

    # Camera -> world, row by row.
    wx = pose_world[0][0] * px + pose_world[0][1] * py + pose_world[0][2] * pz + pose_world[0][3]
    wy = pose_world[1][0] * px + pose_world[1][1] * py + pose_world[1][2] * pz + pose_world[1][3]
    wz = pose_world[2][0] * px + pose_world[2][1] * py + pose_world[2][2] * pz + pose_world[2][3]

    # World -> base is the inverse of the recorded camera_pose_base; for a rigid
    # transform the inverse rotation is the transpose of its rotation block.
    dx = wx - pose_base[0][3]
    dy = wy - pose_base[1][3]
    dz = wz - pose_base[2][3]
    bx = pose_base[0][0] * dx + pose_base[1][0] * dy + pose_base[2][0] * dz
    by = pose_base[0][1] * dx + pose_base[1][1] * dy + pose_base[2][1] * dz
    bz = pose_base[0][2] * dx + pose_base[1][2] * dy + pose_base[2][2] * dz

    # World optical axis: rotation applied to camera +Z.
    rx = pose_world[0][2]
    ry = pose_world[1][2]
    rz = pose_world[2][2]
    norm = math.sqrt(rx * rx + ry * ry + rz * rz)
    if not (math.isfinite(norm) and norm > 0.0):
        raise ValueError("world optical axis is degenerate")
    rx, ry, rz = rx / norm, ry / norm, rz / norm

    vectors = (px, py, pz, wx, wy, wz, bx, by, bz, rx, ry, rz)
    if not all(math.isfinite(entry) for entry in vectors):
        raise ValueError("non-finite output value")

    return {
        "pixel_uv": [int(u), int(v)],
        "depth_m": float(depth),
        "point_camera_m": [float(px), float(py), float(pz)],
        "point_base_m": [float(bx), float(by), float(bz)],
        "point_world_m": [float(wx), float(wy), float(wz)],
        "ray_world": [float(rx), float(ry), float(rz)],
    }
