"""Coordinate-frame contracts for the CaP-X ARX Lift2 integration."""

from __future__ import annotations

import numpy as np
from scipy.spatial.transform import Rotation


# Contact-GraspNet: +Z approach, +X opening, +Y binormal.
# Lift2 gripper_center: +X approach, +Y opening, +Z binormal.
CONTACT_GRASP_TO_LIFT2_TCP = np.array(
    (
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
        (1.0, 0.0, 0.0),
    ),
    dtype=np.float64,
)


def normalize_quaternion_wxyz(quaternion_wxyz: np.ndarray) -> np.ndarray:
    """Return a normalized WXYZ quaternion and reject invalid input."""

    quaternion = np.asarray(quaternion_wxyz, dtype=np.float64).reshape(4)
    norm = float(np.linalg.norm(quaternion))
    if not np.isfinite(norm) or norm < 1.0e-12:
        raise ValueError("Quaternion must be finite and non-zero")
    return quaternion / norm


def quaternion_wxyz_to_xyzw(quaternion_wxyz: np.ndarray) -> np.ndarray:
    quaternion = normalize_quaternion_wxyz(quaternion_wxyz)
    return quaternion[[1, 2, 3, 0]]


def quaternion_xyzw_to_wxyz(quaternion_xyzw: np.ndarray) -> np.ndarray:
    quaternion = np.asarray(quaternion_xyzw, dtype=np.float64).reshape(4)
    return normalize_quaternion_wxyz(quaternion[[3, 0, 1, 2]])


def pose_matrix(position: np.ndarray, quaternion_wxyz: np.ndarray) -> np.ndarray:
    """Build ``T_parent_child`` from XYZ and a WXYZ quaternion."""

    transform = np.eye(4, dtype=np.float64)
    transform[:3, :3] = Rotation.from_quat(
        quaternion_wxyz_to_xyzw(quaternion_wxyz)
    ).as_matrix()
    transform[:3, 3] = np.asarray(position, dtype=np.float64).reshape(3)
    return transform


def decompose_pose_matrix(transform: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return XYZ and WXYZ from a homogeneous transform."""

    transform = np.asarray(transform, dtype=np.float64).reshape(4, 4)
    quaternion_xyzw = Rotation.from_matrix(transform[:3, :3]).as_quat()
    return transform[:3, 3].copy(), quaternion_xyzw_to_wxyz(quaternion_xyzw)


def invert_transform(transform: np.ndarray) -> np.ndarray:
    """Invert a rigid homogeneous transform without a general matrix inverse."""

    transform = np.asarray(transform, dtype=np.float64).reshape(4, 4)
    result = np.eye(4, dtype=np.float64)
    rotation = transform[:3, :3]
    result[:3, :3] = rotation.T
    result[:3, 3] = -rotation.T @ transform[:3, 3]
    return result


def world_pose_to_base(
    position_world: np.ndarray,
    quaternion_wxyz_world: np.ndarray,
    base_position_world: np.ndarray,
    base_quaternion_wxyz_world: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Express a world-frame pose in the current Lift2 ``base_link`` frame."""

    transform_world_base = pose_matrix(
        base_position_world, base_quaternion_wxyz_world
    )
    transform_world_pose = pose_matrix(position_world, quaternion_wxyz_world)
    return decompose_pose_matrix(
        invert_transform(transform_world_base) @ transform_world_pose
    )


def base_pose_to_world(
    position_base: np.ndarray,
    quaternion_wxyz_base: np.ndarray,
    base_position_world: np.ndarray,
    base_quaternion_wxyz_world: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Express a ``base_link`` pose in the Isaac world frame."""

    transform_world_base = pose_matrix(
        base_position_world, base_quaternion_wxyz_world
    )
    transform_base_pose = pose_matrix(position_base, quaternion_wxyz_base)
    return decompose_pose_matrix(transform_world_base @ transform_base_pose)


def contact_grasp_camera_to_tcp_world(
    transform_world_camera: np.ndarray,
    transform_camera_grasp: np.ndarray,
) -> np.ndarray:
    """Convert one Contact-GraspNet candidate to the Lift2 TCP world frame."""

    transform_grasp_tcp = np.eye(4, dtype=np.float64)
    transform_grasp_tcp[:3, :3] = CONTACT_GRASP_TO_LIFT2_TCP
    return (
        np.asarray(transform_world_camera, dtype=np.float64).reshape(4, 4)
        @ np.asarray(transform_camera_grasp, dtype=np.float64).reshape(4, 4)
        @ transform_grasp_tcp
    )


__all__ = [
    "CONTACT_GRASP_TO_LIFT2_TCP",
    "base_pose_to_world",
    "contact_grasp_camera_to_tcp_world",
    "decompose_pose_matrix",
    "invert_transform",
    "normalize_quaternion_wxyz",
    "pose_matrix",
    "quaternion_wxyz_to_xyzw",
    "quaternion_xyzw_to_wxyz",
    "world_pose_to_base",
]
