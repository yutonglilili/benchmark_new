from __future__ import annotations

import sys
from pathlib import Path

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.core.runtime.grasp_debug import render_grasp_candidates


def test_render_grasp_candidates_draws_top_five_grippers_and_pose_panel():
    rgb = np.zeros((100, 120, 3), dtype=np.uint8)
    intrinsics = np.array([[100.0, 0.0, 60.0], [0.0, 100.0, 50.0], [0.0, 0.0, 1.0]])
    poses = np.repeat(np.eye(4, dtype=np.float64)[None], 6, axis=0)
    poses[:, 0, 3] = np.linspace(-0.25, 0.25, len(poses))
    poses[:, 2, 3] = 1.0
    mask = np.zeros((100, 120), dtype=bool)
    mask[45:55, 55:65] = True

    image = render_grasp_candidates(
        rgb,
        poses,
        np.array([0.2, 0.9, 0.4, 0.8, 0.7, 0.6]),
        intrinsics,
        segmentation=mask,
        camera_to_base=np.eye(4),
        target_object_name="model_apple_01",
        target_object_pose_wxyz=np.array([0.1, 0.2, 0.3, 1.0, 0.0, 0.0, 0.0]),
    )

    rendered = np.asarray(image)
    assert rendered.shape[0] == rgb.shape[0]
    assert rendered.shape[1] > rgb.shape[1]
    assert rendered.shape[2] == 3
    assert rendered.dtype == np.uint8
    scene = rendered[:, : rgb.shape[1]]
    assert np.any(np.all(scene == (255, 48, 48), axis=-1))
    assert np.any(np.all(scene == (48, 136, 255), axis=-1))


def test_render_grasp_candidates_handles_no_candidates():
    image = render_grasp_candidates(
        np.zeros((40, 60, 3), dtype=np.uint8),
        np.empty((0, 4, 4), dtype=np.float64),
        np.empty((0,), dtype=np.float64),
        np.eye(3),
    )

    assert image.size[0] > 60
    assert image.size[1] == 40


def test_render_grasp_candidates_draws_simple_and_roll_variants():
    rgb = np.zeros((120, 160, 3), dtype=np.uint8)
    intrinsics = np.array(
        [[120.0, 0.0, 80.0], [0.0, 120.0, 60.0], [0.0, 0.0, 1.0]]
    )
    extras = np.repeat(np.eye(4, dtype=np.float64)[None], 3, axis=0)
    extras[:, 2, 3] = 1.0
    extras[:, 0, 3] = [-0.3, 0.0, 0.3]

    image = render_grasp_candidates(
        rgb,
        np.empty((0, 4, 4), dtype=np.float64),
        np.empty((0,), dtype=np.float64),
        intrinsics,
        additional_poses_camera=extras,
        additional_labels=("simple", "+90", "-90"),
    )

    scene = np.asarray(image)[:, : rgb.shape[1]]
    assert np.any(np.all(scene == (46, 204, 113), axis=-1))
    assert np.any(np.all(scene == (255, 145, 36), axis=-1))
    assert np.any(np.all(scene == (255, 190, 48), axis=-1))
