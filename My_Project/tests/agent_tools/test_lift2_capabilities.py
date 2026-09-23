from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from robolab.core.capabilities import Lift2ToolCapabilities


def _cap(runtime=None, **kwargs):
    return Lift2ToolCapabilities(runtime or SimpleNamespace(), **kwargs)


def test_exact_relative_navigation_transforms_local_delta_and_uses_no_fallback():
    calls = []
    runtime = SimpleNamespace(
        get_base_pose_world=lambda: (
            np.array([1.0, 2.0, 0.0]),
            np.array([1.0, 0.0, 0.0, 0.0]),
            np.pi / 2.0,
        ),
        get_joint_positions=lambda: np.zeros(20),
        navigate_to_pose=lambda goal, **kwargs: calls.append(
            (np.asarray(goal), kwargs)
        )
        or {"reached": True},
    )
    capability = _cap(runtime)

    result = capability.navigate_relative(forward_m=0.10, lateral_m=-0.02)

    np.testing.assert_allclose(calls[0][0], [1.02, 2.10, np.pi / 2.0])
    assert calls[0][1]["candidate_waypoints"].shape == (1, 3)
    assert calls[0][1]["final_xy_tolerance"] == pytest.approx(0.01)
    assert result["success"] is False  # fake runtime did not update measured pose
    assert result["fallback_candidates_used"] is False
    capability.navigate_relative(forward_m=1.0)
    with pytest.raises(ValueError, match="1.0 m"):
        capability.navigate_relative(forward_m=1.01)
    with pytest.raises(ValueError, match="1.0 m"):
        capability.navigate_relative(forward_m=0.8, lateral_m=0.8)


def test_postgrasp_lift_accepts_cartesian_goal_when_joint_goal_is_strictly_missed():
    tcp_samples = iter(
        (
            (np.array([0.2, 0.0, 0.8]), np.array([1.0, 0.0, 0.0, 0.0])),
            (np.array([0.2, 0.0, 0.8]), np.array([1.0, 0.0, 0.0, 0.0])),
            (np.array([0.2, 0.0, 0.898]), np.array([1.0, 0.0, 0.0, 0.0])),
        )
    )
    runtime = SimpleNamespace(
        get_tcp_pose_base=lambda arm: next(tcp_samples),
        get_base_pose_world=lambda: (
            np.zeros(3),
            np.array([1.0, 0.0, 0.0, 0.0]),
            0.0,
        ),
        get_joint4_position=lambda: 0.46,
        get_lift_joint_limits=lambda: (0.0, 0.46),
    )
    planner = SimpleNamespace(
        plan_joint_state_and_execute=lambda target, arm: False,
        last_plan_diagnostics={"outcome": "terminal_joint_goal_not_reached"},
    )
    capability = _cap(runtime, motion_planner=planner)
    capability.solve_ik = lambda *args, **kwargs: np.zeros(20)

    assert capability._postgrasp_lift(0) is True
    event = capability._diagnostic_events[-1]
    assert event["joint_goal_reached"] is False
    assert event["cartesian_target_reached"] is True
    assert event["terminal_position_error_m"] == pytest.approx(0.002)
    assert planner.last_plan_diagnostics['outcome'] == 'success'
    assert planner.last_plan_diagnostics['completion_method'] == 'cartesian_lift_reached'


def test_postgrasp_lift_does_not_accumulate_carriage_tracking_error():
    samples = iter([0.80, 0.82, 0.90])
    goals = []
    runtime = SimpleNamespace(
        get_tcp_pose_base=lambda arm: (np.array([0.2, 0., next(samples)]), np.array([1., 0., 0., 0.])),
        get_base_pose_world=lambda: (np.zeros(3), np.array([1., 0., 0., 0.]), 0.),
        get_joint4_position=lambda: 0.40,
        get_lift_joint_limits=lambda: (0., 0.46),
        move_lift=lambda *args, **kwargs: True,
    )
    planner = SimpleNamespace(plan_joint_state_and_execute=lambda *args, **kwargs: True,
                              last_plan_diagnostics=None)
    capability = _cap(runtime, motion_planner=planner)
    capability.solve_ik = lambda pos, *args, **kwargs: goals.append(pos.copy()) or np.zeros(20)
    assert capability._postgrasp_lift(0) is True
    # Carriage commanded 6 cm but physically moved 2 cm: the arm must supply
    # the actual remaining 8 cm, not just the nominal remaining 4 cm.
    np.testing.assert_allclose(goals[0], [0.2, 0., 0.90])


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
        plan_and_execute=lambda target_pose, arm, allow_lift: calls.append(
            (target_pose, arm, allow_lift)
        )
        or True
    )
    capability = _cap(motion_planner=planner)
    pose = (np.array([0.2, 0.3, 0.4]), np.array([0.0, 0.0, 0.0, 1.0]))

    assert capability.move_hand(pose, arm=1)
    assert calls == [(pose, 1, True)]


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
    capability.move_hand = lambda target, arm, allow_lift: events.append(
        ("pregrasp", arm, allow_lift)
    ) or True
    ik_calls = []

    def solve(position, quaternion, arm, offset_translation, include_lift):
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

    assert len(ik_calls) == 1
    np.testing.assert_allclose(ik_calls[0], grasp[0])
    assert events == [
        ("open", 0),
        ("pregrasp", 0, True),
        "settle",
        ("move", 1.0, 200, 5),
        "settle",
        ("close", 0),
        ("lift", 0),
        "settle",
    ]


def test_grasp_object_accepts_retained_unilateral_target_contact():
    events = []
    snapshot = {
        "gripper_closed_command": True,
        "tracked_object_in_hand": None,
        "force_threshold": 0.1,
        "contact_object_names": ["apple"],
        "force_norms_by_finger_and_object": [[1.2], [0.0]],
    }
    runtime = SimpleNamespace(
        settle_robot=lambda: events.append("settle"),
        check_object_in_hand=lambda arm: False,
    )
    capability = _cap(runtime)
    capability.open_gripper = lambda arm: events.append("open")
    capability.close_gripper = lambda arm: events.append("close")
    capability.move_hand = lambda *args, **kwargs: True
    capability.solve_ik = lambda *args, **kwargs: np.zeros(20)
    capability.move_to_joint_positions = lambda *args, **kwargs: True
    capability._postgrasp_lift = lambda arm: events.append("lift") or True
    capability._gripper_snapshot_report = lambda arm: snapshot
    pose = (np.array([0.1, 0.1, 0.8]), np.array([0.0, 0.0, 0.0, 1.0]))

    result = capability.grasp_object(pose, pose, "apple", arm=0)

    assert result["success"] is True
    assert result["contact_at_grasp"] is True
    assert result["contact_after_lift"] is True
    assert result["contact_mode_at_grasp"] == "unilateral"
    assert result["contact_mode_after_lift"] == "unilateral"
    assert "lift" in events

def test_grasp_object_uses_persistent_physical_grip_without_attachment():
    retained = []
    runtime = SimpleNamespace(
        settle_robot=lambda: None,
        check_object_in_hand=lambda arm: True,
        establish_grasp_retention=lambda arm, name: retained.append((arm, name)),
    )
    capability = _cap(runtime)
    capability.open_gripper = lambda arm: None
    capability.close_gripper = lambda arm: None
    capability.move_hand = lambda *args, **kwargs: True
    capability.solve_ik = lambda *args, **kwargs: np.zeros(20)
    capability.move_to_joint_positions = lambda *args, **kwargs: True
    capability._postgrasp_lift = lambda arm: True
    capability._gripper_snapshot_report = lambda arm: {
        "gripper_closed_command": True,
        "tracked_object_in_hand": "apple",
        "contact_object_names": ["apple"],
        "force_norms_by_finger_and_object": [[1.0], [1.0]],
    }
    pose = (np.array([0.1, 0.1, 0.8]), np.array([0.0, 0.0, 0.0, 1.0]))

    result = capability.grasp_object(pose, pose, "apple", arm=0)

    assert result["success"] is True
    assert result["retention_established"] is False
    assert result["retention_details"] is None
    assert retained == []
    assert result["total_duration_s"] is not None
    assert set(result["phase_durations_s"]) >= {
        "open_gripper",
        "pregrasp_plan_execute",
        "grasp_ik",
        "grasp_execute",
        "close_gripper",
        "postgrasp_lift",
    }
    contacts = iter([False, True])
    retained = []
    runtime = SimpleNamespace(
        settle_robot=lambda: None,
        check_object_in_hand=lambda arm: next(contacts),
        establish_grasp_retention=lambda *args: retained.append(args),
    )
    capability = _cap(runtime)
    capability.open_gripper = lambda arm: None
    capability.close_gripper = lambda arm: None
    capability.move_hand = lambda *args, **kwargs: True
    capability.solve_ik = lambda *args, **kwargs: np.zeros(20)
    capability.move_to_joint_positions = lambda *args, **kwargs: True
    capability._postgrasp_lift = lambda arm: True
    snapshots = iter([
        {"gripper_closed_command": True, "tracked_object_in_hand": None,
         "force_threshold": .1, "contact_object_names": ["cup"],
         "force_norms_by_finger_and_object": [[1.], [0.]]},
        {"gripper_closed_command": True, "tracked_object_in_hand": "cup",
         "contact_object_names": ["cup"],
         "force_norms_by_finger_and_object": [[1.0], [0.0]]},
    ])
    capability._gripper_snapshot_report = lambda arm: next(snapshots)
    pose = (np.array([.1, .1, .8]), np.array([0., 0., 0., 1.]))
    result = capability.grasp_object(pose, pose, "cup", arm=0)
    assert result["success"] is True
    assert result["contact_mode_at_grasp"] == "unilateral"
    assert result["contact_after_lift"] is True
    assert result["retention_established"] is False
    assert retained == []


def test_grasp_object_lifts_even_when_close_contact_is_absent():
    events = []
    empty_snapshot = {
        "gripper_closed_command": True,
        "tracked_object_in_hand": None,
        "force_threshold": 0.1,
        "contact_object_names": ["apple"],
        "force_norms_by_finger_and_object": [[0.0], [0.0]],
    }
    runtime = SimpleNamespace(
        settle_robot=lambda: None,
        check_object_in_hand=lambda arm: False,
    )
    capability = _cap(runtime)
    capability.open_gripper = lambda arm: None
    capability.close_gripper = lambda arm: None
    capability.move_hand = lambda *args, **kwargs: True
    capability.solve_ik = lambda *args, **kwargs: np.zeros(20)
    capability.move_to_joint_positions = lambda *args, **kwargs: True
    capability._postgrasp_lift = lambda arm: events.append("lift") or True
    capability._gripper_snapshot_report = lambda arm: empty_snapshot
    pose = (np.array([0.1, 0.1, 0.8]), np.array([0.0, 0.0, 0.0, 1.0]))

    result = capability.grasp_object(pose, pose, "apple", arm=0)

    assert events == ["lift"]
    assert result["success"] is False
    assert result["failure_code"] == "OBJECT_NOT_RETAINED_AFTER_LIFT"


def test_grasp_object_converts_ik_exception_to_structured_failure():
    runtime = SimpleNamespace(
        settle_robot=lambda: None,
        command_gripper=lambda *args, **kwargs: True,
    )
    capability = _cap(runtime)
    capability.open_gripper = lambda arm: None
    capability.move_hand = lambda *args, **kwargs: True

    def fail_ik(*args, **kwargs):
        raise RuntimeError("Lift2 left arm IK failed: target is unreachable")

    capability.solve_ik = fail_ik
    pose = (np.array([0.1, 0.1, 0.9]), np.array([0.0, 0.0, 0.0, 1.0]))

    result = capability.grasp_object(pose, pose, "apple", arm=0)

    assert result["success"] is False
    assert result["failure_phase"] == "grasp_ik"
    assert result["failure_code"] == "IK_FAILED"
    assert result["exception_type"] == "RuntimeError"
    assert "unreachable" in result["error"]
    assert result["pregrasp_reached"] is True
    assert result["grasp_reached"] is False


def test_grasp_object_accepts_small_cartesian_residual_before_closing():
    """A conservative joint residual must not veto an actually usable TCP pose."""

    events = []
    target = np.array([0.10, 0.10, 0.80])
    runtime = SimpleNamespace(
        settle_robot=lambda: events.append("settle"),
        get_tcp_pose_world=lambda arm: (
            target + np.array([0.035, 0.0, 0.0]),
            np.array([1.0, 0.0, 0.0, 0.0]),
        ),
        check_object_in_hand=lambda arm: True,
    )
    capability = _cap(runtime)
    capability.open_gripper = lambda arm: events.append("open")
    capability.close_gripper = lambda arm: events.append("close")
    capability.move_hand = lambda *args, **kwargs: True
    capability.solve_ik = lambda *args, **kwargs: np.zeros(20)
    capability.move_to_joint_positions = lambda *args, **kwargs: False
    capability._postgrasp_lift = lambda arm: events.append("lift") or True
    capability._gripper_snapshot_report = lambda arm: {
        "gripper_closed_command": True,
        "tracked_object_in_hand": "apple",
        "contact_object_names": ["apple"],
        "force_norms_by_finger_and_object": [[1.0], [1.0]],
    }
    pose = (target, np.array([0.0, 0.0, 0.0, 1.0]))

    result = capability.grasp_object(pose, pose, "apple", arm=0)

    assert result["success"] is True
    assert result["grasp_reached"] is True
    assert "close" in events
    assert result["failure_code"] is None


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
    capability.move_hand = lambda *args, **kwargs: True
    capability.solve_ik = lambda *args, **kwargs: np.zeros(20)

    def fail_move(*args, **kwargs):
        raise RuntimeError("planner execution failed")

    capability.move_to_joint_positions = fail_move
    pose = (np.array([0.1, 0.1, 0.9]), np.array([0.0, 0.0, 0.0, 1.0]))

    result = capability.grasp_object(pose, pose, "apple", arm=1)

    assert result["success"] is False
    assert result["failure_phase"] == "grasp_execute"
    assert result["failure_code"] == "GRASP_EXECUTION_FAILED"
    assert result["exception_type"] == "RuntimeError"
    assert result["pregrasp_reached"] is True
    assert events == ["open", "settle"]


def test_contact_evidence_ignores_stale_ownership_and_counts_real_fingers():
    capability = _cap(SimpleNamespace())
    snapshot = {"tracked_object_in_hand": "apple", "contact_object_names": ["apple"],
                "force_norms_by_finger_and_object": [[1.0], [0.0]]}
    evidence = capability._target_contact_evidence(snapshot, "apple")
    assert evidence == {"detected": True, "mode": "unilateral", "contacting_finger_count": 1}
    snapshot["force_norms_by_finger_and_object"] = [[0.0], [0.0]]
    assert not capability._target_contact_evidence(snapshot, "apple")["detected"]
    assert not capability._target_contact_evidence({"tracked_object_in_hand": "apple"}, "apple")["detected"]
