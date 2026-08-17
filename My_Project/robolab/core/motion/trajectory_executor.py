"""Trajectory shaping and execution for project-owned motion planners."""

from __future__ import annotations

import numpy as np


def densify_joint_trajectory(
    positions: np.ndarray, max_inter_distance: float = 0.01
) -> np.ndarray:
    """Linearly densify so every per-joint adjacent delta is bounded."""

    trajectory = np.asarray(positions, dtype=np.float64)
    if trajectory.ndim != 2 or len(trajectory) == 0:
        raise ValueError(f"Trajectory must have shape (N, D), got {trajectory.shape}")
    if not np.all(np.isfinite(trajectory)):
        raise ValueError("Trajectory contains non-finite values")
    if max_inter_distance <= 0:
        raise ValueError("max_inter_distance must be positive")
    dense = [trajectory[0]]
    for start, end in zip(trajectory[:-1], trajectory[1:], strict=True):
        steps = max(1, int(np.ceil(np.max(np.abs(end - start)) / max_inter_distance)))
        for index in range(1, steps + 1):
            dense.append(start + (end - start) * (index / steps))
    return np.asarray(dense, dtype=np.float64)


class Lift2TrajectoryExecutor:
    def __init__(self, runtime, max_inter_distance: float = 0.01) -> None:
        self.runtime = runtime
        self.max_inter_distance = float(max_inter_distance)

    def execute(self, positions: np.ndarray, joint_names: tuple[str, ...]) -> bool:
        dense = densify_joint_trajectory(positions, self.max_inter_distance)
        return bool(
            self.runtime.execute_active_joint_trajectory(dense, tuple(joint_names))
        )


__all__ = ["Lift2TrajectoryExecutor", "densify_joint_trajectory"]
