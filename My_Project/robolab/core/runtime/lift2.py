"""Explicit project runtime facade over one Lift2 simulation backend."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any


class Lift2RuntimeFacade:
    """Expose only benchmark-owned runtime operations needed by tool code.

    The backend can be the Isaac runtime itself or a temporary family bridge;
    it is never handed to an agent tool or placed in generated-code globals.
    """

    def __init__(self, backend: Any) -> None:
        self.__backend = backend
        self.__navigation_planner = None

    @property
    def output_dir(self) -> Path:
        output_dir = Path(getattr(self.__backend, "output_dir", ".")).expanduser()
        # A standalone/debug backend may not receive LYT_OUTPUT_DIR and use
        # the project root as its implicit directory.  Keep all runtime-owned
        # artifacts below the canonical outputs tree in that case.
        project_root = Path(__file__).resolve().parents[3]
        if output_dir.resolve() == project_root.resolve() or str(output_dir) == ".":
            from robolab.constants import DEFAULT_OUTPUT_DIR
            return Path(DEFAULT_OUTPUT_DIR)
        return output_dir

    @property
    def debug_enabled(self) -> bool:
        """Whether tool-level visual debugging was explicitly requested."""

        evaluation_mode = getattr(self.__backend, "evaluation_mode", None)
        return bool(
            getattr(self.__backend, "viser_debug", False)
            or evaluation_mode in {"diagnostic", "full"}
        )

    @property
    def evaluation_mode(self) -> str | None:
        """Expose the artifact mode without exposing the simulation backend."""

        value = getattr(self.__backend, "evaluation_mode", None)
        return str(value) if value is not None else None

    def get_camera_observation(self, camera_name: str) -> dict[str, Any]:
        return self.__backend.get_camera_observation(camera_name)

    def capture_public_observation(
        self, camera_payloads: dict[str, str] | None = None
    ) -> dict[str, Any]:
        """Capture the requested synchronized public camera payloads."""

        return self.__backend.capture_public_observation(camera_payloads=camera_payloads)

    def get_public_observation_revision(self) -> int:
        """Return the physics-step revision used for evidence de-duplication."""

        method = getattr(self.__backend, "get_public_observation_revision", None)
        if method is not None:
            return int(method())
        return int(getattr(self.__backend, "_sim_step_count", -1))

    def get_joint_positions(self):
        return self.__backend.get_joint_positions()

    def get_joint4_position(self) -> float:
        return float(self.__backend.get_joint4_position())

    def get_lift_joint_limits(self) -> tuple[float, float]:
        lower, upper = self.__backend.get_lift_joint_limits()
        return float(lower), float(upper)

    def get_home_arm_joint_positions(self, arm: int):
        return self.__backend.get_home_arm_joint_positions(arm)

    def get_tcp_pose_world(self, arm: int):
        return self.__backend.get_tcp_pose_world(arm)

    def get_tcp_pose_base(self, arm: int):
        return self.__backend.get_tcp_pose_base(arm)

    def get_base_pose_world(self):
        return self.__backend.get_base_pose_world()

    def solve_lift2_ik_world(self, position, quaternion_wxyz, **kwargs):
        return self.__backend.solve_lift2_ik_world(
            position, quaternion_wxyz, **kwargs
        )

    def move_to_joint_positions(self, target, **kwargs) -> bool:
        return bool(self.__backend.move_to_joint_positions(target, **kwargs))

    def move_arm_to_joint_positions(self, arm: int, target, **kwargs) -> bool:
        return bool(
            self.__backend.move_arm_to_joint_positions(arm, target, **kwargs)
        )

    def execute_active_joint_trajectory(
        self,
        positions,
        joint_names,
        *,
        tolerance: float = 0.01,
        waypoint_hold_steps: int = 1,
        final_settle_steps: int = 10,
        max_execution_s: float = 40.0,
        max_waypoints: int = 24,
    ) -> bool:
        return bool(
            self.__backend.execute_active_joint_trajectory(
                positions,
                tuple(joint_names),
                tolerance=tolerance,
                waypoint_hold_steps=waypoint_hold_steps,
                final_settle_steps=final_settle_steps,
                max_execution_s=max_execution_s,
                max_waypoints=max_waypoints,
            )
        )

    def get_joint_control_snapshot(self):
        method = getattr(self.__backend, "get_joint_control_snapshot", None)
        return None if method is None else method()

    def get_last_arm_motion_diagnostics(self):
        method = getattr(self.__backend, "get_last_arm_motion_diagnostics", None)
        return None if method is None else method()

    def get_last_joint_motion_diagnostics(self):
        method = getattr(self.__backend, "get_last_joint_motion_diagnostics", None)
        return None if method is None else method()

    def get_last_motion_contact_diagnostics(self):
        method = getattr(
            self.__backend, "get_last_motion_contact_diagnostics", None
        )
        if method is None:
            return {"peak": None, "overload": None}
        return method()

    @property
    def last_active_joint_trajectory_diagnostics(self):
        return getattr(
            self.__backend, "last_active_joint_trajectory_diagnostics", None
        )

    @property
    def last_lift_diagnostics(self):
        return getattr(self.__backend, "last_lift_diagnostics", None)

    def command_gripper(self, arm: int, fraction: float, **kwargs) -> bool:
        return bool(self.__backend.command_gripper(arm, fraction, **kwargs))

    def check_object_in_hand(self, arm: int) -> bool:
        return bool(self.__backend.check_object_in_hand(arm))

    def establish_grasp_retention(self, arm: int, object_name: str):
        """Forward verified post-lift retention to the concrete runtime."""

        return self.__backend.establish_grasp_retention(arm, object_name)

    def prepare_grasp_retention(self, arm: int, object_name: str) -> None:
        self.__backend.prepare_grasp_retention(arm, object_name)

    def release_grasp_retention(self, arm: int) -> bool:
        """Release a retained payload; no silent backend fallback is allowed."""

        return bool(self.__backend.release_grasp_retention(arm))

    def get_gripper_diagnostic_snapshot(self, arm: int):
        method = getattr(self.__backend, "get_gripper_diagnostic_snapshot", None)
        return None if method is None else method(arm)

    def held_object(self, arm: int):
        if not self.check_object_in_hand(arm):
            return None
        state = getattr(self.__backend, "_object_in_hand", {})
        return state.get(arm)

    def get_held_object_geometry(self, arm: int):
        if not hasattr(self.__backend, "get_held_object_geometry"):
            return None
        return self.__backend.get_held_object_geometry(arm)

    def settle_robot(self, steps: int = 5) -> None:
        self.__backend._settle_robot(steps=steps)

    def move_lift(self, target_position: float, **kwargs) -> bool:
        return bool(self.__backend.move_lift(target_position, **kwargs))

    def navigation_pose_is_free(self, pose_xyyaw_world, **kwargs) -> bool:
        return bool(
            self.__backend.navigation_pose_is_free(pose_xyyaw_world, **kwargs)
        )

    def navigation_pose_is_reachable(self, pose_xyyaw_world, **kwargs) -> bool:
        return bool(
            self.__backend.navigation_pose_is_reachable(
                pose_xyyaw_world, **kwargs
            )
        )

    def get_room_context(self):
        return self.__backend.get_room_context()

    def get_room_navigation_route(self, destination: str):
        return self.__backend.get_room_navigation_route(destination)

    def navigate_to_pose(
        self,
        pose_xyyaw_world,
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
    ):
        """Plan and execute one agent-tool candidate with independent A*."""

        return self.__backend.navigate_to_pose(
            pose_xyyaw_world,
            candidate_index=candidate_index,
            requested_goal_pose=requested_goal_pose,
            candidate_waypoints=candidate_waypoints,
            footprint_joint_positions=footprint_joint_positions,
            debug_call_number=debug_call_number,
            debug_movement_number=debug_movement_number,
            final_xy_tolerance=final_xy_tolerance,
            final_yaw_tolerance=final_yaw_tolerance,
            footprint_scope=footprint_scope,
        )

    def save_navigation_call_overview(self, path, **kwargs):
        method = getattr(self.__backend, "save_navigation_call_overview", None)
        if method is None:
            return None
        return method(path, **kwargs)

    def set_navigation_planner(self, planner: Any) -> None:
        """Retain the task-scoped CuRobo BASE planner for non-A* callers."""

        self.__navigation_planner = planner

    def get_navigation_plan_diagnostics(self):
        diagnostics = getattr(self.__backend, "get_navigation_plan_diagnostics", None)
        if diagnostics is not None:
            return diagnostics()
        if self.__navigation_planner is None:
            return None
        return getattr(self.__navigation_planner, "last_plan_diagnostics", None)

    def execute_base_pose_trajectory(
        self,
        poses_xyyaw_world,
        *,
        rotation_angular_speed: float = 0.8,
        tracking_max_steps: int = 25,
        position_tolerance: float = 0.005,
        yaw_tolerance: float = 0.03,
    ) -> bool:
        return bool(self.__backend.execute_base_pose_trajectory(
            poses_xyyaw_world,
            rotation_angular_speed=rotation_angular_speed,
            tracking_max_steps=tracking_max_steps,
            position_tolerance=position_tolerance,
            yaw_tolerance=yaw_tolerance,
        ))

    def get_navigation_collision_meshes(self):
        return self.__backend.get_navigation_collision_meshes()

    def get_sim_step_dt(self) -> float:
        method = getattr(self.__backend, "get_sim_step_dt", None)
        return float(method()) if method is not None else 1.0 / 15.0

    def set_sam3_mask(self, image):
        return self.__backend.set_sam3_mask(image)

    def save_sam3_debug_images(self, rgb, overlay):
        return self.__backend.save_sam3_debug_images(rgb, overlay)

    def set_molmo_image(self, image):
        return self.__backend.set_molmo_image(image)

    def save_grasp_debug(self, *args, **kwargs):
        return self.__backend.save_grasp_debug(*args, **kwargs)

    def save_current_observation(self, name: str) -> None:
        self.__backend.save_current_observation(name)

    def get_video_frames(self, *, clear: bool = False):
        return self.__backend.get_video_frames_by_camera(clear=clear)

    def start_head_camera_video_capture(self) -> int:
        return int(self.__backend.start_head_camera_video_capture())

    def finish_head_camera_video_capture(self, token: int, output_path):
        return self.__backend.finish_head_camera_video_capture(token, output_path)

    def current_collision_state(self) -> dict[str, Any]:
        """Return planner-relevant state without exposing the backend object."""

        return {
            "joint_positions": self.get_joint_positions(),
            "base_pose_world": self.get_base_pose_world(),
            "held_objects": {arm: self.held_object(arm) for arm in (0, 1)},
        }
