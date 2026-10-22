from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from contextlib import contextmanager

import numpy as np
import pytest
import torch

from curobo._src.robot.types.cspace_params import CSpaceParams
from curobo.types import DeviceCfg

from robolab.core.motion.lift2_curobo import (
    ACTIVE_ARM_JOINT_NAMES,
    ACTIVE_MOTION_JOINT_NAMES,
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
    joint_names = list(ACTIVE_MOTION_JOINT_NAMES)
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

    def plan_cspace(self, goal, current, **kwargs):
        self.calls.append((goal, current, kwargs))
        return self.results.pop(0)


class _Executor:
    def __init__(self):
        self.calls = []

    def execute(self, trajectory, joint_names):
        self.calls.append((np.asarray(trajectory), tuple(joint_names)))
        return True


class _UpdatingExecutor(_Executor):
    def __init__(self, runtime):
        super().__init__()
        self.runtime = runtime

    def execute(self, trajectory, joint_names):
        result = super().execute(trajectory, joint_names)
        final = np.asarray(trajectory)[-1]
        self.runtime.joints[3] = final[0]
        self.runtime.joints[4:10] = final[1:7]
        self.runtime.joints[10:16] = final[7:13]
        return result


def _result(success, *, auxiliary_arm=1, auxiliary_value=0.0):
    returned_joint_names = (
        "left_joint17",
        *ACTIVE_MOTION_JOINT_NAMES,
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
    assert "joint4" not in kinematics["lock_joints"]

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
    assert tuple(current.joint_names) == ACTIVE_MOTION_JOINT_NAMES
    assert tuple(current.position.shape) == (1, 13)
    assert goal.num_goalset == 1
    assert kwargs["max_attempts"] == 1
    assert kwargs["enable_graph_attempt"] == 3
    np.testing.assert_allclose(
        kwargs["goal_state"].position.cpu().numpy(), current.position.cpu().numpy()
    )
    hold_mask, path_factor = planner.joint_tracking_masks[0]
    np.testing.assert_array_equal(hold_mask[:7], np.zeros(7))
    np.testing.assert_array_equal(hold_mask[7:], np.ones(6))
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
    np.testing.assert_allclose(executor.calls[0][0][-1, 0:7], 0.02)
    np.testing.assert_allclose(executor.calls[0][0][-1, 7:], 0.0)
    assert executor.calls[0][1] == ACTIVE_MOTION_JOINT_NAMES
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


def test_planner_uses_at_most_two_attempts_and_returns_false():
    planner = _Planner([None] * 2)
    wrapper = Lift2ArmMotionPlanner(
        _Runtime(), planner, device_cfg=DeviceCfg(device="cpu"), executor=_Executor()
    )
    assert not wrapper.plan_and_execute(
        (np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0]))
    )
    assert len(planner.calls) == 2


def test_planner_freezes_trajectory_that_moves_auxiliary_arm():
    planner = _Planner([_result([True, False, False], auxiliary_value=0.02)])
    executor = _Executor()
    wrapper = Lift2ArmMotionPlanner(
        _Runtime(), planner, device_cfg=DeviceCfg(device="cpu"), executor=executor
    )

    assert wrapper.plan_and_execute(
        (np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0])), arm=0
    )
    np.testing.assert_allclose(executor.calls[0][0][:, 7:], 0.0)
    attempt = wrapper.last_plan_diagnostics["attempts"][0]
    assert attempt["auxiliary_arm_max_error"] == pytest.approx(0.02)
    assert attempt["auxiliary_arm_frozen_error"] == 0.0


@pytest.mark.parametrize('allow_lift', [True, False])
def test_auxiliary_boundary_joint_is_released_without_freeing_other_joints(allow_lift):
    planner = _Planner([])
    limits = torch.stack(
        (
            torch.zeros(len(ACTIVE_MOTION_JOINT_NAMES)),
            torch.ones(len(ACTIVE_MOTION_JOINT_NAMES)),
        )
    )
    planner.kinematics = SimpleNamespace(
        config=SimpleNamespace(
            get_joint_limits=lambda: SimpleNamespace(position=limits)
        )
    )
    runtime = _Runtime()
    for full_index in (10, 11, 12, 13, 14, 15):
        runtime.joints[full_index] = 0.5
    runtime.joints[11] = 0.0005  # right_joint22, just above its lower stop
    wrapper = Lift2ArmMotionPlanner(
        runtime,
        planner,
        device_cfg=DeviceCfg(device="cpu"),
        executor=_Executor(),
    )

    wrapper._configure_auxiliary_arm_hold(0, allow_lift=allow_lift)
    released = wrapper._relax_auxiliary_boundary_tracking(
        tuple(range(7, 13)), runtime.joints, allow_lift=allow_lift
    )

    assert released == ["right_joint22"]
    mask, _ = planner.joint_tracking_masks[-1]
    assert mask[0] == float(not allow_lift)
    assert mask[7] == 1.0
    assert mask[8] == 0.0
    assert np.all(mask[9:] == 1.0)


@pytest.mark.parametrize('allow_lift', [True, False])
def test_upper_stop_preconditioning_preserves_a_fixed_lift_request(allow_lift):
    result = _result([True, False, False])
    lift_index = result.interpolated_trajectory.joint_names.index('joint4')
    result.interpolated_trajectory.position[..., lift_index] = .46
    planner = _Planner([result])
    runtime = _Runtime()
    runtime.joints[3] = .46
    runtime.get_lift_joint_limits = lambda: (0., .46)
    wrapper = Lift2ArmMotionPlanner(
        runtime, planner, device_cfg=DeviceCfg(device='cpu'), executor=_Executor())
    wrapper.plan_and_execute((np.zeros(3), np.array([0., 0., 0., 1.])),
                             arm=0, allow_lift=allow_lift)
    goal = planner.calls[0][2]['goal_state']
    assert float(goal.position[0, 0]) == pytest.approx(.45 if allow_lift else .46)
    assert ('automatic_lift_release_m' in wrapper.last_plan_diagnostics) == allow_lift


@pytest.mark.parametrize('collision_free', [True, False])
def test_fixed_lift_cartesian_drift_is_resolved_before_execution(collision_free):
    from robolab.core.motion.lift2_model import Lift2Kinematics
    from robolab.core.motion.frames import base_pose_to_world, decompose_pose_matrix

    model = Lift2Kinematics()
    runtime = _Runtime()
    runtime.joints[3] = .15
    runtime.joints[4:10] = LIFT2_NAVIGATION_ARM_HOME
    runtime.joints[10:16] = LIFT2_NAVIGATION_ARM_HOME
    runtime.get_tcp_pose_base = lambda arm: decompose_pose_matrix(model.forward(
        arm, runtime.joints[4:10] if arm == 0 else runtime.joints[10:16], runtime.joints[3]))
    target_arm = runtime.joints[4:10].copy(); target_arm[0] += .08
    target_base = decompose_pose_matrix(model.forward(0, target_arm, runtime.joints[3]))
    base_position, base_quaternion, _ = runtime.get_base_pose_world()
    position, quaternion = base_pose_to_world(*target_base, base_position, base_quaternion)
    target_pose = position, np.roll(quaternion, -1)
    planner = _Planner([_result([True, False, False]), _result([True, False, False])])
    cspace_goals = []
    def plan_cspace(goal, current, **kwargs):
        cspace_goals.append(goal.position.detach().cpu().numpy().copy())
        path = torch.stack((current.position[0], goal.position[0])).reshape(1, 1, 2, 13)
        return SimpleNamespace(success=torch.tensor([[True]]),
            interpolated_trajectory=SimpleNamespace(position=path,
                joint_names=list(ACTIVE_MOTION_JOINT_NAMES)),
            js_solution=None, interpolated_last_tstep=torch.tensor([[1]]))
    planner.plan_cspace = plan_cspace
    checked = []
    def validate(path):
        checked.append(path.copy())
        return collision_free, {'valid': collision_free}
    planner.validate_self_collision_trajectory = validate
    executor = _UpdatingExecutor(runtime)
    wrapper = Lift2ArmMotionPlanner(runtime, planner, device_cfg=DeviceCfg(device='cpu'),
        executor=executor)

    assert wrapper.plan_and_execute(target_pose, arm=0, allow_lift=False) == collision_free
    assert len(cspace_goals) == 1 and checked
    assert cspace_goals[0][0, 0] == pytest.approx(.15)
    for path in checked:
        np.testing.assert_allclose(path[:, 0], .15)
        np.testing.assert_allclose(path[:, 7:], np.tile(LIFT2_NAVIGATION_ARM_HOME, (len(path), 1)))
    if collision_free:
        assert len(executor.calls) == 1
        assert wrapper.last_plan_diagnostics['terminal_position_error_m'] < .03
        assert wrapper.last_plan_diagnostics['terminal_orientation_error_deg'] < 5.
    else:
        assert not executor.calls


@pytest.mark.parametrize('drift', [5.0e-5, 4.5e-4, 9.0e-4])
def test_start_state_clamps_tiny_physics_drift_at_hard_limit(drift):
    planner = _Planner([])
    limits = torch.stack((torch.zeros(13), torch.ones(13)))
    planner.kinematics = SimpleNamespace(
        config=SimpleNamespace(
            get_joint_limits=lambda: SimpleNamespace(position=limits)
        )
    )
    wrapper = Lift2ArmMotionPlanner(
        _Runtime(), planner, device_cfg=DeviceCfg(device="cpu"), executor=_Executor()
    )
    state = SimpleNamespace(position=torch.zeros((1, 13)))
    state.position[0, 7] = -drift

    wrapper._validate_active_start_state(state)

    assert state.position[0, 7].item() == 0.0


def test_start_state_rejects_real_hard_limit_violation():
    planner = _Planner([])
    limits = torch.stack((torch.zeros(13), torch.ones(13)))
    planner.kinematics = SimpleNamespace(
        config=SimpleNamespace(
            get_joint_limits=lambda: SimpleNamespace(position=limits)
        )
    )
    wrapper = Lift2ArmMotionPlanner(
        _Runtime(), planner, device_cfg=DeviceCfg(device="cpu"), executor=_Executor()
    )
    state = SimpleNamespace(position=torch.zeros((1, 13)))
    state.position[0, 7] = -0.01

    with pytest.raises(ValueError, match="exceeds hard joint limits"):
        wrapper._validate_active_start_state(state)


def test_collision_aware_ik_screen_is_read_only_and_preserves_success_flag():
    planner = _Planner([])
    calls = []

    def solve_pose(goal, **kwargs):
        calls.append((goal, kwargs))
        return SimpleNamespace(
            success=torch.tensor([[False, True]]),
            feasible=torch.tensor([[False, True]]),
            position_error=torch.tensor([[0.2, 0.001]]),
            rotation_error=torch.tensor([[0.3, 0.01]]),
            cspace_error=None,
            seed_cost=None,
        )

    planner.ik_solver = SimpleNamespace(
        config=SimpleNamespace(num_seeds=2),
        solve_pose=solve_pose,
    )
    runtime = _Runtime()
    original = runtime.get_joint_positions()
    wrapper = Lift2ArmMotionPlanner(
        runtime, planner, device_cfg=DeviceCfg(device="cpu"), executor=_Executor()
    )

    assert wrapper.check_pose_ik(
        (np.array([1.2, 2.1, 0.8]), np.array([0.0, 0.0, 0.0, 1.0])),
        arm=0,
        allow_lift=True,
    )
    np.testing.assert_array_equal(runtime.get_joint_positions(), original)
    assert calls[0][1]["return_seeds"] == 2
    diagnostics = wrapper.last_ik_screen_diagnostics
    assert diagnostics["ik_success"] is True
    assert diagnostics["feasible"] == [[False, True]]


def test_collision_aware_ik_screen_honors_postgrasp_lift_reserve():
    planner = _Planner([])

    def solve_pose(goal, **kwargs):
        return SimpleNamespace(
            success=torch.tensor([[True, True]]),
            feasible=torch.tensor([[True, True]]),
            solution=SimpleNamespace(
                position=torch.tensor(
                    [[[0.41] + [0.0] * 12, [0.32] + [0.0] * 12]]
                )
            ),
            position_error=None,
            rotation_error=None,
            cspace_error=None,
            seed_cost=None,
        )

    planner.ik_solver = SimpleNamespace(
        config=SimpleNamespace(num_seeds=2),
        solve_pose=solve_pose,
    )
    runtime = _Runtime()
    runtime.get_lift_joint_limits = lambda: (0.0, 0.46)
    wrapper = Lift2ArmMotionPlanner(
        runtime, planner, device_cfg=DeviceCfg(device="cpu"), executor=_Executor()
    )

    assert wrapper.check_pose_ik(
        (np.array([1.2, 2.1, 0.8]), np.array([0.0, 0.0, 0.0, 1.0])),
        reserve_lift_travel_m=0.1,
    )
    diagnostics = wrapper.last_ik_screen_diagnostics
    assert diagnostics["reserved_lift_upper_m"] == pytest.approx(0.36)
    np.testing.assert_allclose(
        diagnostics["solution_lift_positions_m"], [[0.41, 0.32]]
    )


def test_collision_aware_ik_screen_rejects_solutions_inside_lift_reserve():
    planner = _Planner([])
    planner.ik_solver = SimpleNamespace(
        config=SimpleNamespace(num_seeds=2),
        solve_pose=lambda goal, **kwargs: SimpleNamespace(
            success=torch.tensor([[True, True]]),
            feasible=torch.tensor([[True, True]]),
            solution=SimpleNamespace(
                position=torch.tensor(
                    [[[0.41] + [0.0] * 12, [0.44] + [0.0] * 12]]
                )
            ),
            position_error=None,
            rotation_error=None,
            cspace_error=None,
            seed_cost=None,
        ),
    )
    runtime = _Runtime()
    runtime.get_lift_joint_limits = lambda: (0.0, 0.46)
    wrapper = Lift2ArmMotionPlanner(
        runtime, planner, device_cfg=DeviceCfg(device="cpu"), executor=_Executor()
    )

    assert not wrapper.check_pose_ik(
        (np.array([1.2, 2.1, 0.8]), np.array([0.0, 0.0, 0.0, 1.0])),
        reserve_lift_travel_m=0.1,
    )


def test_timeout_is_raised_between_bounded_planning_attempts():
    ticks = iter([0.0, 16.0])
    planner = _Planner([None])
    wrapper = Lift2ArmMotionPlanner(
        _Runtime(),
        planner,
        device_cfg=DeviceCfg(device="cpu"),
        executor=_Executor(),
        clock=lambda: next(ticks),
    )
    with pytest.raises(TimeoutError, match="15.0s"):
        wrapper.plan_and_execute(
            (np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0]))
        )


def test_exact_cspace_uses_collision_validated_linear_fallback():
    planner = _Planner([None])
    planner.validate_self_collision_trajectory = lambda trajectory: (
        True,
        {"valid": True},
    )
    runtime = _Runtime()
    executor = _UpdatingExecutor(runtime)
    wrapper = Lift2ArmMotionPlanner(
        runtime, planner, device_cfg=DeviceCfg(device="cpu"), executor=executor
    )
    target = runtime.get_joint_positions()
    target[4] = 0.12

    assert wrapper.plan_joint_state_and_execute(target, arm=0)
    executed = executor.calls[0][0]
    np.testing.assert_allclose(executed[0], np.zeros(13) + np.array([0.45] + [0.0] * 12))
    assert executed[-1, 1] == pytest.approx(0.12)
    assert np.max(np.abs(np.diff(executed, axis=0))) <= 0.01 + 1.0e-12
    diagnostics = wrapper.last_plan_diagnostics
    assert diagnostics["trajectory_source"] == "collision_validated_linear_cspace_fallback"
    assert diagnostics["linear_fallback_valid"] is True


def test_exact_cspace_rejects_linear_fallback_when_collision_invalid():
    planner = _Planner([None])
    planner.validate_self_collision_trajectory = lambda trajectory: (
        False,
        {"valid": False},
    )
    runtime = _Runtime()
    wrapper = Lift2ArmMotionPlanner(
        runtime, planner, device_cfg=DeviceCfg(device="cpu"), executor=_Executor()
    )
    target = runtime.get_joint_positions()
    target[4] = 0.12

    assert not wrapper.plan_joint_state_and_execute(target, arm=0)
    diagnostics = wrapper.last_plan_diagnostics
    assert diagnostics["failure_code"] == "CUROBO_CSPACE_PLANNING_FAILED"
    assert diagnostics["linear_fallback_valid"] is False


def test_exact_cspace_keeps_payload_installed_for_final_collision_validation():
    planner = _Planner([None])
    runtime = _Runtime(); executor = _UpdatingExecutor(runtime)
    wrapper = Lift2ArmMotionPlanner(runtime, planner, device_cfg=DeviceCfg(device='cpu'),
        executor=executor)
    attached = [False]; validations = []
    @contextmanager
    def attachment(*args):
        attached[0] = True
        try:
            yield
        finally:
            attached[0] = False
    def validate(path):
        assert attached[0], 'Final path must include the held payload in collision checks'
        validations.append(path.copy())
        return True, {'valid': True}
    wrapper._held_attachment = attachment
    planner.validate_self_collision_trajectory = validate
    target = runtime.get_joint_positions(); target[4] = .12
    assert wrapper.plan_joint_state_and_execute(target, arm=0)
    assert len(validations) == 2 and not attached[0]
