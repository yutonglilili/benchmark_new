"""Project-owned tool capabilities for ARX Lift2."""

from __future__ import annotations

import os

import copy
import json
import math
import time
from pathlib import Path
from typing import Any, Callable
import warnings

import imageio
import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial.transform import Rotation

from robolab.core.motion.frames import (
    LIFT2_TCP_APPROACH_AXIS,
    base_pose_to_world,
    world_pose_to_base,
    invert_transform,
    contact_grasp_camera_to_tcp_world,
    decompose_pose_matrix,
    pose_matrix,
    planar_pose,
    quaternion_wxyz_to_xyzw,
    quaternion_xyzw_to_wxyz,
)
from robolab.core.motion.lift2_model import (
    ARM_JOINT_NAMES,
    FULL_JOINT_NAMES,
    validate_arm,
)


def _mask_overlay(
    rgb: np.ndarray,
    masks: list[np.ndarray],
    *,
    accepted_mask: np.ndarray | None = None,
) -> np.ndarray:
    image = np.asarray(rgb)[..., :3].astype(np.float64, copy=True)
    if image.max(initial=0.0) <= 1.0:
        image *= 255.0
    low_score_color = np.array([255.0, 235.0, 120.0])
    for mask in masks:
        selected = np.asarray(mask).squeeze().astype(bool)
        if selected.shape == image.shape[:2]:
            image[selected] = 0.8 * image[selected] + 0.2 * low_score_color
    if accepted_mask is not None:
        selected = np.asarray(accepted_mask).squeeze().astype(bool)
        if selected.shape == image.shape[:2]:
            accepted_color = np.array([55.0, 135.0, 255.0])
            image[selected] = 0.5 * image[selected] + 0.5 * accepted_color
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


def _point_cloud_xy_debug_image(points: np.ndarray, center: np.ndarray) -> Image.Image:
    """Render a world-frame XY projection of the inlier object point cloud."""

    xy = np.asarray(points, dtype=np.float64)[:, :2]
    xy_center = np.asarray(center, dtype=np.float64)[:2]
    bounds = np.vstack((xy, xy_center[None]))
    lower = np.min(bounds, axis=0)
    upper = np.max(bounds, axis=0)
    padding = max(float(np.max(upper - lower)) * 0.15, 0.03)
    lower -= padding
    upper += padding
    span = np.maximum(upper - lower, 1.0e-6)
    size = 720
    image = Image.new("RGB", (size, size), "white")
    draw = ImageDraw.Draw(image)

    def pixel(point_xy: np.ndarray) -> tuple[int, int]:
        normalized = (np.asarray(point_xy, dtype=np.float64) - lower) / span
        return (
            int(np.clip(normalized[0] * (size - 1), 0, size - 1)),
            int(np.clip((1.0 - normalized[1]) * (size - 1), 0, size - 1)),
        )

    if len(xy) > 12000:
        xy = xy[np.linspace(0, len(xy) - 1, 12000, dtype=np.int64)]
    for point in xy:
        draw.point(pixel(point), fill=(45, 110, 220))
    x, y = pixel(xy_center)
    draw.ellipse((x - 7, y - 7, x + 7, y + 7), fill=(220, 45, 45))
    return image


class Lift2ToolCapabilities:
    """One behavior implementation shared by every agent-family adapter."""

    sam3_score_threshold = 0.1
    grasp_standoff_distance_m = 0.06
    min_grasp_standoff_distance_m = 0.03
    max_grasp_standoff_distance_m = 0.18
    grasp_position_tolerance_m = 0.03
    grasp_orientation_tolerance_deg = 5.0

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
        self._diagnostic_events: list[dict[str, Any]] = []
        self._agent_evidence_phase_callback = None
        self._navigation_debug_call_index = 0
        self._grasp_cache = None
        self._object_search_cache: dict[str, dict[str, Any]] = {}

    def begin_episode(self) -> None:
        """Forget observations and diagnostics from the preceding episode."""
        self._grasp_cache = None
        self._object_search_cache.clear()
        self._docking_footprint_goal = None
        self._diagnostic_events.clear()
        self._navigation_debug_call_index = 0

    def diagnostic_cursor(self) -> int:
        """Return an opaque cursor used by the sidecar tool trace."""

        return len(getattr(self, "_diagnostic_events", ()))

    def diagnostic_events_since(self, cursor: int) -> list[dict[str, Any]]:
        return getattr(self, "_diagnostic_events", [])[int(cursor) :]

    def _report(self, phase: str, **details: Any) -> None:
        events = getattr(self, "_diagnostic_events", None)
        if events is None:
            events = []
            self._diagnostic_events = events
        events.append({"phase": phase, **details})
        callback = getattr(self, "_agent_evidence_phase_callback", None)
        if callable(callback):
            callback(phase, details)

    @staticmethod
    def _pose_report(position: Any, quaternion: Any, *, order: str) -> dict[str, Any]:
        position_array = np.asarray(position, dtype=np.float64).reshape(3)
        quaternion_array = np.asarray(quaternion, dtype=np.float64).reshape(4)
        quaternion_xyzw = (
            np.roll(quaternion_array, -1) if order == "wxyz" else quaternion_array
        )
        quaternion_xyzw = quaternion_xyzw / np.linalg.norm(quaternion_xyzw)
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Gimbal lock detected.*")
            rpy_deg = (
                Rotation.from_quat(quaternion_xyzw)
                .as_euler("xyz", degrees=True)
                .tolist()
            )
        return {
            "xyz_m": position_array.tolist(),
            f"quaternion_{order}": quaternion_array.tolist(),
            "rpy_deg_xyz": rpy_deg,
            "euler_convention": "extrinsic_xyz",
        }

    @classmethod
    def _optional_pose_report(cls, pose: Any, *, order: str) -> dict[str, Any] | None:
        coerced = cls._coerce_single_pose(pose)
        return None if coerced is None else cls._pose_report(*coerced, order=order)

    @staticmethod
    def _require(client: Any, name: str) -> Any:
        if client is None:
            raise RuntimeError(f"Required project service client is unavailable: {name}")
        return client

    def get_env_observation(
        self, camera: str = "head_camera", *, include_calibration: bool = False,
    ) -> tuple[np.ndarray, np.ndarray] | tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        if not isinstance(camera, str) or camera not in ("head_camera", "left_wrist_camera", "right_wrist_camera"):
            raise ValueError("camera must be head_camera, left_wrist_camera or right_wrist_camera")
        if not isinstance(include_calibration, bool):
            raise TypeError("include_calibration must be a bool")
        frame = self.runtime.get_camera_observation(camera)
        if frame["images"].get("depth") is None:
            raise RuntimeError(f"Missing aligned depth for {camera}")
        rgb = np.asarray(frame["images"]["rgb"])[..., :3].astype(
            np.uint8, copy=False
        )
        depth = np.asarray(frame["images"]["depth"], dtype=np.float32).squeeze()
        finite_depth = depth[np.isfinite(depth)]
        if finite_depth.size:
            depth = np.minimum(depth, finite_depth.max()).astype(
                np.float32, copy=False
            )
        if include_calibration:
            return rgb, depth, frame["intrinsics"], frame["pose_mat_base"]
        return rgb, depth

    def segment_sam3_text_prompt(
        self, rgb: np.ndarray, text_prompt: str
    ) -> list[dict[str, Any]]:
        client = self._require(self.sam3_segment, "sam3")
        results = client(np.asarray(rgb), text_prompt=text_prompt)
        debug_enabled = bool(getattr(self.runtime, "debug_enabled", False))
        best = (
            max(results, key=lambda result: float(result.get("score", 0.0)))
            if results
            else None
        )
        best_score = 0.0 if best is None else float(best.get("score", 0.0))
        masks = [
            result["mask"]
            for result in results
            if result.get("score", 0.0) > 0.05
        ]
        artifacts = None
        if debug_enabled:
            accepted_mask = (
                None
                if best is None or best_score <= self.sam3_score_threshold
                else best["mask"]
            )
            artifacts = self.runtime.save_sam3_debug_images(
                rgb,
                _mask_overlay(rgb, masks, accepted_mask=accepted_mask),
            )
        self._report(
            "sam3_text_segmentation",
            prompt=text_prompt,
            detection_count=len(results),
            scores=[float(result.get("score", 0.0)) for result in results],
            mask_pixel_counts=[int(np.asarray(mask, dtype=bool).sum()) for mask in masks],
            best_score=best_score,
            accepted_best_mask=best_score > self.sam3_score_threshold,
            debug_enabled=debug_enabled,
            raw_artifact=None if artifacts is None else str(artifacts["rgb"]),
            overlay_artifact=None if artifacts is None else str(artifacts["overlay"]),
            artifact=None if artifacts is None else str(artifacts["overlay"]),
        )
        return results

    def segment_sam3_point_prompt(
        self, rgb: np.ndarray, point_coords: tuple[float, float]
    ) -> list[dict[str, Any]]:
        client = self._require(self.sam3_point_segment, "sam3")
        results = client(Image.fromarray(np.asarray(rgb)), point_coords)
        debug_enabled = bool(getattr(self.runtime, "debug_enabled", False))
        best = (
            max(results, key=lambda result: float(result.get("score", 0.0)))
            if results
            else None
        )
        best_score = 0.0 if best is None else float(best.get("score", 0.0))
        masks = [
            result["mask"]
            for result in results
            if result.get("score", 0.0) > 0.05
        ]
        artifacts = None
        if debug_enabled:
            accepted_mask = (
                None
                if best is None or best_score <= self.sam3_score_threshold
                else best["mask"]
            )
            artifacts = self.runtime.save_sam3_debug_images(
                rgb,
                _mask_overlay(rgb, masks, accepted_mask=accepted_mask),
            )
        self._report(
            "sam3_point_segmentation",
            point_xy=list(point_coords),
            detection_count=len(results),
            scores=[float(result.get("score", 0.0)) for result in results],
            mask_pixel_counts=[int(np.asarray(mask, dtype=bool).sum()) for mask in masks],
            best_score=best_score,
            accepted_best_mask=best_score > self.sam3_score_threshold,
            debug_enabled=debug_enabled,
            raw_artifact=None if artifacts is None else str(artifacts["rgb"]),
            overlay_artifact=None if artifacts is None else str(artifacts["overlay"]),
            artifact=None if artifacts is None else str(artifacts["overlay"]),
        )
        return results

    def point_prompt_molmo(
        self, image: np.ndarray, text_prompt: str
    ) -> dict[str, tuple[int | None, int | None]]:
        client = self._require(self.molmo_point, "molmo")
        source = Image.fromarray(np.asarray(image))
        result = client(source, objects=[text_prompt])
        plotted_points = []
        for label, point in result.items():
            if point is None or len(point) < 2 or point[0] is None or point[1] is None:
                continue
            x, y = int(point[0]), int(point[1])
            plotted_points.append({"label": str(label), "xy_px": [x, y]})
        artifact = None
        artifact_error = None
        if self.runtime.debug_enabled:
            try:
                overlay = source.convert("RGB")
                draw = ImageDraw.Draw(overlay)
                radius = max(4, int(round(min(overlay.size) * 0.008)))
                for point in plotted_points:
                    x, y = point["xy_px"]
                    draw.ellipse(
                        (x - radius, y - radius, x + radius, y + radius),
                        fill=(255, 0, 0),
                        outline=(255, 255, 255),
                        width=max(1, radius // 3),
                    )
                save_overlay = getattr(self.runtime, "set_molmo_image", None)
                if plotted_points and save_overlay is not None:
                    artifact = save_overlay(overlay)
            except Exception as error:
                artifact_error = f"{type(error).__name__}: {error}"
        self._report(
            "molmo_point",
            prompt=text_prompt,
            image_size_px=list(source.size),
            points=plotted_points,
            artifact=None if artifact is None else str(artifact),
            artifact_error=artifact_error,
        )
        return result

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
    def _rotation_from_approach(
        approach_world: np.ndarray, jaw_axis_world: np.ndarray
    ) -> np.ndarray:
        """Build a TCP rotation from physical approach and jaw-close axes."""

        x_axis = np.asarray(approach_world, dtype=np.float64).reshape(3)
        x_axis /= np.linalg.norm(x_axis)
        y_axis = np.asarray(jaw_axis_world, dtype=np.float64).reshape(3)
        y_axis -= x_axis * float(np.dot(x_axis, y_axis))
        norm = float(np.linalg.norm(y_axis))
        if norm < 1.0e-8:
            raise ValueError("approach and jaw axes must not be parallel")
        y_axis /= norm
        z_axis = np.cross(x_axis, y_axis)
        z_axis /= np.linalg.norm(z_axis)
        y_axis = np.cross(z_axis, x_axis)
        return Rotation.from_matrix(
            np.column_stack((x_axis, y_axis, z_axis))
        ).as_quat()

    def _sample_simple_grasp_poses(
        self,
        object_obb: Any,
        *,
        standoff_distance_m: float,
        camera_position_world: np.ndarray | None = None,
    ) -> list[tuple[str, tuple[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]]:
        """Generate diverse, robot-relative geometric grasp candidates.

        A single depth view observes the near surface rather than the complete
        object.  Open3D's OBB center can therefore be biased toward the camera,
        especially for round objects.  Preserve all raw-center candidates and
        additionally expose two candidates shifted 15 mm away from the camera
        in the horizontal plane.  This is observation-only geometry, not a
        simulator object-pose lookup.
        """

        center = np.asarray(object_obb.center, dtype=np.float64).copy()
        try:
            base_position, _, _ = self.runtime.get_base_pose_world()
        except (AttributeError, RuntimeError):
            # Lightweight unit doubles may omit base state. World +X is a
            # deterministic fallback; the real runtime always supplies it.
            base_position = np.zeros(3, dtype=np.float64)
        radial_xy = center[:2] - np.asarray(base_position, dtype=np.float64)[:2]
        radial_norm = float(np.linalg.norm(radial_xy))
        if radial_norm < 1.0e-6:
            radial_xy = np.array([1.0, 0.0], dtype=np.float64)
        else:
            radial_xy /= radial_norm
        forward = np.array([radial_xy[0], radial_xy[1], 0.0])
        lateral = np.array([-radial_xy[1], radial_xy[0], 0.0])
        obb_rotation = np.asarray(
            getattr(object_obb, "R", np.eye(3)), dtype=np.float64
        ).reshape(3, 3)
        obb_extent = np.asarray(
            getattr(object_obb, "extent", np.ones(3)), dtype=np.float64
        ).reshape(3)
        # For a top-down grasp, close across the object's shorter observed
        # horizontal dimension rather than an arbitrary robot-lateral axis.
        # This matters for elongated objects (for example a banana): closing
        # along the long axis tends to touch an end and slip during lift.
        horizontal_axes = [
            index
            for index in range(3)
            if float(np.linalg.norm(obb_rotation[:2, index])) >= 0.70
        ]
        if horizontal_axes:
            jaw_index = min(horizontal_axes, key=lambda index: obb_extent[index])
            object_minor_horizontal = obb_rotation[:, jaw_index].copy()
            object_minor_horizontal[2] = 0.0
            object_minor_horizontal /= np.linalg.norm(object_minor_horizontal)
            remaining_horizontal_axes = [
                index for index in horizontal_axes if index != jaw_index
            ]
            if remaining_horizontal_axes:
                long_index = max(
                    remaining_horizontal_axes,
                    key=lambda index: obb_extent[index],
                )
                object_long_horizontal = obb_rotation[:, long_index].copy()
                object_long_horizontal[2] = 0.0
                object_long_horizontal /= np.linalg.norm(object_long_horizontal)
            else:
                object_long_horizontal = np.array(
                    [-object_minor_horizontal[1], object_minor_horizontal[0], 0.0]
                )
            if float(np.dot(object_long_horizontal, forward)) < 0.0:
                object_long_horizontal *= -1.0
        else:
            object_minor_horizontal = lateral
            object_long_horizontal = forward
        front_down = 0.72 * forward + np.array([0.0, 0.0, -0.69])
        steep_front_down_60 = 0.50 * forward + np.array([0.0, 0.0, -0.866])
        steep_front_down_72 = 0.309 * forward + np.array([0.0, 0.0, -0.951])
        obb_forward_down = (
            0.72 * object_long_horizontal + np.array([0.0, 0.0, -0.69])
        )
        obb_reverse_down = (
            -0.72 * object_long_horizontal + np.array([0.0, 0.0, -0.69])
        )
        top_down = np.array([0.0, 0.0, -1.0])
        directions = (
            ("simple_front_down", center, front_down, lateral),
            (
                "simple_front_down_60deg",
                center,
                steep_front_down_60,
                lateral,
            ),
            (
                "simple_front_down_72deg",
                center,
                steep_front_down_72,
                lateral,
            ),
            ("simple_top_down", center, top_down, object_minor_horizontal),
            ("simple_forward_horizontal", center, forward, lateral),
            ("simple_left_side", center, lateral, forward),
            ("simple_right_side", center, -lateral, forward),
            (
                "simple_obb_long_axis_forward_down",
                center,
                obb_forward_down,
                object_minor_horizontal,
            ),
            (
                "simple_obb_long_axis_reverse_down",
                center,
                obb_reverse_down,
                object_minor_horizontal,
            ),
        )
        if camera_position_world is not None:
            away_xy = center[:2] - np.asarray(camera_position_world, dtype=np.float64)[:2]
            away_norm = float(np.linalg.norm(away_xy))
            if away_norm > 1.0e-6:
                visibility_center = center.copy()
                visibility_center[:2] += 0.015 * away_xy / away_norm
                vertical_axis_index = int(np.argmax(np.abs(obb_rotation[2, :])))
                side_center = visibility_center.copy()
                side_center[2] += float(
                    np.clip(0.75 * obb_extent[vertical_axis_index], 0.020, 0.025)
                )
                directions = (
                    *directions,
                    (
                        "simple_visibility_centered_front_down",
                        visibility_center,
                        front_down,
                        lateral,
                    ),
                    (
                        "simple_visibility_centered_top_down",
                        visibility_center,
                        top_down,
                        object_minor_horizontal,
                    ),
                    (
                        "simple_visibility_centered_forward_horizontal",
                        visibility_center,
                        forward,
                        lateral,
                    ),
                    (
                        "simple_visibility_centered_clearance_left_side",
                        side_center,
                        lateral,
                        forward,
                    ),
                    (
                        "simple_visibility_centered_clearance_right_side",
                        side_center,
                        -lateral,
                        forward,
                    ),
                )
        candidates = []
        for label, grasp_center, approach, jaw_axis in directions:
            quaternion = self._rotation_from_approach(approach, jaw_axis)
            grasp = (np.asarray(grasp_center, dtype=np.float64).copy(), quaternion)
            pregrasp = self._pregrasp_from_grasp(
                *grasp, standoff_distance_m=standoff_distance_m
            )
            candidates.append((label, pregrasp, grasp))
        return candidates

    @staticmethod
    def _coerce_single_pose(value: Any) -> tuple[np.ndarray, np.ndarray] | None:
        if not isinstance(value, (list, tuple)) or len(value) != 2:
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
        grasp_position: np.ndarray,
        grasp_quaternion_xyzw: np.ndarray,
        *,
        standoff_distance_m: float | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return a configurable standoff opposite Lift2 TCP local +X.

        The pregrasp uses the same frame as the supplied grasp. Its
        rotation maps the physical flange-to-gripper-center direction (TCP
        local +X) into that frame.  Both Contact-GraspNet and OBB fallback poses
        are converted to this same TCP frame before entering this helper.
        """

        rotation = Rotation.from_quat(grasp_quaternion_xyzw)
        approach_direction = rotation.apply(LIFT2_TCP_APPROACH_AXIS)
        distance = (
            Lift2ToolCapabilities.grasp_standoff_distance_m
            if standoff_distance_m is None
            else float(standoff_distance_m)
        )
        return (
            np.asarray(grasp_position, dtype=np.float64)
            - approach_direction * distance,
            np.asarray(grasp_quaternion_xyzw, dtype=np.float64).copy(),
        )

    @staticmethod
    def _roll_grasp_about_approach(
        grasp_position: np.ndarray,
        grasp_quaternion_xyzw: np.ndarray,
        angle_degrees: float,
    ) -> tuple[tuple[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]:
        """Roll a Lift2 TCP pose about its local +X physical approach axis."""

        rotation = Rotation.from_quat(
            np.asarray(grasp_quaternion_xyzw, dtype=np.float64).reshape(4)
        ) * Rotation.from_euler("x", float(angle_degrees), degrees=True)
        grasp = (
            np.asarray(grasp_position, dtype=np.float64).reshape(3).copy(),
            rotation.as_quat(),
        )
        return Lift2ToolCapabilities._pregrasp_from_grasp(*grasp), grasp

    def _plan_grasp(self, depth, intrinsics, segmentation):
        client = self._require(self.graspnet_plan, "contact_graspnet")
        inputs = (np.asarray(depth).squeeze(), np.asarray(intrinsics),
                  np.asarray(segmentation).squeeze().astype(np.uint8))
        started = time.perf_counter()
        # The service uses fixed RNG state. Cache raw camera-frame predictions
        # only. Arm, standoff, pose transforms and IK are always re-evaluated.
        cached = self._grasp_cache
        if cached and client is cached[0] and all(
            x.dtype == y.dtype and np.array_equal(x, y, equal_nan=True)
            for x, y in zip(inputs, cached[1], strict=True)
        ):
            self._report("graspnet_request", cache_hit=True, duration_s=time.perf_counter()-started)
            return cached[2].copy(), cached[3].copy()
        try:
            poses, scores, _ = client(*inputs, 1)
        finally:
            timing = getattr(getattr(client, "__self__", None), "last_timing", None)
            self._report("graspnet_request", cache_hit=False, duration_s=time.perf_counter()-started,
                         **(timing if isinstance(timing, dict) else {}))
        poses, scores = np.asarray(poses, dtype=np.float64), np.asarray(scores, dtype=np.float64)
        self._grasp_cache = client, tuple(x.copy() for x in inputs), poses.copy(), scores.copy()
        return poses, scores

    def sample_grasp_pose(
        self,
        object_name: str | None = None,
        pregrasp_distance_m: float = 0.06,
        graspnet_top_k: int = 3,
        grasp_depth_adjustment_m: float = 0.0,
        *, arm: int = 0, allow_lift: bool = True, min_score: float = 0.1,
        mask: np.ndarray | None = None,
    ):
        arm = validate_arm(arm)
        if not 0.05 <= min_score <= 0.50:
            raise ValueError("min_score must be within [0.05, 0.50]")
        if mask is not None and min_score != 0.1:
            raise ValueError("min_score only applies to text prompts")

        pregrasp_distance_m = float(pregrasp_distance_m)
        grasp_depth_adjustment_m = float(grasp_depth_adjustment_m)
        if not (
            self.min_grasp_standoff_distance_m
            <= pregrasp_distance_m
            <= self.max_grasp_standoff_distance_m
        ):
            raise ValueError(
                "pregrasp_distance_m must be within "
                f"[{self.min_grasp_standoff_distance_m:.2f}, "
                f"{self.max_grasp_standoff_distance_m:.2f}] m"
            )
        if isinstance(graspnet_top_k, bool) or not isinstance(graspnet_top_k, (int, np.integer)) or not 1 <= int(graspnet_top_k) <= 5:
            raise ValueError("graspnet_top_k must be an integer from 1 to 5")
        if not -0.02 <= grasp_depth_adjustment_m <= 0.04:
            raise ValueError(
                "grasp_depth_adjustment_m must be within [-0.02, 0.04] m"
            )
        graspnet_top_k = int(graspnet_top_k)
        camera = self.runtime.get_camera_observation("head_camera")
        if mask is None:
            if not isinstance(object_name, str) or not object_name.strip():
                raise ValueError("Supply object_name or a current image mask")
            results = self.segment_sam3_text_prompt(camera["images"]["rgb"], object_name)
        else:
            results = [{"mask": self._validate_mask(camera, mask)}]
        base = self.runtime.get_base_pose_world()

        def public_candidates(pairs):
            return ([self._base_tcp(item[1], base) for item in pairs],
                    [self._base_tcp(item[2], base) for item in pairs])

        if not results:
            raise ValueError("No sam3 detections")
        best = max(results, key=lambda item: float(item.get("score", 0.0)))
        sam3_score = float(best.get("score", 0.0)) if mask is None else None
        if sam3_score is not None and sam3_score < min_score:
            self._report(
                "grasp_sampling",
                object_name=object_name,
                status="sam3_below_threshold",
                sam3_score=sam3_score,
                sam3_threshold=min_score,
            )
            print(f"No sam3 detections for {object_name} and no grasp poses found")
            return None, None
        _, object_obb = self._filtered_object_geometry(camera, best["mask"])
        simple_candidates = self._sample_simple_grasp_poses(
            object_obb,
            standoff_distance_m=pregrasp_distance_m,
            camera_position_world=np.asarray(camera["pose_mat"], dtype=np.float64)[:3, 3],
        )
        if abs(grasp_depth_adjustment_m) > 1.0e-12:
            adjusted_simple_candidates = []
            for label, _, grasp in simple_candidates:
                approach = Rotation.from_quat(grasp[1]).apply(
                    LIFT2_TCP_APPROACH_AXIS
                )
                adjusted_grasp = (
                    np.asarray(grasp[0], dtype=np.float64)
                    + approach * grasp_depth_adjustment_m,
                    np.asarray(grasp[1], dtype=np.float64).copy(),
                )
                adjusted_simple_candidates.append(
                    (
                        label,
                        self._pregrasp_from_grasp(
                            *adjusted_grasp,
                            standoff_distance_m=pregrasp_distance_m,
                        ),
                        adjusted_grasp,
                    )
                )
            simple_candidates = adjusted_simple_candidates

        check_curobo_ik = getattr(self.motion_planner, "check_pose_ik", None)
        batch_check = getattr(self.motion_planner, "check_pose_ik_batch", None)

        def screen(poses):
            # Evaluate consecutive chunks lazily so the caller can stop after
            # finding top-k diverse candidates without changing ranking.
            size = self.motion_planner.screen_batch_size if callable(batch_check) else 1
            for start in range(0, len(poses), size):
                chunk = poses[start:start + size]
                began = time.perf_counter()
                if callable(batch_check):
                    results = batch_check(chunk, arm=arm, allow_lift=allow_lift)
                else:
                    results = [check_curobo_ik(chunk[0], arm=arm, allow_lift=allow_lift,
                                              reserve_lift_travel_m=0.0)]
                self._report("grasp_ik", count=len(chunk), duration_s=time.perf_counter()-began)
                for feasible in results:
                    yield bool(feasible)

        def screen_simple_pregrasps(candidates):
            if not callable(check_curobo_ik):
                return list(candidates), []
            accepted, rejected = [], []
            flags = screen([pregrasp for _, pregrasp, _ in candidates])
            for item, feasible in zip(candidates, flags, strict=True):
                if feasible:
                    accepted.append(item)
                else:
                    rejected.append(dict(label=item[0], reason="pregrasp_curobo_ik_infeasible",
                                         ik_screen_diagnostics=dict(arm=arm, ik_success=False)))
            return accepted, rejected

        poses_camera, scores = self._plan_grasp(
            camera["images"]["depth"], camera["intrinsics"], best["mask"]
        )
        if len(scores) == 0:
            simple_candidates, rejected_simple = screen_simple_pregrasps(
                simple_candidates
            )
            save_debug = getattr(self.runtime, "save_grasp_debug", None)
            grasp_artifact = None
            if callable(save_debug) and self.runtime.debug_enabled:
                simple_world = (
                    np.stack(
                        [
                            pose_matrix(
                                grasp[0], quaternion_xyzw_to_wxyz(grasp[1])
                            )
                            for _, _, grasp in simple_candidates
                        ]
                    )
                    if simple_candidates
                    else np.empty((0, 4, 4), dtype=np.float64)
                )
                grasp_artifact = save_debug(
                    poses_camera,
                    scores,
                    camera["intrinsics"],
                    best["mask"],
                    additional_grasp_poses_world=simple_world,
                    additional_labels=tuple(item[0] for item in simple_candidates),
                    camera_observation=camera,
                )
            self._report(
                "grasp_sampling",
                object_name=object_name,
                status="simple_fallback",
                sam3_score=sam3_score,
                graspnet_candidate_count=0,
                simple_grasp_world=[
                    {"label": label, **self._pose_report(*grasp, order="xyzw")}
                    for label, _, grasp in simple_candidates
                ],
                pregrasp_distance_m=pregrasp_distance_m,
                grasp_depth_adjustment_m=grasp_depth_adjustment_m,
                rejected_simple_grasps=rejected_simple,
                artifact=None if grasp_artifact is None else str(grasp_artifact),
            )
            print(f"No graspnet detections for {object_name or 'current mask'}, using simple grasp poses")
            if not simple_candidates:
                return None, None
            return public_candidates(simple_candidates)

        base_position = base[0]
        object_center = np.asarray(object_obb.center, dtype=np.float64)
        object_from_robot = object_center[:2] - np.asarray(base_position)[:2]
        object_from_robot /= max(float(np.linalg.norm(object_from_robot)), 1.0e-8)
        extent = np.asarray(object_obb.extent, dtype=np.float64)
        obb_rotation = np.asarray(
            getattr(object_obb, "R", np.eye(3)), dtype=np.float64
        )
        ranked = []
        rejected = []
        for index, (pose_camera, score) in enumerate(
            zip(poses_camera, scores, strict=True)
        ):
            world_from_tcp = contact_grasp_camera_to_tcp_world(
                camera["pose_mat"], pose_camera
            )
            position, quaternion_wxyz = decompose_pose_matrix(world_from_tcp)
            quaternion_xyzw = quaternion_wxyz_to_xyzw(quaternion_wxyz)
            approach = Rotation.from_quat(quaternion_xyzw).apply(
                LIFT2_TCP_APPROACH_AXIS
            )
            position = (
                np.asarray(position, dtype=np.float64)
                + approach * grasp_depth_adjustment_m
            )
            horizontal_norm = float(np.linalg.norm(approach[:2]))
            radial_alignment = (
                0.0
                if horizontal_norm < 1.0e-6
                else float(np.dot(approach[:2] / horizontal_norm, object_from_robot))
            )
            local_delta = obb_rotation.T @ (np.asarray(position) - object_center)
            point_plausible = bool(
                np.all(np.abs(local_delta) <= 0.5 * extent + 0.04)
            )
            rejection_reason = None
            if not point_plausible:
                rejection_reason = "contact_point_outside_object_margin"
            elif float(approach[2]) > 0.35:
                rejection_reason = "strongly_upward_approach"
            elif horizontal_norm > 0.25 and radial_alignment < -0.20:
                rejection_reason = "far_side_inward_approach"
            record = {
                "index": index,
                "score": float(score),
                "position": np.asarray(position),
                "quaternion": quaternion_xyzw,
                "approach": approach,
                "radial_alignment": radial_alignment,
                "rejection_reason": rejection_reason,
            }
            if rejection_reason is None:
                record["rank_score"] = (
                    float(score)
                    + 0.08 * max(radial_alignment, 0.0)
                    + 0.05 * max(-float(approach[2]), 0.0)
                )
                ranked.append(record)
            else:
                rejected.append(record)
        ranked.sort(key=lambda item: item["rank_score"], reverse=True)
        selected = []
        kinematic_rejected = []
        # Contact-GraspNet commonly returns many near-duplicate high-score
        # poses.  On Lift2 the first handful can all lie outside the reachable
        # orientation manifold even though a lower-ranked proposal is valid.
        # IK screening is read-only and cheap relative to perception, so keep
        # searching through a bounded prefix instead of turning one unlucky
        # top-12 cluster into a geometric-only result.
        max_ik_screened_candidates = min(
            len(ranked), max(64, 16 * graspnet_top_k)
        )
        solve_pregrasp_ik = getattr(
            self.runtime, "solve_lift2_ik_world", None
        )
        prefix = ranked[:max_ik_screened_candidates]
        pregrasps = [self._pregrasp_from_grasp(
            row["position"], row["quaternion"], standoff_distance_m=pregrasp_distance_m)
            for row in prefix]
        flags = screen(pregrasps)
        for record, (pregrasp_position, pregrasp_quaternion_xyzw) in zip(prefix, pregrasps, strict=True):
            if callable(check_curobo_ik):
                if not next(flags):
                    record["rejection_reason"] = "pregrasp_curobo_ik_infeasible"
                    record["ik_screen_diagnostics"] = dict(arm=arm, ik_success=False)
                    kinematic_rejected.append(record)
                    continue
                record["ik_screen_backend"] = "curobo_collision_aware"
            elif callable(solve_pregrasp_ik):
                try:
                    solve_pregrasp_ik(
                        pregrasp_position,
                        quaternion_xyzw_to_wxyz(pregrasp_quaternion_xyzw),
                        arm=arm,
                        offset_translation=np.zeros(3),
                        include_lift=allow_lift,
                    )
                except Exception as error:
                    record["rejection_reason"] = "pregrasp_ik_infeasible"
                    record["ik_screen_error"] = (
                        f"{type(error).__name__}: {error}"
                    )
                    kinematic_rejected.append(record)
                    continue
                record["ik_screen_backend"] = "pyroki_kinematic"
            record["pregrasp_ik_feasible"] = True
            diverse = all(
                np.linalg.norm(record["position"] - other["position"]) > 0.02
                or (
                    Rotation.from_quat(record["quaternion"])
                    * Rotation.from_quat(other["quaternion"]).inv()
                ).magnitude() > np.deg2rad(18.0)
                for other in selected
            )
            if diverse:
                selected.append(record)
            if len(selected) == graspnet_top_k:
                break
        # Relax diversity when necessary, but never reinsert a pose rejected
        # by the directional/plausibility safety filter.  Returning a known
        # far-side, upward, or off-object pose merely to keep geometric
        # candidates at a fixed numeric index defeats the filter and makes
        # the public tool brittle.  Callers must treat candidate indices as
        # local to this observation and select from the returned aligned lists.
        selected_indices = {int(item["index"]) for item in selected}
        for record in ranked[:max_ik_screened_candidates]:
            if len(selected) == graspnet_top_k:
                break
            if int(record["index"]) not in selected_indices:
                if not bool(record.get("pregrasp_ik_feasible", False)):
                    continue
                record["diversity_backfill"] = True
                selected.append(record)
                selected_indices.add(int(record["index"]))
        graspnet_candidates = []
        for rank, record in enumerate(selected, start=1):
            grasp = (record["position"], record["quaternion"])
            pregrasp = self._pregrasp_from_grasp(
                *grasp, standoff_distance_m=pregrasp_distance_m
            )
            graspnet_candidates.append((f"graspnet_{rank}", pregrasp, grasp))
        simple_candidates, rejected_simple = screen_simple_pregrasps(
            simple_candidates
        )
        all_candidates = [*graspnet_candidates, *simple_candidates]
        if not all_candidates:
            self._report(
                "grasp_sampling",
                object_name=object_name,
                status="no_kinematically_feasible_candidates",
                rejected_simple_grasps=rejected_simple,
                kinematically_rejected_graspnet_count=len(kinematic_rejected),
            )
            return None, None
        grasp_artifact = None
        if self.runtime.debug_enabled:
            additional_world = np.stack(
                [
                    pose_matrix(position, quaternion_xyzw_to_wxyz(quaternion))
                    for _, _, (position, quaternion) in all_candidates
                ]
            )
            grasp_artifact = self.runtime.save_grasp_debug(
                poses_camera,
                scores,
                camera["intrinsics"],
                best["mask"],
                additional_grasp_poses_world=additional_world,
                additional_labels=tuple(item[0] for item in all_candidates),
                camera_observation=camera,
            )
        self._report(
            "grasp_sampling",
            object_name=object_name,
            status="graspnet_selected",
            sam3_score=sam3_score,
            sam3_mask_pixel_count=int(np.asarray(best["mask"], dtype=bool).sum()),
            graspnet_candidate_count=int(len(scores)),
            graspnet_scores=np.asarray(scores, dtype=np.float64).tolist(),
            pregrasp_distance_m=pregrasp_distance_m,
            grasp_depth_adjustment_m=grasp_depth_adjustment_m,
            requested_graspnet_top_k=graspnet_top_k,
            selected_graspnet_indices=[item["index"] for item in selected],
            selected_graspnet=[
                {
                    "index": item["index"],
                    "score": item["score"],
                    "rank_score": item["rank_score"],
                    "approach_direction_world": np.asarray(item["approach"]).tolist(),
                    "radial_alignment": item["radial_alignment"],
                    "diversity_backfill": bool(item.get("diversity_backfill", False)),
                    "pregrasp_ik_feasible": bool(
                        item.get("pregrasp_ik_feasible", False)
                    ),
                    "ik_screen_backend": item.get("ik_screen_backend"),
                    "grasp_world": self._pose_report(
                        item["position"], item["quaternion"], order="xyzw"
                    ),
                }
                for item in selected
            ],
            rejected_graspnet=[
                {
                    "index": item["index"],
                    "score": item["score"],
                    "reason": item["rejection_reason"],
                    "approach_direction_world": np.asarray(item["approach"]).tolist(),
                    "radial_alignment": item["radial_alignment"],
                }
                for item in rejected
            ],
            kinematically_rejected_graspnet=[
                {
                    "index": item["index"],
                    "score": item["score"],
                    "reason": item["rejection_reason"],
                    "error": item.get("ik_screen_error"),
                    "ik_screen_diagnostics": item.get(
                        "ik_screen_diagnostics"
                    ),
                }
                for item in kinematic_rejected
            ],
            max_ik_screened_candidates=max_ik_screened_candidates,
            simple_grasp_world=[
                {"label": label, **self._pose_report(*grasp, order="xyzw")}
                for label, _, grasp in simple_candidates
            ],
            rejected_simple_grasps=rejected_simple,
            candidate_labels=tuple(item[0] for item in all_candidates),
            artifact=None if grasp_artifact is None else str(grasp_artifact),
        )

        # Ordering is selected valid Contact-GraspNet proposals, nine raw
        # visible-OBB-center geometric poses, then four candidates corrected
        # away from the observed near surface. The GraspNet prefix can be
        # shorter than requested when the hard filter rejects proposals.
        return public_candidates(all_candidates)

    @staticmethod
    def _validate_mask(camera, mask):
        selected_mask = np.asarray(mask)
        expected_shape = np.asarray(camera['images']['depth']).squeeze().shape
        if selected_mask.ndim != 2 or selected_mask.shape != expected_shape:
            raise ValueError(f"Mask shape {selected_mask.shape} must match current depth shape {expected_shape}")
        if selected_mask.dtype.kind not in 'biuf' or not np.all(np.isfinite(selected_mask)):
            raise ValueError("mask must contain finite boolean or binary 0/1 values")
        if not np.all((selected_mask == 0) | (selected_mask == 1)):
            raise ValueError("mask must contain boolean or binary 0/1 values")
        selected_mask = selected_mask.astype(bool)
        return selected_mask

    def get_object_pose(
        self,
        object_name: str | None = None,
        *,
        min_score: float | None = None,
        mask: np.ndarray | None = None,
    ):
        score_threshold = (
            self.sam3_score_threshold if min_score is None else float(min_score)
        )
        if not 0.05 <= score_threshold <= 0.50:
            raise ValueError("min_score must be within [0.05, 0.50]")
        camera = self.runtime.get_camera_observation("head_camera")
        if mask is None:
            if not isinstance(object_name, str) or not object_name.strip():
                raise ValueError("Supply object_name or a current image mask")
            results = self.segment_sam3_text_prompt(
                camera["images"]["rgb"], object_name
            )
            if not results:
                raise ValueError("No sam3 detections")
            best = max(results, key=lambda item: float(item.get("score", 0.0)))
            sam3_score = float(best.get("score", 0.0))
            if sam3_score < score_threshold:
                self._report(
                    "object_pose",
                    object_name=object_name,
                    status="sam3_below_threshold",
                    sam3_score=sam3_score,
                    sam3_threshold=score_threshold,
                )
                return None, None, None, None, None
            selected_mask = best["mask"]
            geometry_source = "sam3_text"
        else:
            if min_score is not None:
                raise ValueError("min_score applies only to text segmentation; omit it with mask")
            selected_mask = self._validate_mask(camera, mask)
            sam3_score = None  # A caller-selected mask has no invented model confidence.
            geometry_source = "explicit_current_frame_mask"
        base_position, base_quat, _ = self.runtime.get_base_pose_world()
        base_from_world = invert_transform(pose_matrix(base_position, base_quat))
        base_camera = dict(camera, pose_mat=base_from_world @ camera["pose_mat"])
        points, obb = self._filtered_object_geometry(base_camera, selected_mask)
        object_debug_artifacts = None
        if bool(getattr(self.runtime, "debug_enabled", False)):
            # Keep diagnostic artifacts under the project output tree even
            # when a standalone/debug runtime was created without a run-local
            # ``LYT_OUTPUT_DIR``.  Normal evaluations pass their run directory
            # through ``runtime.output_dir`` and are unchanged.
            output_root = Path(self.runtime.output_dir).expanduser()
            project_root = Path(__file__).resolve().parents[3]
            if output_root.resolve() == project_root.resolve():
                from robolab.constants import DEFAULT_OUTPUT_DIR
                output_root = Path(DEFAULT_OUTPUT_DIR)
            output_dir = output_root / "object_pose_debug"
            output_dir.mkdir(parents=True, exist_ok=True)
            index = int(getattr(self.runtime, "_object_pose_debug_index", 0))
            setattr(self.runtime, "_object_pose_debug_index", index + 1)
            safe_name = "".join(
                character if character.isalnum() or character in "._-" else "_"
                for character in str(object_name or "mask")
            ).strip("._") or "object"
            stem = f"object_pose_{index:03d}_{safe_name}"
            rgb_path = output_dir / f"{stem}_rgb.png"
            mask_path = output_dir / f"{stem}_mask.png"
            point_cloud_path = output_dir / f"{stem}_points_xy.png"
            Image.fromarray(np.asarray(camera["images"]["rgb"])[..., :3].astype(np.uint8)).save(rgb_path)
            Image.fromarray(
                _mask_overlay(
                    camera["images"]["rgb"],
                    [selected_mask],
                    accepted_mask=selected_mask,
                )
            ).save(mask_path)
            _point_cloud_xy_debug_image(points, np.asarray(obb.center)).save(point_cloud_path)
            object_debug_artifacts = {
                "rgb": str(rgb_path),
                "mask": str(mask_path),
                "points_xy": str(point_cloud_path),
            }
            print(
                "[RoboLab/Lift2Tools] Saved object-pose debug: "
                f"rgb={rgb_path}, mask={mask_path}, points_xy={point_cloud_path}"
            )
        transform = np.eye(4, dtype=np.float64)
        transform[:3, :3] = np.asarray(obb.R, dtype=np.float64)
        transform[:3, 3] = np.asarray(obb.center, dtype=np.float64)
        position, quaternion_wxyz = decompose_pose_matrix(transform)
        extent = np.asarray(obb.extent, dtype=np.float64)
        self._report(
            "object_pose",
            object_name=object_name,
            status="success",
            geometry_source=geometry_source,
            sam3_score=sam3_score,
            sam3_mask_pixel_count=int(np.asarray(selected_mask, dtype=bool).sum()),
            filtered_point_count=int(len(points)),
            pose_base=self._pose_report(position, quaternion_wxyz, order="wxyz"),
            extent_m=extent.tolist(),
            debug_artifacts=object_debug_artifacts,
        )
        return (
            position,
            quaternion_wxyz,
            extent,
            points,
            obb,
        )

    def get_current_joint_positions(self) -> np.ndarray:
        return np.asarray(self.runtime.get_joint_positions(), dtype=np.float64)

    def get_robot_relative_eef_pose(self, arm: int = 0, *, reference: str = "eef"):
        arm = validate_arm(arm)
        if reference == "eef":
            position, quaternion_wxyz = self.runtime.get_eef_pose_base(arm)
        elif reference == "tcp":
            position, quaternion_wxyz = self.runtime.get_tcp_pose_base(arm)
        else:
            raise ValueError("reference must be 'eef' (flange) or 'tcp' (gripper center)")
        return position, quaternion_wxyz_to_xyzw(quaternion_wxyz)

    def solve_ik(
        self,
        position: np.ndarray,
        quaternion_wxyz: np.ndarray,
        arm: int = 0,
        offset_translation: np.ndarray | tuple[float, float, float] = (
            0.0,
            0.0,
            0.0,
        ),
        include_lift: bool = True,
    ) -> np.ndarray:
        validate_arm(arm)
        target_report = self._pose_report(position, quaternion_wxyz, order="wxyz")
        started_at = time.perf_counter()
        try:
            result = self.runtime.solve_lift2_ik_base(
                position,
                quaternion_wxyz,
                arm=arm,
                offset_translation=offset_translation,
                include_lift=include_lift,
            )
        except Exception as error:
            self._report(
                "solve_ik",
                arm=arm,
                status="exception",
                target_base=target_report,
                offset_translation_m=np.asarray(offset_translation).tolist(),
                include_lift=bool(include_lift),
                duration_s=time.perf_counter() - started_at,
                ik_diagnostics=getattr(
                    self.runtime, "last_ik_diagnostics", None
                ),
                error=f"{type(error).__name__}: {error}",
            )
            raise
        self._report(
            "solve_ik",
            arm=arm,
            status="success",
            target_base=target_report,
            offset_translation_m=np.asarray(offset_translation).tolist(),
            include_lift=bool(include_lift),
            duration_s=time.perf_counter() - started_at,
            solution_joint_positions=np.asarray(result).tolist(),
            ik_diagnostics=getattr(self.runtime, "last_ik_diagnostics", None),
        )
        return result

    def move_to_joint_positions(
        self, target_joint_positions, max_steps: int = 20, settle_steps: int = 10
    ) -> bool:
        target = np.asarray(target_joint_positions, dtype=np.float64).reshape(20)
        get_joints = getattr(self.runtime, "get_joint_positions", None)
        try:
            start = (
                None
                if get_joints is None
                else np.asarray(get_joints(), dtype=np.float64)
            )
        except Exception:
            start = None
        reached = self.runtime.move_to_joint_positions(
            target, max_steps=max_steps, settle_steps=settle_steps
        )
        motion_diagnostics = getattr(
            self.runtime, "get_last_joint_motion_diagnostics", lambda: None
        )()
        try:
            final = (
                None
                if get_joints is None
                else np.asarray(get_joints(), dtype=np.float64)
            )
        except Exception:
            final = None
        error = None if final is None else target - final
        active_error = None if error is None else error[4:16]
        self._report(
            "joint_execution",
            status=(
                "success"
                if reached
                else (motion_diagnostics or {}).get("status", "tolerance_not_reached")
            ),
            start_joint_positions=None if start is None else start.tolist(),
            target_joint_positions=target.tolist(),
            final_joint_positions=None if final is None else final.tolist(),
            joint_errors=None if error is None else error.tolist(),
            lift_error_m=None if error is None else float(error[3]),
            max_arm_error_rad=(
                None
                if active_error is None
                else float(np.max(np.abs(active_error)))
            ),
            ignored_base_error_rad=(
                None if error is None else error[:3].tolist()
            ),
            ignored_gripper_error_m=(
                None if error is None else error[16:20].tolist()
            ),
            max_steps=max_steps,
            settle_steps=settle_steps,
            joint_names=list(FULL_JOINT_NAMES),
            execution_diagnostics=motion_diagnostics,
        )
        return reached

    def goto_home_joint_position(
        self, arm: int = 0, max_steps: int = 300, settle_steps: int = 10
    ) -> bool:
        """Return one arm to its configured reset joint pose."""
        arm = validate_arm(arm)
        start = np.asarray(self.get_current_joint_positions(), dtype=np.float64)
        home = np.asarray(self.runtime.get_home_arm_joint_positions(arm), dtype=np.float64)
        reached = self.runtime.move_arm_to_joint_positions(
            arm, home, max_steps=max_steps, settle_steps=settle_steps
        )
        final = np.asarray(self.get_current_joint_positions(), dtype=np.float64)
        joint_slice = slice(4 + 6 * arm, 10 + 6 * arm)
        error = home - final[joint_slice]
        get_diagnostics = getattr(
            self.runtime, "get_last_arm_motion_diagnostics", None
        )
        execution_diagnostics = (
            None if get_diagnostics is None else get_diagnostics()
        )
        self._report(
            "home_joint_execution",
            arm=arm,
            status="success" if reached else "tolerance_not_reached",
            start_rad=start[joint_slice].tolist(),
            target_rad=home.tolist(),
            final_rad=final[joint_slice].tolist(),
            error_rad=error.tolist(),
            max_abs_error_rad=float(np.max(np.abs(error))),
            max_steps=max_steps,
            settle_steps=settle_steps,
            joint_names=list(ARM_JOINT_NAMES[arm]),
            execution_diagnostics=execution_diagnostics,
        )
        return reached

    def move_hand(
        self,
        target_pose,
        arm: int = 0,
        allow_lift: bool = True,
    ) -> bool:
        validate_arm(arm)
        if self.motion_planner is None:
            raise RuntimeError("CuRobo ARM planner is unavailable")
        target = self._coerce_single_pose(target_pose)
        if target is None:
            raise ValueError("Expected a base-frame (XYZ, XYZW) TCP target")
        self._report("cartesian_motion_request", arm=arm, allow_lift=bool(allow_lift),
                     target_base=self._pose_report(*target, order="xyzw"))
        result = bool(self.motion_planner.plan_and_execute(
            self._world_tcp(target), arm=arm, allow_lift=allow_lift
        ))
        planner_diagnostics = copy.deepcopy(
            getattr(self.motion_planner, "last_plan_diagnostics", None)
        )
        self._report(
            "cartesian_motion_result",
            arm=arm,
            status="success" if result else "failed",
            planner_outcome=(
                None
                if planner_diagnostics is None
                else planner_diagnostics.get("outcome")
            ),
            planner_diagnostics=planner_diagnostics,
        )
        return result

    def _world_tcp(self, pose):
        base_position, base_quat, _ = self.runtime.get_base_pose_world()
        pos, quat = base_pose_to_world(
            pose[0], quaternion_xyzw_to_wxyz(pose[1]), base_position, base_quat,
        )
        return pos, quaternion_wxyz_to_xyzw(quat)

    def _base_tcp(self, pose, base):
        pos, quat = world_pose_to_base(
            pose[0], quaternion_xyzw_to_wxyz(pose[1]), base[0], base[1],
        )
        return pos, quaternion_wxyz_to_xyzw(quat)

    def _arm_ik_motion(self, pose, arm):
        joints = self.solve_ik(pose[0], quaternion_xyzw_to_wxyz(pose[1]),
                               arm=arm, include_lift=False)
        if not self.motion_planner.plan_joint_state_and_execute(joints, arm=arm):
            return False
        actual, quat = self.get_robot_relative_eef_pose(arm, reference="tcp")
        angle = (Rotation.from_quat(quat).inv() * Rotation.from_quat(pose[1])).magnitude()
        return bool(np.linalg.norm(actual - pose[0]) <= self.grasp_position_tolerance_m
                    and angle <= math.radians(self.grasp_orientation_tolerance_deg))

    def lift_arm(self, arm: int = 0, height_m: float = 0.10) -> bool:
        """Raise the selected TCP along base +Z at fixed carriage height."""
        arm = validate_arm(arm)
        if not math.isfinite(height_m) or height_m < 0:
            raise ValueError("height_m must be finite and non-negative")
        if height_m == 0:
            return True
        position, quat = self.get_robot_relative_eef_pose(arm, reference="tcp")
        return self._arm_ik_motion((np.asarray(position) + [0., 0., height_m], quat), arm)

    def _gripper_command(self, arm, opening):
        arm = validate_arm(arm)
        # One shared command and one time budget, including calls from grasp_object.
        ok = bool(self.runtime.command_gripper(arm, opening))
        self._report("gripper", arm=arm, command="open" if opening else "close",
                     runtime_result=ok, failure_reason=None if ok else "timeout_or_interruption")
        return ok

    def open_gripper(self, arm: int = 0) -> bool:
        return self._gripper_command(arm, 1.0)

    def close_gripper(self, arm: int = 0) -> bool:
        return self._gripper_command(arm, 0.0)

    def grasp_object(
        self, grasp_pose, *, arm=0, pregrasp_pose=None, lift_height_m=0.10,
        approach_offset=None, planning_scope="upper_body",
    ) -> bool:
        """Execute the requested TCP motions. Keep stage details in the tool trace."""
        arm = validate_arm(arm)
        if planning_scope not in ("arm", "upper_body", "whole_body"):
            raise ValueError("planning_scope must be arm, upper_body or whole_body")
        if not math.isfinite(lift_height_m) or lift_height_m < 0:
            raise ValueError("lift_height_m must be finite and non-negative")
        grasp = self._coerce_single_pose(grasp_pose)
        if grasp is None:
            raise ValueError("grasp_pose must be a base-frame (XYZ, XYZW) pair")
        if approach_offset is not None:
            if pregrasp_pose is not None:
                raise ValueError("Supply pregrasp_pose or approach_offset, not both")
            offset = np.asarray(approach_offset, dtype=float)
            if offset.shape != (6,) or not np.isfinite(offset).all():
                raise ValueError("approach_offset requires dx, dy, dz, roll, pitch, yaw")
            rotation = Rotation.from_euler("xyz", offset[3:]) * Rotation.from_quat(grasp[1])
            pregrasp_pose = (grasp[0] + offset[:3], rotation.as_quat())
        if pregrasp_pose is None:
            pregrasp_pose = self._pregrasp_from_grasp(*grasp)
        pregrasp, grasp = self._require_single_grasp_pair(pregrasp_pose, grasp)
        self._report("grasp_start", arm=arm,
                     pregrasp_base=self._pose_report(*pregrasp, order="xyzw"),
                     grasp_base=self._pose_report(*grasp, order="xyzw"),
                     planning_scope=planning_scope, lift_height_m=lift_height_m)

        def execute(stage, action):
            start = time.perf_counter()
            try:
                reached = bool(action())
            except Exception as error:
                self._report("grasp_phase", phase_name=stage, arm=arm, reached=False,
                             error=str(error), duration_s=time.perf_counter() - start)
                raise
            self._report("grasp_phase", phase_name=stage, arm=arm, reached=reached,
                         duration_s=time.perf_counter() - start)
            return reached

        def move_pregrasp():
            nonlocal grasp
            if planning_scope == "whole_body":
                target_world = self._world_tcp(grasp)
                reached = self.motion_planner.plan_whole_body(self._world_tcp(pregrasp), arm)
                grasp = self._base_tcp(target_world, self.runtime.get_base_pose_world())
                return reached
            return self.move_hand(pregrasp, arm=arm, allow_lift=planning_scope == "upper_body")

        ok = (
            execute("open_gripper", lambda: self.open_gripper(arm))
            and execute("pregrasp_plan_execute", move_pregrasp)
            and execute("grasp_execute", lambda: self._arm_ik_motion(grasp, arm))
            and execute("close_gripper", lambda: self.close_gripper(arm))
        )
        if ok and lift_height_m > 0:
            ok = execute("postgrasp_lift",
                         lambda: self.lift_arm(arm, height_m=lift_height_m))
        return ok

    def get_robot_position(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        position, quaternion_wxyz, yaw = self.runtime.get_base_pose_world()
        return (
            np.array(position),
            np.array(quaternion_wxyz_to_xyzw(quaternion_wxyz)),
            np.array(yaw),
        )

    def get_room_context(self) -> dict[str, Any]:
        context = dict(self.runtime.get_room_context())
        context.pop("success", None)
        return context

    def navigation_planning_footprint(self, *, body_only: bool = False):
        """Internal collision shape shared by docking and execution.

        This is not a registered agent tool and exposes no object geometry to
        policy code. Lightweight backends can retain their robot-only model.
        """
        builder = getattr(self.runtime, "navigation_planning_footprint", None)
        if builder is None:
            return None
        return builder(body_only=body_only)

    def get_room_navigation_route(self, destination: str) -> dict[str, Any]:
        route = self.runtime.get_room_navigation_route(destination)
        route = dict(route)
        if route.pop("success"):
            self._docking_footprint_goal = route["goal_pose_world_xyyaw"]
            self._docking_footprint_scope = route["footprint_scope"]
            base, _, yaw = self.get_robot_position()
            route["goal_pose_base_xyyaw"] = planar_pose(
                route["goal_pose_world_xyyaw"], base, yaw, to_world=False
            ).tolist()
        return route

    def check_navigation_reachability(self, pose_world, *, footprint_scope="body") -> bool:
        if footprint_scope not in ("body", "full"):
            raise ValueError("footprint_scope must be body or full")
        pose_xyyaw_world = np.asarray(pose_world, dtype=float)
        if pose_xyyaw_world.shape != (3,) or not np.isfinite(pose_xyyaw_world).all():
            raise ValueError("pose_world requires finite (x, y, yaw)")
        started = time.perf_counter()
        checker = self.runtime.navigation_pose_is_reachable
        reachable = bool(
            checker(
                pose_xyyaw_world,
                footprint_scope=footprint_scope,
            )
        )
        if reachable:
            self._docking_footprint_goal = pose_xyyaw_world.copy()
            self._docking_footprint_scope = footprint_scope
        self._report(
            "navigation_pose_candidate_check", duration_s=time.perf_counter()-started,
            pose_xyyaw_world=np.asarray(
                pose_xyyaw_world, dtype=np.float64
            ).reshape(3).tolist(),
            reachable=reachable,
        )
        return reachable

    def navigate_to_pose(self, pose_2d, *, fallback_offset_m=0.10):
        if not 0 <= fallback_offset_m <= 0.5:
            raise ValueError("fallback_offset_m must be in [0, 0.5]")
        route = pose_2d if isinstance(pose_2d, dict) else None
        if route is not None:
            if "goal_pose_base_xyyaw" not in pose_2d:
                raise ValueError("Expected a successful current room route")
            pose_2d = pose_2d["goal_pose_base_xyyaw"]
        base, _, yaw = self.get_robot_position()
        pose_2d = planar_pose(pose_2d, base, yaw, to_world=True)
        if route is not None and "goal_pose_world_xyyaw" in route:
            original = np.asarray(route["goal_pose_world_xyyaw"], dtype=float)
            if (np.linalg.norm(original[:2] - pose_2d[:2]) > .01
                    or abs(math.remainder(original[2] - pose_2d[2], math.tau)) > .01):
                raise ValueError("Base has moved. Recompute the room route before navigating.")
        call_number = int(getattr(self, "_navigation_debug_call_index", 0)) + 1
        self._navigation_debug_call_index = call_number
        capture_token = None
        video_result = None
        # Full eval already writes a low-frequency third-person/ego stream.
        # A second per-tool head-camera clip duplicates rendering and encoding
        # work; reserve it for diagnostic runs where the tool-local trace is
        # explicitly requested.
        if (
            bool(getattr(self.runtime, "debug_enabled", False))
            and getattr(self.runtime, "evaluation_mode", None) == "diagnostic"
            and self.runtime.video_capture_enabled
        ):
            capture_token = self.runtime.start_head_camera_video_capture()
        result = None
        try:
            result = self._navigate_to_pose_candidates(
                pose_2d,
                debug_call_number=call_number, fallback_offset_m=fallback_offset_m,
            )
        finally:
            if capture_token is not None:
                video_path = (
                    Path(self.runtime.output_dir)
                    / "navigation_debug"
                    / f"navigate_to_pose_call_{call_number:03d}_head_camera.mp4"
                )
                video_result = self.runtime.finish_head_camera_video_capture(
                    capture_token, video_path
                )
        return bool(result["success"])

    def navigate_relative(
        self,
        *,
        forward_m: float = 0.0,
        lateral_m: float = 0.0,
        delta_yaw: float = 0.0,
        final_xy_tolerance: float = 0.01,
        final_yaw_tolerance: float = 0.052,
    ) -> bool:
        """Track the requested displacement and signed turn from wheel odometry."""

        final_xy_tolerance = float(final_xy_tolerance)
        final_yaw_tolerance = float(final_yaw_tolerance)
        if not math.isfinite(final_xy_tolerance) or not 0.002 <= final_xy_tolerance <= 0.01:
            raise ValueError("final_xy_tolerance must be within [0.002, 0.01] m")
        if not math.isfinite(final_yaw_tolerance) or not math.radians(0.25) <= final_yaw_tolerance <= math.radians(3.0):
            raise ValueError("final_yaw_tolerance must be within [0.25, 3.0] degrees in radians")

        delta = np.asarray((forward_m, lateral_m, delta_yaw), dtype=np.float64)
        if not np.all(np.isfinite(delta)):
            raise ValueError("Relative navigation delta must contain finite values")
        result = self.runtime.drive_relative(delta, final_xy_tolerance, final_yaw_tolerance)
        self._report("relative_motion_result", **result)
        return bool(result["success"])

    def _navigate_to_pose_candidates(self, pose_2d, *, debug_call_number=1, fallback_offset_m=0.10):
        """Try the requested pose and four nearby poses with independent A*.

        ``success`` is true only when the originally requested pose is reached.
        Reaching a nearby candidate is reported as an alternative outcome so
        the caller can decide whether to continue from that physical pose.
        """

        robot_pos, _, robot_yaw = self.get_robot_position()
        robot_pose = (robot_pos[0], robot_pos[1], robot_yaw)
        goal = np.asarray(pose_2d, dtype=np.float64).reshape(3)
        if not np.all(np.isfinite(goal)):
            raise ValueError("navigate_to_pose goal must contain finite x, y, yaw")

        candidate_offset_m = float(fallback_offset_m)
        forward = np.array((np.cos(goal[2]), np.sin(goal[2])), dtype=np.float64)
        left = np.array((-forward[1], forward[0]), dtype=np.float64)
        offsets = (
            np.zeros(2, dtype=np.float64),
            candidate_offset_m * left,
            -candidate_offset_m * left,
            -candidate_offset_m * forward,
            candidate_offset_m * forward,
        )
        if not candidate_offset_m:
            offsets = offsets[:1]
        waypoints = np.asarray(
            [np.array((*(goal[:2] + offset), goal[2])) for offset in offsets],
            dtype=np.float64,
        )
        num_waypoints = len(waypoints)
        candidate_attempts = []
        remembered_goal = getattr(self, "_docking_footprint_goal", None)
        footprint_scope = "full"
        if (
            remembered_goal is not None
            and np.allclose(
                goal[:2],
                np.asarray(remembered_goal, dtype=np.float64)[:2],
                atol=1e-7,
                rtol=0,
            )
            and abs(
                math.remainder(float(goal[2]) - float(remembered_goal[2]), math.tau)
            ) <= 1e-7
        ):
            footprint_scope = self._docking_footprint_scope
        # Always plan with current joints, even after a successful earlier check.
        footprint_joint_positions = self.runtime.get_joint_positions()
        final_xy_tolerance = 0.08
        final_yaw_tolerance = float(np.deg2rad(8.0))
        self._report(
            "navigation_request",
            requested_goal_xyyaw=goal.tolist(),
            robot_start_xyyaw=np.asarray(robot_pose, dtype=np.float64).tolist(),
            capx_candidate_count=num_waypoints,
            candidate_layout="center_left_right_back_front",
            candidate_offset_m=candidate_offset_m,
        )
        for candidate_index, waypoint in enumerate(waypoints):
            movement_number = 1 + sum(
                bool(attempt.get("executed", False))
                and int(attempt.get("execution_steps", 0)) > 0
                for attempt in candidate_attempts
            )
            candidate_result = self.runtime.navigate_to_pose(
                waypoint,
                candidate_index=candidate_index,
                requested_goal_pose=goal,
                candidate_waypoints=waypoints,
                footprint_joint_positions=footprint_joint_positions,
                debug_call_number=debug_call_number,
                debug_movement_number=movement_number,
                footprint_scope=footprint_scope,
            )
            if not isinstance(candidate_result, dict):
                raise RuntimeError(
                    "Agent-tool A* runtime returned a non-structured candidate "
                    f"result: {candidate_result!r}"
                )
            self._report("navigation_planning", duration_s=candidate_result.get("planning_time_s", 0.))
            candidate_attempts.append(candidate_result)
            # A candidate that started physical motion but did not reach its
            # waypoint is not a planning fallback: the measured pose is now
            # uncertain, so do not issue another precomputed nearby motion.
            if bool(candidate_result.get("executed", False)) and int(
                candidate_result.get("execution_steps", 0)
            ) > 0 and not bool(candidate_result.get("reached", False)):
                break
            position, _, yaw = self.get_robot_position()
            requested_position_error = float(
                np.linalg.norm(np.asarray(position[:2]) - goal[:2])
            )
            requested_yaw_error = float(
                abs(
                    np.arctan2(
                        np.sin(goal[2] - float(yaw)),
                        np.cos(goal[2] - float(yaw)),
                    )
                )
            )
            requested_goal_reached = bool(
                requested_position_error <= final_xy_tolerance
                and requested_yaw_error <= final_yaw_tolerance
            )
            terminal_task_success = bool(
                candidate_result.get("task_success_terminated", False)
            )
            candidate_position_error = float(
                np.linalg.norm(np.asarray(position[:2]) - waypoint[:2])
            )
            candidate_yaw_error = float(
                abs(
                    np.arctan2(
                        np.sin(waypoint[2] - float(yaw)),
                        np.cos(waypoint[2] - float(yaw)),
                    )
                )
            )
            candidate_goal_reached = bool(
                candidate_result.get("reached", False)
                and candidate_position_error <= final_xy_tolerance
                and candidate_yaw_error <= final_yaw_tolerance
            )
            self._report(
                "navigation_candidate_result",
                candidate_index=candidate_index,
                candidate_xyyaw=np.asarray(waypoint, dtype=np.float64).tolist(),
                candidate_goal_reached=candidate_goal_reached,
                candidate_position_error_m=candidate_position_error,
                candidate_yaw_error_rad=candidate_yaw_error,
                requested_goal_position_error_m=requested_position_error,
                requested_goal_yaw_error_rad=requested_yaw_error,
                requested_goal_reached=requested_goal_reached,
                planner=candidate_result,
            )
            if candidate_goal_reached:
                print("Reached waypoint", waypoint)
                final_pose = [
                    float(position[0]),
                    float(position[1]),
                    float(yaw),
                ]
                navigation_progress_m = float(
                    np.linalg.norm(np.asarray(final_pose[:2]) - goal[:2])
                )
                displacement_from_start_m = float(
                    np.linalg.norm(
                        np.asarray(final_pose[:2])
                        - np.asarray(robot_pose[:2], dtype=np.float64)
                    )
                )
                movement_performed = any(
                    bool(attempt.get("executed", False))
                    and int(attempt.get("execution_steps", 0)) > 0
                    for attempt in candidate_attempts
                )
                alternative_candidate_reached = bool(
                    candidate_index > 0 and not requested_goal_reached
                )
                zero_motion_fallback = bool(
                    alternative_candidate_reached and not movement_performed
                )
                if requested_goal_reached:
                    message = (
                        "Reached the originally requested navigation goal using "
                        f"candidate {candidate_index + 1} of {num_waypoints}."
                    )
                elif zero_motion_fallback:
                    message = (
                        f"The robot was already at nearby alternative candidate "
                        f"{candidate_index + 1} of {num_waypoints}. No movement "
                        "was performed and the requested goal was not reached."
                    )
                else:
                    message = (
                        f"Reached nearby alternative candidate "
                        f"{candidate_index + 1} of {num_waypoints}; the requested "
                        "goal was not reached."
                    )
                result = {
                    "success": bool(requested_goal_reached),
                    "candidate_goal_reached": True,
                    "candidate_index": candidate_index,
                    "candidate_number": candidate_index + 1,
                    "candidate_count": num_waypoints,
                    "candidate_goal_pose": np.asarray(
                        waypoint, dtype=np.float64
                    ).tolist(),
                    "selected_candidate_pose": np.asarray(
                        waypoint, dtype=np.float64
                    ).tolist(),
                    "requested_goal_pose": goal.tolist(),
                    "waypoint_index": candidate_index,
                    "waypoint_number": candidate_index + 1,
                    "waypoint_xyyaw": np.asarray(waypoint, dtype=np.float64).tolist(),
                    "requested_goal_reached": requested_goal_reached,
                    "selected_candidate_is_requested_goal": bool(candidate_index == 0),
                    "alternative_candidate_reached": alternative_candidate_reached,
                    "next_action_allowed": bool(requested_goal_reached),
                    "movement_performed": movement_performed,
                    "zero_motion_fallback": zero_motion_fallback,
                    "navigation_progress_m": displacement_from_start_m,
                    "distance_from_requested_goal_m": navigation_progress_m,
                    "final_pose": final_pose,
                    "distance_to_candidate_goal": candidate_position_error,
                    "candidate_yaw_error": candidate_yaw_error,
                    "candidate_attempts": candidate_attempts,
                    "message": message,
                    "failure_code": (
                        None
                        if requested_goal_reached
                        else "REQUESTED_GOAL_UNREACHED_ALTERNATIVE_REACHED"
                    ),
                    "failure_reason": (
                        None if requested_goal_reached else "alternative_candidate_reached"
                    ),
                    "navigation_debug_call_number": debug_call_number,
                }
                artifacts = self._save_navigation_summary(
                    goal,
                    waypoints,
                    result,
                    debug_call_number=debug_call_number,
                )
                return result
            if terminal_task_success or candidate_result.get("executed"):
                break
        final_position, _, final_yaw = self.get_robot_position()
        final_pose = [
            float(final_position[0]),
            float(final_position[1]),
            float(final_yaw),
        ]
        displacement_from_start_m = float(
            np.linalg.norm(
                np.asarray(final_pose[:2])
                - np.asarray(robot_pose[:2], dtype=np.float64)
            )
        )
        distance_from_requested_goal_m = float(
            np.linalg.norm(np.asarray(final_pose[:2]) - goal[:2])
        )
        execution_interrupted = any(
            bool(attempt.get("executed", False))
            and int(attempt.get("execution_steps", 0)) > 0
            and not bool(attempt.get("reached", False))
            for attempt in candidate_attempts
        )
        if execution_interrupted:
            failure_code = "NAVIGATION_EXECUTION_INTERRUPTED"
            failure_reason = str(
                candidate_attempts[-1].get(
                    "failure_reason", "candidate_execution_failed"
                )
            )
            message = (
                "Navigation execution stopped before the requested goal; "
                "the measured final pose is valid and the caller may plan "
                "another bounded navigation action from it."
            )
        else:
            failure_code = "ALL_CANDIDATES_UNREACHABLE"
            failure_reason = "all_candidates_failed"
            message = "No navigation candidate could be reached."
        result = {
            "success": False,
            "candidate_goal_reached": False,
            "candidate_index": None,
            "candidate_number": None,
            "candidate_count": num_waypoints,
            "candidate_goal_pose": None,
            "selected_candidate_pose": None,
            "requested_goal_pose": goal.tolist(),
            "waypoint_index": None,
            "waypoint_number": None,
            "waypoint_xyyaw": None,
            "requested_goal_reached": False,
            "selected_candidate_is_requested_goal": False,
            "alternative_candidate_reached": False,
            "next_action_allowed": bool(execution_interrupted),
            "movement_performed": any(
                bool(attempt.get("executed", False))
                and int(attempt.get("execution_steps", 0)) > 0
                for attempt in candidate_attempts
            ),
            "zero_motion_fallback": False,
            "navigation_progress_m": displacement_from_start_m,
            "distance_from_requested_goal_m": distance_from_requested_goal_m,
            "final_pose": final_pose,
            "candidate_attempts": candidate_attempts,
            "failure_code": failure_code,
            "failure_reason": failure_reason,
            "message": message,
            "navigation_debug_call_number": debug_call_number,
        }
        artifacts = self._save_navigation_summary(
            goal,
            waypoints,
            result,
            debug_call_number=debug_call_number,
        )
        return result

    def _save_navigation_summary(
        self,
        requested_goal,
        candidates,
        result,
        *,
        debug_call_number: int,
    ) -> dict[str, str]:
        if not bool(getattr(self.runtime, "debug_enabled", False)):
            return {}
        output_dir = Path(self.runtime.output_dir) / "navigation_debug"
        output_dir.mkdir(parents=True, exist_ok=True)
        stem = f"navigate_to_pose_call_{debug_call_number:03d}"
        overview_path = output_dir / f"{stem}_overview.png"
        overview_writer = getattr(self.runtime, "save_navigation_call_overview", None)
        overview = None
        if overview_writer is not None:
            overview = overview_writer(
                overview_path,
                requested_goal_pose=requested_goal,
                candidate_waypoints=candidates,
                candidate_attempts=result.get("candidate_attempts", ()),
                final_pose=result.get("final_pose"),
                debug_call_number=debug_call_number,
            )
        artifacts = {
            "summary_json": str(output_dir / f"{stem}_summary.json"),
        }
        if overview is not None:
            artifacts["overview_image"] = str(overview)
        payload = {
            "navigation_debug_call_number": debug_call_number,
            "requested_goal_pose": np.asarray(
                requested_goal, dtype=np.float64
            ).tolist(),
            "candidate_waypoints": np.asarray(
                candidates, dtype=np.float64
            ).tolist(),
            **result,
            "navigation_debug_artifacts": artifacts,
        }
        Path(artifacts["summary_json"]).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return artifacts

    def find_object_base_rotate(self, object_name: str) -> bool:
        """Search five symmetric headings and retain same-pose detections.

        The former seven-step monotonic sweep paid for almost a complete turn
        before checking the opposite side and was commonly called again by a
        policy.  Five evenly spaced absolute headings cover the circle with a
        much smaller expected rotation.  Camera rendering is throttled inside
        base motion and refreshed once at each stopped heading.
        """

        key = str(object_name).strip().lower()
        position, _, yaw = self.get_robot_position()
        position = np.asarray(position, dtype=np.float64)
        yaw = float(yaw)
        sim_step = int(getattr(self.runtime, "_sim_step_count", 0))
        # Some lightweight/adapted runtimes construct the capability object
        # without invoking its concrete initializer.  Keep caching optional
        # instead of making object search fail before its first camera query.
        cache = getattr(self, "_object_search_cache", None)
        if cache is None:
            cache = {}
            self._object_search_cache = cache
        cached = cache.get(key)
        if cached is not None:
            cached_step = int(cached.get("sim_step", -1))
            cached_position = np.asarray(cached.get("position", (np.inf, np.inf, np.inf)))
            cached_yaw = float(cached.get("yaw", np.inf))
            yaw_error = abs(math.atan2(math.sin(yaw - cached_yaw), math.cos(yaw - cached_yaw)))
            if (
                sim_step >= cached_step
                and np.linalg.norm(position[:2] - cached_position[:2]) <= 0.03
                and yaw_error <= math.radians(5.0)
            ):
                self._report(
                    "base_rotation_search_cache_hit",
                    object_name=object_name,
                    sim_step=sim_step,
                    found=bool(cached.get("found", True)),
                )
                return bool(cached.get("found", True))

        initial_position = position.copy()
        initial_yaw = yaw
        # Five headings are 72 degrees apart around the full circle, matching
        # the head camera's useful horizontal coverage without revisiting the
        # start direction.  Visit them in circular order: alternating left and
        # right would require two 144-degree reversals (432 degrees total),
        # while this order has the same symmetric coverage in only 288 degrees.
        heading_offsets = (
            0.0,
            math.radians(72.0),
            math.radians(144.0),
            math.radians(-144.0),
            math.radians(-72.0),
        )
        for index, heading_offset in enumerate(heading_offsets):
            if index:
                position, _, yaw = self.get_robot_position()
                start_pose = np.array((position[0], position[1], float(yaw)))
                new_pose = np.array(
                    (initial_position[0], initial_position[1], initial_yaw + heading_offset),
                    dtype=np.float64,
                )
                new_pose[2] = math.atan2(
                    math.sin(float(new_pose[2])), math.cos(float(new_pose[2]))
                )
                turn_distance = abs(
                    math.atan2(
                        math.sin(float(new_pose[2]) - float(yaw)),
                        math.cos(float(new_pose[2]) - float(yaw)),
                    )
                )
                get_step_dt = getattr(self.runtime, "get_sim_step_dt", None)
                step_dt = (
                    float(get_step_dt()) if get_step_dt is not None else 1.0 / 15.0
                )
                search_angular_speed = 1.2
                # The proportional tracker brakes as its yaw error shrinks,
                # so a pure distance/speed deadline is insufficient.  Keep a
                # modest settling allowance without imposing a fixed wait on
                # successful turns (the tracker exits immediately on reach).
                tracking_steps = max(
                    20,
                    int(
                        math.ceil(
                            turn_distance / (search_angular_speed * step_dt)
                        )
                    )
                    + 12,
                )
                rotated = self.runtime.execute_base_pose_trajectory(
                    np.vstack((start_pose, new_pose)),
                    rotation_angular_speed=search_angular_speed,
                    tracking_max_steps=tracking_steps,
                    position_tolerance=0.03,
                    yaw_tolerance=float(np.deg2rad(8.0)),
                )
                self._report(
                    "base_rotation_search_step",
                    object_name=object_name,
                    index=index,
                    start_xyyaw=start_pose.tolist(),
                    target_xyyaw=new_pose.tolist(),
                    rotation_executed=bool(rotated),
                )
                print("Rotated base toward pose", new_pose, "reached=", rotated)
            else:
                self._report(
                    "base_rotation_search_step",
                    object_name=object_name,
                    index=index,
                    current_view_only=True,
                    rotation_executed=None,
                )
            camera = self.runtime.get_camera_observation("head_camera")
            results = self.segment_sam3_text_prompt(
                camera["images"]["rgb"], object_name
            )
            if len(results) == 0:
                continue
            scores = [result["score"] for result in results]
            if np.max(scores) > self.sam3_score_threshold:
                position, _, yaw = self.get_robot_position()
                cache[key] = {
                    "position": np.asarray(position, dtype=np.float64).tolist(),
                    "yaw": float(yaw),
                    "sim_step": int(getattr(self.runtime, "_sim_step_count", 0)),
                    "found": True,
                }
                print("Object found")
                return True
        position, _, yaw = self.get_robot_position()
        cache[key] = {
            "position": np.asarray(position, dtype=np.float64).tolist(),
            "yaw": float(yaw),
            "sim_step": int(getattr(self.runtime, "_sim_step_count", 0)),
            "found": False,
        }
        return False

    def move_lift(self, target_position: float, max_steps: int = 240) -> bool:
        try:
            start_position = float(self.runtime.get_joint4_position())
        except (AttributeError, NotImplementedError):
            start_position = None
        self._report(
            "platform_lift_request",
            start_joint4_m=start_position,
            target_joint4_m=float(target_position),
            max_steps=int(max_steps),
        )
        reached = bool(
            self.runtime.move_lift(target_position, max_steps=max_steps)
        )
        try:
            final_position = float(self.runtime.get_joint4_position())
        except (AttributeError, NotImplementedError):
            final_position = None
        self._report(
            "platform_lift_result",
            status="success" if reached else "tolerance_not_reached",
            start_joint4_m=start_position,
            target_joint4_m=float(target_position),
            final_joint4_m=final_position,
            error_m=(
                None
                if final_position is None
                else float(target_position) - final_position
            ),
            max_steps=int(max_steps),
            runtime_diagnostics=copy.deepcopy(
                getattr(self.runtime, "last_lift_diagnostics", None)
            ),
        )
        return reached

    def settle_robot(self) -> None:
        self.runtime.settle_robot()

    def save_current_observation(self, name: str) -> None:
        self.runtime.save_current_observation(name)
        safe_name = "".join(
            character if character.isalnum() or character in "._-" else "_"
            for character in str(name)
        ).strip("._") or "observation"
        output_dir = Path(os.environ.get('ROBOLAB_PUBLIC_OUTPUT_DIR', str(Path(self.runtime.output_dir) / 'public'))) / "observations"
        artifacts = [str(output_dir / f"{safe_name}_rgb.png")]
        self._report("observation_artifact", public_files=artifacts)

    def write_video(self, name: str) -> None:
        name = "".join(character if character.isalnum() or character in "._-" else "_"
                       for character in str(name)).strip("._") or "video"
        frames = self.runtime.get_video_frames(clear=False)
        suffixes = {
            "rgb": name,
            "ego": f"{name}_ego",
            "left_wrist": f"{name}_left_wrist",
            "right_wrist": f"{name}_right_wrist",
            "external_ego": f"{name}_external_ego",
        }
        artifacts = []
        for key, suffix in suffixes.items():
            if key not in frames or not frames[key]:
                continue
            public = key in {'ego', 'left_wrist', 'right_wrist'}
            root = (Path(self.runtime.output_dir) / 'operator_videos' if not public else
                    Path(os.environ.get('ROBOLAB_PUBLIC_OUTPUT_DIR', str(Path(self.runtime.output_dir) / 'public'))))
            path = root / f"video_{suffix}.mp4"
            path.parent.mkdir(parents=True, exist_ok=True)
            with imageio.get_writer(
                path, fps=30, format="FFMPEG", codec="libx264", macro_block_size=1,
                ffmpeg_params=["-filter_threads", "1", "-threads", "1"]
            ) as writer:
                for frame in frames[key]:
                    writer.append_data(np.ascontiguousarray(frame))
            if public:
                artifacts.append(str(path))
                print(f"Saved public video: {path}")
        self._report("video_artifact", public_files=artifacts)


__all__ = ["Lift2ToolCapabilities", "segmented_world_points"]
