from __future__ import annotations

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

from robolab.core.motion.frames import base_pose_to_world, world_pose_to_base
from robolab.core.motion.lift2_model import Lift2Kinematics, validate_arm
from robolab.core.runtime import IsaacLift2Runtime as RoboLabLift2Env


@pytest.fixture(scope="module")
def kinematics() -> Lift2Kinematics:
    return Lift2Kinematics()


def test_body4_base_transform_tracks_joint4_once(kinematics: Lift2Kinematics):
    lowered = kinematics.link_transform("body4", {"joint4": 0.0})
    raised = kinematics.link_transform("body4", {"joint4": 0.4498})

    np.testing.assert_allclose(
        lowered[:3, 3], np.array([0.094118, 0.0010067, 0.27]), atol=1.0e-9
    )
    np.testing.assert_allclose(raised[:2, 3], lowered[:2, 3], atol=1.0e-12)
    np.testing.assert_allclose(raised[2, 3] - lowered[2, 3], 0.4498, atol=1.0e-12)
    np.testing.assert_allclose(raised[:3, :3], np.eye(3), atol=1.0e-12)


@pytest.mark.parametrize("arm", [0, 1])
def test_both_arm_fk_include_fixed_joint4_once(
    kinematics: Lift2Kinematics, arm: int
):
    q_arm = np.array([0.1, -0.8, 0.4, -1.2, 0.3, 0.5])
    lowered = kinematics.forward(arm, q_arm, 0.0)
    raised = kinematics.forward(arm, q_arm, 0.4498)

    np.testing.assert_allclose(
        raised[:3, 3] - lowered[:3, 3],
        np.array([0.0, 0.0, 0.4498]),
        atol=1.0e-9,
    )
    np.testing.assert_allclose(raised[:3, :3], lowered[:3, :3], atol=1.0e-12)


@pytest.mark.parametrize("arm", [0, 1])
def test_both_arm_ik_solve_only_six_joints(
    kinematics: Lift2Kinematics, arm: int
):
    target_q = np.array([0.05, -0.55, 0.25, -0.9, 0.2, 0.35])
    target = kinematics.forward(arm, target_q, 0.4498)
    solved = kinematics.solve(arm, target, target_q + 0.02, 0.4498)

    assert solved.shape == (6,)
    reached = kinematics.forward(arm, solved, 0.4498)
    np.testing.assert_allclose(reached[:3, 3], target[:3, 3], atol=0.03)
    orientation_error = Rotation.from_matrix(
        target[:3, :3] @ reached[:3, :3].T
    ).magnitude()
    assert orientation_error <= np.deg2rad(12.0)


def test_ik_multistart_recovers_from_bad_local_branch(
    kinematics: Lift2Kinematics,
):
    """A fixed regression pose that the former single-start solver missed."""

    target_q = np.array(
        [
            2.759563541592602,
            1.019570285518161,
            1.7367812838365035,
            -0.5940016521826326,
            0.6226131424614751,
            -1.4077382267869565,
        ]
    )
    q4 = 0.4498
    target = kinematics.forward(0, target_q, q4)
    initial = np.asarray(
        [0.0, 0.0, 0.766, -0.963, 0.0, 0.0], dtype=np.float64
    )

    solution = kinematics.solve(0, target, initial, q4)
    reached = kinematics.forward(0, solution, q4)
    diagnostics = kinematics.last_solve_diagnostics

    assert diagnostics is not None
    assert diagnostics["status"] == "success"
    assert diagnostics["attempt_count"] > 1
    assert diagnostics["selected_attempt"]["seed_index"] > 0
    np.testing.assert_allclose(reached[:3, 3], target[:3, 3], atol=1.0e-3)
    orientation_error = Rotation.from_matrix(
        target[:3, :3] @ reached[:3, :3].T
    ).magnitude()
    assert orientation_error <= np.deg2rad(1.0)


def test_ik_restart_seeds_are_deterministic_and_start_from_current_state(
    kinematics: Lift2Kinematics,
):
    lower, upper = kinematics._limits[0]
    current = np.array([0.1, 0.4, 0.8, -0.6, 0.2, -0.3])

    first = kinematics._candidate_seeds(current, lower, upper)
    second = kinematics._candidate_seeds(current, lower, upper)

    assert len(first) > 3
    np.testing.assert_allclose(first[0], current)
    assert len(first) == len(second)
    for first_seed, second_seed in zip(first, second, strict=True):
        np.testing.assert_allclose(first_seed, second_seed)
        assert np.all(first_seed > lower)
        assert np.all(first_seed < upper)


@pytest.mark.parametrize("arm", [-1, 2, True, "left"])
def test_invalid_arm_is_rejected(arm):
    with pytest.raises(ValueError, match="arm must be 0"):
        validate_arm(arm)


def test_world_base_pose_round_trip_uses_wxyz():
    base_position = np.array([3.0, 4.0, 0.25])
    base_quaternion_xyzw = Rotation.from_euler("z", 90.0, degrees=True).as_quat()
    base_quaternion = base_quaternion_xyzw[[3, 0, 1, 2]]
    position_world = np.array([3.0, 5.0, 0.75])

    position_base, quaternion_base = world_pose_to_base(
        position_world,
        base_quaternion,
        base_position,
        base_quaternion,
    )
    recovered_position, recovered_quaternion = base_pose_to_world(
        position_base,
        quaternion_base,
        base_position,
        base_quaternion,
    )

    np.testing.assert_allclose(position_base, np.array([1.0, 0.0, 0.5]), atol=1e-12)
    np.testing.assert_allclose(quaternion_base, np.array([1.0, 0.0, 0.0, 0.0]), atol=1e-12)
    np.testing.assert_allclose(recovered_position, position_world, atol=1e-12)
    np.testing.assert_allclose(recovered_quaternion, base_quaternion, atol=1e-12)


def test_head_camera_pose_uses_parent_fk_instead_of_sensor_world_pose(
    kinematics: Lift2Kinematics,
):
    bridge = object.__new__(RoboLabLift2Env)
    robot = SimpleNamespace(
        joint_names=["joint4"],
        data=SimpleNamespace(joint_pos=torch.tensor([[0.4498]], dtype=torch.float64)),
    )
    bridge.env = SimpleNamespace(scene={"robot": robot}, device="cpu")
    bridge._kinematics = kinematics
    bridge._torch = torch
    bridge._math = SimpleNamespace(
        convert_camera_frame_orientation_convention=lambda quaternion, **_: quaternion.clone()
    )
    sensor = SimpleNamespace(
        cfg=SimpleNamespace(
            prim_path="/World/envs/env_0/robot/Geometry/body4/head_camera",
            offset=SimpleNamespace(
                pos=(0.15, 0.0, 0.55),
                rot=(1.0, 0.0, 0.0, 0.0),
                convention="ros",
            ),
        )
    )

    position, quaternion = bridge._camera_pose_base(sensor)

    np.testing.assert_allclose(
        position, np.array([0.244118, 0.0010067, 1.2698]), atol=1.0e-9
    )
    np.testing.assert_allclose(quaternion, np.array([1.0, 0.0, 0.0, 0.0]), atol=1e-12)


@pytest.mark.parametrize("arm,changed_slice,preserved_slice", [(0, slice(4, 10), slice(10, 16)), (1, slice(10, 16), slice(4, 10))])
def test_bridge_world_ik_returns_20d_and_preserves_other_arm(
    arm: int, changed_slice: slice, preserved_slice: slice
):
    bridge = object.__new__(RoboLabLift2Env)
    current = np.arange(20, dtype=np.float64)
    bridge.get_joint_positions = lambda: current.copy()
    bridge.get_arm_joint_positions = lambda selected: current[
        slice(4, 10) if selected == 0 else slice(10, 16)
    ]
    bridge.get_joint4_position = lambda: 0.45
    bridge._world_pose_to_base = lambda position, quaternion: (
        np.asarray(position), np.asarray(quaternion)
    )
    bridge._kinematics = SimpleNamespace(
        solve_arm_and_lift=lambda selected, target, seed, q4: (
            np.full(6, 20.0 + selected), 0.25
        )
    )

    result = bridge.solve_lift2_ik_world(
        np.array([0.5, 0.1, 0.9]), np.array([1.0, 0.0, 0.0, 0.0]), arm=arm
    )

    assert result.shape == (20,)
    np.testing.assert_allclose(result[changed_slice], 20.0 + arm)
    np.testing.assert_allclose(result[preserved_slice], current[preserved_slice])
    np.testing.assert_allclose(result[:3], current[:3])
    assert result[3] == pytest.approx(0.25)
    np.testing.assert_allclose(result[16:], current[16:])
