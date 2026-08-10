import math

import pytest
import torch

from robolab.core.skills.frames import (
    compose_transform,
    control_to_tcp_transform,
    invert_transform,
    object_relative_transform,
    pose_from_position_quaternion,
    pose_to_position_quaternion,
    tcp_to_control_transform,
    transform_local_pose,
    world_tcp_from_affordance,
)


def _pose(position, quaternion=(1.0, 0.0, 0.0, 0.0)):
    return pose_from_position_quaternion(
        torch.tensor(position, dtype=torch.float64),
        torch.tensor(quaternion, dtype=torch.float64),
    )


def _z_quaternion(angle):
    return (math.cos(angle / 2.0), 0.0, 0.0, math.sin(angle / 2.0))


def test_transform_round_trip_and_inverse():
    pose = _pose((0.4, -0.2, 0.7), _z_quaternion(math.pi / 3.0))
    recovered = compose_transform(pose, invert_transform(pose))
    assert torch.allclose(recovered, torch.eye(4, dtype=torch.float64), atol=1.0e-9, rtol=0.0)


def test_object_translation_moves_world_tcp_without_changing_local_pose():
    object_world_a = _pose((0.0, 0.0, 0.0))
    object_world_b = _pose((1.2, -0.3, 0.4))
    object_tcp = _pose((0.1, 0.2, 0.3), _z_quaternion(math.pi / 4.0))

    tcp_a = transform_local_pose(object_world_a, object_tcp)
    tcp_b = transform_local_pose(object_world_b, object_tcp)
    assert torch.allclose(tcp_b[:3, 3] - tcp_a[:3, 3], object_world_b[:3, 3], atol=1.0e-9, rtol=0.0)
    assert torch.allclose(object_relative_transform(object_world_b, tcp_b), object_tcp, atol=1.0e-9, rtol=0.0)


def test_object_rotation_rotates_position_and_orientation():
    object_world = _pose((0.0, 0.0, 0.0), _z_quaternion(math.pi / 2.0))
    object_tcp = _pose((1.0, 0.0, 0.0))
    tcp_world = transform_local_pose(object_world, object_tcp)
    assert torch.allclose(tcp_world[:3, 3], torch.tensor((0.0, 1.0, 0.0), dtype=torch.float64), atol=1.0e-9, rtol=0.0)
    _, tcp_quaternion = pose_to_position_quaternion(tcp_world)
    expected = torch.tensor(_z_quaternion(math.pi / 2.0), dtype=torch.float64)
    assert torch.allclose(tcp_quaternion.abs(), expected.abs(), atol=1.0e-9, rtol=0.0)


def test_reference_relative_base_pose_resolves_navigation_target():
    reference_world = _pose((2.0, 3.0, 0.0), _z_quaternion(math.pi / 2.0))
    base_reference = _pose((1.0, 0.0, 0.0), _z_quaternion(math.pi / 2.0))

    base_world = transform_local_pose(reference_world, base_reference)
    position, quaternion = pose_to_position_quaternion(base_world)

    assert torch.allclose(position, torch.tensor((2.0, 4.0, 0.0), dtype=torch.float64), atol=1.0e-9)
    assert torch.allclose(quaternion.abs(), torch.tensor(_z_quaternion(math.pi), dtype=torch.float64).abs(), atol=1.0e-9)


def test_pose_quaternion_round_trip_is_stable_at_pi_rotation_and_batch_shape():
    positions = torch.tensor(((0.0, 0.0, 0.0), (1.0, 2.0, 3.0)), dtype=torch.float64)
    quaternions = torch.tensor(
        ((_z_quaternion(math.pi)), _z_quaternion(-math.pi / 2.0)), dtype=torch.float64
    )
    transforms = pose_from_position_quaternion(positions, quaternions)
    recovered_positions, recovered_quaternions = pose_to_position_quaternion(transforms)
    assert torch.allclose(recovered_positions, positions, atol=1.0e-9, rtol=0.0)
    assert torch.allclose(recovered_quaternions.abs(), quaternions.abs(), atol=1.0e-9, rtol=0.0)


def test_affordance_chain_matches_explicit_composition():
    object_world = _pose((1.0, 2.0, 0.0), _z_quaternion(math.pi / 6.0))
    object_affordance = _pose((0.2, 0.0, 0.5), _z_quaternion(-math.pi / 6.0))
    affordance_tcp = _pose((0.0, 0.0, 0.1))
    expected = compose_transform(object_world, object_affordance, affordance_tcp)
    assert torch.allclose(
        world_tcp_from_affordance(object_world, object_affordance, affordance_tcp),
        expected,
        atol=1.0e-9,
        rtol=0.0,
    )


def test_tcp_control_conversion_supports_translation_and_rotation_offset():
    tcp_world = _pose((1.0, 0.0, 0.5), _z_quaternion(math.pi / 2.0))
    control_to_tcp = _pose((0.2, 0.0, 0.0), _z_quaternion(math.pi / 4.0))
    control_world = tcp_to_control_transform(tcp_world, control_to_tcp)
    recovered_tcp = control_to_tcp_transform(control_world, control_to_tcp)
    assert torch.allclose(recovered_tcp, tcp_world, atol=1.0e-9, rtol=0.0)


def test_rejects_malformed_inputs():
    with pytest.raises(ValueError, match="last dimension 4"):
        pose_from_position_quaternion(torch.zeros(3), torch.zeros(3))
    with pytest.raises(ValueError, match="non-zero"):
        pose_from_position_quaternion(torch.zeros(3), torch.zeros(4))
    with pytest.raises(ValueError, match="bottom row"):
        invert_transform(torch.eye(4, dtype=torch.float64).roll(1, dims=-1))
