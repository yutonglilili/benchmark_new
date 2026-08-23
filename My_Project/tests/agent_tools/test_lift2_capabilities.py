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


def test_sam3_and_molmo_calls_keep_r1pro_shapes_and_side_effects():
    overlays = []
    molmo_overlays = []
    mask = np.zeros((3, 4), dtype=bool)
    mask[1, 2] = True
    runtime = SimpleNamespace(
        get_camera_observation=lambda name: {
            "images": {"rgb": np.zeros((3, 4, 3), dtype=np.uint8)}
        },
        set_sam3_mask=lambda image: overlays.append(np.asarray(image)),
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

    assert capability.lift_arm(1) is None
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

    assert capability.grasp_object(None, grasp, "apple") is False
    with pytest.raises(ValueError, match="one valid pregrasp_pose"):
        capability.grasp_object([pregrasp], [grasp], "apple")
    assert capability.grasp_object(pregrasp, grasp, "apple") is None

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
