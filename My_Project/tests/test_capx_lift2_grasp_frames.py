from __future__ import annotations

import sys
import types
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CAPX_ROOT = PROJECT_ROOT / "policies" / "cap-x"
for path in (PROJECT_ROOT, CAPX_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

# Avoid CaP-X's eager imports of unrelated robot integrations in pure unit tests.
if "capx.integrations" not in sys.modules:
    package = types.ModuleType("capx.integrations")
    package.__path__ = [str(CAPX_ROOT / "capx" / "integrations")]
    sys.modules["capx.integrations"] = package

from capx.integrations.lift2.frames import (
    CONTACT_GRASP_GRIPPER_DEPTH,
    CONTACT_GRASP_TO_LIFT2_TCP,
    contact_grasp_camera_to_tcp_world,
)


def test_contact_grasp_has_one_deterministic_lift2_tcp_mapping():
    capx_rotation = Rotation.from_euler("xyz", [31.0, -47.0, 83.0], degrees=True)
    transform_camera_grasp = np.eye(4)
    transform_camera_grasp[:3, :3] = capx_rotation.as_matrix()
    transform_camera_grasp[:3, 3] = [0.1, -0.2, 0.8]

    result = contact_grasp_camera_to_tcp_world(
        np.eye(4), transform_camera_grasp
    )
    expected = capx_rotation.as_matrix() @ CONTACT_GRASP_TO_LIFT2_TCP
    expected_position = (
        transform_camera_grasp[:3, 3]
        + capx_rotation.as_matrix()
        @ np.array([0.0, 0.0, CONTACT_GRASP_GRIPPER_DEPTH])
    )

    np.testing.assert_allclose(result[:3, :3], expected, atol=1.0e-12)
    np.testing.assert_allclose(result[:3, 3], expected_position)
    np.testing.assert_allclose(result[:3, 0], capx_rotation.as_matrix()[:, 2])
    np.testing.assert_allclose(result[:3, 1], capx_rotation.as_matrix()[:, 0])
    np.testing.assert_allclose(result[:3, 2], capx_rotation.as_matrix()[:, 1])
    np.testing.assert_allclose(np.linalg.det(result[:3, :3]), 1.0, atol=1.0e-12)


def test_contact_grasp_origin_advances_to_lift2_finger_baseline():
    transform_camera_grasp = np.eye(4)
    transform_camera_grasp[:3, 3] = [0.1, 0.2, 0.8]

    result = contact_grasp_camera_to_tcp_world(
        np.eye(4), transform_camera_grasp
    )

    np.testing.assert_allclose(
        result[:3, 3],
        np.array([0.1, 0.2, 0.8 + CONTACT_GRASP_GRIPPER_DEPTH]),
    )
    # Contact-GraspNet +Z becomes Lift2 TCP +X after the frame rotation.
    np.testing.assert_allclose(result[:3, 0], np.array([0.0, 0.0, 1.0]))


def test_top_down_contact_grasp_maps_to_top_down_lift2_tcp_x_axis():
    transform_camera_grasp = np.eye(4)
    transform_camera_grasp[:3, :3] = np.column_stack(
        (
            np.array([1.0, 0.0, 0.0]),
            np.array([0.0, -1.0, 0.0]),
            np.array([0.0, 0.0, -1.0]),
        )
    )

    result = contact_grasp_camera_to_tcp_world(
        np.eye(4), transform_camera_grasp
    )

    np.testing.assert_allclose(result[:3, 0], np.array([0.0, 0.0, -1.0]))
