"""CuRobo base motion planning for the project ARX Lift2 runtime."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import math
from pathlib import Path
import threading
import time
from typing import Any

import numpy as np
from scipy.spatial.transform import Rotation

from .frames import invert_transform, pose_matrix
from .lift2_model import FULL_JOINT_NAMES
from .trajectory_executor import densify_joint_trajectory


BASE_CSPACE_JOINT_NAMES = (
    "base_footprint_x_joint",
    "base_footprint_y_joint",
    "base_footprint_rz_joint",
)
CAPX_MAX_PLANNING_ATTEMPTS = 100
CAPX_BATCH_SIZE = 2
CAPX_MAX_ATTEMPTS_PER_CALL = math.ceil(
    CAPX_MAX_PLANNING_ATTEMPTS / CAPX_BATCH_SIZE
)
CAPX_TIMEOUT_S = 60.0
CAPX_MAX_INTER_DISTANCE = 0.01
CAPX_COLLISION_ACTIVATION_DISTANCE = 0.005
CAPX_MESH_CACHE_SIZE = 2048
CAPX_OBB_CACHE_SIZE = 10
CAPX_BASE_POSITION_TOLERANCE = 0.005
CAPX_BASE_YAW_TOLERANCE = 0.03
CAPX_DEFAULT_ATTACHED_OBJECT_SCALE = 0.8
ATTACHMENT_LINKS = ("left_attached_object", "right_attached_object")


class Lift2BaseMotionPlanner:
    """Plan Lift2 base x/y/yaw trajectories through the live collision world."""

    def __init__(
        self,
        runtime: Any,
        planner: Any,
        *,
        device_cfg: Any,
        clock=time.monotonic,
    ) -> None:
        self.runtime = runtime
        self.planner = planner
        self.device_cfg = device_cfg
        self._clock = clock
        self._lock = threading.RLock()
        self.last_plan_diagnostics: dict[str, Any] | None = None
        # Static USD collision geometry is extracted once during planner
        # creation. Navigation calls reuse these records and only rebuild the
        # robot-local CuRobo scene for the current base pose.
        self._cached_collision_world: dict[str, Any] | None = None
        actual = tuple(planner.joint_names)
        if actual != BASE_CSPACE_JOINT_NAMES:
            raise ValueError(
                "Lift2 CuRobo BASE cspace must be exactly "
                f"{BASE_CSPACE_JOINT_NAMES}, got {actual}"
            )
        if tuple(planner.tool_frames) != ("base_link",):
            raise ValueError(
                "Lift2 CuRobo BASE target frame must be base_link, got "
                f"{tuple(planner.tool_frames)}"
            )

    @classmethod
    def create(
        cls,
        runtime: Any,
        *,
        device: str = "cuda:0",
        robot_config_path: str | Path | None = None,
    ) -> "Lift2BaseMotionPlanner":
        """Create the BASE embodiment with Cap-X's CuRobo parameters."""

        from curobo.config_io import load_yaml
        from curobo.content import get_task_configs_path
        from curobo.batch_motion_planner import BatchMotionPlanner
        from curobo.motion_planner import MotionPlannerCfg
        from curobo.types import DeviceCfg

        project_root = Path(__file__).resolve().parents[3]
        robot_path = Path(
            robot_config_path
            or project_root / "assets/robots/ARX-lift2/curobo/robot.yaml"
        ).resolve()
        if not robot_path.is_file():
            raise FileNotFoundError(
                f"Lift2 CuRobo robot config not found: {robot_path}"
            )

        robot_config = load_yaml(str(robot_path))
        robot_kinematics = robot_config["robot_cfg"]["kinematics"]
        robot_asset_root = robot_path.parent.parent
        robot_kinematics["asset_root_path"] = str(robot_asset_root)
        robot_kinematics["urdf_path"] = str(robot_asset_root / "urdf/lift2.urdf")
        robot_kinematics["base_link"] = "base_footprint_x"
        robot_kinematics["tool_frames"] = ["base_link"]

        # Cap-X's BASE embodiment optimizes only the three virtual holonomic
        # joints and locks every articulation joint at the current sim value.
        base_cspace = deepcopy(robot_kinematics["cspace"])
        articulation_cspace_names = tuple(base_cspace["joint_names"])
        base_cspace.update(
            joint_names=list(BASE_CSPACE_JOINT_NAMES),
            default_joint_position=[0.0, 0.0, 0.0],
            max_acceleration=[10.0, 10.0, 10.0],
            max_jerk=[500.0, 500.0, 500.0],
            acceleration_scale=[1.0, 1.0, 1.0],
            jerk_scale=[1.0, 1.0, 1.0],
            velocity_scale=[1.0, 1.0, 1.0],
            cspace_distance_weight=[1.0, 1.0, 1.0],
            null_space_weight=[1.0, 1.0, 1.0],
            null_space_maximum_distance=[1.0, 1.0, 1.0],
        )
        robot_kinematics["cspace"] = base_cspace
        full = np.asarray(runtime.get_joint_positions(), dtype=np.float64).reshape(20)
        full_by_name = dict(zip(FULL_JOINT_NAMES, full, strict=True))
        robot_kinematics["lock_joints"] = {
            name: float(full_by_name[name]) for name in articulation_cspace_names
        }

        device_cfg = DeviceCfg(device=device)
        trajopt_transition = load_yaml(
            str(
                get_task_configs_path()
                / "trajopt/transition_bspline_trajopt.yml"
            )
        )
        trajopt_transition["transition_model_cfg"]["n_knots"] = 32
        sim_dt = float(runtime.get_sim_step_dt())
        config = MotionPlannerCfg.create(
            robot=robot_config,
            scene_model=None,
            collision_cache={
                "mesh": CAPX_MESH_CACHE_SIZE,
                "cuboid": CAPX_OBB_CACHE_SIZE,
            },
            self_collision_check=True,
            device_cfg=device_cfg,
            num_ik_seeds=128,
            num_trajopt_seeds=4,
            optimizer_collision_activation_distance=(
                CAPX_COLLISION_ACTIVATION_DISTANCE
            ),
            use_cuda_graph=True,
            max_batch_size=CAPX_BATCH_SIZE,
            max_goalset=1,
            interpolation_dt=sim_dt,
            interpolation_buffer_size=4000,
            trajopt_transition_model=trajopt_transition,
        )
        print(
            "[RoboLab/Lift2Tools] Creating CuRobo BASE planner...",
            flush=True,
        )
        planner = BatchMotionPlanner(config)
        result = cls(runtime, planner, device_cfg=device_cfg)
        result._sync_locked_joint_values(full)
        print(
            "[RoboLab/Lift2Tools] Warming up CuRobo BASE planner...",
            flush=True,
        )
        planner.warmup(enable_graph=False, warmup_js_trajopt=False)
        print(
            "[RoboLab/Lift2Tools] Extracting CuRobo BASE collision cache...",
            flush=True,
        )
        result._initialize_collision_world_cache()
        return result

    def begin_episode(self) -> None:
        """Restart CuRobo's private samplers for this episode."""
        with self._lock:
            self.planner.reset_seed()
            self.last_plan_diagnostics = None

    def destroy(self) -> None:
        self._cached_collision_world = None
        self.planner.destroy()

    def _initialize_collision_world_cache(self) -> None:
        """Extract static live USD collision geometry once per planner."""

        started = self._clock()
        extracted = self.runtime.get_navigation_collision_meshes()
        mesh_records = extracted.get("meshes", [])
        if len(mesh_records) > CAPX_MESH_CACHE_SIZE:
            raise RuntimeError(
                "Live USD collision world exceeds Cap-X mesh cache: "
                f"{len(mesh_records)} > {CAPX_MESH_CACHE_SIZE}"
            )
        if not mesh_records:
            raise RuntimeError(
                "Live USD stage contains no enabled collision meshes for CuRobo BASE"
            )
        self._cached_collision_world = extracted
        vertex_count = sum(
            int(np.asarray(record["vertices_world"]).reshape(-1, 3).shape[0])
            for record in mesh_records
        )
        print(
            "[RoboLab/Lift2Tools] Cached CuRobo BASE collision world: "
            f"meshes={len(mesh_records)}, vertices={vertex_count}, "
            f"duration_s={self._clock() - started:.3f}",
            flush=True,
        )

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

    def _sync_locked_joint_values(self, full_joint_positions: Any) -> None:
        values = dict(
            zip(
                FULL_JOINT_NAMES,
                np.asarray(full_joint_positions, dtype=np.float64).reshape(20),
                strict=True,
            )
        )
        for kinematics in self._kinematics_instances():
            new_config = kinematics.config.kinematics_config.clone()
            locked = new_config.lock_jointstate
            if locked is None:
                continue
            for index, name in enumerate(locked.joint_names):
                if name in values:
                    locked.position[..., index] = values[name]
            kinematics.update_kinematics_config(new_config)

    def _propagate_trajopt_kinematics(self) -> None:
        source = self.planner.trajopt_solver.kinematics.config.kinematics_config
        for kinematics in self._kinematics_instances():
            if kinematics is self.planner.trajopt_solver.kinematics:
                continue
            kinematics.update_kinematics_config(source.clone())

    def _held_geometries(self) -> dict[int, dict[str, Any]]:
        held: dict[int, dict[str, Any]] = {}
        if not hasattr(self.runtime, "get_held_object_geometry"):
            return held
        for arm in (0, 1):
            geometry = self.runtime.get_held_object_geometry(arm)
            if geometry:
                if not geometry.get("prim_path"):
                    raise RuntimeError(
                        "Held-object collision attachment requires its live prim_path"
                    )
                held[arm] = geometry
        return held

    def _update_collision_world(
        self,
        start_position_world: np.ndarray,
        start_yaw_world: float,
        held_geometries: dict[int, dict[str, Any]],
    ) -> tuple[dict[str, Any], dict[int, list[Any]]]:
        from curobo.scene import Mesh, Scene

        extracted = self._cached_collision_world
        if extracted is None:
            # Compatibility for tests or manually constructed planners that do
            # not go through the classmethod factory.
            self._initialize_collision_world_cache()
            extracted = self._cached_collision_world
        assert extracted is not None
        mesh_records = extracted["meshes"]
        if len(mesh_records) > CAPX_MESH_CACHE_SIZE:
            raise RuntimeError(
                "Live collision world exceeds Cap-X mesh cache: "
                f"{len(mesh_records)} > {CAPX_MESH_CACHE_SIZE}"
            )

        rotation_world_from_root = Rotation.from_euler(
            "z", start_yaw_world
        ).as_matrix()
        rotation_root_from_world = rotation_world_from_root.T
        meshes = []
        attached_meshes: dict[int, list[Any]] = {
            arm: [] for arm in held_geometries
        }
        manifest = []
        conversion_started = self._clock()
        total_vertices = sum(
            int(np.asarray(record["vertices_world"]).reshape(-1, 3).shape[0])
            for record in mesh_records
        )
        print(
            "[RoboLab/Lift2Tools] Building robot-local CuRobo scene: "
            f"meshes={len(mesh_records)}, vertices={total_vertices}",
            flush=True,
        )
        for record in mesh_records:
            vertices_world = np.asarray(
                record["vertices_world"], dtype=np.float64
            ).reshape(-1, 3)
            held_arm = next(
                (
                    arm
                    for arm, geometry in held_geometries.items()
                    if str(record["prim_path"]).startswith(
                        str(geometry["prim_path"]).rstrip("/") + "/"
                    )
                    or str(record["prim_path"]) == str(geometry["prim_path"])
                ),
                None,
            )
            if held_arm is not None:
                tcp_position, tcp_quaternion = self.runtime.get_tcp_pose_world(
                    held_arm
                )
                tcp_from_world = invert_transform(
                    pose_matrix(tcp_position, tcp_quaternion)
                )
                vertices_tcp = (
                    tcp_from_world[:3, :3] @ vertices_world.T
                    + tcp_from_world[:3, 3:4]
                ).T
                attached_meshes[held_arm].append(
                    Mesh.from_polygon_faces(
                        name=record["name"],
                        vertices=vertices_tcp.tolist(),
                        faces=np.asarray(record["faces"], dtype=np.int64).tolist(),
                        face_counts=np.asarray(
                            record["face_counts"], dtype=np.int64
                        ).tolist(),
                        pose=[0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0],
                        scale=[CAPX_DEFAULT_ATTACHED_OBJECT_SCALE] * 3,
                    )
                )
                continue
            vertices_root = (
                vertices_world - start_position_world
            ) @ rotation_root_from_world.T
            obstacle = Mesh.from_polygon_faces(
                name=record["name"],
                vertices=vertices_root.tolist(),
                faces=np.asarray(record["faces"], dtype=np.int64).tolist(),
                face_counts=np.asarray(
                    record["face_counts"], dtype=np.int64
                ).tolist(),
                pose=[0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0],
            )
            meshes.append(obstacle)
            manifest.append(
                {
                    "name": record["name"],
                    "prim_path": record["prim_path"],
                    "vertex_count": int(len(vertices_root)),
                    "triangle_index_count": int(len(obstacle.faces)),
                    "planner_aabb_lower": vertices_root.min(axis=0).tolist(),
                    "planner_aabb_upper": vertices_root.max(axis=0).tolist(),
                }
            )
        conversion_duration = self._clock() - conversion_started
        print(
            "[RoboLab/Lift2Tools] CuRobo mesh conversion complete: "
            f"duration_s={conversion_duration:.3f}",
            flush=True,
        )
        scene = Scene(mesh=meshes)
        update_started = self._clock()
        print(
            "[RoboLab/Lift2Tools] Updating CuRobo collision world...",
            flush=True,
        )
        self.planner.update_world(scene)
        update_duration = self._clock() - update_started
        print(
            "[RoboLab/Lift2Tools] CuRobo collision world updated: "
            f"duration_s={update_duration:.3f}",
            flush=True,
        )
        diagnostics = {
            "privileged_source": extracted["privileged_source"],
            "included_mesh_count": len(meshes),
            "mesh_manifest": manifest,
            "stage_records": extracted["records"],
            "mesh_conversion_duration_s": conversion_duration,
            "update_world_duration_s": update_duration,
            "attached_objects": {
                str(arm): {
                    "name": geometry["name"],
                    "prim_path": geometry["prim_path"],
                    "collision_mesh_count": len(attached_meshes[arm]),
                    "scale": CAPX_DEFAULT_ATTACHED_OBJECT_SCALE,
                    "attached_link": ATTACHMENT_LINKS[arm],
                }
                for arm, geometry in held_geometries.items()
            },
        }
        for arm, geometry in held_geometries.items():
            if not attached_meshes[arm]:
                raise RuntimeError(
                    "No live collision meshes found for held object "
                    f"{geometry['name']!r} at {geometry['prim_path']}"
                )
            if len(attached_meshes[arm]) > 32:
                raise RuntimeError(
                    "Cap-X supports at most 32 held-object collision meshes, got "
                    f"{len(attached_meshes[arm])} for {geometry['name']!r}"
                )
        return diagnostics, attached_meshes

    @contextmanager
    def _held_attachments(
        self,
        current_state: Any,
        attached_meshes: dict[int, list[Any]],
    ):
        manager = self.planner.attachment_manager
        attached_links: list[str] = []
        try:
            for arm, obstacles in attached_meshes.items():
                link_name = ATTACHMENT_LINKS[arm]
                manager.attach(
                    current_state,
                    obstacles,
                    link_name=link_name,
                    num_spheres=16,
                    surface_radius=0.002,
                )
                attached_links.append(link_name)
            if attached_links:
                self._propagate_trajopt_kinematics()
            yield
        finally:
            for link_name in reversed(attached_links):
                manager.detach(link_name=link_name)
            if attached_links:
                self._propagate_trajopt_kinematics()

    def _current_state(self) -> Any:
        from curobo.types import JointState

        tensor = self.device_cfg.to_device(
            np.zeros(
                (CAPX_BATCH_SIZE, len(BASE_CSPACE_JOINT_NAMES)),
                dtype=np.float32,
            )
        )
        return JointState.from_position(
            tensor, joint_names=list(BASE_CSPACE_JOINT_NAMES)
        )

    def _goal(
        self,
        goal_world: np.ndarray,
        start_position_world: np.ndarray,
        start_yaw_world: float,
    ) -> tuple[Any, np.ndarray]:
        from curobo.types import GoalToolPose, Pose

        rotation_root_from_world = Rotation.from_euler(
            "z", -start_yaw_world
        ).as_matrix()
        delta_world = np.asarray(
            [
                goal_world[0] - start_position_world[0],
                goal_world[1] - start_position_world[1],
                0.0,
            ],
            dtype=np.float64,
        )
        delta_root = rotation_root_from_world @ delta_world
        yaw_root = float(
            np.arctan2(
                np.sin(goal_world[2] - start_yaw_world),
                np.cos(goal_world[2] - start_yaw_world),
            )
        )
        quaternion_xyzw = Rotation.from_euler("z", yaw_root).as_quat()
        quaternion_wxyz = quaternion_xyzw[[3, 0, 1, 2]]
        position = self.device_cfg.to_device(
            np.repeat(
                np.asarray([delta_root], dtype=np.float32),
                CAPX_BATCH_SIZE,
                axis=0,
            )
        )
        quaternion = self.device_cfg.to_device(
            np.repeat(
                np.asarray([quaternion_wxyz], dtype=np.float32),
                CAPX_BATCH_SIZE,
                axis=0,
            )
        )
        goal = GoalToolPose.from_poses(
            {"base_link": Pose(position=position, quaternion=quaternion)},
            ordered_tool_frames=["base_link"],
            num_goalset=1,
        )
        return goal, np.asarray(
            [delta_root[0], delta_root[1], yaw_root], dtype=np.float64
        )

    @staticmethod
    def _successful_trajectory(result: Any) -> np.ndarray | None:
        if result is None or result.success is None:
            return None
        success = result.success.detach().cpu().numpy().astype(bool)
        coordinates = np.argwhere(success)
        if not len(coordinates):
            return None
        coordinate = tuple(int(value) for value in coordinates[0])
        trajectory = result.interpolated_trajectory
        if trajectory is None:
            trajectory = result.js_solution
        if trajectory is None:
            return None
        positions = trajectory.position.detach().cpu().numpy()
        if positions.ndim == 2:
            selected = positions
        elif positions.ndim == 3:
            selected = positions[coordinate[0]]
        else:
            raise RuntimeError(
                f"Unexpected CuRobo BASE trajectory shape: {positions.shape}"
            )
        if result.interpolated_last_tstep is not None and positions.ndim > 2:
            last_steps = result.interpolated_last_tstep.detach().cpu().numpy()
            last = int(last_steps if last_steps.ndim == 0 else last_steps[coordinate])
            selected = selected[: last + 1]
        returned_names = tuple(trajectory.joint_names)
        missing = [
            name for name in BASE_CSPACE_JOINT_NAMES if name not in returned_names
        ]
        if missing:
            raise RuntimeError(
                f"CuRobo BASE trajectory is missing required joints: {missing}"
            )
        indices = [returned_names.index(name) for name in BASE_CSPACE_JOINT_NAMES]
        return np.asarray(selected[:, indices], dtype=np.float64)

    @staticmethod
    def _local_trajectory_to_world(
        local: np.ndarray,
        start_position_world: np.ndarray,
        start_yaw_world: float,
    ) -> np.ndarray:
        rotation_world_from_root = Rotation.from_euler(
            "z", start_yaw_world
        ).as_matrix()[:2, :2]
        world = np.empty_like(local)
        world[:, :2] = (
            local[:, :2] @ rotation_world_from_root.T
            + start_position_world[:2]
        )
        world[:, 2] = start_yaw_world + local[:, 2]
        world[:, 2] = np.arctan2(np.sin(world[:, 2]), np.cos(world[:, 2]))
        return world

    def plan_and_execute(self, pose_xyyaw_world: Any) -> bool:
        """Update the live world, plan with CuRobo BASE, and execute it."""

        goal_world = np.asarray(pose_xyyaw_world, dtype=np.float64).reshape(3)
        if not np.all(np.isfinite(goal_world)):
            raise ValueError("Navigation goal must contain finite world x, y and yaw")

        with self._lock:
            started = self._clock()
            start_position, _, start_yaw = self.runtime.get_base_pose_world()
            start_position = np.asarray(start_position, dtype=np.float64).reshape(3)
            diagnostics: dict[str, Any] = {
                "outcome": "planning",
                "requested_goal_xyyaw": goal_world.tolist(),
                "start_xyyaw": [
                    float(start_position[0]),
                    float(start_position[1]),
                    float(start_yaw),
                ],
                "capx_parameters": {
                    "batch_size": CAPX_BATCH_SIZE,
                    "max_planning_attempts": CAPX_MAX_PLANNING_ATTEMPTS,
                    "max_attempts_per_call": CAPX_MAX_ATTEMPTS_PER_CALL,
                    "timeout_s": CAPX_TIMEOUT_S,
                    "collision_activation_distance_m": (
                        CAPX_COLLISION_ACTIVATION_DISTANCE
                    ),
                    "max_inter_distance": CAPX_MAX_INTER_DISTANCE,
                    "mesh_cache_size": CAPX_MESH_CACHE_SIZE,
                    "obb_cache_size": CAPX_OBB_CACHE_SIZE,
                },
            }
            self.last_plan_diagnostics = diagnostics
            full_state = self.runtime.get_joint_positions()
            self._sync_locked_joint_values(full_state)
            held_geometries = self._held_geometries()
            collision_diagnostics, attached_meshes = self._update_collision_world(
                start_position, float(start_yaw), held_geometries
            )
            diagnostics["collision_world"] = collision_diagnostics
            goal, goal_local = self._goal(
                goal_world, start_position, float(start_yaw)
            )
            diagnostics["goal_local_xyyaw"] = goal_local.tolist()
            current_state = self._current_state()

            with self._held_attachments(current_state, attached_meshes):
                plan_pose_started = self._clock()
                print(
                    "[RoboLab/Lift2Tools] Starting CuRobo BASE plan_pose...",
                    flush=True,
                )
                result = self.planner.plan_pose(
                    goal,
                    current_state,
                    max_attempts=CAPX_MAX_ATTEMPTS_PER_CALL,
                    success_ratio=1.0 / CAPX_BATCH_SIZE,
                    # Cap-X sets MotionGenPlanConfig(enable_graph=False).
                    enable_graph_attempt=CAPX_MAX_ATTEMPTS_PER_CALL + 1,
                    finetune_attempts=1,
                    finetune_dt_scale=1.05,
                    timeout_s=CAPX_TIMEOUT_S,
                )
                print(
                    "[RoboLab/Lift2Tools] CuRobo BASE plan_pose returned: "
                    f"duration_s={self._clock() - plan_pose_started:.3f}",
                    flush=True,
                )
            diagnostics["planning_duration_s"] = self._clock() - started
            trajectory = self._successful_trajectory(result)
            if trajectory is None:
                diagnostics["outcome"] = "planning_failed"
                diagnostics["planner_success"] = False
                return False

            dense_local = densify_joint_trajectory(
                trajectory, max_inter_distance=CAPX_MAX_INTER_DISTANCE
            )
            world_trajectory = self._local_trajectory_to_world(
                dense_local, start_position, float(start_yaw)
            )
            diagnostics.update(
                planner_success=True,
                raw_trajectory_local_xyyaw=trajectory.tolist(),
                interpolated_trajectory_local_xyyaw=dense_local.tolist(),
                planned_trajectory_world_xyyaw=world_trajectory.tolist(),
                raw_waypoint_count=int(len(trajectory)),
                interpolated_waypoint_count=int(len(world_trajectory)),
                outcome="executing",
            )
            executed = bool(
                self.runtime.execute_base_pose_trajectory(world_trajectory)
            )
            final_position, _, final_yaw = self.runtime.get_base_pose_world()
            final_position = np.asarray(final_position, dtype=np.float64).reshape(3)
            position_error = float(
                np.linalg.norm(final_position[:2] - goal_world[:2])
            )
            yaw_error = float(
                abs(
                    np.arctan2(
                        np.sin(goal_world[2] - final_yaw),
                        np.cos(goal_world[2] - final_yaw),
                    )
                )
            )
            position_error_linf = float(
                np.max(np.abs(final_position[:2] - goal_world[:2]))
            )
            reached = bool(
                executed
                and position_error_linf < CAPX_BASE_POSITION_TOLERANCE
                and yaw_error < CAPX_BASE_YAW_TOLERANCE
            )
            diagnostics.update(
                execution_success=executed,
                final_xyyaw=[
                    float(final_position[0]),
                    float(final_position[1]),
                    float(final_yaw),
                ],
                requested_goal_position_error_m=position_error,
                requested_goal_position_error_linf_m=position_error_linf,
                requested_goal_yaw_error_rad=yaw_error,
                requested_goal_position_tolerance_m=(
                    CAPX_BASE_POSITION_TOLERANCE
                ),
                requested_goal_yaw_tolerance_rad=CAPX_BASE_YAW_TOLERANCE,
                requested_goal_reached=reached,
                outcome="success" if reached else "execution_failed",
                total_duration_s=self._clock() - started,
            )
            return reached


__all__ = [
    "BASE_CSPACE_JOINT_NAMES",
    "CAPX_BASE_POSITION_TOLERANCE",
    "CAPX_BASE_YAW_TOLERANCE",
    "Lift2BaseMotionPlanner",
]
