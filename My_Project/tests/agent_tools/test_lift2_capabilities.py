from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from robolab.core.capabilities import Lift2ToolCapabilities


def _cap(runtime=None, **kwargs):
    return Lift2ToolCapabilities(runtime or SimpleNamespace(), **kwargs)


def test_observation_depth_and_pose_contracts_are_project_owned():
    depth = np.array([[[1.0], [np.inf]], [[2.5], [np.nan]]], dtype=np.float32)
    runtime = SimpleNamespace(
        get_camera_observation=lambda name: {
            "images": {
                "rgb": np.zeros((2, 2, 4), dtype=np.uint8),
                "depth": depth,
            }
        },
        get_tcp_pose_world=lambda arm: (
            np.array([1.0, 2.0, 3.0]),
            np.array([0.5, 0.5, -0.5, 0.5]),
        ),
        get_tcp_pose_base=lambda arm: (
            np.array([0.1, 0.2, 0.3]),
            np.array([0.5, 0.5, -0.5, 0.5]),
        ),
    )
    capability = _cap(runtime)

    rgb, result_depth = capability.get_env_observation()
    _, world_xyzw = capability.get_current_eef_pose(0)
    _, base_xyzw = capability.get_robot_relative_eef_pose(0)

    assert rgb.shape == (2, 2, 3)
    assert result_depth.shape == (2, 2)
    assert result_depth[0, 1] == pytest.approx(2.5)
    assert np.isnan(result_depth[1, 1])
    np.testing.assert_allclose(world_xyzw, [0.5, -0.5, 0.5, 0.5])
    np.testing.assert_allclose(base_xyzw, world_xyzw)


def test_sam3_and_molmo_calls_keep_project_shapes_and_debug_side_effects():
    overlays = []
    molmo_overlays = []
    mask = np.zeros((3, 4), dtype=bool)
    mask[1, 2] = True
    runtime = SimpleNamespace(
        debug_enabled=True,
        get_camera_observation=lambda name: {
            "images": {"rgb": np.zeros((3, 4, 3), dtype=np.uint8)}
        },
        save_sam3_debug_images=lambda rgb, overlay: overlays.append(
            (np.asarray(rgb), np.asarray(overlay))
        )
        or {"rgb": "raw.png", "overlay": "overlay.png"},
        set_molmo_image=lambda image: molmo_overlays.append(np.asarray(image)) or "molmo.png",
    )
    molmo_calls = []
    capability = _cap(
        runtime,
        sam3_segment=lambda rgb, text_prompt: [
            {"mask": mask, "score": 0.9}
        ],
        sam3_point_segment=lambda image, coords: [
            {"mask": mask, "score": 0.8}
        ],
        molmo_point=lambda image, objects: molmo_calls.append((image, objects))
        or {objects[0]: (2, 1)},
    )

    assert capability.get_sam3_mask("apple") == 1
    capability.segment_sam3_point_prompt(np.zeros((3, 4, 3), dtype=np.uint8), (2, 1))
    result = capability.point_prompt_molmo(
        np.zeros((3, 4, 3), dtype=np.uint8), "apple"
    )

    assert len(overlays) == 2
    assert all(raw.shape == (3, 4, 3) for raw, _ in overlays)
    assert all(overlay.shape == (3, 4, 3) for _, overlay in overlays)
    assert result == {"apple": (2, 1)}
    assert molmo_calls[0][1] == ["apple"]
    assert molmo_calls[0][0].size == (4, 3)
    assert len(molmo_overlays) == 1
    np.testing.assert_array_equal(molmo_overlays[0][1, 2], [255, 0, 0])
    assert np.any(np.all(molmo_overlays[0] == [255, 0, 0], axis=-1))


def test_direct_joint_motion_and_ik_never_call_motion_planner():
    calls = []
    runtime = SimpleNamespace(
        solve_lift2_ik_world=lambda position, quaternion, **kwargs: calls.append(
            ("ik", position, quaternion, kwargs)
        )
        or np.arange(20),
        move_to_joint_positions=lambda target, **kwargs: calls.append(
            ("direct", np.asarray(target), kwargs)
        )
        or True,
    )
    planner = SimpleNamespace(
        plan_and_execute=lambda *args, **kwargs: calls.append(("planner", args, kwargs))
    )
    capability = _cap(runtime, motion_planner=planner)

    target = capability.solve_ik(np.zeros(3), np.array([1.0, 0.0, 0.0, 0.0]))
    assert capability.move_to_joint_positions(target)

    assert [item[0] for item in calls] == ["ik", "direct"]
    assert calls[1][2] == {"max_steps": 20, "settle_steps": 10}


def test_goto_home_uses_selected_arm_runtime_path_only():
    calls = []
    current = np.arange(20, dtype=np.float64)
    home = np.linspace(0.1, 0.6, 6)
    runtime = SimpleNamespace(
        get_joint_positions=lambda: current.copy(),
        get_home_arm_joint_positions=lambda arm: calls.append(("home", arm)) or home,
        move_arm_to_joint_positions=lambda arm, target, **kwargs: calls.append(
            ("move_arm", arm, np.asarray(target).copy(), kwargs)
        )
        or True,
        move_to_joint_positions=lambda *args, **kwargs: calls.append(
            ("unexpected_full_joint_move", args, kwargs)
        ),
    )
    capability = _cap(runtime)

    assert capability.goto_home_joint_position(arm=1, max_steps=80, settle_steps=4)

    assert calls[0] == ("home", 1)
    assert calls[1][0:2] == ("move_arm", 1)
    np.testing.assert_allclose(calls[1][2], home)
    assert calls[1][3] == {"max_steps": 80, "settle_steps": 4}
    assert all(call[0] != "unexpected_full_joint_move" for call in calls)


def test_move_hand_alone_uses_injected_unified_planner():
    calls = []
    planner = SimpleNamespace(
        plan_and_execute=lambda target_pose, arm: calls.append((target_pose, arm))
        or True
    )
    capability = _cap(motion_planner=planner)
    pose = (np.array([0.2, 0.3, 0.4]), np.array([0.0, 0.0, 0.0, 1.0]))

    assert capability.move_hand(pose, arm=1)
    assert calls == [(pose, 1)]


def test_lift_arm_uses_private_cartesian_curobo_lift():
    capability = _cap()
    calls = []
    capability._postgrasp_lift = lambda arm: calls.append(arm) or True

    assert capability.lift_arm(1) is True
    assert calls == [1]


def test_grasp_sequence_executes_explicit_pair_then_private_curobo_lift():
    events = []
    runtime = SimpleNamespace(settle_robot=lambda: events.append("settle"))
    capability = _cap(runtime)
    capability.open_gripper = lambda arm: events.append(("open", arm))
    capability.close_gripper = lambda arm: events.append(("close", arm))
    capability._postgrasp_lift = lambda arm: events.append(("lift", arm)) or True
    ik_calls = []

    def solve(position, quaternion, arm, offset_translation):
        ik_calls.append(np.asarray(position).copy())
        return np.full(20, len(ik_calls), dtype=np.float64)

    capability.solve_ik = solve
    capability.move_to_joint_positions = (
        lambda joints, max_steps, settle_steps: events.append(
            ("move", float(joints[0]), max_steps, settle_steps)
        )
        or True
    )
    pregrasp = (np.array([0.1, 0.1, 0.9]), np.array([0.0, 0.0, 0.0, 1.0]))
    grasp = (np.array([0.1, 0.1, 0.8]), np.array([0.0, 0.0, 0.0, 1.0]))

    invalid = capability.grasp_object(None, grasp, "apple")
    assert invalid["success"] is False
    assert invalid["failure_code"] == "INVALID_GRASP_POSE"
    invalid_pair = capability.grasp_object([pregrasp], [grasp], "apple")
    assert invalid_pair["success"] is False
    assert invalid_pair["failure_phase"] == "input_validation"
    assert invalid_pair["failure_code"] == "INVALID_GRASP_POSE"
    assert invalid_pair["exception_type"] == "ValueError"
    result = capability.grasp_object(pregrasp, grasp, "apple")
    assert result["success"] is False
    assert result["pregrasp_reached"] is True
    assert result["grasp_reached"] is True
    assert result["postgrasp_lift_reached"] is True
    assert result["failure_code"] == "OBJECT_NOT_RETAINED_AFTER_LIFT"

    np.testing.assert_allclose(ik_calls[0], pregrasp[0])
    np.testing.assert_allclose(ik_calls[1], grasp[0])
    assert events == [
        ("open", 0),
        ("move", 1.0, 200, 5),
        "settle",
        ("move", 2.0, 200, 5),
        "settle",
        ("close", 0),
        ("lift", 0),
        "settle",
    ]


def test_grasp_object_converts_ik_exception_to_structured_failure():
    runtime = SimpleNamespace(
        settle_robot=lambda: None,
        command_gripper=lambda *args, **kwargs: True,
    )
    capability = _cap(runtime)
    capability.open_gripper = lambda arm: None

    def fail_ik(*args, **kwargs):
        raise RuntimeError("Lift2 left arm IK failed: target is unreachable")

    capability.solve_ik = fail_ik
    pose = (np.array([0.1, 0.1, 0.9]), np.array([0.0, 0.0, 0.0, 1.0]))

    result = capability.grasp_object(pose, pose, "apple", arm=0)

    assert result["success"] is False
    assert result["failure_phase"] == "pregrasp_ik"
    assert result["failure_code"] == "IK_FAILED"
    assert result["exception_type"] == "RuntimeError"
    assert "unreachable" in result["error"]
    assert result["pregrasp_reached"] is False
    assert result["grasp_reached"] is False


def test_grasp_object_converts_invalid_arm_to_structured_failure():
    pose = (np.array([0.1, 0.1, 0.9]), np.array([0.0, 0.0, 0.0, 1.0]))
    result = _cap().grasp_object(pose, pose, "apple", arm=2)

    assert result["success"] is False
    assert result["failure_phase"] == "validate_arm"
    assert result["failure_code"] == "INVALID_ARM"
    assert result["exception_type"] == "ValueError"
    assert set(
        (
            "success",
            "object_name",
            "arm",
            "pregrasp_reached",
            "grasp_reached",
            "gripper_closed",
            "contact_at_grasp",
            "contact_after_lift",
            "object_retained",
            "postgrasp_lift_reached",
            "failure_phase",
            "failure_code",
            "error",
            "exception_type",
        )
    ).issubset(result)


def test_grasp_object_converts_motion_exception_and_preserves_progress():
    events = []
    runtime = SimpleNamespace(settle_robot=lambda: events.append("settle"))
    capability = _cap(runtime)
    capability.open_gripper = lambda arm: events.append("open")
    capability.solve_ik = lambda *args, **kwargs: np.zeros(20)

    def fail_move(*args, **kwargs):
        raise RuntimeError("planner execution failed")

    capability.move_to_joint_positions = fail_move
    pose = (np.array([0.1, 0.1, 0.9]), np.array([0.0, 0.0, 0.0, 1.0]))

    result = capability.grasp_object(pose, pose, "apple", arm=1)

    assert result["success"] is False
    assert result["failure_phase"] == "pregrasp_execute"
    assert result["failure_code"] == "PREGRASP_EXECUTION_FAILED"
    assert result["exception_type"] == "RuntimeError"
    assert result["pregrasp_reached"] is False
    assert events == ["open"]
