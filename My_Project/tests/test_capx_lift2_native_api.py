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


PROJECT_ROOT = Path(__file__).resolve().parents[1]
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

from capx.integrations.lift2.control import (
    Lift2ControlApi,
    Lift2DebugApi,
    Lift2ManipulationApi,
    Lift2NavigationApi,
    Lift2PerceptionApi,
    Lift2PlatformApi,
)
from policies.capx_family.bridge import RoboLabLift2Env


def _api_without_service_clients(env) -> Lift2ControlApi:
    api = object.__new__(Lift2ControlApi)
    api._env = env
    api._webui_enabled = False
    return api


def test_native_api_surface_has_no_franka_torso_or_joint4_compatibility():
    api = _api_without_service_clients(SimpleNamespace())
    names = set(api.functions())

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


def test_sample_grasp_pose_converts_once_and_retreats_along_lift2_tcp_x():
    camera = {
        "images": {
            "rgb": np.zeros((4, 4, 3), dtype=np.uint8),
            "depth": np.ones((4, 4, 1), dtype=np.float32),
        },
        "intrinsics": np.eye(3),
        "pose_mat": np.eye(4),
    }
    env = SimpleNamespace(get_camera_observation=lambda name: camera)
    api = _api_without_service_clients(env)
    api.segment_sam3_text_prompt = lambda rgb, name: [
        {"mask": np.ones((4, 4), dtype=bool), "score": 1.0}
    ]
    grasp_camera = np.eye(4)[None]
    grasp_camera[0, :3, 3] = [0.1, 0.2, 0.8]
    api._plan_grasp = lambda depth, intrinsics, segmentation: (
        grasp_camera,
        np.array([0.9]),
    )

    pregrasps, grasps = api.sample_grasp_pose("apple", arm=0, retreat_distance=0.1)
    pregrasp, grasp = pregrasps[0], grasps[0]

    # Identity Contact-GraspNet frame maps its +Z approach to Lift2 TCP +X.
    np.testing.assert_allclose(grasp[0], np.array([0.1, 0.2, 0.8]))
    np.testing.assert_allclose(pregrasp[0], np.array([0.1, 0.2, 0.7]))
    np.testing.assert_allclose(pregrasp[1], grasp[1])


def test_api_groups_only_expose_their_task_selected_capabilities():
    expected = {
        Lift2PerceptionApi: {
            "get_env_observation",
            "segment_sam3_text_prompt",
            "segment_sam3_point_prompt",
            "point_prompt_molmo",
            "get_sam3_mask",
            "get_object_pose",
            "sample_grasp_pose",
        },
        Lift2ManipulationApi: {
            "grasp_object",
            "get_current_joint_positions",
            "get_current_eef_pose",
            "get_robot_relative_eef_pose",
            "solve_ik",
            "move_to_joint_positions",
            "move_hand",
            "lift_arm",
            "open_gripper",
            "close_gripper",
            "check_object_in_hand",
        },
        Lift2NavigationApi: {
            "get_navigation_pose",
            "get_robot_position",
            "navigate_to_pose",
            "find_object_base_rotate",
        },
        Lift2PlatformApi: {"get_lift_position", "move_lift"},
        Lift2DebugApi: {"save_current_observation", "write_video"},
    }
    for api_type, names in expected.items():
        api = object.__new__(api_type)
        api._env = SimpleNamespace()
        assert set(api.functions()) == names

    apple_plate_names = (
        expected[Lift2PerceptionApi]
        | expected[Lift2ManipulationApi]
        | expected[Lift2DebugApi]
    )
    assert "navigate_to_pose" not in apple_plate_names
    assert "move_lift" not in apple_plate_names


def test_get_sam3_mask_returns_r1pro_compatible_binary_image():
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

    assert result.dtype == np.bool_
    np.testing.assert_array_equal(result, expected)


def test_navigation_pose_uses_r1pro_table_and_object_point_cloud_contract():
    api = _api_without_service_clients(SimpleNamespace())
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

    x, y, yaw = api.get_navigation_pose(table_points, object_points)

    assert x > 0.5
    assert abs(y - 0.05) < 0.1
    assert abs(np.arctan2(np.sin(yaw - np.pi), np.cos(yaw - np.pi))) < 0.2

    with pytest.raises(ValueError, match="table_points_world"):
        api.get_navigation_pose(np.array([0.0, 0.0, 0.8]), object_points)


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


def test_bridge_move_lift_updates_real_platform_target_and_waits_for_measurement():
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
    bridge.get_lift_position = lambda: measured[0]

    def step_once():
        measured[0] = float(bridge._action[0, 1])

    bridge._step_once = step_once

    assert bridge.move_lift(0.60, max_steps=2)
    assert bridge._lift_target == pytest.approx(0.60)
    assert bridge._action[0, 1].item() == pytest.approx(0.60)
    assert measured[0] == pytest.approx(0.60)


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

    assert bridge.navigate_to_pose((0.30, 0.10, 0.40), max_steps=200)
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


def test_get_env_observation_keeps_r1pro_rgb_depth_tool_semantics():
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
