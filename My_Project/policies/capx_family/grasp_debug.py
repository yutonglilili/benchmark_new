"""Lightweight 2D visualization for Contact-GraspNet pose candidates."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial.transform import Rotation


_BEST_COLOR = (255, 48, 48)
_OTHER_COLOR = (48, 136, 255)
_PANEL_BACKGROUND = (24, 24, 28)


def _project(point_camera: np.ndarray, intrinsics: np.ndarray) -> tuple[float, float] | None:
    point = np.asarray(point_camera, dtype=np.float64).reshape(3)
    if not np.all(np.isfinite(point)) or point[2] <= 1.0e-6:
        return None
    pixel = np.asarray(intrinsics, dtype=np.float64).reshape(3, 3) @ point
    return float(pixel[0] / pixel[2]), float(pixel[1] / pixel[2])


def _draw_camera_segment(
    draw: ImageDraw.ImageDraw,
    start_camera: np.ndarray,
    end_camera: np.ndarray,
    intrinsics: np.ndarray,
    *,
    color: tuple[int, int, int],
    width: int,
) -> None:
    start_pixel = _project(start_camera, intrinsics)
    end_pixel = _project(end_camera, intrinsics)
    if start_pixel is not None and end_pixel is not None:
        draw.line((start_pixel, end_pixel), fill=color, width=width)


def _draw_parallel_gripper(
    draw: ImageDraw.ImageDraw,
    pose_camera: np.ndarray,
    intrinsics: np.ndarray,
    *,
    color: tuple[int, int, int],
    width: int,
    jaw_half_width_m: float,
    finger_length_m: float,
) -> None:
    """Draw a small parallel-jaw gripper instead of ambiguous XYZ axes.

    Contact-GraspNet defines local +X as the opening direction and local +Z as
    the approach direction.  The projected glyph is therefore a U-shaped pair
    of fingers plus a short wrist stem aligned with those two directions.
    """

    pose = np.asarray(pose_camera, dtype=np.float64).reshape(4, 4)
    origin = pose[:3, 3]
    opening = pose[:3, 0]
    approach = pose[:3, 2]

    palm_center = origin - 0.012 * approach
    left_base = palm_center + jaw_half_width_m * opening
    right_base = palm_center - jaw_half_width_m * opening
    left_tip = left_base + finger_length_m * approach
    right_tip = right_base + finger_length_m * approach
    wrist_back = palm_center - 0.035 * approach

    segments = (
        (left_base, right_base),
        (left_base, left_tip),
        (right_base, right_tip),
        (wrist_back, palm_center),
    )
    for start, end in segments:
        _draw_camera_segment(
            draw,
            start,
            end,
            intrinsics,
            color=color,
            width=width,
        )

    for tip in (left_tip, right_tip):
        pixel = _project(tip, intrinsics)
        if pixel is not None:
            radius = max(2, width)
            draw.ellipse(
                (
                    pixel[0] - radius,
                    pixel[1] - radius,
                    pixel[0] + radius,
                    pixel[1] + radius,
                ),
                fill=color,
            )


def _matrix_pose_6d(transform: np.ndarray) -> np.ndarray:
    transform = np.asarray(transform, dtype=np.float64).reshape(4, 4)
    rpy_deg = Rotation.from_matrix(transform[:3, :3]).as_euler("xyz", degrees=True)
    return np.concatenate((transform[:3, 3], rpy_deg))


def _object_pose_6d(pose_wxyz: np.ndarray) -> np.ndarray:
    pose = np.asarray(pose_wxyz, dtype=np.float64).reshape(7)
    rpy_deg = Rotation.from_quat(pose[[4, 5, 6, 3]]).as_euler("xyz", degrees=True)
    return np.concatenate((pose[:3], rpy_deg))


def _format_pose(title: str, pose_6d: np.ndarray | None) -> list[str]:
    if pose_6d is None:
        return [title, "  unavailable"]
    pose = np.asarray(pose_6d, dtype=np.float64).reshape(6)
    return [
        title,
        f"  xyz m: {pose[0]: .4f}  {pose[1]: .4f}  {pose[2]: .4f}",
        f"  rpy deg: {pose[3]: .2f}  {pose[4]: .2f}  {pose[5]: .2f}",
    ]


def render_grasp_candidates(
    rgb: np.ndarray,
    grasp_poses_camera: np.ndarray,
    grasp_scores: np.ndarray,
    intrinsics: np.ndarray,
    *,
    segmentation: np.ndarray | None = None,
    camera_to_base: np.ndarray | None = None,
    target_object_name: str | None = None,
    target_object_pose_wxyz: np.ndarray | None = None,
    top_k: int = 5,
    jaw_half_width_m: float = 0.035,
    finger_length_m: float = 0.055,
    panel_width_px: int = 410,
) -> Image.Image:
    """Project the top Contact-GraspNet grasps and append their 6D context.

    The highest raw GraspNet score is red and the remaining candidates are
    blue. Grasp 6D values are reported in the Lift2 ``base_link`` frame when
    ``camera_to_base`` is supplied; rotations are XYZ roll/pitch/yaw degrees.
    """

    image_array = np.asarray(rgb)[..., :3].copy()
    if image_array.dtype != np.uint8:
        scale = 255.0 if np.nanmax(image_array) <= 1.0 else 1.0
        image_array = np.clip(image_array * scale, 0, 255).astype(np.uint8)

    if segmentation is not None:
        mask = np.asarray(segmentation).squeeze().astype(bool)
        if mask.shape == image_array.shape[:2]:
            tint = np.array([255, 220, 0], dtype=np.float64)
            image_array[mask] = np.clip(
                0.72 * image_array[mask] + 0.28 * tint, 0, 255
            ).astype(np.uint8)

    poses = np.asarray(grasp_poses_camera, dtype=np.float64).reshape(-1, 4, 4)
    scores = np.asarray(grasp_scores, dtype=np.float64).reshape(-1)
    if len(poses) != len(scores):
        raise ValueError(
            f"Expected one score per grasp pose, got {len(poses)} poses and {len(scores)} scores"
        )

    scene_image = Image.fromarray(image_array)
    draw = ImageDraw.Draw(scene_image)
    order = np.argsort(scores)[::-1][: max(1, int(top_k))] if len(poses) else []

    # Draw weaker candidates first so the red best grasp remains visible.
    for rank, index in reversed(list(enumerate(order))):
        is_best = rank == 0
        color = _BEST_COLOR if is_best else _OTHER_COLOR
        width = 4 if is_best else 2
        _draw_parallel_gripper(
            draw,
            poses[index],
            intrinsics,
            color=color,
            width=width,
            jaw_half_width_m=jaw_half_width_m,
            finger_length_m=finger_length_m,
        )

        origin_pixel = _project(poses[index, :3, 3], intrinsics)
        if origin_pixel is not None:
            draw.text(
                (origin_pixel[0] + 5, origin_pixel[1] + 3),
                f"#{rank + 1} {scores[index]:.3f}",
                fill=color,
                stroke_width=2,
                stroke_fill=(0, 0, 0),
            )

    panel_width = max(320, int(panel_width_px))
    output = Image.new(
        "RGB",
        (scene_image.width + panel_width, scene_image.height),
        _PANEL_BACKGROUND,
    )
    output.paste(scene_image, (0, 0))
    panel = ImageDraw.Draw(output)

    lines = [
        "Contact-GraspNet top grasps",
        "RED = highest score; BLUE = other top-5",
        "Gripper: opening=X, approach=Z",
        "",
    ]
    if len(order):
        best_index = int(order[0])
        best_transform = poses[best_index]
        grasp_frame = "camera"
        if camera_to_base is not None:
            best_transform = (
                np.asarray(camera_to_base, dtype=np.float64).reshape(4, 4)
                @ best_transform
            )
            grasp_frame = "base_link"
        lines.append(f"Best score: {scores[best_index]:.6f}")
        lines.extend(_format_pose(f"Best grasp 6D ({grasp_frame}, CG frame)", _matrix_pose_6d(best_transform)))
    else:
        lines.extend(("No GraspNet candidates", "", "Best grasp 6D", "  unavailable"))

    lines.append("")
    object_title = "Target object 6D (base_link)"
    if target_object_name:
        object_title += f": {target_object_name}"
    object_pose_6d = (
        None
        if target_object_pose_wxyz is None
        else _object_pose_6d(target_object_pose_wxyz)
    )
    lines.extend(_format_pose(object_title, object_pose_6d))
    lines.extend(("", "6D convention: x y z / roll pitch yaw", "Angles shown in degrees"))

    panel.multiline_text(
        (scene_image.width + 14, 14),
        "\n".join(lines),
        fill=(245, 245, 245),
        spacing=6,
    )
    return output
