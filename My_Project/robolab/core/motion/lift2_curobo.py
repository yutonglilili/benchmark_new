"""Unified dual-arm CuRobo implementation of Lift2 ``move_hand``."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import threading
import time
from typing import Any, Iterator
import warnings

import numpy as np

from .frames import (
    base_pose_to_world,
    decompose_pose_matrix,
    invert_transform,
    pose_matrix,
    quaternion_xyzw_to_wxyz,
    world_pose_to_base,
)
from .lift2_model import ARM_JOINT_NAMES, FULL_JOINT_NAMES, validate_arm
from .trajectory_executor import Lift2TrajectoryExecutor


ACTIVE_ARM_JOINT_NAMES = (
    *ARM_JOINT_NAMES[0],
    *ARM_JOINT_NAMES[1],
)
LOCKED_JOINT_INDICES = {
    "joint1": 0,
    "joint2": 1,
    "joint3": 2,
    "joint4": 3,
    "left_joint17": 16,
    "left_joint18": 17,
    "right_joint27": 18,
    "right_joint28": 19,
}
TOOL_FRAMES = ("left_gripper_center", "right_gripper_center")
ATTACHMENT_LINKS = ("left_attached_object", "right_attached_object")
START_STATE_LIMIT_TOLERANCE_RAD = 1.0e-4


def _pose_diagnostics(position: Any, quaternion_wxyz: Any) -> dict[str, Any]:
    from scipy.spatial.transform import Rotation

    xyz = np.asarray(position, dtype=np.float64).reshape(3)
    wxyz = np.asarray(quaternion_wxyz, dtype=np.float64).reshape(4)
    wxyz = wxyz / np.linalg.norm(wxyz)
    xyzw = np.roll(wxyz, -1)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Gimbal lock detected.*")
        rpy_deg = (
            Rotation.from_quat(xyzw).as_euler("xyz", degrees=True).tolist()
        )
    return {
        "xyz_m": xyz.tolist(),
        "quaternion_wxyz": wxyz.tolist(),
        "rpy_deg_xyz": rpy_deg,
        "euler_convention": "extrinsic_xyz",
    }


def _orientation_error_deg(first_wxyz: Any, second_wxyz: Any) -> float:
    first = np.asarray(first_wxyz, dtype=np.float64).reshape(4)
    second = np.asarray(second_wxyz, dtype=np.float64).reshape(4)
    first /= np.linalg.norm(first)
    second /= np.linalg.norm(second)
    cosine = float(np.clip(abs(np.dot(first, second)), 0.0, 1.0))
    return float(np.degrees(2.0 * np.arccos(cosine)))


def _tcp_pose_world(runtime: Any, arm: int) -> tuple[np.ndarray, np.ndarray]:
    if hasattr(runtime, "get_tcp_pose_world"):
        return runtime.get_tcp_pose_world(arm)
    position_base, quaternion_base = runtime.get_tcp_pose_base(arm)
    base_position, base_quaternion, _ = runtime.get_base_pose_world()
    return base_pose_to_world(
        position_base, quaternion_base, base_position, base_quaternion
    )


class Lift2ArmMotionPlanner:
    """One serialized MotionPlanner shared by both 6-DoF arms."""

    # A single Cartesian request is a single goal, not a three-element goalset.
    # Repeating it made CuRobo take its reduced goalset TrajOpt path and could
    # discard feasible IK seeds before trajectory optimization.
    batch_size = 1
    max_planning_attempts = 100
    max_attempts_per_batch = 10
    timeout_s = 60.0
    attachment_scale = 0.8
    attachment_spheres = 16
    auxiliary_arm_hold_tolerance = 0.005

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
        self.last_plan_diagnostics: dict[str, Any] | None = None
        actual_joint_names = tuple(planner.joint_names)
        if actual_joint_names != ACTIVE_ARM_JOINT_NAMES:
            raise ValueError(
                "Lift2 CuRobo ARM cspace must contain only both 6DoF arms; "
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
        trajopt_optimizer = load_yaml(
            str(
                get_task_configs_path()
                / "trajopt/lbfgs_bspline_trajopt.yml"
            )
        )
        cspace_cost = trajopt_optimizer["rollout"]["cost_cfg"]["cspace_cfg"]
        cspace_cost["cspace_target_weight"] = 10000.0
        cspace_cost["cspace_non_terminal_weight_factor"] = 1.0
        config = MotionPlannerCfg.create(
            robot=robot_config,
            scene_model=None,
            collision_cache=None,
            self_collision_check=True,
            device_cfg=device_cfg,
            num_ik_seeds=128,
            num_trajopt_seeds=12,
            optimizer_collision_activation_distance=0.001,
            use_cuda_graph=True,
            max_batch_size=1,
            max_goalset=3,
            interpolation_dt=0.01,
            interpolation_buffer_size=4000,
            trajopt_transition_model=trajopt_transition,
            trajopt_optimizer_configs=[trajopt_optimizer],
        )
        # The frozen move_hand contract uses TrajOpt without graph planning.
        config.graph_planner_config = None
        planner = MotionPlanner(config)
        planner.enable_joint_position_tracking()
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

    def _validate_active_start_state(self, state: Any) -> None:
        position = state.position
        if not bool(position.isfinite().all().item()):
            raise ValueError("Lift2 CuRobo start state contains NaN or infinity")
        kinematics = getattr(self.planner, "kinematics", None)
        if kinematics is None:
            return
        limits = kinematics.config.get_joint_limits().position
        clipped = position.clamp(limits[0], limits[1])
        violation = float((position - clipped).abs().max().item())
        # PhysX position control can settle a joint a few tens of microradians
        # beyond a hard boundary.  CuRobo cannot consume that state verbatim,
        # but this numerical drift is small enough to clamp in the planner's
        # private copy.  Larger violations still indicate a genuinely invalid
        # robot state and must not be hidden from the caller.
        if violation > START_STATE_LIMIT_TOLERANCE_RAD:
            raise ValueError(
                "Lift2 CuRobo start state exceeds hard joint limits by "
                f"{violation:.8f}"
            )
        if violation > 0.0:
            position.copy_(clipped)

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

    def _configure_auxiliary_arm_hold(self, arm: int) -> tuple[int, ...]:
        """Hold the non-commanded arm in the unified 12-DoF arm model."""

        auxiliary_indices = tuple(range(6, 12)) if arm == 0 else tuple(range(0, 6))
        mask = np.zeros(len(ACTIVE_ARM_JOINT_NAMES), dtype=np.float32)
        mask[list(auxiliary_indices)] = 1.0
        self.planner.update_joint_position_tracking_mask(
            mask,
            non_terminal_weight_factor=1.0,
        )
        return auxiliary_indices

    def _restore_tool_pose_criteria(self) -> None:
        from curobo.types import ToolPoseCriteria

        self.planner.update_tool_pose_criteria(
            {
                frame: ToolPoseCriteria(device_cfg=self.device_cfg)
                for frame in TOOL_FRAMES
            }
        )

    @contextmanager
    def _held_attachment(
        self,
        arm: int,
        current_state: Any,
        diagnostics: dict[str, Any] | None = None,
    ) -> Iterator[None]:
        geometry = None
        if hasattr(self.runtime, "get_held_object_geometry"):
            geometry = self.runtime.get_held_object_geometry(arm)
        if diagnostics is not None:
            diagnostics["held_object_geometry"] = geometry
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

    def _ik_failure_diagnostics(self, goal: Any, current_state: Any) -> dict[str, Any]:
        """Capture the otherwise hidden IK result behind MotionPlanner's None.

        MotionPlanner deliberately returns ``None`` when all IK seeds fail.
        This probe runs only after the normal planning budget is exhausted and
        is evidence-only: it never changes a goal, collision setting, seed, or
        success result.
        """

        try:
            solver = self.planner.ik_solver
            result = solver.solve_pose(
                goal,
                return_seeds=solver.config.num_seeds,
                current_state=current_state,
            )
            diagnostics: dict[str, Any] = {
                "result_type": type(result).__name__,
            }
            for field in (
                "success",
                "position_error",
                "rotation_error",
                "cspace_error",
                "feasible",
                "seed_cost",
            ):
                value = getattr(result, field, None)
                if value is not None:
                    diagnostics[field] = value.detach().cpu().numpy().tolist()
            metrics = getattr(result, "metrics", None)
            collection = (
                None
                if metrics is None
                else getattr(metrics, "costs_and_constraints", None)
            )
            if collection is not None:
                diagnostics["constraint_names"] = list(collection.constraints.names)
                diagnostics["hybrid_constraint_names"] = list(
                    collection.hybrid_costs_constraints.names
                )
                diagnostics["constraint_feasible"] = (
                    collection.get_feasible(include_all_hybrid=False, sum_horizon=True)
                    .detach()
                    .cpu()
                    .numpy()
                    .astype(bool)
                    .tolist()
                )
            return diagnostics
        except Exception as error:
            # Diagnostics must never replace the tool's normal False result.
            return {"error": f"{type(error).__name__}: {error}"}

    def plan_and_execute(
        self, target_pose: tuple[np.ndarray, np.ndarray], arm: int = 0
    ) -> bool:
        """Plan self/attachment-aware unified motion and execute it."""

        arm = validate_arm(arm)
        with self._lock:
            start = self._clock()
            diagnostics: dict[str, Any] = {
                "arm": arm,
                "outcome": "planning",
                "attempts": [],
            }
            self.last_plan_diagnostics = diagnostics
            full_state = self.runtime.get_joint_positions()
            target_position_world = np.asarray(target_pose[0], dtype=np.float64).reshape(3)
            target_quaternion_world = quaternion_xyzw_to_wxyz(target_pose[1])
            base_position_world, base_quaternion_world, _ = (
                self.runtime.get_base_pose_world()
            )
            target_position_base, target_quaternion_base = world_pose_to_base(
                target_position_world,
                target_quaternion_world,
                base_position_world,
                base_quaternion_world,
            )
            start_position_world, start_quaternion_world = _tcp_pose_world(
                self.runtime, arm
            )
            start_position_base, start_quaternion_base = self.runtime.get_tcp_pose_base(
                arm
            )
            diagnostics.update(
                start_tcp_world=_pose_diagnostics(
                    start_position_world, start_quaternion_world
                ),
                start_tcp_base=_pose_diagnostics(
                    start_position_base, start_quaternion_base
                ),
                target_tcp_world=_pose_diagnostics(
                    target_position_world, target_quaternion_world
                ),
                target_tcp_base=_pose_diagnostics(
                    target_position_base, target_quaternion_base
                ),
                base_world=_pose_diagnostics(
                    base_position_world, base_quaternion_world
                ),
                start_joint_positions_rad=np.asarray(
                    full_state, dtype=np.float64
                ).reshape(20).tolist(),
                active_tool_frame=TOOL_FRAMES[arm],
                auxiliary_tool_frame=TOOL_FRAMES[1 - arm],
            )
            if hasattr(self.runtime, "get_joint_control_snapshot"):
                try:
                    diagnostics["controller_before"] = (
                        self.runtime.get_joint_control_snapshot()
                    )
                except Exception as error:
                    diagnostics["controller_before_error"] = (
                        f"{type(error).__name__}: {error}"
                    )
            self._sync_locked_joint_values(full_state)
            current_single = self._active_joint_state(full_state)
            current_state = self._active_joint_state(full_state)
            self._validate_active_start_state(current_single)
            self._validate_active_start_state(current_state)
            try:
                kinematics = getattr(self.planner, "kinematics", None)
                if kinematics is not None:
                    limits = (
                        kinematics.config.get_joint_limits()
                        .position.detach()
                        .cpu()
                        .numpy()
                    )
                    active_start = (
                        current_single.position.detach().cpu().numpy()[0]
                    )
                    lower_margin = active_start - limits[0]
                    upper_margin = limits[1] - active_start
                    minimum_margin = np.minimum(lower_margin, upper_margin)
                    minimum_index = int(np.argmin(minimum_margin))
                    diagnostics["active_joint_limits"] = {
                        "joint_names": list(ACTIVE_ARM_JOINT_NAMES),
                        "lower_rad": limits[0].tolist(),
                        "upper_rad": limits[1].tolist(),
                        "lower_margin_rad": lower_margin.tolist(),
                        "upper_margin_rad": upper_margin.tolist(),
                        "minimum_margin_rad": float(minimum_margin[minimum_index]),
                        "minimum_margin_joint": ACTIVE_ARM_JOINT_NAMES[minimum_index],
                    }
            except Exception as error:
                diagnostics["joint_limit_diagnostic_error"] = (
                    f"{type(error).__name__}: {error}"
                )
            goal = self._goal(target_pose, arm)
            auxiliary_indices = self._configure_auxiliary_arm_hold(arm)
            auxiliary_start = (
                current_single.position.detach().cpu().numpy()[0, list(auxiliary_indices)]
            )
            trajectory = None
            try:
                with self._held_attachment(arm, current_single, diagnostics):
                    for attempt_index in range(self.max_attempts_per_batch):
                        result = self.planner.plan_pose(
                            goal,
                            current_state,
                            max_attempts=1,
                            enable_graph_attempt=self.max_attempts_per_batch + 1,
                            goal_state=current_single,
                        )
                        attempt = {
                            "index": attempt_index + 1,
                            "result_type": (
                                None if result is None else type(result).__name__
                            ),
                            "status": (
                                None if result is None else getattr(result, "status", None)
                            ),
                            "success": None,
                            "has_interpolated_trajectory": bool(
                                result is not None
                                and getattr(result, "interpolated_trajectory", None)
                                is not None
                            ),
                            "has_joint_solution": bool(
                                result is not None
                                and getattr(result, "js_solution", None) is not None
                            ),
                        }
                        if result is not None and result.success is not None:
                            attempt["success"] = (
                                result.success.detach().cpu().numpy().astype(bool).tolist()
                            )
                        if result is not None:
                            for field in (
                                "position_error",
                                "rotation_error",
                                "cspace_error",
                                "feasible",
                                "seed_cost",
                            ):
                                value = getattr(result, field, None)
                                if value is not None:
                                    attempt[field] = (
                                        value.detach().cpu().numpy().tolist()
                                    )
                            attempt["position_tolerance"] = getattr(
                                result, "position_tolerance", None
                            )
                            attempt["orientation_tolerance"] = getattr(
                                result, "orientation_tolerance", None
                            )
                            metrics = getattr(result, "metrics", None)
                            collection = (
                                None
                                if metrics is None
                                else getattr(metrics, "costs_and_constraints", None)
                            )
                            if collection is not None:
                                attempt["constraint_names"] = list(
                                    collection.constraints.names
                                )
                                attempt["hybrid_constraint_names"] = list(
                                    collection.hybrid_costs_constraints.names
                                )
                                attempt["constraint_feasible"] = (
                                    collection.get_feasible(
                                        include_all_hybrid=False,
                                        sum_horizon=True,
                                    )
                                    .detach()
                                    .cpu()
                                    .numpy()
                                    .astype(bool)
                                    .tolist()
                                )
                        diagnostics["attempts"].append(attempt)
                        elapsed = self._clock() - start
                        if elapsed > self.timeout_s:
                            diagnostics["outcome"] = "planning_timeout"
                            diagnostics["failure_code"] = "CUROBO_PLANNING_TIMEOUT"
                            diagnostics["elapsed_s"] = elapsed
                            raise TimeoutError(
                                f"Lift2 CuRobo planning exceeded {self.timeout_s:.1f}s"
                            )
                        trajectory = self._successful_trajectory(result)
                        if trajectory is not None:
                            auxiliary_error = float(
                                np.max(
                                    np.abs(
                                        trajectory[:, list(auxiliary_indices)]
                                        - auxiliary_start[None, :]
                                    )
                                )
                            )
                            attempt["auxiliary_arm_max_error"] = auxiliary_error
                            trajectory[:, list(auxiliary_indices)] = auxiliary_start[None, :]
                            validator = getattr(
                                self.planner,
                                "validate_self_collision_trajectory",
                                None,
                            )
                            if validator is not None:
                                valid, validation = validator(trajectory)
                                attempt["frozen_trajectory_validation"] = validation
                                if not valid:
                                    attempt["frozen_trajectory_rejected"] = True
                                    trajectory = None
                            if trajectory is not None:
                                frozen_error = float(
                                    np.max(
                                        np.abs(
                                            trajectory[:, list(auxiliary_indices)]
                                            - auxiliary_start[None, :]
                                        )
                                    )
                                )
                                attempt["auxiliary_arm_frozen_error"] = frozen_error
                            if (
                                trajectory is not None
                                and frozen_error > self.auxiliary_arm_hold_tolerance
                            ):
                                attempt["auxiliary_arm_hold_rejected"] = True
                                trajectory = None
                        if trajectory is not None:
                            break
            finally:
                self._restore_tool_pose_criteria()
            if trajectory is None:
                diagnostics["outcome"] = "planning_failed"
                if any(
                    attempt.get("auxiliary_arm_hold_rejected")
                    for attempt in diagnostics["attempts"]
                ):
                    diagnostics["failure_code"] = (
                        "CUROBO_AUXILIARY_ARM_HOLD_REJECTED"
                    )
                elif any(
                    attempt.get("frozen_trajectory_rejected")
                    for attempt in diagnostics["attempts"]
                ):
                    diagnostics["failure_code"] = (
                        "CUROBO_FROZEN_TRAJECTORY_COLLISION_REJECTED"
                    )
                elif diagnostics["attempts"] and all(
                    attempt.get("result_type") is None
                    for attempt in diagnostics["attempts"]
                ):
                    diagnostics["failure_code"] = "CUROBO_IK_INFEASIBLE"
                else:
                    diagnostics["failure_code"] = (
                        "CUROBO_PLANNING_FAILED_UNCLASSIFIED"
                    )
                diagnostics["elapsed_s"] = self._clock() - start
                diagnostics["ik_failure_probe"] = self._ik_failure_diagnostics(
                    goal, current_single
                )
                final_position, final_quaternion = _tcp_pose_world(self.runtime, arm)
                diagnostics["final_tcp_world"] = _pose_diagnostics(
                    final_position, final_quaternion
                )
                diagnostics["terminal_position_error_m"] = float(
                    np.linalg.norm(target_position_world - final_position)
                )
                diagnostics["terminal_orientation_error_deg"] = (
                    _orientation_error_deg(target_quaternion_world, final_quaternion)
                )
                return False
            diagnostics["trajectory_shape"] = list(trajectory.shape)
            diagnostics["trajectory"] = {
                "waypoint_count": int(len(trajectory)),
                "joint_names": list(ACTIVE_ARM_JOINT_NAMES),
                "start_joint_positions_rad": trajectory[0].tolist(),
                "end_joint_positions_rad": trajectory[-1].tolist(),
                "max_adjacent_joint_delta_rad": (
                    0.0
                    if len(trajectory) < 2
                    else float(np.max(np.abs(np.diff(trajectory, axis=0))))
                ),
            }
            executed = self.executor.execute(trajectory, ACTIVE_ARM_JOINT_NAMES)
            diagnostics["outcome"] = (
                "success" if executed else "trajectory_execution_failed"
            )
            diagnostics["failure_code"] = (
                None if executed else "TRAJECTORY_EXECUTION_FAILED"
            )
            diagnostics["elapsed_s"] = self._clock() - start
            final_joint_positions = np.asarray(
                self.runtime.get_joint_positions(), dtype=np.float64
            ).reshape(20)
            final_position, final_quaternion = _tcp_pose_world(self.runtime, arm)
            diagnostics["final_joint_positions_rad"] = final_joint_positions.tolist()
            diagnostics["final_tcp_world"] = _pose_diagnostics(
                final_position, final_quaternion
            )
            diagnostics["terminal_position_error_m"] = float(
                np.linalg.norm(target_position_world - final_position)
            )
            diagnostics["terminal_orientation_error_deg"] = _orientation_error_deg(
                target_quaternion_world, final_quaternion
            )
            if hasattr(self.runtime, "get_joint_control_snapshot"):
                try:
                    diagnostics["controller_after"] = (
                        self.runtime.get_joint_control_snapshot()
                    )
                except Exception as error:
                    diagnostics["controller_after_error"] = (
                        f"{type(error).__name__}: {error}"
                    )
            return executed


__all__ = [
    "ACTIVE_ARM_JOINT_NAMES",
    "ATTACHMENT_LINKS",
    "Lift2ArmMotionPlanner",
    "TOOL_FRAMES",
]
