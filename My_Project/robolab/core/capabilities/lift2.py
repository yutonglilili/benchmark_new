"""Project-owned tool capabilities for ARX Lift2."""

from __future__ import annotations

import json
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
    contact_grasp_camera_to_tcp_world,
    decompose_pose_matrix,
    quaternion_wxyz_to_xyzw,
    quaternion_xyzw_to_wxyz,
)
from robolab.core.motion.lift2_model import (
    ARM_JOINT_NAMES,
    FULL_JOINT_NAMES,
    validate_arm,
)
from robolab.core.navigation.constants import NAVIGATION_CANDIDATE_OFFSET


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
        self._diagnostic_events: list[dict[str, Any]] = []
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

    def _gripper_snapshot_report(self, arm: int) -> Any:
        reader = getattr(self.runtime, "get_gripper_diagnostic_snapshot", None)
        if reader is None:
            return None
        try:
            return reader(arm)
        except Exception as error:
            return {"diagnostic_error": f"{type(error).__name__}: {error}"}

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
        debug_enabled = bool(getattr(self.runtime, "debug_enabled", False))
        best = (
            max(results, key=lambda result: float(result.get("score", 0.0)))
            if results
            else None
        )
        best_score = 0.0 if best is None else float(best.get("score", 0.0))
        masks = (
            [
                result["mask"]
                for result in results
                if result.get("score", 0.0) > 0.05
            ]
            if debug_enabled
            else []
        )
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
        masks = (
            [
                result["mask"]
                for result in results
                if result.get("score", 0.0) > 0.05
            ]
            if debug_enabled
            else []
        )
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
    def _sample_simple_grasp_pose(object_obb):
        grasp_position = np.asarray(object_obb.center, dtype=np.float64).copy()
        # The physical finger pads extend from left_link16 along gripper local
        # +X and close along local Y.  Map local +X to world -Z for a top-down
        # approach and local Y to world -X so the fingers are horizontal in the
        # ego view.
        topdown_rotation = np.array(
            ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0), (-1.0, 0.0, 0.0)),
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
    def _grasp_result_template(object_name: Any, arm: Any) -> dict[str, Any]:
        """Return the stable public result shape used by ``grasp_object``.

        The grasp tool is called by an agent, so expected execution failures
        (invalid candidates, unreachable IK, planner/runtime errors, and
        contact-check failures) must be data, not uncaught Python exceptions.
        Keep all phase flags present even when failure happens before a phase
        starts; this makes the result safe to consume without defensive
        ``try/except`` or key probing.
        """

        return {
            "success": False,
            "object_name": object_name,
            "arm": arm,
            "pregrasp_reached": False,
            "grasp_reached": False,
            "gripper_closed": False,
            "contact_at_grasp": False,
            "contact_after_lift": False,
            "object_retained": False,
            "postgrasp_lift_reached": False,
            "failure_phase": None,
            "failure_code": None,
            "error": None,
            "exception_type": None,
        }

    @classmethod
    def _grasp_failure_code(cls, stage: str, error: BaseException) -> str:
        """Map an internal execution stage to a stable contract code."""

        if stage in {"validate_arm", "input_validation"}:
            return "INVALID_ARM" if stage == "validate_arm" else "INVALID_GRASP_POSE"
        if stage in {"pregrasp_ik", "grasp_ik"}:
            return "IK_FAILED"
        if stage in {"open_gripper", "close_gripper"}:
            return "GRIPPER_EXECUTION_FAILED"
        if stage == "pregrasp_execute":
            return "PREGRASP_EXECUTION_FAILED"
        if stage == "grasp_execute":
            return "GRASP_EXECUTION_FAILED"
        if stage == "postgrasp_lift":
            return "POSTGRASP_LIFT_FAILED"
        if stage == "postgrasp_lift_contact_check":
            return "CONTACT_CHECK_FAILED"
        # Preserve a useful distinction for direct callers that trigger an IK
        # implementation which raises before the stage marker is updated.
        message = str(error).lower()
        if "ik" in message:
            return "IK_FAILED"
        return "GRASP_EXECUTION_FAILED"

    def grasp_object(
        self, pregrasp_pose, grasp_pose, object_name: str, arm: int = 0
    ) -> dict[str, Any]:
        """Execute a grasp and *always* return the documented result mapping."""

        result = self._grasp_result_template(object_name, arm)
        self._active_grasp_result = result
        self._grasp_object_stage = "validate_arm"
        try:
            value = self._grasp_object_impl(
                pregrasp_pose, grasp_pose, object_name, arm
            )
            if isinstance(value, dict):
                # Older success/failure paths predate the error fields.  Fill
                # them in here so every return has one stable schema.
                result.update(value)
                for key, default in self._grasp_result_template(object_name, arm).items():
                    result.setdefault(key, default)
                return result
            # Defensive fallback for a future implementation regression.
            result["failure_phase"] = "execution"
            result["failure_code"] = "INVALID_GRASP_RESULT"
            result["error"] = "grasp implementation returned a non-dict result"
            result["exception_type"] = "TypeError"
            return result
        except Exception as error:
            stage = str(getattr(self, "_grasp_object_stage", "execution"))
            result["failure_phase"] = stage
            result["failure_code"] = self._grasp_failure_code(stage, error)
            result["error"] = f"{type(error).__name__}: {error}"
            result["exception_type"] = type(error).__name__
            self._report(
                "grasp_failure",
                arm=arm,
                object_name=object_name,
                failure_phase=stage,
                failure_code=result["failure_code"],
                error=result["error"],
            )
            return result
        finally:
            self._active_grasp_result = None
            self._grasp_object_stage = None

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
            self._report(
                "grasp_sampling",
                object_name=object_name,
                status="sam3_below_threshold",
                sam3_score=float(best.get("score", 0.0)),
                sam3_threshold=self.sam3_score_threshold,
            )
            print(f"No sam3 detections for {object_name} and no grasp poses found")
            return None, None
        _, object_obb = self._filtered_object_geometry(camera, best["mask"])
        simple_pregrasp, simple_grasp = self._sample_simple_grasp_pose(object_obb)
        poses_camera, scores = self._plan_grasp(
            camera["images"]["depth"], camera["intrinsics"], best["mask"]
        )
        if len(scores) == 0:
            self._report(
                "grasp_sampling",
                object_name=object_name,
                status="simple_fallback",
                sam3_score=float(best.get("score", 0.0)),
                graspnet_candidate_count=0,
                simple_grasp_world=self._pose_report(*simple_grasp, order="xyzw"),
            )
            print(f"No graspnet detections for {object_name} using simple grasp poses")
            return [simple_pregrasp], [simple_grasp]
        grasp_artifact = self.runtime.save_grasp_debug(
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
        self._report(
            "grasp_sampling",
            object_name=object_name,
            status="graspnet_selected",
            sam3_score=float(best.get("score", 0.0)),
            sam3_mask_pixel_count=int(np.asarray(best["mask"], dtype=bool).sum()),
            graspnet_candidate_count=int(len(scores)),
            graspnet_scores=np.asarray(scores, dtype=np.float64).tolist(),
            selected_index=best_index,
            selected_pose_camera=np.asarray(poses_camera[best_index]).tolist(),
            selected_grasp_world=self._pose_report(*graspnet_grasp, order="xyzw"),
            selected_pregrasp_world=self._pose_report(
                *graspnet_pregrasp, order="xyzw"
            ),
            simple_grasp_world=self._pose_report(*simple_grasp, order="xyzw"),
            artifact=str(grasp_artifact),
        )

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
            self._report(
                "object_pose",
                object_name=object_name,
                status="sam3_below_threshold",
                sam3_score=float(best.get("score", 0.0)),
                sam3_threshold=self.sam3_score_threshold,
            )
            return None, None, None, None, None
        points, obb = self._filtered_object_geometry(camera, best["mask"])
        object_debug_artifacts = None
        if bool(getattr(self.runtime, "debug_enabled", False)):
            # Keep diagnostic artifacts under the project output tree even
            # when a standalone/debug runtime was created without a run-local
            # ``LYT_OUTPUT_DIR``.  Normal evaluations pass their run directory
            # through ``runtime.output_dir`` and are unchanged.
            output_root = Path(self.runtime.output_dir).expanduser()
            project_root = Path(__file__).resolve().parents[3]
            if output_root.resolve() == project_root.resolve():
                output_root = project_root / "outputs"
            output_dir = output_root / "object_pose_debug"
            output_dir.mkdir(parents=True, exist_ok=True)
            index = int(getattr(self.runtime, "_object_pose_debug_index", 0))
            setattr(self.runtime, "_object_pose_debug_index", index + 1)
            safe_name = "".join(
                character if character.isalnum() or character in "._-" else "_"
                for character in str(object_name)
            ).strip("._") or "object"
            stem = f"object_pose_{index:03d}_{safe_name}"
            rgb_path = output_dir / f"{stem}_rgb.png"
            mask_path = output_dir / f"{stem}_mask.png"
            point_cloud_path = output_dir / f"{stem}_points_xy.png"
            Image.fromarray(np.asarray(camera["images"]["rgb"])[..., :3].astype(np.uint8)).save(rgb_path)
            Image.fromarray(
                _mask_overlay(
                    camera["images"]["rgb"],
                    [best["mask"]],
                    accepted_mask=best["mask"],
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
            sam3_score=float(best.get("score", 0.0)),
            sam3_mask_pixel_count=int(np.asarray(best["mask"], dtype=bool).sum()),
            filtered_point_count=int(len(points)),
            pose_world=self._pose_report(position, quaternion_wxyz, order="wxyz"),
            extent_m=extent.tolist(),
            debug_artifacts=object_debug_artifacts,
        )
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
        target_report = self._pose_report(position, quaternion_wxyz, order="wxyz")
        try:
            result = self.runtime.solve_lift2_ik_world(
                position,
                quaternion_wxyz,
                arm=arm,
                offset_translation=offset_translation,
            )
        except Exception as error:
            self._report(
                "solve_ik",
                arm=arm,
                status="exception",
                target_world=target_report,
                offset_translation_m=np.asarray(offset_translation).tolist(),
                error=f"{type(error).__name__}: {error}",
            )
            raise
        self._report(
            "solve_ik",
            arm=arm,
            status="success",
            target_world=target_report,
            offset_translation_m=np.asarray(offset_translation).tolist(),
            solution_rad=np.asarray(result).tolist(),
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
        try:
            final = (
                None
                if get_joints is None
                else np.asarray(get_joints(), dtype=np.float64)
            )
        except Exception:
            final = None
        error = None if final is None else target - final
        self._report(
            "joint_execution",
            status="success" if reached else "tolerance_not_reached",
            start_rad=None if start is None else start.tolist(),
            target_rad=target.tolist(),
            final_rad=None if final is None else final.tolist(),
            error_rad=None if error is None else error.tolist(),
            max_abs_error_rad=None if error is None else float(np.max(np.abs(error))),
            max_steps=max_steps,
            settle_steps=settle_steps,
            joint_names=list(FULL_JOINT_NAMES),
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

    def move_hand(self, target_pose, arm: int = 0) -> bool:
        validate_arm(arm)
        if self.motion_planner is None:
            raise RuntimeError("CuRobo ARM planner is unavailable")
        target_position, target_quaternion_xyzw = target_pose
        self._report(
            "cartesian_motion_request",
            arm=arm,
            target_world=self._pose_report(
                target_position, target_quaternion_xyzw, order="xyzw"
            ),
        )
        result = bool(self.motion_planner.plan_and_execute(target_pose, arm=arm))
        self._report(
            "cartesian_motion_result",
            arm=arm,
            status="success" if result else "failed",
            planner_outcome=(
                None
                if getattr(self.motion_planner, "last_plan_diagnostics", None) is None
                else self.motion_planner.last_plan_diagnostics.get("outcome")
            ),
        )
        return result

    def _postgrasp_lift(self, arm: int = 0) -> bool:
        """Lift a TCP 10 cm along base +Z through the shared arm planner."""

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
        self._report(
            "lift_target",
            arm=arm,
            direction_frame="robot_base",
            delta_m=[0.0, 0.0, self.postgrasp_lift_distance_m],
            start_tcp_base=self._pose_report(
                position_base, quaternion_wxyz_base, order="wxyz"
            ),
            target_tcp_base=self._pose_report(
                target_position_base, quaternion_wxyz_base, order="wxyz"
            ),
            target_tcp_world=self._pose_report(
                target_position_world, target_quaternion_wxyz, order="wxyz"
            ),
        )
        return self.move_hand(
            (
                target_position_world,
                quaternion_wxyz_to_xyzw(target_quaternion_wxyz),
            ),
            arm=arm,
        )

    def lift_arm(self, arm: int = 0) -> bool:
        """Lift the selected TCP 10 cm along base +Z through CuRobo."""

        validate_arm(arm)
        reached = self._postgrasp_lift(arm)
        if reached is False:
            print(f"Warning: Lift2 arm {arm} could not plan the Cartesian lift")
        return bool(reached)

    def open_gripper(self, arm: int = 0) -> None:
        validate_arm(arm)
        reached = self.runtime.command_gripper(arm, 1.0, max_steps=100)
        self._report("gripper", arm=arm, command="open", runtime_result=bool(reached))

    def close_gripper(self, arm: int = 0) -> None:
        validate_arm(arm)
        reached = self.runtime.command_gripper(arm, 0.0, max_steps=100)
        contact_snapshot = self._gripper_snapshot_report(arm)
        self._report(
            "gripper",
            arm=arm,
            command="close",
            runtime_result=bool(reached),
            object_in_hand=(
                isinstance(contact_snapshot, dict)
                and contact_snapshot.get("tracked_object_in_hand") is not None
            ),
            held_object=(
                contact_snapshot.get("tracked_object_in_hand")
                if isinstance(contact_snapshot, dict)
                else None
            ),
            contact_snapshot=contact_snapshot,
        )

    def check_object_in_hand(self, arm: int = 0) -> bool:
        validate_arm(arm)
        return self.runtime.check_object_in_hand(arm)

    def _grasp_object_impl(
        self, pregrasp_pose, grasp_pose, object_name: str, arm: int = 0
    ) -> dict[str, Any]:
        self._grasp_object_stage = "validate_arm"
        validate_arm(arm)
        self._grasp_object_stage = "input_validation"
        self._report(
            "grasp_start", arm=arm, object_name=object_name,
            pregrasp_world=self._optional_pose_report(pregrasp_pose, order="xyzw"),
            grasp_world=self._optional_pose_report(grasp_pose, order="xyzw"),
        )
        if pregrasp_pose is None or grasp_pose is None:
            print("Pregrasp or grasp pose not found, grasp failed")
            result = self._grasp_result_template(object_name, arm)
            result["failure_phase"] = "input_validation"
            result["failure_code"] = "INVALID_GRASP_POSE"
            return result
        (pregrasp_position, pregrasp_quaternion_xyzw), (
            grasp_position,
            grasp_quaternion_xyzw,
        ) = self._require_single_grasp_pair(
            pregrasp_pose, grasp_pose
        )
        self._grasp_object_stage = "open_gripper"
        self.open_gripper(arm)
        self._grasp_object_stage = "pregrasp_ik"
        pregrasp_joints = self.solve_ik(
            pregrasp_position,
            quaternion_xyzw_to_wxyz(pregrasp_quaternion_xyzw),
            arm=arm,
            offset_translation=np.zeros(3),
        )
        self._grasp_object_stage = "pregrasp_execute"
        reached_pregrasp = self.move_to_joint_positions(
            pregrasp_joints, max_steps=200, settle_steps=5
        )
        active_result = getattr(self, "_active_grasp_result", None)
        if isinstance(active_result, dict):
            active_result["pregrasp_reached"] = bool(reached_pregrasp)
        self._report("grasp_phase", phase_name="pregrasp_execute", arm=arm, reached=bool(reached_pregrasp))
        if reached_pregrasp is False:
            print(f"Warning: Lift2 arm {arm} did not reach the pregrasp joint tolerance")
        self._grasp_object_stage = "pregrasp_execute"
        self.runtime.settle_robot()
        self._grasp_object_stage = "grasp_ik"
        grasp_joints = self.solve_ik(
            grasp_position,
            quaternion_xyzw_to_wxyz(grasp_quaternion_xyzw),
            arm=arm,
            offset_translation=np.zeros(3),
        )
        self._grasp_object_stage = "grasp_execute"
        reached_grasp = self.move_to_joint_positions(
            grasp_joints, max_steps=200, settle_steps=5
        )
        if isinstance(active_result, dict):
            active_result["grasp_reached"] = bool(reached_grasp)
        self._report("grasp_phase", phase_name="grasp_execute", arm=arm, reached=bool(reached_grasp))
        if reached_grasp is False:
            print(f"Warning: Lift2 arm {arm} did not reach the grasp joint tolerance")
        self._grasp_object_stage = "grasp_execute"
        self.runtime.settle_robot()
        print("closing gripper")
        self._grasp_object_stage = "close_gripper"
        self.close_gripper(arm)
        close_snapshot = self._gripper_snapshot_report(arm)
        close_state_available = (
            isinstance(close_snapshot, dict)
            and "diagnostic_error" not in close_snapshot
        )
        held_after_close = (
            close_snapshot.get("tracked_object_in_hand")
            if close_state_available
            else None
        )
        self._report(
            "grasp_phase",
            phase_name="close_gripper",
            arm=arm,
            object_in_hand=(
                held_after_close is not None if close_state_available else None
            ),
            held_object=held_after_close,
            contact_snapshot=close_snapshot,
        )
        contact_at_grasp = bool(held_after_close is not None)
        if isinstance(active_result, dict):
            active_result["gripper_closed"] = bool(
                isinstance(close_snapshot, dict)
                and close_snapshot.get("gripper_closed_command", False)
            )
            active_result["contact_at_grasp"] = contact_at_grasp
        print("lifting arm")
        self._grasp_object_stage = "postgrasp_lift"
        lift_arm_reached = self._postgrasp_lift(arm)
        # Re-read the sensor after lifting instead of inferring retention from
        # the contact state captured while closing the gripper.
        self._grasp_object_stage = "postgrasp_lift_contact_check"
        try:
            contact_after_lift = bool(self.runtime.check_object_in_hand(arm))
        except Exception:
            contact_after_lift = False
        lift_snapshot = self._gripper_snapshot_report(arm)
        lift_state_available = (
            isinstance(lift_snapshot, dict)
            and "diagnostic_error" not in lift_snapshot
        )
        held_after_lift = (
            lift_snapshot.get("tracked_object_in_hand")
            if lift_state_available
            else None
        )
        if isinstance(active_result, dict):
            active_result["postgrasp_lift_reached"] = bool(lift_arm_reached)
            active_result["contact_after_lift"] = contact_after_lift
            active_result["object_retained"] = contact_after_lift
        self._report(
            "grasp_phase",
            phase_name="postgrasp_lift",
            arm=arm,
            reached=bool(lift_arm_reached),
            object_in_hand=(
                held_after_lift is not None if lift_state_available else None
            ),
            held_object=held_after_lift,
            contact_snapshot=lift_snapshot,
        )
        if not lift_arm_reached:
            print(f"Warning: Lift2 arm {arm} could not execute the postgrasp lift")
        self._grasp_object_stage = "postgrasp_lift"
        self.runtime.settle_robot()
        if not lift_arm_reached:
            failure_phase = "postgrasp_lift"
            failure_code = "POSTGRASP_LIFT_FAILED"
        elif not contact_after_lift:
            failure_phase = "postgrasp_lift_contact_check"
            failure_code = "OBJECT_NOT_RETAINED_AFTER_LIFT"
        elif not reached_grasp:
            failure_phase = "grasp"
            failure_code = "GRASP_POSE_NOT_REACHED"
        elif not reached_pregrasp:
            failure_phase = "pregrasp"
            failure_code = "PREGRASP_POSE_NOT_REACHED"
        elif not contact_at_grasp:
            failure_phase = "close_gripper"
            failure_code = "GRIPPER_CLOSED_WITHOUT_OBJECT_CONTACT"
        else:
            failure_phase = None
            failure_code = None
        return {
            "success": bool(
                reached_pregrasp
                and reached_grasp
                and contact_at_grasp
                and lift_arm_reached
                and contact_after_lift
            ),
            "object_name": held_after_lift or held_after_close or object_name,
            "arm": arm,
            "pregrasp_reached": bool(reached_pregrasp),
            "grasp_reached": bool(reached_grasp),
            "gripper_closed": bool(
                isinstance(lift_snapshot, dict)
                and lift_snapshot.get("gripper_closed_command", False)
            ),
            "contact_at_grasp": contact_at_grasp,
            "contact_after_lift": contact_after_lift,
            "object_retained": contact_after_lift,
            "postgrasp_lift_reached": bool(lift_arm_reached),
            "failure_phase": failure_phase,
            "failure_code": failure_code,
            "error": None,
            "exception_type": None,
        }

    def get_robot_position(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        position, quaternion_wxyz, yaw = self.runtime.get_base_pose_world()
        return (
            np.array(position),
            np.array(quaternion_wxyz_to_xyzw(quaternion_wxyz)),
            np.array(yaw),
        )

    def navigate_to_pose(self, pose_2d):
        """Capture debug head video around the complete five-candidate tool."""

        call_number = int(getattr(self, "_navigation_debug_call_index", 0)) + 1
        self._navigation_debug_call_index = call_number
        capture_token = None
        video_result = None
        if bool(getattr(self.runtime, "debug_enabled", False)):
            capture_token = self.runtime.start_head_camera_video_capture()
        result = None
        try:
            result = self._navigate_to_pose_candidates(
                pose_2d,
                debug_call_number=call_number,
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
        if video_result is not None and isinstance(result, dict):
            result["debug_head_camera_video"] = video_result
        return result

    def _navigate_to_pose_candidates(self, pose_2d, *, debug_call_number: int = 1):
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

        candidate_offset_m = NAVIGATION_CANDIDATE_OFFSET
        forward = np.array((np.cos(goal[2]), np.sin(goal[2])), dtype=np.float64)
        left = np.array((-forward[1], forward[0]), dtype=np.float64)
        offsets = (
            np.zeros(2, dtype=np.float64),
            candidate_offset_m * left,
            -candidate_offset_m * left,
            -candidate_offset_m * forward,
            candidate_offset_m * forward,
        )
        waypoints = np.asarray(
            [np.array((*(goal[:2] + offset), goal[2])) for offset in offsets],
            dtype=np.float64,
        )
        num_waypoints = len(waypoints)
        candidate_attempts = []
        get_joint_positions = getattr(self.runtime, "get_joint_positions", None)
        try:
            footprint_joint_positions = (
                None
                if get_joint_positions is None
                else np.asarray(get_joint_positions(), dtype=np.float64).reshape(20)
            )
        except (AttributeError, NotImplementedError):
            footprint_joint_positions = None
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
            )
            if not isinstance(candidate_result, dict):
                raise RuntimeError(
                    "Agent-tool A* runtime returned a non-structured candidate "
                    f"result: {candidate_result!r}"
                )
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
                if artifacts:
                    result["navigation_debug_artifacts"] = artifacts
                return result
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
            "next_action_allowed": False,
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
            "failure_code": "ALL_CANDIDATES_UNREACHABLE",
            "failure_reason": "all_candidates_failed",
            "message": "None of the five navigation candidates could be reached.",
            "navigation_debug_call_number": debug_call_number,
        }
        artifacts = self._save_navigation_summary(
            goal,
            waypoints,
            result,
            debug_call_number=debug_call_number,
        )
        if artifacts:
            result["navigation_debug_artifacts"] = artifacts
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
        """Check the current view, then rotate the base between SAM3 scans."""
        # Keep the production Tool deterministic and free of benchmark-only
        # environment-variable overrides.  The tuned values are local to this
        # Tool and do not affect navigation or any other motion primitive.
        delta_yaw = 0.9
        num_steps = int(np.ceil(2.0 * np.pi / delta_yaw))
        for index in range(num_steps):
            if index:
                position, _, yaw = self.get_robot_position()
                start_pose = np.array((position[0], position[1], float(yaw)))
                new_pose = start_pose.copy()
                new_pose[2] += delta_yaw
                rotated = self.runtime.execute_base_pose_trajectory(
                    np.vstack((start_pose, new_pose)),
                    rotation_angular_speed=2.0,
                    tracking_max_steps=20,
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
                print("Object found")
                return True
        return False

    def move_lift(self, target_position: float, max_steps: int = 240) -> bool:
        return self.runtime.move_lift(target_position, max_steps=max_steps)

    def settle_robot(self) -> None:
        self.runtime.settle_robot()

    def save_current_observation(self, name: str) -> None:
        self.runtime.save_current_observation(name)
        safe_name = "".join(
            character if character.isalnum() or character in "._-" else "_"
            for character in str(name)
        ).strip("._") or "observation"
        output_dir = Path(self.runtime.output_dir) / "observations"
        artifacts = [str(output_dir / f"{safe_name}_rgb.png")]
        external_path = output_dir / f"{safe_name}_external_rgb.png"
        if external_path.is_file():
            artifacts.append(str(external_path))
        self._report("observation_artifact", artifacts=artifacts)

    def write_video(self, name: str) -> None:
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
            path = Path(self.runtime.output_dir) / f"video_{suffix}.mp4"
            path.parent.mkdir(parents=True, exist_ok=True)
            with imageio.get_writer(
                path, fps=30, format="FFMPEG", codec="libx264"
            ) as writer:
                for frame in frames[key]:
                    writer.append_data(np.ascontiguousarray(frame))
            artifacts.append(str(path))
        self._report("video_artifact", artifacts=artifacts)


__all__ = ["Lift2ToolCapabilities", "segmented_world_points"]
