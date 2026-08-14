import json

import pytest

from robolab.core.skills.waypoints import (
    PoseRecord,
    WaypointRecord,
    WaypointSkillTemplate,
    expand_waypoint_phases,
    load_waypoint_skill,
    save_waypoint_skill,
)
from robolab.core.task.skills import waypoint_skill


def _pose(x=0.0, y=0.0, z=0.0):
    return PoseRecord(
        position=(x, y, z),
        quaternion_wxyz=(1.0, 0.0, 0.0, 0.0),
    )


def _template():
    return WaypointSkillTemplate(
        skill_id="cup_from_rack",
        arm="left",
        reference_name="cup",
        reference_prim_path="/root/kitchen/cup",
        tcp_offset=(0.145, 0.0, 0.0),
        waypoints=(
            WaypointRecord(
                name="waypoint_000",
                tcp_world=_pose(1.0, 2.0, 3.0),
                tcp_reference=_pose(0.1, 0.2, 0.3),
                base_world=_pose(),
                base_reference=_pose(-1.0, 0.0, 0.0),
                gripper_closed=False,
                max_steps=120,
            ),
        ),
    )


def test_waypoint_skill_json_round_trip(tmp_path):
    path = save_waypoint_skill(_template(), tmp_path / "skill.json")
    recovered = load_waypoint_skill(path)
    assert recovered == _template()
    payload = json.loads(path.read_text())
    assert payload["schema_version"] == 1
    assert payload["waypoints"][0]["tcp_world"]["position"] == [1.0, 2.0, 3.0]
    assert "lift_position" not in payload["waypoints"][0]


def test_waypoint_lift_position_round_trip_and_legacy_compatibility():
    payload = _template().to_dict()
    payload["waypoints"][0]["lift_position"] = 0.28
    recovered = WaypointSkillTemplate.from_dict(payload)

    assert recovered.waypoints[0].lift_position == 0.28
    assert recovered.to_dict()["waypoints"][0]["lift_position"] == 0.28
    assert WaypointSkillTemplate.from_dict(_template().to_dict()).waypoints[0].lift_position is None


def test_waypoint_full_joint_snapshot_and_capture_group_round_trip():
    payload = _template().to_dict()
    payload["waypoints"][0].update(
        {
            "capture_group": "capture_000",
            "joint_names": ["left_joint1", "right_joint1", "joint4"],
            "joint_positions": [0.1, -0.2, 0.28],
            "joint_velocities": [0.01, -0.02, 0.0],
        }
    )

    recovered = WaypointSkillTemplate.from_dict(payload)
    waypoint = recovered.waypoints[0]

    assert waypoint.capture_group == "capture_000"
    assert waypoint.joint_names == ("left_joint1", "right_joint1", "joint4")
    assert waypoint.joint_positions == (0.1, -0.2, 0.28)
    assert waypoint.joint_velocities == (0.01, -0.02, 0.0)
    assert recovered.to_dict()["waypoints"][0]["joint_names"] == ["left_joint1", "right_joint1", "joint4"]


def test_target_body_pose_and_metadata_round_trip_and_legacy_compatibility():
    payload = _template().to_dict()
    payload["target_body"] = {
        "name": "E_door_1",
        "prim_path": "/root/kitchen/model_fridge_1/E_door_1",
    }
    payload["waypoints"][0]["target_body_world"] = _pose(2.0, 3.0, 4.0).to_dict()

    recovered = WaypointSkillTemplate.from_dict(payload)

    assert recovered.target_body_name == "E_door_1"
    assert recovered.target_body_prim_path == "/root/kitchen/model_fridge_1/E_door_1"
    assert recovered.waypoints[0].target_body_world == _pose(2.0, 3.0, 4.0)
    assert recovered.to_dict()["target_body"] == payload["target_body"]
    assert WaypointSkillTemplate.from_dict(_template().to_dict()).target_body_name is None


def test_target_body_prim_path_requires_name():
    with pytest.raises(ValueError, match="requires target_body_name"):
        WaypointSkillTemplate(
            skill_id="bad_target",
            arm="left",
            reference_name="fridge",
            reference_prim_path=None,
            tcp_offset=(0.145, 0.0, 0.0),
            waypoints=(),
            target_body_prim_path="/root/fridge/door",
        )


def test_waypoint_joint_snapshot_rejects_mismatched_lengths():
    payload = _template().to_dict()
    payload["waypoints"][0].update(
        {
            "joint_names": ["joint1", "joint2"],
            "joint_positions": [0.1],
            "joint_velocities": [0.0, 0.0],
        }
    )

    with pytest.raises(ValueError, match="joint_positions"):
        WaypointSkillTemplate.from_dict(payload)


def test_pose_normalizes_quaternion():
    pose = PoseRecord(position=(0.0, 0.0, 0.0), quaternion_wxyz=(2.0, 0.0, 0.0, 0.0))
    assert pose.quaternion_wxyz == (1.0, 0.0, 0.0, 0.0)


def test_waypoint_schema_rejects_invalid_values():
    with pytest.raises(ValueError, match="non-zero"):
        PoseRecord(position=(0.0, 0.0, 0.0), quaternion_wxyz=(0.0, 0.0, 0.0, 0.0))
    with pytest.raises(ValueError, match="positive"):
        WaypointRecord(
            name="bad",
            tcp_world=_pose(),
            tcp_reference=_pose(),
            base_world=_pose(),
            base_reference=_pose(),
            gripper_closed=False,
            max_steps=0,
        )
    with pytest.raises(ValueError, match="schema_version"):
        WaypointSkillTemplate.from_dict({**_template().to_dict(), "schema_version": 2})
    with pytest.raises(ValueError, match="lift_position"):
        WaypointRecord(
            name="bad_lift",
            tcp_world=_pose(),
            tcp_reference=_pose(),
            base_world=_pose(),
            base_reference=_pose(),
            gripper_closed=False,
            lift_position=0.5,
        )


def test_waypoint_phase_expansion_moves_before_gripper_change():
    template = WaypointSkillTemplate(
        skill_id="cup",
        arm="left",
        reference_name="cup",
        reference_prim_path=None,
        tcp_offset=(0.145, 0.0, 0.0),
        waypoints=(
            WaypointRecord("approach", _pose(1.0), _pose(), _pose(), _pose(), False, 40),
            WaypointRecord("grasp", _pose(1.1), _pose(), _pose(), _pose(), True, 50),
            WaypointRecord("lift", _pose(1.2), _pose(), _pose(), _pose(), True, 60),
        ),
    )

    phases = expand_waypoint_phases(template, initial_gripper_closed=False, gripper_steps=12)

    assert [(phase.name, phase.gripper_closed, phase.max_steps, phase.adaptive) for phase in phases] == [
        ("approach", False, 40, True),
        ("grasp", False, 50, True),
        ("grasp_gripper", True, 12, False),
        ("lift", True, 60, True),
    ]
    assert phases[1].waypoint.tcp_world.position == (1.1, 0.0, 0.0)


def test_waypoint_phase_expansion_rejects_non_positive_gripper_steps():
    with pytest.raises(ValueError, match="gripper_steps must be positive"):
        expand_waypoint_phases(_template(), gripper_steps=0)


def test_mixed_waypoint_phases_keep_arm_order_and_gripper_state():
    template = WaypointSkillTemplate(
        skill_id="mixed",
        arm="mixed",
        reference_name="cup",
        reference_prim_path=None,
        tcp_offset=(0.145, 0.0, 0.0),
        waypoints=(
            WaypointRecord("left_approach", _pose(1.0), _pose(), _pose(), _pose(), False, 20, "left"),
            WaypointRecord("right_approach", _pose(2.0), _pose(), _pose(), _pose(), False, 20, "right"),
            WaypointRecord("left_grasp", _pose(1.1), _pose(), _pose(), _pose(), True, 20, "left"),
        ),
    )

    phases = expand_waypoint_phases(template, gripper_steps=5)

    recovered = WaypointSkillTemplate.from_dict(template.to_dict())
    assert recovered.arm == "mixed"
    assert [waypoint.arm for waypoint in recovered.waypoints] == ["left", "right", "left"]
    assert [(phase.arm, phase.name, phase.gripper_closed) for phase in phases] == [
        ("left", "left_approach", False),
        ("right", "right_approach", False),
        ("left", "left_grasp", False),
        ("left", "left_grasp_gripper", True),
    ]


def test_waypoint_skill_enables_navigation_by_default():
    step = waypoint_skill("skill.json", arm="left", linear_speed=0.4)

    assert step.name == "waypoint_skill"
    assert step.arm == "left"
    assert step.params == {
        "skill_file": "skill.json",
        "navigate": True,
        "linear_speed": 0.4,
    }

    mixed_step = waypoint_skill("mixed.json")
    assert mixed_step.arm is None


def test_waypoint_skill_can_disable_navigation():
    step = waypoint_skill("skill.json", arm="right", navigate=False)

    assert step.params["navigate"] is False
