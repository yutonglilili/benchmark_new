"""Candidate 03 - explicit Gauss-Jordan inverse with homogeneous composition.

Method
------
1. Decode the recorded payload to plain Python containers/floats (NumPy is
   imported only when a base64 NPY array payload must be unpacked).
2. Sample the metric depth patch at [row, col] = [v - v0, u - u0].
3. Build the camera-frame point as depth * ((u - cx) / fx, (v - cy) / fy, 1)
   in metres with camera x right, y down, z forward.
4. Apply the recorded row-major 4x4 camera_pose_world with an explicit
   homogeneous 4-vector product to obtain point_world_m.
5. Invert the recorded 4x4 camera_pose_base by Gauss-Jordan elimination with
   partial pivoting on the augmented [T | I] system, then apply that inverse to
   the homogeneous world point to obtain point_base_m (no transposed-rotation
   shortcut is assumed).
6. Return the normalised third column of the world rotation block as
   ray_world, the unit world direction of the camera optical axis.

Pure deterministic geometry; no robot call, model call, file, network or
randomness is used.
"""

import base64
import io
import math

__all__ = ["run"]

CAMERA = "head_camera"


def _npy(value):
    import numpy as np

    return np.load(io.BytesIO(base64.b64decode(value["npy"])), allow_pickle=False)


def _decode(value):
    """Restore canonical public payloads, decoded containers or NumPy values."""
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            return _decode(_npy(value).tolist())
        if kind == "bytes":
            return base64.b64decode(value["data"])
        if kind in ("list", "tuple"):
            return [_decode(item) for item in value.get("items", [])]
        if kind == "dict":
            return {key: _decode(item) for key, item in value.get("items", {}).items()}
        if kind == "float":
            return float(value["value"])
        if value.get("__ours_array__") is True:
            return [_decode(item) for item in value.get("items", [])]
        if "__ours_tuple__" in value:
            return [_decode(item) for item in value["__ours_tuple__"]]
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    if hasattr(value, "tolist"):
        return _decode(value.tolist())
    return value


def _floats(value, name):
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(name + " must be a non-empty numeric sequence")
    out = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError(name + " must contain numbers")
        out.append(float(item))
    return out


def _matrix(value, name):
    if isinstance(value, (list, tuple)) and len(value) == 16 and not isinstance(
            value[0], (list, tuple)):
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
    sequence = _floats(value, name)
    if len(sequence) != 2:
        raise ValueError(name + " must contain exactly two integers")
    return int(round(sequence[0])), int(round(sequence[1]))


def _inverse(matrix):
    """General 4x4 inverse by Gauss-Jordan elimination with partial pivoting."""
    augmented = []
    for row in range(4):
        augmented.append([float(matrix[row][col]) for col in range(4)]
                         + [1.0 if row == col else 0.0 for col in range(4)])
    scale = max(abs(entry) for row in augmented for entry in row[:4]) or 1.0
    for pivot in range(4):
        best = max(range(pivot, 4), key=lambda r: abs(augmented[r][pivot]))
        if abs(augmented[best][pivot]) <= 1e-12 * scale:
            raise ValueError("camera_pose_base is singular")
        if best != pivot:
            augmented[pivot], augmented[best] = augmented[best], augmented[pivot]
        divisor = augmented[pivot][pivot]
        augmented[pivot] = [entry / divisor for entry in augmented[pivot]]
        for row in range(4):
            if row == pivot:
                continue
            factor = augmented[row][pivot]
            if factor == 0.0:
                continue
            augmented[row] = [current - factor * top
                              for current, top in zip(augmented[row], augmented[pivot])]
    return [row[4:] for row in augmented]


def _apply(matrix, vector):
    return [matrix[0][0] * vector[0] + matrix[0][1] * vector[1]
            + matrix[0][2] * vector[2] + matrix[0][3] * vector[3],
            matrix[1][0] * vector[0] + matrix[1][1] * vector[1]
            + matrix[1][2] * vector[2] + matrix[1][3] * vector[3],
            matrix[2][0] * vector[0] + matrix[2][1] * vector[1]
            + matrix[2][2] * vector[2] + matrix[2][3] * vector[3],
            matrix[3][0] * vector[0] + matrix[3][1] * vector[1]
            + matrix[3][2] * vector[2] + matrix[3][3] * vector[3]]


def run(inputs):
    inputs = _decode(inputs)
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be a mapping")

    if str(inputs["camera"]) != CAMERA:
        raise ValueError("unsupported camera stream: %r" % (inputs["camera"],))

    u, v = _pixel(inputs["query_pixel_uv"], "query_pixel_uv")
    u0, v0 = _pixel(inputs["depth_patch_origin_uv"], "depth_patch_origin_uv")
    width, height = _pixel(inputs["image_size_uv"], "image_size_uv")
    if width <= 0 or height <= 0:
        raise ValueError("image_size_uv must be strictly positive")
    if not (0 <= u < width and 0 <= v < height):
        raise ValueError("query pixel lies outside image_size_uv")

    intrinsics = inputs["focal_and_centre"]
    if not isinstance(intrinsics, dict):
        raise ValueError("focal_and_centre must be a mapping")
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

    patch = inputs["depth_patch_m"]
    if not isinstance(patch, (list, tuple)) or not patch:
        raise ValueError("depth_patch_m must be a non-empty array")
    if not isinstance(patch[0], (list, tuple)):
        patch = [list(patch)]
    row = v - v0
    col = u - u0
    if row < 0 or col < 0 or row >= len(patch) or col >= len(patch[row]):
        raise ValueError("query pixel lies outside depth_patch_m")
    depth = float(patch[row][col])
    if not (math.isfinite(depth) and depth > 0.0):
        raise ValueError("query pixel has no finite positive depth sample")

    point_camera = [depth * ((u - cx) / fx), depth * ((v - cy) / fy), depth]

    homogeneous_world = _apply(pose_world, [point_camera[0], point_camera[1],
                                            point_camera[2], 1.0])
    point_world = homogeneous_world[:3]

    inverse_base = _inverse(pose_base)
    homogeneous_base = _apply(inverse_base, [point_world[0], point_world[1],
                                             point_world[2], 1.0])
    point_base = homogeneous_base[:3]

    axis = [pose_world[0][2], pose_world[1][2], pose_world[2][2]]
    norm = math.sqrt(axis[0] * axis[0] + axis[1] * axis[1] + axis[2] * axis[2])
    if not (math.isfinite(norm) and norm > 0.0):
        raise ValueError("world optical axis is degenerate")
    ray_world = [axis[0] / norm, axis[1] / norm, axis[2] / norm]

    values = point_camera + point_world + point_base + ray_world + [depth]
    if not all(math.isfinite(entry) for entry in values):
        raise ValueError("non-finite measurement component")

    return {
        "pixel_uv": [int(u), int(v)],
        "depth_m": float(depth),
        "point_camera_m": [float(x) for x in point_camera],
        "point_base_m": [float(x) for x in point_base],
        "point_world_m": [float(x) for x in point_world],
        "ray_world": [float(x) for x in ray_world],
    }
