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
    def __init__(
        self,
        runtime,
        max_inter_distance: float = 0.01,
        waypoint_hold_steps: int = 1,
        final_settle_steps: int = 10,
        max_execution_s: float = 40.0,
        max_waypoints: int = 24,
        terminal_tolerance_rad: float = 0.02,
    ) -> None:
        self.runtime = runtime
        self.max_inter_distance = float(max_inter_distance)
        self.waypoint_hold_steps = int(waypoint_hold_steps)
        self.final_settle_steps = int(final_settle_steps)
        self.max_execution_s = float(max_execution_s)
        self.max_waypoints = int(max_waypoints)
        self.terminal_tolerance_rad = float(terminal_tolerance_rad)
        if self.waypoint_hold_steps < 1:
            raise ValueError("waypoint_hold_steps must be positive")
        if self.final_settle_steps < 0:
            raise ValueError("final_settle_steps must be non-negative")
        if self.max_execution_s <= 0:
            raise ValueError("max_execution_s must be positive")
        if self.max_waypoints < 2:
            raise ValueError("max_waypoints must be at least 2")
        if self.terminal_tolerance_rad <= 0:
            raise ValueError("terminal_tolerance_rad must be positive")

    def execute(self, positions: np.ndarray, joint_names: tuple[str, ...]) -> bool:
        return bool(
            self.runtime.execute_active_joint_trajectory(
                positions,
                tuple(joint_names),
                waypoint_hold_steps=self.waypoint_hold_steps,
                final_settle_steps=self.final_settle_steps,
                max_execution_s=self.max_execution_s,
                max_waypoints=self.max_waypoints,
                tolerance=self.terminal_tolerance_rad,
            )
        )


__all__ = ["Lift2TrajectoryExecutor", "densify_joint_trajectory"]
