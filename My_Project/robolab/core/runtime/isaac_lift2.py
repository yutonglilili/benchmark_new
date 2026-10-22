"""Project-owned Isaac runtime for one ARX Lift2 tool evaluation."""

from __future__ import annotations

import json
import copy
import hashlib
import functools
import math
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import imageio.v2 as imageio
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial.transform import Rotation

from robolab.core.motion.frames import (
    CONTACT_GRASP_GRIPPER_DEPTH,
    CONTACT_GRASP_TO_LIFT2_TCP,
    base_pose_to_world,
    decompose_pose_matrix,
    invert_transform,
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
from robolab.core.navigation.constants import NAVIGATION_GRID_RESOLUTION
from robolab.core.utils.video_utils import StreamingTurnVideoRecorder
from .grasp_debug import render_grasp_candidates


from robolab.constants import DEFAULT_OUTPUT_DIR

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _with_motion_camera_throttle(method):
    """Temporarily lower RTX refresh cadence during an atomic motion call.

    Agent programs cannot observe intermediate frames while a synchronous Tool
    call is running. The runtime restores every sensor period and forces a
    fresh terminal frame before returning, while full evaluation still keeps
    a low-frequency video record through the existing capture stride.
    """

    @functools.wraps(method)
    def wrapped(self, *args, **kwargs):
        # A few pure unit tests construct the runtime with ``object.__new__``
        # and deliberately omit camera/runtime state.  Camera throttling is an
        # execution optimization, not part of the motion method's contract.
        if not hasattr(self, "_base_motion_render_depth"):
            return method(self, *args, **kwargs)
        self._begin_base_motion_camera_throttle()
        try:
            return method(self, *args, **kwargs)
        finally:
            self._end_base_motion_camera_throttle()

    return wrapped


@dataclass
class _LaunchConfig:
    env_cfg_type: type
    device: str = "cuda:0"
    instruction_type: str = "default"
    renderer: str = "realtime"
    rendering_mode: str | None = None
    evaluation_mode: str = "full"
    dynamic_object_names: tuple[str, ...] = ()
    dynamic_object_prim_paths: tuple[str, ...] = ()


_LAUNCH_CONFIG: _LaunchConfig | None = None


def configure_lift2_runtime(
    env_cfg_type: type,
    *,
    device: str = "cuda:0",
    instruction_type: str = "default",
    renderer: str = "realtime",
    rendering_mode: str | None = None,
    evaluation_mode: str = "full",
    dynamic_object_names: tuple[str, ...] = (),
    dynamic_object_prim_paths: tuple[str, ...] = (),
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
        dynamic_object_names=tuple(str(item) for item in dynamic_object_names),
        dynamic_object_prim_paths=tuple(str(item) for item in dynamic_object_prim_paths),
    )


def _enable_depth_cameras(env_cfg: Any) -> None:
    """Request aligned RGB and metric depth from every public robot camera."""

    scene_cfg = env_cfg.scene
    depth_data_types = {
        "distance_to_image_plane",
        "distance_to_camera",
        "depth",
    }
    for name in dir(scene_cfg):
        if name.startswith("_"):
            continue
        camera_cfg = getattr(scene_cfg, name, None)
        data_types = getattr(camera_cfg, "data_types", None)
        if not isinstance(data_types, (list, tuple)):
            continue
        requested = [item for item in data_types if item not in depth_data_types]
        if "rgb" not in requested:
            requested.append("rgb")
        if name in {"head_camera", "left_wrist_camera", "right_wrist_camera"}:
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
    _execution_check = None

    def __init__(
        self,
        max_steps: int | None = None,
        privileged: bool = False,
        enable_render: bool = True,
        viser_debug: bool = False,
        primary_camera: str = "head_camera",
        wrist_camera: str = "left_wrist_camera",
        camera_warmup_steps: int = 30,
        preload_navigation: bool = False,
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
        from robolab.eval.runtime_setup import navigation_footprint_model

        # Benchmark adapters opt in uniformly. General asset/physics probes
        # retain lazy loading and do not pay for navigation they never use.
        footprint_model = navigation_footprint_model() if preload_navigation else None

        env_cfg = _LAUNCH_CONFIG.env_cfg_type()
        _enable_depth_cameras(env_cfg)
        # Tool callers obtain images explicitly through this runtime. The
        # unused per-step image groups otherwise read every camera annotator
        # (including depth) while executing arm/gripper motion.
        env_cfg.observations.image_obs = None
        env_cfg.observations.viewport_cam = None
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
        scene_cfg = getattr(env_cfg, "scene", None)
        scene_asset = getattr(scene_cfg, "scene", None)
        scene_spawn = getattr(scene_asset, "spawn", None)
        self.scene_usd = (
            str(getattr(scene_spawn, "usd_path"))
            if getattr(scene_spawn, "usd_path", None) is not None
            else None
        )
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
        self.dynamic_object_names = _LAUNCH_CONFIG.dynamic_object_names
        self.dynamic_object_prim_paths = _LAUNCH_CONFIG.dynamic_object_prim_paths

        self._term_slices = self._action_term_slices()
        self._action = None
        self._lift_target = self._configured_lift_target()
        # Disabled by default.  The diagnostic script enables this around a
        # real Tool motion to distinguish missing targets from servo error.
        self._joint_control_trace: list[dict[str, object]] | None = None
        self._joint_control_trace_limit = 0
        self._last_arm_motion_diagnostics: dict[str, Any] | None = None
        self._last_joint_motion_diagnostics: dict[str, Any] | None = None
        self._last_obs: dict[str, Any] | None = None
        self._last_reward = 0.0
        self._last_terminated = False
        self._last_truncated = False
        self._sim_step_count = 0
        self._public_camera_frames: dict[str, dict[str, Any]] = {}
        self._public_camera_frame_revision: int | None = None
        self._grasp_debug_index = 0
        self._sam3_debug_index = 0
        self._molmo_debug_index = 0
        self._agent_navigation_grid = None
        self._agent_navigation_records = None
        self._agent_navigation_static_layer = None
        self._agent_navigation_map_revision = None
        self._navigation_cache_metadata: dict[str, Any] | None = None
        self._agent_navigation_map_error: str | None = None
        self._agent_navigation_footprint_model = footprint_model
        self._agent_navigation_footprint_cache_key = None
        self._agent_navigation_footprint_cache = None
        self._prepared_navigation_plan = None
        self._last_navigation_plan_diagnostics: dict[str, Any] | None = None
        env_limit = int(getattr(env, "max_episode_length", 999999))
        self.max_steps = int(max_steps) if max_steps is not None else env_limit

        self._record_frames = False
        self._record_wrist = False
        self._stream_video_recorder: StreamingTurnVideoRecorder | None = None
        self._stream_retain_turn_frames = False
        self._stream_buffer_start_index = 0
        self._video_frame_count = 0
        # Base motion is long and camera rendering dominates wall time.  While
        # the base is moving we keep physics/control at the normal rate but
        # refresh and record cameras at a low, deterministic cadence.  A fresh
        # frame is forced as soon as motion ends, before the next perception
        # tool reads the camera.
        self._base_motion_render_depth = 0
        self._base_motion_capture_step = 0
        self._base_motion_camera_period_s = float(
            os.environ.get(
                "ROBOLAB_MOTION_CAMERA_PERIOD_S",
                os.environ.get("ROBOLAB_BASE_MOTION_CAMERA_PERIOD_S", "0.4"),
            )
        )
        self._base_motion_video_stride = max(
            1,
            int(
                round(
                    self._base_motion_camera_period_s
                    / max(float(getattr(env, "step_dt", 1.0 / 15.0)), 1.0e-6)
                )
            ),
        )
        self._base_motion_saved_camera_periods: dict[str, float] = {}
        self._video_frame_buffers: dict[str, list[np.ndarray]] = {
            "rgb": [],
            "ego": [],
            "left_wrist": [],
            "right_wrist": [],
        }
        if self.evaluation_mode == "full":
            # Full artifacts retain both external viewport views.  These
            # buffers are absent in fast/diagnostic modes, so those cameras are
            # not spawned or rendered at all.
            self._video_frame_buffers["external_ego"] = []
        # Evaluation recorders use these flat main- and wrist-camera views,
        # while the write_video tool consumes all four named buffers.
        self._frame_buffer = self._video_frame_buffers[
            "rgb" if self.evaluation_mode == "full" else "ego"
        ]
        self._wrist_frame_buffer = self._video_frame_buffers["left_wrist"]
        self._head_video_capture_index = 0
        self._head_video_captures: dict[int, list[np.ndarray]] = {}
        self._gripper_closed_command = {0: False, 1: False}
        self._gripper_opening_fraction_command = {0: 1.0, 1: 1.0}
        self._object_in_hand = {0: None, 1: None}
        self._grasp_retention = {0: None, 1: None}
        self._grasp_retention_probe = {0: None, 1: None}
        self.output_dir = Path(os.environ.get("LYT_OUTPUT_DIR", DEFAULT_OUTPUT_DIR))
        self._termination_callback = None

    def set_termination_callback(self, callback) -> None:
        self._termination_callback = callback

    def set_execution_check(self, callback) -> None:
        """Scope cooperative cancellation to execution, excluding reset/save."""
        self._execution_check = callback

    def _check_execution(self) -> None:
        if self._execution_check is not None:
            self._execution_check()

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
        # Lift2 action consumes a close fraction (0=open, 1=closed).
        for arm_index, arm in enumerate(self.schema.arms):
            gripper_name = self.schema.gripper_term(arm)
            commanded_opening = getattr(
                self, "_gripper_opening_fraction_command", {}
            ).get(arm_index)
            if commanded_opening is not None:
                action[:, self._term_slice(gripper_name, 1)] = 1.0 - float(
                    commanded_opening
                )
                continue
            term = self.env.action_manager.get_term(gripper_name)
            joint_ids = getattr(term, "_joint_ids", None)
            if joint_ids is not None:
                opening = robot.data.joint_pos[:, joint_ids].mean(dim=1, keepdim=True)
                opening_fraction = (opening / 0.04).clamp(0.0, 1.0)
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

    def _camera_rgb(self, camera_name: str) -> np.ndarray:
        """Read only the RGB annotator from the latest rendered frame.

        Camera.data/update refresh every configured annotator, including depth.
        Bypass that refresh for RGB recording without marking RGB-D buffers fresh.
        Perception requests retain their explicit, synchronized full update.
        """
        sensor = self._camera(camera_name)
        # Lift2 uses TiledCamera with exactly one environment. Its RGBA tile
        # is already the single camera image; only map this buffer to a tensor.
        rgb = sensor._annotators["rgba"].get_data()
        if not isinstance(rgb, np.ndarray):
            import warp as wp
            rgb = wp.to_torch(rgb)
        rgb = rgb.reshape(sensor.cfg.height, sensor.cfg.width, 4)
        from robolab.core.utils.camera_arrays import rgb_host
        return rgb_host(rgb)

    def _camera_observation(self, camera_name: str, *, rgb_only: bool = False) -> dict[str, Any]:
        if rgb_only:
            return {"images": {"rgb": self._camera_rgb(camera_name)}}
        sensor = self._camera(camera_name)
        output = sensor.data.output
        if "rgb" not in output:
            raise RuntimeError(f"Camera {camera_name!r} has no RGB output")
        depth_key = next(
            (key for key in ("distance_to_image_plane", "distance_to_camera", "depth") if key in output),
            None,
        )

        from robolab.core.utils.camera_arrays import rgb_host, depth_host
        rgb = rgb_host(output["rgb"][0])
        depth = depth_host(output[depth_key][0]) if depth_key is not None else None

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

    def get_lift_joint_limits(self) -> tuple[float, float]:
        """Return the modeled joint4 travel limits in meters."""

        lower, upper = self._kinematics.lift_limits
        return float(lower), float(upper)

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

    def _joint_positions_tensor(self, names):
        """Return ordered joint positions without a GPU-to-CPU round trip."""

        scene = getattr(self.env, "scene", None)
        try:
            robot = None if scene is None else scene["robot"]
        except (KeyError, TypeError):
            robot = None
        if robot is None:
            # Lightweight bridge/unit-test runtimes do not expose an
            # articulation tensor. Preserve their existing public-state path.
            return self._torch.as_tensor(
                self.get_joint_positions(),
                dtype=self._torch.float32,
                device=getattr(self.env, "device", None),
            )[[FULL_JOINT_NAMES.index(name) for name in names]]
        cache = getattr(self, "_joint_order_indices", None)
        if cache is None:
            cache = {
                name: int(robot.joint_names.index(name)) for name in FULL_JOINT_NAMES
            }
            self._joint_order_indices = cache
        indices = [cache[name] for name in names]
        return robot.data.joint_pos[0, indices]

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
        include_lift: bool = True,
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
        try:
            if include_lift:
                solution, lift_solution = self._kinematics.solve_arm_and_lift(
                    arm,
                    target_base,
                    self.get_arm_joint_positions(arm),
                    self.get_joint4_position(),
                )
            else:
                solution = self._kinematics.solve(
                    arm,
                    target_base,
                    self.get_arm_joint_positions(arm),
                    self.get_joint4_position(),
                )
                lift_solution = self.get_joint4_position()
        finally:
            # Preserve every raw IK attempt for benchmark diagnostics without
            # changing the public ndarray return contract.
            self.last_ik_diagnostics = getattr(
                self._kinematics, "last_solve_diagnostics", None
            )
        arm_slice = slice(4, 10) if arm == 0 else slice(10, 16)
        target[3] = lift_solution
        target[arm_slice] = solution
        return target

    def save_grasp_debug(
        self,
        grasp_poses_camera: np.ndarray,
        grasp_scores: np.ndarray,
        intrinsics: np.ndarray,
        segmentation: np.ndarray,
        *,
        additional_grasp_poses_world: np.ndarray | None = None,
        additional_labels: tuple[str, ...] | list[str] = (),
        camera_observation: dict[str, Any] | None = None,
    ) -> Path:
        """Save raw and augmented grasps as physical Lift2 TCP projections."""

        camera = (
            self._camera_observation(self._primary_camera_name)
            if camera_observation is None
            else camera_observation
        )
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

        raw_grasps_camera = np.asarray(
            grasp_poses_camera, dtype=np.float64
        ).reshape(-1, 4, 4)
        grasp_to_tcp = np.eye(4, dtype=np.float64)
        grasp_to_tcp[:3, :3] = CONTACT_GRASP_TO_LIFT2_TCP
        grasp_to_tcp[:3, 3] = np.array(
            [0.0, 0.0, CONTACT_GRASP_GRIPPER_DEPTH], dtype=np.float64
        )
        raw_tcp_camera = raw_grasps_camera @ grasp_to_tcp

        additional_world = (
            np.empty((0, 4, 4), dtype=np.float64)
            if additional_grasp_poses_world is None
            else np.asarray(
                additional_grasp_poses_world, dtype=np.float64
            ).reshape(-1, 4, 4)
        )
        labels = tuple(str(label) for label in additional_labels)
        if len(additional_world) != len(labels):
            raise ValueError(
                "Expected one label per additional grasp pose, got "
                f"{len(additional_world)} poses and {len(labels)} labels"
            )
        camera_from_world = invert_transform(camera["pose_mat_world"])
        additional_camera = camera_from_world[None] @ additional_world

        image = render_grasp_candidates(
            rgb,
            raw_tcp_camera,
            grasp_scores,
            intrinsics,
            segmentation=segmentation,
            camera_to_base=camera["pose_mat_base"],
            target_object_name=target_name,
            target_object_pose_wxyz=target_pose,
            additional_poses_camera=additional_camera,
            additional_labels=labels,
            top_k=5,
        )
        image.save(image_path)
        sidecar_path = output_dir / f"{stem}.json"
        sidecar_path.write_text(
            json.dumps(
                {
                    "image": str(image_path),
                    "pose_convention": "T_parent_child",
                    "camera_frame": "ROS optical: +X right, +Y down, +Z forward",
                    "tcp_frame": "Lift2 gripper_center: +X approach, +Y opening",
                    "intrinsics": np.asarray(intrinsics, dtype=np.float64).tolist(),
                    "transform_world_camera": np.asarray(
                        camera["pose_mat_world"], dtype=np.float64
                    ).tolist(),
                    "transform_base_camera": np.asarray(
                        camera["pose_mat_base"], dtype=np.float64
                    ).tolist(),
                    "graspnet_raw_grasp_camera": raw_grasps_camera.tolist(),
                    "graspnet_tcp_camera": raw_tcp_camera.tolist(),
                    "graspnet_scores": np.asarray(
                        grasp_scores, dtype=np.float64
                    ).reshape(-1).tolist(),
                    "additional_labels": list(labels),
                    "additional_tcp_world": additional_world.tolist(),
                    "additional_tcp_camera": additional_camera.tolist(),
                    "colors_rgb": {
                        "graspnet_best": [255, 48, 48],
                        "graspnet_other": [48, 136, 255],
                        "simple": [46, 204, 113],
                        "+90": [255, 145, 36],
                        "-90": [255, 190, 48],
                    },
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        print(
            "[RoboLab/Lift2Tools] Saved unified grasp candidate image: "
            f"{image_path} (metadata: {sidecar_path})"
        )
        return image_path

    def _debug_output_dir(self, name: str) -> Path:
        output_root = Path(
            os.environ.get("LYT_OUTPUT_DIR", DEFAULT_OUTPUT_DIR)
        )
        output_dir = output_root / name
        output_dir.mkdir(parents=True, exist_ok=True)
        return output_dir

    def public_output_dir(self) -> Path:
        """Files explicitly produced by public APIs, separate from operator debug state."""
        path = Path(os.environ.get('ROBOLAB_PUBLIC_OUTPUT_DIR', str(Path(self.output_dir) / 'public')))
        path.mkdir(parents=True, exist_ok=True)
        return path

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
        camera_name = camera_name or self._primary_camera_name
        return self._capture_camera_observations({camera_name: "rgbd"})[camera_name]

    def _capture_camera_observations(self, camera_payloads: dict[str, str]) -> dict[str, Any]:
        """Share one rendered frame between evidence and perception per physics step."""
        if self._public_camera_frame_revision != self._sim_step_count:
            self._public_camera_frames = {}
            sim = getattr(getattr(self, "env", None), "sim", None)
            if sim is not None and callable(getattr(sim, "render", None)):
                sim.render()
            self._public_camera_frame_revision = self._sim_step_count
        result = {}
        for name, payload in camera_payloads.items():
            frame = self._public_camera_frames.get(name)
            if frame is None or (payload != "rgb" and "depth" not in frame["images"]):
                if payload != "rgb":
                    self._camera(name).update(0.0, force_recompute=True)
                frame = copy.deepcopy(self._camera_observation(name, rgb_only=payload == "rgb"))
                self._public_camera_frames[name] = frame
            selected = {"images": {"rgb": frame["images"]["rgb"]}} if payload == "rgb" else frame
            # Policy-local image edits must not change the shared recorded frame.
            result[name] = copy.deepcopy(selected)
        return result

    def capture_public_observation(self, camera_payloads: dict[str, str] | None = None) -> dict[str, Any]:
        """Capture all public cameras after one render and without a physics step.

        Updating every camera from the same render prevents RGB/depth/extrinsic
        skew and avoids advancing the scored task solely for evidence capture.
        """

        camera_bindings = {
            "head_camera": self._primary_camera_name,
            "left_wrist_camera": "left_wrist_camera",
            "right_wrist_camera": "right_wrist_camera",
        }
        selected = camera_payloads if camera_payloads is not None else {name: "rgbd" for name in camera_bindings}
        camera_bindings = {name: camera_bindings[name] for name in selected}
        frames = self._capture_camera_observations({
            concrete_name: selected[public_name]
            for public_name, concrete_name in camera_bindings.items()
        })
        return {
            "sim_step": int(getattr(self, "_sim_step_count", 0)),
            "cameras": {
                public_name: frames[concrete_name]
                for public_name, concrete_name in camera_bindings.items()
            },
        }

    def get_public_observation_revision(self) -> int:
        """Return a monotonic revision that changes only with physics steps."""

        return int(getattr(self, "_sim_step_count", 0))

    def get_observation(self) -> dict[str, Any]:
        return self.capture_public_observation()["cameras"]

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
        if self._stream_video_recorder is not None:
            self._stream_video_recorder.discard()
            self._stream_video_recorder = None
        for arm in (0, 1):
            self.release_grasp_retention(arm)
        self._grasp_retention_probe = {0: None, 1: None}
        if hasattr(self.env, "reset_eval_state"):
            self.env.reset_eval_state()
        self._gripper_closed_command = {0: False, 1: False}
        self._gripper_opening_fraction_command = {0: 1.0, 1: 1.0}
        self._object_in_hand = {0: None, 1: None}
        self._last_obs, info = self.env.reset(seed=seed, options=options)
        self._public_camera_frames = {}
        self._public_camera_frame_revision = None
        self._last_reward = 0.0
        self._last_terminated = False
        self._last_truncated = False
        self._sim_step_count = 0
        self._agent_navigation_grid = None
        self._agent_navigation_records = None
        self._agent_navigation_static_layer = None
        self._agent_navigation_map_revision = None
        self._navigation_cache_metadata = None
        self._agent_navigation_map_error = None
        self._agent_navigation_footprint_cache_key = None
        self._agent_navigation_footprint_cache = None
        self._prepared_navigation_plan = None
        self._last_navigation_plan_diagnostics = None
        self._last_arm_motion_diagnostics = None
        self._last_joint_motion_diagnostics = None
        self._head_video_captures.clear()
        # Do not carry the previous job's lift target into reset warm-up.
        # Otherwise a prior lift to the upper stop silently changes the next
        # seed's initial height before the policy even starts.
        self._lift_target = self._configured_lift_target()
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
        in_base_motion = self._base_motion_render_depth > 0
        if in_base_motion:
            self._base_motion_capture_step += 1
        capture_motion_frame = (
            not in_base_motion
            or self._base_motion_capture_step % self._base_motion_video_stride == 0
        )
        if self._record_frames and capture_motion_frame:
            self._record_frame()
        if self._head_video_captures and capture_motion_frame:
            self._record_head_video_frame()

    def _begin_base_motion_camera_throttle(self) -> None:
        """Reduce RTX refresh/record frequency during continuous base motion."""

        self._base_motion_render_depth += 1
        if self._base_motion_render_depth != 1:
            return
        self._base_motion_capture_step = 0
        self._base_motion_saved_camera_periods = {}
        for name, sensor in self.env.scene.sensors.items():
            cfg = getattr(sensor, "cfg", None)
            # ContactSensor also has update_period. Throttling it makes the
            # gripper read stale forces during closure/lift. Only cameras
            # declare image data_types; never access sensor.data just to test
            # its type (that would trigger an expensive camera update).
            if cfg is None or not hasattr(cfg, "data_types") or not hasattr(cfg, "update_period"):
                continue
            old_period = float(cfg.update_period)
            self._base_motion_saved_camera_periods[str(name)] = old_period
            cfg.update_period = max(old_period, self._base_motion_camera_period_s)

    def _end_base_motion_camera_throttle(self) -> None:
        """Restore camera cadence and make the next observation a fresh one."""

        if self._base_motion_render_depth <= 0:
            return
        self._base_motion_render_depth -= 1
        if self._base_motion_render_depth != 0:
            return
        for name, old_period in self._base_motion_saved_camera_periods.items():
            sensor = self.env.scene.sensors.get(name)
            if sensor is None:
                continue
            sensor.cfg.update_period = old_period
            outdated = getattr(sensor, "_is_outdated", None)
            if outdated is not None:
                outdated[:] = True
        self._base_motion_saved_camera_periods = {}
        # Preserve a complete low-frequency final-eval video and guarantee the
        # terminal state is represented even when the motion used fewer steps
        # than the recording stride.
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

    def get_last_arm_motion_diagnostics(self) -> dict[str, Any] | None:
        diagnostics = getattr(self, "_last_arm_motion_diagnostics", None)
        return None if diagnostics is None else dict(diagnostics)

    def get_last_joint_motion_diagnostics(self) -> dict[str, Any] | None:
        diagnostics = getattr(self, "_last_joint_motion_diagnostics", None)
        return None if diagnostics is None else dict(diagnostics)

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
        self._check_execution()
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
        self._check_execution()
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
        self._check_execution()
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
        self._check_execution()
        return self.get_observation(), self.compute_reward(), self._last_terminated, self._last_truncated, result[4]

    def _gripper_joint_positions(self, arm: int) -> np.ndarray:
        configuration = self._robot_joint_configuration()
        return np.asarray(
            [configuration[name] for name in GRIPPER_JOINT_NAMES[validate_arm(arm)]],
            dtype=np.float64,
        )

    def _detect_grasped_object(self, arm: int, force_threshold: float = 0.1):
        """Return the first object currently touching either Lift2 finger."""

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
        if force_matrix.shape[0] < 1:
            return None
        contacting = np.linalg.norm(force_matrix, axis=-1) > force_threshold
        object_indices = np.flatnonzero(contacting.any(axis=0))
        if not len(object_indices):
            return None
        candidates = [
            name
            for name in (getattr(self.env_cfg, "contact_object_list", None) or [])
            if name != "table"
        ]
        index = int(object_indices[0])
        return candidates[index] if index < len(candidates) else index

    @staticmethod
    def _contact_trace_enabled() -> bool:
        """Opt-in motion contact samples; task predicates are never disabled."""
        return os.environ.get("ROBOLAB_TRACE_MOTION_CONTACT", "0") == "1"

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
        contact_indices = np.flatnonzero((force_norms > force_threshold).any(axis=0))
        current_object = None
        if self._gripper_closed_command[arm] and len(contact_indices):
            index = int(contact_indices[0])
            current_object = candidates[index] if index < len(candidates) else index
        bilateral_indices = (
            np.flatnonzero((force_norms > force_threshold).sum(axis=0) >= 2)
            if force_norms.ndim == 2 and force_norms.shape[0] >= 2
            else np.asarray([], dtype=np.int64)
        )
        close_fraction = None
        target_opening_m = None
        if self._action is not None:
            close_fraction = float(
                self._action[
                    0,
                    self._term_slice(
                        self.schema.gripper_term(self._arm_name(arm)), 1
                    ),
                ].item()
            )
            target_opening_m = 0.044 * (1.0 - close_fraction)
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
            "gripper_close_fraction_command": close_fraction,
            "gripper_target_opening_m": target_opening_m,
            # Compatibility field: derive it from this snapshot, never from stale ownership.
            "tracked_object_in_hand": current_object,
        }

    @_with_motion_camera_throttle
    def command_gripper(
        self, arm: int, fraction: float, *, max_steps: int = 32
    ) -> bool:
        """Apply a bounded gripper command, then report measured state.

        A repeated full-open command keeps the aperture open and can finish
        after three stable confirmation steps. Other commands retain the
        one-step half-open transition and full settling interval. Contact
        sensing is observational only; it never changes the final target,
        rejects a grasp, or freezes the aperture at first contact.
        """

        arm = validate_arm(arm)
        arm_name = self._arm_name(arm)
        if self._action is None:
            self._action = self._make_hold_action()
        opening_fraction = float(np.clip(fraction, 0.0, 1.0))
        opening = opening_fraction >= 0.5
        previous_fraction = getattr(self, "_gripper_opening_fraction_command", {}).get(arm)
        repeated_full_open = bool(
            opening_fraction == 1.0
            and previous_fraction == 1.0
            and not self._gripper_closed_command[arm]
        )
        if repeated_full_open:
            positions = self._gripper_joint_positions(arm)
            repeated_full_open = bool(
                positions.shape == (2,)
                and np.all(np.isfinite(positions))
                and np.all(positions >= 0.042)
            )
        if opening:
            self.release_grasp_retention(arm)

        self._gripper_closed_command[arm] = not opening
        if not hasattr(self, "_gripper_opening_fraction_command"):
            self._gripper_opening_fraction_command = {0: 1.0, 1: 1.0}
        self._gripper_opening_fraction_command[arm] = opening_fraction
        if opening:
            self._object_in_hand[arm] = None

        ramp_steps = 0
        if not repeated_full_open and max_steps > 1 and abs(opening_fraction - 0.5) > 1.0e-6:
            self._gripper_opening_fraction_command[arm] = 0.5
            self._action[:, self._term_slice(self.schema.gripper_term(arm_name), 1)] = 0.5
            self._step_once()
            ramp_steps = 1
            self._gripper_opening_fraction_command[arm] = opening_fraction
        self._action[:, self._term_slice(self.schema.gripper_term(arm_name), 1)] = 1.0 - opening_fraction
        open_confirmation_stable = repeated_full_open
        for step_index in range(max(0, int(max_steps) - ramp_steps)):
            self._step_once()
            if self._last_terminated or self._last_truncated:
                break
            if repeated_full_open:
                positions = self._gripper_joint_positions(arm)
                open_confirmation_stable = bool(
                    open_confirmation_stable
                    and positions.shape == (2,)
                    and np.all(np.isfinite(positions))
                    and np.all(positions >= 0.042)
                )
                if step_index >= 2 and open_confirmation_stable:
                    break

        positions = self._gripper_joint_positions(arm)
        detected_object = None if opening else self._detect_grasped_object(arm)
        self._object_in_hand[arm] = detected_object
        reached = bool(
            np.all(positions >= 0.042)
            if opening
            else detected_object is not None or np.all(positions <= 0.002)
        )
        return reached
    def check_object_in_hand(self, arm: int) -> bool:
        """Return contract-aligned held-object ownership state."""

        arm = validate_arm(arm)
        if not self._gripper_closed_command[arm]:
            self._object_in_hand[arm] = None
            return False
        retained = getattr(self, "_grasp_retention", {}).get(arm)
        if isinstance(retained, dict) and retained.get("object_name") is not None:
            self._object_in_hand[arm] = str(retained["object_name"])
            return True
        # Always read the current contact state; do not reuse a prior frame.
        detected_object = self._detect_grasped_object(arm)
        self._object_in_hand[arm] = detected_object
        return detected_object is not None

    @staticmethod
    def _resolved_scene_prim_path(path: Any) -> str:
        value = str(path)
        value = value.replace("{ENV_REGEX_NS}", "/World/envs/env_0")
        return value.replace("/World/envs/env_.*", "/World/envs/env_0")

    @staticmethod
    def _rigid_body_prim(stage: Any, path: str) -> Any:
        """Resolve a link/visual path to the nearest actual USD rigid body."""

        from pxr import UsdPhysics

        prim = stage.GetPrimAtPath(path)
        while prim and prim.IsValid():
            if prim.HasAPI(UsdPhysics.RigidBodyAPI):
                return prim
            prim = prim.GetParent()
        raise RuntimeError(f"no USD rigid body found at or above {path}")

    def release_grasp_retention(self, arm: int) -> bool:
        """Remove a previously verified physical hold without opening physics APIs.

        This is intentionally idempotent so reset and open_gripper can both use
        it safely, including after a partially failed Isaac episode.
        """

        arm = validate_arm(arm)
        if hasattr(self, "_grasp_retention_probe"):
            self._grasp_retention_probe[arm] = None
        record = getattr(self, "_grasp_retention", {}).get(arm)
        if not isinstance(record, dict):
            return False
        try:
            import omni.usd

            stage = omni.usd.get_context().get_stage()
            path = str(record["joint_path"])
            if stage is not None and stage.GetPrimAtPath(path).IsValid():
                stage.RemovePrim(path)
        finally:
            self._grasp_retention[arm] = None
            self._object_in_hand[arm] = None
        return True

    def prepare_grasp_retention(self, arm: int, object_name: str) -> None:
        """Record the measured object/TCP relation before the unassisted lift."""
        arm = validate_arm(arm)
        self._grasp_retention_probe[arm] = None
        if self._detect_grasped_object(arm) != object_name:
            return
        obj = self.env.scene.rigid_objects.get(object_name)
        if obj is None:
            return
        position = _to_numpy(obj.data.root_pos_w[0, :3]).astype(np.float64).copy()
        tcp = pose_matrix(*self.get_tcp_pose_world(arm))
        self._grasp_retention_probe[arm] = {
            "object_name": object_name,
            "position": position,
            "relative": (invert_transform(tcp) @ np.r_[position, 1.0])[:3],
        }

    def establish_grasp_retention(self, arm: int, object_name: str) -> dict[str, Any]:
        """Fix a *verified* lifted object to the TCP for deterministic transport.

        Callers must first establish target contact and a successful 10 cm
        lift.  This method independently rechecks both conditions it can
        observe (closed command and current target contact), so it cannot
        turn a missed grasp into an attachment.
        """

        arm = validate_arm(arm)
        if not self._gripper_closed_command.get(arm, False):
            raise RuntimeError("cannot retain an object while the gripper is open")
        detected = self._detect_grasped_object(arm)
        if detected is None or str(detected) != str(object_name):
            raise RuntimeError(
                "grasp retention requires contact with the requested object"
            )
        rigid_objects = getattr(self.env.scene, "rigid_objects", {})
        if detected not in rigid_objects:
            raise RuntimeError(f"retained rigid object is unavailable: {detected!r}")

        probe = self._grasp_retention_probe.get(arm)
        if not probe or probe["object_name"] != detected:
            raise RuntimeError("grasp retention requires a verified pre-lift contact sample")
        obj = rigid_objects[detected]
        position = _to_numpy(obj.data.root_pos_w[0, :3]).astype(np.float64)
        tcp = pose_matrix(*self.get_tcp_pose_world(arm))
        relative = (invert_transform(tcp) @ np.r_[position, 1.0])[:3]
        lift_m = float(position[2] - probe["position"][2])
        slip_m = float(np.linalg.norm(relative - probe["relative"]))
        # Require a clearly measured physical lift before enabling deterministic
        # transport retention.  Five centimetres still rules out an object left
        # on its support, while allowing curved objects (notably bowls) to settle
        # by as much as five centimetres relative to the TCP during the
        # unassisted lift.
        if lift_m < 0.05 or slip_m > 0.05:
            raise RuntimeError(
                f"grasp retention verification failed: object lift={lift_m:.4f}m, slip={slip_m:.4f}m"
            )
        import omni.usd
        from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics

        stage = omni.usd.get_context().get_stage()
        if stage is None:
            raise RuntimeError("USD stage is unavailable for grasp retention")
        tcp_visual_path = f"/World/envs/env_0/robot/Geometry/{TCP_LINK_NAMES[arm]}"
        object_path = self._resolved_scene_prim_path(
            rigid_objects[detected].cfg.prim_path
        )
        if not stage.GetPrimAtPath(tcp_visual_path).IsValid():
            raise RuntimeError(
                f"Lift2 TCP prim is unavailable: {tcp_visual_path}"
            )
        if not stage.GetPrimAtPath(object_path).IsValid():
            raise RuntimeError(f"retained object prim is unavailable: {object_path}")
        tcp_prim = self._rigid_body_prim(stage, tcp_visual_path)
        object_prim = self._rigid_body_prim(stage, object_path)
        tcp_path = str(tcp_prim.GetPath())
        object_path = str(object_prim.GetPath())

        # Fabric need not write live physics poses back into USD. Read both
        # bodies from the same live PhysX tensor state, including the actual
        # TCP rigid link rather than its URDF FK approximation. pose_matrix
        # consistently uses column vectors (unlike Gf's row-vector matrices).
        robot = self.env.scene["robot"]
        body_index = list(robot.body_names).index(tcp_prim.GetName())
        tcp_world = pose_matrix(
            _to_numpy(robot.data.body_pos_w[0, body_index]),
            _to_numpy(robot.data.body_quat_w[0, body_index]),
        )
        object_world = pose_matrix(position, _to_numpy(obj.data.root_quat_w[0]))
        joint_world = object_world.copy()
        local0_position, local0_quaternion = decompose_pose_matrix(
            invert_transform(tcp_world) @ joint_world
        )
        local1_position, local1_quaternion = decompose_pose_matrix(
            invert_transform(object_world) @ joint_world
        )

        self.release_grasp_retention(arm)
        joint_path = f"/World/envs/env_0/RoboLabGraspRetention_{self._arm_name(arm)}"
        if stage.GetPrimAtPath(joint_path).IsValid():
            stage.RemovePrim(joint_path)
        # Compose in a detached layer, then publish the complete joint in one
        # USD edit. Merely setting jointEnabled=False does not prevent the USD
        # physics parser from inspecting temporarily half-authored relations.
        joint_stage = Usd.Stage.CreateInMemory()
        joint = UsdPhysics.FixedJoint.Define(joint_stage, Sdf.Path(joint_path))
        joint.CreateExcludeFromArticulationAttr().Set(True)
        joint.CreateLocalPos0Attr().Set(Gf.Vec3f(*local0_position.tolist()))
        joint.CreateLocalRot0Attr().Set(
            Gf.Quatf(
                float(local0_quaternion[0]),
                Gf.Vec3f(*local0_quaternion[1:].tolist()),
            )
        )
        joint.CreateLocalPos1Attr().Set(Gf.Vec3f(*local1_position.tolist()))
        joint.CreateLocalRot1Attr().Set(
            Gf.Quatf(
                float(local1_quaternion[0]),
                Gf.Vec3f(*local1_quaternion[1:].tolist()),
            )
        )
        joint.CreateBody0Rel().SetTargets([Sdf.Path(tcp_path)])
        joint.CreateBody1Rel().SetTargets([Sdf.Path(object_path)])
        joint.CreateJointEnabledAttr().Set(True)
        Sdf.CopySpec(joint_stage.GetRootLayer(), joint_path,
                     stage.GetEditTarget().GetLayer(), joint_path)
        self._grasp_retention[arm] = {
            "object_name": str(detected),
            "joint_path": joint_path,
            "tcp_path": tcp_path,
            "object_path": object_path,
            "verified_object_lift_m": lift_m,
            "verified_object_slip_m": slip_m,
        }
        self._object_in_hand[arm] = str(detected)
        return dict(self._grasp_retention[arm])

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
        quaternion = _to_numpy(rigid_object.data.root_quat_w[0]).astype(np.float64)
        prim_path = self._resolved_scene_prim_path(rigid_object.cfg.prim_path)

        # Use the same scaled, rigid-local geometry as predicates and the
        # navigation payload. A BBox3d range alone omits its transform matrix;
        # it is neither a physical size nor a pose-centred attachment shape.
        # WorldState applies the live root pose to its cached local centroid.
        # Its single-env bbox is env-local; CuRobo attachment input is world.
        from robolab.core.world.world_state import get_world
        world = get_world(self.env)
        dimensions = np.asarray(world.get_dimensions(object_name), dtype=np.float64)
        _, centroid_env = world.get_bbox(object_name, env_id=0)
        position = np.asarray(centroid_env, dtype=np.float64) + _to_numpy(
            self.env.scene.env_origins[0]
        ).astype(np.float64)
        if (dimensions.shape != (3,) or not np.all(np.isfinite(dimensions))
                or np.any(dimensions <= 0.0) or position.shape != (3,)
                or not np.all(np.isfinite(position))):
            raise RuntimeError(
                f"Held object {object_name!r} has invalid shared OBB geometry"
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

    @_with_motion_camera_throttle
    def move_to_joint_positions(
        self,
        joints: np.ndarray,
        *,
        max_steps: int = 20,
        settle_steps: int = 10,
        tolerance: float = 0.005,
    ) -> bool:
        """Execute one complete 20-joint target in the public joint order.

        The first three values are measured wheel joints and the final four
        values are measured gripper joints.  Both groups remain fixed; joint4
        and either/both arms may be commanded together.  In particular, a
        complete target returned by lift-inclusive solve_ik must not turn a
        contact-deformed finger position into an implicit open command.
        """

        joints = np.asarray(joints, dtype=np.float64).reshape(len(FULL_JOINT_NAMES))
        if not np.all(np.isfinite(joints)):
            raise ValueError("Lift2 joint target contains NaN or infinity")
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
        lift_lower, lift_upper = self._kinematics.lift_limits
        requested_lift = float(joints[3])
        limit_roundoff_tolerance = 1.0e-6
        if not (
            lift_lower - limit_roundoff_tolerance
            <= requested_lift
            <= lift_upper + limit_roundoff_tolerance
        ):
            raise ValueError(
                f"joint4 target must be within [{lift_lower}, {lift_upper}] m, "
                f"got {requested_lift}"
            )
        # CuRobo stores limits in float32, so an exact modeled upper bound can
        # round to 0.4600000083.  Clamp only values already proven to be within
        # numerical tolerance; materially invalid public targets still raise.
        joints = joints.copy()
        joints[3] = np.clip(requested_lift, lift_lower, lift_upper)
        expected = joints.copy()
        expected_tensor = self._torch.as_tensor(
            expected, dtype=self._torch.float32, device=self.env.device
        )
        started = time.perf_counter()
        # Contact-heavy IsaacSim scenes can spend much longer wall time per
        # control step than empty-space motion. Scale the guard with the
        # caller's requested step budget so it cannot silently truncate a
        # long move after only a handful of steps.
        max_execution_s = max(30.0, 1.75 * float(max_steps))
        self._lift_target = float(joints[3])
        self._action[:, self._term_slice(self.schema.terms["lift"], 1)] = joints[3]
        for arm, joint_slice in ((0, slice(4, 10)), (1, slice(10, 16))):
            self._action[:, self._term_slice(self.schema.arm_term(self._arm_name(arm)), 6)] = self._torch.tensor(
                joints[joint_slice], dtype=self._torch.float32, device=self.env.device
            )
        # ``settle_steps`` is a final verification period, not an instruction
        # to inject that many extra simulation steps at regular intervals.
        # The old periodic use could almost double every direct IK execution.
        best_error = float("inf")
        last_progress_step = 0
        stall_window_steps = min(max_steps, max(20, 3 * int(settle_steps)))
        progress_epsilon = min(1.0e-4, tolerance * 0.1)
        status = "max_steps"
        for index in range(max_steps):
            if time.perf_counter() - started >= max_execution_s:
                status = "wall_clock_timeout"
                break
            self._step_once()
            measured_tensor = self._joint_positions_tensor(FULL_JOINT_NAMES)
            # Base wheel positions evolve with physics and are not a target of
            # this API. Grippers retain their dedicated command and are also
            # excluded from this joint4/arm convergence test.
            active_error_tensor = self._torch.max(
                self._torch.abs(measured_tensor[3:16] - expected_tensor[3:16])
            )
            active_error = float(active_error_tensor.item())
            if active_error <= tolerance:
                self._settle_robot(settle_steps)
                settled_tensor = self._joint_positions_tensor(FULL_JOINT_NAMES)
                final_error = float(
                    self._torch.max(
                        self._torch.abs(settled_tensor[3:16] - expected_tensor[3:16])
                    ).item()
                )
                reached = bool(final_error <= tolerance)
                status = "reached" if reached else "settle_tolerance_not_reached"
                self._last_joint_motion_diagnostics = {
                    "status": status,
                    "elapsed_s": time.perf_counter() - started,
                    "steps": index + 1,
                    "max_abs_error_rad": final_error,
                    "best_error_rad": min(best_error, final_error),
                    "max_steps": int(max_steps),
                    "settle_steps": int(settle_steps),
                    "tolerance_rad": float(tolerance),
                    "max_execution_s": float(max_execution_s),
                }
                return reached
            if active_error < best_error - progress_epsilon:
                best_error = active_error
                last_progress_step = index + 1
            elif index + 1 - last_progress_step >= stall_window_steps:
                status = "stalled"
                break
            if self._last_terminated or self._last_truncated:
                status = "environment_done"
                break
        final_tensor = self._joint_positions_tensor(FULL_JOINT_NAMES)
        final_error = float(
            self._torch.max(
                self._torch.abs(final_tensor[3:16] - expected_tensor[3:16])
            ).item()
        )
        reached = bool(final_error <= tolerance)
        if reached:
            status = "reached"
        self._last_joint_motion_diagnostics = {
            "status": status,
            "elapsed_s": time.perf_counter() - started,
            "steps": int(min(max_steps, index + 1 if max_steps else 0)),
            "max_abs_error_rad": final_error,
            "best_error_rad": float(best_error),
            "max_steps": int(max_steps),
            "settle_steps": int(settle_steps),
            "tolerance_rad": float(tolerance),
            "max_execution_s": float(max_execution_s),
        }
        return reached

    @_with_motion_camera_throttle
    def move_arm_to_joint_positions(
        self,
        arm: int,
        joints: np.ndarray,
        *,
        max_steps: int = 300,
        settle_steps: int = 10,
        tolerance: float = 0.005,
        max_execution_s: float = 45.0,
    ) -> bool:
        """Move exactly one arm without changing or judging unrelated joints."""

        arm = validate_arm(arm)
        target = np.asarray(joints, dtype=np.float64).reshape(6)
        if not np.all(np.isfinite(target)):
            raise ValueError("Lift2 arm target contains NaN or infinity")
        if max_steps <= 0:
            raise ValueError("max_steps must be positive")
        if settle_steps <= 0:
            raise ValueError("settle_steps must be positive")
        if tolerance <= 0.0:
            raise ValueError("tolerance must be positive")
        if max_execution_s <= 0.0:
            raise ValueError("max_execution_s must be positive")
        if self._action is None:
            self._action = self._make_hold_action()

        self._hold_fixed_lift()

        started = time.perf_counter()
        initial = self.get_arm_joint_positions(arm)
        target_tensor = self._torch.as_tensor(
            target, dtype=self._torch.float32, device=self.env.device
        )
        initial_error = float(np.max(np.abs(initial - target)))
        if initial_error <= tolerance:
            self._last_arm_motion_diagnostics = {
                "arm": arm,
                "outcome": "already_reached",
                "steps": 0,
                "elapsed_s": 0.0,
                "max_joint_error_rad": initial_error,
            }
            return True

        # A fixed 300-step timeout previously kept a rendered environment busy
        # for roughly two minutes.  Stop when a blocked servo makes no useful
        # progress, and retain a wall-clock ceiling for expensive render steps.
        stall_window_steps = max(20, 3 * int(settle_steps))
        progress_epsilon = min(1.0e-4, tolerance * 0.1)
        best_error = initial_error
        last_progress_step = 0
        final_settle_done = False
        outcome = "max_steps"
        executed_steps = 0

        for step_index in range(max_steps):
            if time.perf_counter() - started >= max_execution_s:
                outcome = "wall_clock_timeout"
                break
            arm_name = self._arm_name(arm)
            arm_action_slice = self._term_slice(self.schema.arm_term(arm_name), 6)
            self._action[:, arm_action_slice] = target_tensor
            self._step_once()
            executed_steps += 1
            arm_names = ARM_JOINT_NAMES[arm]
            measured_tensor = self._joint_positions_tensor(arm_names)
            error = float(self._torch.max(self._torch.abs(measured_tensor - target_tensor)).item())

            if error <= tolerance:
                if not final_settle_done:
                    self._settle_robot(settle_steps)
                    executed_steps += settle_steps
                    final_settle_done = True
                    measured_tensor = self._joint_positions_tensor(arm_names)
                    error = float(
                        self._torch.max(
                            self._torch.abs(measured_tensor - target_tensor)
                        ).item()
                    )
                if error <= tolerance:
                    outcome = "reached"
                    break

            if error < best_error - progress_epsilon:
                best_error = error
                last_progress_step = step_index + 1
            elif step_index + 1 - last_progress_step >= stall_window_steps:
                outcome = "stalled"
                break
            if self._last_terminated or self._last_truncated:
                outcome = "environment_done"
                break

        final = self.get_arm_joint_positions(arm)
        final_error = float(np.max(np.abs(final - target)))
        reached = final_error <= tolerance
        if reached and outcome not in {"already_reached", "reached"}:
            outcome = "reached"
        self._last_arm_motion_diagnostics = {
            "arm": arm,
            "outcome": outcome,
            "steps": executed_steps,
            "elapsed_s": time.perf_counter() - started,
            "initial_max_joint_error_rad": initial_error,
            "max_joint_error_rad": final_error,
            "target_rad": target.tolist(),
            "final_rad": final.tolist(),
        }
        return bool(reached)

    @_with_motion_camera_throttle
    def execute_active_joint_trajectory(
        self,
        positions: np.ndarray,
        joint_names: tuple[str, ...],
        *,
        tolerance: float = 0.01,
        waypoint_hold_steps: int = 1,
        final_settle_steps: int = 10,
        max_execution_s: float = 40.0,
        max_waypoints: int = 24,
    ) -> bool:
        """Execute a private CuRobo trajectory without changing public APIs.

        CuRobo waypoints are position targets, not instantaneous state writes.
        Stream the collision-checked trajectory at the simulator control rate
        and reserve convergence waiting for the terminal target.  Waiting up
        to eight extra physics/render steps at every dense intermediate point
        made free-space motions take tens of seconds without improving their
        final Cartesian accuracy.  The bounded waypoint cap preserves the
        path while keeping execution usable by long-horizon agent programs.
        """

        trajectory = np.asarray(positions, dtype=np.float64)
        expected_names = (
            "joint4",
            *ARM_JOINT_NAMES[0],
            *ARM_JOINT_NAMES[1],
        )
        if tuple(joint_names) != expected_names:
            raise ValueError(
                f"CuRobo trajectory joints must be {expected_names}, got {joint_names}"
            )
        if trajectory.ndim != 2 or trajectory.shape[1] != len(expected_names):
            raise ValueError(
                f"CuRobo trajectory must have shape (N, 13), got {trajectory.shape}"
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
        original_waypoint_count = int(len(trajectory))
        if len(trajectory) > max_waypoints:
            indices = np.linspace(0, len(trajectory) - 1, max_waypoints, dtype=np.int64)
            trajectory = trajectory[indices]
        trajectory_tensor = self._torch.as_tensor(
            trajectory, dtype=self._torch.float32, device=self.env.device
        )
        started = time.perf_counter()
        held_state = getattr(self, "_object_in_hand", {})
        held_at_start = (
            (held_state.get(0), held_state.get(1))
            if isinstance(held_state, dict)
            else tuple(held_state)
        )
        contact_samples: list[dict[str, Any]] = []
        executed_waypoint_count = 0

        def finish(success: bool, outcome: str) -> bool:
            measured_tensor = self._joint_positions_tensor(expected_names)
            active = measured_tensor.detach().cpu().numpy().astype(np.float64)
            self.last_active_joint_trajectory_diagnostics = {
                "success": bool(success),
                "outcome": outcome,
                "elapsed_s": time.perf_counter() - started,
                "original_waypoint_count": original_waypoint_count,
                "commanded_waypoint_count": int(len(trajectory)),
                "waypoint_count": int(len(trajectory)),
                "executed_waypoint_count": int(executed_waypoint_count),
                "terminal_max_joint_error_rad": float(
                    np.max(np.abs(active - trajectory[-1]))
                ),
                "terminal_tolerance_rad": float(tolerance),
                "held_objects_at_start": list(held_at_start),
                "contact_samples": contact_samples,
            }
            return bool(success)

        def sample_held_objects(waypoint_index: int) -> None:
            rigid_objects = getattr(getattr(self.env, "scene", None), "rigid_objects", {})
            for arm, expected_name in enumerate(held_at_start):
                if expected_name is None:
                    continue
                snapshot = self.get_gripper_diagnostic_snapshot(arm)
                observed_name = snapshot["tracked_object_in_hand"]
                rigid_object = rigid_objects.get(expected_name)
                root_position = None
                root_linear_velocity = None
                mass_kg = None
                if rigid_object is not None:
                    root_position = _to_numpy(
                        rigid_object.data.root_pos_w[0, :3]
                    ).astype(np.float64).tolist()
                    root_velocity_data = getattr(
                        rigid_object.data, "root_lin_vel_w", None
                    )
                    if root_velocity_data is not None:
                        root_linear_velocity = _to_numpy(
                            root_velocity_data[0, :3]
                        ).astype(np.float64).tolist()
                    physx_view = getattr(rigid_object, "root_physx_view", None)
                    if physx_view is not None:
                        mass_kg = float(
                            _to_numpy(physx_view.get_masses()).reshape(-1)[0]
                        )
                contact_samples.append(
                    {
                        "waypoint_index": int(waypoint_index),
                        "arm": arm,
                        "expected_object": expected_name,
                        "observed_object": observed_name,
                        "bilateral_contact": expected_name in snapshot["bilateral_contact_objects"],
                        "target_contact": observed_name == expected_name,
                        "object_root_position_world_m": root_position,
                        "object_root_linear_velocity_world_m_s": root_linear_velocity,
                        "object_mass_kg": mass_kg,
                    }
                )

        if self._action is None:
            self._action = self._make_hold_action()
        for waypoint_index, waypoint in enumerate(trajectory):
            if time.perf_counter() - started > max_execution_s:
                return finish(False, "wall_clock_timeout_before_waypoint")
            waypoint_tensor = trajectory_tensor[waypoint_index]
            self._lift_target = float(waypoint_tensor[0].item())
            self._action[:, self._term_slice(self.schema.terms["lift"], 1)] = waypoint_tensor[0]
            self._action[:, self._term_slice(self.schema.arm_term("left"), 6)] = (
                waypoint_tensor[1:7]
            )
            self._action[:, self._term_slice(self.schema.arm_term("right"), 6)] = (
                waypoint_tensor[7:13]
            )
            for _ in range(waypoint_hold_steps):
                self._step_once()
                if self._last_terminated or self._last_truncated:
                    return finish(False, "environment_terminated_during_waypoint")
            executed_waypoint_count = waypoint_index + 1
            if waypoint_index % 20 == 0 or waypoint_index == len(trajectory) - 1:
                if self._contact_trace_enabled():
                    sample_held_objects(waypoint_index)
                measured_tensor = self._joint_positions_tensor(expected_names)
                error = float(
                    self._torch.max(
                        self._torch.abs(measured_tensor - waypoint_tensor)
                    ).item()
                )
                print(
                    f"[Lift2Trajectory] waypoint={waypoint_index + 1}/{len(trajectory)} "
                    f"elapsed={time.perf_counter() - started:.1f}s max_joint_error={error:.4f}",
                    flush=True,
                )
            if time.perf_counter() - started > max_execution_s:
                return finish(False, "wall_clock_timeout_after_waypoint")
        for _ in range(final_settle_steps):
            if time.perf_counter() - started > max_execution_s:
                return finish(False, "wall_clock_timeout_during_final_settle")
            self._step_once()
            if self._last_terminated or self._last_truncated:
                return finish(False, "environment_terminated_during_final_settle")
        reached_tensor = self._joint_positions_tensor(expected_names)
        success = bool(
            self._torch.max(
                self._torch.abs(reached_tensor - trajectory_tensor[-1])
            ).item()
            <= tolerance
        )
        return finish(
            success,
            "success" if success else "terminal_tolerance_not_reached",
        )

    @_with_motion_camera_throttle
    def move_lift(
        self,
        target_position: float,
        *,
        max_steps: int = 240,
        tolerance: float = 0.01,
        max_target_step_m: float | None = None,
    ) -> bool:
        """Move joint4, which raises or lowers the complete dual-arm platform."""

        target = float(target_position)
        if not np.isfinite(target):
            raise ValueError("Lift target must be finite")
        if max_steps <= 0:
            raise ValueError("max_steps must be positive")
        if max_target_step_m is not None and max_target_step_m <= 0.0:
            raise ValueError("max_target_step_m must be positive when provided")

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
        executed_steps = 0
        start = float(self.get_joint_positions()[3])
        held_state = getattr(self, "_object_in_hand", {})
        held_at_start = (
            (held_state.get(0), held_state.get(1))
            if isinstance(held_state, dict)
            else tuple(held_state)
        )
        contact_samples: list[dict[str, Any]] = []

        def sample_lift_contact(step_index: int) -> None:
            rigid_objects = getattr(
                getattr(self.env, "scene", None), "rigid_objects", {}
            )
            for arm, expected_name in enumerate(held_at_start):
                if expected_name is None:
                    continue
                snapshot = self.get_gripper_diagnostic_snapshot(arm)
                observed_name = snapshot["tracked_object_in_hand"]
                rigid_object = rigid_objects.get(expected_name)
                root_position = None
                root_linear_velocity = None
                mass_kg = None
                if rigid_object is not None:
                    root_position = _to_numpy(
                        rigid_object.data.root_pos_w[0, :3]
                    ).astype(np.float64).tolist()
                    root_velocity_data = getattr(
                        rigid_object.data, "root_lin_vel_w", None
                    )
                    if root_velocity_data is not None:
                        root_linear_velocity = _to_numpy(
                            root_velocity_data[0, :3]
                        ).astype(np.float64).tolist()
                    physx_view = getattr(rigid_object, "root_physx_view", None)
                    if physx_view is not None:
                        mass_kg = float(
                            _to_numpy(physx_view.get_masses()).reshape(-1)[0]
                        )
                contact_samples.append(
                    {
                        "step_index": int(step_index),
                        "arm": arm,
                        "expected_object": expected_name,
                        "observed_object": observed_name,
                        "bilateral_contact": expected_name in snapshot["bilateral_contact_objects"],
                        "target_contact": observed_name == expected_name,
                        "object_root_position_world_m": root_position,
                        "object_root_linear_velocity_world_m_s": root_linear_velocity,
                        "object_mass_kg": mass_kg,
                    }
                )

        def finish_lift(success: bool) -> bool:
            # Keep diagnostics on the same public state path used by the
            # convergence loop above.  Besides avoiding a second articulation
            # read, this preserves compatibility with lightweight runtimes
            # that implement the public 20-joint API without exposing
            # IsaacLab's private ``robot.data.joint_pos`` tensor.
            final_position = float(self.get_joint_positions()[3])
            commanded_target = None
            if self._action is not None:
                commanded_target = float(
                    self._action[
                        0, self._term_slice(self.schema.terms["lift"], 1)
                    ].item()
                )
            self.last_lift_diagnostics = {
                "success": bool(success),
                "start_joint4_m": start,
                "target_joint4_m": target,
                "final_joint4_m": final_position,
                "commanded_joint4_m": commanded_target,
                "executed_steps": executed_steps,
                "held_objects_at_start": list(held_at_start),
                "contact_samples": contact_samples,
            }
            return bool(success)

        if max_target_step_m is not None:
            ramp_steps = max(
                1, int(np.ceil(abs(target - start) / float(max_target_step_m)))
            )
            if ramp_steps >= max_steps:
                raise ValueError(
                    "max_steps is too small for the requested lift target ramp"
                )
            for step_index in range(1, ramp_steps + 1):
                intermediate = start + (target - start) * (step_index / ramp_steps)
                self._lift_target = intermediate
                self._action[:, self._term_slice(self.schema.terms["lift"], 1)] = (
                    intermediate
                )
                self._step_once()
                executed_steps += 1
                if step_index == 1 or step_index % 10 == 0 or step_index == ramp_steps:
                    if self._contact_trace_enabled():
                        sample_lift_contact(step_index)
                if self._last_terminated or self._last_truncated:
                    return finish_lift(False)
        self._lift_target = target
        self._action[:, self._term_slice(self.schema.terms["lift"], 1)] = target
        for _ in range(max_steps - executed_steps):
            self._step_once()
            executed_steps += 1
            if abs(float(self.get_joint_positions()[3]) - target) <= tolerance:
                return finish_lift(True)
            if self._last_terminated or self._last_truncated:
                break
        return finish_lift(
            abs(float(self.get_joint_positions()[3]) - target) <= tolerance
        )

    def _navigation_carried_rigid_names(self):
        from robolab.core.navigation.agent_tool.payload import carried_rigid_names, jointed_rigid_names
        names = carried_rigid_names(self)
        if not names:
            return ()
        jointed = getattr(self, '_navigation_jointed_rigid_names', None)
        if jointed is None:
            from robolab.core.world.world_state import get_world
            world = get_world(self.env)
            prims = {name: world._get_prim(name, env_id=0)
                for name in self.env.scene.rigid_objects}
            jointed = jointed_rigid_names(prims)
            self._navigation_jointed_rigid_names = jointed
        return tuple(name for name in names if name not in jointed)

    def _navigation_free_prop_filter(self):
        """Registered free manipulation bodies, independent of grasp state.

        Static receiving furniture is not in the contact-object registry.
        Doors/drawers are registered too, so exclude joint-constrained bodies
        from this filter before matching their entire mesh subtrees.
        """
        scene = getattr(getattr(self, 'env', None), 'scene', None)
        registry = getattr(scene, 'rigid_objects', {})
        candidates = set(getattr(getattr(self, 'env_cfg', None),
                                 'contact_object_list', None) or ()) & set(registry)
        candidates.discard('table')
        if not candidates:
            return (), ()
        from robolab.core.world.world_state import get_world
        from robolab.core.navigation.agent_tool.payload import jointed_rigid_names
        world = get_world(self.env)
        jointed = getattr(self, '_navigation_jointed_rigid_names', None)
        if jointed is None:
            jointed = jointed_rigid_names({name: world._get_prim(name, env_id=0)
                                          for name in registry})
            self._navigation_jointed_rigid_names = jointed
        names = tuple(sorted(candidates - jointed))
        paths = tuple(str(world._get_prim(name, env_id=0).GetPath()) for name in names)
        return names, paths

    def _navigation_payload_snapshot(self):
        """Contact identity for retention monitoring, never a planar obstacle.

        Free props are absent from navigation occupancy even after release.
        Physical contacts remain simulated; this snapshot exposes no truth API.
        """
        names = self._navigation_carried_rigid_names()
        return dict(revision=(getattr(self, '_sim_step_count', None), names),
                    names=names, prim_paths=(), polygons=(), signature=(names,))

    def _agent_navigation_map(self):
        """Reuse static geometry and refresh movable obstacles before planning."""

        payload = self._navigation_payload_snapshot()
        excluded_names, excluded_paths = self._navigation_free_prop_filter()
        revision = (getattr(self, '_sim_step_count', None), payload['signature'])
        if (self._agent_navigation_grid is not None and (
                not (self.dynamic_object_names or self.dynamic_object_prim_paths)
                or (revision is not None and revision == getattr(
                    self, '_agent_navigation_map_revision', None)))):
            # Docking checks many candidate poses without advancing physics.
            # Refresh once for that live state, not once per candidate pose.
            return self._agent_navigation_grid, self._agent_navigation_records, True
        if self._agent_navigation_map_error is not None:
            raise RuntimeError(self._agent_navigation_map_error)

        from robolab.core.navigation.agent_tool.runtime_map import (
            RuntimeNavigationMapConfig,
            RuntimeNavigationStaticLayer,
            build_runtime_navigation_map,
        )

        if getattr(self, '_agent_navigation_static_layer', None) is None:
            self._agent_navigation_static_layer = RuntimeNavigationStaticLayer()
        try:
            grid, records = build_runtime_navigation_map(
                self.env,
                env_id=0,
                config=RuntimeNavigationMapConfig(
                    resolution=NAVIGATION_GRID_RESOLUTION,
                    robot_footprint_radius=0.0,
                    safety_margin=0.0,
                    persistent_cache_dir=os.environ.get(
                        "LYT_NAVIGATION_MAP_CACHE_DIR",
                        "/data-training/lyt/outputs/navigation_cache",
                    ),
                    static_seed_cache_dir=os.environ.get('LYT_NAVIGATION_MAP_CACHE_SEED_DIR'),
                    dynamic_object_names=self.dynamic_object_names,
                    dynamic_object_prim_paths=self.dynamic_object_prim_paths,
                    excluded_object_names=excluded_names,
                    excluded_object_prim_paths=excluded_paths,
                ),
                scene=self.scene_usd or str(getattr(_LAUNCH_CONFIG, "env_cfg_type", "<runtime>")),
                static_layer=self._agent_navigation_static_layer,
                carried_object_names=payload['names'],
                carried_object_prim_paths=payload['prim_paths'],
            )
        except Exception as exc:
            self._agent_navigation_map_error = (
                f"{type(exc).__name__}: {exc}"
            )
            raise
        previous = self._agent_navigation_grid
        payload_changed = getattr(self, '_agent_navigation_map_payload_signature', None) != payload['signature']
        if previous is not None and (payload_changed or (
            not np.array_equal(previous.occupied, grid.occupied)
            or not np.array_equal(previous.inflated, grid.inflated)
        )):
            # A route prepared before a door/drawer moved cannot certify the
            # new occupancy. Unchanged grids keep the usual plan reuse.
            self._prepared_navigation_plan = None
        self._agent_navigation_grid = grid
        self._agent_navigation_records = records
        self._agent_navigation_map_revision = revision
        self._agent_navigation_map_payload_signature = payload['signature']
        cache_value = grid.metadata.get("navigation_cache")
        self._navigation_cache_metadata = (
            dict(cache_value) if isinstance(cache_value, dict) else None
        )
        cache_metadata = grid.metadata.get("navigation_cache")
        disk_hit = isinstance(cache_metadata, dict) and cache_metadata.get("status") == "hit"
        return grid, records, bool(disk_hit)

    def _agent_navigation_footprint(self, joint_positions=None, *, body_only=False, include_payload=None):
        """Build or reuse the Lift2 self-model footprint for one Tool call."""

        from robolab.core.navigation.agent_tool.footprint import Lift2FootprintModel

        joints = np.asarray(
            self.get_joint_positions() if joint_positions is None else joint_positions,
            dtype=np.float64,
        ).reshape(len(FULL_JOINT_NAMES))
        # Compatibility argument is intentionally ignored: manipulation props
        # never enlarge the navigation footprint, in either robot scope.
        cache_key = (bool(body_only), *np.round(joints, decimals=8).tolist())
        if (
            self._agent_navigation_footprint_cache is not None
            and cache_key == self._agent_navigation_footprint_cache_key
        ):
            return self._agent_navigation_footprint_cache
        if self._agent_navigation_footprint_model is None:
            self._agent_navigation_footprint_model = Lift2FootprintModel(
                check_execution=self._check_execution,
            )
        footprint = (
            self._agent_navigation_footprint_model.build_body(joints)
            if body_only
            else self._agent_navigation_footprint_model.build(joints)
        )
        self._agent_navigation_footprint_cache_key = cache_key
        self._agent_navigation_footprint_cache = footprint
        return footprint

    def _agent_navigation_origin(self) -> np.ndarray:
        origin = self.env.scene.env_origins[0]
        return _to_numpy(origin).astype(np.float64, copy=False)[:2]

    def navigation_pose_is_free(
        self,
        pose_xyyaw_world,
        *,
        joint_positions=None,
        footprint_scope: str = "full",
    ) -> bool:
        """Use the navigator grid/footprint with one-cell docking clearance."""

        pose = np.asarray(pose_xyyaw_world, dtype=np.float64).reshape(3)
        if not np.all(np.isfinite(pose)):
            raise ValueError("Navigation pose must contain finite x, y and yaw")
        grid, _, _ = self._agent_navigation_map()
        if footprint_scope not in {"full", "body"}:
            raise ValueError("footprint_scope must be 'full' or 'body'")
        footprint = self._agent_navigation_footprint(
            joint_positions, body_only=footprint_scope == "body", include_payload=True
        )
        local_pose = (
            float(pose[0] - self._agent_navigation_origin()[0]),
            float(pose[1] - self._agent_navigation_origin()[1]),
            float(pose[2]),
        )
        # A pose exactly tangent to an occupied cell can flip classification
        # after tiny controller/joint settling differences between the two
        # Tool calls.  Require one grid cell of translational clearance and a
        # half-bin yaw clearance.  This is still the navigator's exact map and
        # footprint, and costs only ten collision-mask lookups per candidate.
        margin = float(grid.resolution)
        yaw_margin = math.pi / 36.0
        checks = (
            local_pose,
            (local_pose[0] + margin, local_pose[1], local_pose[2]),
            (local_pose[0] - margin, local_pose[1], local_pose[2]),
            (local_pose[0], local_pose[1] + margin, local_pose[2]),
            (local_pose[0], local_pose[1] - margin, local_pose[2]),
            (local_pose[0], local_pose[1], local_pose[2] + yaw_margin),
            (local_pose[0], local_pose[1], local_pose[2] - yaw_margin),
        )
        return all(
            grid.in_bounds(grid.world_to_grid(check[:2], clamp=False))
            and not footprint.collides(grid, check)
            for check in checks
        )

    def navigation_pose_is_reachable(
        self,
        pose_xyyaw_world,
        *,
        joint_positions=None,
        footprint_scope: str = "full",
        yaw_bins: int = 36,
    ) -> bool:
        """Validate a proposed docking pose with the actual SE(2) planner."""

        self._check_execution()

        from robolab.core.navigation.agent_tool.se2_planner import (
            FootprintPlanningConfig,
            plan_footprint_path,
        )

        pose = np.asarray(pose_xyyaw_world, dtype=np.float64).reshape(3)
        if not self.navigation_pose_is_free(
            pose,
            joint_positions=joint_positions,
            footprint_scope=footprint_scope,
        ):
            return False
        grid, _, _ = self._agent_navigation_map()
        footprint = self._agent_navigation_footprint(
            joint_positions, body_only=footprint_scope == "body", include_payload=True
        )
        origin_xy = self._agent_navigation_origin()
        start_position_world, _, start_yaw = self.get_base_pose_world()
        start = (
            float(start_position_world[0] - origin_xy[0]),
            float(start_position_world[1] - origin_xy[1]),
            float(start_yaw),
        )
        goal = (
            float(pose[0] - origin_xy[0]),
            float(pose[1] - origin_xy[1]),
            float(pose[2]),
        )
        try:
            planned = plan_footprint_path(
                grid,
                footprint,
                start,
                goal,
                FootprintPlanningConfig(
                    yaw_bins=int(yaw_bins),
                    allow_diagonal=True,
                    prevent_corner_cutting=True,
                    allow_start_overlap_escape=True,
                ),
                check_execution=self._check_execution,
            )
        except ValueError:
            return False
        self._prepared_navigation_plan = {
            "goal_world": pose.copy(),
            "start_world": np.array(
                [start_position_world[0], start_position_world[1], start_yaw],
                dtype=np.float64,
            ),
            "joint_positions": np.asarray(
                self.get_joint_positions()
                if joint_positions is None
                else joint_positions,
                dtype=np.float64,
            ).reshape(20).copy(),
            "footprint_scope": footprint_scope,
            "payload_signature": self._navigation_payload_snapshot()['signature'],
            "payload_included": False,
            "planned": planned,
        }
        return True

    def get_room_context(self) -> dict[str, Any]:
        """Return the semantic room and the navigator's exact occupancy map."""

        from robolab.core.navigation.agent_tool.room_graph import (
            classify_room,
            load_room_config,
            world_destinations,
        )

        config = load_room_config()
        grid, _, cache_hit = self._agent_navigation_map()
        origin_xy = self._agent_navigation_origin()
        position, _, yaw = self.get_base_pose_world()
        local_xy = np.asarray(position[:2], dtype=np.float64) - origin_xy
        current_room = classify_room(local_xy, config)
        output_path = self.public_output_dir() / "room_navigation" / "current_room_map.png"
        destinations = world_destinations(config, origin_xy)
        overlays = [{
            "xy": local_xy.tolist(),
            "yaw": float(yaw),
            "color": (220, 35, 35),
            "label": f"robot ({current_room or 'outside'})",
        }]
        colors = {
            "kitchen": (230, 125, 20),
            "living_room": (40, 130, 220),
            "dining_room": (40, 165, 85),
            "bedroom": (145, 75, 190),
        }
        seen_xy: dict[tuple[float, float], int] = {}
        for room_name, room in config["rooms"].items():
            for point_name, pose in room["points"].items():
                xy_key = (round(float(pose[0]), 4), round(float(pose[1]), 4))
                overlap_index = seen_xy.get(xy_key, 0)
                seen_xy[xy_key] = overlap_index + 1
                overlays.append({
                    "xy": pose[:2],
                    "yaw": float(pose[2]),
                    "color": colors[room_name],
                    "label": f"{room_name}.{point_name}",
                    "label_offset": (8, -8 - 16 * overlap_index),
                })
        grid.render_debug(output_path, overlay_points=overlays)
        return {
            "success": True,
            "current_room": current_room,
            "base_pose_world_xyyaw": [float(position[0]), float(position[1]), float(yaw)],
            "map_image": str(output_path),
            "map_resolution_m": float(grid.resolution),
            "map_origin_world_xy": (np.asarray(grid.origin_xy) + origin_xy).tolist(),
            "map_size_xy": list(grid.size_xy),
            "destinations_world_xyyaw": destinations,
            "rooms": list(config["rooms"]),
            "map_cache_hit": bool(cache_hit),
        }

    def get_room_navigation_route(self, destination: str) -> dict[str, Any]:
        """Plan, cache, and visualize a footprint-safe route to a fixed point."""

        from robolab.core.navigation.agent_tool.room_graph import (
            classify_room,
            load_room_config,
            normalize_destination,
        )

        config = load_room_config()
        room_name, point_name = normalize_destination(destination, config)
        origin_xy = self._agent_navigation_origin()
        goal = np.asarray(config["rooms"][room_name]["points"][point_name], dtype=np.float64)
        goal[:2] += origin_xy
        start_position, _, start_yaw = self.get_base_pose_world()
        goal_is_free = self.navigation_pose_is_free(goal, footprint_scope="body")
        reachable = bool(
            goal_is_free
            and self.navigation_pose_is_reachable(
                goal,
                footprint_scope="body",
                # These are coarse room-transfer/observation routes rather
                # than close manipulation docks.  A 45-degree lattice keeps
                # the exact continuous footprint sweep while avoiding the 36-bin state
                # explosion on long routes across the apartment.
                yaw_bins=8,
            )
        )
        if not reachable:
            current_local = np.asarray(start_position[:2], dtype=np.float64) - origin_xy
            return {
                "success": False,
                "destination": f"{room_name}.{point_name}",
                "source_room": classify_room(current_local, config),
                "destination_room": room_name,
                "goal_pose_world_xyyaw": goal.tolist(),
                "goal_pose_collision_free": bool(goal_is_free),
                "failure_code": (
                    "FIXED_ROOM_DESTINATION_IN_COLLISION"
                    if not goal_is_free
                    else "NO_COLLISION_FREE_ROOM_ROUTE"
                ),
            }
        prepared = self._prepared_navigation_plan
        planned = prepared["planned"]
        waypoints_world = [
            [float(x + origin_xy[0]), float(y + origin_xy[1]), float(yaw)]
            for x, y, yaw in planned.waypoints_xyyaw
        ]
        route_key = json.dumps({
            "start": prepared["start_world"].tolist(),
            "goal": goal.tolist(),
            "destination": f"{room_name}.{point_name}",
        }, sort_keys=True).encode("utf-8")
        route_id = hashlib.sha256(route_key).hexdigest()[:16]
        grid, _, _ = self._agent_navigation_map()
        route_image = self.public_output_dir() / "room_navigation" / f"route_{route_id}.png"
        stride = max(1, len(planned.path_xy) // 120)
        overlays = [
            {"xy": xy, "color": (35, 105, 220), "label": None}
            for xy in planned.path_xy[::stride]
        ]
        overlays.extend((
            {"xy": planned.path_xy[0], "color": (25, 165, 80), "label": "start"},
            {"xy": planned.path_xy[-1], "color": (220, 45, 45), "label": f"{room_name}.{point_name}"},
        ))
        grid.render_debug(route_image, overlay_points=overlays)
        current_local = np.asarray(start_position[:2], dtype=np.float64) - origin_xy
        return {
            "success": True,
            "route_id": route_id,
            "destination": f"{room_name}.{point_name}",
            "source_room": classify_room(current_local, config),
            "destination_room": room_name,
            "goal_pose_world_xyyaw": goal.tolist(),
            "waypoints_world_xyyaw": waypoints_world,
            "path_length_m": float(planned.length),
            "route_image": str(route_image),
            "map_resolution_m": float(grid.resolution),
            "footprint_scope": "body",
            "footprint_joint_positions": prepared["joint_positions"].tolist(),
            "planner_yaw_bins": 8,
            "planner": "same_2cm_se2_footprint_planner_as_navigate_to_pose",
        }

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
        if (
            "No free start cell" in message
            or "Start cell is not free" in message
            or "Start footprint overlaps" in message
        ):
            return "start_not_free"
        if (
            "No free goal cell" in message
            or "Goal cell is not free" in message
            or "Goal footprint overlaps" in message
        ):
            return "goal_not_free"
        if "No path found" in message or "No footprint-safe path found" in message:
            return "no_path"
        if "footprint sweep overlaps" in message:
            return "sweep_in_collision"
        return "planning_error"

    @staticmethod
    def _navigation_failure_code(reason: str | None) -> str | None:
        return {
            "map_build_failed": "MAP_BUILD_FAILED",
            "footprint_build_failed": "FOOTPRINT_BUILD_FAILED",
            "start_out_of_map": "START_OUT_OF_MAP",
            "goal_out_of_map": "GOAL_OUT_OF_MAP",
            "start_not_free": "START_IN_COLLISION",
            "goal_not_free": "GOAL_IN_COLLISION",
            "no_path": "NO_COLLISION_FREE_PATH",
            "sweep_in_collision": "PATH_SWEEP_IN_COLLISION",
            "planning_error": "NAVIGATION_PLANNING_FAILED",
            "execution_error": "NAVIGATION_EXECUTION_FAILED",
            "environment_terminated": "NAVIGATION_EXECUTION_FAILED",
            "environment_truncated": "NAVIGATION_EXECUTION_FAILED",
            "execution_timeout": "NAVIGATION_EXECUTION_FAILED",
            "stop_confirmation_timeout": "NAVIGATION_STOP_CONFIRMATION_FAILED",
            "payload_contact_lost": "PAYLOAD_CONTACT_LOST",
        }.get(reason)

    @staticmethod
    def _navigation_debug_font(size: int):
        try:
            return ImageFont.truetype("DejaVuSans.ttf", size=size)
        except OSError:
            return ImageFont.load_default()

    @staticmethod
    def _navigation_debug_canvas(grid, *, panel_width: int = 820):
        pixels = np.full((grid.height, grid.width, 3), 255, dtype=np.uint8)
        if grid.inflated is not None:
            pixels[grid.inflated] = (185, 185, 185)
        pixels[grid.occupied] = (20, 20, 20)
        if grid.ignored is not None:
            pixels[grid.ignored & ~grid.occupied] = (220, 190, 120)
        pixels = np.flipud(pixels)
        scale = max(1, int(math.floor(2200 / max(grid.width, grid.height))))
        map_image = Image.fromarray(pixels, mode="RGB")
        if scale > 1:
            map_image = map_image.resize(
                (grid.width * scale, grid.height * scale),
                resample=Image.Resampling.NEAREST,
            )
        canvas = Image.new(
            "RGB",
            (map_image.width + panel_width, max(map_image.height, 900)),
            "white",
        )
        canvas.paste(map_image, (0, 0))
        return canvas, ImageDraw.Draw(canvas), scale, map_image.width

    @staticmethod
    def _navigation_debug_point(grid, scale: int, xy):
        row, col = grid.world_to_grid(xy, clamp=True)
        return (col + 0.5) * scale, (grid.height - row - 0.5) * scale

    @classmethod
    def _draw_navigation_pose_marker(
        cls,
        draw,
        grid,
        scale: int,
        pose,
        *,
        color,
        label: str,
    ) -> None:
        pose = np.asarray(pose, dtype=np.float64).reshape(3)
        x, y = cls._navigation_debug_point(grid, scale, pose[:2])
        radius = max(7, scale * 3)
        arrow_length = max(24, scale * 10)
        end = (
            x + arrow_length * math.cos(float(pose[2])),
            y - arrow_length * math.sin(float(pose[2])),
        )
        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius),
            fill=color,
            outline=(255, 255, 255),
            width=max(1, scale),
        )
        draw.line((x, y, end[0], end[1]), fill=color, width=max(3, scale * 2))
        draw.text(
            (x + radius + 3, y - radius - 3),
            label,
            fill=color,
            font=cls._navigation_debug_font(18),
            stroke_width=2,
            stroke_fill=(255, 255, 255),
        )

    def save_navigation_call_overview(
        self,
        path,
        *,
        requested_goal_pose,
        candidate_waypoints,
        candidate_attempts,
        final_pose,
        debug_call_number: int,
    ):
        """Save one non-overwriting map with all candidates and planned paths."""

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        requested = np.asarray(requested_goal_pose, dtype=np.float64).reshape(3)
        candidates = np.asarray(candidate_waypoints, dtype=np.float64).reshape(-1, 3)
        attempts = list(candidate_attempts)
        try:
            grid, _, _ = self._agent_navigation_map()
            origin_xy = self._agent_navigation_origin()
        except Exception as exc:
            image = Image.new("RGB", (1500, 900), "white")
            draw = ImageDraw.Draw(image)
            font = self._navigation_debug_font(24)
            draw.text(
                (30, 30),
                f"navigate_to_pose call {debug_call_number:03d}\n"
                f"Map unavailable: {type(exc).__name__}: {exc}",
                fill=(180, 30, 30),
                font=font,
            )
            y = 130
            for index, candidate in enumerate(candidates, start=1):
                draw.text(
                    (30, y),
                    f"C{index}: x={candidate[0]:.6f}  y={candidate[1]:.6f}  "
                    f"yaw={candidate[2]:.6f} rad",
                    fill=(20, 20, 20),
                    font=font,
                )
                y += 50
            image.save(path)
            return path

        canvas, draw, scale, panel_x = self._navigation_debug_canvas(grid)
        route_colors = [
            (210, 45, 45),
            (225, 125, 20),
            (145, 70, 190),
            (35, 100, 220),
            (20, 155, 90),
        ]
        attempts_by_candidate = {
            int(attempt.get("candidate_number", index + 1)): attempt
            for index, attempt in enumerate(attempts)
        }
        for candidate_number, attempt in attempts_by_candidate.items():
            route = attempt.get("path_waypoints_xy") or ()
            route_pixels = [
                self._navigation_debug_point(grid, scale, xy) for xy in route
            ]
            if len(route_pixels) >= 2:
                draw.line(
                    route_pixels,
                    fill=route_colors[candidate_number - 1],
                    width=max(3, scale * 2),
                )

        start_pose = candidates[-1]
        self._draw_navigation_pose_marker(
            draw,
            grid,
            scale,
            np.r_[start_pose[:2] - origin_xy, start_pose[2]],
            color=(20, 155, 90),
            label="START / C5",
        )
        for index, candidate in enumerate(candidates, start=1):
            attempt = attempts_by_candidate.get(index)
            if attempt is None:
                color = (105, 105, 105)
            elif bool(attempt.get("reached", False)):
                color = (20, 155, 90)
            elif bool(attempt.get("executed", False)):
                color = (225, 125, 20)
            elif attempt.get("failure_code") == "GOAL_IN_COLLISION":
                color = (210, 45, 45)
            else:
                color = route_colors[index - 1]
            local_pose = np.r_[candidate[:2] - origin_xy, candidate[2]]
            self._draw_navigation_pose_marker(
                draw,
                grid,
                scale,
                local_pose,
                color=color,
                label=f"C{index}",
            )

        if final_pose is not None:
            final = np.asarray(final_pose, dtype=np.float64).reshape(3)
            self._draw_navigation_pose_marker(
                draw,
                grid,
                scale,
                np.r_[final[:2] - origin_xy, final[2]],
                color=(20, 20, 20),
                label="FINAL",
            )

        title_font = self._navigation_debug_font(28)
        text_font = self._navigation_debug_font(20)
        x = panel_x + 24
        y = 24
        draw.text(
            (x, y),
            f"navigate_to_pose call {debug_call_number:03d}",
            fill=(10, 10, 10),
            font=title_font,
        )
        y += 54
        draw.text(
            (x, y),
            f"Input goal: x={requested[0]:.6f}  y={requested[1]:.6f}\n"
            f"            yaw={requested[2]:.6f} rad",
            fill=(180, 30, 30),
            font=text_font,
        )
        y += 74
        for index, candidate in enumerate(candidates, start=1):
            attempt = attempts_by_candidate.get(index)
            if attempt is None:
                status = "not attempted"
            elif bool(attempt.get("reached", False)):
                status = "reached"
            elif bool(attempt.get("executed", False)):
                status = attempt.get("failure_code") or "execution failed"
            else:
                status = attempt.get("failure_code") or "not reached"
            draw.text(
                (x, y),
                f"C{index}: x={candidate[0]:.6f}  y={candidate[1]:.6f}\n"
                f"    yaw={candidate[2]:.6f} rad  [{status}]",
                fill=route_colors[index - 1],
                font=text_font,
            )
            y += 70
        y += 12
        draw.text(
            (x, y),
            "Lines: planned candidate routes\n"
            "Arrows: candidate yaw\n"
            "Orange: moved but not reached\n"
            "Red: collision / input goal\n"
            "Green: reached or start pose",
            fill=(25, 25, 25),
            font=text_font,
        )
        canvas.save(path)
        return path

    def _render_agent_navigation_trace(
        self,
        grid,
        path: Path,
        trace_xy: list[tuple[float, float]],
        planned,
        *,
        diagnostics,
        origin_xy,
        debug_call_number: int,
        debug_movement_number: int,
    ) -> None:
        canvas, draw, scale, panel_x = self._navigation_debug_canvas(grid)
        planned_points = [
            self._navigation_debug_point(grid, scale, xy)
            for xy in planned.waypoints_xy
        ]
        if len(planned_points) >= 2:
            draw.line(planned_points, fill=(35, 90, 220), width=max(2, scale * 2))
        executed_points = [
            self._navigation_debug_point(grid, scale, xy) for xy in trace_xy
        ]
        if len(executed_points) >= 2:
            draw.line(executed_points, fill=(20, 175, 90), width=max(2, scale * 2))

        start_world = np.asarray(diagnostics["start_pose"], dtype=np.float64)
        goal_world = np.asarray(diagnostics["candidate_goal_pose"], dtype=np.float64)
        final_world = np.asarray(diagnostics["final_pose"], dtype=np.float64)
        self._draw_navigation_pose_marker(
            draw,
            grid,
            scale,
            np.r_[start_world[:2] - origin_xy, start_world[2]],
            color=(20, 155, 90),
            label="MOVE START",
        )
        self._draw_navigation_pose_marker(
            draw,
            grid,
            scale,
            np.r_[goal_world[:2] - origin_xy, goal_world[2]],
            color=(210, 45, 45),
            label="MOVE TARGET",
        )
        self._draw_navigation_pose_marker(
            draw,
            grid,
            scale,
            np.r_[final_world[:2] - origin_xy, final_world[2]],
            color=(225, 125, 20),
            label="MOVE FINAL",
        )

        title_font = self._navigation_debug_font(28)
        text_font = self._navigation_debug_font(20)
        x = panel_x + 24
        y = 24
        candidate_number = int(diagnostics["candidate_number"])
        draw.text(
            (x, y),
            f"navigate_to_pose call {debug_call_number:03d}\n"
            f"move {debug_movement_number:02d} -> candidate {candidate_number}",
            fill=(10, 10, 10),
            font=title_font,
        )
        y += 90
        for label, pose, color in (
            ("Start", start_world, (20, 155, 90)),
            ("Target", goal_world, (210, 45, 45)),
            ("Final", final_world, (225, 125, 20)),
        ):
            draw.text(
                (x, y),
                f"{label}: x={pose[0]:.6f}  y={pose[1]:.6f}\n"
                f"       yaw={pose[2]:.6f} rad",
                fill=color,
                font=text_font,
            )
            y += 70
        draw.text(
            (x, y + 12),
            f"Reached: {bool(diagnostics.get('reached', False))}\n"
            f"Failure: {diagnostics.get('failure_code') or 'none'}\n"
            f"Execution steps: {int(diagnostics.get('execution_steps', 0))}\n"
            "Blue: planned route\nGreen: actual movement trace",
            fill=(25, 25, 25),
            font=text_font,
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(path)

    def navigate_to_pose(
        self,
        pose_xyyaw_world: tuple[float, float, float],
        *,
        candidate_index: int | None = None,
        requested_goal_pose=None,
        candidate_waypoints=None,
        footprint_joint_positions=None,
        debug_call_number: int | None = None,
        debug_movement_number: int | None = None,
        final_xy_tolerance: float = 0.08,
        final_yaw_tolerance: float = math.radians(8.0),
        footprint_scope: str = "full",
    ) -> dict[str, Any]:
        """Prevalidate and execute one candidate using the Lift2 planar model."""

        from robolab.core.navigation.agent_tool.controller import (
            WaypointFollowerConfig,
            estimate_navigation_steps,
        )
        from robolab.core.navigation.agent_tool.se2_planner import (
            FootprintPlanningConfig,
            plan_footprint_path,
        )

        goal_world = np.asarray(pose_xyyaw_world, dtype=np.float64).reshape(3)
        if not np.all(np.isfinite(goal_world)):
            raise ValueError("Navigation goal must contain finite world x, y and yaw")
        final_xy_tolerance = float(final_xy_tolerance)
        final_yaw_tolerance = float(final_yaw_tolerance)
        if not math.isfinite(final_xy_tolerance) or final_xy_tolerance <= 0.0:
            raise ValueError("final_xy_tolerance must be finite and positive")
        if not math.isfinite(final_yaw_tolerance) or final_yaw_tolerance <= 0.0:
            raise ValueError("final_yaw_tolerance must be finite and positive")
        if footprint_scope not in {"full", "body"}:
            raise ValueError("footprint_scope must be 'full' or 'body'")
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
        call_number = 1 if debug_call_number is None else int(debug_call_number)
        movement_number = (
            1 if debug_movement_number is None else int(debug_movement_number)
        )
        stem = (
            f"navigate_to_pose_call_{call_number:03d}_"
            f"candidate_{candidate_id + 1:02d}"
        )
        started = time.perf_counter()
        diagnostics: dict[str, Any] = {
            "candidate_index": candidate_id,
            "candidate_number": candidate_id + 1,
            "candidate_count": (
                len(candidate_waypoints) if candidate_waypoints is not None else 1
            ),
            "candidate_goal_pose": goal_world.tolist(),
            "requested_goal_pose": requested_goal.tolist(),
            "planned": False,
            "executed": False,
            "reached": False,
            "sweep_collision_free": False,
            "failure_code": None,
            "failure_reason": None,
            "navigation_debug_call_number": call_number,
            "navigation_debug_movement_number": movement_number,
            "navigation_cache": self._navigation_cache_metadata,
        }
        self._last_navigation_plan_diagnostics = diagnostics

        origin_xy = self._agent_navigation_origin()
        start_position_world, _, start_yaw = self.get_base_pose_world()
        start_xy = tuple((start_position_world[:2] - origin_xy).tolist())
        goal_xy = tuple((goal_world[:2] - origin_xy).tolist())
        initial_distance = float(np.linalg.norm(start_position_world[:2] - goal_world[:2]))
        initial_yaw_error = abs(
            self._navigation_angle_error(float(goal_world[2]), start_yaw)
        )
        if initial_distance <= final_xy_tolerance and initial_yaw_error <= final_yaw_tolerance:
            diagnostics.update(
                planned=True,
                executed=False,
                reached=True,
                sweep_collision_free=True,
                zero_motion=True,
                start_pose=[
                    float(start_position_world[0]),
                    float(start_position_world[1]),
                    float(start_yaw),
                ],
                final_pose=[
                    float(start_position_world[0]),
                    float(start_position_world[1]),
                    float(start_yaw),
                ],
                distance_to_candidate_goal=initial_distance,
                candidate_yaw_error=initial_yaw_error,
                path_length=0.0,
                path_cost=0.0,
                num_path_cells=1,
                num_path_waypoints=1,
                planning_time_s=time.perf_counter() - started,
                execution_steps=0,
                execution_time_s=0.0,
            )
            self._last_navigation_plan_diagnostics = diagnostics
            if debug_enabled:
                self._write_navigation_json(
                    debug_dir / f"{stem}_plan.json", diagnostics
                )
            return diagnostics

        try:
            grid, _, map_cache_hit = self._agent_navigation_map()
            # Map refresh replaces the metadata dict. Report this planning
            # snapshot, rather than the previous call's pre-grasp statistics.
            current_cache = self._navigation_cache_metadata
            diagnostics['navigation_cache'] = (
                dict(current_cache) if isinstance(current_cache, dict) else None
            )
        except Exception as exc:
            diagnostics.update(
                failure_reason="map_build_failed",
                failure_code="MAP_BUILD_FAILED",
                error=f"{type(exc).__name__}: {exc}",
                planning_time_s=time.perf_counter() - started,
            )
            if debug_enabled:
                self._write_navigation_json(
                    debug_dir / f"{stem}_plan.json", diagnostics
                )
            return diagnostics

        try:
            footprint = self._agent_navigation_footprint(
                footprint_joint_positions,
                body_only=footprint_scope == "body",
                include_payload=True,
            )
        except Exception as exc:
            diagnostics.update(
                map_cache_hit=map_cache_hit,
                failure_reason="footprint_build_failed",
                failure_code="FOOTPRINT_BUILD_FAILED",
                error=f"{type(exc).__name__}: {exc}",
                planning_time_s=time.perf_counter() - started,
            )
            if debug_enabled:
                self._write_navigation_json(
                    debug_dir / f"{stem}_plan.json", diagnostics
                )
            return diagnostics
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
            diagnostics["failure_code"] = self._navigation_failure_code(
                diagnostics["failure_reason"]
            )
            if debug_enabled:
                self._write_navigation_json(
                    debug_dir / f"{stem}_plan.json", diagnostics
                )
            return diagnostics

        prepared = getattr(self, "_prepared_navigation_plan", None)
        prepared_matches = bool(
            isinstance(prepared, dict)
            and np.allclose(
                goal_world,
                prepared.get("goal_world"),
                atol=1.0e-9,
                rtol=0.0,
            )
            and np.allclose(
                np.array(
                    [start_position_world[0], start_position_world[1], start_yaw]
                ),
                prepared.get("start_world"),
                atol=1.0e-6,
                rtol=0.0,
            )
            and (
                footprint_joint_positions is None
                or np.allclose(
                    footprint_joint_positions,
                    prepared.get("joint_positions"),
                    atol=1.0e-6,
                    rtol=0.0,
                )
            )
            and prepared.get("footprint_scope", "full") == footprint_scope
            and prepared.get('payload_signature') == self._navigation_payload_snapshot()['signature']
            and not prepared.get('payload_included', False)
        )
        try:
            start_pose_local = (
                float(start_xy[0]),
                float(start_xy[1]),
                float(start_yaw),
            )
            start_overlap_cell_count = footprint.overlap_cell_count(
                grid, start_pose_local
            )
            diagnostics.update(
                start_footprint_overlap_cell_count=start_overlap_cell_count,
                start_overlap_escape_enabled=True,
                start_overlap_escape_used=start_overlap_cell_count > 0,
            )
            if prepared_matches:
                planned = prepared["planned"]
            else:
                planned = plan_footprint_path(
                    grid,
                    footprint,
                    start_pose_local,
                    (float(goal_xy[0]), float(goal_xy[1]), float(goal_world[2])),
                    FootprintPlanningConfig(
                        yaw_bins=36,
                        allow_diagonal=True,
                        prevent_corner_cutting=True,
                        allow_start_overlap_escape=True,
                    ),
                    check_execution=self._check_execution,
                )
        except Exception as exc:
            failure_reason = self._navigation_planning_failure_reason(exc)
            diagnostics.update(
                map_cache_hit=map_cache_hit,
                failure_reason=failure_reason,
                failure_code=self._navigation_failure_code(failure_reason),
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
            prepared_plan_reused=prepared_matches,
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
            planning_time_s=time.perf_counter() - started,
            footprint_radius_m=float(footprint.radius),
            footprint_scope=footprint_scope,
            sweep_collision_free=bool(planned.sweep.collision_free),
            sweep_sampled_pose_count=int(planned.sweep.sampled_pose_count),
            sweep_overlap_cell_count=int(planned.sweep.overlap_cell_count),
            path_cells=[list(cell) for cell in planned.cells],
            path_xy=[list(xy) for xy in planned.path_xy],
            path_waypoints_xy=[list(xy) for xy in planned.waypoints_xy],
            path_waypoints_xyyaw=[
                list(pose) for pose in planned.waypoints_xyyaw
            ],
        )

        # Navigation uses a dedicated, faster profile.  The action API and
        # Lift2 base implementation remain unchanged; only this follower's
        # command schedule is affected.
        follower_config = WaypointFollowerConfig(
            linear_speed=0.60,
            angular_speed=1.1,
            max_linear_acceleration=4.0,
            max_angular_acceleration=5.0,
            step_dt=self.get_sim_step_dt(),
            # Keep intermediate tracking inside one grid transition.  The old
            # 0.12 m tolerance could skip multiple 0.05 m SE(2) states and cut
            # a corner outside the route that was swept before execution.
            waypoint_tolerance=max(0.01, grid.resolution * 0.4),
            final_xy_tolerance=final_xy_tolerance,
            final_yaw_tolerance=final_yaw_tolerance,
            linear_gain=1.5,
            angular_gain=2.0,
            orient_to_path=False,
        )
        # Keep the minimum executable yaw motion and the final acceptance
        # threshold identical.  A smaller rotation used to be omitted from
        # the command profile while success still required the stricter
        # 5-degree bound, which could only end in a timeout.
        stop_yaw_tolerance = min(math.radians(5.0), final_yaw_tolerance)
        # The planner path is retained verbatim for collision/debug artifacts,
        # but execution does not need to stop at every collinear grid cell.
        execution_waypoints = self._compress_navigation_waypoints(
            planned.waypoints_xyyaw
        )
        execution_path_length = sum(
            math.hypot(rhs[0] - lhs[0], rhs[1] - lhs[1])
            for lhs, rhs in zip(execution_waypoints, execution_waypoints[1:], strict=False)
        )
        yaw_distance = sum(
            abs(self._navigation_angle_error(rhs[2], lhs[2]))
            for lhs, rhs in zip(execution_waypoints, execution_waypoints[1:], strict=False)
        )
        path_steps = estimate_navigation_steps(
            path_length=execution_path_length,
            linear_speed=follower_config.linear_speed,
            step_dt=follower_config.step_dt,
            safety_factor=1.6,
            min_steps=24,
        )
        yaw_steps = int(
            math.ceil(
                yaw_distance
                / (follower_config.angular_speed * follower_config.step_dt)
                * 2.5
            )
        )
        # Keep motion and stop confirmation on independent budgets.  The old
        # single budget could be exhausted by the step that first entered the
        # 5 cm / 5 degree stop band, leaving no frames in which to prove that
        # the base had actually settled.
        # Short fine-docking motions spend a larger fraction of their time
        # overcoming the wheel hold drive and settling than cruising.  A
        # 24-step floor expired about 8 mm before a 2 cm goal band on real
        # Lift2 physics.  Raising only the *maximum* step budget does not slow
        # successful motions because the measured-pose loop still exits as
        # soon as confirmation succeeds.
        movement_max_steps = max(48, path_steps + yaw_steps + 12)
        stop_confirmation_max_steps = 5
        stop_confirmation_required_steps = 3
        max_steps = movement_max_steps + stop_confirmation_max_steps
        diagnostics["execution_waypoints_xyyaw"] = [list(pose) for pose in execution_waypoints]
        diagnostics["execution_waypoint_count"] = len(execution_waypoints)
        # Build a small, fixed profile per geometric segment.  Unlike the old
        # global ``command_plan[step_index]`` schedule, segment progress is
        # checked against the measured pose so an early/late physics response
        # cannot carry an obsolete velocity through a corner.  All expensive
        # planning remains above this block; the loop below only performs
        # scalar projection/error checks.
        segments: list[dict[str, Any]] = []
        for seg_index, (lhs, rhs) in enumerate(
            zip(execution_waypoints, execution_waypoints[1:], strict=False)
        ):
            dx = float(rhs[0] - lhs[0])
            dy = float(rhs[1] - lhs[1])
            distance = math.hypot(dx, dy)
            dyaw = self._navigation_angle_error(float(rhs[2]), float(lhs[2]))
            if distance > 1.0e-6:
                ux, uy = dx / distance, dy / distance
                next_turn = 0.0
                if seg_index + 1 < len(execution_waypoints) - 1:
                    n = execution_waypoints[seg_index + 2]
                    next_turn = abs(
                        math.atan2(float(n[1] - rhs[1]), float(n[0] - rhs[0]))
                        - math.atan2(dy, dx)
                    )
                    next_turn = abs((next_turn + math.pi) % (2.0 * math.pi) - math.pi)
                # Fixed speed class chosen once, before stepping.  Larger
                # corners receive a lower cruise speed; straight segments do
                # not repeatedly accelerate/decelerate at grid cells.
                cruise = (
                    follower_config.linear_speed
                    if next_turn < math.radians(15.0)
                    else 0.30 if next_turn < math.radians(60.0) else 0.20
                )
                segments.append({
                    "kind": "translate", "start": np.asarray(lhs[:2]),
                    "end": np.asarray(rhs[:2]), "ux": ux, "uy": uy,
                    "length": distance, "cruise": cruise,
                    "dyaw": dyaw,
                })
                # Large heading changes are executed as a separate in-place
                # segment.  This avoids coupling world-frame translation with
                # a 90-degree (or larger) yaw change on the holonomic base.
                # Preserve the original 3-degree segment threshold for
                # normal navigation, but honor a stricter requested endpoint.
                # Otherwise sub-3-degree precision turns produce no commands.
                if abs(dyaw) > min(math.radians(3.0), stop_yaw_tolerance):
                    segments[-1]["dyaw"] = 0.0
                    segments.append({
                        "kind": "rotate", "start": np.asarray(rhs[:2]),
                        "end": np.asarray(rhs[:2]), "ux": 0.0, "uy": 0.0,
                        "length": 0.0, "cruise": 0.0, "dyaw": dyaw,
                        "target_yaw": float(rhs[2]),
                    })
            elif abs(dyaw) > min(math.radians(3.0), stop_yaw_tolerance):
                segments.append({
                    "kind": "rotate", "start": np.asarray(lhs[:2]),
                    "end": np.asarray(rhs[:2]), "ux": 0.0, "uy": 0.0,
                    "length": 0.0, "cruise": 0.0, "dyaw": dyaw,
                    "target_yaw": float(rhs[2]),
                })
        # A planner may represent one in-place turn as several same-position
        # yaw waypoints.  Execute that as one continuous rotation so the base
        # does not repeatedly brake and re-accelerate (which is both slow and
        # unnecessarily harsh on a grasped payload).
        merged_segments: list[dict[str, Any]] = []
        for segment in segments:
            if (
                merged_segments
                and segment["kind"] == "rotate"
                and merged_segments[-1]["kind"] == "rotate"
                and np.linalg.norm(segment["start"] - merged_segments[-1]["end"])
                <= 1.0e-6
            ):
                merged_segments[-1]["end"] = segment["end"]
                merged_segments[-1]["dyaw"] += segment["dyaw"]
                merged_segments[-1]["target_yaw"] = segment["target_yaw"]
            else:
                merged_segments.append(segment)
        segments = merged_segments
        holding_payload = any(
            value is not None
            for value in getattr(self, "_object_in_hand", {}).values()
        )
        carried_at_start = frozenset(self._navigation_payload_snapshot()['names'])
        payload_changed = False
        def payload_contact_changed():
            nonlocal payload_changed
            if carried_at_start and frozenset(self._navigation_carried_rigid_names()) != carried_at_start:
                payload_changed = True
                diagnostics['failure_reason'] = 'payload_contact_lost'
                diagnostics['failure_code'] = 'PAYLOAD_CONTACT_LOST'
                self._prepared_navigation_plan = None
                return True
            return False
        translation_ramp_steps = 5 if holding_payload else 3
        angular_ramp_steps = 6 if holding_payload else 3
        command_plan_steps = sum(
            max(1, int(math.ceil(max(
                seg["length"] / max(seg["cruise"], 1.0e-6),
                abs(seg["dyaw"]) / max(follower_config.angular_speed, 1.0e-6),
            ) / max(follower_config.step_dt, 1.0e-6))))
            for seg in segments
        )
        # ``path_steps`` above assumes the nominal 0.6 m/s cruise speed, while
        # collision-safe corners deliberately use 0.2--0.3 m/s and the first
        # two frames of each segment use a payload-friendly acceleration ramp.
        # Budget from the actual fixed segment profile so increasing cruise
        # speed cannot shorten the deadline below the executable trajectory.
        # This is only a ceiling; successful motion still exits immediately.
        movement_max_steps = max(
            movement_max_steps,
            command_plan_steps
            + max(translation_ramp_steps, angular_ramp_steps) * len(segments)
            + 12,
        )
        max_steps = movement_max_steps + stop_confirmation_max_steps
        diagnostics["command_plan_steps"] = command_plan_steps
        diagnostics["holding_payload"] = holding_payload
        diagnostics["translation_ramp_steps"] = translation_ramp_steps
        diagnostics["angular_ramp_steps"] = angular_ramp_steps
        diagnostics["movement_max_steps"] = movement_max_steps
        diagnostics["stop_confirmation_max_steps"] = stop_confirmation_max_steps
        diagnostics["stop_confirmation_required_steps"] = (
            stop_confirmation_required_steps
        )
        base_slice = self._term_slice(self.schema.terms["base"], 3)
        if self._action is None:
            self._action = self._make_hold_action()
        trace: list[dict[str, Any]] = []
        trace_xy: list[tuple[float, float]] = []
        diagnostics["executed"] = True
        execution_started = time.perf_counter()
        executed_steps = 0
        execution_error: Exception | None = None
        # The normal 8 cm contract stops inside a stricter 5 cm band.  Exact
        # relative motions can request a tighter contract, in which case the
        # braking/confirmation threshold must tighten with it instead of
        # reporting ``reached`` several centimetres outside the request.
        stop_xy_tolerance = min(0.05, final_xy_tolerance)
        # Enter zero-velocity confirmation inside the heading tolerance,
        # leaving a small braking margin. Stopping exactly at 5 degrees caused
        # a measured 0.016-degree coast to fail all five confirmation steps.
        braking_yaw_tolerance = stop_yaw_tolerance * 0.8
        stable_steps = 0
        motion_within_tolerance = False
        stop_confirmed = False
        stop_confirmation_started = False
        stop_confirmation_steps = 0
        segment_index = 0
        segment_step = 0
        # Keep a narrow safety guard, but allow the controller one useful
        # correction band before aborting.  A held payload can produce just
        # over 4 cm of transient lateral drift even on a collision-free route.
        path_deviation_tolerance = max(
            0.06, min(0.075, float(grid.resolution) * 3.0)
        )
        self._begin_base_motion_camera_throttle()
        try:
            for step_index in range(movement_max_steps):
                if payload_contact_changed():
                    break
                current_world, _, current_yaw = self.get_base_pose_world()
                current_xy = tuple((current_world[:2] - origin_xy).tolist())
                distance_now = float(np.linalg.norm(current_world[:2] - goal_world[:2]))
                yaw_error_now = abs(self._navigation_angle_error(float(goal_world[2]), current_yaw))
                within_now = distance_now <= stop_xy_tolerance and yaw_error_now <= braking_yaw_tolerance
                outside_hold = distance_now > follower_config.final_xy_tolerance or yaw_error_now > follower_config.final_yaw_tolerance
                if outside_hold:
                    stable_steps = 0
                    motion_within_tolerance = False
                if within_now:
                    motion_within_tolerance = True
                    stop_confirmation_started = True
                    command_xyyaw = (0.0, 0.0, 0.0)
                    reached_now = False
                else:
                    motion_within_tolerance = False
                    stable_steps = 0
                    reached_now = False
                    # Advance completed segments using measured position/yaw.
                    while segment_index < len(segments):
                        seg = segments[segment_index]
                        if seg["kind"] == "translate":
                            delta = np.asarray(current_xy) - seg["start"]
                            along = float(delta[0] * seg["ux"] + delta[1] * seg["uy"])
                            signed_cross = float(
                                delta[0] * seg["uy"]
                                - delta[1] * seg["ux"]
                            )
                            cross = abs(signed_cross)
                            if cross > path_deviation_tolerance:
                                diagnostics["failure_reason"] = "path_tracking_deviation"
                                diagnostics["failure_code"] = "PATH_TRACKING_DEVIATION"
                                break
                            remaining = seg["length"] - along
                            # A route segment is not complete merely because
                            # its along-track remainder is inside one coarse
                            # grid-cell fraction.  In particular, the last
                            # segment of an exact relative move may request a
                            # 2 cm final tolerance; the old 2.5 cm floor then
                            # exhausted ``segments`` while the measured base
                            # was still outside the goal band and all later
                            # iterations sent zero velocity.  Keep waypoint
                            # progression tighter than the requested stop
                            # band so the independent confirmation phase can
                            # actually be entered.
                            segment_completion_tolerance = min(
                                0.01, max(1.0e-6, final_xy_tolerance * 0.5)
                            )
                            strict_xy = final_xy_tolerance < 0.01
                            close_to_segment_end = math.hypot(remaining, cross) <= segment_completion_tolerance
                            if remaining <= segment_completion_tolerance and (
                                not strict_xy or close_to_segment_end
                            ):
                                segment_index += 1
                                segment_step = 0
                                continue
                            # Fixed cruise/approach profile; no dynamic gain or
                            # acceleration solve is performed here.
                            if remaining > 0.18:
                                speed = seg["cruise"]
                            elif remaining > 0.07:
                                speed = min(seg["cruise"], 0.28)
                            else:
                                speed = min(seg["cruise"], 0.15)
                            # Millimetre endpoint requests need a measured
                            # low-speed approach; the original 0.15 m/s floor
                            # can overshoot a 6 mm request in one action step.
                            endpoint_delta = np.asarray(seg["end"]) - np.asarray(current_xy)
                            endpoint_distance = float(np.linalg.norm(endpoint_delta))
                            precision_approach = strict_xy and endpoint_distance < 0.07
                            if precision_approach:
                                speed = min(speed, 2.0 * endpoint_distance)
                            # A short open-loop ramp avoids applying a 0.6 m/s
                            # command discontinuity to a held object while
                            # costing only two reduced-speed control frames.
                            speed *= min(
                                1.0,
                                (segment_step + 1) / translation_ramp_steps,
                            )
                            if precision_approach and endpoint_distance > 1.0e-9:
                                # This also corrects a small along-track
                                # overshoot instead of exhausting the route
                                # and sending zero velocity outside tolerance.
                                vx_w, vy_w = (endpoint_delta / endpoint_distance * speed).tolist()
                            elif segment_index == len(segments) - 1:
                                # Remove accumulated cross-track error at the
                                # final pose.  The correction remains inside
                                # the already enforced swept-route deviation
                                # bound and avoids a diagonal residual after
                                # the along-track component has converged.
                                goal_delta = goal_world[:2] - current_world[:2]
                                goal_distance = float(np.linalg.norm(goal_delta))
                                if goal_distance > 1.0e-9:
                                    vx_w, vy_w = (
                                        goal_delta / goal_distance * speed
                                    ).tolist()
                                else:
                                    vx_w = vy_w = 0.0
                            else:
                                # Correct measured cross-track drift instead
                                # of repeatedly commanding the original path
                                # tangent.  The correction is bounded so it
                                # cannot turn a segment into a corner-cutting
                                # shortcut outside the swept route.
                                left_x, left_y = -seg["uy"], seg["ux"]
                                correction = float(
                                    np.clip(
                                        signed_cross / 0.10,
                                        -0.5,
                                        0.5,
                                    )
                                )
                                direction_x = seg["ux"] + correction * left_x
                                direction_y = seg["uy"] + correction * left_y
                                direction_norm = max(
                                    math.hypot(direction_x, direction_y),
                                    1.0e-9,
                                )
                                vx_w = speed * direction_x / direction_norm
                                vy_w = speed * direction_y / direction_norm
                            wz = 0.0
                            break
                        # Rotation segment: fixed angular profile with a short
                        # precomputed taper near the final heading.
                        yaw_target = float(seg.get("target_yaw", execution_waypoints[-1][2]))
                        yaw_error_segment = self._navigation_angle_error(yaw_target, current_yaw)
                        if abs(yaw_error_segment) <= min(math.radians(3.0), braking_yaw_tolerance * 0.75):
                            segment_index += 1
                            segment_step = 0
                            continue
                        absolute_yaw_error = abs(yaw_error_segment)
                        if absolute_yaw_error > math.radians(20.0):
                            angular_speed = follower_config.angular_speed
                        elif absolute_yaw_error > math.radians(10.0):
                            angular_speed = min(follower_config.angular_speed, 0.75)
                        elif absolute_yaw_error > math.radians(5.0):
                            angular_speed = min(follower_config.angular_speed, 0.40)
                        else:
                            angular_speed = min(follower_config.angular_speed, 0.20)
                        if final_yaw_tolerance < math.radians(3.0):
                            angular_speed = min(angular_speed, 2.0 * absolute_yaw_error)
                        wz = math.copysign(
                            angular_speed
                            * min(1.0, (segment_step + 1) / angular_ramp_steps),
                            yaw_error_segment,
                        )
                        # Wheel contact can translate the holonomic base by a
                        # few centimetres during an in-place turn.  Apply a
                        # small measured-position hold correction so exact
                        # relative rotations still enter their XY stop band.
                        position_error = np.asarray(seg["end"]) - np.asarray(current_xy)
                        position_error_norm = float(np.linalg.norm(position_error))
                        if position_error_norm > 1.0e-6:
                            hold_speed = min(0.08, position_error_norm * 2.0)
                            vx_w, vy_w = (
                                position_error / position_error_norm * hold_speed
                            ).tolist()
                        else:
                            vx_w = vy_w = 0.0
                        break
                    else:
                        vx_w = vy_w = wz = 0.0
                    if diagnostics.get("failure_reason") == "path_tracking_deviation":
                        command_xyyaw = (0.0, 0.0, 0.0)
                    else:
                        c, s = math.cos(float(current_yaw)), math.sin(float(current_yaw))
                        command_xyyaw = (c * vx_w + s * vy_w, -s * vx_w + c * vy_w, wz)
                    segment_step += 1
                trace_xy.append(current_xy)
                trace.append(
                    {
                        "step": step_index,
                        "pose": [float(current_world[0]), float(current_world[1]), float(current_yaw)],
                        "path_waypoint_index": min(step_index, max(0, len(execution_waypoints) - 1)),
                        "command_xyyaw": list(command_xyyaw),
                        "distance_to_candidate_goal": distance_now,
                        "yaw_error": yaw_error_now,
                        "done": reached_now,
                        "phase": "movement",
                    }
                )
                if stop_confirmation_started:
                    break
                if diagnostics.get("failure_reason") == "path_tracking_deviation":
                    break
                self._action[:, base_slice] = self._torch.as_tensor(
                    command_xyyaw,
                    dtype=self._torch.float32,
                    device=self.env.device,
                )
                self._step_base_once()
                executed_steps = step_index + 1
                if self._last_terminated or self._last_truncated:
                    break

            # The last permitted movement command may itself carry the base
            # into the stop band. Re-read the measured pose after the motion
            # loop so that case also receives the full confirmation budget.
            if (
                execution_error is None
                and diagnostics.get("failure_reason") != "path_tracking_deviation"
                and not payload_changed
                and not self._last_terminated
                and not self._last_truncated
                and not stop_confirmation_started
            ):
                current_world, _, current_yaw = self.get_base_pose_world()
                distance_now = float(
                    np.linalg.norm(current_world[:2] - goal_world[:2])
                )
                yaw_error_now = abs(
                    self._navigation_angle_error(float(goal_world[2]), current_yaw)
                )
                stop_confirmation_started = bool(
                    distance_now <= stop_xy_tolerance
                    and yaw_error_now <= braking_yaw_tolerance
                )

            # Confirmation is a separate zero-velocity phase. It never
            # consumes motion budget and never resumes the route: either the
            # base stays in the inner band for three consecutive control
            # steps, or this candidate reports a confirmation failure.
            if stop_confirmation_started:
                self._action[:, base_slice] = 0.0
                for confirmation_step in range(stop_confirmation_max_steps):
                    self._step_base_once()
                    executed_steps += 1
                    if payload_contact_changed():
                        break
                    stop_confirmation_steps = confirmation_step + 1
                    current_world, _, current_yaw = self.get_base_pose_world()
                    current_xy = tuple((current_world[:2] - origin_xy).tolist())
                    distance_now = float(
                        np.linalg.norm(current_world[:2] - goal_world[:2])
                    )
                    yaw_error_now = abs(
                        self._navigation_angle_error(
                            float(goal_world[2]), current_yaw
                        )
                    )
                    within_now = bool(
                        distance_now <= stop_xy_tolerance
                        and yaw_error_now <= stop_yaw_tolerance
                    )
                    motion_within_tolerance = within_now
                    stable_steps = stable_steps + 1 if within_now else 0
                    stop_confirmed = bool(
                        stable_steps >= stop_confirmation_required_steps
                    )
                    trace_xy.append(current_xy)
                    trace.append(
                        {
                            "step": executed_steps - 1,
                            "pose": [
                                float(current_world[0]),
                                float(current_world[1]),
                                float(current_yaw),
                            ],
                            "path_waypoint_index": max(
                                0, len(execution_waypoints) - 1
                            ),
                            "command_xyyaw": [0.0, 0.0, 0.0],
                            "distance_to_candidate_goal": distance_now,
                            "yaw_error": yaw_error_now,
                            "done": stop_confirmed,
                            "phase": "stop_confirmation",
                            "confirmation_step": stop_confirmation_steps,
                        }
                    )
                    if stop_confirmed:
                        break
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
            self._end_base_motion_camera_throttle()

        if carried_at_start and not self._last_terminated and not self._last_truncated:
            payload_contact_changed()
        if payload_changed:
            # The braking command precedes occupancy refresh. The dropped
            # body returns to the obstacle layer and stale routes stay invalid.
            self._agent_navigation_map_revision = None
            try:
                self._agent_navigation_map()
            except Exception as exc:
                diagnostics['payload_map_refresh_error'] = f'{type(exc).__name__}: {exc}'

        final_world, _, final_yaw = self.get_base_pose_world()
        distance_to_goal = float(np.linalg.norm(final_world[:2] - goal_world[:2]))
        yaw_error = abs(self._navigation_angle_error(float(goal_world[2]), final_yaw))
        # Navigation-only tasks can terminate as soon as their target-footprint
        # predicate becomes true, before the exact docking pose and the normal
        # three-step stop confirmation.  Treat that terminal success as a
        # successful execution; time-limit truncation remains a failure.
        task_success_terminated = bool(
            self._last_terminated
            and not self._last_truncated
            and self.task_completed()
        )
        reached = bool(
            task_success_terminated
            or (
                distance_to_goal <= stop_xy_tolerance
                and yaw_error <= stop_yaw_tolerance
                and stop_confirmed
                and not self._last_terminated
                and not self._last_truncated
            )
        )
        if payload_changed:
            reached = False
            failure_reason = 'payload_contact_lost'
        elif execution_error is not None:
            reached = False
            failure_reason = "execution_error"
            diagnostics["error"] = (
                f"{type(execution_error).__name__}: {execution_error}"
            )
        elif reached:
            failure_reason = None
        elif diagnostics.get("failure_reason") == "path_tracking_deviation":
            failure_reason = "path_tracking_deviation"
        elif self._last_terminated:
            failure_reason = "environment_terminated"
        elif self._last_truncated:
            failure_reason = "environment_truncated"
        elif stop_confirmation_started:
            failure_reason = "stop_confirmation_timeout"
        else:
            failure_reason = "execution_timeout"
        diagnostics.update(
            reached=reached,
            failure_reason=failure_reason,
            failure_code=self._navigation_failure_code(failure_reason),
            final_pose=[float(final_world[0]), float(final_world[1]), float(final_yaw)],
            distance_to_candidate_goal=distance_to_goal,
            candidate_yaw_error=yaw_error,
            reached_path_waypoint_index=(len(execution_waypoints) - 1 if reached else 0),
            execution_steps=executed_steps,
            max_steps=max_steps,
            execution_time_s=time.perf_counter() - execution_started,
            motion_within_tolerance=motion_within_tolerance,
            stop_confirmed=stop_confirmed,
            stop_confirmation_started=stop_confirmation_started,
            stop_confirmation_steps=stop_confirmation_steps,
            stop_confirmation_max_steps=stop_confirmation_max_steps,
            stop_confirmation_required_steps=stop_confirmation_required_steps,
            task_success_terminated=task_success_terminated,
            stop_xy_tolerance=stop_xy_tolerance,
            stop_yaw_tolerance=stop_yaw_tolerance,
        )
        self._last_navigation_plan_diagnostics = diagnostics
        if debug_enabled:
            movement_stem = (
                f"navigate_to_pose_call_{call_number:03d}_"
                f"move_{movement_number:02d}_candidate_{candidate_id + 1:02d}"
            )
            if executed_steps > 0:
                final_local_xy = tuple((final_world[:2] - origin_xy).tolist())
                if not trace_xy or not np.allclose(trace_xy[-1], final_local_xy):
                    trace_xy.append(final_local_xy)
                execution_image = debug_dir / f"{movement_stem}_execution_trace.png"
                self._render_agent_navigation_trace(
                    grid,
                    execution_image,
                    trace_xy,
                    planned,
                    diagnostics=diagnostics,
                    origin_xy=origin_xy,
                    debug_call_number=call_number,
                    debug_movement_number=movement_number,
                )
                diagnostics["execution_trace_debug_image"] = str(execution_image)
            self._write_navigation_json(
                debug_dir / f"{stem}_plan.json",
                {key: value for key, value in diagnostics.items() if key != "execution_trace"},
            )
            if executed_steps > 0:
                self._write_navigation_json(
                    debug_dir / f"{movement_stem}_execution.json",
                    {
                        "candidate_index": candidate_id,
                        "candidate_number": candidate_id + 1,
                        "navigation_debug_call_number": call_number,
                        "navigation_debug_movement_number": movement_number,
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

    def _compress_navigation_waypoints(self, waypoints):
        """Remove redundant collinear execution waypoints.

        Collision checking and persisted diagnostics continue to use the full
        planner path.  This helper only reduces command changes during
        execution, which avoids repeatedly accelerating/decelerating over
        adjacent grid cells.
        """
        poses = [tuple(float(v) for v in pose) for pose in waypoints]
        if len(poses) <= 2:
            return poses
        compressed = [poses[0]]
        for index, pose in enumerate(poses[1:-1], start=1):
            prev = compressed[-1]
            nxt = poses[index + 1]
            v1 = (pose[0] - prev[0], pose[1] - prev[1])
            v2 = (nxt[0] - pose[0], nxt[1] - pose[1])
            cross = abs(v1[0] * v2[1] - v1[1] * v2[0])
            dot = v1[0] * v2[0] + v1[1] * v2[1]
            if cross <= 1.0e-6 and dot >= 0.0 and abs(
                self._navigation_angle_error(pose[2], prev[2])
            ) <= math.radians(2.0):
                continue
            compressed.append(pose)
        compressed.append(poses[-1])
        return compressed

    @staticmethod
    def _build_navigation_command_plan(waypoints, config):
        """Build a fixed world-frame velocity schedule before stepping physics."""
        plan = []
        dt = max(float(config.step_dt), 1.0e-6)
        segments = list(zip(waypoints, waypoints[1:], strict=False))
        for seg_index, (start, end) in enumerate(segments):
            dx, dy = float(end[0] - start[0]), float(end[1] - start[1])
            distance = math.hypot(dx, dy)
            dyaw = math.atan2(math.sin(float(end[2] - start[2])), math.cos(float(end[2] - start[2])))
            steps = max(1, int(math.ceil(max(distance / max(config.linear_speed, 1.0e-6), abs(dyaw) / max(config.angular_speed, 1.0e-6)) / dt)))
            ux, uy = (dx / distance, dy / distance) if distance > 1.0e-9 else (0.0, 0.0)
            wz = dyaw / (steps * dt)
            for i in range(steps):
                # Keep intermediate segments at cruise speed.  Only the final
                # segment has a precomputed braking ramp, so grid corners do
                # not repeatedly decelerate and re-accelerate.
                if seg_index == len(segments) - 1:
                    ramp_steps = min(3, max(1, steps // 3))
                    scale = 1.0 if i < steps - ramp_steps else max(
                        0.15, (steps - i) / float(ramp_steps + 1)
                    )
                else:
                    scale = 1.0
                plan.append((ux * config.linear_speed * scale, uy * config.linear_speed * scale, wz * scale))
        return plan

    def get_navigation_plan_diagnostics(self):
        return self._last_navigation_plan_diagnostics

    def _track_base_pose_waypoint(
        self,
        pose_xyyaw_world: tuple[float, float, float],
        *,
        position_tolerance: float = 0.005,
        yaw_tolerance: float = 0.03,
        max_steps: int = 10,
        rotation_angular_speed: float = 0.8,
    ) -> bool:
        """Track one local base waypoint without invoking global planning."""

        goal = np.asarray(pose_xyyaw_world, dtype=np.float64).reshape(3)
        if not np.all(np.isfinite(goal)):
            raise ValueError("Base waypoint must contain finite world x, y and yaw")
        if max_steps <= 0:
            raise ValueError("max_steps must be positive")
        if self._action is None:
            self._action = self._make_hold_action()
        if not np.isfinite(rotation_angular_speed) or rotation_angular_speed <= 0.0:
            raise ValueError(
                "rotation_angular_speed must be a finite positive number"
            )
        # Keep the command strictly below the configured float32 limit, as the
        # action manager treats an exact limit as a possible clipping edge.
        rotation_speed_limit = float(
            np.nextafter(np.float32(rotation_angular_speed), np.float32(0.0))
        )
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
                        -rotation_speed_limit,
                        rotation_speed_limit,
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

    def execute_base_pose_trajectory(
        self,
        poses_xyyaw_world: np.ndarray,
        *,
        rotation_angular_speed: float = 0.8,
        tracking_max_steps: int = 25,
        position_tolerance: float = 0.005,
        yaw_tolerance: float = 0.03,
    ) -> bool:
        """Execute every CuRobo BASE waypoint and reject tracking failures."""

        trajectory = np.asarray(poses_xyyaw_world, dtype=np.float64)
        if trajectory.ndim != 2 or trajectory.shape[1] != 3 or len(trajectory) < 2:
            raise ValueError(
                "CuRobo BASE trajectory must have shape (N, 3) with N >= 2, "
                f"got {trajectory.shape}"
            )
        if not np.all(np.isfinite(trajectory)):
            raise ValueError("CuRobo BASE trajectory contains non-finite values")
        if tracking_max_steps < 1:
            raise ValueError("tracking_max_steps must be a positive integer")
        if not np.isfinite(position_tolerance) or position_tolerance <= 0.0:
            raise ValueError("position_tolerance must be a finite positive number")
        if not np.isfinite(yaw_tolerance) or yaw_tolerance <= 0.0:
            raise ValueError("yaw_tolerance must be a finite positive number")
        self._begin_base_motion_camera_throttle()
        try:
            for waypoint_index, waypoint in enumerate(trajectory, start=1):
                if not self._track_base_pose_waypoint(
                    waypoint,
                    position_tolerance=position_tolerance,
                    yaw_tolerance=yaw_tolerance,
                    max_steps=tracking_max_steps,
                    rotation_angular_speed=rotation_angular_speed,
                ):
                    print(
                        "[RoboLab/Lift2Tools] CuRobo BASE execution failed at "
                        f"waypoint {waypoint_index}/{len(trajectory)}: "
                        f"{waypoint.tolist()}"
                    )
                    return False
            return True
        finally:
            self._end_base_motion_camera_throttle()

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
        """Save the available RGB observations for the active evaluation mode.

        The head view is always available.  Full mode also has the exterior
        viewport camera; fast and diagnostic modes intentionally do not spawn
        that camera, so they save only the head image.
        """

        safe_name = "".join(
            character if character.isalnum() or character in "._-" else "_"
            for character in str(name)
        ).strip("._") or "observation"
        output_dir = self.public_output_dir() / 'observations'
        output_dir.mkdir(parents=True, exist_ok=True)
        ego_path = output_dir / f"{safe_name}_rgb.png"
        ego = self.get_camera_observation("head_camera")["images"]["rgb"]
        self._as_rgb_image(ego).save(ego_path)
        print(f"Saved public observation: {ego_path}")
        external = None
        if getattr(self, "evaluation_mode", "full") == "full":
            try:
                external = self._camera_observation("over_shoulder_left_camera")[
                    "images"
                ]["rgb"]
            except RuntimeError:
                external = None
        if external is not None:
            external_path = self._debug_output_dir('observations') / f"{safe_name}_external_rgb.png"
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
        if getattr(self, "evaluation_mode", "full") == "full":
            try:
                return self._camera_observation("over_shoulder_left_camera")["images"]["rgb"]
            except RuntimeError:
                pass
        # Fast/diagnostic routes do not create viewport cameras.  Keep the
        # simulator render API usable by returning the primary observation.
        return self._camera_observation(self._primary_camera_name)["images"]["rgb"]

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
            self._video_frame_count = 0
            self._stream_buffer_start_index = 0
        if enabled:
            self._record_frame()

    def start_streaming_video_capture(
        self,
        spool_root: str | Path | None,
        *,
        retain_turn_frames: bool = False,
        fps: int = 30,
    ) -> None:
        """Start a bounded recorder before enabling evaluation frame capture."""

        if self._stream_video_recorder is not None:
            self._stream_video_recorder.discard()
        self._stream_video_recorder = StreamingTurnVideoRecorder(
            spool_root,
            fps=fps,
        )
        self._stream_retain_turn_frames = bool(retain_turn_frames)
        self._video_frame_count = 0
        self._stream_buffer_start_index = 0
        for frames in self._video_frame_buffers.values():
            frames.clear()

    def start_streaming_video_turn(self, turn: int) -> None:
        if self._stream_video_recorder is None:
            return
        self._stream_video_recorder.start_turn(turn)
        if self._stream_retain_turn_frames:
            for frames in self._video_frame_buffers.values():
                frames.clear()
            self._stream_buffer_start_index = self._video_frame_count

    def finish_streaming_video_turn(self) -> None:
        if self._stream_video_recorder is not None:
            self._stream_video_recorder.finish_turn()

    def has_streaming_video_capture(self) -> bool:
        return self._stream_video_recorder is not None

    def finalize_streaming_video_capture(self, output_dir: str | Path) -> dict[str, Any] | None:
        if self._stream_video_recorder is None:
            return None
        self._record_frames = False
        manifest = self._stream_video_recorder.finalize(output_dir)
        for frames in self._video_frame_buffers.values():
            frames.clear()
        return manifest

    def discard_streaming_video_capture(self) -> None:
        self._record_frames = False
        if self._stream_video_recorder is not None:
            self._stream_video_recorder.discard()
            self._stream_video_recorder = None
        for frames in self._video_frame_buffers.values():
            frames.clear()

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
        frame = self._camera_rgb("head_camera")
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
            if "external_ego" in self._video_frame_buffers:
                camera_names["external_ego"] = "egocentric_mirrored_camera"
        camera_frames = {
            key: self._camera_rgb(camera_name)
            for key, camera_name in camera_names.items()
        }
        stream_recorder = getattr(self, "_stream_video_recorder", None)
        if stream_recorder is not None:
            stream_recorder.append(camera_frames)
            if getattr(self, "_stream_retain_turn_frames", False):
                for key, frame in camera_frames.items():
                    self._video_frame_buffers[key].append(frame.copy())
        else:
            for key, frame in camera_frames.items():
                self._video_frame_buffers[key].append(frame.copy())
        self._video_frame_count = getattr(self, "_video_frame_count", 0) + 1

    def get_video_frames_by_camera(
        self, *, clear: bool = False
    ) -> dict[str, list[np.ndarray]]:
        """Return synchronized frames for cameras enabled by the mode.

        Fast and diagnostic modes contain the head and two wrist streams;
        full mode additionally contains the two external viewport streams.
        """

        if (
            getattr(self, "_stream_video_recorder", None) is None
            and not any(self._video_frame_buffers.values())
        ):
            self._record_frame()
        frames = {
            key: list(values)
            for key, values in self._video_frame_buffers.items()
        }
        if clear:
            for values in self._video_frame_buffers.values():
                values.clear()
            if getattr(self, "_stream_video_recorder", None) is None:
                self._video_frame_count = 0
                self._stream_buffer_start_index = 0
        return frames

    def get_video_frames(self, *, clear: bool = False) -> list[np.ndarray]:
        frames = list(self._frame_buffer)
        if clear:
            for values in self._video_frame_buffers.values():
                values.clear()
            if getattr(self, "_stream_video_recorder", None) is None:
                self._video_frame_count = 0
                self._stream_buffer_start_index = 0
        return frames

    def get_video_frame_count(self) -> int:
        return getattr(self, "_video_frame_count", len(self._frame_buffer))

    def get_video_frames_range(self, start: int, end: int) -> list[np.ndarray]:
        offset = (
            getattr(self, "_stream_buffer_start_index", 0)
            if getattr(self, "_stream_video_recorder", None)
            else 0
        )
        local_start = max(0, int(start) - offset)
        local_end = max(local_start, int(end) - offset)
        return [frame.copy() for frame in self._frame_buffer[local_start:local_end]]

    def get_wrist_video_frames(self, *, clear: bool = False) -> list[np.ndarray]:
        frames = list(self._wrist_frame_buffer)
        if clear:
            self._wrist_frame_buffer.clear()
        return frames

    def get_wrist_video_frames_range(self, start: int, end: int) -> list[np.ndarray]:
        offset = (
            getattr(self, "_stream_buffer_start_index", 0)
            if getattr(self, "_stream_video_recorder", None)
            else 0
        )
        local_start = max(0, int(start) - offset)
        local_end = max(local_start, int(end) - offset)
        return [frame.copy() for frame in self._wrist_frame_buffer[local_start:local_end]]

    def close(self) -> None:
        if self._stream_video_recorder is not None:
            self._stream_video_recorder.discard()
            self._stream_video_recorder = None
        if hasattr(self.env, "close"):
            from isaaclab.sensors import TiledCamera

            # Replicator detach deletes prims and invokes their view callbacks.
            # Do it while the scene still owns those views: env.close() drops
            # the scene and runs cyclic GC, where weak callback targets may
            # already be gone before TiledCamera.__del__ detaches annotators.
            for sensor in self.env.scene.sensors.values():
                if isinstance(sensor, TiledCamera):
                    for annotator in sensor._annotators.values():
                        annotator.detach(sensor.render_product_paths)
                    sensor._annotators.clear()
            self.env.close()


__all__ = [
    "IsaacLift2Runtime",
    "configure_lift2_runtime",
]
