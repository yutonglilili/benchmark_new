from __future__ import annotations

import numpy as np

from robolab.core.motion.trajectory_executor import Lift2TrajectoryExecutor


class _Runtime:
    def __init__(self) -> None:
        self.kwargs = None

    def execute_active_joint_trajectory(self, positions, joint_names, **kwargs):
        self.kwargs = kwargs
        return True


def test_executor_passes_same_terminal_tolerance_used_by_motion_planner():
    runtime = _Runtime()
    executor = Lift2TrajectoryExecutor(runtime, terminal_tolerance_rad=0.02)

    assert executor.execute(np.zeros((2, 13)), tuple(f"joint_{i}" for i in range(13)))
    assert runtime.kwargs["tolerance"] == 0.02
    assert runtime.kwargs["max_execution_s"] == 40.0
    assert runtime.kwargs["max_waypoints"] == 24


def test_executor_rejects_nonpositive_terminal_tolerance():
    runtime = _Runtime()

    try:
        Lift2TrajectoryExecutor(runtime, terminal_tolerance_rad=0.0)
    except ValueError as exc:
        assert "terminal_tolerance_rad" in str(exc)
    else:
        raise AssertionError("expected nonpositive terminal tolerance to be rejected")
