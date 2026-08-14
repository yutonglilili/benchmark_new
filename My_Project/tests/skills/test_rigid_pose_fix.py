import math

import pytest
import torch

from robolab.core.skills.frames import compose_transform, invert_transform
from lift2_teleop.correct_waypoints import (
    _transform,
    correct_body_relative_waypoints,
    patch_corrected_tcp_fields,
)
from robolab.core.skills.waypoints import PoseRecord, WaypointRecord, WaypointSkillTemplate


def _pose(x=0.0, y=0.0, z=0.0, quaternion=(1.0, 0.0, 0.0, 0.0)):
    return PoseRecord(position=(x, y, z), quaternion_wxyz=quaternion)


def _waypoint(name, tcp, body, *, arm="left"):
    return WaypointRecord(
        name=name,
        tcp_world=tcp,
        tcp_reference=tcp,
        base_world=_pose(),
        base_reference=_pose(),
        gripper_closed=True,
        arm=arm,
        target_body_world=body,
    )


def _template(waypoints):
    return WaypointSkillTemplate(
        skill_id="open_fridge",
        arm="left",
        reference_name="fridge",
        reference_prim_path="/root/kitchen/model_fridge_1",
        tcp_offset=(0.145, 0.0, 0.0),
        waypoints=tuple(waypoints),
        target_body_name="E_door_1",
        target_body_prim_path="/root/kitchen/model_fridge_1/E_door_1",
    )


def test_correct_body_relative_waypoints_follows_moving_body_and_preserves_other_fields():
    sin45 = math.sqrt(0.5)
    anchor = _waypoint("grasp", _pose(1.0, 0.0, 0.0), _pose())
    before = _waypoint("before", _pose(-1.0, 0.0, 0.0), _pose())
    moving = _waypoint(
        "open_1",
        _pose(9.0, 9.0, 9.0),
        _pose(2.0, 0.0, 0.0, (sin45, 0.0, 0.0, sin45)),
    )
    moving_2 = _waypoint("open_2", _pose(8.0, 8.0, 8.0), _pose(4.0, 1.0, 0.0))
    template = _template((before, anchor, moving, moving_2))

    fixed, report = correct_body_relative_waypoints(
        template,
        anchor_name="grasp",
        start_name="open_1",
        end_name="open_2",
    )

    assert fixed.waypoints[0] == before
    assert fixed.waypoints[1] == anchor
    assert fixed.waypoints[2].tcp_world.position == pytest.approx((2.0, 1.0, 0.0))
    assert fixed.waypoints[2].tcp_world.quaternion_wxyz == pytest.approx((sin45, 0.0, 0.0, sin45))
    assert fixed.waypoints[2].tcp_reference == fixed.waypoints[2].tcp_world
    assert fixed.waypoints[3].tcp_world.position == pytest.approx((5.0, 1.0, 0.0))
    assert fixed.waypoints[2].target_body_world == moving.target_body_world
    for field in (
        "name",
        "base_world",
        "base_reference",
        "gripper_closed",
        "max_steps",
        "arm",
        "lift_position",
        "capture_group",
        "joint_names",
        "joint_positions",
        "joint_velocities",
        "target_body_world",
    ):
        assert getattr(fixed.waypoints[2], field) == getattr(moving, field)
    assert fixed.skill_id == template.skill_id
    assert report["range"] == {"start": "open_1", "end": "open_2", "count": 2}

    anchor_relative = compose_transform(
        invert_transform(_transform(anchor.target_body_world)), _transform(anchor.tcp_world)
    )
    fixed_relative = compose_transform(
        invert_transform(_transform(fixed.waypoints[2].target_body_world)),
        _transform(fixed.waypoints[2].tcp_world),
    )
    assert torch.allclose(fixed_relative, anchor_relative, atol=1.0e-9, rtol=0.0)


def test_correct_body_relative_waypoints_rejects_missing_pose_and_reversed_range():
    anchor = _waypoint("grasp", _pose(1.0), _pose())
    missing = _waypoint("open_1", _pose(2.0), _pose())
    missing = WaypointRecord(
        **{**missing.__dict__, "target_body_world": None}
    )
    template = _template((anchor, missing))

    with pytest.raises(ValueError, match="no target_body_world"):
        correct_body_relative_waypoints(template, anchor_name="grasp", start_name="open_1", end_name="open_1")
    with pytest.raises(ValueError, match="range is reversed"):
        correct_body_relative_waypoints(template, anchor_name="grasp", start_name="open_1", end_name="grasp")



def test_correct_body_relative_waypoints_skips_interleaved_other_arm_records():
    anchor = _waypoint("capture_000_left", _pose(1.0), _pose())
    right = _waypoint("capture_001_right", _pose(7.0), _pose(2.0), arm="right")
    left = _waypoint("capture_001_left", _pose(9.0), _pose(2.0))
    mixed = WaypointSkillTemplate(
        **{**_template((anchor, left)).__dict__, "arm": "mixed", "waypoints": (anchor, right, left)}
    )

    fixed, report = correct_body_relative_waypoints(
        mixed,
        anchor_name="capture_000_left",
        start_name="capture_001_right",
        end_name="capture_001_left",
    )

    assert fixed.waypoints[1] == right
    assert fixed.waypoints[2].tcp_world.position == pytest.approx((3.0, 0.0, 0.0))
    assert report["skipped_other_arm"] == ["capture_001_right"]
    assert report["range"]["count"] == 1


def test_correct_body_relative_waypoints_rejects_static_target_body_trajectory():
    anchor = _waypoint("grasp", _pose(1.0), _pose())
    first = _waypoint("open_1", _pose(2.0), _pose())
    second = _waypoint("open_2", _pose(3.0), _pose())

    with pytest.raises(ValueError, match="static USD pose"):
        correct_body_relative_waypoints(
            _template((anchor, first, second)),
            anchor_name="grasp",
            start_name="open_1",
            end_name="open_2",
        )


def test_patch_corrected_tcp_fields_preserves_every_other_json_value_exactly():
    anchor = _waypoint("grasp", _pose(1.0), _pose())
    moving = _waypoint("open_1", _pose(9.0, 9.0, 9.0), _pose(2.0))
    untouched = _waypoint("after", _pose(7.0), _pose(3.0), arm="right")
    template = WaypointSkillTemplate(
        **{
            **_template((anchor, moving)).__dict__,
            "arm": "mixed",
            "waypoints": (anchor, moving, untouched),
        }
    )
    source_payload = template.to_dict()
    # Deliberately use non-normalized numeric spellings in fields that must not change.
    source_payload["waypoints"][1]["base_world"]["quaternion_wxyz"] = [2.0, 0.0, 0.0, 0.0]
    source_payload["waypoints"][1]["target_body_world"]["quaternion_wxyz"] = [3.0, 0.0, 0.0, 0.0]
    original_moving = dict(source_payload["waypoints"][1])
    original_untouched = dict(source_payload["waypoints"][2])

    fixed, report = correct_body_relative_waypoints(
        template,
        anchor_name="grasp",
        start_name="open_1",
        end_name="open_1",
    )
    patched = patch_corrected_tcp_fields(source_payload, fixed, report)

    assert patched["waypoints"][2] == original_untouched
    for field, value in original_moving.items():
        if field not in {"tcp_world", "tcp_reference"}:
            assert patched["waypoints"][1][field] == value
    assert patched["waypoints"][1]["tcp_world"] != original_moving["tcp_world"]
