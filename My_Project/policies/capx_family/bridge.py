"""CaP-X bridge for an existing single-environment RoboLab Lift2 scene.

This module deliberately contains no task skills.  It adapts RoboLab's
IsaacLab Gym environment to CaP-X's low-level ``BaseEnv`` contract and ports
the existing non-privileged ``FrankaControlApi`` surface to Lift2's absolute
IK action terms.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.spatial.transform import Rotation

from capx.envs.base import BaseEnv


@dataclass
class _LaunchConfig:
    env_cfg_type: type
    device: str = "cuda:0"
    instruction_type: str = "default"
    renderer: str = "realtime"
    rendering_mode: str | None = None


_LAUNCH_CONFIG: _LaunchConfig | None = None


def configure_bridge(
    env_cfg_type: type,
    *,
    device: str = "cuda:0",
    instruction_type: str = "default",
    renderer: str = "realtime",
    rendering_mode: str | None = None,
) -> None:
    """Configure the env factory used by the YAML-instantiated bridge.

    CaP-X instantiates its low-level environment from YAML.  RoboLab registers
    the task only after IsaacSim has launched, so the thin launcher stores the
    generated EnvCfg type here before entering the CaP-X runner.
    """

    global _LAUNCH_CONFIG
    _LAUNCH_CONFIG = _LaunchConfig(
        env_cfg_type=env_cfg_type,
        device=device,
        instruction_type=instruction_type,
        renderer=renderer,
        rendering_mode=rendering_mode,
    )


def _enable_depth_cameras(env_cfg: Any) -> None:
    """Request metric depth from every configured IsaacLab camera."""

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


class RoboLabLift2Env(BaseEnv):
    """Wrap one existing RoboLab Lift2 env for CaP-X code execution.

    The wrapped environment remains the source of scene state, observations,
    physics, reward, and termination.  This class only repacks sensor data and
    translates the original CaP-X control calls to RoboLab action terms.
    """

    privileged = False

    def __init__(
        self,
        max_steps: int | None = None,
        privileged: bool = False,
        enable_render: bool = True,
        viser_debug: bool = False,
        primary_camera: str = "over_shoulder_left_camera",
        wrist_camera: str = "left_wrist_camera",
        tcp_offset: tuple[float, float, float] = (0.145, 0.0, 0.0),
    ) -> None:
        super().__init__()
        if _LAUNCH_CONFIG is None:
            raise RuntimeError(
                "RoboLabLift2Env is not configured. Run it through "
                "policies/capx_family/evaluate_lift2.py."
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
            policy="capx",
            renderer=_LAUNCH_CONFIG.renderer,
            rendering_mode=_LAUNCH_CONFIG.rendering_mode,
        )
        schema = getattr(env_cfg, "robot_action_schema", None)
        if schema is None or schema.mode != "absolute_ik":
            mode = None if schema is None else schema.mode
            raise ValueError(f"CaP-X Lift2 bridge requires absolute_ik, got {mode!r}")
        if env.num_envs != 1:
            raise ValueError(f"CaP-X bridge requires num_envs=1, got {env.num_envs}")

        self.env = env
        self.env_cfg = env_cfg
        self.schema = schema
        self._torch = torch
        self._math = math_utils
        self._primary_camera_name = primary_camera
        self._wrist_camera_name = wrist_camera
        self._tcp_offset = torch.tensor(tcp_offset, dtype=torch.float32, device=env.device).reshape(1, 3)
        self.privileged = bool(privileged)
        self.enable_render = bool(enable_render)
        self.viser_debug = bool(viser_debug)

        self._term_slices = self._action_term_slices()
        self._action = None
        self._last_obs: dict[str, Any] | None = None
        self._last_reward = 0.0
        self._last_terminated = False
        self._last_truncated = False
        self._sim_step_count = 0
        env_limit = int(getattr(env, "max_episode_length", 999999))
        self.max_steps = int(max_steps) if max_steps is not None else env_limit

        self._record_frames = False
        self._record_wrist = False
        self._frame_buffer: list[np.ndarray] = []
        self._wrist_frame_buffer: list[np.ndarray] = []
        self._home_tcp_poses: dict[str, tuple[np.ndarray, np.ndarray]] = {}

        # Attributes used only by CaP-X's optional visualization path.
        self.cube_center = None
        self.cube_rot = None
        self.cube_points = None
        self.cube_color = None
        self.grasp_sample = None
        self.grasp_scores = None
        self.grasp_contact_pts = None
        self.grasp_sample_tf = None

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

        # Absolute-IK actions hold the currently controlled link pose in robot-root frame.
        for arm in self.schema.arms:
            term_name = self.schema.arm_term(arm)
            term = self.env.action_manager.get_term(term_name)
            pos_b, quat_b = term._compute_frame_pose()
            action[:, self._term_slice(term_name, 7)] = torch.cat((pos_b, quat_b), dim=-1)

        # Binary gripper convention is 0=closed, 1=open.
        for arm in self.schema.arms:
            gripper_name = self.schema.gripper_term(arm)
            term = self.env.action_manager.get_term(gripper_name)
            joint_ids = getattr(term, "_joint_ids", None)
            if joint_ids is not None:
                opening = robot.data.joint_pos[:, joint_ids].mean(dim=1, keepdim=True)
                max_open = max(float(opening.abs().max().item()), 0.044)
                action[:, self._term_slice(gripper_name, 1)] = (opening / max_open).clamp(0.0, 1.0)
        return action

    def _camera(self, preferred_name: str):
        sensors = self.env.scene.sensors
        if preferred_name in sensors:
            return sensors[preferred_name]
        for sensor in sensors.values():
            output = getattr(getattr(sensor, "data", None), "output", {}) or {}
            if "rgb" in output:
                return sensor
        raise RuntimeError("RoboLab scene exposes no RGB camera sensor")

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
        depth[~np.isfinite(depth)] = np.nan

        intrinsics = _to_numpy(sensor.data.intrinsic_matrices[0]).astype(np.float64, copy=False)
        position = _to_numpy(sensor.data.pos_w[0]).astype(np.float64, copy=False)
        quat_wxyz = _to_numpy(sensor.data.quat_w_ros[0]).astype(np.float64, copy=False)
        pose = np.concatenate((position, quat_wxyz))
        pose_mat = np.eye(4, dtype=np.float64)
        pose_mat[:3, :3] = Rotation.from_quat(quat_wxyz[[1, 2, 3, 0]]).as_matrix()
        pose_mat[:3, 3] = position
        return {
            "images": {"rgb": rgb, "depth": depth},
            "intrinsics": intrinsics,
            "pose": pose,
            "pose_mat": pose_mat,
        }

    def _gripper_fraction(self, arm: str) -> float:
        term = self.env.action_manager.get_term(self.schema.gripper_term(arm))
        joint_ids = getattr(term, "_joint_ids", None)
        if joint_ids is None:
            return 0.0
        positions = self.env.scene["robot"].data.joint_pos[0, joint_ids]
        return float((positions.mean() / 0.044).clamp(0.0, 1.0).item())

    def _tcp_pose_world(self, arm: str = "left") -> tuple[np.ndarray, np.ndarray]:
        term = self.env.action_manager.get_term(self.schema.arm_term(arm))
        pos_b, quat_b = term._compute_frame_pose()
        robot = self.env.scene["robot"]
        pos_w, quat_w = self._math.combine_frame_transforms(
            robot.data.root_pos_w[:, :3], robot.data.root_quat_w, pos_b, quat_b
        )
        tcp_pos_w = pos_w + self._math.quat_apply(quat_w, self._tcp_offset)
        return _to_numpy(tcp_pos_w[0]), _to_numpy(quat_w[0])

    def get_observation(self) -> dict[str, Any]:
        camera_obs = self._camera_observation(self._primary_camera_name)
        robot = self.env.scene["robot"]
        left_term = self.env.action_manager.get_term(self.schema.arm_term("left"))
        left_joint_ids = getattr(left_term, "_joint_ids", None)
        if left_joint_ids is None:
            left_joints = np.empty((0,), dtype=np.float32)
        else:
            left_joints = _to_numpy(robot.data.joint_pos[0, left_joint_ids]).astype(np.float32)
        tcp_pos, tcp_quat = self._tcp_pose_world("left")
        gripper = self._gripper_fraction("left")
        return {
            "robot0_robotview": camera_obs,
            "robot_joint_pos": np.concatenate((left_joints, np.array([gripper], dtype=np.float32))),
            "robot_cartesian_pos": np.concatenate((tcp_pos, tcp_quat, np.array([gripper]))),
        }

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        if hasattr(self.env, "reset_eval_state"):
            self.env.reset_eval_state()
        self._last_obs, info = self.env.reset(seed=seed)
        self._last_reward = 0.0
        self._last_terminated = False
        self._last_truncated = False
        self._sim_step_count = 0
        self._action = self._make_hold_action()
        self._home_tcp_poses = {arm: self._tcp_pose_world(arm) for arm in self.schema.arms}
        return self.get_observation(), info

    def _update_step_result(self, result) -> None:
        obs, reward, terminated, truncated, _info = result
        self._last_obs = obs
        self._last_reward = float(self._torch.as_tensor(reward).flatten()[0].item())
        self._last_terminated = bool(self._torch.as_tensor(terminated).flatten()[0].item())
        self._last_truncated = bool(self._torch.as_tensor(truncated).flatten()[0].item())
        self._sim_step_count += 1
        if self._record_frames:
            self._record_frame()

    def _step_once(self) -> None:
        if self._action is None:
            self._action = self._make_hold_action()
        self._update_step_result(self.env.step(self._action.clone()))

    def step(self, action):
        tensor = self._torch.as_tensor(action, dtype=self._torch.float32, device=self.env.device)
        if tensor.ndim == 1:
            tensor = tensor.unsqueeze(0)
        self._action = tensor
        result = self.env.step(tensor)
        self._update_step_result(result)
        return self.get_observation(), self.compute_reward(), self._last_terminated, self._last_truncated, result[4]

    def _set_gripper(self, fraction: float) -> None:
        self._action[:, self._term_slice(self.schema.gripper_term("left"), 1)] = float(np.clip(fraction, 0.0, 1.0))

    def _set_gripper_arm1(self, fraction: float) -> None:
        self._action[:, self._term_slice(self.schema.gripper_term("right"), 1)] = float(np.clip(fraction, 0.0, 1.0))

    def move_tcp_to_pose(
        self,
        position: np.ndarray,
        quaternion_wxyz: np.ndarray,
        *,
        arm: str = "left",
        z_approach: float = 0.0,
        max_steps: int = 240,
        position_tolerance: float = 0.015,
        rotation_tolerance_deg: float = 8.0,
    ) -> None:
        position = np.asarray(position, dtype=np.float64).reshape(3)
        quaternion_wxyz = np.asarray(quaternion_wxyz, dtype=np.float64).reshape(4)
        quaternion_wxyz = quaternion_wxyz / np.linalg.norm(quaternion_wxyz)

        targets = []
        if z_approach:
            rot = Rotation.from_quat(quaternion_wxyz[[1, 2, 3, 0]])
            targets.append(position + rot.apply(np.array([0.0, 0.0, -float(z_approach)])))
        targets.append(position)
        for target in targets:
            self._move_tcp_target(
                target,
                quaternion_wxyz,
                arm=arm,
                max_steps=max_steps,
                position_tolerance=position_tolerance,
                rotation_tolerance_deg=rotation_tolerance_deg,
            )

    def _move_tcp_target(
        self,
        position: np.ndarray,
        quaternion_wxyz: np.ndarray,
        *,
        arm: str,
        max_steps: int,
        position_tolerance: float,
        rotation_tolerance_deg: float,
    ) -> None:
        torch = self._torch
        target_pos_w = torch.tensor(position, dtype=torch.float32, device=self.env.device).reshape(1, 3)
        target_quat_w = torch.tensor(quaternion_wxyz, dtype=torch.float32, device=self.env.device).reshape(1, 4)
        control_pos_w = target_pos_w - self._math.quat_apply(target_quat_w, self._tcp_offset)
        robot = self.env.scene["robot"]
        pos_b, quat_b = self._math.subtract_frame_transforms(
            robot.data.root_pos_w[:, :3], robot.data.root_quat_w, control_pos_w, target_quat_w
        )
        self._action[:, self._term_slice(self.schema.arm_term(arm), 7)] = torch.cat((pos_b, quat_b), dim=-1)

        rot_tolerance = np.deg2rad(rotation_tolerance_deg)
        for _ in range(max_steps):
            self._step_once()
            actual_pos, actual_quat = self._tcp_pose_world(arm)
            pos_error = np.linalg.norm(actual_pos - position)
            quat_dot = float(np.clip(abs(np.dot(actual_quat, quaternion_wxyz)), 0.0, 1.0))
            rot_error = 2.0 * np.arccos(quat_dot)
            if pos_error <= position_tolerance and rot_error <= rot_tolerance:
                break
            if self._last_terminated or self._last_truncated:
                break

    def home_pose(self, arm: str = "left") -> None:
        if arm not in self._home_tcp_poses:
            raise ValueError(f"No reset pose recorded for arm {arm!r}")
        position, quaternion = self._home_tcp_poses[arm]
        self.move_tcp_to_pose(position, quaternion, arm=arm)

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
            self._frame_buffer.clear()
            self._wrist_frame_buffer.clear()
        if enabled:
            self._record_frame()

    def _record_frame(self) -> None:
        self._frame_buffer.append(self.render().copy())
        if self._record_wrist:
            wrist = self.render_wrist()
            if wrist is not None:
                self._wrist_frame_buffer.append(wrist.copy())

    def get_video_frames(self, *, clear: bool = False) -> list[np.ndarray]:
        frames = [frame.copy() for frame in self._frame_buffer]
        if clear:
            self._frame_buffer.clear()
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


def register_lift2_capx_api() -> None:
    """Port the existing FrankaControlApi surface to Lift2 control actions."""

    from capx.integrations.base_api import register_api
    from capx.integrations.franka.control import FrankaControlApi

    class Lift2FrankaControlApi(FrankaControlApi):
        """The original non-privileged CaP-X Franka API with a Lift2 backend."""

        def goto_pose(
            self,
            position: np.ndarray,
            quaternion_wxyz: np.ndarray,
            z_approach: float = 0.0,
        ) -> None:
            # CaP-X/Contact-GraspNet expresses grasp orientation in the Panda
            # hand frame: +Z points from the hand toward the grasp center and
            # the fingers open along +/-Y.  Lift2's gripper-center frame uses
            # +X toward the grasp center and the same +/-Y opening axis.  The
            # fixed -90 degree local-Y rotation maps those two physical frames:
            # Lift2 +X -> Panda +Z, Lift2 +Y -> Panda +Y.
            position = np.asarray(position, dtype=np.float64).reshape(3)
            capx_quaternion_wxyz = np.asarray(
                quaternion_wxyz, dtype=np.float64
            ).reshape(4)
            capx_quaternion_wxyz /= np.linalg.norm(capx_quaternion_wxyz)
            capx_rotation = Rotation.from_quat(
                capx_quaternion_wxyz[[1, 2, 3, 0]]
            )
            lift2_rotation = capx_rotation * Rotation.from_euler(
                "y", -90.0, degrees=True
            )
            lift2_quaternion_xyzw = lift2_rotation.as_quat()
            lift2_quaternion_wxyz = lift2_quaternion_xyzw[[3, 0, 1, 2]]

            # Preserve CaP-X's native z_approach semantics in the original
            # Panda grasp frame, then send only robot-frame poses downstream.
            if z_approach:
                approach_position = position + capx_rotation.apply(
                    np.array([0.0, 0.0, -float(z_approach)])
                )
                self._env.move_tcp_to_pose(
                    approach_position, lift2_quaternion_wxyz
                )
            self._env.move_tcp_to_pose(position, lift2_quaternion_wxyz)

        def home_pose(self) -> None:
            """Return the default Lift2 arm to its episode reset TCP pose."""

            self._env.home_pose("left")

    # CaP-X builds the model-facing tool description with inspect.getdoc() on
    # the bound callable returned by functions().  Reuse the native text
    # exactly; overriding the backend must not silently reduce the API contract.
    Lift2FrankaControlApi.goto_pose.__doc__ = FrankaControlApi.goto_pose.__doc__

    # Keep the YAML/API name and functions() surface identical to the native
    # CaP-X profile.  Only the robot-specific motion backend is replaced.
    register_api("FrankaControlApi", lambda env: Lift2FrankaControlApi(env, use_sam3=True))


__all__ = [
    "RoboLabLift2Env",
    "configure_bridge",
    "register_lift2_capx_api",
]
