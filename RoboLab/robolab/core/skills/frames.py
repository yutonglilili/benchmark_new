# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Pose and frame operations used by reusable manipulation skills.

Convention
----------
``T_A_B`` means "frame B expressed in frame A".  A pose chain is therefore
composed left-to-right, for example::

    T_W_TCP = T_W_O @ T_O_A @ T_A_TCP

Quaternions are always scalar-first ``wxyz``.  Functions accept a single pose
or an arbitrary leading batch shape and preserve the input dtype/device.
"""

from __future__ import annotations

import torch


WXYZ_IDENTITY = (1.0, 0.0, 0.0, 0.0)
_EPS = 1.0e-8


def _require_tensor(value, name: str) -> torch.Tensor:
    if not isinstance(value, torch.Tensor):
        raise TypeError(f"{name} must be a torch.Tensor, got {type(value).__name__}.")
    return value


def _check_last_dim(value: torch.Tensor, size: int, name: str) -> None:
    if value.shape[-1] != size:
        raise ValueError(f"{name} must have last dimension {size}, got shape {tuple(value.shape)}.")


def _normalize_quaternion(quaternion_wxyz: torch.Tensor) -> torch.Tensor:
    norm = torch.linalg.vector_norm(quaternion_wxyz, dim=-1, keepdim=True)
    if bool(torch.any(norm < _EPS)):
        raise ValueError("Quaternion norm must be non-zero.")
    return quaternion_wxyz / norm


def validate_transform(transform: torch.Tensor, *, name: str = "transform") -> torch.Tensor:
    """Validate and return a homogeneous transform with shape ``(..., 4, 4)``."""
    transform = _require_tensor(transform, name)
    if transform.ndim < 2 or tuple(transform.shape[-2:]) != (4, 4):
        raise ValueError(f"{name} must have shape (..., 4, 4), got {tuple(transform.shape)}.")
    if not bool(torch.isfinite(transform).all()):
        raise ValueError(f"{name} contains non-finite values.")
    bottom = transform[..., 3, :]
    expected = torch.zeros_like(bottom)
    expected[..., 3] = 1.0
    if not bool(torch.allclose(bottom, expected, atol=1.0e-6, rtol=0.0)):
        raise ValueError(f"{name} must have homogeneous bottom row [0, 0, 0, 1].")
    return transform


def pose_from_position_quaternion(
    position: torch.Tensor,
    quaternion_wxyz: torch.Tensor,
) -> torch.Tensor:
    """Build ``T_A_B`` from position and scalar-first quaternion."""
    position = _require_tensor(position, "position")
    quaternion_wxyz = _require_tensor(quaternion_wxyz, "quaternion_wxyz")
    if not (position.is_floating_point() and quaternion_wxyz.is_floating_point()):
        raise TypeError("position and quaternion_wxyz must use a floating-point dtype.")
    _check_last_dim(position, 3, "position")
    _check_last_dim(quaternion_wxyz, 4, "quaternion_wxyz")
    if position.shape[:-1] != quaternion_wxyz.shape[:-1]:
        raise ValueError(
            "position and quaternion_wxyz must have matching leading shapes: "
            f"{tuple(position.shape)} vs {tuple(quaternion_wxyz.shape)}."
        )

    q = _normalize_quaternion(quaternion_wxyz)
    w, x, y, z = q.unbind(dim=-1)
    rotation = torch.stack(
        (
            1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
            2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
            2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y),
        ),
        dim=-1,
    ).reshape(*position.shape[:-1], 3, 3)
    transform = torch.zeros(*position.shape[:-1], 4, 4, dtype=position.dtype, device=position.device)
    transform[..., :3, :3] = rotation
    transform[..., :3, 3] = position
    transform[..., 3, 3] = 1.0
    return transform


def pose_to_position_quaternion(transform: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Extract position and scalar-first quaternion from ``T_A_B``."""
    transform = validate_transform(transform)
    position = transform[..., :3, 3]
    rotation = transform[..., :3, :3]

    # Select the numerically safest diagonal branch near 180-degree rotations.
    r00, r11, r22 = rotation[..., 0, 0], rotation[..., 1, 1], rotation[..., 2, 2]
    r01, r02 = rotation[..., 0, 1], rotation[..., 0, 2]
    r10, r12 = rotation[..., 1, 0], rotation[..., 1, 2]
    r20, r21 = rotation[..., 2, 0], rotation[..., 2, 1]
    trace = r00 + r11 + r22

    s_w = 2.0 * torch.sqrt(torch.clamp(1.0 + trace, min=0.0))
    s_x = 2.0 * torch.sqrt(torch.clamp(1.0 + r00 - r11 - r22, min=0.0))
    s_y = 2.0 * torch.sqrt(torch.clamp(1.0 - r00 + r11 - r22, min=0.0))
    s_z = 2.0 * torch.sqrt(torch.clamp(1.0 - r00 - r11 + r22, min=0.0))

    def _safe(value):
        return torch.where(value.abs() < _EPS, torch.ones_like(value), value)

    q_trace = torch.stack((
        s_w / 4.0, (r21 - r12) / _safe(s_w), (r02 - r20) / _safe(s_w), (r10 - r01) / _safe(s_w)
    ), dim=-1)
    q_x = torch.stack((
        (r21 - r12) / _safe(s_x), s_x / 4.0, (r01 + r10) / _safe(s_x), (r02 + r20) / _safe(s_x)
    ), dim=-1)
    q_y = torch.stack((
        (r02 - r20) / _safe(s_y), (r01 + r10) / _safe(s_y), s_y / 4.0, (r12 + r21) / _safe(s_y)
    ), dim=-1)
    q_z = torch.stack((
        (r10 - r01) / _safe(s_z), (r02 + r20) / _safe(s_z), (r12 + r21) / _safe(s_z), s_z / 4.0
    ), dim=-1)

    use_trace = trace > 0.0
    use_x = (~use_trace) & (r00 >= r11) & (r00 >= r22)
    use_y = (~use_trace) & (~use_x) & (r11 >= r22)
    quaternion = torch.where(use_trace.unsqueeze(-1), q_trace, q_z)
    quaternion = torch.where(use_x.unsqueeze(-1), q_x, quaternion)
    quaternion = torch.where(use_y.unsqueeze(-1), q_y, quaternion)
    quaternion = _normalize_quaternion(quaternion)
    return position, quaternion


def invert_transform(transform: torch.Tensor) -> torch.Tensor:
    """Return the rigid inverse of ``T_A_B`` (the result is ``T_B_A``)."""
    transform = validate_transform(transform)
    rotation = transform[..., :3, :3]
    translation = transform[..., :3, 3]
    inverse = torch.zeros_like(transform)
    inverse[..., :3, :3] = rotation.transpose(-1, -2)
    inverse[..., :3, 3] = -(rotation.transpose(-1, -2) @ translation.unsqueeze(-1)).squeeze(-1)
    inverse[..., 3, 3] = 1.0
    return inverse


def compose_transform(*transforms: torch.Tensor) -> torch.Tensor:
    """Compose ``T_A_B, T_B_C, ...`` into ``T_A_C``."""
    if not transforms:
        raise ValueError("compose_transform requires at least one transform.")
    result = validate_transform(transforms[0], name="transforms[0]")
    for index, transform in enumerate(transforms[1:], start=1):
        transform = validate_transform(transform, name=f"transforms[{index}]")
        result = result @ transform
    return result


def transform_local_pose(reference_world: torch.Tensor, local_pose: torch.Tensor) -> torch.Tensor:
    """Transform ``T_A_B`` into world using ``T_W_A`` and return ``T_W_B``."""
    return compose_transform(reference_world, local_pose)


def object_relative_transform(object_world: torch.Tensor, body_world: torch.Tensor) -> torch.Tensor:
    """Return ``T_O_B`` from ``T_W_O`` and ``T_W_B``."""
    return compose_transform(invert_transform(object_world), body_world)


def world_tcp_from_affordance(
    object_world: torch.Tensor,
    object_affordance: torch.Tensor,
    affordance_tcp: torch.Tensor,
) -> torch.Tensor:
    """Resolve ``T_W_TCP = T_W_O @ T_O_A @ T_A_TCP``."""
    return compose_transform(object_world, object_affordance, affordance_tcp)


def tcp_to_control_transform(tcp_world: torch.Tensor, control_to_tcp: torch.Tensor) -> torch.Tensor:
    """Convert a desired ``T_W_TCP`` to ``T_W_CONTROL``.

    ``control_to_tcp`` is ``T_CONTROL_TCP`` and may include both a translation
    and a rotation.  The common flange-to-TCP translation-only case is the
    identity rotation with a non-zero xyz translation.
    """
    return compose_transform(tcp_world, invert_transform(control_to_tcp))


def control_to_tcp_transform(control_world: torch.Tensor, control_to_tcp: torch.Tensor) -> torch.Tensor:
    """Convert ``T_W_CONTROL`` to the corresponding ``T_W_TCP``."""
    return compose_transform(control_world, control_to_tcp)
