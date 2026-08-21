"""Project-owned tool capabilities for ARX Lift2."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import imageio
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

from robolab.core.motion.frames import (
    LIFT2_TCP_APPROACH_AXIS,
    base_pose_to_world,
    contact_grasp_camera_to_tcp_world,
    decompose_pose_matrix,
    quaternion_wxyz_to_xyzw,
    quaternion_xyzw_to_wxyz,
)
from robolab.core.motion.lift2_model import validate_arm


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


def segmented_world_points(camera: dict[str, Any], mask: np.ndarray) -> np.ndarray:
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
    world_from_camera = np.asarray(camera["pose_mat"], dtype=np.float64).reshape(
        4, 4
    )
    return points_camera @ world_from_camera[:3, :3].T + world_from_camera[:3, 3]


class Lift2ToolCapabilities:
    """One behavior implementation shared by every agent-family adapter."""

    sam3_score_threshold = 0.1
    grasp_standoff_distance_m = 0.10
    postgrasp_lift_distance_m = 0.10

    def __init__(
        self,
        runtime: Any,
        *,
        sam3_segment: Callable[..., Any] | None = None,
        sam3_point_segment: Callable[..., Any] | None = None,
        graspnet_plan: Callable[..., Any] | None = None,
        molmo_point: Callable[..., Any] | None = None,
        motion_planner: Any | None = None,
    ) -> None:
        self.runtime = runtime
        self.sam3_segment = sam3_segment
        self.sam3_point_segment = sam3_point_segment
        self.graspnet_plan = graspnet_plan
        self.molmo_point = molmo_point
        self.motion_planner = motion_planner

    @staticmethod
    def _require(client: Any, name: str) -> Any:
        if client is None:
            raise RuntimeError(f"Required project service client is unavailable: {name}")
        return client

    def get_env_observation(self) -> tuple[np.ndarray, np.ndarray]:
        camera = self.runtime.get_camera_observation("head_camera")
        rgb = np.asarray(camera["images"]["rgb"])[..., :3].astype(
            np.uint8, copy=False
        )
        depth = np.asarray(camera["images"]["depth"], dtype=np.float32).squeeze()
        finite_depth = depth[np.isfinite(depth)]
        if finite_depth.size:
            depth = np.minimum(depth, finite_depth.max()).astype(
                np.float32, copy=False
            )
        return rgb, depth

    def segment_sam3_text_prompt(
        self, rgb: np.ndarray, text_prompt: str
    ) -> list[dict[str, Any]]:
        client = self._require(self.sam3_segment, "sam3")
        results = client(np.asarray(rgb), text_prompt=text_prompt)
        masks = [
            result["mask"]
            for result in results
            if result.get("score", 0.0) > 0.05
        ]
        if masks:
            self.runtime.set_sam3_mask(_mask_overlay(rgb, masks))
        return results

    def segment_sam3_point_prompt(
        self, rgb: np.ndarray, point_coords: tuple[float, float]
    ) -> list[dict[str, Any]]:
        client = self._require(self.sam3_point_segment, "sam3")
        results = client(Image.fromarray(np.asarray(rgb)), point_coords)
        masks = [
            result["mask"]
            for result in results
            if result.get("score", 0.0) > 0.05
        ]
        if masks:
            self.runtime.set_sam3_mask(_mask_overlay(rgb, masks))
        return results

    def point_prompt_molmo(
        self, image: np.ndarray, text_prompt: str
    ) -> dict[str, tuple[int | None, int | None]]:
        client = self._require(self.molmo_point, "molmo")
        return client(Image.fromarray(np.asarray(image)), objects=[text_prompt])

    def get_sam3_mask(self, object_name: str) -> np.integer:
        camera = self.runtime.get_camera_observation("head_camera")
        results = self.segment_sam3_text_prompt(
            camera["images"]["rgb"], object_name
        )
        if not results:
            raise ValueError("No sam3 detections")
        best = max(results, key=lambda item: float(item.get("score", 0.0)))
        return np.asarray(best["mask"], dtype=bool).sum()

    @staticmethod
    def _filtered_object_geometry(camera: dict[str, Any], mask: np.ndarray):
        try:
            import open3d as o3d
        except ModuleNotFoundError as error:
            raise RuntimeError(
                "Lift2 object geometry requires the project dependency 'open3d'"
            ) from error

        points = segmented_world_points(camera, mask)
        point_cloud = o3d.geometry.PointCloud()
        point_cloud.points = o3d.utility.Vector3dVector(points)
        point_cloud, _ = point_cloud.remove_statistical_outlier(
            nb_neighbors=20, std_ratio=2.0
        )
        filtered_points = np.asarray(point_cloud.points)
        if len(filtered_points) < 4:
            raise RuntimeError(
                "Object segmentation contains fewer than four inlier 3D points"
            )
        return filtered_points, point_cloud.get_oriented_bounding_box()

    @staticmethod
    def _sample_simple_grasp_pose(object_obb):
        grasp_position = np.asarray(object_obb.center, dtype=np.float64).copy()
        # The physical finger pads extend from left_link16 along gripper local
        # +X and close along local Y.  A top-down grasp therefore maps local
        # +X to base -Z; local -Z is only the generic Cartesian convention and
        # is not this gripper's physical approach axis.
        topdown_rotation = np.array(
            ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0)),
            dtype=np.float64,
        )
        quaternion_xyzw = Rotation.from_matrix(topdown_rotation).as_quat()
        grasp = (grasp_position, quaternion_xyzw)
        return Lift2ToolCapabilities._pregrasp_from_grasp(*grasp), grasp

    @staticmethod
    def _coerce_single_pose(value: Any) -> tuple[np.ndarray, np.ndarray] | None:
        if not isinstance(value, (list, tuple)) or len(value) < 2:
            return None
        try:
            position = np.asarray(value[0], dtype=np.float64).reshape(3)
            quaternion = np.asarray(value[1], dtype=np.float64).reshape(4)
        except (TypeError, ValueError):
            return None
        quaternion_norm = float(np.linalg.norm(quaternion))
        if (
            not np.all(np.isfinite(position))
            or not np.all(np.isfinite(quaternion))
            or not np.isfinite(quaternion_norm)
            or quaternion_norm < 1.0e-12
        ):
            return None
        return position, quaternion / quaternion_norm

    @classmethod
    def _require_single_grasp_pair(
        cls, pregrasp: Any, grasp: Any
    ) -> tuple[tuple[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]:
        """Validate one explicit pregrasp/grasp pair.

        Candidate selection belongs to the task or agent, matching the CAP-X
        arm-selection model.  The execution tool must not silently choose a
        different candidate from a list.
        """

        pregrasp_pose = cls._coerce_single_pose(pregrasp)
        grasp_pose = cls._coerce_single_pose(grasp)
        if pregrasp_pose is None or grasp_pose is None:
            raise ValueError(
                "grasp_object requires one valid pregrasp_pose and one valid "
                "grasp_pose; select the same index from sample_grasp_pose() "
                "before calling this tool"
            )
        return pregrasp_pose, grasp_pose

    @staticmethod
    def _pregrasp_from_grasp(
        grasp_position: np.ndarray, grasp_quaternion_xyzw: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return a physical 10 cm standoff opposite Lift2 TCP local +X.

        The returned grasp pose is expressed in the public world frame.  Its
        rotation maps the physical flange-to-gripper-center direction (TCP
        local +X) into world.  Both Contact-GraspNet and OBB fallback poses
        are converted to this same TCP frame before entering this helper.
        """

        rotation = Rotation.from_quat(grasp_quaternion_xyzw)
        approach_direction = rotation.apply(LIFT2_TCP_APPROACH_AXIS)
        return (
            np.asarray(grasp_position, dtype=np.float64)
            - approach_direction * Lift2ToolCapabilities.grasp_standoff_distance_m,
            np.asarray(grasp_quaternion_xyzw, dtype=np.float64).copy(),
        )

    def _plan_grasp(self, depth, intrinsics, segmentation):
        client = self._require(self.graspnet_plan, "contact_graspnet")
        poses, scores, _ = client(
            np.asarray(depth).squeeze(),
            np.asarray(intrinsics),
            np.asarray(segmentation).squeeze().astype(np.uint8),
            1,
        )
        return np.asarray(poses, dtype=np.float64), np.asarray(
            scores, dtype=np.float64
        )

    def sample_grasp_pose(self, object_name: str):
        camera = self.runtime.get_camera_observation("head_camera")
        results = self.segment_sam3_text_prompt(
            camera["images"]["rgb"], object_name
        )
        if not results:
            raise ValueError("No sam3 detections")
        best = max(results, key=lambda item: float(item.get("score", 0.0)))
        if float(best.get("score", 0.0)) < self.sam3_score_threshold:
            print(f"No sam3 detections for {object_name} and no grasp poses found")
            return None, None
        _, object_obb = self._filtered_object_geometry(camera, best["mask"])
        simple_pregrasp, simple_grasp = self._sample_simple_grasp_pose(object_obb)
        poses_camera, scores = self._plan_grasp(
            camera["images"]["depth"], camera["intrinsics"], best["mask"]
        )
        if len(scores) == 0:
            print(f"No graspnet detections for {object_name} using simple grasp poses")
            return [simple_pregrasp], [simple_grasp]
        self.runtime.save_grasp_debug(
            poses_camera, scores, camera["intrinsics"], best["mask"]
        )
        best_index = int(np.argmax(scores))
        world_from_tcp = contact_grasp_camera_to_tcp_world(
            camera["pose_mat"], poses_camera[best_index]
        )
        grasp_position, grasp_quaternion_wxyz = decompose_pose_matrix(world_from_tcp)
        grasp_quaternion_xyzw = quaternion_wxyz_to_xyzw(grasp_quaternion_wxyz)
        graspnet_grasp = (grasp_position, grasp_quaternion_xyzw)
        graspnet_pregrasp = self._pregrasp_from_grasp(*graspnet_grasp)

        # Prioritize the complete Contact-GraspNet 6D proposal.  The simple
        # top-down OBB pose remains an explicit fallback for the caller.
        return [graspnet_pregrasp, simple_pregrasp], [graspnet_grasp, simple_grasp]

    def get_object_pose(self, object_name: str, return_bbox_extent: bool = False):
        camera = self.runtime.get_camera_observation("head_camera")
        results = self.segment_sam3_text_prompt(
            camera["images"]["rgb"], object_name
        )
        if not results:
            raise ValueError("No sam3 detections")
        best = max(results, key=lambda item: float(item.get("score", 0.0)))
        if float(best.get("score", 0.0)) < self.sam3_score_threshold:
            return None, None, None, None, None
        points, obb = self._filtered_object_geometry(camera, best["mask"])
        transform = np.eye(4, dtype=np.float64)
        transform[:3, :3] = np.asarray(obb.R, dtype=np.float64)
        transform[:3, 3] = np.asarray(obb.center, dtype=np.float64)
        position, quaternion_wxyz = decompose_pose_matrix(transform)
        extent = np.asarray(obb.extent, dtype=np.float64)
        return (
            position,
            quaternion_wxyz,
            extent if return_bbox_extent else None,
            points,
            obb,
        )

    def get_current_joint_positions(self) -> np.ndarray:
        return np.asarray(self.runtime.get_joint_positions(), dtype=np.float64)

    def get_current_eef_pose(self, arm: int = 0):
        validate_arm(arm)
        position, quaternion_wxyz = self.runtime.get_tcp_pose_world(arm)
        return position, quaternion_wxyz_to_xyzw(quaternion_wxyz)

    def get_robot_relative_eef_pose(self, arm: int = 0):
        validate_arm(arm)
        position, quaternion_wxyz = self.runtime.get_tcp_pose_base(arm)
        return position, quaternion_wxyz_to_xyzw(quaternion_wxyz)

    def solve_ik(
        self,
        position: np.ndarray,
        quaternion_wxyz: np.ndarray,
        arm: int = 0,
        offset_translation: np.ndarray = np.array([0.02, 0.0, -0.05]),
    ) -> np.ndarray:
        validate_arm(arm)
        return self.runtime.solve_lift2_ik_world(
            position,
            quaternion_wxyz,
            arm=arm,
            offset_translation=offset_translation,
        )

    def move_to_joint_positions(
        self, target_joint_positions, max_steps: int = 20, settle_steps: int = 10
    ) -> bool:
        target = np.asarray(target_joint_positions, dtype=np.float64).reshape(20)
        return self.runtime.move_to_joint_positions(
            target, max_steps=max_steps, settle_steps=settle_steps
        )

    def move_hand(self, target_pose, arm: int = 0) -> bool:
        validate_arm(arm)
        if self.motion_planner is None:
            raise RuntimeError("CuRobo ARM planner is unavailable")
        return bool(self.motion_planner.plan_and_execute(target_pose, arm=arm))

    def _postgrasp_lift(self, arm: int = 0) -> bool:
        """Lift the held TCP 10 cm along base +Z through the arm planner.

        This is deliberately private to the grasp sequence.  The public
        ``lift_arm`` Tool retains its existing contract; grasp verification
        needs a Cartesian postgrasp motion anchored in the same base frame as
        the sampled and executed TCP poses.
        """

        validate_arm(arm)
        position_base, quaternion_wxyz_base = self.runtime.get_tcp_pose_base(arm)
        target_position_base = np.asarray(position_base, dtype=np.float64).copy()
        target_position_base[2] += self.postgrasp_lift_distance_m
        base_position_world, base_quaternion_wxyz, _ = self.runtime.get_base_pose_world()
        target_position_world, target_quaternion_wxyz = base_pose_to_world(
            target_position_base,
            quaternion_wxyz_base,
            base_position_world,
            base_quaternion_wxyz,
        )
        return self.move_hand(
            (
                target_position_world,
                quaternion_wxyz_to_xyzw(target_quaternion_wxyz),
            ),
            arm=arm,
        )

    def lift_arm(self, arm: int = 0) -> None:
        """Retain the public lift_arm Tool's aligned-joint behavior."""

        validate_arm(arm)
        joints = self.get_current_joint_positions().copy()
        joints[4 if arm == 0 else 10] -= 0.4
        reached = self.move_to_joint_positions(joints)
        if reached is False:
            print(f"Warning: Lift2 arm {arm} did not reach the lift joint tolerance")

    def open_gripper(self, arm: int = 0) -> None:
        validate_arm(arm)
        self.runtime.command_gripper(arm, 1.0, max_steps=100)

    def close_gripper(self, arm: int = 0) -> None:
        validate_arm(arm)
        self.runtime.command_gripper(arm, 0.0, max_steps=100)

    def check_object_in_hand(self, arm: int = 0) -> bool:
        validate_arm(arm)
        return self.runtime.check_object_in_hand(arm)

    def grasp_object(
        self, pregrasp_pose, grasp_pose, object_name: str, arm: int = 0
    ) -> None:
        del object_name
        validate_arm(arm)
        if pregrasp_pose is None or grasp_pose is None:
            print("Pregrasp or grasp pose not found, grasp failed")
            return False
        (pregrasp_position, pregrasp_quaternion_xyzw), (
            grasp_position,
            grasp_quaternion_xyzw,
        ) = self._require_single_grasp_pair(
            pregrasp_pose, grasp_pose
        )
        self.open_gripper(arm)
        pregrasp_joints = self.solve_ik(
            pregrasp_position,
            quaternion_xyzw_to_wxyz(pregrasp_quaternion_xyzw),
            arm=arm,
            offset_translation=np.zeros(3),
        )
        reached_pregrasp = self.move_to_joint_positions(
            pregrasp_joints, max_steps=200, settle_steps=5
        )
        if reached_pregrasp is False:
            print(f"Warning: Lift2 arm {arm} did not reach the pregrasp joint tolerance")
        self.runtime.settle_robot()
        grasp_joints = self.solve_ik(
            grasp_position,
            quaternion_xyzw_to_wxyz(grasp_quaternion_xyzw),
            arm=arm,
            offset_translation=np.zeros(3),
        )
        reached_grasp = self.move_to_joint_positions(
            grasp_joints, max_steps=200, settle_steps=5
        )
        if reached_grasp is False:
            print(f"Warning: Lift2 arm {arm} did not reach the grasp joint tolerance")
        self.runtime.settle_robot()
        print("closing gripper")
        self.close_gripper(arm)
        print("lifting arm")
        if not self._postgrasp_lift(arm):
            print(f"Warning: Lift2 arm {arm} could not plan the postgrasp lift")
        self.runtime.settle_robot()

    def get_robot_position(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        position, quaternion_wxyz, yaw = self.runtime.get_base_pose_world()
        return position, quaternion_wxyz_to_xyzw(quaternion_wxyz), np.asarray(yaw)

    def find_object_base_rotate(self, object_name: str) -> bool:
        delta_yaw = 0.5
        for index in range(int(2.0 * np.pi // delta_yaw)):
            position, _, yaw = self.get_robot_position()
            new_yaw = float(yaw) + delta_yaw if index > 0 else float(yaw)
            self.runtime.navigate_to_pose((position[0], position[1], new_yaw))
            camera = self.runtime.get_camera_observation("head_camera")
            results = self.segment_sam3_text_prompt(
                camera["images"]["rgb"], object_name
            )
            if results and max(
                float(result.get("score", 0.0)) for result in results
            ) > self.sam3_score_threshold:
                return True
        return False

    def move_lift(self, target_position: float, max_steps: int = 240) -> bool:
        return self.runtime.move_lift(target_position, max_steps=max_steps)

    def settle_robot(self) -> None:
        self.runtime.settle_robot()

    def save_current_observation(self, name: str) -> None:
        self.runtime.save_current_observation(name)

    def write_video(self, name: str) -> None:
        frames = self.runtime.get_video_frames(clear=False)
        suffixes = {
            "rgb": name,
            "ego": f"{name}_ego",
            "left_wrist": f"{name}_left_wrist",
            "right_wrist": f"{name}_right_wrist",
        }
        for key, suffix in suffixes.items():
            if not frames[key]:
                continue
            path = Path(self.runtime.output_dir) / f"video_{suffix}.mp4"
            path.parent.mkdir(parents=True, exist_ok=True)
            with imageio.get_writer(
                path, fps=30, format="FFMPEG", codec="libx264"
            ) as writer:
                for frame in frames[key]:
                    writer.append_data(np.ascontiguousarray(frame))


__all__ = ["Lift2ToolCapabilities", "segmented_world_points"]
