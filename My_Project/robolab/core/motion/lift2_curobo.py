"""Unified dual-arm CuRobo implementation of Lift2 ``move_hand``."""

from __future__ import annotations

import copy
import gc
from pathlib import Path
import threading
import time
from typing import Any
import warnings

import numpy as np

from .frames import (
    base_pose_to_world,
    pose_matrix,
    quaternion_xyzw_to_wxyz,
    world_pose_to_base,
)
from .lift2_model import ARM_JOINT_NAMES, FULL_JOINT_NAMES, validate_arm
from .trajectory_executor import Lift2TrajectoryExecutor, control_waypoints, densify_joint_trajectory


ACTIVE_ARM_JOINT_NAMES = (
    *ARM_JOINT_NAMES[0],
    *ARM_JOINT_NAMES[1],
)
ACTIVE_MOTION_JOINT_NAMES = (
    "joint4",
    *ACTIVE_ARM_JOINT_NAMES,
)
PLANAR_JOINT_NAMES = ("base_footprint_x_joint", "base_footprint_y_joint", "base_footprint_rz_joint")
WHOLE_BODY_NAMES = PLANAR_JOINT_NAMES + ACTIVE_MOTION_JOINT_NAMES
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
START_STATE_LIMIT_TOLERANCE_RAD = 1.0e-3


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


def _warmup_single_goal(planner):
    """Capture one CUDA graph shape in the simulator worker.

    Both CuRobo and PyTorch collect garbage for each graph capture. Flush old
    graph destructors first, then keep the large, live Kit scene out of those
    repeated scans. Objects created by warmup remain collectable throughout.
    """
    if gc.get_freeze_count():
        # Respect a pre-existing freeze owned by the host application.
        return planner.warmup(enable_graph=False, num_warmup_iterations=1)
    gc.collect()
    gc.freeze()
    try:
        return planner.warmup(enable_graph=False, num_warmup_iterations=1)
    finally:
        gc.unfreeze()


class Lift2ArmMotionPlanner:
    """One serialized MotionPlanner shared by both 6-DoF arms."""

    # A single Cartesian request is a single goal, not a three-element goalset.
    # Repeating it made CuRobo take its reduced goalset TrajOpt path and could
    # discard feasible IK seeds before trajectory optimization.
    batch_size = 1
    # Agent tools call this planner frequently.  A small CUDA-parallel seed
    # batch and a bounded retry are enough after sample_grasp_pose has already
    # screened the target for collision-aware IK feasibility.  The previous
    # 128/12 seed configuration with ten serial plan_pose retries routinely
    # consumed most of a 600 s policy budget under multi-worker contention.
    max_planning_attempts = 2
    max_attempts_per_batch = 2
    timeout_s = 15.0
    auxiliary_arm_hold_tolerance = 0.005
    terminal_position_tolerance_m = 0.03
    terminal_orientation_tolerance_deg = 5.0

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
        self._whole_body = None
        self._screen_solver = None
        if actual_joint_names not in (ACTIVE_MOTION_JOINT_NAMES, WHOLE_BODY_NAMES):
            raise ValueError(
                "Lift2 CuRobo cspace must contain joint4 and both 6DoF arms; "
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
        whole_body: bool = False,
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
        if whole_body:
            robot_kinematics["base_link"] = "base_footprint_x"
            cspace = robot_kinematics["cspace"]
            # Virtual planar DOFs in the starting base frame, never wheel angles.
            prefix = dict(joint_names=list(PLANAR_JOINT_NAMES), default_joint_position=[0.] * 3,
                          max_acceleration=[1., 1., 2.], max_jerk=[10., 10., 20.],
                          cspace_distance_weight=[4., 4., 2.], null_space_weight=[4., 4., 2.])
            for key, values in cspace.items():
                if isinstance(values, list):
                    cspace[key] = prefix.get(key, [1.] * 3) + values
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
        screen_robot = copy.deepcopy(robot_config) if not whole_body else None
        config = MotionPlannerCfg.create(
            robot=robot_config,
            scene_model=None,
            collision_cache=None,
            self_collision_check=True,
            device_cfg=device_cfg,
            num_ik_seeds=32,
            num_trajopt_seeds=4,
            optimizer_collision_activation_distance=0.001,
            use_cuda_graph=True,
            max_batch_size=1,
            max_goalset=1,
            interpolation_dt=0.05,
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
        result._screen_robot = screen_robot
        result._device = device
        result._robot_path = robot_path
        result._sync_locked_joint_values(runtime.get_joint_positions())
        # All public requests are single-goal. Capture that shape once.
        _warmup_single_goal(planner)
        return result

    def begin_episode(self) -> None:
        """Restart CuRobo's private samplers, independently of worker history."""
        with self._lock:
            self.planner.reset_seed()
            if self._screen_solver is not None:
                self._screen_solver.reset_seed()
            if self._whole_body is not None:
                self._whole_body.begin_episode()
            self.last_plan_diagnostics = None

    def destroy(self) -> None:
        if self._screen_solver is not None:
            self._screen_solver.destroy()
            self._screen_solver = None
        if self._whole_body is not None:
            self._whole_body.destroy()
            self._whole_body = None
        self.planner.destroy()

    def _control_path(self, trajectory):
        return control_waypoints(
            trajectory, self.runtime.get_sim_step_dt(),
            getattr(self.planner, "validate_self_collision_trajectory", None),
        )

    def plan_whole_body(self, target_pose, arm):
        """Lazily build the self-collision-only mobile model for explicit requests."""
        from curobo.types import JointState
        with self._lock:
            started = self._clock()
            cold = self._whole_body is None
            if cold:
                self._whole_body = type(self).create(
                    self.runtime, device=self._device, robot_config_path=self._robot_path,
                    whole_body=True,
                )
            mobile = self._whole_body
            diagnostics = {"scope": "whole_body", "cold_start": cold,
                           "initialization_s": self._clock() - started if cold else 0.}
            self.last_plan_diagnostics = diagnostics
            joints = self.runtime.get_joint_positions()
            mobile._sync_locked_joint_values(joints)
            q = mobile.device_cfg.to_device(np.r_[np.zeros(3), joints[3:16]].astype(np.float32))
            state = JointState.from_position(q.view(1, -1), joint_names=list(WHOLE_BODY_NAMES))
            mobile._validate_active_start_state(state)
            goal = mobile._goal(target_pose, arm)
            solve_start = self._clock()
            result = mobile.planner.plan_pose(goal, state, max_attempts=2, enable_graph_attempt=3)
            diagnostics["solve_s"] = self._clock() - solve_start
            path = self._successful_trajectory(result, WHOLE_BODY_NAMES)
            if path is None or not np.isfinite(path).all():
                return False
            diagnostics["solver_waypoints"] = len(path)
            path = mobile._control_path(path)
            diagnostics["commanded_waypoints"] = len(path)
            execute_start = self._clock()
            executed = self.runtime.execute_whole_body_trajectory(path)
            diagnostics["execution_s"] = self._clock() - execute_start
            if not executed:
                return False
            actual, quat = self.runtime.get_tcp_pose_world(arm)
            return bool(np.linalg.norm(actual - target_pose[0]) <= self.terminal_position_tolerance_m
                        and _orientation_error_deg(quat, quaternion_xyzw_to_wxyz(target_pose[1]))
                        <= self.terminal_orientation_tolerance_deg)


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
        self._update_locked(self._kinematics_instances(), full)

    @staticmethod
    def _update_locked(instances, full):
        for kinematics in instances:
            new_config = kinematics.config.kinematics_config.clone()
            locked = new_config.lock_jointstate
            if locked is None:
                continue
            for index, name in enumerate(locked.joint_names):
                if name in LOCKED_JOINT_INDICES:
                    locked.position[..., index] = full[LOCKED_JOINT_INDICES[name]]
            kinematics.update_kinematics_config(new_config)

    def _active_joint_state(self, full_joint_positions: np.ndarray, repeat: int = 1):
        from curobo.types import JointState

        mapping = dict(
            zip(FULL_JOINT_NAMES, np.asarray(full_joint_positions).reshape(20), strict=True)
        )
        positions = np.asarray(
            [mapping[name] for name in ACTIVE_MOTION_JOINT_NAMES], dtype=np.float32
        )
        tensor = self.device_cfg.to_device(positions).view(1, -1).repeat(repeat, 1)
        return JointState.from_position(
            tensor, joint_names=list(ACTIVE_MOTION_JOINT_NAMES)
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
        # PhysX position control can settle a joint a few hundred microradians
        # beyond a hard boundary.  CuRobo cannot consume that state verbatim,
        # but this numerical drift is small enough to clamp in the planner's
        # private copy (<= 0.057 degrees; <= 1 mm for joint4). This does not
        # change commanded targets or widen physical limits. Larger violations
        # still indicate a genuinely invalid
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

    def _configure_auxiliary_arm_hold(
        self, arm: int, *, allow_lift: bool
    ) -> tuple[int, ...]:
        """Hold the non-commanded arm in the unified 12-DoF arm model."""

        # Planner order is joint4, left arm, right arm.
        auxiliary_indices = tuple(range(7, 13)) if arm == 0 else tuple(range(1, 7))
        mask = np.zeros(len(ACTIVE_MOTION_JOINT_NAMES), dtype=np.float32)
        mask[list(auxiliary_indices)] = 1.0
        if not allow_lift:
            mask[0] = 1.0
        self.planner.update_joint_position_tracking_mask(
            mask,
            non_terminal_weight_factor=1.0,
        )
        return auxiliary_indices

    def _relax_auxiliary_boundary_tracking(
        self,
        auxiliary_indices: tuple[int, ...],
        full_joint_positions: np.ndarray,
        *,
        allow_lift: bool = True,
    ) -> list[str]:
        """Do not pin auxiliary joints that are already on a hard stop.

        CuRobo cannot satisfy an exact position-tracking target at a joint
        limit while also finding a collision-free trajectory for the active
        arm.  Only those boundary joints are released; the rest of the
        auxiliary arm remains position-tracked.
        """
        kinematics = getattr(self.planner, "kinematics", None)
        if kinematics is None:
            return []
        limits = (
            kinematics.config.get_joint_limits().position.detach().cpu().numpy()
        )
        mapping = dict(
            zip(FULL_JOINT_NAMES, np.asarray(full_joint_positions).reshape(20), strict=True)
        )
        mask = np.zeros(len(ACTIVE_MOTION_JOINT_NAMES), dtype=np.float32)
        mask[list(auxiliary_indices)] = 1.0
        # Updating auxiliary-arm tracking replaces the complete mask. Preserve
        # an explicit fixed-lift request rather than freeing joint4 here.
        if not allow_lift:
            mask[0] = 1.0
        released: list[str] = []
        for index in auxiliary_indices:
            value = float(mapping[ACTIVE_MOTION_JOINT_NAMES[index]])
            if min(value - float(limits[0, index]), float(limits[1, index]) - value) < 0.002:
                mask[index] = 0.0
                released.append(ACTIVE_MOTION_JOINT_NAMES[index])
        if released:
            self.planner.update_joint_position_tracking_mask(
                mask,
                non_terminal_weight_factor=1.0,
            )
        return released

    def _restore_tool_pose_criteria(self) -> None:
        from curobo.types import ToolPoseCriteria

        self.planner.update_tool_pose_criteria(
            {
                frame: ToolPoseCriteria(device_cfg=self.device_cfg)
                for frame in TOOL_FRAMES
            }
        )

    @staticmethod
    def _successful_trajectory(result: Any, names=ACTIVE_MOTION_JOINT_NAMES) -> np.ndarray | None:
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
        missing = [name for name in names if name not in returned_names]
        if missing:
            raise RuntimeError(
                f"CuRobo trajectory is missing required ARM joints: {missing}"
            )
        active_indices = [returned_names.index(name) for name in names]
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

    screen_batch_size = 8

    def check_pose_ik_batch(self, targets, *, arm, allow_lift):
        """Read-only pregrasp screening, independent of the motion CUDA graph."""
        arm = validate_arm(arm)
        if not targets:
            return []
        if len(targets) > self.screen_batch_size:
            raise ValueError("Too many pregrasps for one IK batch")
        if not allow_lift or len(targets) == 1 or getattr(self, "_screen_robot", None) is None:
            return [self.check_pose_ik(t, arm, allow_lift=allow_lift) for t in targets]

        # Keep all joint-state tensors (including jerk) at the captured size.
        # The pinned solver's built-in padding only expands some fields.
        count = len(targets)
        targets = [*targets, *([targets[0]] * (self.screen_batch_size - count))]
        from curobo.inverse_kinematics import InverseKinematics, InverseKinematicsCfg
        from curobo.types import GoalToolPose, Pose, ToolPoseCriteria

        with self._lock:
            if self._screen_solver is None:
                config = InverseKinematicsCfg.create(
                    robot=self._screen_robot, device_cfg=self.device_cfg,
                    optimizer_configs=["ik/lbfgs_ik.yml"], self_collision_check=True,
                    optimizer_collision_activation_distance=0.001, num_seeds=32,
                    max_batch_size=self.screen_batch_size, max_goalset=1, use_cuda_graph=True)
                self._screen_solver = InverseKinematics(config)
            solver = self._screen_solver
            full = self.runtime.get_joint_positions()
            self._update_locked([solver.kinematics], full)
            current = self._active_joint_state(full, repeat=len(targets))
            self._validate_active_start_state(current)
            base_pos, base_quat, _ = self.runtime.get_base_pose_world()
            goals = [world_pose_to_base(p, quaternion_xyzw_to_wxyz(q), base_pos, base_quat)
                     for p, q in targets]
            auxiliary = self.runtime.get_tcp_pose_base(1 - arm)
            poses = {}
            for i, name in enumerate(TOOL_FRAMES):
                positions, quaternions = zip(*(goals if i == arm else [auxiliary] * len(goals)))
                poses[name] = Pose(position=self.device_cfg.to_device(np.array(positions, np.float32)),
                                   quaternion=self.device_cfg.to_device(np.array(quaternions, np.float32)))
            solver.update_tool_pose_criteria({
                TOOL_FRAMES[arm]: ToolPoseCriteria(device_cfg=self.device_cfg),
                TOOL_FRAMES[1-arm]: ToolPoseCriteria(terminal_pose_axes_weight_factor=[0.] * 6,
                    non_terminal_pose_axes_weight_factor=[0.] * 6, device_cfg=self.device_cfg)})
            result = solver.solve_pose(
                GoalToolPose.from_poses(poses, ordered_tool_frames=list(TOOL_FRAMES)),
                return_seeds=solver.config.num_seeds, current_state=current)
            return result.success.reshape(len(targets), -1)[:count].any(dim=1).tolist()

    def check_pose_ik(
        self,
        target_pose: tuple[np.ndarray, np.ndarray],
        arm: int = 0,
        *,
        allow_lift: bool = True,
        reserve_lift_travel_m: float = 0.0,
    ) -> bool:
        """Check CuRobo IK feasibility without planning or robot motion.

        This is intentionally narrower than :meth:`plan_and_execute`: it is a
        bounded candidate-screening primitive that applies the same locked
        joints, selected/auxiliary arm criteria, joint limits, and CuRobo
        collision-aware IK solver, but never creates or executes a trajectory.
        """

        arm = validate_arm(arm)
        reserve_lift_travel_m = float(reserve_lift_travel_m)
        if reserve_lift_travel_m < 0.0:
            raise ValueError("reserve_lift_travel_m must be non-negative")
        if reserve_lift_travel_m > 0.0 and not allow_lift:
            raise ValueError("reserve_lift_travel_m requires allow_lift=True")
        with self._lock:
            started = self._clock()
            full_state = np.asarray(
                self.runtime.get_joint_positions(), dtype=np.float64
            ).reshape(20)
            self._sync_locked_joint_values(full_state)
            current_state = self._active_joint_state(full_state)
            self._validate_active_start_state(current_state)
            goal = self._goal(target_pose, arm)
            self._configure_auxiliary_arm_hold(arm, allow_lift=allow_lift)
            try:
                result = self.planner.ik_solver.solve_pose(
                    goal,
                    return_seeds=self.planner.ik_solver.config.num_seeds,
                    current_state=current_state,
                )
                success_value = getattr(result, "success", None)
                success_mask = (
                    None
                    if success_value is None
                    else success_value.detach().cpu().numpy().astype(bool)
                )
                reserved_lift_upper = None
                solution_lift_positions = None
                if reserve_lift_travel_m > 0.0:
                    lift_lower, lift_upper = self.runtime.get_lift_joint_limits()
                    reserved_lift_upper = max(
                        float(lift_lower),
                        float(lift_upper) - reserve_lift_travel_m,
                    )
                    solution = getattr(result, "solution", None)
                    solution_positions = getattr(solution, "position", solution)
                    if (
                        solution_positions is not None
                        and hasattr(solution_positions, "detach")
                    ):
                        solution_lift_positions = (
                            solution_positions.detach().cpu().numpy()[..., 0]
                        )
                        success_mask = success_mask & (
                            solution_lift_positions <= reserved_lift_upper + 1.0e-6
                        )
                feasible = bool(
                    success_mask is not None and np.any(success_mask)
                )
                diagnostics = {
                    "arm": arm,
                    "allow_lift": bool(allow_lift),
                    "reserve_lift_travel_m": reserve_lift_travel_m,
                    "reserved_lift_upper_m": reserved_lift_upper,
                    "solution_lift_positions_m": (
                        None
                        if solution_lift_positions is None
                        else solution_lift_positions.tolist()
                    ),
                    "ik_success": feasible,
                    "elapsed_s": self._clock() - started,
                    "result_type": type(result).__name__,
                }
                for field in (
                    "position_error", "rotation_error", "cspace_error",
                    "feasible", "seed_cost",
                ):
                    value = getattr(result, field, None)
                    if value is not None and hasattr(value, "detach"):
                        diagnostics[field] = value.detach().cpu().numpy().tolist()
                self.last_ik_screen_diagnostics = diagnostics
                return feasible
            except Exception as error:
                self.last_ik_screen_diagnostics = {
                    "arm": arm,
                    "allow_lift": bool(allow_lift),
                    "ik_success": False,
                    "elapsed_s": self._clock() - started,
                    "error": f"{type(error).__name__}: {error}",
                }
                return False
            finally:
                self._restore_tool_pose_criteria()

    def plan_and_execute(
        self,
        target_pose: tuple[np.ndarray, np.ndarray],
        arm: int = 0,
        *,
        allow_lift: bool = True,
        reserve_lift_travel_m: float = 0.0,
    ) -> bool:
        """Plan self-aware unified motion and execute it."""

        arm = validate_arm(arm)
        reserve_lift_travel_m = float(reserve_lift_travel_m)
        if reserve_lift_travel_m < 0.0:
            raise ValueError("reserve_lift_travel_m must be non-negative")
        if reserve_lift_travel_m > 0.0 and not allow_lift:
            raise ValueError("reserve_lift_travel_m requires allow_lift=True")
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
                start_joint_positions=np.asarray(
                    full_state, dtype=np.float64
                ).reshape(20).tolist(),
                active_tool_frame=TOOL_FRAMES[arm],
                auxiliary_tool_frame=TOOL_FRAMES[1 - arm],
                allow_lift=bool(allow_lift),
                reserve_lift_travel_m=reserve_lift_travel_m,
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
                        "joint_names": list(ACTIVE_MOTION_JOINT_NAMES),
                        "lower_rad": limits[0].tolist(),
                        "upper_rad": limits[1].tolist(),
                        "lower_margin_rad": lower_margin.tolist(),
                        "upper_margin_rad": upper_margin.tolist(),
                        "minimum_margin_rad": float(minimum_margin[minimum_index]),
                        "minimum_margin_joint": ACTIVE_MOTION_JOINT_NAMES[minimum_index],
                    }
            except Exception as error:
                diagnostics["joint_limit_diagnostic_error"] = (
                    f"{type(error).__name__}: {error}"
                )
            goal = self._goal(target_pose, arm)
            auxiliary_indices = self._configure_auxiliary_arm_hold(
                arm, allow_lift=allow_lift
            )
            released_auxiliary_joints = self._relax_auxiliary_boundary_tracking(
                auxiliary_indices, full_state, allow_lift=allow_lift
            )
            if released_auxiliary_joints:
                diagnostics["auxiliary_boundary_tracking_released"] = (
                    released_auxiliary_joints
                )
            auxiliary_start = (
                current_single.position.detach().cpu().numpy()[0, list(auxiliary_indices)]
            )
            lift_start = float(current_single.position.detach().cpu().numpy()[0, 0])
            goal_state = self._active_joint_state(full_state)
            # A real robot can arrive at a modeled hard stop after contact.
            # CuRobo's numerical IK seed is ill-conditioned at that exact
            # boundary, even when the requested Cartesian motion points back
            # into the legal workspace.  Nudge only the planner's private
            # start state into the legal interior; the simulator state and
            # all public joint limits remain unchanged.
            try:
                limits = (
                    self.planner.kinematics.config.get_joint_limits()
                    .position.detach().cpu().numpy()
                )
                inward_margin = 0.005
                for index in range(len(ACTIVE_MOTION_JOINT_NAMES)):
                    value = float(current_state.position[0, index].item())
                    lower = float(limits[0, index])
                    upper = float(limits[1, index])
                    if value - lower < 0.002:
                        current_state.position[0, index] = lower + inward_margin
                        diagnostics.setdefault("planner_start_limit_release", []).append(
                            {"joint": ACTIVE_MOTION_JOINT_NAMES[index], "delta_rad": inward_margin}
                        )
                    elif upper - value < 0.002:
                        current_state.position[0, index] = upper - inward_margin
                        diagnostics.setdefault("planner_start_limit_release", []).append(
                            {"joint": ACTIVE_MOTION_JOINT_NAMES[index], "delta_rad": -inward_margin}
                        )
            except (AttributeError, RuntimeError, TypeError, ValueError, IndexError):
                pass
            # A held auxiliary arm can legitimately be parked on a hard
            # stop (for example, a folded finger at 0 rad).  Asking CuRobo
            # to keep that exact boundary value makes its IK seed singular
            # even though the commanded arm has a valid solution.  Let the
            # trajectory move the auxiliary joint a few milliradians into
            # its legal interior; its tool-pose objective remains disabled,
            # so this is only a numerical escape from the stop, not an
            # uncontrolled auxiliary-arm motion.
            try:
                limits = (
                    self.planner.kinematics.config.get_joint_limits()
                    .position.detach().cpu().numpy()
                )
                inward_margin = 0.005
                for index in auxiliary_indices:
                    value = float(goal_state.position[0, index].item())
                    lower = float(limits[0, index])
                    upper = float(limits[1, index])
                    if value - lower < 0.002:
                        current_state.position[0, index] = lower + inward_margin
                        goal_state.position[0, index] = lower + inward_margin
                        diagnostics.setdefault("auxiliary_limit_release", []).append(
                            {"joint": ACTIVE_MOTION_JOINT_NAMES[index], "delta_rad": inward_margin}
                        )
                    elif upper - value < 0.002:
                        current_state.position[0, index] = upper - inward_margin
                        goal_state.position[0, index] = upper - inward_margin
                        diagnostics.setdefault("auxiliary_limit_release", []).append(
                            {"joint": ACTIVE_MOTION_JOINT_NAMES[index], "delta_rad": -inward_margin}
                        )
            except (AttributeError, RuntimeError, TypeError, ValueError, IndexError):
                pass
            reserved_lift_upper = None
            if reserve_lift_travel_m > 0.0:
                lift_lower, lift_upper = self.runtime.get_lift_joint_limits()
                reserved_lift_upper = max(
                    float(lift_lower), float(lift_upper) - reserve_lift_travel_m
                )
                preferred_lift = min(lift_start, reserved_lift_upper)
                goal_state.position[..., 0] = preferred_lift
                diagnostics.update(
                    reserved_lift_upper_m=reserved_lift_upper,
                    preferred_terminal_lift_m=preferred_lift,
                )
            elif allow_lift:
                # A carriage parked exactly at its upper stop leaves CuRobo
                # no feasible seed for a mostly-horizontal held-object move.
                # Release a small amount of carriage travel whenever the
                # carriage is parked at its upper stop.  At that stop the
                # arm may be unable to reach a placement target either above
                # or below the current TCP because the remaining arm
                # workspace is exhausted.  This is a planner precondition,
                # not a hidden task lift: the Cartesian target remains
                # authoritative and the arm compensates the 1 cm carriage
                # change as part of the same trajectory.
                try:
                    lift_lower, lift_upper = self.runtime.get_lift_joint_limits()
                    current_lift = float(lift_start)
                    if current_lift >= float(lift_upper) - 0.002:
                        safe_lift = max(float(lift_lower), float(lift_upper) - 0.01)
                        goal_state.position[..., 0] = safe_lift
                        diagnostics.update(
                            automatic_lift_release_m=current_lift - safe_lift,
                            automatic_lift_release_target_m=safe_lift,
                        )
                except (AttributeError, RuntimeError, TypeError, ValueError):
                    # Diagnostics/preconditioning must never make a valid
                    # Cartesian request fail on lightweight runtimes.
                    pass
            trajectory = None
            try:
                for attempt_index in range(self.max_attempts_per_batch):
                    result = self.planner.plan_pose(
                        goal,
                        current_state,
                        max_attempts=1,
                        enable_graph_attempt=self.max_attempts_per_batch + 1,
                        goal_state=goal_state,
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
                        terminal_lift = float(trajectory[-1, 0])
                        attempt["terminal_lift_m"] = terminal_lift
                        if (
                            reserved_lift_upper is not None
                            and terminal_lift > reserved_lift_upper + 1.0e-4
                        ):
                            # The reserve is a preference, not a reachability
                            # constraint.  High shelf/table targets may require
                            # nearly the full carriage stroke.  Rejecting an
                            # otherwise exact, collision-checked pregrasp here
                            # makes those objects categorically unreachable,
                            # even though the post-grasp lift already uses the
                            # available joint4 travel first and plans the
                            # remaining Cartesian displacement with the arm.
                            attempt["lift_reserve_satisfied"] = False
                            attempt["lift_reserve_shortfall_m"] = float(
                                terminal_lift - reserved_lift_upper
                            )
                        elif reserved_lift_upper is not None:
                            attempt["lift_reserve_satisfied"] = True
                    if trajectory is not None:
                        attempt["planned_lift_max_error_m"] = float(
                            np.max(np.abs(trajectory[:, 0] - lift_start))
                        )
                        if (
                            not allow_lift
                            and attempt["planned_lift_max_error_m"] > 1.0e-3
                        ):
                            # Position tracking is a soft cost, not a hard
                            # lock. Clamping a drifting Cartesian solution
                            # afterwards changes its TCP goal. Re-solve that
                            # goal with the real fixed-height arm kinematics.
                            attempt["fixed_lift_cartesian_drift_rejected"] = True
                            trajectory = None
                            break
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
                        if not allow_lift:
                            trajectory[:, 0] = lift_start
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
                if not allow_lift:
                    return self._plan_fixed_lift_pose_and_execute(
                        target_pose, arm, diagnostics, start
                    )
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
                elif any(
                    attempt.get("has_interpolated_trajectory")
                    or attempt.get("has_joint_solution")
                    for attempt in diagnostics["attempts"]
                ):
                    # CuRobo produced a candidate trajectory, but its success
                    # mask rejected it.  Keep this distinct from IK failure:
                    # the recovery path is to inspect limits/constraints or
                    # retry from a safer carriage state, not to resample poses.
                    diagnostics["failure_code"] = (
                        "CUROBO_TRAJECTORY_CONSTRAINT_REJECTED"
                    )
                else:
                    diagnostics["failure_code"] = (
                        "CUROBO_PLANNING_FAILED_UNCLASSIFIED"
                    )
                limits = diagnostics.get("active_joint_limits")
                released_boundary_joints = set(
                    diagnostics.get("auxiliary_boundary_tracking_released", [])
                )
                released_boundary_joints.update(
                    item.get("joint")
                    for item in diagnostics.get("planner_start_limit_release", [])
                    if isinstance(item, dict) and item.get("joint")
                )
                if (
                    diagnostics["failure_code"]
                    in {
                        "CUROBO_IK_INFEASIBLE",
                        "CUROBO_TRAJECTORY_CONSTRAINT_REJECTED",
                        "CUROBO_PLANNING_FAILED_UNCLASSIFIED",
                    }
                    and isinstance(limits, dict)
                    and float(limits.get("minimum_margin_rad", 1.0)) < 0.002
                    and limits.get("minimum_margin_joint") not in released_boundary_joints
                ):
                    diagnostics["failure_code"] = "CUROBO_START_AT_JOINT_LIMIT"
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
            diagnostics["solver_waypoints"] = len(trajectory)
            trajectory = self._control_path(trajectory)
            diagnostics["trajectory"] = {
                "waypoint_count": int(len(trajectory)),
                "joint_names": list(ACTIVE_MOTION_JOINT_NAMES),
                "start_joint_positions": trajectory[0].tolist(),
                "end_joint_positions": trajectory[-1].tolist(),
                "max_adjacent_joint_delta_rad": (
                    0.0
                    if len(trajectory) < 2
                    else float(np.max(np.abs(np.diff(trajectory, axis=0))))
                ),
            }
            planning_finished = self._clock()
            diagnostics["planning_elapsed_s"] = planning_finished - start
            executed = self.executor.execute(trajectory, ACTIVE_MOTION_JOINT_NAMES)
            diagnostics["execution_elapsed_s"] = self._clock() - planning_finished
            diagnostics["execution_diagnostics"] = copy.deepcopy(
                getattr(
                    self.runtime,
                    "last_active_joint_trajectory_diagnostics",
                    None,
                )
            )
            diagnostics["outcome"] = (
                "success" if executed else "trajectory_execution_failed"
            )
            diagnostics["trajectory_executor_joint_goal_reached"] = bool(executed)
            diagnostics["failure_code"] = (
                None if executed else "TRAJECTORY_EXECUTION_FAILED"
            )
            diagnostics["elapsed_s"] = self._clock() - start
            final_joint_positions = np.asarray(
                self.runtime.get_joint_positions(), dtype=np.float64
            ).reshape(20)
            final_position, final_quaternion = _tcp_pose_world(self.runtime, arm)
            diagnostics["final_joint_positions"] = final_joint_positions.tolist()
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
            # Production runtimes expose a direct measured world TCP pose.
            # Lightweight planner unit doubles may only provide base-frame FK;
            # retain their historical execution-only semantics.
            terminal_reached = bool(
                not hasattr(self.runtime, "get_tcp_pose_world")
                or (
                    diagnostics["terminal_position_error_m"]
                    <= self.terminal_position_tolerance_m
                    and diagnostics["terminal_orientation_error_deg"]
                    <= self.terminal_orientation_tolerance_deg
                )
            )
            diagnostics["terminal_pose_reached"] = terminal_reached
            if terminal_reached:
                diagnostics["outcome"] = "success"
                diagnostics["failure_code"] = None
            elif executed:
                diagnostics["outcome"] = "terminal_pose_not_reached"
                diagnostics["failure_code"] = "TERMINAL_POSE_NOT_REACHED"
            return terminal_reached

    def _plan_fixed_lift_pose_and_execute(
        self, target_pose, arm, diagnostics, started
    ) -> bool:
        """Keep a fixed-lift pose request fixed during IK and execution."""
        from .lift2_model import Lift2Kinematics

        full = np.asarray(self.runtime.get_joint_positions(), dtype=np.float64).reshape(20)
        position_world = np.asarray(target_pose[0], dtype=np.float64).reshape(3)
        quaternion_world = quaternion_xyzw_to_wxyz(target_pose[1])
        base_position, base_quaternion, _ = self.runtime.get_base_pose_world()
        position_base, quaternion_base = world_pose_to_base(
            position_world, quaternion_world, base_position, base_quaternion
        )
        if not hasattr(self, "_fixed_lift_kinematics"):
            self._fixed_lift_kinematics = Lift2Kinematics()
        model = self._fixed_lift_kinematics
        arm_slice = slice(4, 10) if arm == 0 else slice(10, 16)
        diagnostics["fixed_lift_recovery"] = "fixed_height_ik_then_validated_cspace"
        try:
            target = full.copy()
            target[arm_slice] = model.solve(
                arm, pose_matrix(position_base, quaternion_base),
                full[arm_slice], float(full[3]),
                position_tolerance=self.terminal_position_tolerance_m,
                orientation_tolerance_degrees=self.terminal_orientation_tolerance_deg,
            )
        except (ValueError, RuntimeError) as error:
            diagnostics.update(
                outcome="fixed_lift_ik_failed", failure_code="CUROBO_IK_INFEASIBLE",
                fixed_lift_ik_error=str(error), elapsed_s=self._clock() - started,
            )
            return False
        diagnostics["fixed_lift_ik_diagnostics"] = copy.deepcopy(model.last_solve_diagnostics)
        try:
            self.plan_joint_state_and_execute(target, arm=arm)
            cspace = copy.deepcopy(self.last_plan_diagnostics)
        finally:
            self.last_plan_diagnostics = diagnostics
        diagnostics["fixed_lift_cspace"] = cspace
        final_position, final_quaternion = _tcp_pose_world(self.runtime, arm)
        position_error = float(np.linalg.norm(position_world-final_position))
        orientation_error = _orientation_error_deg(quaternion_world, final_quaternion)
        # A rejected trajectory must never become successful just because the
        # current pose happens to be close to the requested endpoint.
        attempted = "trajectory" in cspace
        reached = bool(
            attempted and position_error <= self.terminal_position_tolerance_m
            and orientation_error <= self.terminal_orientation_tolerance_deg
        )
        diagnostics.update(
            outcome="success" if reached else cspace.get("outcome", "planning_failed"),
            failure_code=None if reached else cspace.get("failure_code") or "TERMINAL_POSE_NOT_REACHED",
            final_tcp_world=_pose_diagnostics(final_position, final_quaternion),
            terminal_position_error_m=position_error,
            terminal_orientation_error_deg=orientation_error,
            terminal_pose_reached=reached,
            elapsed_s=self._clock()-started,
        )
        if attempted and not reached:
            diagnostics.update(outcome="terminal_pose_not_reached", failure_code="TERMINAL_POSE_NOT_REACHED")
        return reached

    def plan_joint_state_and_execute(
        self,
        target_full_joint_positions: np.ndarray,
        arm: int = 0,
    ) -> bool:
        """Plan to an exact arm configuration while holding lift/other arm.

        This is used for contact-sensitive motions after a Cartesian target has
        first been solved with a fixed carriage height.  Planning in c-space
        avoids the redundant Cartesian solver exchanging the full joint4
        stroke for compensating arm motion while still retaining CuRobo's
        trajectory and self collision checks.
        """

        arm = validate_arm(arm)
        target_full = np.asarray(target_full_joint_positions, dtype=np.float64).reshape(20)
        if not np.all(np.isfinite(target_full)):
            raise ValueError("Lift2 CuRobo joint goal contains NaN or infinity")
        with self._lock:
            started = self._clock()
            current_full = np.asarray(self.runtime.get_joint_positions(), dtype=np.float64)
            current_state = self._active_joint_state(current_full)
            target_state = self._active_joint_state(target_full)
            self._validate_active_start_state(current_state)
            self._validate_active_start_state(target_state)
            current_active = current_state.position.detach().cpu().numpy()[0]
            target_active = target_state.position.detach().cpu().numpy()[0]
            hold_indices = (
                0,
                *(range(7, 13) if arm == 0 else range(1, 7)),
            )
            # The target must already preserve joint4 and the auxiliary arm;
            # reject caller mistakes instead of silently changing semantics.
            hold_error = float(
                np.max(np.abs(target_active[list(hold_indices)] - current_active[list(hold_indices)]))
            )
            diagnostics: dict[str, Any] = {
                "arm": arm,
                "mode": "exact_joint_goal",
                "outcome": "planning",
                "held_joint_names": [ACTIVE_MOTION_JOINT_NAMES[i] for i in hold_indices],
                "held_joint_target_error_rad": hold_error,
                "start_joint_positions": current_active.tolist(),
                "target_joint_positions": target_active.tolist(),
            }
            self.last_plan_diagnostics = diagnostics
            if hold_error > 1.0e-4:
                diagnostics.update(
                    outcome="invalid_joint_goal",
                    failure_code="HELD_JOINT_TARGET_CHANGED",
                    elapsed_s=self._clock() - started,
                )
                return False

            trajectory = None
            solve_started = self._clock()
            result = self.planner.plan_cspace(
                target_state,
                current_state,
                max_attempts=self.max_attempts_per_batch,
                enable_graph_attempt=self.max_attempts_per_batch + 1,
            )
            diagnostics["cspace_solve_s"] = self._clock() - solve_started
            diagnostics["cspace_result_type"] = type(result).__name__
            diagnostics["cspace_status"] = (
                None if result is None else getattr(result, "status", None)
            )
            if result is not None and getattr(result, "success", None) is not None:
                diagnostics["cspace_success"] = (
                    result.success.detach().cpu().numpy().astype(bool).tolist()
                )
            trajectory = self._successful_trajectory(result)
            if trajectory is None:
                # An exact IK endpoint is already available here. TrajOpt can
                # still fail to converge for a short, ordinary retreat from
                # contact, especially at a joint4 limit.  A dense straight
                # c-space segment is a useful deterministic fallback, but it
                # is accepted only when the same CuRobo self
                # collision validator approves the complete segment.
                linear = densify_joint_trajectory(
                    np.vstack((current_active, target_active)),
                    max_inter_distance=0.01,
                )
                validator = getattr(
                    self.planner, "validate_self_collision_trajectory", None
                )
                if validator is not None:
                    valid, validation = validator(linear)
                    diagnostics["linear_fallback_validation"] = validation
                    diagnostics["linear_fallback_valid"] = bool(valid)
                    if valid:
                        trajectory = linear
                        diagnostics["trajectory_source"] = (
                            "collision_validated_linear_cspace_fallback"
                        )
                else:
                    diagnostics["linear_fallback_valid"] = False
                    diagnostics["linear_fallback_reason"] = (
                        "collision_validator_unavailable"
                    )
            if trajectory is None:
                diagnostics.update(
                    outcome="planning_failed",
                    failure_code="CUROBO_CSPACE_PLANNING_FAILED",
                    elapsed_s=self._clock() - started,
                )
                return False

            diagnostics.setdefault("trajectory_source", "curobo_trajopt")

            # C-space optimization should already satisfy these goals. Freeze
            # contact-sensitive held joints exactly and reject any collision
            # introduced by that numerical cleanup.
            trajectory[:, list(hold_indices)] = current_active[list(hold_indices)]
            validator = getattr(self.planner, "validate_self_collision_trajectory", None)
            if validator is not None:
                valid, validation = validator(trajectory)
                diagnostics["frozen_trajectory_validation"] = validation
                if not valid:
                    diagnostics.update(
                        outcome="frozen_trajectory_collision",
                        failure_code="CUROBO_FROZEN_TRAJECTORY_COLLISION_REJECTED",
                        elapsed_s=self._clock() - started,
                    )
                    return False
            diagnostics["solver_waypoints"] = len(trajectory)
            trajectory = self._control_path(trajectory)
            diagnostics["trajectory"] = {
                "waypoint_count": int(len(trajectory)),
                "joint_names": list(ACTIVE_MOTION_JOINT_NAMES),
                "start_joint_positions": trajectory[0].tolist(),
                "end_joint_positions": trajectory[-1].tolist(),
            }
            executed = self.executor.execute(trajectory, ACTIVE_MOTION_JOINT_NAMES)
            diagnostics["execution_diagnostics"] = copy.deepcopy(
                getattr(
                    self.runtime,
                    "last_active_joint_trajectory_diagnostics",
                    None,
                )
            )
            final_full = np.asarray(self.runtime.get_joint_positions(), dtype=np.float64)
            final_active = self._active_joint_state(final_full).position.detach().cpu().numpy()[0]
            terminal_error = float(np.max(np.abs(final_active - target_active)))
            reached = bool(executed and terminal_error <= 0.02)
            diagnostics.update(
                outcome="success" if reached else "terminal_joint_goal_not_reached",
                failure_code=None if reached else "TERMINAL_JOINT_GOAL_NOT_REACHED",
                terminal_max_joint_error_rad=terminal_error,
                final_joint_positions=final_active.tolist(),
                elapsed_s=self._clock() - started,
            )
            return reached


__all__ = [
    "ACTIVE_ARM_JOINT_NAMES",
    "ACTIVE_MOTION_JOINT_NAMES",
    "Lift2ArmMotionPlanner",
    "TOOL_FRAMES",
]
