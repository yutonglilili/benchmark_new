"""Project-owned Isaac runtime for one ARX Lift2 tool evaluation."""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import imageio.v2 as imageio
from PIL import Image, ImageDraw
from scipy.spatial.transform import Rotation

from robolab.core.motion.frames import (
    base_pose_to_world,
    decompose_pose_matrix,
    pose_matrix,
    world_pose_to_base,
)
from robolab.core.motion.lift2_model import (
    ARM_JOINT_NAMES,
    FULL_JOINT_NAMES,
    GRIPPER_JOINT_NAMES,
    TCP_LINK_NAMES,
    Lift2Kinematics,
    validate_arm,
)
from .grasp_debug import render_grasp_candidates


PROJECT_ROOT = Path(__file__).resolve().parents[3]


@dataclass
class _LaunchConfig:
    env_cfg_type: type
    device: str = "cuda:0"
    instruction_type: str = "default"
    renderer: str = "realtime"
    rendering_mode: str | None = None
    evaluation_mode: str = "full"


_LAUNCH_CONFIG: _LaunchConfig | None = None


def configure_lift2_runtime(
    env_cfg_type: type,
    *,
    device: str = "cuda:0",
    instruction_type: str = "default",
    renderer: str = "realtime",
    rendering_mode: str | None = None,
    evaluation_mode: str = "full",
) -> None:
    """Configure the environment factory used by the lazy Isaac runtime.

    Policy adapters construct this runtime lazily after IsaacSim is launched,
    so the generated environment config is stored before construction.
    """

    if evaluation_mode not in {"fast", "diagnostic", "full"}:
        raise ValueError(f"Unsupported evaluation mode: {evaluation_mode!r}")
    global _LAUNCH_CONFIG
    _LAUNCH_CONFIG = _LaunchConfig(
        env_cfg_type=env_cfg_type,
        device=device,
        instruction_type=instruction_type,
        renderer=renderer,
        rendering_mode=rendering_mode,
        evaluation_mode=evaluation_mode,
    )


def _enable_depth_cameras(env_cfg: Any) -> None:
    """Request RGB and metric depth from configured IsaacLab cameras."""

    scene_cfg = env_cfg.scene
    for name in dir(scene_cfg):
        if name.startswith("_"):
            continue
        camera_cfg = getattr(scene_cfg, name, None)
        data_types = getattr(camera_cfg, "data_types", None)
        if not isinstance(data_types, (list, tuple)):
            continue
        requested = list(data_types)
        if "rgb" not in requested:
            requested.append("rgb")
        if "distance_to_image_plane" not in requested:
            requested.append("distance_to_image_plane")
        camera_cfg.data_types = requested


def _to_numpy(value: Any) -> np.ndarray:
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "cpu"):
        value = value.cpu()
    return np.asarray(value)


class IsaacLift2Runtime:
    """Own one RoboLab Lift2 environment and its sensor/action translation.

    The wrapped environment remains the source of scene state, observations,
    physics, reward, and termination. This class repacks sensor data and
    translates project tool commands to RoboLab action terms.
    """

    privileged = False

    def __init__(
        self,
        max_steps: int | None = None,
        privileged: bool = False,
        enable_render: bool = True,
        viser_debug: bool = False,
        primary_camera: str = "head_camera",
        wrist_camera: str = "left_wrist_camera",
        camera_warmup_steps: int = 30,
    ) -> None:
        if _LAUNCH_CONFIG is None:
            raise RuntimeError(
                "IsaacLift2Runtime is not configured; call "
                "configure_lift2_runtime() before construction"
            )

        # Isaac-dependent imports must occur only after AppLauncher is active.
        import torch
        import isaaclab.utils.math as math_utils

        from robolab.core.environments.runtime import create_env

        env_cfg = _LAUNCH_CONFIG.env_cfg_type()
        _enable_depth_cameras(env_cfg)
        env, env_cfg = create_env(
            env_cfg,
            device=_LAUNCH_CONFIG.device,
            num_envs=1,
            instruction_type=_LAUNCH_CONFIG.instruction_type,
            policy="agent_tools",
            renderer=_LAUNCH_CONFIG.renderer,
            rendering_mode=_LAUNCH_CONFIG.rendering_mode,
        )
        schema = getattr(env_cfg, "robot_action_schema", None)
        if schema is None or schema.mode != "joint_position":
            mode = None if schema is None else schema.mode
            raise ValueError(f"Lift2 tool runtime requires joint_position, got {mode!r}")
        if not schema.has_base or "base" not in schema.terms:
            raise ValueError("Lift2 tool runtime requires a mobile joint_position schema")
        if env.num_envs != 1:
            raise ValueError(f"Lift2 tool runtime requires num_envs=1, got {env.num_envs}")

        self.env = env
        self.env_cfg = env_cfg
        self.schema = schema
        self._torch = torch
        self._math = math_utils
        self._primary_camera_name = primary_camera
        self._wrist_camera_name = wrist_camera
        self._camera_warmup_steps = int(camera_warmup_steps)
        if self._camera_warmup_steps < 0:
            raise ValueError("camera_warmup_steps must be non-negative")
        self._kinematics = Lift2Kinematics()
        self.privileged = bool(privileged)
        self.enable_render = bool(enable_render)
        self.viser_debug = bool(viser_debug)
        self.evaluation_mode = _LAUNCH_CONFIG.evaluation_mode

        self._term_slices = self._action_term_slices()
        self._action = None
        self._lift_target = self._configured_lift_target()
        # Disabled by default.  The diagnostic script enables this around a
        # real Tool motion to distinguish missing targets from servo error.
        self._joint_control_trace: list[dict[str, object]] | None = None
        self._joint_control_trace_limit = 0
        self._last_obs: dict[str, Any] | None = None
        self._last_reward = 0.0
        self._last_terminated = False
        self._last_truncated = False
        self._sim_step_count = 0
        self._grasp_debug_index = 0
        self._sam3_debug_index = 0
        self._molmo_debug_index = 0
        self._agent_navigation_grid = None
        self._agent_navigation_records = None
        self._agent_navigation_map_error: str | None = None
        self._last_navigation_plan_diagnostics: dict[str, Any] | None = None
        env_limit = int(getattr(env, "max_episode_length", 999999))
        self.max_steps = int(max_steps) if max_steps is not None else env_limit

        self._record_frames = False
        self._record_wrist = False
        self._video_frame_buffers: dict[str, list[np.ndarray]] = {
            "rgb": [],
            "ego": [],
            "left_wrist": [],
            "right_wrist": [],
        }
        # Evaluation recorders use these flat main- and wrist-camera views,
        # while the write_video tool consumes all four named buffers.
        self._frame_buffer = self._video_frame_buffers[
            "rgb" if self.evaluation_mode == "full" else "ego"
        ]
        self._wrist_frame_buffer = self._video_frame_buffers["left_wrist"]
        self._head_video_capture_index = 0
        self._head_video_captures: dict[int, list[np.ndarray]] = {}
        self._gripper_closed_command = {0: False, 1: False}
        self._object_in_hand = {0: None, 1: None}
        self.output_dir = Path(os.environ.get("LYT_OUTPUT_DIR", PROJECT_ROOT / "outputs"))
        self._termination_callback = None

    def set_termination_callback(self, callback) -> None:
        self._termination_callback = callback

    def _action_term_slices(self) -> dict[str, slice]:
        slices: dict[str, slice] = {}
        start = 0
        for name in self.env.action_manager.active_terms:
            dim = int(self.env.action_manager.get_term(name).action_dim)
            slices[name] = slice(start, start + dim)
            start += dim
        if start != self.env.action_manager.total_action_dim:
            raise RuntimeError(f"Action term dimensions total {start}, expected {self.env.action_manager.total_action_dim}")
        return slices

    def _term_slice(self, name: str, expected_dim: int | None = None) -> slice:
        if name not in self._term_slices:
            raise KeyError(f"Missing action term {name!r}; active terms: {tuple(self._term_slices)}")
        result = self._term_slices[name]
        actual = result.stop - result.start
        if expected_dim is not None and actual != expected_dim:
            raise ValueError(f"Action term {name!r} must be {expected_dim}D, got {actual}D")
        return result

    def _configured_lift_target(self) -> float:
        """Resolve joint4's command target without consulting measured state."""

        robot_profile = getattr(self.env_cfg, "robot_profile", None)
        profile_positions = getattr(robot_profile, "initial_joint_positions", None)
        robot_cfg = getattr(getattr(self.env_cfg, "scene", None), "robot", None)
        init_state = getattr(robot_cfg, "init_state", None)
        articulation_positions = getattr(init_state, "joint_pos", None)

        for source_name, positions in (
            ("env_cfg.robot_profile.initial_joint_positions", profile_positions),
            ("env_cfg.scene.robot.init_state.joint_pos", articulation_positions),
        ):
            if not isinstance(positions, Mapping) or "joint4" not in positions:
                continue
            value = positions["joint4"]
            if isinstance(value, (bool, np.bool_)):
                raise ValueError(f"{source_name}['joint4'] must be a finite number")
            try:
                target = float(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"{source_name}['joint4'] must be a finite number, got {value!r}"
                ) from exc
            if not np.isfinite(target):
                raise ValueError(
                    f"{source_name}['joint4'] must be finite, got {value!r}"
                )
            return target

        raise ValueError(
            "Lift2 tool runtime requires an explicit joint4 target in either "
            "env_cfg.robot_profile.initial_joint_positions or "
            "env_cfg.scene.robot.init_state.joint_pos"
        )

    def _make_hold_action(self):
        torch = self._torch
        action = torch.zeros(1, self.env.action_manager.total_action_dim, device=self.env.device)
        robot = self.env.scene["robot"]

        # Preserve ordinary joint-position terms (notably the Lift2 lift axis).
        for name in self.env.action_manager.active_terms:
            term = self.env.action_manager.get_term(name)
            term_slice = self._term_slices[name]
            joint_ids = getattr(term, "_joint_ids", None)
            if joint_ids is not None and term_slice.stop - term_slice.start == len(joint_ids):
                action[:, term_slice] = robot.data.joint_pos[:, joint_ids]

        # Public tools use an opening fraction (0=closed, 1=open), while the
        # RoboLab binary action uses 0=open and 1=closed.
        for arm in self.schema.arms:
            gripper_name = self.schema.gripper_term(arm)
            term = self.env.action_manager.get_term(gripper_name)
            joint_ids = getattr(term, "_joint_ids", None)
            if joint_ids is not None:
                opening = robot.data.joint_pos[:, joint_ids].mean(dim=1, keepdim=True)
                max_open = max(float(opening.abs().max().item()), 0.044)
                opening_fraction = (opening / max_open).clamp(0.0, 1.0)
                action[:, self._term_slice(gripper_name, 1)] = 1.0 - opening_fraction
        if self._lift_target is not None:
            action[:, self._term_slice(self.schema.terms["lift"], 1)] = float(
                self._lift_target
            )
        return action

    def _hold_fixed_lift(self) -> None:
        if self._action is not None and self._lift_target is not None:
            self._action[:, self._term_slice(self.schema.terms["lift"], 1)] = float(
                self._lift_target
            )

    def _hold_fixed_base(self) -> None:
        """Stop base command during every non-navigation control step."""

        if self._action is not None and getattr(self.schema, "has_base", False):
            self._action[:, self._term_slice(self.schema.terms["base"], 3)] = 0.0

    def _camera(self, preferred_name: str):
        sensors = self.env.scene.sensors
        if preferred_name in sensors:
            return sensors[preferred_name]
        raise RuntimeError(
            f"RoboLab scene has no camera named {preferred_name!r}; "
            f"available sensors: {tuple(sensors)}"
        )

    def _robot_joint_configuration(self) -> dict[str, float]:
        robot = self.env.scene["robot"]
        positions = _to_numpy(robot.data.joint_pos[0]).astype(np.float64, copy=False)
        if len(robot.joint_names) != len(positions):
            raise RuntimeError(
                f"Lift2 exposes {len(robot.joint_names)} joint names but "
                f"{len(positions)} joint positions"
            )
        return {
            name: float(position)
            for name, position in zip(robot.joint_names, positions, strict=True)
        }

    def _world_pose_to_base(
        self,
        position_world: np.ndarray,
        quaternion_wxyz_world: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Express a world-frame pose in the current Lift2 ``base_link`` frame."""

        base_position, base_quaternion, _ = self.get_base_pose_world()
        return world_pose_to_base(
            position_world,
            quaternion_wxyz_world,
            base_position,
            base_quaternion,
        )

    def _base_pose_to_world(
        self,
        position_base: np.ndarray,
        quaternion_wxyz_base: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        base_position, base_quaternion, _ = self.get_base_pose_world()
        return base_pose_to_world(
            position_base,
            quaternion_wxyz_base,
            base_position,
            base_quaternion,
        )

    def get_base_pose_world(self) -> tuple[np.ndarray, np.ndarray, float]:
        """Return current ``base_link`` world XYZ, WXYZ and yaw."""

        robot = self.env.scene["robot"]
        position = _to_numpy(robot.data.root_pos_w[0, :3]).astype(np.float64)
        quaternion = _to_numpy(robot.data.root_quat_w[0]).astype(np.float64)
        yaw = float(
            Rotation.from_quat(quaternion[[1, 2, 3, 0]]).as_euler("xyz")[2]
        )
        return position, quaternion, yaw

    def _camera_pose_base(self, sensor: Any) -> tuple[np.ndarray, np.ndarray]:
        """Return the camera ROS optical pose relative to ``base_link``.

        Robot-mounted cameras are derived from the live articulation joint state
        and their fixed mount.  This avoids IsaacLab's USD camera pose cache when
        Fabric owns the current articulation transforms.
        """

        prim_path = str(sensor.cfg.prim_path)
        parent_link = prim_path.rstrip("/").split("/")[-2]
        if self._kinematics.has_link(parent_link):
            parent_to_base = self._kinematics.link_transform(
                parent_link,
                self._robot_joint_configuration(),
            )
            offset = sensor.cfg.offset
            offset_quaternion = self._torch.tensor(
                offset.rot,
                dtype=self._torch.float64,
                device=self.env.device,
            ).reshape(1, 4)
            camera_quaternion_ros = self._math.convert_camera_frame_orientation_convention(
                offset_quaternion,
                origin=offset.convention,
                target="ros",
            )[0]
            camera_to_parent = np.eye(4, dtype=np.float64)
            camera_to_parent[:3, :3] = Rotation.from_quat(
                _to_numpy(camera_quaternion_ros)[[1, 2, 3, 0]]
            ).as_matrix()
            camera_to_parent[:3, 3] = np.asarray(offset.pos, dtype=np.float64)
            camera_to_base = parent_to_base @ camera_to_parent
            quaternion_xyzw = Rotation.from_matrix(camera_to_base[:3, :3]).as_quat()
            return camera_to_base[:3, 3].copy(), quaternion_xyzw[[3, 0, 1, 2]]

        # A scene-mounted camera is not part of the Lift2 URDF. Convert its
        # valid world pose to base so every camera follows one internal path.
        return self._world_pose_to_base(
            _to_numpy(sensor.data.pos_w[0]),
            _to_numpy(sensor.data.quat_w_ros[0]),
        )

    def _camera_observation(self, camera_name: str) -> dict[str, Any]:
        sensor = self._camera(camera_name)
        output = sensor.data.output
        if "rgb" not in output:
            raise RuntimeError(f"Camera {camera_name!r} has no RGB output")
        depth_key = next(
            (key for key in ("distance_to_image_plane", "distance_to_camera", "depth") if key in output),
            None,
        )
        if depth_key is None:
            raise RuntimeError(
                f"Camera {camera_name!r} has no metric depth output; available: {tuple(output)}"
            )

        rgb = _to_numpy(output["rgb"][0])[..., :3]
        if rgb.dtype != np.uint8:
            scale = 255.0 if np.nanmax(rgb) <= 1.0 else 1.0
            rgb = np.clip(rgb * scale, 0, 255).astype(np.uint8)
        depth = _to_numpy(output[depth_key][0]).astype(np.float32, copy=False)
        if depth.ndim == 2:
            depth = depth[..., None]
        finite_depth = depth[np.isfinite(depth)]
        if finite_depth.size:
            depth[np.isposinf(depth)] = finite_depth.max()
        depth[np.isneginf(depth)] = np.nan

        intrinsics = _to_numpy(sensor.data.intrinsic_matrices[0]).astype(np.float64, copy=False)
        position_base, quaternion_base = self._camera_pose_base(sensor)
        position_world, quaternion_world = self._base_pose_to_world(
            position_base, quaternion_base
        )
        pose_mat_base = pose_matrix(position_base, quaternion_base)
        pose_mat_world = pose_matrix(position_world, quaternion_world)
        return {
            "images": {"rgb": rgb, "depth": depth},
            "intrinsics": intrinsics,
            "pose": np.concatenate((position_world, quaternion_world)),
            "pose_mat": pose_mat_world,
            "pose_mat_world": pose_mat_world,
            "pose_mat_base": pose_mat_base,
        }

    @staticmethod
    def _arm_name(arm: int) -> str:
        return "left" if validate_arm(arm) == 0 else "right"

    def get_joint4_position(self) -> float:
        return float(self._robot_joint_configuration()["joint4"])

    def get_arm_joint_positions(self, arm: int) -> np.ndarray:
        arm = validate_arm(arm)
        configuration = self._robot_joint_configuration()
        return np.asarray(
            [configuration[name] for name in ARM_JOINT_NAMES[arm]],
            dtype=np.float64,
        )

    def get_home_arm_joint_positions(self, arm: int) -> np.ndarray:
        """Return one arm's configured reset/home joint positions."""
        arm = validate_arm(arm)
        robot_cfg = getattr(getattr(self.env_cfg, "scene", None), "robot", None)
        init_state = getattr(robot_cfg, "init_state", None)
        positions = getattr(init_state, "joint_pos", None)
        if not isinstance(positions, Mapping):
            raise RuntimeError("Lift2 robot initial joint positions are unavailable")
        names = ARM_JOINT_NAMES[arm]
        missing = [name for name in names if name not in positions]
        if missing:
            raise RuntimeError(f"Lift2 robot initial joint positions missing: {missing}")
        return np.asarray([float(positions[name]) for name in names], dtype=np.float64)

    def get_dual_arm_joint_positions(self) -> np.ndarray:
        joints = np.concatenate(
            (self.get_arm_joint_positions(0), self.get_arm_joint_positions(1))
        )
        if joints.shape != (12,):
            raise RuntimeError(f"Expected dual-arm joint state shape (12,), got {joints.shape}")
        return joints

    def get_joint_positions(self) -> np.ndarray:
        """Return the complete Lift2 state in the public 20-joint order."""

        configuration = self._robot_joint_configuration()
        missing = [name for name in FULL_JOINT_NAMES if name not in configuration]
        if missing:
            raise RuntimeError(f"Lift2 articulation is missing joints: {missing}")
        return np.asarray(
            [configuration[name] for name in FULL_JOINT_NAMES], dtype=np.float64
        )

    def get_tcp_pose_base(self, arm: int) -> tuple[np.ndarray, np.ndarray]:
        arm = validate_arm(arm)
        transform_base_tcp = self._kinematics.link_transform(
            TCP_LINK_NAMES[arm], self._robot_joint_configuration()
        )
        return decompose_pose_matrix(transform_base_tcp)

    def get_tcp_pose_world(self, arm: int) -> tuple[np.ndarray, np.ndarray]:
        position_base, quaternion_base = self.get_tcp_pose_base(arm)
        return self._base_pose_to_world(position_base, quaternion_base)

    def solve_lift2_ik_world(
        self,
        position_world: np.ndarray,
        quaternion_wxyz_world: np.ndarray,
        *,
        arm: int,
        offset_translation: np.ndarray | None = None,
    ) -> np.ndarray:
        """Solve one arm and return a complete 20-joint Lift2 target."""

        arm = validate_arm(arm)
        position_base, quaternion_base = self._world_pose_to_base(
            position_world, quaternion_wxyz_world
        )
        target_base = pose_matrix(position_base, quaternion_base)
        offset = np.zeros(3, dtype=np.float64)
        if offset_translation is not None:
            offset = np.asarray(offset_translation, dtype=np.float64).reshape(3)
        if not np.all(np.isfinite(offset)):
            raise ValueError("offset_translation must contain finite XYZ values")
        # The public contract expresses this offset in the requested EEF
        # frame. Lift2 IK targets gripper_center directly,
        # so only the caller-supplied translation is needed (no R1 link
        # rotation correction).
        target_base[:3, 3] -= target_base[:3, :3] @ offset
        target = self.get_joint_positions()
        solution = self._kinematics.solve(
            arm,
            target_base,
            self.get_arm_joint_positions(arm),
            self.get_joint4_position(),
        )
        arm_slice = slice(4, 10) if arm == 0 else slice(10, 16)
        target[arm_slice] = solution
        return target

    def save_grasp_debug(
        self,
        grasp_poses_camera: np.ndarray,
        grasp_scores: np.ndarray,
        intrinsics: np.ndarray,
        segmentation: np.ndarray,
    ) -> Path:
        """Save the top five projected grasps plus base-frame 6D context."""

        camera = self._camera_observation(self._primary_camera_name)
        rgb = camera["images"]["rgb"]
        output_dir = self._debug_output_dir("grasp_debug")
        output_dir.mkdir(parents=True, exist_ok=True)

        stem = f"grasp_top5_{self._grasp_debug_index:03d}"
        self._grasp_debug_index += 1
        image_path = output_dir / f"{stem}.png"

        target_name, target_pose = self._infer_segmented_rigid_object_pose(
            camera,
            intrinsics,
            segmentation,
        )

        image = render_grasp_candidates(
            rgb,
            grasp_poses_camera,
            grasp_scores,
            intrinsics,
            segmentation=segmentation,
            camera_to_base=camera["pose_mat_base"],
            target_object_name=target_name,
            target_object_pose_wxyz=target_pose,
            top_k=5,
        )
        image.save(image_path)
        print(f"[RoboLab/Lift2Tools] Saved GraspNet top-5 pose image: {image_path}")
        return image_path

    def _debug_output_dir(self, name: str) -> Path:
        output_root = Path(
            os.environ.get("LYT_OUTPUT_DIR", PROJECT_ROOT / "outputs")
        )
        output_dir = output_root / name
        output_dir.mkdir(parents=True, exist_ok=True)
        return output_dir

    @staticmethod
    def _as_rgb_image(image: Any) -> Image.Image:
        if isinstance(image, Image.Image):
            return image.convert("RGB")
        array = np.asarray(image)[..., :3]
        if array.dtype != np.uint8:
            scale = 255.0 if np.nanmax(array) <= 1.0 else 1.0
            array = np.clip(array * scale, 0, 255).astype(np.uint8)
        return Image.fromarray(array)

    def set_sam3_mask(self, image: Any) -> Path:
        """Persist every successful SAM3 mask overlay without overwriting."""

        image_path = self._debug_output_dir("sam3_debug") / (
            f"sam3_mask_{self._sam3_debug_index:03d}.png"
        )
        self._sam3_debug_index += 1
        self._as_rgb_image(image).save(image_path)
        print(f"[RoboLab/Lift2Tools] Saved SAM3 mask image: {image_path}")
        return image_path

    def save_sam3_debug_images(self, rgb: Any, overlay: Any) -> dict[str, Path]:
        """Persist one raw SAM3 input and its corresponding debug overlay."""

        output_dir = self._debug_output_dir("sam3_debug")
        stem = f"sam3_{self._sam3_debug_index:03d}"
        self._sam3_debug_index += 1
        rgb_path = output_dir / f"{stem}_rgb.png"
        overlay_path = output_dir / f"{stem}_overlay.png"
        self._as_rgb_image(rgb).save(rgb_path)
        self._as_rgb_image(overlay).save(overlay_path)
        print(
            "[RoboLab/Lift2Tools] Saved SAM3 debug images: "
            f"rgb={rgb_path}, overlay={overlay_path}"
        )
        return {"rgb": rgb_path, "overlay": overlay_path}

    def set_molmo_image(self, image: Any) -> Path:
        """Persist every successful Molmo point overlay without overwriting."""

        image_path = self._debug_output_dir("molmo_debug") / (
            f"molmo_point_{self._molmo_debug_index:03d}.png"
        )
        self._molmo_debug_index += 1
        self._as_rgb_image(image).save(image_path)
        print(f"[RoboLab/Lift2Tools] Saved Molmo point image: {image_path}")
        return image_path

    @staticmethod
    def _segmentation_center_base(
        camera: dict[str, Any],
        intrinsics: np.ndarray,
        segmentation: np.ndarray,
    ) -> np.ndarray | None:
        """Estimate the segmented object's ``base_link`` center from aligned depth."""

        mask = np.asarray(segmentation).squeeze().astype(bool)
        depth = np.asarray(camera["images"]["depth"]).squeeze()
        if mask.ndim != 2 or depth.shape != mask.shape:
            return None

        valid = mask & np.isfinite(depth) & (depth > 1.0e-5)
        rows, cols = np.nonzero(valid)
        if not len(rows):
            return None

        z = depth[rows, cols].astype(np.float64)
        camera_matrix = np.asarray(intrinsics, dtype=np.float64).reshape(3, 3)
        x = (cols.astype(np.float64) - camera_matrix[0, 2]) * z / camera_matrix[0, 0]
        y = (rows.astype(np.float64) - camera_matrix[1, 2]) * z / camera_matrix[1, 1]
        points_camera = np.column_stack((x, y, z))

        camera_to_base = np.asarray(camera["pose_mat_base"], dtype=np.float64).reshape(4, 4)
        points_base = (
            points_camera @ camera_to_base[:3, :3].T
            + camera_to_base[:3, 3]
        )
        return np.median(points_base, axis=0)

    def _infer_segmented_rigid_object_pose(
        self,
        camera: dict[str, Any],
        intrinsics: np.ndarray,
        segmentation: np.ndarray,
    ) -> tuple[str | None, np.ndarray | None]:
        """Match the segmented depth centroid to the nearest scene rigid body."""

        center_base = self._segmentation_center_base(
            camera,
            intrinsics,
            segmentation,
        )
        if center_base is None:
            return None, None

        best_name: str | None = None
        best_pose: np.ndarray | None = None
        best_distance = np.inf
        rigid_objects = getattr(self.env.scene, "rigid_objects", {})
        for name, rigid_object in rigid_objects.items():
            try:
                position_world = _to_numpy(rigid_object.data.root_pos_w[0, :3]).astype(np.float64)
                quaternion_world = _to_numpy(rigid_object.data.root_quat_w[0]).astype(np.float64)
            except (AttributeError, IndexError, TypeError):
                continue
            position_base, quaternion_base = self._world_pose_to_base(
                position_world,
                quaternion_world,
            )
            distance = float(np.linalg.norm(position_base - center_base))
            if distance < best_distance:
                best_name = str(name)
                best_pose = np.concatenate((position_base, quaternion_base))
                best_distance = distance
        return best_name, best_pose

    def get_camera_observation(self, camera_name: str | None = None) -> dict[str, Any]:
        """Return one camera with explicit world and base-frame extrinsics."""

        return self._camera_observation(camera_name or self._primary_camera_name)

    def get_observation(self) -> dict[str, Any]:
        return {
            "head_camera": self._camera_observation(self._primary_camera_name),
            "left_wrist_camera": self._camera_observation("left_wrist_camera"),
            "right_wrist_camera": self._camera_observation("right_wrist_camera"),
        }

    def _warm_up_cameras(self) -> None:
        """Advance reset-state render frames before exposing camera observations."""

        if self._camera_warmup_steps == 0:
            return
        print(
            f"[RoboLab/Lift2Tools] Warming up cameras for "
            f"{self._camera_warmup_steps} simulation steps …"
        )
        for _ in range(self._camera_warmup_steps):
            self._hold_fixed_lift()
            result = self.env.step(self._action.clone())
            self._last_obs = result[0]

        # Warm-up is renderer initialization, not part of the evaluated
        # episode. Clear both RoboLab's evaluation bookkeeping and IsaacLab's
        # low-level episode counter after the camera products are populated.
        if hasattr(self.env, "episode_length_buf"):
            self.env.episode_length_buf.zero_()
        if hasattr(self.env, "reset_eval_state"):
            self.env.reset_eval_state()

        rgb = self._camera_observation(self._primary_camera_name)["images"]["rgb"]
        luminance = (
            0.2126 * rgb[..., 0].astype(np.float64)
            + 0.7152 * rgb[..., 1].astype(np.float64)
            + 0.0722 * rgb[..., 2].astype(np.float64)
        ) / 255.0
        black_fraction = float(np.mean(luminance < 0.05))
        print(
            f"[RoboLab/Lift2Tools] Camera warm-up complete "
            f"(mean luminance={luminance.mean():.3f}, "
            f"near-black pixels={black_fraction:.1%})"
        )
        if black_fraction > 0.5:
            print(
                "[RoboLab/Lift2Tools] WARNING: primary camera remains mostly black "
                "after warm-up; increase camera_warmup_steps or inspect lighting."
            )

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        if hasattr(self.env, "reset_eval_state"):
            self.env.reset_eval_state()
        self._gripper_closed_command = {0: False, 1: False}
        self._object_in_hand = {0: None, 1: None}
        self._last_obs, info = self.env.reset(seed=seed)
        self._last_reward = 0.0
        self._last_terminated = False
        self._last_truncated = False
        self._sim_step_count = 0
        self._agent_navigation_grid = None
        self._agent_navigation_records = None
        self._agent_navigation_map_error = None
        self._last_navigation_plan_diagnostics = None
        self._head_video_captures.clear()
        self._action = self._make_hold_action()
        self._warm_up_cameras()
        # The configured reset target is only an initial command.  Once the
        # physics warm-up has settled, lock the lift at its measured position;
        # ordinary arm motion must never add a hidden lift offset.
        self._lift_target = self.get_joint4_position()
        self._action = self._make_hold_action()
        self._last_reward = 0.0
        self._last_terminated = False
        self._last_truncated = False
        self._sim_step_count = 0
        return self.get_observation(), info

    def _update_step_result(self, result) -> None:
        obs, reward, terminated, truncated, _info = result
        self._last_obs = obs
        self._last_reward = float(self._torch.as_tensor(reward).flatten()[0].item())
        self._last_terminated = bool(self._torch.as_tensor(terminated).flatten()[0].item())
        self._last_truncated = bool(self._torch.as_tensor(truncated).flatten()[0].item())
        self._sim_step_count += 1
        if (
            self._termination_callback is not None
            and (self._last_terminated or self._last_truncated)
        ):
            self._termination_callback()
        if self._record_frames:
            self._record_frame()
        if self._head_video_captures:
            self._record_head_video_frame()

    def get_joint_control_snapshot(self) -> dict[str, object]:
        """Return joint-control state for diagnostics without changing simulation state.

        ``joint_pos_target`` is the target written by Isaac Lab to the
        articulation.  Implicit PhysX drives do not expose a reliable applied
        torque tensor through this API, so the reported effort is an explicitly
        labelled PD estimate, clipped to the configured simulation limit.
        """

        robot = self.env.scene["robot"]
        position = _to_numpy(robot.data.joint_pos[0]).astype(np.float64, copy=True)
        velocity = _to_numpy(robot.data.joint_vel[0]).astype(np.float64, copy=True)
        target = _to_numpy(robot.data.joint_pos_target[0]).astype(np.float64, copy=True)
        stiffness = _to_numpy(robot.data.joint_stiffness[0]).astype(np.float64, copy=True)
        damping = _to_numpy(robot.data.joint_damping[0]).astype(np.float64, copy=True)
        effort_limit = _to_numpy(robot.data.joint_effort_limits[0]).astype(
            np.float64, copy=True
        )
        estimated_pd_effort = stiffness * (target - position) - damping * velocity
        estimated_pd_effort = np.clip(
            estimated_pd_effort, -effort_limit, effort_limit
        )
        return {
            "sim_step": int(self._sim_step_count),
            "joint_names": list(robot.joint_names),
            "position": position.tolist(),
            "velocity": velocity.tolist(),
            "position_target": target.tolist(),
            "position_error": (target - position).tolist(),
            "stiffness": stiffness.tolist(),
            "damping": damping.tolist(),
            "effort_limit": effort_limit.tolist(),
            "estimated_pd_effort": estimated_pd_effort.tolist(),
        }

    def start_joint_control_trace(self, *, max_samples: int = 10000) -> None:
        """Enable bounded per-step control snapshots for a diagnostic run."""

        if max_samples <= 0:
            raise ValueError("max_samples must be positive")
        self._joint_control_trace = []
        self._joint_control_trace_limit = int(max_samples)
        self._joint_control_trace.append(self.get_joint_control_snapshot())

    def stop_joint_control_trace(self) -> list[dict[str, object]]:
        """Disable tracing and return the collected snapshots."""

        trace = self._joint_control_trace or []
        self._joint_control_trace = None
        self._joint_control_trace_limit = 0
        return trace

    def _capture_joint_control_trace(self) -> None:
        if (
            getattr(self, "_joint_control_trace", None) is not None
            and len(self._joint_control_trace)
            < getattr(self, "_joint_control_trace_limit", 0)
        ):
            self._joint_control_trace.append(self.get_joint_control_snapshot())

    def _step_once(self) -> None:
        # A terminated/truncated evaluation environment is frozen by design.
        # Do not advance physics after that point: feeding a zero position
        # action to a frozen environment would command joint4 toward zero and
        # make the platform fall during video settling.
        if getattr(self, "_last_terminated", False) or getattr(
            self, "_last_truncated", False
        ):
            return
        if self._action is None:
            self._action = self._make_hold_action()
        if not getattr(self, "_base_motion_enabled", False):
            self._hold_fixed_base()
        self._hold_fixed_lift()
        self._update_step_result(self.env.step(self._action.clone()))
        self._capture_joint_control_trace()

    def _step_base_once(self) -> None:
        """Advance one navigation step while temporarily releasing the base lock."""

        previous = getattr(self, "_base_motion_enabled", False)
        self._base_motion_enabled = True
        try:
            self._step_once()
        finally:
            self._base_motion_enabled = previous

    def step(self, action):
        tensor = self._torch.as_tensor(action, dtype=self._torch.float32, device=self.env.device)
        if tensor.ndim == 1:
            tensor = tensor.unsqueeze(0)
        expected_shape = (1, self.env.action_manager.total_action_dim)
        if tuple(tensor.shape) != expected_shape:
            raise ValueError(
                f"Lift2 action must have shape {expected_shape}, got {tuple(tensor.shape)}"
            )
        self._action = tensor
        self._hold_fixed_lift()
        result = self.env.step(self._action)
        self._update_step_result(result)
        return self.get_observation(), self.compute_reward(), self._last_terminated, self._last_truncated, result[4]

    def _gripper_joint_positions(self, arm: int) -> np.ndarray:
        configuration = self._robot_joint_configuration()
        return np.asarray(
            [configuration[name] for name in GRIPPER_JOINT_NAMES[validate_arm(arm)]],
            dtype=np.float64,
        )

    def _detect_grasped_object(self, arm: int, force_threshold: float = 0.1):
        """Return an object name only when both Lift2 fingers contact it."""

        arm = validate_arm(arm)
        sensor_name = f"{self._arm_name(arm)}_gripper__all_objs"
        sensor = self.env.scene.sensors.get(sensor_name)
        if sensor is None:
            raise RuntimeError(
                f"Lift2 grasp-state sensor {sensor_name!r} is missing; "
                f"available sensors: {tuple(self.env.scene.sensors)}"
            )
        force_matrix = _to_numpy(sensor.data.force_matrix_w[0])
        if force_matrix.ndim != 3 or force_matrix.shape[-1] != 3:
            raise RuntimeError(
                f"{sensor_name} force_matrix_w must have shape (B, M, 3), "
                f"got {force_matrix.shape}"
            )
        if force_matrix.shape[0] < 2:
            # A single monitored body cannot establish opposing-finger
            # held-object ownership.
            return None
        contacting = np.linalg.norm(force_matrix, axis=-1) > force_threshold
        object_indices = np.flatnonzero(contacting.sum(axis=0) >= 2)
        if not len(object_indices):
            return None
        candidates = [
            name
            for name in (getattr(self.env_cfg, "contact_object_list", None) or [])
            if name != "table"
        ]
        index = int(object_indices[0])
        return candidates[index] if index < len(candidates) else index

    def get_gripper_diagnostic_snapshot(
        self, arm: int, force_threshold: float = 0.1
    ) -> dict[str, Any]:
        """Read raw finger/contact state without changing grasp ownership."""

        arm = validate_arm(arm)
        sensor_name = f"{self._arm_name(arm)}_gripper__all_objs"
        sensor = self.env.scene.sensors.get(sensor_name)
        if sensor is None:
            raise RuntimeError(f"Lift2 grasp-state sensor {sensor_name!r} is missing")
        force_matrix = _to_numpy(sensor.data.force_matrix_w[0])
        force_norms = np.linalg.norm(force_matrix, axis=-1)
        candidates = [
            name
            for name in (getattr(self.env_cfg, "contact_object_list", None) or [])
            if name != "table"
        ]
        bilateral_indices = (
            np.flatnonzero((force_norms > force_threshold).sum(axis=0) >= 2)
            if force_norms.ndim == 2 and force_norms.shape[0] >= 2
            else np.asarray([], dtype=np.int64)
        )
        return {
            "arm": arm,
            "sim_step": int(self._sim_step_count),
            "sensor_name": sensor_name,
            "force_threshold": float(force_threshold),
            "finger_joint_positions_rad": self._gripper_joint_positions(arm).tolist(),
            "force_norms_by_finger_and_object": force_norms.tolist(),
            "contact_object_names": candidates,
            "bilateral_contact_indices": bilateral_indices.astype(int).tolist(),
            "bilateral_contact_objects": [
                candidates[index] if index < len(candidates) else index
                for index in bilateral_indices
            ],
            "gripper_closed_command": bool(self._gripper_closed_command[arm]),
            "tracked_object_in_hand": self._object_in_hand[arm],
        }

    def command_gripper(
        self, arm: int, fraction: float, *, max_steps: int = 100
    ) -> bool:
        """Command one gripper and wait for open, closed, or grasp contact."""

        arm = validate_arm(arm)
        arm_name = self._arm_name(arm)
        if self._action is None:
            self._action = self._make_hold_action()
        opening_fraction = float(np.clip(fraction, 0.0, 1.0))
        opening = opening_fraction >= 0.5
        self._gripper_closed_command[arm] = not opening
        if opening:
            self._object_in_hand[arm] = None
        native_binary_command = 1.0 - opening_fraction
        self._action[:, self._term_slice(self.schema.gripper_term(arm_name), 1)] = (
            native_binary_command
        )
        for _ in range(max_steps):
            self._step_once()
            positions = self._gripper_joint_positions(arm)
            if opening and np.all(positions >= 0.038):
                return True
            if not opening:
                grasped = self._detect_grasped_object(arm)
                if grasped is not None:
                    self._object_in_hand[arm] = grasped
                    # Keep the close target active for about one second after
                    # first bilateral contact so the grasp can settle.
                    for _ in range(15):
                        self._step_once()
                        if self._last_terminated or self._last_truncated:
                            break
                    return True
                if np.all(positions <= 0.002):
                    return True
            if self._last_terminated or self._last_truncated:
                break
        positions = self._gripper_joint_positions(arm)
        return bool(
            np.all(positions >= 0.038)
            if opening
            else self._object_in_hand[arm] is not None
            or np.all(positions <= 0.002)
        )

    def check_object_in_hand(self, arm: int) -> bool:
        """Return contract-aligned held-object ownership state."""

        arm = validate_arm(arm)
        if not self._gripper_closed_command[arm]:
            self._object_in_hand[arm] = None
            return False
        # Always read the current contact state; do not reuse a prior frame.
        detected_object = self._detect_grasped_object(arm)
        self._object_in_hand[arm] = detected_object
        return detected_object is not None

    def get_held_object_geometry(self, arm: int) -> dict[str, Any] | None:
        """Return the held rigid object's world OBB inputs for CuRobo attachment."""

        arm = validate_arm(arm)
        if not self.check_object_in_hand(arm):
            return None
        object_name = self._object_in_hand[arm]
        rigid_objects = getattr(self.env.scene, "rigid_objects", {})
        if object_name not in rigid_objects:
            return None
        rigid_object = rigid_objects[object_name]
        position = _to_numpy(rigid_object.data.root_pos_w[0, :3]).astype(np.float64)
        quaternion = _to_numpy(rigid_object.data.root_quat_w[0]).astype(np.float64)

        # Bounds are queried only after Isaac is running and remain a private
        # runtime detail. ComputeLocalBound preserves the object's root pose,
        # which is separately supplied to CuRobo as WXYZ.
        import omni.usd
        from pxr import Usd, UsdGeom

        stage = omni.usd.get_context().get_stage()
        prim_path = str(rigid_object.cfg.prim_path)
        prim_path = prim_path.replace("{ENV_REGEX_NS}", "/World/envs/env_0")
        prim_path = prim_path.replace("/World/envs/env_.*", "/World/envs/env_0")
        prim = stage.GetPrimAtPath(prim_path)
        if not prim.IsValid():
            raise RuntimeError(f"Held object prim not found for attachment: {prim_path}")
        cache = UsdGeom.BBoxCache(
            Usd.TimeCode.Default(),
            [UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
            useExtentsHint=True,
        )
        dimensions = np.asarray(cache.ComputeLocalBound(prim).GetRange().GetSize())
        if dimensions.shape != (3,) or not np.all(np.isfinite(dimensions)):
            raise RuntimeError(
                f"Held object {object_name!r} has invalid local bounds: {dimensions}"
            )
        return {
            "name": str(object_name),
            "prim_path": prim_path,
            "position_world": position,
            "quaternion_wxyz_world": quaternion,
            "dimensions": dimensions,
        }

    def _settle_robot(self, steps: int = 5) -> None:
        for _ in range(max(0, int(steps))):
            self._step_once()

    def move_to_joint_positions(
        self,
        joints: np.ndarray,
        *,
        max_steps: int = 20,
        settle_steps: int = 10,
        tolerance: float = 0.005,
    ) -> bool:
        """Execute one complete 20-joint target in the public joint order.

        The first three values are measured wheel joints and joint4 is the
        shared lift. Callers must not move either through this arm helper;
        use navigate_to_pose for the base and move_lift for the platform.
        """

        joints = np.asarray(joints, dtype=np.float64).reshape(len(FULL_JOINT_NAMES))
        if max_steps <= 0:
            raise ValueError("max_steps must be positive")
        if settle_steps <= 0:
            raise ValueError("settle_steps must be positive")
        if self._action is None:
            self._action = self._make_hold_action()
        current = self.get_joint_positions()
        if not np.allclose(joints[:3], current[:3], atol=tolerance, rtol=0.0):
            raise ValueError(
                "Do not move Lift2 base joints with move_to_joint_positions; "
                "use navigate_to_pose"
            )
        if not np.isclose(joints[3], current[3], atol=tolerance, rtol=0.0):
            raise ValueError(
                "Do not move Lift2 joint4 with move_to_joint_positions; "
                "use move_lift"
            )
        expected = joints.copy()
        expected[3] = current[3]
        self._lift_target = float(current[3])
        self._action[:, self._term_slice(self.schema.terms["lift"], 1)] = current[3]
        for arm, joint_slice in ((0, slice(4, 10)), (1, slice(10, 16))):
            arm_name = self._arm_name(arm)
            self._action[:, self._term_slice(self.schema.arm_term(arm_name), 6)] = (
                self._torch.tensor(
                    joints[joint_slice],
                    dtype=self._torch.float32,
                    device=self.env.device,
                )
            )
        for arm, joint_slice in ((0, slice(16, 18)), (1, slice(18, 20))):
            target_opening = float(np.mean(joints[joint_slice]))
            opening = target_opening >= 0.02
            native_command = 0.0 if opening else 1.0
            self._gripper_closed_command[arm] = not opening
            if opening:
                self._object_in_hand[arm] = None
            self._action[:, self._term_slice(
                self.schema.gripper_term(self._arm_name(arm)), 1
            )] = native_command
        self._hold_fixed_lift()
        for index in range(max_steps):
            self._step_once()
            if index % settle_steps == 0:
                self._settle_robot()
            for arm in (0, 1):
                if (
                    self._gripper_closed_command[arm]
                    and self._object_in_hand[arm] is None
                ):
                    self._object_in_hand[arm] = self._detect_grasped_object(arm)
            measured = self.get_joint_positions()
            # Base wheel positions evolve with physics and are not a target of
            # this API. Compare all directly controllable Lift2 joints.
            if np.max(np.abs(measured[3:] - expected[3:])) <= tolerance:
                return True
            if self._last_terminated or self._last_truncated:
                break
        return bool(
            np.max(np.abs(self.get_joint_positions()[3:] - expected[3:])) <= tolerance
        )

    def execute_active_joint_trajectory(
        self,
        positions: np.ndarray,
        joint_names: tuple[str, ...],
        *,
        tolerance: float = 0.01,
        waypoint_hold_steps: int = 4,
        final_settle_steps: int = 10,
        max_execution_s: float = 60.0,
        max_waypoints: int = 200,
    ) -> bool:
        """Execute a private CuRobo trajectory without changing public APIs.

        CuRobo waypoints are position targets, not instantaneous state writes.
        Holding each target for several environment steps gives the joint
        position controller time to track it before advancing to the next
        waypoint. A short final hold makes the returned state measurement
        meaningful instead of sampling immediately after the last command.
        """

        trajectory = np.asarray(positions, dtype=np.float64)
        expected_names = (
            *ARM_JOINT_NAMES[0],
            *ARM_JOINT_NAMES[1],
        )
        if tuple(joint_names) != expected_names:
            raise ValueError(
                f"CuRobo trajectory joints must be {expected_names}, got {joint_names}"
            )
        if trajectory.ndim != 2 or trajectory.shape[1] != len(expected_names):
            raise ValueError(
                f"CuRobo trajectory must have shape (N, 12), got {trajectory.shape}"
            )
        if len(trajectory) == 0 or not np.all(np.isfinite(trajectory)):
            raise ValueError("CuRobo trajectory must contain finite waypoints")
        if waypoint_hold_steps < 1:
            raise ValueError("waypoint_hold_steps must be positive")
        if final_settle_steps < 0:
            raise ValueError("final_settle_steps must be non-negative")
        if max_execution_s <= 0:
            raise ValueError("max_execution_s must be positive")
        if max_waypoints < 2:
            raise ValueError("max_waypoints must be at least 2")
        if len(trajectory) > max_waypoints:
            indices = np.linspace(0, len(trajectory) - 1, max_waypoints, dtype=np.int64)
            trajectory = trajectory[indices]
        started = time.perf_counter()
        if self._action is None:
            self._action = self._make_hold_action()
        # Keep the existing shared-lift target during arm-only motion. It is
        # established after reset and may only be changed by move_lift; sampling
        # a new measured value for every arm plan would let small tracking
        # errors ratchet joint4 away from its locked position.
        for waypoint_index, waypoint in enumerate(trajectory):
            if time.perf_counter() - started > max_execution_s:
                return False
            self._action[:, self._term_slice(self.schema.terms["lift"], 1)] = self._lift_target
            self._action[:, self._term_slice(self.schema.arm_term("left"), 6)] = (
                self._torch.as_tensor(
                    waypoint[0:6], dtype=self._torch.float32, device=self.env.device
                )
            )
            self._action[:, self._term_slice(self.schema.arm_term("right"), 6)] = (
                self._torch.as_tensor(
                    waypoint[6:12], dtype=self._torch.float32, device=self.env.device
                )
            )
            for _ in range(waypoint_hold_steps):
                self._step_once()
                if self._last_terminated or self._last_truncated:
                    return False
            # Give a lagging controller a bounded opportunity to catch up
            # before advancing, while the global wall-clock guard prevents
            # an unreachable target from blocking the episode indefinitely.
            for _ in range(8):
                measured = self.get_joint_positions()
                tracking_error = np.max(
                    np.abs(np.concatenate((measured[4:10], measured[10:16])) - waypoint)
                )
                if tracking_error <= 0.05:
                    break
                if time.perf_counter() - started > max_execution_s:
                    return False
                self._step_once()
                if self._last_terminated or self._last_truncated:
                    return False
            if waypoint_index % 20 == 0 or waypoint_index == len(trajectory) - 1:
                measured = self.get_joint_positions()
                error = np.max(np.abs(np.concatenate((measured[4:10], measured[10:16])) - waypoint))
                print(
                    f"[Lift2Trajectory] waypoint={waypoint_index + 1}/{len(trajectory)} "
                    f"elapsed={time.perf_counter() - started:.1f}s max_joint_error={error:.4f}",
                    flush=True,
                )
            if time.perf_counter() - started > max_execution_s:
                return False
        for _ in range(final_settle_steps):
            if time.perf_counter() - started > max_execution_s:
                return False
            self._step_once()
            if self._last_terminated or self._last_truncated:
                return False
        measured = self.get_joint_positions()
        reached = np.concatenate((measured[4:10], measured[10:16]))
        return bool(np.max(np.abs(reached - trajectory[-1])) <= tolerance)

    def move_lift(
        self,
        target_position: float,
        *,
        max_steps: int = 240,
        tolerance: float = 0.01,
    ) -> bool:
        """Move joint4, which raises or lowers the complete dual-arm platform."""

        target = float(target_position)
        if not np.isfinite(target):
            raise ValueError("Lift target must be finite")
        if max_steps <= 0:
            raise ValueError("max_steps must be positive")

        robot = self.env.scene["robot"]
        try:
            joint_index = robot.joint_names.index("joint4")
        except ValueError as exc:
            raise RuntimeError("Lift2 articulation has no joint4 platform joint") from exc
        limits = _to_numpy(robot.data.soft_joint_pos_limits[0, joint_index]).astype(
            np.float64
        )
        lower, upper = float(limits[0]), float(limits[1])
        if target < lower or target > upper:
            raise ValueError(
                f"Lift target {target:.4f} is outside joint4 limits "
                f"[{lower:.4f}, {upper:.4f}]"
            )

        if self._action is None:
            self._action = self._make_hold_action()
        self._lift_target = target
        self._action[:, self._term_slice(self.schema.terms["lift"], 1)] = target
        for _ in range(max_steps):
            self._step_once()
            if abs(float(self.get_joint_positions()[3]) - target) <= tolerance:
                return True
            if self._last_terminated or self._last_truncated:
                break
        return abs(float(self.get_joint_positions()[3]) - target) <= tolerance

    def _agent_navigation_map(self):
        """Build the agent-tool map once per reset and cache the result."""

        if self._agent_navigation_grid is not None:
            return self._agent_navigation_grid, self._agent_navigation_records, True
        if self._agent_navigation_map_error is not None:
            raise RuntimeError(self._agent_navigation_map_error)

        from robolab.core.navigation.agent_tool.runtime_map import (
            RuntimeNavigationMapConfig,
            build_runtime_navigation_map,
        )

        try:
            grid, records = build_runtime_navigation_map(
                self.env,
                env_id=0,
                config=RuntimeNavigationMapConfig(
                    resolution=0.05,
                    robot_footprint_radius=0.20,
                    safety_margin=0.02,
                ),
                scene=str(getattr(_LAUNCH_CONFIG, "env_cfg_type", "<runtime>")),
            )
        except Exception as exc:
            self._agent_navigation_map_error = (
                f"{type(exc).__name__}: {exc}"
            )
            raise
        self._agent_navigation_grid = grid
        self._agent_navigation_records = records
        return grid, records, False

    def _agent_navigation_origin(self) -> np.ndarray:
        origin = self.env.scene.env_origins[0]
        return _to_numpy(origin).astype(np.float64, copy=False)[:2]

    @staticmethod
    def _navigation_angle_error(target: float, current: float) -> float:
        return float(math.atan2(math.sin(target - current), math.cos(target - current)))

    @staticmethod
    def _write_navigation_json(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    @staticmethod
    def _navigation_planning_failure_reason(error: Exception) -> str:
        message = str(error)
        if "No free start cell" in message or "Start cell is not free" in message:
            return "start_not_free"
        if "No free goal cell" in message or "Goal cell is not free" in message:
            return "goal_not_free"
        if "No path found" in message:
            return "no_path"
        return "planning_error"

    def _render_agent_navigation_trace(
        self,
        grid,
        path: Path,
        trace_xy: list[tuple[float, float]],
        planned,
    ) -> None:
        image = np.full((grid.height, grid.width, 3), 255, dtype=np.uint8)
        if grid.inflated is not None:
            image[grid.inflated] = (185, 185, 185)
        image[grid.occupied] = (20, 20, 20)
        if grid.ignored is not None:
            image[grid.ignored & ~grid.occupied] = (220, 190, 120)
        image = np.flipud(image)
        scale = max(1, int(math.floor(2200 / max(grid.width, grid.height))))
        pil = Image.fromarray(image, mode="RGB")
        if scale > 1:
            pil = pil.resize(
                (grid.width * scale, grid.height * scale),
                resample=Image.Resampling.NEAREST,
            )
        draw = ImageDraw.Draw(pil)

        def point(xy):
            row, col = grid.world_to_grid(xy, clamp=True)
            return (col + 0.5) * scale, (grid.height - row - 0.5) * scale

        planned_points = [point(xy) for xy in planned.waypoints_xy]
        if len(planned_points) >= 2:
            draw.line(planned_points, fill=(35, 90, 220), width=max(2, scale * 2))
        executed_points = [point(xy) for xy in trace_xy]
        if len(executed_points) >= 2:
            draw.line(executed_points, fill=(20, 175, 90), width=max(2, scale * 2))
        if executed_points:
            radius = max(4, scale * 2)
            x, y = executed_points[-1]
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(220, 40, 40))
        path.parent.mkdir(parents=True, exist_ok=True)
        pil.save(path)

    def navigate_to_pose(
        self,
        pose_xyyaw_world: tuple[float, float, float],
        *,
        candidate_index: int | None = None,
        requested_goal_pose=None,
        candidate_waypoints=None,
    ) -> dict[str, Any]:
        """Plan and execute one exact candidate using agent-tool-owned A*."""

        from robolab.core.navigation.agent_tool.controller import (
            WaypointFollowerConfig,
            WaypointFollowerState,
            compute_waypoint_command,
            estimate_navigation_steps,
        )
        from robolab.core.navigation.agent_tool.planner import (
            PathPlanningConfig,
            plan_grid_path,
            render_path_debug,
        )

        goal_world = np.asarray(pose_xyyaw_world, dtype=np.float64).reshape(3)
        if not np.all(np.isfinite(goal_world)):
            raise ValueError("Navigation goal must contain finite world x, y and yaw")
        requested_goal = (
            goal_world.copy()
            if requested_goal_pose is None
            else np.asarray(requested_goal_pose, dtype=np.float64).reshape(3)
        )
        candidate_id = 0 if candidate_index is None else int(candidate_index)
        debug_enabled = bool(
            self.viser_debug or self.evaluation_mode in {"diagnostic", "full"}
        )
        debug_dir = Path(self.output_dir) / "navigation_debug"
        stem = f"candidate_{candidate_id:02d}"
        started = time.perf_counter()
        diagnostics: dict[str, Any] = {
            "candidate_index": candidate_id,
            "candidate_number": candidate_id + 1,
            "candidate_goal_pose": goal_world.tolist(),
            "requested_goal_pose": requested_goal.tolist(),
            "planned": False,
            "executed": False,
            "reached": False,
            "failure_reason": None,
        }
        self._last_navigation_plan_diagnostics = diagnostics

        try:
            grid, _, map_cache_hit = self._agent_navigation_map()
        except Exception as exc:
            diagnostics.update(
                failure_reason="map_build_failed",
                error=f"{type(exc).__name__}: {exc}",
                planning_time_s=time.perf_counter() - started,
            )
            if debug_enabled:
                self._write_navigation_json(
                    debug_dir / f"{stem}_plan.json", diagnostics
                )
            return diagnostics

        origin_xy = self._agent_navigation_origin()
        start_position_world, _, start_yaw = self.get_base_pose_world()
        start_xy = tuple((start_position_world[:2] - origin_xy).tolist())
        goal_xy = tuple((goal_world[:2] - origin_xy).tolist())
        config = PathPlanningConfig(
            allow_diagonal=True,
            prevent_corner_cutting=True,
            snap_start_goal=True,
            max_snap_distance=1.0,
            simplify=True,
            clearance_weight=2.0,
            clearance_decay=0.20,
        )
        if debug_enabled and candidate_waypoints is not None:
            overlay_points = [
                {
                    "xy": (np.asarray(candidate, dtype=np.float64)[:2] - origin_xy).tolist(),
                    "label": f"candidate {index}",
                    "color": (220, 40, 40) if index == 0 else (30, 90, 230),
                }
                for index, candidate in enumerate(candidate_waypoints)
            ]
            overlay_points.append(
                {"xy": start_xy, "label": "start", "color": (20, 175, 90)}
            )
            grid.render_debug(debug_dir / "occupancy_map.png", overlay_points=overlay_points)

        start_cell_requested = grid.world_to_grid(start_xy, clamp=False)
        goal_cell_requested = grid.world_to_grid(goal_xy, clamp=False)
        if not grid.in_bounds(start_cell_requested) or not grid.in_bounds(
            goal_cell_requested
        ):
            diagnostics.update(
                map_cache_hit=map_cache_hit,
                start_cell=list(start_cell_requested),
                goal_cell=list(goal_cell_requested),
                failure_reason=(
                    "start_out_of_map"
                    if not grid.in_bounds(start_cell_requested)
                    else "goal_out_of_map"
                ),
                planning_time_s=time.perf_counter() - started,
            )
            if debug_enabled:
                self._write_navigation_json(
                    debug_dir / f"{stem}_plan.json", diagnostics
                )
            return diagnostics

        try:
            planned = plan_grid_path(
                grid,
                start_xy,
                goal_xy,
                config,
                start_yaw=start_yaw,
                goal_yaw=float(goal_world[2]),
            )
        except Exception as exc:
            diagnostics.update(
                map_cache_hit=map_cache_hit,
                failure_reason=self._navigation_planning_failure_reason(exc),
                error=f"{type(exc).__name__}: {exc}",
                planning_time_s=time.perf_counter() - started,
            )
            if debug_enabled:
                self._write_navigation_json(
                    debug_dir / f"{stem}_plan.json", diagnostics
                )
            return diagnostics

        diagnostics.update(
            planned=True,
            map_cache_hit=map_cache_hit,
            start_pose=[float(start_position_world[0]), float(start_position_world[1]), float(start_yaw)],
            start_cell=list(planned.start_cell),
            goal_cell=list(planned.goal_cell),
            snapped_start=bool(planned.snapped_start),
            snapped_goal=bool(planned.snapped_goal),
            path_length=float(planned.length),
            path_cost=float(planned.cost),
            num_path_cells=len(planned.cells),
            num_path_waypoints=len(planned.waypoints_xy),
            planning_time_s=float(planned.planning_time_s),
            path_cells=[list(cell) for cell in planned.cells],
            path_xy=[list(xy) for xy in planned.path_xy],
            path_waypoints_xy=[list(xy) for xy in planned.waypoints_xy],
        )
        if planned.snapped_goal:
            diagnostics.update(
                planned=False,
                failure_reason="snapped_goal_not_exact",
            )
            if debug_enabled:
                render_path_debug(
                    grid,
                    debug_dir / f"{stem}_plan.png",
                    result=planned,
                )
                self._write_navigation_json(
                    debug_dir / f"{stem}_plan.json", diagnostics
                )
            return diagnostics

        follower_config = WaypointFollowerConfig(
            linear_speed=0.25,
            angular_speed=0.5,
            max_linear_acceleration=2.0,
            max_angular_acceleration=3.0,
            step_dt=self.get_sim_step_dt(),
            waypoint_tolerance=0.12,
            final_xy_tolerance=0.08,
            final_yaw_tolerance=math.radians(8.0),
            linear_gain=1.5,
            angular_gain=2.0,
            orient_to_path=True,
        )
        yaw_distance = abs(self._navigation_angle_error(float(goal_world[2]), start_yaw))
        path_steps = estimate_navigation_steps(
            path_length=planned.length,
            linear_speed=follower_config.linear_speed,
            step_dt=follower_config.step_dt,
            safety_factor=2.5,
            min_steps=60,
        )
        yaw_steps = int(
            math.ceil(
                yaw_distance
                / (follower_config.angular_speed * follower_config.step_dt)
                * 2.5
            )
        )
        max_steps = max(60, path_steps + yaw_steps)
        state = WaypointFollowerState()
        base_slice = self._term_slice(self.schema.terms["base"], 3)
        if self._action is None:
            self._action = self._make_hold_action()
        trace: list[dict[str, Any]] = []
        trace_xy: list[tuple[float, float]] = []
        diagnostics["executed"] = True
        execution_started = time.perf_counter()
        executed_steps = 0
        execution_error: Exception | None = None
        try:
            for step_index in range(max_steps):
                current_world, _, current_yaw = self.get_base_pose_world()
                current_xy = tuple((current_world[:2] - origin_xy).tolist())
                command = compute_waypoint_command(
                    current_xy,
                    current_yaw,
                    planned.waypoints_xy,
                    float(goal_world[2]),
                    state,
                    follower_config,
                    arrive_hold_steps=5,
                )
                trace_xy.append(current_xy)
                trace.append(
                    {
                        "step": step_index,
                        "pose": [float(current_world[0]), float(current_world[1]), float(current_yaw)],
                        "path_waypoint_index": int(command.waypoint_index),
                        "command_xyyaw": list(command.xyyaw),
                        "distance_to_candidate_goal": float(command.distance_to_goal),
                        "yaw_error": command.yaw_error,
                        "done": bool(command.done),
                    }
                )
                if command.done:
                    break
                self._action[:, base_slice] = self._torch.as_tensor(
                    command.xyyaw,
                    dtype=self._torch.float32,
                    device=self.env.device,
                )
                self._step_base_once()
                executed_steps = step_index + 1
                if self._last_terminated or self._last_truncated:
                    break
        except Exception as exc:
            execution_error = exc
        finally:
            self._action[:, base_slice] = 0.0
            if not self._last_terminated and not self._last_truncated:
                try:
                    self._step_base_once()
                except Exception as exc:
                    if execution_error is None:
                        execution_error = exc

        final_world, _, final_yaw = self.get_base_pose_world()
        distance_to_goal = float(np.linalg.norm(final_world[:2] - goal_world[:2]))
        yaw_error = abs(self._navigation_angle_error(float(goal_world[2]), final_yaw))
        reached = bool(
            distance_to_goal <= follower_config.final_xy_tolerance
            and yaw_error <= follower_config.final_yaw_tolerance
            and state.done
            and not self._last_terminated
            and not self._last_truncated
        )
        if execution_error is not None:
            reached = False
            failure_reason = "execution_error"
            diagnostics["error"] = (
                f"{type(execution_error).__name__}: {execution_error}"
            )
        elif reached:
            failure_reason = None
        elif self._last_terminated:
            failure_reason = "environment_terminated"
        elif self._last_truncated:
            failure_reason = "environment_truncated"
        else:
            failure_reason = "execution_timeout"
        diagnostics.update(
            reached=reached,
            failure_reason=failure_reason,
            final_pose=[float(final_world[0]), float(final_world[1]), float(final_yaw)],
            distance_to_candidate_goal=distance_to_goal,
            candidate_yaw_error=yaw_error,
            reached_path_waypoint_index=int(state.waypoint_index),
            execution_steps=executed_steps,
            max_steps=max_steps,
            execution_time_s=time.perf_counter() - execution_started,
        )
        self._last_navigation_plan_diagnostics = diagnostics
        if debug_enabled:
            render_path_debug(
                grid,
                debug_dir / f"{stem}_plan.png",
                result=planned,
            )
            self._render_agent_navigation_trace(
                grid,
                debug_dir / f"{stem}_execution_trace.png",
                trace_xy,
                planned,
            )
            self._write_navigation_json(
                debug_dir / f"{stem}_plan.json",
                {key: value for key, value in diagnostics.items() if key != "execution_trace"},
            )
            self._write_navigation_json(
                debug_dir / f"{stem}_execution.json",
                {
                    "candidate_index": candidate_id,
                    "follower_config": {
                        "linear_speed": follower_config.linear_speed,
                        "angular_speed": follower_config.angular_speed,
                        "max_linear_acceleration": follower_config.max_linear_acceleration,
                        "max_angular_acceleration": follower_config.max_angular_acceleration,
                        "step_dt": follower_config.step_dt,
                        "waypoint_tolerance": follower_config.waypoint_tolerance,
                        "final_xy_tolerance": follower_config.final_xy_tolerance,
                        "final_yaw_tolerance": follower_config.final_yaw_tolerance,
                    },
                    "trace": trace,
                    "final": diagnostics,
                },
            )
        return diagnostics

    def get_navigation_plan_diagnostics(self):
        return self._last_navigation_plan_diagnostics

    def _track_base_pose_waypoint(
        self,
        pose_xyyaw_world: tuple[float, float, float],
        *,
        position_tolerance: float = 0.005,
        yaw_tolerance: float = 0.03,
        max_steps: int = 10,
    ) -> bool:
        """Track one local base waypoint without invoking global planning."""

        goal = np.asarray(pose_xyyaw_world, dtype=np.float64).reshape(3)
        if not np.all(np.isfinite(goal)):
            raise ValueError("Base waypoint must contain finite world x, y and yaw")
        if max_steps <= 0:
            raise ValueError("max_steps must be positive")
        if self._action is None:
            self._action = self._make_hold_action()
        base_slice = self._term_slice(self.schema.terms["base"], 3)
        reached = False
        for _ in range(max_steps):
            position, _, yaw = self.get_base_pose_world()
            error_world = goal[:2] - position[:2]
            yaw_error = self._navigation_angle_error(float(goal[2]), yaw)
            if (
                np.max(np.abs(error_world)) <= position_tolerance
                and abs(yaw_error) <= yaw_tolerance
            ):
                reached = True
                break
            rotation_world_base = Rotation.from_euler("z", yaw).as_matrix()[:2, :2]
            error_base = rotation_world_base.T @ error_world
            command = np.array(
                [
                    np.clip(1.5 * error_base[0], -0.45, 0.45),
                    np.clip(1.5 * error_base[1], -0.45, 0.45),
                    np.clip(
                        2.0 * yaw_error,
                        -float(np.nextafter(np.float32(0.8), np.float32(0.0))),
                        float(np.nextafter(np.float32(0.8), np.float32(0.0))),
                    ),
                ],
                dtype=np.float32,
            )
            self._action[:, base_slice] = self._torch.as_tensor(
                command, dtype=self._torch.float32, device=self.env.device
            )
            self._step_base_once()
            if self._last_terminated or self._last_truncated:
                break

        self._action[:, base_slice] = 0.0
        position, _, yaw = self.get_base_pose_world()
        final_position_error = float(np.max(np.abs(goal[:2] - position[:2])))
        final_yaw_error = abs(
            self._navigation_angle_error(float(goal[2]), yaw)
        )
        return bool(
            reached
            or (
                final_position_error <= position_tolerance
                and final_yaw_error <= yaw_tolerance
                and not self._last_terminated
                and not self._last_truncated
            )
        )

    def execute_base_pose_trajectory(self, poses_xyyaw_world: np.ndarray) -> bool:
        """Execute every CuRobo BASE waypoint and reject tracking failures."""

        trajectory = np.asarray(poses_xyyaw_world, dtype=np.float64)
        if trajectory.ndim != 2 or trajectory.shape[1] != 3 or len(trajectory) < 2:
            raise ValueError(
                "CuRobo BASE trajectory must have shape (N, 3) with N >= 2, "
                f"got {trajectory.shape}"
            )
        if not np.all(np.isfinite(trajectory)):
            raise ValueError("CuRobo BASE trajectory contains non-finite values")
        for waypoint_index, waypoint in enumerate(trajectory, start=1):
            if not self._track_base_pose_waypoint(
                waypoint,
                position_tolerance=0.005,
                yaw_tolerance=0.03,
                max_steps=25,
            ):
                print(
                    "[RoboLab/Lift2Tools] CuRobo BASE execution failed at "
                    f"waypoint {waypoint_index}/{len(trajectory)}: "
                    f"{waypoint.tolist()}"
                )
                return False
        return True

    def get_sim_step_dt(self) -> float:
        """Return the actual environment action-step duration in seconds."""

        step_dt = getattr(self.env, "step_dt", None)
        if step_dt is not None:
            return float(step_dt)
        return float(self.env.cfg.decimation * self.env.cfg.sim.dt)

    def get_navigation_collision_meshes(self) -> dict[str, Any]:
        """Return live privileged collision meshes for CuRobo BASE."""

        from robolab.core.navigation.curobo_scene import (
            collect_live_collision_meshes,
        )

        return collect_live_collision_meshes(self.env, env_id=0)

    def save_current_observation(self, name: str) -> None:
        """Save the contract-defined ego and external RGB observations."""

        safe_name = "".join(
            character if character.isalnum() or character in "._-" else "_"
            for character in str(name)
        ).strip("._") or "observation"
        output_dir = self._debug_output_dir("observations")
        ego_path = output_dir / f"{safe_name}_rgb.png"
        external_path = output_dir / f"{safe_name}_external_rgb.png"
        ego = self._camera_observation("head_camera")["images"]["rgb"]
        external = self._camera_observation("over_shoulder_left_camera")[
            "images"
        ]["rgb"]
        self._as_rgb_image(ego).save(ego_path)
        self._as_rgb_image(external).save(external_path)

    def compute_reward(self) -> float:
        return 1.0 if self.task_completed() else float(self._last_reward)

    def task_completed(self) -> bool:
        if hasattr(self.env, "get_env_results"):
            result = self.env.get_env_results()[0].get("success")
            if result is not None:
                return bool(result)
        manager = getattr(self.env, "termination_manager", None)
        terminated = getattr(manager, "terminated", None)
        if terminated is not None:
            return bool(self._torch.as_tensor(terminated).flatten()[0].item())
        return self._last_terminated and not self._last_truncated

    def render(self, mode: str = "rgb_array") -> np.ndarray:
        del mode
        return self._camera_observation("over_shoulder_left_camera")["images"]["rgb"]

    def render_wrist(self) -> np.ndarray | None:
        try:
            return self._camera_observation(self._wrist_camera_name)["images"]["rgb"]
        except RuntimeError:
            return None

    def enable_video_capture(
        self,
        enabled: bool = True,
        *,
        clear: bool = True,
        wrist_camera: bool = False,
    ) -> None:
        self._record_frames = bool(enabled)
        self._record_wrist = bool(wrist_camera)
        if clear:
            for frames in self._video_frame_buffers.values():
                frames.clear()
        if enabled:
            self._record_frame()

    def start_head_camera_video_capture(self) -> int:
        """Start an independent head-camera capture and return its token."""

        token = self._head_video_capture_index
        self._head_video_capture_index += 1
        self._head_video_captures[token] = []
        self._record_head_video_frame(tokens=(token,))
        return token

    def _record_head_video_frame(self, *, tokens=None) -> None:
        active_tokens = (
            tuple(self._head_video_captures)
            if tokens is None
            else tuple(tokens)
        )
        if not active_tokens:
            return
        frame = self._camera_observation("head_camera")["images"]["rgb"]
        frame = np.asarray(frame)[..., :3].astype(np.uint8, copy=True)
        for token in active_tokens:
            frames = self._head_video_captures.get(token)
            if frames is not None:
                frames.append(frame.copy())

    def finish_head_camera_video_capture(
        self,
        token: int,
        output_path: str | Path,
    ) -> dict[str, Any]:
        """Stop one independent capture and encode all collected head frames."""

        frames = self._head_video_captures.pop(int(token), None)
        if frames is None:
            raise KeyError(f"Unknown head-camera video capture token {token}")
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fps = max(1, int(round(1.0 / self.get_sim_step_dt())))
        with imageio.get_writer(
            path,
            fps=fps,
            format="FFMPEG",
            codec="libx264",
            pixelformat="yuv420p",
        ) as writer:
            for frame in frames:
                writer.append_data(np.ascontiguousarray(frame))
        return {
            "path": str(path),
            "frame_count": len(frames),
            "fps": fps,
        }

    def _record_frame(self) -> None:
        camera_names = {
            "ego": "head_camera",
            "left_wrist": "left_wrist_camera",
            "right_wrist": "right_wrist_camera",
        }
        if getattr(self, "evaluation_mode", "full") == "full":
            camera_names["rgb"] = "over_shoulder_left_camera"
        for key, camera_name in camera_names.items():
            frame = self._camera_observation(camera_name)["images"]["rgb"]
            self._video_frame_buffers[key].append(frame.copy())

    def get_video_frames_by_camera(
        self, *, clear: bool = False
    ) -> dict[str, list[np.ndarray]]:
        """Return the contract-defined four-camera frame dictionary."""

        if not any(self._video_frame_buffers.values()):
            self._record_frame()
        frames = {
            key: [frame.copy() for frame in values]
            for key, values in self._video_frame_buffers.items()
        }
        if clear:
            for values in self._video_frame_buffers.values():
                values.clear()
        return frames

    def get_video_frames(self, *, clear: bool = False) -> list[np.ndarray]:
        frames = [frame.copy() for frame in self._frame_buffer]
        if clear:
            for values in self._video_frame_buffers.values():
                values.clear()
        return frames

    def get_video_frame_count(self) -> int:
        return len(self._frame_buffer)

    def get_video_frames_range(self, start: int, end: int) -> list[np.ndarray]:
        return [frame.copy() for frame in self._frame_buffer[start:end]]

    def get_wrist_video_frames(self, *, clear: bool = False) -> list[np.ndarray]:
        frames = [frame.copy() for frame in self._wrist_frame_buffer]
        if clear:
            self._wrist_frame_buffer.clear()
        return frames

    def get_wrist_video_frames_range(self, start: int, end: int) -> list[np.ndarray]:
        return [frame.copy() for frame in self._wrist_frame_buffer[start:end]]

    def close(self) -> None:
        if hasattr(self.env, "close"):
            self.env.close()


__all__ = [
    "IsaacLift2Runtime",
    "configure_lift2_runtime",
]
