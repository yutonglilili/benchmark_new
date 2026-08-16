"""Native CaP-X tools for the ARX Lift2 mobile dual-arm robot."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import open3d as o3d
from PIL import Image
from scipy.spatial import ConvexHull

from capx.integrations.base_api import ApiBase
from capx.integrations.lift2.frames import (
    contact_grasp_camera_to_tcp_world,
    decompose_pose_matrix,
)
from capx.integrations.lift2.kinematics import validate_arm
from capx.integrations.vision.graspnet import init_contact_graspnet
from capx.integrations.vision.molmo import init_molmo
from capx.integrations.vision.sam3 import init_sam3, init_sam3_point_prompt
from capx.utils.video_utils import _write_video


def _mask_overlay(rgb: np.ndarray, masks: list[np.ndarray]) -> np.ndarray:
    image = np.asarray(rgb)[..., :3].astype(np.float64, copy=True)
    if image.max(initial=0.0) <= 1.0:
        image *= 255.0
    color = np.array([255.0, 210.0, 0.0])
    for mask in masks:
        selected = np.asarray(mask).squeeze().astype(bool)
        if selected.shape == image.shape[:2]:
            image[selected] = 0.7 * image[selected] + 0.3 * color
    return np.clip(image, 0, 255).astype(np.uint8)


def _segmented_world_points(camera: dict[str, Any], mask: np.ndarray) -> np.ndarray:
    depth = np.asarray(camera["images"]["depth"], dtype=np.float64).squeeze()
    selected = np.asarray(mask).squeeze().astype(bool)
    if selected.shape != depth.shape:
        raise ValueError(
            f"Segmentation shape {selected.shape} does not match depth shape {depth.shape}"
        )
    valid = selected & np.isfinite(depth) & (depth > 1.0e-5)
    rows, cols = np.nonzero(valid)
    if len(rows) < 3:
        raise RuntimeError("Segmentation contains fewer than three valid depth pixels")
    z = depth[rows, cols]
    intrinsics = np.asarray(camera["intrinsics"], dtype=np.float64).reshape(3, 3)
    x = (cols - intrinsics[0, 2]) * z / intrinsics[0, 0]
    y = (rows - intrinsics[1, 2]) * z / intrinsics[1, 1]
    points_camera = np.column_stack((x, y, z))
    transform_world_camera = np.asarray(camera["pose_mat"], dtype=np.float64).reshape(4, 4)
    return (
        points_camera @ transform_world_camera[:3, :3].T
        + transform_world_camera[:3, 3]
    )


class Lift2ControlApi(ApiBase):
    """Control and perception tools for ARX Lift2 without Franka compatibility."""

    def __init__(self, env) -> None:
        super().__init__(env)
        resources = getattr(env, "_capx_lift2_perception_resources", None)
        if resources is None:
            resources = {
                "sam3_seg_fn": init_sam3(),
                "sam3_point_prompt_fn": init_sam3_point_prompt(),
                "grasp_net_plan_fn": init_contact_graspnet(),
                "molmo_point_fn": init_molmo(),
            }
            setattr(env, "_capx_lift2_perception_resources", resources)
        for name, resource in resources.items():
            setattr(self, name, resource)

    def functions(self) -> dict[str, Any]:
        return {
            "get_env_observation": self.get_env_observation,
            "segment_sam3_text_prompt": self.segment_sam3_text_prompt,
            "segment_sam3_point_prompt": self.segment_sam3_point_prompt,
            "point_prompt_molmo": self.point_prompt_molmo,
            "get_sam3_mask": self.get_sam3_mask,
            "sample_grasp_pose": self.sample_grasp_pose,
            "grasp_object": self.grasp_object,
            "get_object_pose": self.get_object_pose,
            "find_object_base_rotate": self.find_object_base_rotate,
            "get_navigation_pose": self.get_navigation_pose,
            "get_robot_position": self.get_robot_position,
            "navigate_to_pose": self.navigate_to_pose,
            "get_lift_position": self.get_lift_position,
            "move_lift": self.move_lift,
            "get_current_joint_positions": self.get_current_joint_positions,
            "get_current_eef_pose": self.get_current_eef_pose,
            "get_robot_relative_eef_pose": self.get_robot_relative_eef_pose,
            "solve_ik": self.solve_ik,
            "move_to_joint_positions": self.move_to_joint_positions,
            "move_hand": self.move_hand,
            "lift_arm": self.lift_arm,
            "open_gripper": self.open_gripper,
            "close_gripper": self.close_gripper,
            "check_object_in_hand": self.check_object_in_hand,
            "save_current_observation": self.save_current_observation,
            "write_video": self.write_video,
        }

    def get_env_observation(self) -> tuple[np.ndarray, np.ndarray]:
        """Return the current head-camera RGB and metric depth images.

        Returns:
            A tuple ``(rgb, depth)`` with RGB shape ``(H, W, 3)`` and metric
            depth shape ``(H, W)``. Use the explicit state tools for joints,
            TCP poses and mobile-base pose.
        """

        camera = self._env.get_camera_observation("head_camera")
        return camera["images"]["rgb"], np.asarray(
            camera["images"]["depth"], dtype=np.float32
        ).squeeze()

    def segment_sam3_text_prompt(
        self, rgb: np.ndarray, text_prompt: str
    ) -> list[dict[str, Any]]:
        """Segment objects in an RGB image from a text prompt."""

        results = self.sam3_seg_fn(np.asarray(rgb), text_prompt=text_prompt)
        masks = [result["mask"] for result in results if result.get("score", 0.0) > 0.05]
        if masks and hasattr(self._env, "set_sam3_mask"):
            self._env.set_sam3_mask(_mask_overlay(rgb, masks))
        return results

    def segment_sam3_point_prompt(
        self, rgb: np.ndarray, point_coords: tuple[float, float]
    ) -> list[dict[str, Any]]:
        """Segment the object at pixel ``(x, y)`` in an RGB image."""

        results = self.sam3_point_prompt_fn(
            Image.fromarray(np.asarray(rgb)), point_coords
        )
        masks = [result["mask"] for result in results if result.get("score", 0.0) > 0.05]
        if masks and hasattr(self._env, "set_sam3_mask"):
            self._env.set_sam3_mask(_mask_overlay(rgb, masks))
        return results

    def point_prompt_molmo(
        self, image: np.ndarray, text_prompt: str
    ) -> dict[str, tuple[int | None, int | None]]:
        """Return Molmo pixel coordinates for one natural-language object query."""

        return self.molmo_point_fn(
            Image.fromarray(np.asarray(image)), objects=[text_prompt]
        )

    def get_sam3_mask(self, object_name: str) -> np.ndarray:
        """Return the best SAM3 binary mask in the current head view.

        Args:
            object_name: Natural-language description of the object.

        Returns:
            Boolean image mask for the highest-score instance.
        """

        camera = self._env.get_camera_observation("head_camera")
        results = self.segment_sam3_text_prompt(
            camera["images"]["rgb"], object_name
        )
        if not results:
            raise RuntimeError(f"SAM3 found no instance for {object_name!r}")
        best = max(results, key=lambda item: float(item.get("score", 0.0)))
        return np.asarray(best["mask"], dtype=bool).squeeze()

    def _plan_grasp(
        self,
        depth: np.ndarray,
        intrinsics: np.ndarray,
        segmentation: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return internal Contact-GraspNet candidates and scores."""

        depth = np.asarray(depth).squeeze()
        segmentation = np.asarray(segmentation).squeeze().astype(np.uint8)
        poses, scores, _ = self.grasp_net_plan_fn(
            depth,
            np.asarray(intrinsics),
            segmentation,
            1,
            z_range=[0.2, 3.5],
            forward_passes=3,
        )
        return np.asarray(poses, dtype=np.float64), np.asarray(
            scores, dtype=np.float64
        )

    def sample_grasp_pose(
        self, object_name: str, arm: int = 0, retreat_distance: float = 0.10
    ) -> tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray]]]:
        """Return pregrasp/grasp candidate lists as Lift2 world-frame TCP poses.

        Args:
            object_name: Natural-language SAM3 object description.
            arm: ``0`` for the left arm or ``1`` for the right arm.
            retreat_distance: Pregrasp retreat opposite TCP local ``+X``, in meters.
        """

        validate_arm(arm)
        if retreat_distance <= 0.0:
            raise ValueError("retreat_distance must be positive")
        camera = self._env.get_camera_observation("head_camera")
        rgb = camera["images"]["rgb"]
        results = self.segment_sam3_text_prompt(rgb, object_name)
        if not results:
            raise RuntimeError(f"SAM3 found no instance for {object_name!r}")
        best_segmentation = max(
            results, key=lambda item: float(item.get("score", 0.0))
        )
        poses_camera, scores = self._plan_grasp(
            camera["images"]["depth"],
            camera["intrinsics"],
            best_segmentation["mask"],
        )
        if len(scores) == 0:
            raise RuntimeError(f"Contact-GraspNet found no grasp for {object_name!r}")
        if hasattr(self._env, "save_grasp_debug"):
            self._env.save_grasp_debug(
                poses_camera,
                scores,
                camera["intrinsics"],
                best_segmentation["mask"],
            )
        best_index = int(np.argmax(scores))
        transform_world_tcp = contact_grasp_camera_to_tcp_world(
            camera["pose_mat"], poses_camera[best_index]
        )
        grasp_position, grasp_quaternion = decompose_pose_matrix(transform_world_tcp)
        pregrasp_position = (
            grasp_position - float(retreat_distance) * transform_world_tcp[:3, 0]
        )
        return (
            [(pregrasp_position, grasp_quaternion.copy())],
            [(grasp_position, grasp_quaternion)],
        )

    def grasp_object(
        self,
        pregrasp_pose: tuple[np.ndarray, np.ndarray],
        grasp_pose: tuple[np.ndarray, np.ndarray],
        object_name: str,
        arm: int = 0,
    ) -> None:
        """Open one gripper, move to world-frame pregrasp/grasp poses, then close it."""

        del object_name
        validate_arm(arm)
        self.open_gripper(arm)
        self.move_hand(pregrasp_pose, arm)
        self.move_hand(grasp_pose, arm)
        self.close_gripper(arm)
        self.lift_arm(arm)

    def get_object_pose(
        self, object_name: str, return_bbox_extent: bool = False
    ) -> tuple[
        np.ndarray,
        np.ndarray,
        np.ndarray | None,
        np.ndarray,
        o3d.geometry.OrientedBoundingBox,
    ]:
        """Estimate R1Pro-compatible object geometry in the Isaac world frame.

        The quaternion describes the object's PCA frame, not a Lift2 TCP
        orientation. Do not pass it to ``move_hand`` as a grasp/place tool
        orientation.
        """

        camera = self._env.get_camera_observation("head_camera")
        results = self.segment_sam3_text_prompt(camera["images"]["rgb"], object_name)
        if not results:
            raise RuntimeError(f"SAM3 found no instance for {object_name!r}")
        mask = max(results, key=lambda item: float(item.get("score", 0.0)))["mask"]
        points = _segmented_world_points(camera, mask)
        center = np.median(points, axis=0)
        centered = points - center
        _, _, axes = np.linalg.svd(centered, full_matrices=False)
        rotation = axes.T
        if np.linalg.det(rotation) < 0.0:
            rotation[:, -1] *= -1.0
        projections = centered @ rotation
        extent = np.ptp(projections, axis=0)
        transform = np.eye(4, dtype=np.float64)
        transform[:3, :3] = rotation
        transform[:3, 3] = center
        position, quaternion = decompose_pose_matrix(transform)
        obb = o3d.geometry.OrientedBoundingBox(
            center.astype(np.float64),
            rotation.astype(np.float64),
            extent.astype(np.float64),
        )
        return (
            position,
            quaternion,
            extent if return_bbox_extent else None,
            points,
            obb,
        )

    def get_navigation_pose(
        self, table_points_world: np.ndarray, object_points_world: np.ndarray
    ) -> tuple[float, float, float]:
        """Compute an R1Pro-style base goal outside the nearest table edge."""

        table = np.asarray(table_points_world, dtype=np.float64)
        target = np.asarray(object_points_world, dtype=np.float64)
        if table.ndim != 2 or table.shape[1] < 3 or len(table) < 3:
            raise ValueError("table_points_world must contain at least three XYZ points")
        if target.ndim != 2 or target.shape[1] < 3 or len(target) < 1:
            raise ValueError("object_points_world must contain at least one XYZ point")
        table_xy = table[:, :2]
        hull = ConvexHull(table_xy)
        polygon = table_xy[hull.vertices]
        table_center = polygon.mean(axis=0)
        object_xy = np.median(target[:, :2], axis=0)

        best_distance = np.inf
        best_point = None
        best_edge = None
        for index, start in enumerate(polygon):
            end = polygon[(index + 1) % len(polygon)]
            edge = end - start
            denominator = float(np.dot(edge, edge))
            if denominator <= 1.0e-12:
                continue
            fraction = float(
                np.clip(np.dot(object_xy - start, edge) / denominator, 0.0, 1.0)
            )
            point = start + fraction * edge
            distance = float(np.linalg.norm(point - object_xy))
            if distance < best_distance:
                best_distance = distance
                best_point = point
                best_edge = edge
        if best_point is None or best_edge is None:
            raise ValueError("table point cloud has no usable XY hull edge")

        edge_unit = best_edge / np.linalg.norm(best_edge)
        normal = np.array([-edge_unit[1], edge_unit[0]])
        if np.dot(normal, table_center - best_point) >= 0.0:
            normal = -normal
        base_xy = best_point + 0.30 * normal
        yaw = float(
            np.arctan2(object_xy[1] - base_xy[1], object_xy[0] - base_xy[0])
        )
        return float(base_xy[0]), float(base_xy[1]), yaw

    def find_object_base_rotate(self, object_name: str) -> bool:
        """Rotate the mobile base in place until SAM3 detects an object."""

        position, _, yaw = self.get_robot_position()
        for offset in np.arange(0.0, 2.0 * np.pi, 0.5):
            self.navigate_to_pose((position[0], position[1], yaw + float(offset)))
            camera = self._env.get_camera_observation("head_camera")
            if self.segment_sam3_text_prompt(camera["images"]["rgb"], object_name):
                return True
        return False

    def get_robot_position(self) -> tuple[np.ndarray, np.ndarray, float]:
        """Return Lift2 base position, WXYZ quaternion and yaw in Isaac world coordinates."""

        return self._env.get_base_pose_world()

    def get_lift_position(self) -> float:
        """Return the current Lift2 dual-arm platform height joint position."""

        return float(self._env.get_lift_position())

    def move_lift(self, target_position: float, max_steps: int = 240) -> bool:
        """Move the Lift2 dual-arm platform to one valid joint position."""

        return bool(self._env.move_lift(target_position, max_steps=max_steps))

    def navigate_to_pose(self, pose_xyyaw_world: tuple[float, float, float]) -> bool:
        """Drive the Lift2 base to an absolute ``(world_x, world_y, world_yaw)`` pose."""

        return bool(self._env.navigate_to_pose(pose_xyyaw_world))

    def get_current_joint_positions(self) -> np.ndarray:
        """Return 12 arm joints: left six followed by right six; ``joint4`` is excluded."""

        return self._env.get_dual_arm_joint_positions()

    def get_current_eef_pose(self, arm: int = 0) -> tuple[np.ndarray, np.ndarray]:
        """Return the selected Lift2 TCP pose in world XYZ and WXYZ."""

        validate_arm(arm)
        return self._env.get_tcp_pose_world(arm)

    def get_robot_relative_eef_pose(self, arm: int = 0) -> np.ndarray:
        """Return selected TCP pose relative to current ``base_link`` as XYZ plus WXYZ."""

        validate_arm(arm)
        position, quaternion = self._env.get_tcp_pose_base(arm)
        return np.concatenate((position, quaternion))

    def solve_ik(
        self,
        position_world: np.ndarray,
        quaternion_wxyz_world: np.ndarray,
        arm: int = 0,
    ) -> np.ndarray:
        """Solve selected 6DoF arm IK and return a 12D dual-arm target.

        ``joint4`` is read as a fixed FK parameter and is never returned or optimized.
        The unselected arm's six current joint positions are preserved.
        """

        validate_arm(arm)
        return self._env.solve_lift2_ik_world(
            position_world, quaternion_wxyz_world, arm=arm
        )

    def move_to_joint_positions(
        self, target_joint_positions: np.ndarray, max_steps: int = 240
    ) -> bool:
        """Move both arms to a strict 12D target; left six then right six."""

        target = np.asarray(target_joint_positions, dtype=np.float64).reshape(12)
        return bool(self._env.move_to_joint_positions(target, max_steps=max_steps))

    def move_hand(
        self, target_pose_world: tuple[np.ndarray, np.ndarray], arm: int = 0
    ) -> bool:
        """Move one Lift2 TCP to a world-frame XYZ/WXYZ pose using fixed-``joint4`` IK.

        Grasp and placement targets use this same physical TCP convention. To
        retain the held object's orientation during placement, reuse the grasp
        TCP quaternion or the quaternion returned by
        ``get_current_eef_pose(arm)``.
        """

        validate_arm(arm)
        position, quaternion = target_pose_world
        joints = self.solve_ik(position, quaternion, arm=arm)
        return self.move_to_joint_positions(joints)

    def lift_arm(self, arm: int = 0, distance: float = 0.10) -> bool:
        """Raise one TCP by ``distance`` along world ``+Z`` without changing orientation."""

        validate_arm(arm)
        position, quaternion = self.get_current_eef_pose(arm)
        target_position = position.copy()
        target_position[2] += float(distance)
        return self.move_hand((target_position, quaternion), arm)

    def open_gripper(self, arm: int = 0) -> None:
        """Open the selected gripper; ``arm=0`` left and ``arm=1`` right."""

        validate_arm(arm)
        self._env.command_gripper(arm, 1.0)

    def close_gripper(self, arm: int = 0) -> None:
        """Close the selected gripper; ``arm=0`` left and ``arm=1`` right."""

        validate_arm(arm)
        self._env.command_gripper(arm, 0.0)

    def check_object_in_hand(self, arm: int = 0) -> bool:
        """Return whether the selected closed gripper is obstructed by an object."""

        validate_arm(arm)
        return bool(self._env.check_object_in_hand(arm))

    def save_current_observation(self, name: str) -> str:
        """Save the current head-camera RGB image under the evaluation output directory."""

        return str(self._env.save_current_observation(name))

    def write_video(self, name: str) -> None:
        """Write the currently buffered evaluation video using ``name`` as its suffix."""

        frames = self._env.get_video_frames(clear=False)
        if frames:
            output_dir = Path(getattr(self._env, "output_dir", "."))
            _write_video(frames, output_dir, suffix=name)


class Lift2PerceptionApi(Lift2ControlApi):
    """Perception and grasp-pose generation tools."""

    def functions(self) -> dict[str, Any]:
        names = (
            "get_env_observation",
            "segment_sam3_text_prompt",
            "segment_sam3_point_prompt",
            "point_prompt_molmo",
            "get_sam3_mask",
            "get_object_pose",
            "sample_grasp_pose",
        )
        return {name: getattr(self, name) for name in names}


class _Lift2LightweightApi(Lift2ControlApi):
    """Lift2 API category that does not need perception service clients."""

    def __init__(self, env) -> None:
        ApiBase.__init__(self, env)


class Lift2ManipulationApi(_Lift2LightweightApi):
    """Dual-arm motion and gripper tools."""

    def functions(self) -> dict[str, Any]:
        names = (
            "grasp_object",
            "get_current_joint_positions",
            "get_current_eef_pose",
            "get_robot_relative_eef_pose",
            "solve_ik",
            "move_to_joint_positions",
            "move_hand",
            "lift_arm",
            "open_gripper",
            "close_gripper",
            "check_object_in_hand",
        )
        return {name: getattr(self, name) for name in names}


class Lift2NavigationApi(Lift2ControlApi):
    """Mobile-base navigation and visual search tools."""

    def functions(self) -> dict[str, Any]:
        names = (
            "get_navigation_pose",
            "get_robot_position",
            "navigate_to_pose",
            "find_object_base_rotate",
        )
        return {name: getattr(self, name) for name in names}


class Lift2PlatformApi(_Lift2LightweightApi):
    """Lift2-specific dual-arm platform height tools."""

    def functions(self) -> dict[str, Any]:
        names = ("get_lift_position", "move_lift")
        return {name: getattr(self, name) for name in names}


class Lift2DebugApi(_Lift2LightweightApi):
    """Observation and video artifact tools."""

    def functions(self) -> dict[str, Any]:
        names = ("save_current_observation", "write_video")
        return {name: getattr(self, name) for name in names}


__all__ = [
    "Lift2ControlApi",
    "Lift2PerceptionApi",
    "Lift2ManipulationApi",
    "Lift2NavigationApi",
    "Lift2PlatformApi",
    "Lift2DebugApi",
]
