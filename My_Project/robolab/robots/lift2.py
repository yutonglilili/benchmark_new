# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import os
from collections.abc import Sequence

import isaaclab.sim as sim_utils
import isaaclab.utils.math as math_utils
import torch
import warp as wp
from isaaclab.actuators import ImplicitActuatorCfg
from isaaclab.controllers.differential_ik_cfg import DifferentialIKControllerCfg
from isaaclab.assets import ArticulationCfg
from isaaclab.envs import ManagerBasedRLEnv
from isaaclab.envs.mdp.actions.actions_cfg import DifferentialInverseKinematicsActionCfg, JointPositionActionCfg
from isaaclab.envs.mdp.actions.task_space_actions import DifferentialInverseKinematicsAction
from isaaclab.managers import ObservationGroupCfg as ObsGroup
from isaaclab.managers.action_manager import ActionTerm, ActionTermCfg
from isaaclab.managers import ObservationTermCfg as ObsTerm
from isaaclab.managers import SceneEntityCfg
from isaaclab.sensors import TiledCameraCfg
from isaaclab.utils import configclass, noise

from robolab.constants import ROBOTS_DIR
from robolab.core.motion.lift2_model import LIFT2_NAVIGATION_ARM_HOME
from robolab.robots.action_schema import RobotActionSchema
from robolab.robots.droid import (
    BinaryJointPositionZeroToOneAction,
    BinaryJointPositionZeroToOneActionCfg,
)

LIFT2_USD_PATH = os.path.join(ROBOTS_DIR, "ARX-lift2", "usd", "lift2", "lift2.usda")
LIFT2_ROBOT_PRIM_PATH = "{ENV_REGEX_NS}/robot"
LIFT2_ARTICULATION_ROOT_PRIM_PATH = "/Geometry/base_link"

LIFT_JOINT_NAMES = ["joint4"]
LEFT_ARM_JOINT_NAMES = [
    "left_joint11",
    "left_joint12",
    "left_joint13",
    "left_joint14",
    "left_joint15",
    "left_joint16",
]
LEFT_GRIPPER_JOINT_NAMES = ["left_joint17", "left_joint18"]
RIGHT_ARM_JOINT_NAMES = [
    "right_joint21",
    "right_joint22",
    "right_joint23",
    "right_joint24",
    "right_joint25",
    "right_joint26",
]
RIGHT_GRIPPER_JOINT_NAMES = ["right_joint27", "right_joint28"]
BASE_JOINT_NAMES = ["joint1", "joint2", "joint3"]
LEFT_EE_BODY_NAME = "left_link16"
RIGHT_EE_BODY_NAME = "right_link26"
LEFT_WRIST_CAMERA_PARENT = "left_link16"
RIGHT_WRIST_CAMERA_PARENT = "right_link26"
HEAD_CAMERA_PARENT = "body4"

DEFAULT_LIFT_JOINT_POSITION = 0.1
# Match the authored prismatic-joint upper limit.  Stopping at 40 mm per
# finger leaves wide objects touching the added inner contact pads even after
# an open command, so a subsequent wrist retreat can drag a placed object.
GRIPPER_OPEN = 0.044
GRIPPER_CLOSE = 0.0
LIFT2_ARM_VELOCITY_SCALE = float(os.environ.get("ROBOLAB_LIFT2_ARM_VELOCITY_SCALE", "6.0"))
LIFT2_GRIPPER_VELOCITY_SCALE = float(os.environ.get("ROBOLAB_LIFT2_GRIPPER_VELOCITY_SCALE", "4.0"))
LIFT2_GRIPPER_EFFORT_SCALE = float(os.environ.get("ROBOLAB_LIFT2_GRIPPER_EFFORT_SCALE", "25.0"))
# High-precision implicit-drive gains.  The Lift2 carriage supports both arms,
# so its previous 18 kN/m drive had about 9 mm of gravity-induced steady-state
# error.  Damping is raised with stiffness to retain an overdamped response.
LIFT2_LIFT_STIFFNESS = float(os.environ.get("ROBOLAB_LIFT2_LIFT_STIFFNESS", "300000.0"))
LIFT2_LIFT_DAMPING = float(os.environ.get("ROBOLAB_LIFT2_LIFT_DAMPING", "8000.0"))
# Wheel joints are position/velocity held when the base command is zero.  A
# finite position gain is required; damping alone still lets arm reaction
# forces roll the platform during arm-only motions.
LIFT2_WHEEL_STIFFNESS = float(os.environ.get("ROBOLAB_LIFT2_WHEEL_STIFFNESS", "400.0"))
LIFT2_WHEEL_DAMPING = float(os.environ.get("ROBOLAB_LIFT2_WHEEL_DAMPING", "40.0"))
# The two arms are dynamically coupled through the shared carriage.  This is
# a position-servo hold, not a fixed-joint or gravity-compensation shortcut:
# the values were selected from a real single-arm loaded-hold trace to keep the
# non-commanded arm within the public control tolerance without torque clipping.
LIFT2_ARM_STIFFNESS = float(os.environ.get("ROBOLAB_LIFT2_ARM_STIFFNESS", "10000.0"))
LIFT2_ARM_DAMPING = float(os.environ.get("ROBOLAB_LIFT2_ARM_DAMPING", "500.0"))
# Benchmark grasps intentionally favor retention over force realism.  The
# close target remains active after contact.  The pad geometry provides the
# retention surface; the drive should hold it firmly without overwhelming the
# contact solver, visibly tunnelling through a small rigid object, or squeezing
# a round object out of an imperfectly centred grasp.  With the USD joint's
# 12-N authored limit these defaults cap each finger at 300 N.
LIFT2_GRIPPER_STIFFNESS = float(os.environ.get("ROBOLAB_LIFT2_GRIPPER_STIFFNESS", "12000.0"))
LIFT2_GRIPPER_DAMPING = float(os.environ.get("ROBOLAB_LIFT2_GRIPPER_DAMPING", "400.0"))
LIFT2_WHEEL_RADIUS = 0.075
LIFT2_WHEEL_POSITIONS_XY = ((0.15361, 0.29246), (0.15361, -0.29245), (-0.35293, 0.0))
LIFT2_WHEEL_AXES_XY = ((0.5, 0.8660254), (0.5, -0.8660254), (-1.0, 0.0))
# The third omni wheel in the new USD needs an opposite drive sign to produce
# the same lateral motion as the first two wheels.
LIFT2_WHEEL_JOINT_SIGNS = (1.0, 1.0, -1.0)


class Lift2ContinuousGripperAction(BinaryJointPositionZeroToOneAction):
    """Map one close fraction continuously onto both Lift2 finger joints.

    The public action width remains one scalar per gripper. Values 0 and 1
    retain the existing open/close semantics, while an intermediate value can
    hold the finger spacing measured at first bilateral object contact.
    """

    def process_actions(self, actions: torch.Tensor):
        self._raw_actions[:] = actions
        close_fraction = torch.clamp(
            actions.to(self._open_command.dtype), 0.0, 1.0
        )
        self._processed_actions = self._open_command + close_fraction * (
            self._close_command - self._open_command
        )
        if self.cfg.clip is not None:
            self._processed_actions = torch.clamp(
                self._processed_actions,
                min=self._clip[:, :, 0],
                max=self._clip[:, :, 1],
            )


@configclass
class Lift2ContinuousGripperActionCfg(BinaryJointPositionZeroToOneActionCfg):
    class_type = Lift2ContinuousGripperAction

_LIFT2_WRIST_CAMERA_SPAWN = sim_utils.PinholeCameraCfg(
    focal_length=2.8,
    focus_distance=28.0,
    horizontal_aperture=5.376,
    vertical_aperture=3.024,
)

_LIFT2_HEAD_CAMERA_SPAWN = sim_utils.PinholeCameraCfg(
    focal_length=2.8,
    focus_distance=28.0,
    horizontal_aperture=5.376,
    vertical_aperture=3.024,
)

# Full-scene Lift2 control/render runs at 15 Hz (120 Hz physics with
# decimation=8).  Updating each of three RTX cameras every other control frame
# preserves useful 7.5 FPS observations/video while avoiding redundant renders
# during long motion-tool calls.
_LIFT2_CAMERA_UPDATE_PERIOD_S = 2.0 / 15.0

# Native render-product size, shared by RGB and depth. Intrinsics are derived
# by Isaac from this size and the camera optics; downstream consumers must use
# those intrinsics and the returned array shape, not rescale recorded images.
LIFT2_CAMERA_WIDTH = 160
LIFT2_CAMERA_HEIGHT = 120

_LEFT_WRIST_CAMERA = TiledCameraCfg(
    prim_path=f"{{ENV_REGEX_NS}}/robot/Geometry/{LEFT_WRIST_CAMERA_PARENT}/left_wrist_camera",
    height=LIFT2_CAMERA_HEIGHT,
    width=LIFT2_CAMERA_WIDTH,
    data_types=["rgb", "distance_to_image_plane"],
    update_period=_LIFT2_CAMERA_UPDATE_PERIOD_S,
    debug_vis=False,
    spawn=_LIFT2_WRIST_CAMERA_SPAWN,
    offset=TiledCameraCfg.OffsetCfg(
        # From URDF: left_link16 -> left_camera_support -> left_camera.
        pos=(0.0835, 0.0, 0.0685),
        # Optical frame looks at left_gripper_center, keeping robot +Z upright.
        rot=(0.6603226128, 0.2529309134, -0.2529309134, -0.6603226128),
        convention="opengl",
    ),
)

_RIGHT_WRIST_CAMERA = TiledCameraCfg(
    prim_path=f"{{ENV_REGEX_NS}}/robot/Geometry/{RIGHT_WRIST_CAMERA_PARENT}/right_wrist_camera",
    height=LIFT2_CAMERA_HEIGHT,
    width=LIFT2_CAMERA_WIDTH,
    data_types=["rgb", "distance_to_image_plane"],
    update_period=_LIFT2_CAMERA_UPDATE_PERIOD_S,
    debug_vis=False,
    spawn=_LIFT2_WRIST_CAMERA_SPAWN,
    offset=TiledCameraCfg.OffsetCfg(
        # From URDF: right_link26 -> right_camera_support -> right_camera.
        pos=(0.0835, 0.0, 0.0685),
        # Optical frame looks at right_gripper_center, keeping robot +Z upright.
        rot=(0.6603226128, 0.2529309134, -0.2529309134, -0.6603226128),
        convention="opengl",
    ),
)

_HEAD_CAMERA = TiledCameraCfg(
    prim_path=f"{{ENV_REGEX_NS}}/robot/Geometry/{HEAD_CAMERA_PARENT}/head_camera",
    height=LIFT2_CAMERA_HEIGHT,
    width=LIFT2_CAMERA_WIDTH,
    data_types=["rgb", "distance_to_image_plane"],
    update_period=_LIFT2_CAMERA_UPDATE_PERIOD_S,
    debug_vis=False,
    spawn=_LIFT2_HEAD_CAMERA_SPAWN,
    offset=TiledCameraCfg.OffsetCfg(
        # Current ARX-lift2 URDF/USD does not expose a named head camera frame.
        # Body4 is the lift carriage; this heuristic view should be replaced
        # once the head camera link/joint is authored in the robot model.
        pos=(0.15, 0.0, 0.55),
        # Look 48 degrees below the base-forward axis.  The previous ~40 degree
        # heuristic put objects at valid close docking poses on the bottom image
        # boundary, where SAM3 became unreliable despite clear RGB visibility.
        rot=(0.66014105, 0.25340441, -0.25340441, -0.66014105),
        convention="opengl",
    ),
)


def _to_torch(value):
    if isinstance(value, torch.Tensor):
        return value
    return wp.to_torch(value)


def _joint_pos(env: ManagerBasedRLEnv, joint_names: list[str], asset_cfg: SceneEntityCfg) -> torch.Tensor:
    robot = env.scene[asset_cfg.name]
    joint_indices = [i for i, name in enumerate(robot.data.joint_names) if name in joint_names]
    return _to_torch(robot.data.joint_pos)[:, joint_indices]


def left_arm_joint_pos(env: ManagerBasedRLEnv, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot")) -> torch.Tensor:
    return _joint_pos(env, LEFT_ARM_JOINT_NAMES, asset_cfg)


def right_arm_joint_pos(env: ManagerBasedRLEnv, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot")) -> torch.Tensor:
    return _joint_pos(env, RIGHT_ARM_JOINT_NAMES, asset_cfg)


def left_gripper_pos(env: ManagerBasedRLEnv, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot")) -> torch.Tensor:
    return _joint_pos(env, LEFT_GRIPPER_JOINT_NAMES, asset_cfg) / GRIPPER_OPEN


def right_gripper_pos(env: ManagerBasedRLEnv, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot")) -> torch.Tensor:
    return _joint_pos(env, RIGHT_GRIPPER_JOINT_NAMES, asset_cfg) / GRIPPER_OPEN


def lift_joint_pos(env: ManagerBasedRLEnv, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot")) -> torch.Tensor:
    return _joint_pos(env, LIFT_JOINT_NAMES, asset_cfg)


def base_joint_pos(env: ManagerBasedRLEnv, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot")) -> torch.Tensor:
    return _joint_pos(env, BASE_JOINT_NAMES, asset_cfg)


class Lift2BaseXYYawAction(ActionTerm):
    """Drive the omni base while constraining its root to planar SE(2) motion."""

    cfg: "Lift2BaseXYYawActionCfg"

    def __init__(self, cfg: "Lift2BaseXYYawActionCfg", env: ManagerBasedRLEnv):
        super().__init__(cfg, env)
        self._joint_ids, self._joint_names = self._asset.find_joints(cfg.joint_names, preserve_order=True)
        if len(self._joint_ids) != 3:
            raise ValueError(f"Lift2 base action expected 3 wheel joints, got {self._joint_names}")

        wheel_axes = torch.tensor(cfg.wheel_axes_xy, dtype=torch.float32, device=self.device)
        wheel_positions = torch.tensor(cfg.wheel_positions_xy, dtype=torch.float32, device=self.device)
        rolling_dirs = torch.stack((-wheel_axes[:, 1], wheel_axes[:, 0]), dim=1)
        self._rolling_dirs = rolling_dirs
        self._wheel_positions = wheel_positions
        self._wheel_joint_signs = torch.tensor(
            cfg.wheel_joint_signs, dtype=torch.float32, device=self.device
        ).unsqueeze(0)
        self._scale = torch.tensor(cfg.scale, dtype=torch.float32, device=self.device).unsqueeze(0)
        self._raw_actions = torch.zeros(self.num_envs, self.action_dim, device=self.device)
        self._processed_actions = torch.zeros_like(self._raw_actions)
        self._wheel_velocity_targets = torch.zeros(self.num_envs, 3, device=self.device)
        self._wheel_position_targets = self._asset.data.joint_pos[:, self._joint_ids].clone()
        self._base_is_moving = torch.zeros(
            self.num_envs, dtype=torch.bool, device=self.device
        )
        initial_yaw = self._root_yaw()
        self._target_yaw = initial_yaw.clone()
        self._locked_root_xy = self._asset.data.root_pos_w[:, :2].clone()
        self._locked_root_yaw = initial_yaw.clone()
        self._root_height = self._asset.data.root_pos_w[:, 2:3].clone()

    def _root_yaw(self) -> torch.Tensor:
        return torch.stack(
            math_utils.euler_xyz_from_quat(self._asset.data.root_quat_w), dim=-1
        )[:, 2:3]

    def _constrain_root_to_plane(self) -> torch.Tensor:
        """Lock root Z/roll/pitch and return its yaw-only world orientation."""

        current_yaw = self._root_yaw()
        yaw = torch.where(
            self._base_is_moving.unsqueeze(1), current_yaw, self._locked_root_yaw
        )
        current_xy = self._asset.data.root_pos_w[:, :2]
        root_xy = torch.where(
            self._base_is_moving.unsqueeze(1), current_xy, self._locked_root_xy
        )
        zeros = torch.zeros_like(yaw[:, 0])
        planar_quat = math_utils.quat_from_euler_xyz(zeros, zeros, yaw[:, 0])
        root_pose = torch.cat(
            (
                root_xy,
                self._root_height,
                planar_quat,
            ),
            dim=1,
        )
        self._asset.write_root_pose_to_sim(root_pose)
        return planar_quat

    @property
    def action_dim(self) -> int:
        return 3

    @property
    def raw_actions(self) -> torch.Tensor:
        return self._raw_actions

    @property
    def processed_actions(self) -> torch.Tensor:
        return self._processed_actions

    def process_actions(self, actions: torch.Tensor):
        self._raw_actions[:] = actions
        self._processed_actions = self._raw_actions * self._scale
        moving = torch.any(torch.abs(self._processed_actions) > 1.0e-6, dim=1)
        newly_stationary = self._base_is_moving & ~moving
        if torch.any(newly_stationary):
            # Capture the stop position once when navigation ends, then retain
            # that target. Re-anchoring every cycle would allow external forces
            # to ratchet the wheels slowly away from the locked position.
            current = self._asset.data.joint_pos[:, self._joint_ids]
            self._wheel_position_targets[newly_stationary] = current[newly_stationary]
            self._locked_root_xy[newly_stationary] = self._asset.data.root_pos_w[
                newly_stationary, :2
            ]
            self._locked_root_yaw[newly_stationary] = self._root_yaw()[
                newly_stationary
            ]
        self._wheel_velocity_targets[~moving] = 0.0
        self._base_is_moving = moving
        self._target_yaw = math_utils.wrap_to_pi(
            self._target_yaw
            + self._processed_actions[:, 2:3] * self._env.step_dt
        )

    def apply_actions(self):
        planar_root_quat = self._constrain_root_to_plane()
        vx = self._processed_actions[:, 0:1]
        vy = self._processed_actions[:, 1:2]
        wz = self._processed_actions[:, 2:3]
        contact_velocity_x = vx - wz * self._wheel_positions[:, 1].unsqueeze(0)
        contact_velocity_y = vy + wz * self._wheel_positions[:, 0].unsqueeze(0)
        self._wheel_velocity_targets = -(
            contact_velocity_x * self._rolling_dirs[:, 0].unsqueeze(0)
            + contact_velocity_y * self._rolling_dirs[:, 1].unsqueeze(0)
        ) / self.cfg.wheel_radius
        self._wheel_velocity_targets *= self._wheel_joint_signs
        self._wheel_velocity_targets = torch.clamp(
            self._wheel_velocity_targets,
            min=-self.cfg.max_wheel_speed,
            max=self.cfg.max_wheel_speed,
        )
        dt = self._env.physics_dt
        self._wheel_position_targets = self._wheel_position_targets + self._wheel_velocity_targets * dt
        self._asset.set_joint_position_target(self._wheel_position_targets, joint_ids=self._joint_ids)
        self._asset.set_joint_velocity_target(self._wheel_velocity_targets, joint_ids=self._joint_ids)

        local_linear_velocity = torch.cat((vx, vy, torch.zeros_like(vx)), dim=1)
        world_linear_velocity = math_utils.quat_apply(
            planar_root_quat, local_linear_velocity
        )
        # Start from zero so contacts cannot accumulate forbidden Z velocity or
        # roll/pitch angular velocity. Only world XY and yaw are permitted.
        root_velocity = torch.zeros_like(self._asset.data.root_com_vel_w)
        root_velocity[:, :2] = world_linear_velocity[:, :2]
        yaw_error = math_utils.wrap_to_pi(self._target_yaw - self._root_yaw())
        heading_correction = torch.clamp(
            self.cfg.heading_stiffness * yaw_error,
            min=-self.cfg.max_heading_correction,
            max=self.cfg.max_heading_correction,
        )
        root_velocity[:, 5:6] = wz + heading_correction
        self._asset.write_root_velocity_to_sim(root_velocity)

    def reset(self, env_ids: Sequence[int] | None = None) -> None:
        env_ids = slice(None) if env_ids is None else env_ids
        self._raw_actions[env_ids] = 0.0
        self._processed_actions[env_ids] = 0.0
        self._wheel_velocity_targets[env_ids] = 0.0
        self._wheel_position_targets[env_ids] = self._asset.data.joint_pos[env_ids][:, self._joint_ids]
        self._base_is_moving[env_ids] = False
        current_yaw = self._root_yaw()
        self._target_yaw[env_ids] = current_yaw[env_ids]
        self._locked_root_xy[env_ids] = self._asset.data.root_pos_w[env_ids, :2]
        self._locked_root_yaw[env_ids] = current_yaw[env_ids]
        self._root_height[env_ids] = self._asset.data.root_pos_w[env_ids, 2:3]


@configclass
class Lift2BaseXYYawActionCfg(ActionTermCfg):
    class_type: type[ActionTerm] = Lift2BaseXYYawAction
    asset_name: str = "robot"
    joint_names: list[str] = BASE_JOINT_NAMES
    wheel_radius: float = LIFT2_WHEEL_RADIUS
    wheel_positions_xy: tuple[tuple[float, float], ...] = LIFT2_WHEEL_POSITIONS_XY
    wheel_axes_xy: tuple[tuple[float, float], ...] = LIFT2_WHEEL_AXES_XY
    wheel_joint_signs: tuple[float, float, float] = LIFT2_WHEEL_JOINT_SIGNS
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    max_wheel_speed: float = 24.0
    heading_stiffness: float = 12.0
    max_heading_correction: float = 1.5


@configclass
class Lift2JointPositionActionCfg:
    """Dual-arm joint-position action space for ARX Lift2."""

    lift = JointPositionActionCfg(
        asset_name="robot",
        joint_names=LIFT_JOINT_NAMES,
        preserve_order=True,
        use_default_offset=False,
    )
    left_arm = JointPositionActionCfg(
        asset_name="robot",
        joint_names=LEFT_ARM_JOINT_NAMES,
        preserve_order=True,
        use_default_offset=False,
    )
    left_gripper = Lift2ContinuousGripperActionCfg(
        asset_name="robot",
        joint_names=LEFT_GRIPPER_JOINT_NAMES,
        open_command_expr={"left_joint17": GRIPPER_OPEN, "left_joint18": GRIPPER_OPEN},
        close_command_expr={"left_joint17": GRIPPER_CLOSE, "left_joint18": GRIPPER_CLOSE},
    )
    right_arm = JointPositionActionCfg(
        asset_name="robot",
        joint_names=RIGHT_ARM_JOINT_NAMES,
        preserve_order=True,
        use_default_offset=False,
    )
    right_gripper = Lift2ContinuousGripperActionCfg(
        asset_name="robot",
        joint_names=RIGHT_GRIPPER_JOINT_NAMES,
        open_command_expr={"right_joint27": GRIPPER_OPEN, "right_joint28": GRIPPER_OPEN},
        close_command_expr={"right_joint27": GRIPPER_CLOSE, "right_joint28": GRIPPER_CLOSE},
    )


@configclass
class Lift2MobileDualArmJointPositionActionCfg:
    """Mobile-base and dual-arm joint-position action space for ARX Lift2."""

    base_xyyaw = Lift2BaseXYYawActionCfg()
    lift = JointPositionActionCfg(
        asset_name="robot",
        joint_names=LIFT_JOINT_NAMES,
        preserve_order=True,
        use_default_offset=False,
    )
    left_arm = JointPositionActionCfg(
        asset_name="robot",
        joint_names=LEFT_ARM_JOINT_NAMES,
        preserve_order=True,
        use_default_offset=False,
    )
    left_gripper = Lift2ContinuousGripperActionCfg(
        asset_name="robot",
        joint_names=LEFT_GRIPPER_JOINT_NAMES,
        open_command_expr={"left_joint17": GRIPPER_OPEN, "left_joint18": GRIPPER_OPEN},
        close_command_expr={"left_joint17": GRIPPER_CLOSE, "left_joint18": GRIPPER_CLOSE},
    )
    right_arm = JointPositionActionCfg(
        asset_name="robot",
        joint_names=RIGHT_ARM_JOINT_NAMES,
        preserve_order=True,
        use_default_offset=False,
    )
    right_gripper = Lift2ContinuousGripperActionCfg(
        asset_name="robot",
        joint_names=RIGHT_GRIPPER_JOINT_NAMES,
        open_command_expr={"right_joint27": GRIPPER_OPEN, "right_joint28": GRIPPER_OPEN},
        close_command_expr={"right_joint27": GRIPPER_CLOSE, "right_joint28": GRIPPER_CLOSE},
    )


class Lift2DifferentialInverseKinematicsAction(DifferentialInverseKinematicsAction):
    """Allow teleop clutching and scripted homing to hold joint configurations."""

    def __init__(self, cfg, env):
        super().__init__(cfg, env)
        self._joint_position_override = None

    def set_joint_position_override(self, joint_pos: torch.Tensor | None):
        self._joint_position_override = joint_pos

    def reset(self, env_ids: Sequence[int] | None = None) -> None:
        super().reset(env_ids)
        self._joint_position_override = None

    def apply_actions(self):
        if self._joint_position_override is None:
            super().apply_actions()
            return
        self._asset.set_joint_position_target(
            self._joint_position_override,
            self._joint_ids,
        )


@configclass
class Lift2MobileDualArmRelIKActionCfg:
    base_xyyaw = Lift2BaseXYYawActionCfg()
    lift = JointPositionActionCfg(
        asset_name="robot",
        joint_names=LIFT_JOINT_NAMES,
        preserve_order=True,
        use_default_offset=False,
    )
    left_arm_action = DifferentialInverseKinematicsActionCfg(
        class_type=Lift2DifferentialInverseKinematicsAction,
        asset_name="robot",
        joint_names=LEFT_ARM_JOINT_NAMES,
        body_name=LEFT_EE_BODY_NAME,
        controller=DifferentialIKControllerCfg(command_type="pose", use_relative_mode=True, ik_method="dls"),
        scale=1.3,
        body_offset=DifferentialInverseKinematicsActionCfg.OffsetCfg(pos=(0.0, 0.0, 0.0)),
    )
    left_gripper = Lift2ContinuousGripperActionCfg(
        asset_name="robot",
        joint_names=LEFT_GRIPPER_JOINT_NAMES,
        open_command_expr={"left_joint17": GRIPPER_OPEN, "left_joint18": GRIPPER_OPEN},
        close_command_expr={"left_joint17": GRIPPER_CLOSE, "left_joint18": GRIPPER_CLOSE},
    )
    right_arm_action = DifferentialInverseKinematicsActionCfg(
        class_type=Lift2DifferentialInverseKinematicsAction,
        asset_name="robot",
        joint_names=RIGHT_ARM_JOINT_NAMES,
        body_name=RIGHT_EE_BODY_NAME,
        controller=DifferentialIKControllerCfg(command_type="pose", use_relative_mode=True, ik_method="dls"),
        scale=1.3,
        body_offset=DifferentialInverseKinematicsActionCfg.OffsetCfg(pos=(0.0, 0.0, 0.0)),
    )
    right_gripper = Lift2ContinuousGripperActionCfg(
        asset_name="robot",
        joint_names=RIGHT_GRIPPER_JOINT_NAMES,
        open_command_expr={"right_joint27": GRIPPER_OPEN, "right_joint28": GRIPPER_OPEN},
        close_command_expr={"right_joint27": GRIPPER_CLOSE, "right_joint28": GRIPPER_CLOSE},
    )


@configclass
class Lift2MobileDualArmAbsIKActionCfg:
    base_xyyaw = Lift2BaseXYYawActionCfg()
    lift = JointPositionActionCfg(
        asset_name="robot",
        joint_names=LIFT_JOINT_NAMES,
        preserve_order=True,
        use_default_offset=False,
    )
    left_arm_action = DifferentialInverseKinematicsActionCfg(
        class_type=Lift2DifferentialInverseKinematicsAction,
        asset_name="robot",
        joint_names=LEFT_ARM_JOINT_NAMES,
        body_name=LEFT_EE_BODY_NAME,
        controller=DifferentialIKControllerCfg(
            command_type="pose",
            use_relative_mode=False,
            ik_method="dls",
            ik_params={"lambda_val": 0.05},
        ),
        scale=1.0,
        body_offset=DifferentialInverseKinematicsActionCfg.OffsetCfg(pos=(0.0, 0.0, 0.0)),
    )
    left_gripper = Lift2ContinuousGripperActionCfg(
        asset_name="robot",
        joint_names=LEFT_GRIPPER_JOINT_NAMES,
        open_command_expr={"left_joint17": GRIPPER_OPEN, "left_joint18": GRIPPER_OPEN},
        close_command_expr={"left_joint17": GRIPPER_CLOSE, "left_joint18": GRIPPER_CLOSE},
    )
    right_arm_action = DifferentialInverseKinematicsActionCfg(
        class_type=Lift2DifferentialInverseKinematicsAction,
        asset_name="robot",
        joint_names=RIGHT_ARM_JOINT_NAMES,
        body_name=RIGHT_EE_BODY_NAME,
        controller=DifferentialIKControllerCfg(
            command_type="pose",
            use_relative_mode=False,
            ik_method="dls",
            ik_params={"lambda_val": 0.05},
        ),
        scale=1.0,
        body_offset=DifferentialInverseKinematicsActionCfg.OffsetCfg(pos=(0.0, 0.0, 0.0)),
    )
    right_gripper = Lift2ContinuousGripperActionCfg(
        asset_name="robot",
        joint_names=RIGHT_GRIPPER_JOINT_NAMES,
        open_command_expr={"right_joint27": GRIPPER_OPEN, "right_joint28": GRIPPER_OPEN},
        close_command_expr={"right_joint27": GRIPPER_CLOSE, "right_joint28": GRIPPER_CLOSE},
    )


LIFT2_MOBILE_DUAL_ARM_ABSIK_SCHEMA = RobotActionSchema(
    robot_name="lift2",
    mode="absolute_ik",
    arms=("left", "right"),
    default_arm="left",
    has_base=True,
    terms={
        "base": "base_xyyaw",
        "lift": "lift",
        "left_arm": "left_arm_action",
        "left_gripper": "left_gripper",
        "right_arm": "right_arm_action",
        "right_gripper": "right_gripper",
    },
    joint_state_groups=(
        ("base_joints", tuple(BASE_JOINT_NAMES)),
        ("lift", tuple(LIFT_JOINT_NAMES)),
        ("left_arm_joints", tuple(LEFT_ARM_JOINT_NAMES)),
        ("left_gripper_joints", tuple(LEFT_GRIPPER_JOINT_NAMES)),
        ("right_arm_joints", tuple(RIGHT_ARM_JOINT_NAMES)),
        ("right_gripper_joints", tuple(RIGHT_GRIPPER_JOINT_NAMES)),
    ),
    pose_state_groups=(
        ("base_xyzrpy", "root", ""),
        ("left_eef_xyzrpy", "body", LEFT_EE_BODY_NAME),
        ("right_eef_xyzrpy", "body", RIGHT_EE_BODY_NAME),
    ),
    pnp_tcp_rpy_b_deg=(0.0, 45.0, 0.0),
)


LIFT2_MOBILE_DUAL_ARM_RELIK_SCHEMA = RobotActionSchema(
    robot_name="lift2",
    mode="relative_ik",
    arms=("left", "right"),
    default_arm="left",
    has_base=True,
    terms={
        "base": "base_xyyaw",
        "lift": "lift",
        "left_arm": "left_arm_action",
        "left_gripper": "left_gripper",
        "right_arm": "right_arm_action",
        "right_gripper": "right_gripper",
    },
    joint_state_groups=(
        ("base_joints", tuple(BASE_JOINT_NAMES)),
        ("lift", tuple(LIFT_JOINT_NAMES)),
        ("left_arm_joints", tuple(LEFT_ARM_JOINT_NAMES)),
        ("left_gripper_joints", tuple(LEFT_GRIPPER_JOINT_NAMES)),
        ("right_arm_joints", tuple(RIGHT_ARM_JOINT_NAMES)),
        ("right_gripper_joints", tuple(RIGHT_GRIPPER_JOINT_NAMES)),
    ),
    pose_state_groups=(
        ("base_xyzrpy", "root", ""),
        ("left_eef_xyzrpy", "body", LEFT_EE_BODY_NAME),
        ("right_eef_xyzrpy", "body", RIGHT_EE_BODY_NAME),
    ),
)


LIFT2_JOINT_POSITION_SCHEMA = RobotActionSchema(
    robot_name="lift2",
    mode="joint_position",
    arms=("left", "right"),
    default_arm="left",
    has_base=False,
    terms={
        "lift": "lift",
        "left_arm": "left_arm",
        "left_gripper": "left_gripper",
        "right_arm": "right_arm",
        "right_gripper": "right_gripper",
    },
    joint_state_groups=(
        ("base_joints", tuple(BASE_JOINT_NAMES)),
        ("lift", tuple(LIFT_JOINT_NAMES)),
        ("left_arm_joints", tuple(LEFT_ARM_JOINT_NAMES)),
        ("left_gripper_joints", tuple(LEFT_GRIPPER_JOINT_NAMES)),
        ("right_arm_joints", tuple(RIGHT_ARM_JOINT_NAMES)),
        ("right_gripper_joints", tuple(RIGHT_GRIPPER_JOINT_NAMES)),
    ),
    pose_state_groups=(
        ("base_xyzrpy", "root", ""),
        ("left_eef_xyzrpy", "body", LEFT_EE_BODY_NAME),
        ("right_eef_xyzrpy", "body", RIGHT_EE_BODY_NAME),
    ),
)


LIFT2_MOBILE_DUAL_ARM_JOINT_POSITION_SCHEMA = RobotActionSchema(
    robot_name="lift2",
    mode="joint_position",
    arms=("left", "right"),
    default_arm="left",
    has_base=True,
    terms={
        "base": "base_xyyaw",
        "lift": "lift",
        "left_arm": "left_arm",
        "left_gripper": "left_gripper",
        "right_arm": "right_arm",
        "right_gripper": "right_gripper",
    },
    joint_state_groups=LIFT2_JOINT_POSITION_SCHEMA.joint_state_groups,
    pose_state_groups=LIFT2_JOINT_POSITION_SCHEMA.pose_state_groups,
)


@configclass
class Lift2ProprioceptionObservationCfg(ObsGroup):
    base_joint_pos = ObsTerm(func=base_joint_pos)
    lift_joint_pos = ObsTerm(func=lift_joint_pos)
    left_arm_joint_pos = ObsTerm(func=left_arm_joint_pos)
    left_gripper_pos = ObsTerm(func=left_gripper_pos, noise=noise.GaussianNoiseCfg(std=0.05), clip=(0, 1))
    right_arm_joint_pos = ObsTerm(func=right_arm_joint_pos)
    right_gripper_pos = ObsTerm(func=right_gripper_pos, noise=noise.GaussianNoiseCfg(std=0.05), clip=(0, 1))

    def __post_init__(self) -> None:
        self.enable_corruption = False
        self.concatenate_terms = False


@configclass
class Lift2LeftWristCameraCfg:
    """Wrapper used by generate_image_obs_from_cameras for the left wrist camera."""

    left_wrist_camera = _LEFT_WRIST_CAMERA


@configclass
class Lift2RightWristCameraCfg:
    """Wrapper used by generate_image_obs_from_cameras for the right wrist camera."""

    right_wrist_camera = _RIGHT_WRIST_CAMERA


@configclass
class Lift2HeadCameraCfg:
    """Wrapper used by generate_image_obs_from_cameras for the Lift2 head camera."""

    head_camera = _HEAD_CAMERA


LIFT2_LEFT_HEAD_RIGHT_CAMERAS = [
    Lift2LeftWristCameraCfg,
    Lift2HeadCameraCfg,
    Lift2RightWristCameraCfg,
]


def make_lift2_contact_gripper(prim_path: str = LIFT2_ROBOT_PRIM_PATH) -> dict[str, str]:
    return {
        # Each collision pad is now a child shape of its moving finger body,
        # matching the robust Panda/Robosuite topology.  One monitored body
        # therefore still corresponds to exactly one opposing finger side.
        "left_gripper": f"{prim_path}/Geometry/left_link(17|18)",
        "right_gripper": f"{prim_path}/Geometry/right_link(27|28)",
    }


contact_gripper = make_lift2_contact_gripper()


def make_lift2_cfg(
    pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0),
    prim_path: str = LIFT2_ROBOT_PRIM_PATH,
    initial_joint_positions: dict[str, float] | None = None,
) -> ArticulationCfg:
    joint_pos = {
        "joint1": 0.0,
        "joint2": 0.0,
        "joint3": 0.0,
        "joint4": DEFAULT_LIFT_JOINT_POSITION,
        **dict(zip(LEFT_ARM_JOINT_NAMES, LIFT2_NAVIGATION_ARM_HOME, strict=True)),
        **{name: GRIPPER_OPEN for name in LEFT_GRIPPER_JOINT_NAMES},
        **dict(zip(RIGHT_ARM_JOINT_NAMES, LIFT2_NAVIGATION_ARM_HOME, strict=True)),
        **{name: GRIPPER_OPEN for name in RIGHT_GRIPPER_JOINT_NAMES},
    }
    if initial_joint_positions:
        joint_pos.update(initial_joint_positions)

    return ArticulationCfg(
        prim_path=prim_path,
        articulation_root_prim_path=LIFT2_ARTICULATION_ROOT_PRIM_PATH,
        spawn=sim_utils.UsdFileCfg(
            usd_path=LIFT2_USD_PATH,
            activate_contact_sensors=True,
            articulation_props=sim_utils.ArticulationRootPropertiesCfg(
                enabled_self_collisions=False,
                solver_position_iteration_count=128,
                solver_velocity_iteration_count=4,
            ),
        ),
        init_state=ArticulationCfg.InitialStateCfg(
            pos=pos,
            rot=rot,
            joint_pos=joint_pos,
        ),
        soft_joint_pos_limit_factor=1.0,
        actuators={
            "lift": ImplicitActuatorCfg(
                joint_names_expr=LIFT_JOINT_NAMES,
                # joint4 carries the complete dual-arm carriage. Give the
                # position drive enough authority to hold its commanded
                # position against arm reaction loads without adding a hidden
                # position offset as gravity compensation.
                effort_limit_sim=5000.0,
                velocity_limit_sim=0.25,
                stiffness=LIFT2_LIFT_STIFFNESS,
                damping=LIFT2_LIFT_DAMPING,
            ),
            "left_arm": ImplicitActuatorCfg(
                joint_names_expr=LEFT_ARM_JOINT_NAMES,
                effort_limit_sim=180.0,
                velocity_limit_sim=LIFT2_ARM_VELOCITY_SCALE,
                stiffness=LIFT2_ARM_STIFFNESS,
                damping=LIFT2_ARM_DAMPING,
            ),
            "right_arm": ImplicitActuatorCfg(
                joint_names_expr=RIGHT_ARM_JOINT_NAMES,
                effort_limit_sim=180.0,
                velocity_limit_sim=LIFT2_ARM_VELOCITY_SCALE,
                stiffness=LIFT2_ARM_STIFFNESS,
                damping=LIFT2_ARM_DAMPING,
            ),
            "left_gripper": ImplicitActuatorCfg(
                joint_names_expr=LEFT_GRIPPER_JOINT_NAMES,
                effort_limit_sim=12.0 * LIFT2_GRIPPER_EFFORT_SCALE,
                velocity_limit_sim=0.035 * LIFT2_GRIPPER_VELOCITY_SCALE,
                stiffness=LIFT2_GRIPPER_STIFFNESS,
                damping=LIFT2_GRIPPER_DAMPING,
            ),
            "right_gripper": ImplicitActuatorCfg(
                joint_names_expr=RIGHT_GRIPPER_JOINT_NAMES,
                effort_limit_sim=12.0 * LIFT2_GRIPPER_EFFORT_SCALE,
                velocity_limit_sim=0.035 * LIFT2_GRIPPER_VELOCITY_SCALE,
                stiffness=LIFT2_GRIPPER_STIFFNESS,
                damping=LIFT2_GRIPPER_DAMPING,
            ),
            "base_wheels": ImplicitActuatorCfg(
                joint_names_expr=BASE_JOINT_NAMES,
                effort_limit_sim=200.0,
                velocity_limit_sim=27.0,
                stiffness=LIFT2_WHEEL_STIFFNESS,
                damping=LIFT2_WHEEL_DAMPING,
            ),
        },
    )


def make_mounted_lift2_cfg(
    pos: tuple[float, float, float],
    rot: tuple[float, float, float, float],
    initial_joint_positions: dict[str, float] | None = None,
) -> type:
    robot_cfg = make_lift2_cfg(pos=pos, rot=rot, initial_joint_positions=initial_joint_positions)

    @configclass
    class MountedLift2Cfg:
        robot = robot_cfg
        left_wrist_camera = _LEFT_WRIST_CAMERA
        right_wrist_camera = _RIGHT_WRIST_CAMERA
        head_camera = _HEAD_CAMERA

    return MountedLift2Cfg


@configclass
class Lift2SpawnCfg:
    """Standalone Lift2 spawn cfg for debugging outside authored full scenes."""

    robot = make_lift2_cfg()
    left_wrist_camera = _LEFT_WRIST_CAMERA
    right_wrist_camera = _RIGHT_WRIST_CAMERA
    head_camera = _HEAD_CAMERA
