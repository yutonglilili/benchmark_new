"""Unified dual-arm CuRobo implementation of Lift2 ``move_hand``."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import threading
import time
from typing import Any, Iterator

import numpy as np

from .frames import (
    decompose_pose_matrix,
    invert_transform,
    pose_matrix,
    quaternion_xyzw_to_wxyz,
    world_pose_to_base,
)
from .lift2_model import ARM_JOINT_NAMES, FULL_JOINT_NAMES, validate_arm
from .trajectory_executor import Lift2TrajectoryExecutor


ACTIVE_ARM_JOINT_NAMES = (
    "joint4",
    *ARM_JOINT_NAMES[0],
    *ARM_JOINT_NAMES[1],
)
LOCKED_JOINT_INDICES = {
    "joint1": 0,
    "joint2": 1,
    "joint3": 2,
    "left_joint17": 16,
    "left_joint18": 17,
    "right_joint27": 18,
    "right_joint28": 19,
}
TOOL_FRAMES = ("left_gripper_center", "right_gripper_center")
ATTACHMENT_LINKS = ("left_attached_object", "right_attached_object")


class Lift2ArmMotionPlanner:
    """One serialized MotionPlanner shared by both arms and the lift axis."""

    batch_size = 3
    max_planning_attempts = 100
    max_attempts_per_batch = 34
    timeout_s = 60.0
    attachment_scale = 0.8
    attachment_spheres = 16

    def __init__(
        self,
        runtime: Any,
        planner: Any,
        *,
        device_cfg: Any,
        executor: Lift2TrajectoryExecutor | None = None,
        clock=time.monotonic,
    ) -> None:
        self.runtime = runtime
        self.planner = planner
        self.device_cfg = device_cfg
        self.executor = executor or Lift2TrajectoryExecutor(runtime)
        self._clock = clock
        self._lock = threading.RLock()
        actual_joint_names = tuple(planner.joint_names)
        if actual_joint_names != ACTIVE_ARM_JOINT_NAMES:
            raise ValueError(
                "Lift2 CuRobo ARM cspace must be joint4 plus both 6DoF arms; "
                f"got {actual_joint_names}"
            )
        if tuple(planner.tool_frames) != TOOL_FRAMES:
            raise ValueError(
                f"Lift2 CuRobo tool frames must be {TOOL_FRAMES}, "
                f"got {tuple(planner.tool_frames)}"
            )

    @classmethod
    def create(
        cls,
        runtime: Any,
        *,
        device: str = "cuda:0",
        robot_config_path: str | Path | None = None,
    ) -> "Lift2ArmMotionPlanner":
        """Create the planner against the pinned public CuRobo 0.8 API."""

        from curobo.motion_planner import MotionPlanner, MotionPlannerCfg
        from curobo.config_io import load_yaml
        from curobo.content import get_task_configs_path
        from curobo.types import DeviceCfg

        project_root = Path(__file__).resolve().parents[3]
        robot_path = Path(
            robot_config_path
            or project_root / "assets/robots/ARX-lift2/curobo/robot.yaml"
        ).resolve()
        if not robot_path.is_file():
            raise FileNotFoundError(f"Lift2 CuRobo robot config not found: {robot_path}")
        robot_config = load_yaml(str(robot_path))
        robot_kinematics = robot_config["robot_cfg"]["kinematics"]
        # CuRobo resolves relative robot paths below its own content assets. Keep
        # this project config relocatable by supplying the project-owned paths.
        robot_asset_root = robot_path.parent.parent
        robot_kinematics["asset_root_path"] = str(robot_asset_root)
        robot_kinematics["urdf_path"] = str(robot_asset_root / "urdf/lift2.urdf")
        device_cfg = DeviceCfg(device=device)
        trajopt_transition = load_yaml(
            str(
                get_task_configs_path()
                / "trajopt/transition_bspline_trajopt.yml"
            )
        )
        trajopt_transition["transition_model_cfg"]["n_knots"] = 32
        config = MotionPlannerCfg.create(
            robot=robot_config,
            scene_model=None,
            collision_cache=None,
            self_collision_check=True,
            device_cfg=device_cfg,
            num_ik_seeds=128,
            num_trajopt_seeds=4,
            optimizer_collision_activation_distance=0.02,
            use_cuda_graph=True,
            max_batch_size=1,
            max_goalset=3,
            interpolation_buffer_size=1000,
            trajopt_transition_model=trajopt_transition,
        )
        # The frozen move_hand contract uses TrajOpt without graph planning.
        config.graph_planner_config = None
        planner = MotionPlanner(config)
        if planner.trajopt_solver.action_horizon != 32:
            planner.destroy()
            raise ValueError(
                "Lift2 move_hand TrajOpt horizon must be 32 steps, got "
                f"{planner.trajopt_solver.action_horizon}"
            )
        result = cls(runtime, planner, device_cfg=device_cfg)
        result._sync_locked_joint_values(runtime.get_joint_positions())
        planner.warmup(enable_graph=False)
        return result

    def destroy(self) -> None:
        self.planner.destroy()

    def _kinematics_instances(self) -> tuple[Any, ...]:
        candidates = [
            getattr(self.planner, "kinematics", None),
            getattr(getattr(self.planner, "ik_solver", None), "kinematics", None),
            getattr(
                getattr(self.planner, "trajopt_solver", None), "kinematics", None
            ),
            getattr(
                getattr(self.planner, "graph_planner", None), "kinematics", None
            ),
        ]
        unique = []
        for candidate in candidates:
            if candidate is not None and all(candidate is not item for item in unique):
                unique.append(candidate)
        return tuple(unique)

    def _sync_locked_joint_values(self, full_joint_positions: np.ndarray) -> None:
        """Update every solver's lock tensors in-place before each plan."""

        full = np.asarray(full_joint_positions, dtype=np.float64).reshape(20)
        for kinematics in self._kinematics_instances():
            new_config = kinematics.config.kinematics_config.clone()
            locked = new_config.lock_jointstate
            if locked is None:
                continue
            for index, name in enumerate(locked.joint_names):
                if name in LOCKED_JOINT_INDICES:
                    locked.position[..., index] = full[LOCKED_JOINT_INDICES[name]]
            kinematics.update_kinematics_config(new_config)

    def _propagate_trajopt_kinematics(self) -> None:
        """Copy attachment sphere state into all solver kinematics models."""

        source = self.planner.trajopt_solver.kinematics.config.kinematics_config
        for kinematics in self._kinematics_instances():
            if kinematics is self.planner.trajopt_solver.kinematics:
                continue
            kinematics.update_kinematics_config(source.clone())

    def _active_joint_state(self, full_joint_positions: np.ndarray, repeat: int = 1):
        from curobo.types import JointState

        mapping = dict(
            zip(FULL_JOINT_NAMES, np.asarray(full_joint_positions).reshape(20), strict=True)
        )
        positions = np.asarray(
            [mapping[name] for name in ACTIVE_ARM_JOINT_NAMES], dtype=np.float32
        )
        tensor = self.device_cfg.to_device(positions).view(1, -1).repeat(repeat, 1)
        return JointState.from_position(
            tensor, joint_names=list(ACTIVE_ARM_JOINT_NAMES)
        )

    def _goal(self, target_pose: tuple[np.ndarray, np.ndarray], arm: int):
        from curobo.types import GoalToolPose, Pose, ToolPoseCriteria

        target_position_world = np.asarray(target_pose[0], dtype=np.float64).reshape(3)
        target_quaternion_world = quaternion_xyzw_to_wxyz(target_pose[1])
        base_position, base_quaternion, _ = self.runtime.get_base_pose_world()
        target_position, target_quaternion = world_pose_to_base(
            target_position_world,
            target_quaternion_world,
            base_position,
            base_quaternion,
        )
        auxiliary_arm = 1 - arm
        auxiliary_position, auxiliary_quaternion = self.runtime.get_tcp_pose_base(
            auxiliary_arm
        )
        poses = [None, None]
        for frame_arm in (0, 1):
            if frame_arm == arm:
                position, quaternion = target_position, target_quaternion
            else:
                position, quaternion = auxiliary_position, auxiliary_quaternion
            positions = self.device_cfg.to_device(
                np.asarray(position, dtype=np.float32)
            ).view(1, 3).repeat(self.batch_size, 1)
            quaternions = self.device_cfg.to_device(
                np.asarray(quaternion, dtype=np.float32)
            ).view(1, 4).repeat(self.batch_size, 1)
            poses[frame_arm] = Pose(position=positions, quaternion=quaternions)
        goal = GoalToolPose.from_poses(
            dict(zip(TOOL_FRAMES, poses, strict=True)),
            ordered_tool_frames=list(TOOL_FRAMES),
            num_goalset=self.batch_size,
        )
        disabled = ToolPoseCriteria(
            terminal_pose_axes_weight_factor=[0.0] * 6,
            non_terminal_pose_axes_weight_factor=[0.0] * 6,
            device_cfg=self.device_cfg,
        )
        criteria = {
            TOOL_FRAMES[arm]: ToolPoseCriteria(device_cfg=self.device_cfg),
            TOOL_FRAMES[auxiliary_arm]: disabled,
        }
        self.planner.update_tool_pose_criteria(criteria)
        return goal

    def _restore_tool_pose_criteria(self) -> None:
        from curobo.types import ToolPoseCriteria

        self.planner.update_tool_pose_criteria(
            {
                frame: ToolPoseCriteria(device_cfg=self.device_cfg)
                for frame in TOOL_FRAMES
            }
        )

    @contextmanager
    def _held_attachment(self, arm: int, current_state: Any) -> Iterator[None]:
        geometry = None
        if hasattr(self.runtime, "get_held_object_geometry"):
            geometry = self.runtime.get_held_object_geometry(arm)
        if not geometry:
            yield
            return

        from curobo.scene import Cuboid

        tcp_position, tcp_quaternion = self.runtime.get_tcp_pose_world(arm)
        world_from_tcp = pose_matrix(tcp_position, tcp_quaternion)
        world_from_object = pose_matrix(
            geometry["position_world"], geometry["quaternion_wxyz_world"]
        )
        tcp_from_object = invert_transform(world_from_tcp) @ world_from_object
        local_position, local_quaternion = decompose_pose_matrix(tcp_from_object)
        obstacle = Cuboid(
            name=f"held_{geometry['name']}",
            dims=(
                self.attachment_scale
                * np.asarray(geometry["dimensions"], dtype=np.float64)
            ).tolist(),
            pose=[*local_position.tolist(), *local_quaternion.tolist()],
        )
        manager = self.planner.attachment_manager
        link_name = ATTACHMENT_LINKS[arm]
        manager.attach(
            current_state,
            [obstacle],
            link_name=link_name,
            num_spheres=self.attachment_spheres,
            surface_radius=0.002,
        )
        self._propagate_trajopt_kinematics()
        try:
            yield
        finally:
            manager.detach(link_name=link_name)
            self._propagate_trajopt_kinematics()

    @staticmethod
    def _successful_trajectory(result: Any) -> np.ndarray | None:
        if result is None or result.success is None:
            return None
        success = result.success.detach().cpu().numpy().astype(bool)
        successful = np.argwhere(success)
        if not len(successful):
            return None
        success_coordinate = tuple(int(value) for value in successful[0])
        trajectory = result.interpolated_trajectory
        if trajectory is None:
            trajectory = result.js_solution
        if trajectory is None:
            return None
        positions = trajectory.position.detach().cpu().numpy()
        if positions.ndim == 2:
            selected = positions
        elif positions.ndim == 3:
            selected = positions[success_coordinate[0]]
        elif positions.ndim == 4:
            if len(success_coordinate) != 2:
                raise RuntimeError(
                    "CuRobo goalset trajectory requires a two-dimensional "
                    f"success tensor, got {success.shape}"
                )
            selected = positions[success_coordinate]
        else:
            raise RuntimeError(
                f"Unexpected CuRobo trajectory shape: {positions.shape}"
            )
        if result.interpolated_last_tstep is not None and positions.ndim > 2:
            last_steps = (
                result.interpolated_last_tstep.detach().cpu().numpy()
            )
            if last_steps.ndim == 0:
                last = int(last_steps)
            else:
                try:
                    last = int(last_steps[success_coordinate])
                except IndexError as error:
                    raise RuntimeError(
                        "CuRobo last-step tensor shape does not match success "
                        f"coordinates: last_steps={last_steps.shape}, "
                        f"success={success.shape}"
                    ) from error
            selected = selected[: last + 1]

        returned_names = tuple(trajectory.joint_names)
        if len(returned_names) != selected.shape[-1]:
            raise RuntimeError(
                "CuRobo trajectory joint names do not match its position "
                f"dimension: {len(returned_names)} names for {selected.shape[-1]} values"
            )
        if len(set(returned_names)) != len(returned_names):
            raise RuntimeError("CuRobo trajectory contains duplicate joint names")
        missing = [name for name in ACTIVE_ARM_JOINT_NAMES if name not in returned_names]
        if missing:
            raise RuntimeError(
                f"CuRobo trajectory is missing required ARM joints: {missing}"
            )
        active_indices = [returned_names.index(name) for name in ACTIVE_ARM_JOINT_NAMES]
        selected = selected[:, active_indices]
        return np.asarray(selected, dtype=np.float64)

    def plan_and_execute(
        self, target_pose: tuple[np.ndarray, np.ndarray], arm: int = 0
    ) -> bool:
        """Plan self/attachment-aware unified motion and execute it."""

        arm = validate_arm(arm)
        with self._lock:
            start = self._clock()
            full_state = self.runtime.get_joint_positions()
            self._sync_locked_joint_values(full_state)
            current_single = self._active_joint_state(full_state)
            current_state = self._active_joint_state(full_state)
            goal = self._goal(target_pose, arm)
            trajectory = None
            try:
                with self._held_attachment(arm, current_single):
                    for _ in range(self.max_attempts_per_batch):
                        result = self.planner.plan_pose(
                            goal,
                            current_state,
                            max_attempts=1,
                            enable_graph_attempt=self.max_attempts_per_batch + 1,
                        )
                        if self._clock() - start > self.timeout_s:
                            raise TimeoutError(
                                f"Lift2 CuRobo planning exceeded {self.timeout_s:.1f}s"
                            )
                        trajectory = self._successful_trajectory(result)
                        if trajectory is not None:
                            break
            finally:
                self._restore_tool_pose_criteria()
            if trajectory is None:
                return False
            return self.executor.execute(trajectory, ACTIVE_ARM_JOINT_NAMES)


__all__ = [
    "ACTIVE_ARM_JOINT_NAMES",
    "ATTACHMENT_LINKS",
    "Lift2ArmMotionPlanner",
    "TOOL_FRAMES",
]
