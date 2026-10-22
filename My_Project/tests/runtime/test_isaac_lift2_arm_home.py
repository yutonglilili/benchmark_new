from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import torch

from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime
from robolab.core.motion.lift2_model import ARM_JOINT_NAMES, FULL_JOINT_NAMES


def _runtime(left, right):
    runtime = object.__new__(IsaacLift2Runtime)
    runtime._torch = torch
    runtime.env = SimpleNamespace(device="cpu")
    runtime.schema = SimpleNamespace(
        terms={"lift": "lift"},
        arm_term=lambda name: f"{name}_arm",
    )
    runtime._term_slices = {
        "base": slice(0, 3),
        "lift": slice(3, 4),
        "left_arm": slice(4, 10),
        "right_arm": slice(10, 16),
        "left_gripper": slice(16, 17),
        "right_gripper": slice(17, 18),
    }
    runtime._action = torch.zeros((1, 18), dtype=torch.float32)
    runtime._action[:, 10:16] = 0.7
    runtime._action[:, 16] = 0.25
    runtime._action[:, 17] = 0.75
    runtime._lift_target = 0.45
    runtime._last_terminated = False
    runtime._last_truncated = False
    runtime._arm_state = {
        0: np.asarray(left, dtype=np.float64).copy(),
        1: np.asarray(right, dtype=np.float64).copy(),
    }
    runtime.get_arm_joint_positions = lambda arm: runtime._arm_state[arm].copy()
    class RobotState:
        @property
        def joint_pos(self):
            positions = torch.zeros((1, len(FULL_JOINT_NAMES)))
            for arm, names in ARM_JOINT_NAMES.items():
                indices = [FULL_JOINT_NAMES.index(name) for name in names]
                positions[0, indices] = torch.as_tensor(runtime._arm_state[arm], dtype=torch.float32)
            return positions

    runtime.env.scene = {"robot": SimpleNamespace(joint_names=FULL_JOINT_NAMES, data=RobotState())}
    runtime._step_calls = 0
    return runtime


def test_single_arm_home_preserves_other_arm_and_both_gripper_commands():
    runtime = _runtime(np.full(6, 0.2), np.full(6, 0.4))
    original_right_action = runtime._action[:, 10:16].clone()
    original_gripper_actions = runtime._action[:, 16:18].clone()

    def step_once():
        runtime._step_calls += 1
        runtime._arm_state[0] = runtime._action[0, 4:10].numpy().copy()

    runtime._step_once = step_once

    assert runtime.move_arm_to_joint_positions(
        0, np.zeros(6), max_steps=100, settle_steps=2
    )
    torch.testing.assert_close(runtime._action[:, 10:16], original_right_action)
    torch.testing.assert_close(runtime._action[:, 16:18], original_gripper_actions)
    np.testing.assert_allclose(runtime._arm_state[1], 0.4)
    assert runtime._step_calls == 3


def test_arm_home_already_reached_returns_without_environment_step():
    runtime = _runtime(np.zeros(6), np.full(6, 0.4))
    runtime._step_once = lambda: setattr(
        runtime, "_step_calls", runtime._step_calls + 1
    )

    assert runtime.move_arm_to_joint_positions(0, np.zeros(6))
    assert runtime._step_calls == 0
    assert runtime._last_arm_motion_diagnostics["outcome"] == "already_reached"


def test_blocked_arm_home_stops_after_stall_window():
    runtime = _runtime(np.full(6, 0.3), np.full(6, 0.4))
    runtime._step_once = lambda: setattr(
        runtime, "_step_calls", runtime._step_calls + 1
    )

    assert not runtime.move_arm_to_joint_positions(
        0, np.zeros(6), max_steps=300, settle_steps=2
    )
    assert runtime._step_calls == 20
    assert runtime._last_arm_motion_diagnostics["outcome"] == "stalled"
