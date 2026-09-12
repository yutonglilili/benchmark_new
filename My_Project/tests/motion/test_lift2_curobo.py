from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from curobo._src.robot.types.cspace_params import CSpaceParams
from curobo.types import DeviceCfg

from robolab.core.motion.lift2_curobo import (
    ACTIVE_ARM_JOINT_NAMES,
    Lift2ArmMotionPlanner,
    TOOL_FRAMES,
)
from robolab.core.motion.lift2_model import LIFT2_NAVIGATION_ARM_HOME
from robolab.core.motion.trajectory_executor import densify_joint_trajectory


ROOT = Path(__file__).resolve().parents[2]


class _Runtime:
    def __init__(self):
        self.joints = np.zeros(20, dtype=np.float64)
        self.joints[3] = 0.45

    def get_joint_positions(self):
        return self.joints.copy()

    def get_base_pose_world(self):
        return (
            np.array([1.0, 2.0, 0.1]),
            np.array([1.0, 0.0, 0.0, 0.0]),
            0.0,
        )

    def get_tcp_pose_base(self, arm):
        return (
            np.array([0.2, 0.25 if arm == 0 else -0.25, 0.8]),
            np.array([1.0, 0.0, 0.0, 0.0]),
        )


class _Planner:
    joint_names = list(ACTIVE_ARM_JOINT_NAMES)
    tool_frames = list(TOOL_FRAMES)
    kinematics = None
    ik_solver = SimpleNamespace(kinematics=None)
    trajopt_solver = SimpleNamespace(kinematics=None)
    graph_planner = None

    def __init__(self, results):
        self.results = list(results)
        self.criteria = None
        self.criteria_history = []
        self.world = None
        self.calls = []
        self.joint_tracking_masks = []

    def update_tool_pose_criteria(self, criteria):
        self.criteria = criteria
        self.criteria_history.append(criteria)

    def update_world(self, world):
        self.world = world

    def update_joint_position_tracking_mask(
        self, dof_weight, *, non_terminal_weight_factor=1.0
    ):
        self.joint_tracking_masks.append(
            (np.asarray(dof_weight).copy(), non_terminal_weight_factor)
        )

    def plan_pose(self, goal, current, **kwargs):
        self.calls.append((goal, current, kwargs))
        return self.results.pop(0)


class _Executor:
    def __init__(self):
        self.calls = []

    def execute(self, trajectory, joint_names):
        self.calls.append((np.asarray(trajectory), tuple(joint_names)))
        return True


def _result(success, *, auxiliary_arm=1, auxiliary_value=0.0):
    returned_joint_names = (
        "left_joint17",
        *ACTIVE_ARM_JOINT_NAMES,
        "left_joint18",
        "right_joint27",
        "right_joint28",
    )
    candidates = []
    for final_value in (0.01, 0.02, 0.03):
        start = [0.0] * len(returned_joint_names)
        end = [final_value] * len(returned_joint_names)
        auxiliary_names = ACTIVE_ARM_JOINT_NAMES[6:12] if auxiliary_arm == 1 else ACTIVE_ARM_JOINT_NAMES[0:6]
        for name in auxiliary_names:
            end[returned_joint_names.index(name)] = auxiliary_value
        candidates.append([start, end])
    trajectory = SimpleNamespace(
        position=torch.tensor([candidates], dtype=torch.float32),
        joint_names=list(returned_joint_names),
    )
    return SimpleNamespace(
        success=torch.tensor([success]),
        interpolated_trajectory=trajectory,
        js_solution=None,
        interpolated_last_tstep=torch.tensor([[1, 1, 1]]),
    )


def test_densify_enforces_contract_maximum_adjacent_joint_difference():
    path = np.array([[0.0, 0.0], [0.025, -0.011], [0.03, -0.04]])
    dense = densify_joint_trajectory(path, max_inter_distance=0.01)

    assert np.max(np.abs(np.diff(dense, axis=0))) <= 0.01 + 1.0e-12
    np.testing.assert_array_equal(dense[0], path[0])
    np.testing.assert_array_equal(dense[-1], path[-1])


def test_project_config_uses_robot_self_only_collision_world():
    import yaml

    config = yaml.safe_load(
        (ROOT / "configs/agent_tools/lift2_curobo.yaml").read_text(
            encoding="utf-8"
        )
    )
    collision_world = config["collision_world"]
    assert collision_world["policy"] == "robot_self_only"
    assert "floor_dimensions" not in collision_world


def test_project_robot_config_is_relocatable():
    import yaml

    config = yaml.safe_load(
        (ROOT / "assets/robots/ARX-lift2/curobo/robot.yaml").read_text(
            encoding="utf-8"
        )
    )
    kinematics = config["robot_cfg"]["kinematics"]
    assert kinematics["asset_root_path"] == "."
    assert kinematics["urdf_path"] == "urdf/lift2.urdf"
    assert kinematics["lock_joints"]["joint4"] == pytest.approx(0.45)

    cspace = kinematics["cspace"]
    allowed_cspace_fields = set(CSpaceParams.__dataclass_fields__)
    assert set(cspace) <= allowed_cspace_fields
    assert len(cspace["joint_names"]) == len(cspace["default_joint_position"]) == 17
    np.testing.assert_allclose(
        cspace["default_joint_position"][1:7], LIFT2_NAVIGATION_ARM_HOME
    )
    np.testing.assert_allclose(
        cspace["default_joint_position"][7:13], LIFT2_NAVIGATION_ARM_HOME
    )


def test_robot_config_checks_all_cross_arm_pairs():
    import yaml

    config = yaml.safe_load(
        (ROOT / "assets/robots/ARX-lift2/curobo/robot.yaml").read_text(
            encoding="utf-8"
        )
    )
    ignored = config["robot_cfg"]["kinematics"]["self_collision_ignore"]
    cross_arm = {
        tuple(sorted((link, other)))
        for link, others in ignored.items()
        for other in others
        if (link.startswith("left_") and other.startswith("right_"))
        or (link.startswith("right_") and other.startswith("left_"))
    }
    assert cross_arm == set()
    assert config["robot_cfg"]["kinematics"]["collision_sphere_buffer"] == 0.0


def test_unified_planner_targets_one_tcp_and_holds_auxiliary_arm():
    planner = _Planner([_result([False, True, False])])
    executor = _Executor()
    wrapper = Lift2ArmMotionPlanner(
        _Runtime(),
        planner,
        device_cfg=DeviceCfg(device="cpu"),
        executor=executor,
    )

    success = wrapper.plan_and_execute(
        (np.array([1.3, 2.2, 0.9]), np.array([0.0, 0.0, 0.0, 1.0])),
        arm=0,
    )

    assert success
    assert len(planner.calls) == 1
    goal, current, kwargs = planner.calls[0]
    assert tuple(goal.tool_frames) == TOOL_FRAMES
    assert tuple(current.joint_names) == ACTIVE_ARM_JOINT_NAMES
    assert tuple(current.position.shape) == (1, 12)
    assert goal.num_goalset == 1
    assert kwargs["max_attempts"] == 1
    assert kwargs["enable_graph_attempt"] == 11
    np.testing.assert_allclose(
        kwargs["goal_state"].position.cpu().numpy(), current.position.cpu().numpy()
    )
    hold_mask, path_factor = planner.joint_tracking_masks[0]
    np.testing.assert_array_equal(hold_mask[:6], np.zeros(6))
    np.testing.assert_array_equal(hold_mask[6:], np.ones(6))
    assert path_factor == 1.0
    planning_criteria = planner.criteria_history[0]
    np.testing.assert_allclose(
        planning_criteria["left_gripper_center"]
        .terminal_pose_axes_weight_factor.cpu()
        .numpy(),
        np.ones(6),
    )
    np.testing.assert_array_equal(
        planning_criteria["right_gripper_center"]
        .terminal_pose_axes_weight_factor.cpu()
        .numpy(),
        np.zeros(6),
    )
    np.testing.assert_array_equal(
        planning_criteria["right_gripper_center"]
        .non_terminal_pose_axes_weight_factor.cpu()
        .numpy(),
        np.zeros(6),
    )
    assert planner.world is None
    np.testing.assert_allclose(executor.calls[0][0][-1, 0:6], 0.02)
    np.testing.assert_allclose(executor.calls[0][0][-1, 6:], 0.0)
    assert executor.calls[0][1] == ACTIVE_ARM_JOINT_NAMES
    assert len(planner.criteria_history) == 2
    diagnostics = wrapper.last_plan_diagnostics
    assert diagnostics["outcome"] == "success"
    np.testing.assert_allclose(diagnostics["target_tcp_world"]["xyz_m"], [1.3, 2.2, 0.9])
    assert diagnostics["trajectory"]["waypoint_count"] == 2
    assert "rpy_deg_xyz" in diagnostics["start_tcp_world"]
    assert "terminal_position_error_m" in diagnostics
    for frame in TOOL_FRAMES:
        np.testing.assert_array_equal(
            planner.criteria[frame]
            .terminal_pose_axes_weight_factor.cpu()
            .numpy(),
            np.ones(6),
        )


def test_planner_uses_at_most_10_three_target_attempts_and_returns_false():
    planner = _Planner([None] * 10)
    wrapper = Lift2ArmMotionPlanner(
        _Runtime(), planner, device_cfg=DeviceCfg(device="cpu"), executor=_Executor()
    )
    assert not wrapper.plan_and_execute(
        (np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0]))
    )
    assert len(planner.calls) == 10


def test_planner_freezes_trajectory_that_moves_auxiliary_arm():
    planner = _Planner([_result([True, False, False], auxiliary_value=0.02)])
    executor = _Executor()
    wrapper = Lift2ArmMotionPlanner(
        _Runtime(), planner, device_cfg=DeviceCfg(device="cpu"), executor=executor
    )

    assert wrapper.plan_and_execute(
        (np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0])), arm=0
    )
    np.testing.assert_allclose(executor.calls[0][0][:, 6:], 0.0)
    attempt = wrapper.last_plan_diagnostics["attempts"][0]
    assert attempt["auxiliary_arm_max_error"] == pytest.approx(0.02)
    assert attempt["auxiliary_arm_frozen_error"] == 0.0


def test_start_state_clamps_tiny_physics_drift_at_hard_limit():
    planner = _Planner([])
    limits = torch.stack((torch.zeros(12), torch.ones(12)))
    planner.kinematics = SimpleNamespace(
        config=SimpleNamespace(
            get_joint_limits=lambda: SimpleNamespace(position=limits)
        )
    )
    wrapper = Lift2ArmMotionPlanner(
        _Runtime(), planner, device_cfg=DeviceCfg(device="cpu"), executor=_Executor()
    )
    state = SimpleNamespace(position=torch.zeros((1, 12)))
    state.position[0, 7] = -5.0e-5

    wrapper._validate_active_start_state(state)

    assert state.position[0, 7].item() == 0.0


def test_start_state_rejects_real_hard_limit_violation():
    planner = _Planner([])
    limits = torch.stack((torch.zeros(12), torch.ones(12)))
    planner.kinematics = SimpleNamespace(
        config=SimpleNamespace(
            get_joint_limits=lambda: SimpleNamespace(position=limits)
        )
    )
    wrapper = Lift2ArmMotionPlanner(
        _Runtime(), planner, device_cfg=DeviceCfg(device="cpu"), executor=_Executor()
    )
    state = SimpleNamespace(position=torch.zeros((1, 12)))
    state.position[0, 7] = -0.01

    with pytest.raises(ValueError, match="exceeds hard joint limits"):
        wrapper._validate_active_start_state(state)


def test_timeout_is_raised_between_bounded_planning_attempts():
    ticks = iter([0.0, 61.0])
    planner = _Planner([None])
    wrapper = Lift2ArmMotionPlanner(
        _Runtime(),
        planner,
        device_cfg=DeviceCfg(device="cpu"),
        executor=_Executor(),
        clock=lambda: next(ticks),
    )
    with pytest.raises(TimeoutError, match="60.0s"):
        wrapper.plan_and_execute(
            (np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0]))
        )
