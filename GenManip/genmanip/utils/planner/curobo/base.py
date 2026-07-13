"""
Copyright (c) 2025 Ning Gao, Shanghai Artificial Intelligence Laboratory
All rights reserved.

Licensed under the MIT License.
"""

import copy
import os
from pathlib import Path

import numpy as np
import torch
import yaml

from curobo._src.types.device_cfg import DeviceCfg
from curobo._src.types.tool_pose import GoalToolPose
from curobo._src.util.usd_scene_parser import UsdSceneParser
from curobo.inverse_kinematics import InverseKinematics, InverseKinematicsCfg
from curobo.motion_planner import MotionPlanner, MotionPlannerCfg
from curobo.types import JointState, Pose

from omni.isaac.core.utils.stage import get_current_stage  # type: ignore
from omni.isaac.core.utils.types import JointsState as SimJointState  # type: ignore


def _resolve_legacy_collision_spheres(kinematics: dict) -> None:
    collision_spheres = kinematics.get("collision_spheres")
    if not isinstance(collision_spheres, str):
        return

    collision_spheres_path = Path(collision_spheres)
    if collision_spheres_path.is_file():
        return

    if collision_spheres != "spheres/franka_mesh.yml":
        return

    import curobo

    builtin_franka_cfg = (
        Path(curobo.__file__).resolve().parent / "content/configs/robot/franka.yml"
    )
    if not builtin_franka_cfg.is_file():
        return

    builtin_cfg = yaml.safe_load(builtin_franka_cfg.read_text())
    builtin_kinematics = builtin_cfg.get("robot_cfg", {}).get("kinematics", {})
    builtin_collision_spheres = builtin_kinematics.get("collision_spheres")
    if isinstance(builtin_collision_spheres, dict):
        kinematics["collision_spheres"] = builtin_collision_spheres


def _sanitize_cspace_for_curobo(kinematics: dict) -> None:
    cspace = kinematics.get("cspace")
    if not isinstance(cspace, dict):
        return

    retract_config = cspace.pop("retract_config", None)
    if retract_config is not None and "default_joint_position" not in cspace:
        cspace["default_joint_position"] = retract_config


def _sanitize_robot_cfg_for_curobo(robot_cfg: dict) -> dict:
    """Translate legacy GenManip robot config fields to the current curobo schema."""

    sanitized = copy.deepcopy(robot_cfg)
    robot_section = sanitized.get("robot_cfg", sanitized)
    kinematics = robot_section.get("kinematics")
    if not isinstance(kinematics, dict):
        return sanitized

    ee_link = kinematics.get("ee_link")
    tool_frames = kinematics.get("tool_frames")
    if ee_link and not tool_frames:
        kinematics["tool_frames"] = [ee_link]

    _resolve_legacy_collision_spheres(kinematics)
    _sanitize_cspace_for_curobo(kinematics)

    for legacy_key in (
        "ee_link",
        "isaac_usd_path",
        "link_names",
        "use_usd_kinematics",
        "usd_flip_joint_limits",
        "usd_flip_joints",
        "usd_path",
        "usd_robot_root",
    ):
        kinematics.pop(legacy_key, None)

    return sanitized


class CuroboPlanner:
    def __init__(self, robot_cfg: dict, robot_prim_path: str) -> None:
        self.robot_prim_path = robot_prim_path
        self.robot_cfg = _sanitize_robot_cfg_for_curobo(robot_cfg)
        self.tensor_args = DeviceCfg()
        self.scene_parser = UsdSceneParser()
        self.scene_parser.load_stage(get_current_stage())
        self.ordered_js_names: list[str] = []
        self.dof_len = 7
        self.raw_js_names: list[str] = []

        self.motion_planner_config = MotionPlannerCfg.create(
            self.robot_cfg,
            interpolation_dt=0.01,
            collision_cache={"obb": 3000, "mesh": 3000},
            self_collision_check=True,
            num_ik_seeds=32,
            num_trajopt_seeds=12,
            position_tolerance=0.005,
            orientation_tolerance=0.05,
            use_cuda_graph=True,
            optimizer_collision_activation_distance=0.001,
        )
        self.motion_planner = MotionPlanner(self.motion_planner_config)
        self.motion_planner.warmup(enable_graph=False)
        self.motion_planner.reset_seed()

        self.ik_config = InverseKinematicsCfg.create(
            self.robot_cfg,
            position_tolerance=0.005,
            orientation_tolerance=0.05,
            num_seeds=128,
            self_collision_check=True,
            use_cuda_graph=True,
        )
        self.ik_solver = InverseKinematics(self.ik_config)

    def _goal_pose_to_curobo(self, ee_translation_goal: np.ndarray, ee_orientation_goal: np.ndarray) -> GoalToolPose:
        tool_frame = self.motion_planner.tool_frames[0]
        pose = Pose(
            position=self.tensor_args.to_device(np.asarray(ee_translation_goal, dtype=np.float32)),
            quaternion=self.tensor_args.to_device(np.asarray(ee_orientation_goal, dtype=np.float32)),
        )
        return GoalToolPose.from_poses({tool_frame: pose}, ordered_tool_frames=[tool_frame])

    def _resolve_planner_joint_state(
        self,
        sim_js: SimJointState,
        source_dof_names: list[str] | None = None,
    ) -> tuple[list[str], np.ndarray, np.ndarray]:
        lookup_joint_names = self.ordered_js_names or self.raw_js_names or source_dof_names or []
        output_joint_names = self.raw_js_names or lookup_joint_names
        positions = np.asarray(sim_js.positions, dtype=np.float32).reshape(-1)
        velocities = np.asarray(sim_js.velocities, dtype=np.float32).reshape(-1)

        if source_dof_names is None or lookup_joint_names == source_dof_names:
            if lookup_joint_names and len(positions) != len(lookup_joint_names):
                positions = positions[: len(lookup_joint_names)]
                velocities = velocities[: len(lookup_joint_names)]
            if output_joint_names and len(positions) != len(output_joint_names):
                positions = positions[: len(output_joint_names)]
                velocities = velocities[: len(output_joint_names)]
            return output_joint_names, positions, velocities

        name_to_index = {name: idx for idx, name in enumerate(source_dof_names)}
        missing_joint_names = [name for name in lookup_joint_names if name not in name_to_index]
        if missing_joint_names:
            raise ValueError(
                f"Planner joint names missing from simulator state: {missing_joint_names}"
            )

        joint_indices = [name_to_index[name] for name in lookup_joint_names]
        positions = positions[joint_indices]
        velocities = velocities[joint_indices]
        if output_joint_names and len(positions) != len(output_joint_names):
            positions = positions[: len(output_joint_names)]
            velocities = velocities[: len(output_joint_names)]
        return (
            output_joint_names,
            positions,
            velocities,
        )

    def _sim_js_to_curobo(self, sim_js: SimJointState, dof_names: list[str] | None = None) -> JointState:
        joint_names, positions, velocities = self._resolve_planner_joint_state(
            sim_js,
            source_dof_names=dof_names,
        )
        accelerations = np.zeros_like(velocities)
        return JointState.from_numpy(
            joint_names=joint_names,
            position=positions.reshape(1, -1),
            velocity=velocities.reshape(1, -1),
            acceleration=accelerations.reshape(1, -1),
            device_cfg=self.tensor_args,
        )

    @staticmethod
    def _squeeze_joint_tensor(joint_tensor: torch.Tensor) -> torch.Tensor:
        while joint_tensor.ndim > 2:
            joint_tensor = joint_tensor[0]
        return joint_tensor

    def update(self, ignore_list: list[str] = []) -> None:
        robot_name = self.robot_prim_path.split('/')[-1]
        self.scene_parser.load_stage(get_current_stage())
        obstacles = self.scene_parser.get_obstacles_from_stage(
            ignore_substring=[robot_name, 'Camera'] + ignore_list,
            reference_prim_path=self.robot_prim_path,
        ).get_collision_check_world()
        self.motion_planner.update_world(obstacles)
        self.ik_solver.update_world(obstacles)

    def plan(
        self,
        ee_translation_goal: np.ndarray,
        ee_orientation_goal: np.ndarray,
        sim_js: SimJointState,
        dof_names: list | None = None,
        grasp: bool = False,
    ) -> list[np.ndarray] | None:
        if os.environ.get('GENMANIP_VERBOSE') == '1':
            planner_joint_names, planner_positions, _ = self._resolve_planner_joint_state(
                sim_js,
                source_dof_names=dof_names,
            )
            print('goal pos:', ee_translation_goal)
            print(
                'goal quat:',
                ee_orientation_goal,
                'norm=',
                np.linalg.norm(ee_orientation_goal),
            )
            print(
                'sim js len:',
                len(sim_js.positions),
                'planner js len:',
                len(planner_positions),
                'planner names len:',
                len(planner_joint_names),
            )
            print(
                'finite:',
                np.isfinite(sim_js.positions).all(),
                np.isfinite(ee_translation_goal).all(),
                np.isfinite(ee_orientation_goal).all(),
            )

        if len(self.raw_js_names) == 0:
            self.raw_js_names = self.ordered_js_names

        goal_tool_poses = self._goal_pose_to_curobo(ee_translation_goal, ee_orientation_goal)
        current_state = self._sim_js_to_curobo(sim_js, dof_names=dof_names)
        result = self.motion_planner.plan_pose(
            goal_tool_poses,
            current_state,
            max_attempts=10,
            enable_graph_attempt=7,
        )

        if os.environ.get('GENMANIP_VERBOSE') == '1' and result is not None:
            for k in ['status', 'message', 'error_code', 'reason', 'valid', 'feasible']:
                if hasattr(result, k):
                    print(k, getattr(result, k))

        if result is None or result.success is None or not bool(torch.any(result.success)):
            return None

        cmd_plan = result.get_interpolated_plan()
        if cmd_plan.joint_names is not None and self.raw_js_names:
            cmd_plan = cmd_plan.reorder(self.raw_js_names)
        joint_positions = self._squeeze_joint_tensor(cmd_plan.position).detach().cpu().numpy()
        position_list = []
        for idx in range(len(joint_positions)):
            position_list.append(joint_positions[idx][: self.dof_len])
        return position_list

    def ik_single(
        self, target_pose: np.ndarray, cur_joint_positions: np.ndarray
    ) -> np.ndarray | None:
        goal_tool_poses = self._goal_pose_to_curobo(target_pose[:3], target_pose[3:])
        joint_names = self.raw_js_names or self.ordered_js_names
        joint_count = len(joint_names) if joint_names else len(cur_joint_positions)
        cur_joint_positions = np.asarray(cur_joint_positions, dtype=np.float32).reshape(-1)[:joint_count]
        current_state = JointState.from_numpy(
            joint_names=joint_names,
            position=cur_joint_positions.reshape(1, -1),
            velocity=np.zeros((1, len(cur_joint_positions)), dtype=np.float32),
            acceleration=np.zeros((1, len(cur_joint_positions)), dtype=np.float32),
            device_cfg=self.tensor_args,
        )
        ik_result = self.ik_solver.solve_pose(
            goal_tool_poses,
            current_state=current_state,
            return_seeds=1,
        )
        if ik_result.success is None or not bool(torch.any(ik_result.success)):
            return None
        result = self._squeeze_joint_tensor(ik_result.js_solution.position).detach().cpu().numpy()
        return result.squeeze()

    def fk_single(self, joint_positions: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        joint_names = self.raw_js_names or self.ordered_js_names
        joint_count = len(joint_names) if joint_names else len(joint_positions)
        joint_positions = np.asarray(joint_positions, dtype=np.float32).reshape(-1)[:joint_count]
        current_state = JointState.from_numpy(
            joint_names=joint_names,
            position=joint_positions.reshape(1, -1),
            velocity=np.zeros((1, len(joint_positions)), dtype=np.float32),
            acceleration=np.zeros((1, len(joint_positions)), dtype=np.float32),
            device_cfg=self.tensor_args,
        )
        tool_frame = self.motion_planner.tool_frames[0]
        pose = self.motion_planner.compute_kinematics(current_state).tool_poses.get_link_pose(tool_frame)
        position = pose.position[0].detach().cpu().numpy()
        orientation = pose.quaternion[0].detach().cpu().numpy()
        return position, orientation
