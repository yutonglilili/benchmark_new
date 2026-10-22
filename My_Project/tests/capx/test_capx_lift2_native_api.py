from __future__ import annotations

import ast
import inspect
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import torch
from scipy.spatial.transform import Rotation


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CAPX_ROOT = PROJECT_ROOT / "policies" / "cap-x"
for path in (PROJECT_ROOT, CAPX_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

for package_name, package_path in {
    "capx.envs.simulators": CAPX_ROOT / "capx" / "envs" / "simulators",
    "capx.integrations": CAPX_ROOT / "capx" / "integrations",
}.items():
    if package_name not in sys.modules:
        package = types.ModuleType(package_name)
        package.__path__ = [str(package_path)]
        sys.modules[package_name] = package

from robolab.core.motion.lift2_model import FULL_JOINT_NAMES
from robolab.core.runtime import IsaacLift2Runtime as RoboLabLift2Env
from robolab.agent_tools import create_default_registry
from robolab.core.capabilities import Lift2ToolCapabilities
from robolab.core.motion.frames import LIFT2_TCP_APPROACH_AXIS
from robolab.core.runtime import Lift2RuntimeFacade


Lift2ControlApi = Lift2ToolCapabilities


def _api_without_service_clients(env) -> Lift2ControlApi:
    api = object.__new__(Lift2ControlApi)
    api.runtime = Lift2RuntimeFacade(env)
    api.sam3_segment = lambda *args, **kwargs: api.sam3_seg_fn(*args, **kwargs)
    api.sam3_point_segment = (
        lambda *args, **kwargs: api.sam3_point_prompt_fn(*args, **kwargs)
    )
    api.graspnet_plan = lambda *args, **kwargs: api.grasp_net_plan_fn(
        *args, **kwargs
    )
    api.molmo_point = lambda *args, **kwargs: api.molmo_point_fn(*args, **kwargs)
    api.motion_planner = None
    return api


def test_native_api_surface_has_no_franka_torso_or_joint4_compatibility():
    names = {
        item["public_name"] for item in create_default_registry().manifest()
    }

    assert "solve_ik" in names
    assert "move_to_joint_positions" in names
    assert "navigate_to_pose" in names
    assert "get_sam3_mask" in names
    assert "move_lift" in names
    assert "plan_grasp" not in names
    assert "reset_torso" not in names
    assert "find_object_torso_rotate" not in names
    assert "set_joint4" not in names
    assert "solve_ik_arm0" not in names
    assert "move_to_joints" not in names


def test_bridge_defaults_to_physical_head_camera():
    parameters = inspect.signature(RoboLabLift2Env.__init__).parameters

    assert parameters["primary_camera"].default == "head_camera"


@pytest.mark.parametrize("evaluation_mode", ["fast", "diagnostic"])
def test_sample_grasp_pose_prioritizes_full_graspnet_pose_then_simple_fallback(evaluation_mode):
    camera = {
        "images": {
            "rgb": np.zeros((4, 4, 3), dtype=np.uint8),
            "depth": np.ones((4, 4, 1), dtype=np.float32),
        },
        "intrinsics": np.eye(3),
        "pose_mat": np.eye(4),
    }
    debug_calls = []
    env = SimpleNamespace(
        evaluation_mode=evaluation_mode,
        get_camera_observation=lambda name: camera,
        save_grasp_debug=lambda *args, **kwargs: debug_calls.append(True),
        get_base_pose_world=lambda: (
            np.zeros(3), np.array([1.0, 0.0, 0.0, 0.0]), 0.0
        ),
        solve_lift2_ik_world=lambda *args, **kwargs: np.zeros(20),
    )
    api = _api_without_service_clients(env)
    api.segment_sam3_text_prompt = lambda rgb, name: [
        {"mask": np.ones((4, 4), dtype=bool), "score": 1.0}
    ]
    object_obb = SimpleNamespace(
        center=np.array([0.2034, 0.2, 0.8]),
        extent=np.array([0.06, 0.06, 0.06]),
        R=np.eye(3),
    )
    api._filtered_object_geometry = lambda camera, mask: (
        np.zeros((20, 3)),
        object_obb,
    )
    grasp_camera = np.eye(4)[None]
    grasp_camera[0, :3, :3] = Rotation.from_euler(
        "y", 90.0, degrees=True
    ).as_matrix()
    grasp_camera[0, :3, 3] = [0.1, 0.2, 0.8]
    api._plan_grasp = lambda depth, intrinsics, segmentation: (
        grasp_camera,
        np.array([0.9]),
    )

    pregrasps, grasps = api.sample_grasp_pose("apple")

    assert debug_calls == ([] if evaluation_mode == "fast" else [True])
    assert len(pregrasps) == len(grasps) == 15
    # The highest-scoring Contact-GraspNet transform becomes a complete Lift2
    # TCP pose: position and orientation come from the same rigid transform.
    np.testing.assert_allclose(grasps[0][0], object_obb.center)
    graspnet_rotation = Rotation.from_quat(grasps[0][1]).as_matrix()
    graspnet_approach = graspnet_rotation @ LIFT2_TCP_APPROACH_AXIS
    np.testing.assert_allclose(
        pregrasps[0][0], grasps[0][0] - graspnet_approach * 0.06
    )
    # GraspNet is followed by nine raw-center poses and five visibility-centered
    # variants shifted horizontally away from the camera.
    np.testing.assert_allclose(grasps[1][0], object_obb.center)
    simple_rotation = Rotation.from_quat(grasps[1][1]).as_matrix()
    simple_approach = simple_rotation @ LIFT2_TCP_APPROACH_AXIS
    simple_opening = simple_rotation @ np.array([0.0, 1.0, 0.0])
    assert simple_approach[0] > 0.0
    assert simple_approach[2] < 0.0
    np.testing.assert_allclose(simple_opening[2], 0.0, atol=1.0e-12)
    np.testing.assert_allclose(
        pregrasps[1][0], grasps[1][0] - simple_approach * 0.06
    )
    np.testing.assert_allclose(pregrasps[1][1], grasps[1][1])
    topdown_approach = Rotation.from_quat(grasps[4][1]).apply(
        LIFT2_TCP_APPROACH_AXIS
    )
    np.testing.assert_allclose(topdown_approach, [0.0, 0.0, -1.0], atol=1.0e-12)
    topdown_opening = Rotation.from_quat(grasps[4][1]).apply(
        np.array([0.0, 1.0, 0.0])
    )
    np.testing.assert_allclose(topdown_opening, [1.0, 0.0, 0.0], atol=1.0e-12)
    away_xy = object_obb.center[:2] / np.linalg.norm(object_obb.center[:2])
    np.testing.assert_allclose(
        grasps[-3][0][:2], object_obb.center[:2] + 0.015 * away_xy
    )
    np.testing.assert_allclose(grasps[-3][0][2], object_obb.center[2])
    assert grasps[-1][0][2] > object_obb.center[2]
    for pregrasp, grasp in zip(pregrasps, grasps, strict=True):
        approach = Rotation.from_quat(grasp[1]).apply(LIFT2_TCP_APPROACH_AXIS)
        np.testing.assert_allclose(pregrasp[0], grasp[0] - 0.06 * approach)


def test_sample_grasp_pose_searches_beyond_unreachable_top_twelve():
    camera = {
        "images": {
            "rgb": np.zeros((4, 4, 3), dtype=np.uint8),
            "depth": np.ones((4, 4, 1), dtype=np.float32),
        },
        "intrinsics": np.eye(3),
        "pose_mat": np.eye(4),
    }
    env = SimpleNamespace(
        get_camera_observation=lambda name: camera,
        save_grasp_debug=lambda *args, **kwargs: None,
        get_base_pose_world=lambda: (
            np.zeros(3), np.array([1.0, 0.0, 0.0, 0.0]), 0.0
        ),
    )
    api = _api_without_service_clients(env)
    api.segment_sam3_text_prompt = lambda rgb, name: [
        {"mask": np.ones((4, 4), dtype=bool), "score": 1.0}
    ]
    object_obb = SimpleNamespace(
        center=np.array([0.2034, 0.2, 0.8]),
        extent=np.array([0.06, 0.06, 0.06]),
        R=np.eye(3),
    )
    api._filtered_object_geometry = lambda camera, mask: (
        np.zeros((20, 3)), object_obb
    )
    pose = np.eye(4)
    pose[:3, :3] = Rotation.from_euler("y", 90.0, degrees=True).as_matrix()
    pose[:3, 3] = [0.1, 0.2, 0.8]
    api._plan_grasp = lambda *args: (
        np.repeat(pose[None], 20, axis=0),
        np.linspace(1.0, 0.8, 20),
    )
    calls = []
    api.motion_planner = SimpleNamespace(
        check_pose_ik=lambda *args, **kwargs: calls.append(1) or len(calls) == 13,
        last_ik_screen_diagnostics={"ik_success": False},
    )

    pregrasps, grasps = api.sample_grasp_pose("apple", graspnet_top_k=1)

    # Thirteen checks locate the first reachable GraspNet proposal, followed
    # by fourteen checks which reject every known-infeasible geometric pose.
    assert len(calls) == 27
    assert len(pregrasps) == len(grasps) == 1


def test_sample_grasp_pose_uses_project_fallback_and_score_failure():
    camera = {
        "images": {
            "rgb": np.zeros((4, 4, 3), dtype=np.uint8),
            "depth": np.ones((4, 4, 1), dtype=np.float32),
        },
        "intrinsics": np.eye(3),
        "pose_mat": np.eye(4),
    }
    api = _api_without_service_clients(
        SimpleNamespace(
            get_camera_observation=lambda name: camera,
            save_grasp_debug=lambda *args, **kwargs: None,
        )
    )
    api._filtered_object_geometry = lambda camera, mask: (
        np.zeros((20, 3)),
        SimpleNamespace(center=np.array([0.1, 0.2, 0.3])),
    )
    api.segment_sam3_text_prompt = lambda rgb, name: [
        {"mask": np.ones((4, 4), dtype=bool), "score": 0.9}
    ]
    api._plan_grasp = lambda *args: (np.empty((0, 4, 4)), np.empty(0))

    pregrasps, grasps = api.sample_grasp_pose("apple")
    assert len(pregrasps) == len(grasps) == 14

    api.segment_sam3_text_prompt = lambda rgb, name: [
        {"mask": np.ones((4, 4), dtype=bool), "score": 0.09}
    ]
    assert api.sample_grasp_pose("apple") == (None, None)


def test_contact_graspnet_call_uses_project_sampling_parameters():
    api = _api_without_service_clients(SimpleNamespace())
    calls = []

    def planner(*args, **kwargs):
        calls.append((args, kwargs))
        return np.empty((0, 4, 4)), np.empty(0), np.empty((0, 3))

    api.grasp_net_plan_fn = planner
    api._plan_grasp(np.ones((2, 2)), np.eye(3), np.ones((2, 2)))

    assert len(calls[0][0]) == 4
    assert calls[0][0][3] == 1
    assert calls[0][1] == {}


def test_api_groups_only_expose_their_task_selected_capabilities():
    registry = create_default_registry()
    source = PROJECT_ROOT / "robolab/tasks/apple_plate.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    task = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ApplePlateTask"
    )
    selected = next(
        ast.literal_eval(node.value)
        for node in task.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "agent_tools"
            for target in node.targets
        )
    )
    apple_plate_names = {
        registry.definition(tool_id).spec.public_name
        for tool_id in selected
    }
    assert len(apple_plate_names) == 30
    assert apple_plate_names == {
        registry.definition(tool_id).spec.public_name for tool_id in registry.ids
    }


def test_get_sam3_mask_returns_project_contract_pixel_count():
    rgb = np.zeros((3, 4, 3), dtype=np.uint8)
    env = SimpleNamespace(
        get_camera_observation=lambda name: {"images": {"rgb": rgb}}
    )
    api = _api_without_service_clients(env)
    expected = np.zeros((3, 4), dtype=bool)
    expected[1, 2] = True
    api.segment_sam3_text_prompt = lambda image, name: [
        {"mask": expected, "score": 0.9}
    ]

    result = api.get_sam3_mask("apple")

    assert result == 1
    assert np.isscalar(result)


def test_get_sam3_mask_raises_on_missing_detection():
    env = SimpleNamespace(
        get_camera_observation=lambda name: {
            "images": {"rgb": np.zeros((2, 2, 3), dtype=np.uint8)}
        }
    )
    api = _api_without_service_clients(env)
    api.segment_sam3_text_prompt = lambda image, name: []
    with pytest.raises(ValueError, match="No sam3 detections"):
        api.get_sam3_mask("missing")


def test_navigation_pose_uses_project_point_cloud_contract():
    import inspect

    from robolab.agent_tools.tools.navigation import (
        _nearest_point_cloud_docking_pose,
        get_navigation_pose,
    )

    parameters = inspect.signature(_nearest_point_cloud_docking_pose).parameters
    assert parameters["resolution"].default == pytest.approx(0.02)
    assert parameters["max_search_distance"].default == pytest.approx(0.8)
    table_points = np.array(
        [
            [-0.5, -0.5, 0.8],
            [0.5, -0.5, 0.8],
            [0.5, 0.5, 0.8],
            [-0.5, 0.5, 0.8],
        ]
    )
    object_points = np.array(
        [
            [0.35, 0.05, 0.85],
            [0.36, 0.06, 0.86],
            [0.34, 0.04, 0.84],
        ]
    )

    x, y, yaw = get_navigation_pose(None, table_points, object_points)

    assert x > 0.5
    assert abs(y - 0.05) < 0.1
    assert abs(np.arctan2(np.sin(yaw - np.pi), np.cos(yaw - np.pi))) < 0.2

    with pytest.raises(IndexError, match="too many indices"):
        get_navigation_pose(None, np.array([0.0, 0.0, 0.8]), object_points)


def test_docking_pose_rejects_candidates_occupied_in_full_navigation_map():
    from robolab.agent_tools.tools.navigation import (
        _nearest_point_cloud_docking_pose,
    )

    footprint = SimpleNamespace(
        radius=0.0,
        collides=lambda _grid, _pose: False,
    )
    calls = []

    def full_map_pose_is_free(pose):
        calls.append(pose)
        return len(calls) >= 2

    base_xy, _ = _nearest_point_cloud_docking_pose(
        np.array(
            [
                [-0.5, -0.5],
                [0.5, -0.5],
                [0.5, 0.5],
                [-0.5, 0.5],
            ]
        ),
        np.array([0.5, 0.0]),
        np.array([1.0, 0.0]),
        np.array([0.35, 0.0]),
        footprint,
        full_map_pose_is_free=full_map_pose_is_free,
    )

    assert len(calls) == 2
    np.testing.assert_allclose(base_xy, [0.52, 0.0])


def test_target_radial_docking_prefers_current_side_and_then_cardinal_sides():
    from robolab.agent_tools.tools.navigation import _target_radial_docking_pose

    calls = []

    def reachable(pose):
        calls.append(pose)
        # Reject the current-side ray, accept the next (left) ray.
        return len(calls) == 2

    base_xy, yaw = _target_radial_docking_pose(
        np.array([1.0, 2.0]),
        np.array([2.0, 2.0]),
        reachable,
        minimum_radius=0.30,
        max_search_distance=0.30,
    )

    np.testing.assert_allclose(base_xy, [1.0, 2.30])
    assert yaw == pytest.approx(-np.pi / 2.0)
    assert len(calls) == 2


def test_navigation_pose_uses_radial_fallback_for_concave_support(monkeypatch):
    import robolab.agent_tools.tools.navigation as navigation_tools

    calls = []
    ctx = SimpleNamespace(
        navigation=SimpleNamespace(
            get_robot_position=lambda: (
                np.array([0.0, -1.0, 0.0]),
                np.array([0.0, 0.0, 0.0, 1.0]),
                0.0,
            ),
            navigation_pose_is_reachable=lambda pose, **kwargs: calls.append(
                (pose, kwargs)
            )
            or True,
            remember_navigation_pose_footprint=lambda pose: None,
        ),
        runtime=None,
    )
    monkeypatch.setattr(
        navigation_tools,
        "_current_lift2_body_footprint",
        lambda _ctx, **_kwargs: SimpleNamespace(radius=0.4),
    )
    monkeypatch.setattr(
        navigation_tools,
        "_nearest_point_cloud_docking_pose",
        lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("convex hull blocked")),
    )

    pose = navigation_tools.get_navigation_pose(
        ctx,
        np.array(
            [
                [-0.5, -0.5, 0.8],
                [0.5, -0.5, 0.8],
                [0.5, 0.5, 0.8],
                [-0.5, 0.5, 0.8],
            ]
        ),
        np.array([[0.0, 0.0, 0.85], [0.01, 0.01, 0.86]]),
    )

    assert calls
    assert pose[1] < 0.0
    assert all(kwargs["footprint_scope"] == "body" for _, kwargs in calls)


def test_bound_navigation_pose_always_consults_full_navigation_map(monkeypatch):
    import robolab.agent_tools.tools.navigation as navigation_tools

    footprint = SimpleNamespace(
        radius=0.0,
        collides=lambda _grid, _pose: False,
    )
    calls = []
    ctx = SimpleNamespace(
        navigation=SimpleNamespace(
            navigation_pose_is_reachable=lambda pose, **kwargs: calls.append(
                (pose, kwargs)
            )
            or True,
        ),
        runtime=None,
    )
    monkeypatch.setattr(
        navigation_tools,
        "_current_lift2_body_footprint",
        lambda _ctx, **_kwargs: footprint,
    )

    navigation_tools.get_navigation_pose(
        ctx,
        np.array(
            [
                [-0.5, -0.5, 0.8],
                [0.5, -0.5, 0.8],
                [0.5, 0.5, 0.8],
                [-0.5, 0.5, 0.8],
            ]
        ),
        np.array([[0.35, 0.0, 0.85], [0.36, 0.01, 0.86]]),
    )

    assert calls
    assert all(kwargs["footprint_scope"] == "body" for _, kwargs in calls)


def test_bridge_rewrites_lift_action_to_episode_target():
    bridge = object.__new__(RoboLabLift2Env)
    bridge._action = torch.tensor([[0.0, 0.1, 0.2]], dtype=torch.float32)
    bridge._lift_target = 0.45
    bridge.schema = SimpleNamespace(terms={"lift": "lift"})
    bridge._term_slice = lambda name, expected_dim: slice(1, 2)

    bridge._hold_fixed_lift()

    assert bridge._action[0, 1].item() == pytest.approx(0.45)


def test_bridge_lift_target_uses_task_config_not_measured_reset_position():
    bridge = object.__new__(RoboLabLift2Env)
    bridge.env_cfg = SimpleNamespace(
        robot_profile=SimpleNamespace(initial_joint_positions={"joint4": 0.45}),
        scene=SimpleNamespace(
            robot=SimpleNamespace(
                init_state=SimpleNamespace(joint_pos={"joint4": 0.46})
            )
        ),
    )
    bridge.get_joint4_position = lambda: 0.4517
    bridge._action = torch.tensor([[0.0, 0.4517, 0.0]], dtype=torch.float32)
    bridge._lift_target = bridge._configured_lift_target()
    bridge.schema = SimpleNamespace(terms={"lift": "lift"})
    bridge._term_slice = lambda name, expected_dim: slice(1, 2)

    bridge._hold_fixed_lift()

    assert bridge.get_joint4_position() == pytest.approx(0.4517)
    assert bridge._lift_target == pytest.approx(0.45)
    assert bridge._action[0, 1].item() == pytest.approx(0.45)


def test_bridge_lift_target_falls_back_to_articulation_initial_state():
    bridge = object.__new__(RoboLabLift2Env)
    bridge.env_cfg = SimpleNamespace(
        robot_profile=SimpleNamespace(initial_joint_positions=None),
        scene=SimpleNamespace(
            robot=SimpleNamespace(
                init_state=SimpleNamespace(joint_pos={"joint4": 0.43})
            )
        ),
    )

    assert bridge._configured_lift_target() == pytest.approx(0.43)


def test_bridge_lift_target_requires_explicit_configuration():
    bridge = object.__new__(RoboLabLift2Env)
    bridge.env_cfg = SimpleNamespace(
        robot_profile=SimpleNamespace(initial_joint_positions={}),
        scene=SimpleNamespace(
            robot=SimpleNamespace(init_state=SimpleNamespace(joint_pos={}))
        ),
    )

    with pytest.raises(ValueError, match="requires an explicit joint4 target"):
        bridge._configured_lift_target()


def test_bridge_step_once_holds_episode_lift_target_on_every_step():
    bridge = object.__new__(RoboLabLift2Env)
    bridge._action = torch.tensor([[0.2, -0.3, 0.8]], dtype=torch.float32)
    bridge._lift_target = 0.45
    bridge.schema = SimpleNamespace(terms={"lift": "lift"})
    bridge._term_slice = lambda name, expected_dim: slice(1, 2)
    stepped_actions = []
    bridge.env = SimpleNamespace(
        step=lambda action: stepped_actions.append(action.clone()) or None
    )
    bridge._update_step_result = lambda result: None

    bridge._step_once()

    assert stepped_actions[0][0, 1].item() == pytest.approx(0.45)


def test_arm_trajectory_executes_planned_joint4_target():
    bridge = object.__new__(RoboLabLift2Env)
    bridge._torch = torch
    bridge._action = torch.zeros((1, 13), dtype=torch.float32)
    bridge._lift_target = 0.45
    bridge._last_terminated = False
    bridge._last_truncated = False
    bridge.env = SimpleNamespace(device="cpu")
    bridge.schema = SimpleNamespace(
        terms={"lift": "lift"}, arm_term=lambda arm: arm
    )
    slices = {"lift": slice(0, 1), "left": slice(1, 7), "right": slice(7, 13)}
    bridge._term_slice = lambda name, expected_dim: slices[name]
    bridge._step_once = lambda: None
    bridge.get_joint_positions = lambda: np.array(
        [0.0, 0.0, 0.0, 0.456, *([0.0] * 16)], dtype=np.float64
    )

    assert not bridge.execute_active_joint_trajectory(
        np.array([[0.42, *([0.0] * 12)]], dtype=np.float64),
        (
            "joint4",
            "left_joint11", "left_joint12", "left_joint13",
            "left_joint14", "left_joint15", "left_joint16",
            "right_joint21", "right_joint22", "right_joint23",
            "right_joint24", "right_joint25", "right_joint26",
        ),
        waypoint_hold_steps=1,
        final_settle_steps=0,
    )
    # The mocked measured state does not track the command, so final tolerance
    # is false, but the commanded lift target is still the trajectory target.
    assert bridge._lift_target == pytest.approx(0.42)
    assert bridge._action[0, 0].item() == pytest.approx(0.42)


@pytest.mark.parametrize(
    ("opening_fraction", "native_command", "expected_steps"),
    [(1.0, 0.0, 32), (0.0, 1.0, 32)],
)
@pytest.mark.parametrize('finger_position', [0.0, 0.02])
def test_bridge_translates_capx_gripper_fraction_to_robolab_binary_action(
    opening_fraction, native_command, expected_steps, finger_position
):
    bridge = object.__new__(RoboLabLift2Env)
    bridge._action = torch.zeros((1, 1), dtype=torch.float32)
    bridge.schema = SimpleNamespace(
        gripper_term=lambda arm_name: f"{arm_name}_gripper"
    )
    bridge._term_slice = lambda name, expected_dim: slice(0, 1)
    bridge._gripper_closed_command = {0: False, 1: False}
    bridge._object_in_hand = {0: None, 1: None}
    bridge._last_terminated = False
    bridge._last_truncated = False
    bridge._gripper_joint_positions = lambda arm: np.array([finger_position, finger_position])
    bridge._detect_grasped_object = lambda arm: None
    stepped_commands = []
    bridge._step_once = lambda: stepped_commands.append(float(bridge._action[0, 0]))

    acknowledged = bridge.command_gripper(arm=0, fraction=opening_fraction)

    if opening_fraction == 0.0:
        # Empty fingers can acknowledge closure; that is not a grasp result.
        assert acknowledged is (finger_position <= 0.002)
        assert bridge.check_object_in_hand(0) is False

    assert len(stepped_commands) == expected_steps
    if opening_fraction == 1.0:
        assert stepped_commands[0] == pytest.approx(0.5)
        assert all(command == pytest.approx(native_command) for command in stepped_commands[1:])
    else:
        assert stepped_commands[0] == pytest.approx(0.5)
        assert all(command == pytest.approx(native_command) for command in stepped_commands[1:])


@pytest.mark.parametrize('responds', [True, False])
def test_bridge_move_lift_updates_real_platform_target_and_waits_for_measurement(responds):
    bridge = object.__new__(RoboLabLift2Env)
    bridge._action = torch.zeros((1, 3), dtype=torch.float32)
    bridge._lift_target = 0.45
    bridge._last_terminated = False
    bridge._last_truncated = False
    bridge.schema = SimpleNamespace(terms={"lift": "lift"})
    bridge._term_slice = lambda name, expected_dim: slice(1, 2)
    measured = [0.45]
    robot = SimpleNamespace(
        joint_names=["joint1", "joint4"],
        data=SimpleNamespace(
            soft_joint_pos_limits=torch.tensor(
                [[[0.0, 1.0], [0.30, 0.70]]], dtype=torch.float32
            )
        ),
    )
    bridge.env = SimpleNamespace(scene={"robot": robot})
    bridge.get_joint_positions = lambda: np.array(
        [0.0, 0.0, 0.0, measured[0], *([0.0] * 16)], dtype=np.float64
    )

    def step_once():
        if responds:
            measured[0] = float(bridge._action[0, 1])

    bridge._step_once = step_once

    assert bridge.move_lift(0.60, max_steps=2) is responds
    assert bridge._lift_target == pytest.approx(0.60)
    assert bridge._action[0, 1].item() == pytest.approx(0.60)
    assert measured[0] == pytest.approx(0.60 if responds else 0.45)
    assert bridge.last_lift_diagnostics['executed_steps'] == (1 if responds else 2)


def test_bridge_move_lift_rejects_target_outside_joint4_limits():
    bridge = object.__new__(RoboLabLift2Env)
    bridge._action = torch.zeros((1, 3), dtype=torch.float32)
    bridge.schema = SimpleNamespace(terms={"lift": "lift"})
    bridge.env = SimpleNamespace(
        scene={
            "robot": SimpleNamespace(
                joint_names=["joint4"],
                data=SimpleNamespace(
                    soft_joint_pos_limits=torch.tensor(
                        [[[0.30, 0.70]]], dtype=torch.float32
                    )
                ),
            )
        }
    )

    with pytest.raises(ValueError, match="outside joint4 limits"):
        bridge.move_lift(0.80)


def test_bridge_waypoint_navigation_reaches_goal_with_bounded_commands():
    bridge = object.__new__(RoboLabLift2Env)
    bridge._torch = torch
    bridge._action = torch.zeros((1, 3), dtype=torch.float32)
    bridge._last_terminated = False
    bridge._last_truncated = False
    bridge.schema = SimpleNamespace(terms={"base": "base"})
    bridge._term_slice = lambda name, expected_dim: slice(0, 3)
    bridge.env = SimpleNamespace(device="cpu")
    state = np.array([0.0, 0.0, 0.0], dtype=np.float64)
    commands = []
    bridge.get_base_pose_world = lambda: (
        np.array([state[0], state[1], 0.0]),
        np.array([1.0, 0.0, 0.0, 0.0]),
        float(state[2]),
    )

    def step_once():
        command = bridge._action[0].numpy().astype(np.float64)
        commands.append(command.copy())
        cosine, sine = np.cos(state[2]), np.sin(state[2])
        velocity_world = np.array(
            [
                cosine * command[0] - sine * command[1],
                sine * command[0] + cosine * command[1],
            ]
        )
        state[:2] += 0.1 * velocity_world
        state[2] += 0.1 * command[2]

    bridge._step_once = step_once

    assert bridge._track_base_pose_waypoint(
        (0.30, 0.10, 0.40), max_steps=200
    )
    assert np.linalg.norm(state[:2] - np.array([0.30, 0.10])) < 0.03
    yaw_error = np.arctan2(np.sin(0.40 - state[2]), np.cos(0.40 - state[2]))
    assert abs(yaw_error) < 0.04
    assert max(abs(command[2]) for command in commands) <= 0.8


def test_bridge_missing_named_camera_fails_instead_of_using_another_camera():
    bridge = object.__new__(RoboLabLift2Env)
    bridge.env = SimpleNamespace(
        scene=SimpleNamespace(sensors={"head_camera": object()})
    )

    with pytest.raises(RuntimeError, match="right_wrist_camera"):
        bridge._camera("right_wrist_camera")


def test_get_env_observation_keeps_project_rgb_depth_tool_semantics():
    camera = {
        "images": {
            "rgb": np.zeros((3, 4, 3), dtype=np.uint8),
            "depth": np.ones((3, 4, 1), dtype=np.float32),
        }
    }
    requested = []
    env = SimpleNamespace(
        get_camera_observation=lambda name: requested.append(name) or camera
    )
    api = _api_without_service_clients(env)

    rgb, depth = api.get_env_observation()

    assert requested == ["head_camera"]
    assert rgb.shape == (3, 4, 3)
    assert depth.shape == (3, 4)


def test_get_env_observation_clamps_positive_infinity():
    depth = np.array([[[1.0], [np.inf]], [[2.5], [np.nan]]], dtype=np.float32)
    camera = {
        "images": {
            "rgb": np.zeros((2, 2, 4), dtype=np.uint8),
            "depth": depth,
        }
    }
    api = _api_without_service_clients(
        SimpleNamespace(get_camera_observation=lambda name: camera)
    )

    rgb, result = api.get_env_observation()

    assert rgb.shape == (2, 2, 3)
    assert result.dtype == np.float32
    assert result[0, 1] == pytest.approx(2.5)
    assert np.isnan(result[1, 1])


def test_get_object_pose_matches_project_threshold_and_obb_contract():
    camera = {"images": {"rgb": np.zeros((2, 2, 3), dtype=np.uint8)}}
    api = _api_without_service_clients(
        SimpleNamespace(get_camera_observation=lambda name: camera)
    )
    api.segment_sam3_text_prompt = lambda rgb, name: []
    with pytest.raises(ValueError, match='No sam3 detections'):
        api.get_object_pose('apple')
    with pytest.raises(ValueError, match='No sam3 detections'):
        api.sample_grasp_pose('apple')
    mask = np.ones((2, 2), dtype=bool)
    api.segment_sam3_text_prompt = lambda rgb, name: [
        {"mask": mask, "score": 0.09}
    ]
    assert api.get_object_pose("apple") == (None, None, None, None, None)
    assert api.sample_grasp_pose('apple') == (None, None)

    obb = SimpleNamespace(
        center=np.array([0.1, 0.2, 0.3]),
        R=np.eye(3),
        extent=np.array([0.2, 0.1, 0.05]),
    )
    points = np.arange(60, dtype=np.float64).reshape(20, 3)
    api._filtered_object_geometry = lambda camera, selected: (points, obb)
    lowered = api.get_object_pose("apple", min_score=0.08)
    np.testing.assert_allclose(lowered[0], obb.center)
    with pytest.raises(ValueError, match="min_score"):
        api.get_object_pose("apple", min_score=0.01)

    api.segment_sam3_text_prompt = lambda rgb, name: [
        {"mask": mask, "score": 0.9}
    ]

    position, quaternion, extent, result_points, result_obb = api.get_object_pose(
        "apple", return_bbox_extent=True
    )
    np.testing.assert_allclose(position, obb.center)
    np.testing.assert_allclose(quaternion, [1.0, 0.0, 0.0, 0.0])
    np.testing.assert_allclose(extent, obb.extent)
    np.testing.assert_array_equal(result_points, points)
    assert result_obb is obb


def test_mobile_joint_position_schema_declares_real_base_term():
    source_path = PROJECT_ROOT / "robolab" / "robots" / "lift2.py"
    tree = ast.parse(source_path.read_text())
    assignments = {
        target.id: node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    call = assignments["LIFT2_MOBILE_DUAL_ARM_JOINT_POSITION_SCHEMA"]
    keywords = {keyword.arg: keyword.value for keyword in call.keywords}

    assert ast.literal_eval(keywords["has_base"]) is True
    terms = ast.literal_eval(keywords["terms"])
    assert terms["base"] == "base_xyyaw"
    assert terms["left_arm"] == "left_arm"
    assert terms["right_arm"] == "right_arm"


def test_complete_joint_state_has_stable_20d_order_and_joint4_index_3():
    bridge = object.__new__(RoboLabLift2Env)
    values = {name: float(index) for index, name in enumerate(FULL_JOINT_NAMES)}
    bridge._robot_joint_configuration = lambda: values

    result = bridge.get_joint_positions()

    assert result.shape == (20,)
    assert FULL_JOINT_NAMES[3] == "joint4"
    np.testing.assert_array_equal(result, np.arange(20, dtype=np.float64))


def test_public_pose_apis_use_xyzw_while_solve_ik_uses_wxyz():
    wxyz = np.array([0.5, 0.5, -0.5, 0.5])
    forwarded = {}
    env = SimpleNamespace(
        get_tcp_pose_world=lambda arm: (np.array([1.0, 2.0, 3.0]), wxyz),
        get_tcp_pose_base=lambda arm: (np.array([0.1, 0.2, 0.3]), wxyz),
        get_base_pose_world=lambda: (np.zeros(3), wxyz, 0.4),
        solve_lift2_ik_world=lambda position, quaternion, **kwargs: forwarded.update(
            position=np.asarray(position), quaternion=np.asarray(quaternion), **kwargs
        )
        or np.arange(20, dtype=np.float64),
    )
    api = _api_without_service_clients(env)

    _, eef_xyzw = api.get_current_eef_pose(0)
    relative_position, relative_xyzw = api.get_robot_relative_eef_pose(0)
    _, base_xyzw, yaw = api.get_robot_position()
    target = api.solve_ik(
        np.array([0.4, 0.5, 0.6]),
        wxyz,
        arm=1,
        offset_translation=np.array([0.01, 0.02, 0.03]),
    )

    np.testing.assert_allclose(eef_xyzw, [0.5, -0.5, 0.5, 0.5])
    np.testing.assert_allclose(relative_position, [0.1, 0.2, 0.3])
    np.testing.assert_allclose(relative_xyzw, eef_xyzw)
    np.testing.assert_allclose(base_xyzw, eef_xyzw)
    assert np.asarray(yaw).shape == ()
    np.testing.assert_allclose(forwarded["quaternion"], wxyz)
    np.testing.assert_allclose(forwarded["offset_translation"], [0.01, 0.02, 0.03])
    assert forwarded["arm"] == 1
    assert target.shape == (20,)


def test_move_hand_accepts_xyzw_and_delegates_only_to_curobo():
    env = SimpleNamespace()
    api = _api_without_service_clients(env)
    calls = {}
    api.motion_planner = SimpleNamespace(
        plan_and_execute=lambda target, arm, allow_lift: calls.update(
            target=target, arm=arm, allow_lift=allow_lift
        )
        or True
    )
    target = (
        np.array([0.2, 0.3, 0.4]),
        np.array([0.1, 0.2, 0.3, 0.9]),
    )

    success = api.move_hand(target, arm=1)

    assert success
    assert calls["target"] is target
    assert calls["arm"] == 1
    assert calls["allow_lift"] is True


def test_check_object_in_hand_requires_close_and_fresh_any_finger_contact():
    bridge = object.__new__(RoboLabLift2Env)
    bridge._gripper_closed_command = {0: False, 1: False}
    bridge._object_in_hand = {0: None, 1: None}
    bridge.env_cfg = SimpleNamespace(
        contact_object_list=["model_apple_01", "model_plate"]
    )
    force_matrix = np.zeros((1, 2, 2, 3), dtype=np.float32)
    sensor = SimpleNamespace(data=SimpleNamespace(force_matrix_w=force_matrix))
    bridge.env = SimpleNamespace(
        scene=SimpleNamespace(
            sensors={"left_gripper__all_objs": sensor}
        )
    )

    assert not bridge.check_object_in_hand(0)
    bridge._gripper_closed_command[0] = True
    force_matrix[0, 0, 0, 0] = 1.0
    assert bridge.check_object_in_hand(0)
    force_matrix[0, 1, 0, 0] = 1.0
    assert bridge.check_object_in_hand(0)
    assert bridge._object_in_hand[0] == "model_apple_01"
    force_matrix[:] = 0.0
    assert not bridge.check_object_in_hand(0)
    assert bridge._object_in_hand[0] is None
    bridge._gripper_closed_command[0] = False
    assert not bridge.check_object_in_hand(0)


def test_move_to_joint_positions_rejects_direct_base_joint_changes():
    bridge = object.__new__(RoboLabLift2Env)
    bridge._action = torch.zeros((1, 20), dtype=torch.float32)
    bridge.get_joint_positions = lambda: np.zeros(20, dtype=np.float64)
    target = np.zeros(20, dtype=np.float64)
    target[0] = 0.1

    with pytest.raises(ValueError, match="navigate_to_pose"):
        bridge.move_to_joint_positions(target)


def test_move_to_joint_positions_accepts_direct_joint4_changes():
    bridge = object.__new__(RoboLabLift2Env)
    bridge._torch = torch
    bridge._kinematics = SimpleNamespace(lift_limits=(0.0, 0.46))
    bridge._action = torch.zeros((1, 15), dtype=torch.float32)
    bridge._action[0, 13] = 1.0
    bridge._action[0, 14] = 0.0
    bridge._last_terminated = False
    bridge._last_truncated = False
    bridge.env = SimpleNamespace(device="cpu")
    bridge.schema = SimpleNamespace(
        terms={"lift": "lift"},
        arm_term=lambda arm: arm,
        gripper_term=lambda arm: f"{arm}_gripper",
    )
    slices = {
        "lift": slice(0, 1), "left": slice(1, 7), "right": slice(7, 13),
        "left_gripper": slice(13, 14), "right_gripper": slice(14, 15),
    }
    bridge._term_slice = lambda name, expected_dim: slices[name]
    bridge._gripper_closed_command = {0: False, 1: False}
    bridge._object_in_hand = {0: None, 1: None}
    bridge._detect_grasped_object = lambda arm: None
    bridge._step_once = lambda: None
    bridge._settle_robot = lambda: None
    bridge.get_joint_positions = lambda: np.zeros(20, dtype=np.float64)
    target = np.zeros(20, dtype=np.float64)
    target[3] = 0.1
    target[16:20] = (0.04, 0.04, 0.0, 0.0)

    assert not bridge.move_to_joint_positions(target, max_steps=1, settle_steps=1)
    assert bridge._lift_target == pytest.approx(0.1)
    assert bridge._action[0, 13].item() == pytest.approx(1.0)
    assert bridge._action[0, 14].item() == pytest.approx(0.0)
    assert bridge._gripper_closed_command == {0: False, 1: False}

    target[3] = float(np.float32(0.46))
    assert not bridge.move_to_joint_positions(target, max_steps=1, settle_steps=1)
    assert bridge._lift_target == pytest.approx(0.46)

    # A closed gripper must not trigger implicit ownership reads in a motion loop.
    bridge._gripper_closed_command[0] = True
    def unexpected_contact(arm):
        raise AssertionError("ordinary joint motion queried contact")
    bridge._detect_grasped_object = unexpected_contact
    assert not bridge.move_to_joint_positions(target, max_steps=1, settle_steps=1)
    assert bridge._object_in_hand[0] is None

    target[3] = 0.461
    with pytest.raises(ValueError, match="joint4 target must be within"):
        bridge.move_to_joint_positions(target, max_steps=1, settle_steps=1)


def test_grasp_object_executes_one_explicit_pregrasp_then_grasp_pair():
    events = []
    env = SimpleNamespace(_settle_robot=lambda steps=5: events.append("settle"))
    api = _api_without_service_clients(env)
    api.open_gripper = lambda arm: events.append(("open", arm))
    api.close_gripper = lambda arm: events.append(("close", arm))
    api._postgrasp_lift = lambda arm: events.append(("lift", arm)) or True
    api.move_hand = lambda target, arm, allow_lift: events.append(
        ("move_hand", arm, allow_lift)
    ) or True
    ik_calls = []

    def solve(position, quaternion, arm, offset_translation, include_lift):
        ik_calls.append(
            (
                np.asarray(position).copy(),
                np.asarray(quaternion).copy(),
                arm,
                np.asarray(offset_translation).copy(),
                include_lift,
            )
        )
        return np.full(20, len(ik_calls), dtype=np.float64)

    api.solve_ik = solve
    api.move_to_joint_positions = (
        lambda joints, max_steps, settle_steps: events.append(
            ("move", float(joints[0]), max_steps, settle_steps)
        )
        or True
    )
    pregrasp = (np.array([0.1, 0.1, 0.9]), np.array([0.0, 0.0, 0.0, 1.0]))
    grasp = (np.array([0.1, 0.1, 0.8]), np.array([0.0, 0.0, 0.0, 1.0]))

    invalid_result = api.grasp_object(None, grasp, "apple")
    assert invalid_result["success"] is False
    assert invalid_result["failure_code"] == "INVALID_GRASP_POSE"
    assert events == []

    invalid_pair = api.grasp_object([pregrasp], [grasp], "apple", arm=0)
    assert invalid_pair["success"] is False
    assert invalid_pair["failure_phase"] == "input_validation"
    assert invalid_pair["failure_code"] == "INVALID_GRASP_POSE"
    assert invalid_pair["exception_type"] == "ValueError"

    result = api.grasp_object(pregrasp, grasp, "apple", arm=0)

    assert result["success"] is False
    assert result["postgrasp_lift_reached"] is True
    assert len(ik_calls) == 1
    np.testing.assert_allclose(ik_calls[0][0], grasp[0])
    np.testing.assert_array_equal(ik_calls[0][3], [0.0, 0.0, 0.0])
    assert ik_calls[0][4] is False
    assert events == [
        ("open", 0),
        ("move_hand", 0, True),
        "settle",
        ("move", 1.0, 200, 5),
        "settle",
        ("close", 0),
        ("lift", 0),
        "settle",
    ]


def test_save_current_observation_writes_project_rgb_artifacts(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("LYT_OUTPUT_DIR", str(tmp_path))
    monkeypatch.delenv("ROBOLAB_PUBLIC_OUTPUT_DIR", raising=False)
    bridge = object.__new__(RoboLabLift2Env)
    bridge.output_dir = str(tmp_path)
    colors = {
        "head_camera": np.full((3, 4, 3), 10, dtype=np.uint8),
        "over_shoulder_left_camera": np.full((3, 4, 3), 20, dtype=np.uint8),
    }
    bridge._camera_observation = lambda name: {
        "images": {"rgb": colors[name]}
    }
    bridge.get_camera_observation = bridge._camera_observation

    result = bridge.save_current_observation("before grasp")

    assert result is None
    assert (tmp_path / "public/observations/before_grasp_rgb.png").is_file()
    assert (tmp_path / "observations/before_grasp_external_rgb.png").is_file()


def test_save_current_observation_and_render_work_without_external_camera(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("LYT_OUTPUT_DIR", str(tmp_path))
    monkeypatch.delenv("ROBOLAB_PUBLIC_OUTPUT_DIR", raising=False)
    bridge = object.__new__(RoboLabLift2Env)
    bridge.output_dir = str(tmp_path)
    bridge._primary_camera_name = "head_camera"
    bridge.evaluation_mode = "fast"
    head = np.full((3, 4, 3), 10, dtype=np.uint8)
    requested = []

    def camera_observation(name):
        requested.append(name)
        if name != "head_camera":
            raise RuntimeError(f"camera {name} is not enabled")
        return {"images": {"rgb": head}}

    bridge._camera_observation = camera_observation
    bridge.get_camera_observation = camera_observation

    assert bridge.save_current_observation("fast mode") is None
    assert bridge.render() is head
    output_dir = tmp_path / "public/observations"
    assert (output_dir / "fast_mode_rgb.png").is_file()
    assert not (output_dir / "fast_mode_external_rgb.png").exists()
    assert requested == ["head_camera", "head_camera"]


def test_full_camera_video_mapping_and_project_write_suffixes(tmp_path, monkeypatch):
    monkeypatch.delenv('ROBOLAB_PUBLIC_OUTPUT_DIR', raising=False)
    bridge = object.__new__(RoboLabLift2Env)
    bridge._video_frame_buffers = {
        "rgb": [],
        "ego": [],
        "left_wrist": [],
        "right_wrist": [],
        "external_ego": [],
    }
    bridge._frame_buffer = bridge._video_frame_buffers["rgb"]
    camera_values = {
        "over_shoulder_left_camera": 1,
        "egocentric_mirrored_camera": 5,
        "head_camera": 2,
        "left_wrist_camera": 3,
        "right_wrist_camera": 4,
    }
    bridge._camera_rgb = lambda name: np.full(
        (2, 3, 3), camera_values[name], dtype=np.uint8
    )
    bridge._record_frame()

    frames = bridge.get_video_frames_by_camera()

    assert set(frames) == {
        "rgb",
        "external_ego",
        "ego",
        "left_wrist",
        "right_wrist",
    }
    assert int(frames["rgb"][0][0, 0, 0]) == 1
    assert int(frames["ego"][0][0, 0, 0]) == 2
    assert int(frames["left_wrist"][0][0, 0, 0]) == 3
    assert int(frames["right_wrist"][0][0, 0, 0]) == 4
    assert int(frames["external_ego"][0][0, 0, 0]) == 5

    env = SimpleNamespace(
        output_dir=tmp_path,
        get_video_frames_by_camera=lambda clear=False: frames,
    )
    api = _api_without_service_clients(env)
    writes = []

    class Writer:
        def __init__(self, path):
            self.path = Path(path)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def append_data(self, image):
            writes.append((int(image[0, 0, 0]), self.path))

    monkeypatch.setattr(
        "robolab.core.capabilities.lift2.imageio.get_writer",
        lambda path, **kwargs: Writer(path),
    )

    api.write_video("attempt")

    assert writes == [
        (1, tmp_path / "operator_videos/video_attempt.mp4"),
        (2, tmp_path / "public/video_attempt_ego.mp4"),
        (3, tmp_path / "public/video_attempt_left_wrist.mp4"),
        (4, tmp_path / "public/video_attempt_right_wrist.mp4"),
        (5, tmp_path / "operator_videos/video_attempt_external_ego.mp4"),
    ]


def test_public_signatures_match_project_contract_defaults():
    assert tuple(inspect.signature(Lift2ControlApi.sample_grasp_pose).parameters) == (
        "self",
        "object_name",
        "pregrasp_distance_m",
        "graspnet_top_k",
        "grasp_depth_adjustment_m",
    )
    assert "retreat_distance" not in inspect.signature(
        Lift2ControlApi.sample_grasp_pose
    ).parameters
    assert tuple(inspect.signature(Lift2ControlApi.lift_arm).parameters) == (
        "self",
        "arm",
    )
    solve_parameters = inspect.signature(Lift2ControlApi.solve_ik).parameters
    assert tuple(solve_parameters) == (
        "self",
        "position",
        "quaternion_wxyz",
        "arm",
        "offset_translation",
        "include_lift",
    )
    np.testing.assert_allclose(
        solve_parameters["offset_translation"].default, [0.0, 0.0, 0.0]
    )
    move_parameters = inspect.signature(
        Lift2ControlApi.move_to_joint_positions
    ).parameters
    assert move_parameters["max_steps"].default == 20
    assert move_parameters["settle_steps"].default == 10
    assert tuple(inspect.signature(Lift2ControlApi.move_hand).parameters) == (
        "self",
        "target_pose",
        "arm",
        "allow_lift",
    )
    names = {
        item["public_name"] for item in create_default_registry().manifest()
    }
    assert "get_lift_position" not in names


def test_sam3_prompt_apis_save_debug_masks_only_when_enabled():
    saved = []
    env = SimpleNamespace(
        viser_debug=True,
        save_sam3_debug_images=lambda rgb, overlay: saved.append(
            (np.asarray(rgb), np.asarray(overlay))
        )
        or {"rgb": "raw.png", "overlay": "overlay.png"},
    )
    api = _api_without_service_clients(env)
    best_mask = np.zeros((3, 4), dtype=bool)
    best_mask[1, 2] = True
    low_score_mask = np.zeros((3, 4), dtype=bool)
    low_score_mask[0, 0] = True
    api.sam3_seg_fn = lambda rgb, text_prompt: [
        {"mask": best_mask, "score": 0.9},
        {"mask": low_score_mask, "score": 0.08},
    ]
    api.sam3_point_prompt_fn = lambda image, coords: [
        {"mask": best_mask, "score": 0.8}
    ]
    rgb = np.zeros((3, 4, 3), dtype=np.uint8)

    assert api.segment_sam3_text_prompt(rgb, "apple")[0]["score"] == 0.9
    assert api.segment_sam3_point_prompt(rgb, (2, 1))[0]["score"] == 0.8
    assert len(saved) == 2
    np.testing.assert_array_equal(saved[0][0], rgb)
    assert saved[0][1][0, 0, 0] > saved[0][1][0, 0, 2]
    assert saved[0][1][1, 2, 2] > saved[0][1][1, 2, 0]

    saved.clear()
    api = _api_without_service_clients(
        SimpleNamespace(
            save_sam3_debug_images=lambda raw, overlay: saved.append(
                (np.asarray(raw), np.asarray(overlay))
            )
        )
    )
    api.sam3_seg_fn = lambda image, text_prompt: [
        {"mask": best_mask, "score": 0.9}
    ]

    assert api.segment_sam3_text_prompt(rgb, "apple")[0]["score"] == 0.9
    assert saved == []


def test_open_close_and_lift_arm_uses_cartesian_curobo_lift():
    gripper_calls = []
    env = SimpleNamespace(
        command_gripper=lambda arm, fraction, max_steps: gripper_calls.append(
            (arm, fraction, max_steps)
        )
    )
    api = _api_without_service_clients(env)
    lift_calls = []
    api._postgrasp_lift = lambda arm: lift_calls.append(arm) or True

    assert api.open_gripper(1) is None
    assert api.close_gripper(0) is False
    assert api.lift_arm(1) is True

    assert gripper_calls == [(1, 1.0, 32), (0, 0.0, 32)]
    assert lift_calls == [1]


def test_runtime_facade_forwards_grasp_retention_without_silent_fallback():
    calls = []
    backend = SimpleNamespace(
        establish_grasp_retention=lambda arm, name: calls.append(
            ("retain", arm, name)
        ) or {"object_name": name},
        release_grasp_retention=lambda arm: calls.append(("release", arm)) or True,
    )
    runtime = Lift2RuntimeFacade(backend)

    assert runtime.establish_grasp_retention(0, "can") == {"object_name": "can"}
    assert runtime.release_grasp_retention(0) is True
    assert calls == [("retain", 0, "can"), ("release", 0)]


def test_find_object_base_rotate_uses_symmetric_headings_and_project_threshold():
    camera = {"images": {"rgb": np.zeros((2, 2, 3), dtype=np.uint8)}}
    state = {"yaw": 0.2, "detections": 0}
    trajectories = []
    trajectory_options = []

    def execute_trajectory(trajectory, **kwargs):
        trajectories.append(np.asarray(trajectory))
        trajectory_options.append(kwargs)
        state["yaw"] = trajectory[-1][2]
        return True

    api = _api_without_service_clients(
        SimpleNamespace(
            get_camera_observation=lambda name: camera,
            execute_base_pose_trajectory=execute_trajectory,
        )
    )
    api.get_robot_position = lambda: (
        np.array([1.0, 2.0, 0.0]),
        np.array([0.0, 0.0, 0.0, 1.0]),
        np.asarray(state["yaw"]),
    )

    def detect(rgb, name):
        state["detections"] += 1
        score = 0.1 if state["detections"] == 1 else 0.11
        return [{"mask": np.ones((2, 2), dtype=bool), "score": score}]

    api.segment_sam3_text_prompt = detect

    assert api.find_object_base_rotate("apple")
    assert len(trajectories) == 1
    assert np.allclose(
        trajectories[0],
        [[1.0, 2.0, 0.2], [1.0, 2.0, 0.2 + np.deg2rad(72.0)]],
    )
    assert trajectory_options == [
        {
            "rotation_angular_speed": 1.2,
            "tracking_max_steps": 28,
            "position_tolerance": 0.03,
            "yaw_tolerance": np.deg2rad(8.0),
        }
    ]


def test_navigate_to_pose_uses_nearby_cross_candidates():
    goals = []
    state = np.array([1.0, 2.0, 0.4], dtype=np.float64)

    def navigate(goal, **kwargs):
        goals.append(np.asarray(goal, dtype=np.float64))
        reached = len(goals) == 3
        if reached:
            state[:] = np.asarray(goal, dtype=np.float64)
        return {
            "planned": reached,
            "executed": reached,
            "reached": reached,
            "failure_reason": None if reached else "no_path",
            "candidate_index": kwargs["candidate_index"],
        }

    api = _api_without_service_clients(
        SimpleNamespace(navigate_to_pose=navigate)
    )
    api.get_robot_position = lambda: (
        np.array([state[0], state[1], 0.0]),
        np.array([0.0, 0.0, 0.0, 1.0]),
        np.asarray(state[2]),
    )

    result = api.navigate_to_pose(np.array([5.0, 6.0, 1.2]))
    assert not result["success"]
    assert result["alternative_candidate_reached"]
    assert result["candidate_index"] == 2
    assert result["candidate_number"] == 3
    goal = np.array([5.0, 6.0, 1.2])
    forward = np.array([np.cos(goal[2]), np.sin(goal[2])])
    left = np.array([-forward[1], forward[0]])
    np.testing.assert_allclose(
        goals,
        np.array(
            [
                goal,
                [*(goal[:2] + 0.10 * left), goal[2]],
                [*(goal[:2] - 0.10 * left), goal[2]],
            ]
        ),
    )


def test_navigation_fallback_true_does_not_report_original_goal_reached():
    state = np.array([1.0, 2.0, 0.4], dtype=np.float64)

    calls = {"count": 0}

    def navigate(candidate, **kwargs):
        calls["count"] += 1
        reached = calls["count"] == 2
        if reached:
            state[:] = np.asarray(candidate, dtype=np.float64)
        return {
            "planned": reached,
            "executed": reached,
            "reached": reached,
            "failure_reason": None if reached else "no_path",
            "candidate_index": kwargs["candidate_index"],
        }

    api = _api_without_service_clients(
        SimpleNamespace(navigate_to_pose=navigate)
    )
    api.get_robot_position = lambda: (
        np.array([state[0], state[1], 0.0]),
        np.array([0.0, 0.0, 0.0, 1.0]),
        np.asarray(state[2]),
    )

    result = api.navigate_to_pose(np.array([5.0, 6.0, 1.2]))
    assert not result["success"]
    assert result["alternative_candidate_reached"]
    assert result["failure_code"] == "REQUESTED_GOAL_UNREACHED_ALTERNATIVE_REACHED"
    assert result["candidate_index"] == 1
    assert not result["requested_goal_reached"]

    event = api.diagnostic_events_since(0)[-1]
    assert event["phase"] == "navigation_candidate_result"
    assert event["candidate_goal_reached"] is True
    assert event["requested_goal_reached"] is False


def test_navigation_numbers_only_real_internal_movements():
    state = np.array([1.0, 2.0, 0.4], dtype=np.float64)
    calls = []

    def navigate(candidate, **kwargs):
        calls.append(kwargs)
        index = kwargs["candidate_index"]
        reached = index == 2
        if reached:
            state[:] = np.asarray(candidate, dtype=np.float64)
        return {
            "planned": index != 1,
                # Planning failures may advance to later candidates; a
                # partially executed failure must abort rather than trigger a
                # motion to another precomputed nearby candidate.
                "executed": index == 2,
                "execution_steps": 20 if index == 2 else 0,
            "reached": reached,
            "failure_reason": None if reached else "no_path",
            "candidate_index": index,
        }

    api = _api_without_service_clients(SimpleNamespace(navigate_to_pose=navigate))
    api.get_robot_position = lambda: (
        np.array([state[0], state[1], 0.0]),
        np.array([0.0, 0.0, 0.0, 1.0]),
        np.asarray(state[2]),
    )

    result = api.navigate_to_pose(np.array([5.0, 6.0, 1.2]))

    assert not result["success"]
    assert result["alternative_candidate_reached"]
    assert [call["debug_call_number"] for call in calls] == [1, 1, 1]
    assert [call["debug_movement_number"] for call in calls] == [1, 1, 1]


def test_navigation_candidate_five_reports_explicit_zero_motion_alternative():
    start = np.array([1.0, 2.0, 0.4], dtype=np.float64)
    calls = []
    frozen_joints = np.linspace(-0.2, 0.2, len(FULL_JOINT_NAMES))

    def navigate(candidate, **kwargs):
        calls.append((np.asarray(candidate, dtype=np.float64), kwargs))
        is_fifth = kwargs["candidate_index"] == 4
        if is_fifth:
            start[:] = np.asarray(candidate, dtype=np.float64)
        return {
            "planned": is_fifth,
            "executed": False,
            "reached": is_fifth,
            "execution_steps": 0,
            "failure_reason": None if is_fifth else "no_path",
            "candidate_index": kwargs["candidate_index"],
        }

    backend = SimpleNamespace(
        navigate_to_pose=navigate,
        get_joint_positions=lambda: frozen_joints.copy(),
    )
    api = _api_without_service_clients(backend)
    api.get_robot_position = lambda: (
        np.array([start[0], start[1], 0.0]),
        np.array([0.0, 0.0, 0.0, 1.0]),
        np.asarray(start[2]),
    )

    result = api.navigate_to_pose(np.array([5.0, 6.0, 1.2]))

    assert not result["success"]
    assert result["alternative_candidate_reached"]
    assert result["candidate_index"] == 4
    assert result["candidate_number"] == 5
    assert result["candidate_count"] == 5
    np.testing.assert_allclose(result["selected_candidate_pose"], calls[-1][0])
    assert not result["requested_goal_reached"]
    assert not result["movement_performed"]
    assert result["zero_motion_fallback"]
    np.testing.assert_allclose(result["final_pose"], calls[-1][0])
    assert len(result["candidate_attempts"]) == 5
    assert all(
        kwargs["footprint_joint_positions"] is calls[0][1]["footprint_joint_positions"]
        for _, kwargs in calls
    )
    np.testing.assert_allclose(
        calls[0][1]["footprint_joint_positions"], frozen_joints
    )


def test_navigation_all_candidates_unreachable_has_complete_failure_result():
    start = np.array([1.0, 2.0, 0.4], dtype=np.float64)

    def navigate(candidate, **kwargs):
        return {
            "planned": False,
            "executed": False,
            "reached": False,
            "execution_steps": 0,
            "failure_reason": "no_path",
            "candidate_index": kwargs["candidate_index"],
        }

    api = _api_without_service_clients(SimpleNamespace(navigate_to_pose=navigate))
    api.get_robot_position = lambda: (
        np.array([start[0], start[1], 0.0]),
        np.array([0.0, 0.0, 0.0, 1.0]),
        np.asarray(start[2]),
    )

    result = api.navigate_to_pose(np.array([5.0, 6.0, 1.2]))

    assert not result["success"]
    assert result["failure_code"] == "ALL_CANDIDATES_UNREACHABLE"
    assert result["candidate_index"] is None
    assert result["candidate_number"] is None
    assert result["candidate_count"] == 5
    assert result["selected_candidate_pose"] is None
    assert not result["requested_goal_reached"]
    assert not result["movement_performed"]
    assert not result["zero_motion_fallback"]
    np.testing.assert_allclose(result["final_pose"], start)
    assert result["navigation_progress_m"] == pytest.approx(0.0)
    assert len(result["candidate_attempts"]) == 5


def test_navigation_interrupted_execution_is_retriable_not_all_unreachable():
    state = np.array([1.0, 2.0, 0.4], dtype=np.float64)

    def navigate(candidate, **kwargs):
        state[:2] += (0.03, -0.02)
        return {
            "planned": True,
            "executed": True,
            "reached": False,
            "execution_steps": 7,
            "failure_reason": "path_tracking_deviation",
            "candidate_index": kwargs["candidate_index"],
        }

    api = _api_without_service_clients(SimpleNamespace(navigate_to_pose=navigate))
    api.get_robot_position = lambda: (
        np.array([state[0], state[1], 0.0]),
        np.array([0.0, 0.0, 0.0, 1.0]),
        np.asarray(state[2]),
    )

    result = api.navigate_to_pose(np.array([1.2, 2.1, 0.4]))

    assert not result["success"]
    assert result["failure_code"] == "NAVIGATION_EXECUTION_INTERRUPTED"
    assert result["failure_reason"] == "path_tracking_deviation"
    assert result["next_action_allowed"]
    assert result["movement_performed"]
    assert len(result["candidate_attempts"]) == 1


@pytest.mark.parametrize('steps',[0,7])
def test_payload_contact_loss_is_explicit_and_never_tries_another_candidate(steps):
    calls=[]
    def navigate(candidate,**kwargs):
        calls.append(candidate)
        return dict(planned=True,executed=True,reached=False,execution_steps=steps,
            failure_reason='payload_contact_lost',failure_code='PAYLOAD_CONTACT_LOST')
    api=_api_without_service_clients(SimpleNamespace(navigate_to_pose=navigate))
    api.get_robot_position=lambda:(np.array([1.,2.,0.]),np.array([0.,0.,0.,1.]),0.)
    result=api.navigate_to_pose(np.array([2.,3.,0.]))
    assert not result['success'] and result['failure_code']=='PAYLOAD_CONTACT_LOST'
    assert not result['next_action_allowed']
    assert len(calls)==len(result['candidate_attempts'])==1


def test_navigate_to_pose_debug_captures_complete_head_video(tmp_path):
    state = np.array([1.0, 2.0, 0.4], dtype=np.float64)
    captures = []
    finished_paths = []

    def navigate(candidate, **kwargs):
        state[:] = np.asarray(candidate, dtype=np.float64)
        return {
            "planned": True,
            "executed": True,
            "reached": True,
            "failure_reason": None,
            "candidate_index": kwargs["candidate_index"],
        }

    backend = SimpleNamespace(
        navigate_to_pose=navigate,
        viser_debug=True,
        debug_enabled=True,
        evaluation_mode="diagnostic",
        output_dir=tmp_path,
        start_head_camera_video_capture=lambda: captures.append("start") or 7,
        finish_head_camera_video_capture=lambda token, path: (
            finished_paths.append(str(path))
            or {
                "path": str(path),
                "frame_count": 12,
                "fps": 15,
                "token": token,
            }
        ),
    )
    api = _api_without_service_clients(backend)
    api.get_robot_position = lambda: (
        np.array([state[0], state[1], 0.0]),
        np.array([0.0, 0.0, 0.0, 1.0]),
        np.asarray(state[2]),
    )

    result = api.navigate_to_pose(np.array([1.3, 2.0, 0.4]))
    second = api.navigate_to_pose(np.array([1.6, 2.0, 0.4]))

    assert captures == ["start", "start"]
    assert result["success"]
    assert second["success"]
    assert result["navigation_debug_call_number"] == 1
    assert second["navigation_debug_call_number"] == 2
    # The operator video is still produced, but cannot make the public Tool
    # return differ between fast, diagnostic, and full execution.
    assert "debug_head_camera_video" not in result
    assert "debug_head_camera_video" not in second
    assert finished_paths[0].endswith(
        "navigation_debug/navigate_to_pose_call_001_head_camera.mp4"
    )
    assert finished_paths[1].endswith(
        "navigation_debug/navigate_to_pose_call_002_head_camera.mp4"
    )
    assert (tmp_path / "navigation_debug/navigate_to_pose_call_001_summary.json").is_file()
    assert (tmp_path / "navigation_debug/navigate_to_pose_call_002_summary.json").is_file()


def test_independent_head_video_capture_tokens_receive_the_same_frames():
    runtime = object.__new__(RoboLabLift2Env)
    runtime._head_video_capture_index = 0
    runtime._head_video_captures = {}
    frame = np.full((2, 3, 3), 17, dtype=np.uint8)
    runtime._camera_rgb = lambda name: frame

    first = runtime.start_head_camera_video_capture()
    second = runtime.start_head_camera_video_capture()
    frame[:] = 23
    runtime._record_head_video_frame()

    assert first != second
    assert len(runtime._head_video_captures[first]) == 2
    assert len(runtime._head_video_captures[second]) == 2
    assert np.all(runtime._head_video_captures[first][0] == 17)
    assert np.all(runtime._head_video_captures[first][1] == 23)
    assert np.all(runtime._head_video_captures[second][0] == 17)
    assert np.all(runtime._head_video_captures[second][1] == 23)


def test_move_lift_is_only_platform_api_and_forwards_real_bridge():
    calls = []
    api = _api_without_service_clients(
        SimpleNamespace(
            move_lift=lambda target, max_steps: calls.append((target, max_steps))
            or True
        )
    )
    assert api.move_lift(0.55, max_steps=123)
    assert calls == [(0.55, 123)]


def test_motion_camera_throttle_keeps_contact_sampling_fresh_and_restores_nested_calls():
    runtime = object.__new__(RoboLabLift2Env)
    camera = SimpleNamespace(cfg=SimpleNamespace(data_types=['rgb'], update_period=0.0), _is_outdated=np.array([False]))
    contact = SimpleNamespace(cfg=SimpleNamespace(update_period=0.0))
    runtime.env = SimpleNamespace(scene=SimpleNamespace(sensors={'head': camera, 'contact': contact}))
    runtime._base_motion_render_depth = 0
    runtime._base_motion_camera_period_s = 0.4
    runtime._record_frames = False
    runtime._head_video_captures = {}
    runtime._begin_base_motion_camera_throttle()
    runtime._begin_base_motion_camera_throttle()
    assert camera.cfg.update_period == 0.4
    assert contact.cfg.update_period == 0.0
    runtime._end_base_motion_camera_throttle()
    assert camera.cfg.update_period == 0.4
    runtime._end_base_motion_camera_throttle()
    assert camera.cfg.update_period == 0.0
    assert camera._is_outdated[0]
    assert contact.cfg.update_period == 0.0


def test_explicit_camera_read_renders_without_advancing_physics():
    runtime = object.__new__(RoboLabLift2Env)
    runtime._sim_step_count = 0
    runtime._public_camera_frame_revision = None
    runtime._public_camera_frames = {}
    events = []
    camera = SimpleNamespace(update=lambda dt, **kwargs: events.append(('update',dt,kwargs)))
    runtime.env = SimpleNamespace(sim=SimpleNamespace(render=lambda: events.append('render')))
    runtime._camera = lambda name: camera
    runtime._camera_observation = lambda name, **kw: events.append(('read',name)) or {'images': {'rgb': 1, 'depth': 2}}
    assert runtime.get_camera_observation('head_camera') == {'images': {'rgb': 1, 'depth': 2}}
    assert events == ['render',('update',0.0,{'force_recompute':True}),('read','head_camera')]


@pytest.mark.parametrize(
    'rise, slip',
    [(0.0, 0.0), (0.049, 0.0), (0.1, 0.051)],
)
def test_retention_rejects_object_left_on_table_or_slipping_before_loading_usd(rise, slip):
    runtime = object.__new__(RoboLabLift2Env)
    pos = np.array([[0.5, 0.0, 0.8]])
    obj = SimpleNamespace(data=SimpleNamespace(root_pos_w=pos))
    runtime.env = SimpleNamespace(scene=SimpleNamespace(rigid_objects={'can': obj}))
    runtime._gripper_closed_command = {0: True}
    runtime._grasp_retention_probe = {0: None}
    runtime._detect_grasped_object = lambda arm: 'can'
    tcp = np.array([0.5, 0.0, 0.8])
    runtime.get_tcp_pose_world = lambda arm: (tcp, np.array([1., 0., 0., 0.]))
    runtime.prepare_grasp_retention(0, 'can')
    pos[0, 2] += rise
    pos[0, 0] += slip
    tcp[2] += 0.1
    with pytest.raises(RuntimeError, match='verification failed'):
        runtime.establish_grasp_retention(0, 'can')


def test_contact_snapshot_uses_current_forces_not_cached_ownership():
    bridge = object.__new__(RoboLabLift2Env)
    bridge._gripper_closed_command = {0: True, 1: False}
    bridge._object_in_hand = {0: "old_object", 1: None}
    bridge._action = None
    bridge._sim_step_count = 9
    bridge._gripper_joint_positions = lambda arm: np.zeros(2)
    bridge.env_cfg = SimpleNamespace(contact_object_list=["apple"])
    forces = np.zeros((1, 2, 1, 3), dtype=np.float32)
    bridge.env = SimpleNamespace(scene=SimpleNamespace(sensors={
        "left_gripper__all_objs": SimpleNamespace(data=SimpleNamespace(force_matrix_w=forces))}))
    assert bridge.get_gripper_diagnostic_snapshot(0)["tracked_object_in_hand"] is None
    forces[0, 0, 0, 0] = 1.0
    snapshot = bridge.get_gripper_diagnostic_snapshot(0)
    assert snapshot["tracked_object_in_hand"] == "apple"
    assert snapshot["bilateral_contact_objects"] == []
    forces[0, 1, 0, 0] = 1.0
    assert bridge.get_gripper_diagnostic_snapshot(0)["bilateral_contact_objects"] == ["apple"]
    assert bridge._object_in_hand[0] == "old_object"  # observation has no ownership side effect


def test_motion_contact_trace_is_explicit_opt_in(monkeypatch):
    monkeypatch.delenv("ROBOLAB_TRACE_MOTION_CONTACT", raising=False)
    assert not RoboLabLift2Env._contact_trace_enabled()
    monkeypatch.setenv("ROBOLAB_TRACE_MOTION_CONTACT", "1")
    assert RoboLabLift2Env._contact_trace_enabled()


def test_evidence_rgb_only_does_not_touch_depth_or_camera_pose(monkeypatch):
    from robolab.core.utils import camera_arrays
    runtime = object.__new__(RoboLabLift2Env)
    rgb = np.ones((3, 4, 4), dtype=np.uint8)
    def forbidden(*args, **kwargs):
        raise AssertionError('RGB-only recording accessed depth or pose')
    class Sensor:
        cfg = SimpleNamespace(height=3, width=4)
        _annotators = {'rgba': SimpleNamespace(get_data=lambda: rgb),
                       'distance_to_image_plane': SimpleNamespace(get_data=forbidden)}
        data = property(forbidden)
        update = forbidden
    runtime._camera = lambda name: Sensor()
    runtime._camera_pose_base = forbidden
    monkeypatch.setattr(camera_arrays, 'depth_host', forbidden)
    result = runtime._camera_observation('head_camera', rgb_only=True)
    assert result['images']['rgb'].shape == (3,4,3)
    assert set(result) == {'images'}


def test_evidence_selective_capture_renders_once_without_physics():
    runtime = object.__new__(RoboLabLift2Env)
    runtime._sim_step_count = 0
    runtime._public_camera_frame_revision = None
    runtime._public_camera_frames = {}
    calls = []
    runtime.env = SimpleNamespace(sim=SimpleNamespace(render=lambda: calls.append('render')))
    runtime._primary_camera_name = 'head_camera'
    runtime._camera = lambda name: SimpleNamespace(update=lambda *args, **kwargs: calls.append(('update',name)))
    runtime._camera_observation = lambda name, **kw: calls.append(('read',name,kw)) or {'images': {'rgb': 1}}
    from robolab.core.runtime.lift2 import Lift2RuntimeFacade
    result = Lift2RuntimeFacade(runtime).capture_public_observation({'head_camera':'rgb'})
    assert calls == ['render', ('read','head_camera',{'rgb_only':True})]
    assert list(result['cameras']) == ['head_camera']


@pytest.mark.parametrize('first_payload', ['rgb', 'rgbd'])
def test_evidence_and_perception_share_frame_until_physics_advances(first_payload):
    runtime = object.__new__(RoboLabLift2Env)
    runtime._primary_camera_name = 'head_camera'
    runtime._sim_step_count = 7
    runtime._public_camera_frame_revision = None
    runtime._public_camera_frames = {}
    renders, depth_reads = [], []
    runtime.env = SimpleNamespace(sim=SimpleNamespace(render=lambda: renders.append(1)))
    runtime._camera = lambda name: SimpleNamespace(update=lambda *args, **kwargs: None)

    def read_camera(name, *, rgb_only=False):
        images = {'rgb': np.full((3, 4, 3), len(renders), dtype=np.uint8)}
        if not rgb_only:
            depth_reads.append(name)
            images['depth'] = np.full((3, 4), len(renders), dtype=np.float32)
        return {'images': images}

    runtime._camera_observation = read_camera
    recorded = runtime.capture_public_observation({'head_camera': first_payload})
    if first_payload == 'rgb':
        assert depth_reads == []
    perceived = runtime.get_camera_observation('head_camera')
    np.testing.assert_array_equal(recorded['cameras']['head_camera']['images']['rgb'], perceived['images']['rgb'])
    assert len(renders) == 1
    assert depth_reads == ['head_camera']
    perceived['images']['rgb'][:] = 99
    assert np.all(runtime.get_camera_observation('head_camera')['images']['rgb'] == 1)
    runtime.get_camera_observation('left_wrist_camera')
    assert len(renders) == 1

    runtime._sim_step_count += 1
    fresh = runtime.get_camera_observation('head_camera')
    assert np.all(fresh['images']['rgb'] == 2)
    assert np.all(fresh['images']['depth'] == 2)
    assert len(renders) == 2


@pytest.mark.parametrize('tool', ['move_hand', 'move_to_joint_positions',
    'goto_home_joint_position', 'lift_arm', 'open_gripper', 'close_gripper'])
def test_motion_capture_reaches_only_rgb_annotators(tmp_path, tool, monkeypatch):
    from robolab.agent_tools.agent_evidence import AgentEvidenceRecorder
    from robolab.agent_tools.evidence_profiles import PROFILES
    from robolab.core.utils import camera_arrays
    calls = []
    def forbidden(*args, **kwargs):
        raise AssertionError('Motion evidence requested depth, full update or pose')
    class Sensor:
        def __init__(self, name):
            self.cfg = SimpleNamespace(height=4, width=5)
            self._annotators = {
                'rgba': SimpleNamespace(get_data=lambda: calls.append(name) or np.ones((4, 5, 4), np.uint8)),
                'distance_to_image_plane': SimpleNamespace(get_data=forbidden)}
        data = property(forbidden)
        update = forbidden
    runtime = object.__new__(RoboLabLift2Env)
    runtime._primary_camera_name = 'head_camera'
    runtime._sim_step_count = 0
    runtime._public_camera_frame_revision = None
    runtime._public_camera_frames = {}
    runtime._camera = Sensor
    runtime._camera_pose_base = forbidden
    runtime.env = SimpleNamespace(sim=SimpleNamespace(render=lambda: calls.append('render')))
    monkeypatch.setattr(camera_arrays, 'depth_host', forbidden)
    recorder = AgentEvidenceRecorder(tmp_path)
    recorder._profile = PROFILES[tool]
    context = SimpleNamespace(runtime=SimpleNamespace(runtime=Lift2RuntimeFacade(runtime)))
    for step in (0, 1):
        runtime._sim_step_count = step
        result = recorder._capture_observation(context, recorder.operations_dir)
        assert result['complete'], result
        assert all(set(camera) == {'rgb'} for camera in result['cameras'].values())
    assert calls == ['render', 'head_camera', 'left_wrist_camera', 'right_wrist_camera'] * 2
    assert len(list(recorder.root.glob('observations/*/*/rgb.png'))) == 6
    assert not list(recorder.root.rglob('*.npz'))
    assert not list(recorder.root.rglob('*.npy'))
