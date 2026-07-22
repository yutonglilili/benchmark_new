# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import os

import isaaclab.sim as sim_utils
import torch
import warp as wp
from isaaclab.actuators import ImplicitActuatorCfg
from isaaclab.assets import ArticulationCfg
from isaaclab.envs import ManagerBasedRLEnv
from isaaclab.envs.mdp.actions.actions_cfg import JointPositionActionCfg
from isaaclab.managers import ObservationGroupCfg as ObsGroup
from isaaclab.managers import ObservationTermCfg as ObsTerm
from isaaclab.managers import SceneEntityCfg
from isaaclab.utils import configclass, noise

from robolab.constants import ROBOTS_DIR
from robolab.robots.droid import BinaryJointPositionZeroToOneActionCfg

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

DEFAULT_LIFT_JOINT_POSITION = 0.46
GRIPPER_OPEN = 0.04
GRIPPER_CLOSE = 0.0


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


@configclass
class Lift2JointPositionActionCfg:
    """Fixed-base dual-arm action space for ARX Lift2.

    The mobile base joints are intentionally not exposed in this first pass.
    """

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
    left_gripper = BinaryJointPositionZeroToOneActionCfg(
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
    right_gripper = BinaryJointPositionZeroToOneActionCfg(
        asset_name="robot",
        joint_names=RIGHT_GRIPPER_JOINT_NAMES,
        open_command_expr={"right_joint27": GRIPPER_OPEN, "right_joint28": GRIPPER_OPEN},
        close_command_expr={"right_joint27": GRIPPER_CLOSE, "right_joint28": GRIPPER_CLOSE},
    )


@configclass
class Lift2ProprioceptionObservationCfg(ObsGroup):
    lift_joint_pos = ObsTerm(func=lift_joint_pos)
    left_arm_joint_pos = ObsTerm(func=left_arm_joint_pos)
    left_gripper_pos = ObsTerm(func=left_gripper_pos, noise=noise.GaussianNoiseCfg(std=0.05), clip=(0, 1))
    right_arm_joint_pos = ObsTerm(func=right_arm_joint_pos)
    right_gripper_pos = ObsTerm(func=right_gripper_pos, noise=noise.GaussianNoiseCfg(std=0.05), clip=(0, 1))

    def __post_init__(self) -> None:
        self.enable_corruption = False
        self.concatenate_terms = False


def make_lift2_contact_gripper(prim_path: str = LIFT2_ROBOT_PRIM_PATH) -> dict[str, str]:
    return {
        "left_gripper": f"{prim_path}/Geometry/base_link/body4/left_link11/left_link12/left_link13/left_link14/left_link15/left_link16/left_link18",
        "right_gripper": f"{prim_path}/Geometry/base_link/body4/right_link21/right_link22/right_link23/right_link24/right_link25/right_link26/right_link28",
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
        **{name: 0.0 for name in LEFT_ARM_JOINT_NAMES},
        **{name: GRIPPER_OPEN for name in LEFT_GRIPPER_JOINT_NAMES},
        **{name: 0.0 for name in RIGHT_ARM_JOINT_NAMES},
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
                effort_limit_sim=1200.0,
                velocity_limit_sim=0.25,
                stiffness=5000.0,
                damping=600.0,
            ),
            "left_arm": ImplicitActuatorCfg(
                joint_names_expr=LEFT_ARM_JOINT_NAMES,
                effort_limit_sim=180.0,
                velocity_limit_sim=1.5,
                stiffness=700.0,
                damping=120.0,
            ),
            "right_arm": ImplicitActuatorCfg(
                joint_names_expr=RIGHT_ARM_JOINT_NAMES,
                effort_limit_sim=180.0,
                velocity_limit_sim=1.5,
                stiffness=700.0,
                damping=120.0,
            ),
            "left_gripper": ImplicitActuatorCfg(
                joint_names_expr=LEFT_GRIPPER_JOINT_NAMES,
                effort_limit_sim=12.0,
                velocity_limit_sim=0.035,
                stiffness=120.0,
                damping=30.0,
            ),
            "right_gripper": ImplicitActuatorCfg(
                joint_names_expr=RIGHT_GRIPPER_JOINT_NAMES,
                effort_limit_sim=12.0,
                velocity_limit_sim=0.035,
                stiffness=120.0,
                damping=30.0,
            ),
            "base_wheels_hold": ImplicitActuatorCfg(
                joint_names_expr=BASE_JOINT_NAMES,
                effort_limit_sim=20.0,
                velocity_limit_sim=0.01,
                stiffness=0.0,
                damping=20.0,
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

    return MountedLift2Cfg


@configclass
class Lift2SpawnCfg:
    """Standalone Lift2 spawn cfg for debugging outside authored full scenes."""

    robot = make_lift2_cfg()
