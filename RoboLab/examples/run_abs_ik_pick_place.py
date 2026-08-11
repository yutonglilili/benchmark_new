"""Scripted absolute-IK pick-and-place for Droid and schema-driven full-scene robots."""

import argparse
import csv
import json
import math
import os
import re
import sys
import traceback
from dataclasses import replace
from pathlib import Path

import cv2  # Must import before isaaclab. Do not remove.
import torch
from isaaclab.app import AppLauncher
from tqdm import tqdm


# Controlled flange to grasp point in the flange frame.
DEFAULT_TCP_OFFSETS = {
    "droid": (0.0, 0.0, 0.18),
    "lift2": (0.145, 0.0, 0.0),
}
DEFAULT_NAV_APPROACH_SPEED = 0.5
DEFAULT_NAV_ANGULAR_SPEED = 3.0
DEFAULT_PNP_JOINT_SPEED = 3.0
DEFAULT_RETURN_HOME_JOINT_SPEED = 1.5

parser = argparse.ArgumentParser(description="Run scripted absolute-IK pick-place.")
parser.add_argument("--num_envs", type=int, default=1)
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task", nargs="+", default=None)
parser.add_argument("--task-file", nargs="+", default=None)
parser.add_argument("--tag", nargs="+", default=None)
parser.add_argument("--pick-object", default="banana")
parser.add_argument("--place-object", default="bowl")
parser.add_argument(
    "--arm", choices=("default", "left", "right"), default="default",
    help="Pick-place arm; default uses the robot profile default arm.",
)
parser.add_argument("--hold-steps", "--hold_steps", type=int, default=60)
parser.add_argument("--arrive-hold-steps", "--arrive_hold_steps", type=int, default=15)
parser.add_argument("--position-tolerance", "--position_tolerance", type=float, default=0.015)
parser.add_argument("--rotation-tolerance-deg", "--rotation_tolerance_deg", type=float, default=8.0)
parser.add_argument("--gripper-steps", "--gripper_steps", type=int, default=15)
parser.add_argument("--base-linear-speed", type=float, default=3.0, help="Default base translation speed in m/s.")
parser.add_argument(
    "--base-angular-speed",
    type=float,
    default=DEFAULT_NAV_ANGULAR_SPEED,
    help="Default base turn speed in rad/s.",
)
parser.add_argument(
    "--allow-success-termination",
    action="store_true",
    help="Let task success terminate the episode during the skill plan. By default success is evaluated after the plan.",
)
parser.add_argument(
    "--show-target-frames",
    action="store_true",
    help="Draw target TCP coordinate frames in the rendered scene for debugging.",
)
parser.add_argument(
    "--full-navigation-debug",
    action="store_true",
    help="Save full navigation maps, candidates, JSON results, and traces instead of only path images.",
)
parser.add_argument(
    "--video-mode", "--video_mode", choices=("all", "viewport", "sensor", "none"), default="all"
)
parser.add_argument("--add-background", action="store_true")
parser.add_argument("--force-light", action="store_true")
parser.add_argument("--output-folder-name", default=None)
parser.add_argument(
    "--tcp-offset", "--tcp2frankeef-translation", dest="tcp_offset",
    type=float, nargs=3, default=None, metavar=("X", "Y", "Z"),
    help="Flange-to-TCP translation in the flange frame; default is robot-specific.",
)

args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
args_cli.enable_cameras = True
args_cli.save_videos = args_cli.video_mode != "none"
app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import isaaclab.utils.math as math_utils  # noqa: E402
import robolab.constants  # noqa: E402
from robolab.constants import PACKAGE_DIR, get_timestamp, set_output_dir  # noqa: E402
from robolab.core.environments.factory import get_envs  # noqa: E402
from robolab.core.environments.runtime import create_env, end_episode  # noqa: E402
from robolab.core.navigation.controller import (  # noqa: E402
    WaypointFollowerConfig,
    WaypointFollowerState,
    compute_waypoint_command,
)
from robolab.core.navigation.docking import (  # noqa: E402
    DockingConfig,
    DockingTarget,
    find_docking_pose,
    render_docking_debug,
    target_from_object_records,
    target_from_xy,
    write_docking_result,
)
from robolab.core.navigation.map_builder import save_records  # noqa: E402
from robolab.core.navigation.occupancy_grid import OccupancyGrid  # noqa: E402
from robolab.core.navigation.planner import (  # noqa: E402
    PathPlanningConfig,
    line_is_free,
    plan_grid_path,
    render_path_debug,
    write_path_result,
)
from robolab.core.navigation.runtime_map import (  # noqa: E402
    build_runtime_navigation_map,
    record_to_json,
    runtime_config_from_step,
    target_record_from_runtime_records,
)
from robolab.core.observations.observation_utils import unpack_image_obs, unpack_viewport_cams  # noqa: E402
from robolab.core.skills.frames import (  # noqa: E402
    pose_from_position_quaternion,
    pose_to_position_quaternion,
    transform_local_pose,
)
from robolab.core.skills.waypoints import expand_waypoint_phases, load_waypoint_skill  # noqa: E402
from robolab.core.task.skills import move_arm_to, navigate_to_pose, resolve_pnp_offsets  # noqa: E402
from robolab.core.utils.video_utils import VideoWriter  # noqa: E402
from robolab.core.utils.vis_utils import visualize_axes  # noqa: E402
from robolab.registrations.droid.auto_env_registrations_abs_ik import auto_register_droid_abs_ik_envs  # noqa: E402
from robolab.registrations.example.full_scene_auto_env_registration import auto_register_full_scene_envs  # noqa: E402
from robolab.robots.action_schema import RobotActionSchema  # noqa: E402
from robolab.robots.droid import DROID_ABSIK_SCHEMA  # noqa: E402

robolab.constants.VERBOSE = False
robolab.constants.RECORD_IMAGE_DATA = False


def _schema_from_env(env, env_cfg) -> RobotActionSchema:
    schema = getattr(env_cfg, "robot_action_schema", None)
    if schema is None and {"arm_action", "finger_joint"}.issubset(env.action_manager.active_terms):
        schema = DROID_ABSIK_SCHEMA
    if schema is None:
        raise ValueError(
            "No robot_action_schema found and no known fallback matches. "
            f"Active terms: {env.action_manager.active_terms}"
        )
    if schema.mode != "absolute_ik":
        raise ValueError(f"Expected absolute_ik schema, got {schema.mode!r}.")
    return schema


def _select_arm(schema, selector):
    arm = schema.default_arm if selector == "default" else selector
    if arm not in schema.arms:
        raise ValueError(f"Robot '{schema.robot_name}' has no arm '{arm}'; available: {schema.arms}")
    return arm


def _action_term_slices(action_manager):
    slices = {}
    start = 0
    for name in action_manager.active_terms:
        dim = int(action_manager.get_term(name).action_dim)
        slices[name] = slice(start, start + dim)
        start += dim
    if start != action_manager.total_action_dim:
        raise RuntimeError(f"Action dimensions total {start}, expected {action_manager.total_action_dim}.")
    return slices


def _require_term(term_slices, name, expected_dim):
    if name not in term_slices:
        raise KeyError(f"Missing action term '{name}'; active: {tuple(term_slices)}")
    term_slice = term_slices[name]
    actual_dim = term_slice.stop - term_slice.start
    if actual_dim != expected_dim:
        raise ValueError(f"Action term '{name}' must be {expected_dim}D, got {actual_dim}D.")
    return term_slice


class RobotStateCsvLogger:
    def __init__(self, env, schema, output_dir, instruction_name):
        self._env = env
        self._robot = env.scene["robot"]
        self._handles = []
        self._writers = []
        self._step = 0
        self.paths = []
        self._pose_groups = self._resolve_pose_groups(schema)
        self._joint_groups = self._resolve_joint_groups(schema)
        header = [
            "step",
            "time_s",
            "phase",
            *[name for name, _ in self._pose_groups],
            *[name for name, _ in self._joint_groups],
        ]
        for env_id in range(env.num_envs):
            suffix = f"_env{env_id}" if env.num_envs > 1 else ""
            path = os.path.join(
                output_dir, f"{instruction_name}{suffix}_robot_states.csv"
            )
            handle = open(path, "w", newline="", buffering=1)
            writer = csv.writer(handle)
            writer.writerow(header)
            self._handles.append(handle)
            self._writers.append(writer)
            self.paths.append(path)

    def _resolve_joint_groups(self, schema):
        name_to_index = {
            name: index for index, name in enumerate(self._robot.data.joint_names)
        }
        groups = []
        missing = []
        for group_name, joint_names in schema.joint_state_groups:
            joint_ids = []
            for joint_name in joint_names:
                if joint_name not in name_to_index:
                    missing.append(joint_name)
                else:
                    joint_ids.append(name_to_index[joint_name])
            groups.append((group_name, joint_ids))
        if missing:
            raise ValueError(
                f"Robot state logger could not find joints on "
                f"'{schema.robot_name}': {missing}"
            )
        return groups

    def _resolve_pose_groups(self, schema):
        groups = []
        body_names = list(self._robot.data.body_names)
        for group_name, source_type, body_name in schema.pose_state_groups:
            if source_type == "root":
                groups.append((group_name, None))
                continue
            if source_type != "body":
                raise ValueError(f"Unsupported pose source '{source_type}'.")
            body_index = (
                body_names.index(body_name)
                if body_name in body_names
                else next(
                    (
                        index
                        for index, candidate in enumerate(body_names)
                        if body_name in candidate
                    ),
                    None,
                )
            )
            if body_index is None:
                raise ValueError(
                    f"Robot state logger could not find body '{body_name}' "
                    f"on '{schema.robot_name}'."
                )
            groups.append((group_name, body_index))
        return groups

    @staticmethod
    def _format(values):
        return "(" + ", ".join(f"{float(value):.4f}" for value in values.tolist()) + ")"

    def _pose_values(self, env_id, body_index):
        if body_index is None:
            position = (
                self._robot.data.root_pos_w[env_id]
                - self._env.scene.env_origins[env_id]
            )
            quaternion = self._robot.data.root_quat_w[env_id]
        else:
            position = (
                self._robot.data.body_pos_w[env_id, body_index]
                - self._env.scene.env_origins[env_id]
            )
            quaternion = self._robot.data.body_quat_w[env_id, body_index]
        rpy = torch.stack(
            math_utils.euler_xyz_from_quat(quaternion.unsqueeze(0)), dim=-1
        )[0]
        return torch.cat((position, rpy)).detach().cpu()

    def write(self, phase):
        joint_position = self._robot.data.joint_pos.detach().cpu()
        step_dt = getattr(self._env, "step_dt", None)
        if step_dt is None:
            step_dt = self._env.cfg.decimation * self._env.cfg.sim.dt
        for env_id, writer in enumerate(self._writers):
            poses = [
                self._format(self._pose_values(env_id, body_index))
                for _, body_index in self._pose_groups
            ]
            joints = [
                self._format(joint_position[env_id, joint_ids])
                for _, joint_ids in self._joint_groups
            ]
            writer.writerow(
                [
                    self._step,
                    f"{self._step * float(step_dt):.3f}",
                    phase,
                    *poses,
                    *joints,
                ]
            )
        self._step += 1

    def close(self):
        for handle in self._handles:
            handle.close()


def _write_robot_state(env, phase):
    logger = getattr(env, "_robolab_robot_state_logger", None)
    if logger is not None:
        logger.write(phase)


def _make_hold_action(env, schema, term_slices):
    action = torch.zeros(env.num_envs, env.action_manager.total_action_dim, device=env.device)
    robot = env.scene["robot"]
    for name in env.action_manager.active_terms:
        term = env.action_manager.get_term(name)
        if term.__class__.__name__ == "JointPositionAction":
            joint_ids = getattr(term, "_joint_ids", None)
            term_slice = term_slices[name]
            if joint_ids is not None and term_slice.stop - term_slice.start == len(joint_ids):
                action[:, term_slice] = robot.data.joint_pos[:, joint_ids]
    for arm in schema.arms:
        name = schema.arm_term(arm)
        term_slice = _require_term(term_slices, name, 7)
        pos_b, quat_b = env.action_manager.get_term(name)._compute_frame_pose()
        action[:, term_slice] = torch.cat((pos_b, quat_b), dim=-1)
    return action


def _controlled_pose_w(robot, arm_term):
    pos_b, quat_b = arm_term._compute_frame_pose()
    return math_utils.combine_frame_transforms(
        robot.data.root_pos_w[:, :3], robot.data.root_quat_w, pos_b, quat_b
    )


def _world_pose_to_root(robot, pos_w, quat_w):
    return math_utils.subtract_frame_transforms(
        robot.data.root_pos_w[:, :3], robot.data.root_quat_w, pos_w, quat_w
    )


def _tcp_to_control(tcp_pos_w, tcp_quat_w, tcp_offset):
    return tcp_pos_w - math_utils.quat_apply(tcp_quat_w, tcp_offset), tcp_quat_w


def _control_to_tcp(control_pos_w, control_quat_w, tcp_offset):
    return control_pos_w + math_utils.quat_apply(control_quat_w, tcp_offset), control_quat_w


def _pose_str(label, pos, quat):
    rpy = torch.stack(math_utils.euler_xyz_from_quat(quat), dim=-1)[0] * (180.0 / torch.pi)
    return (
        f"{label}=xyz({pos[0, 0]:.3f},{pos[0, 1]:.3f},{pos[0, 2]:.3f}) "
        f"rpy({rpy[0]:+.1f},{rpy[1]:+.1f},{rpy[2]:+.1f})"
    )


FOLLOW_VIEWPORT_CAMERA_OFFSETS = {
    "over_shoulder_left_camera": {
        "pos": (-1.0, 1.0, 1.4),
        "rot": (-0.4298415398789776, -0.2690999535584375, 0.45733926228740435, 0.7305219125801284),
    },
    "egocentric_mirrored_camera": {
        "pos": (1.4, 0.0, 1.9),
        "rot": (0.6943480198872284, 0.1337192105820445, 0.1337192105820445, 0.6943480198872284),
    },
}


def _log_start(kind, label, detail=""):
    suffix = f" | {detail}" if detail else ""
    print(f"\n=== START {kind}: {label}{suffix} ===")


def _log_done(kind, label, ok, detail=""):
    status = "SKIP" if ok is None else ("OK" if ok else "FAIL")
    suffix = f" | {detail}" if detail else ""
    print(f"=== {status} {kind}: {label}{suffix} ===")


def _update_follow_viewport_cameras(env):
    sensors = getattr(env.scene, "sensors", {})
    if not sensors:
        return
    robot = env.scene["robot"]
    env_ids = torch.arange(env.num_envs, dtype=torch.long, device=env.device)
    for camera_name, offset in FOLLOW_VIEWPORT_CAMERA_OFFSETS.items():
        camera = sensors.get(camera_name) if hasattr(sensors, "get") else None
        if camera is None or not hasattr(camera, "set_world_poses"):
            continue
        pos_b = torch.tensor(offset["pos"], dtype=torch.float32, device=env.device).repeat(env.num_envs, 1)
        quat_b = torch.tensor(offset["rot"], dtype=torch.float32, device=env.device).repeat(env.num_envs, 1)
        pos_w = robot.data.root_pos_w[:, :3] + math_utils.quat_apply(robot.data.root_quat_w, pos_b)
        quat_w = math_utils.quat_mul(robot.data.root_quat_w, quat_b)
        camera.set_world_poses(positions=pos_w, orientations=quat_w, env_ids=env_ids, convention="opengl")


def _step_env(env, action):
    _update_follow_viewport_cameras(env)
    return env.step(action)


def _make_video_writers(env, env_cfg, instruction, save_videos, video_mode):
    stem = re.sub(r"[^\w\s]", "", instruction).replace(" ", "_")
    fps = 1 / (env_cfg.sim.render_interval * env_cfg.sim.dt) if env_cfg is not None else 15
    save_sensor = save_videos and video_mode in ("all", "sensor")
    save_viewport = save_videos and video_mode in ("all", "viewport")
    sensor_writers, viewport_writers = [], []
    for env_id in range(env.num_envs):
        suffix = f"_env{env_id}" if env.num_envs > 1 else ""
        if save_sensor:
            sensor_writers.append(VideoWriter(os.path.join(robolab.constants.get_output_dir(), f"{stem}{suffix}.mp4"), fps))
        if save_viewport:
            viewport_writers.append(
                VideoWriter(os.path.join(robolab.constants.get_output_dir(), f"{stem}{suffix}_viewport.mp4"), fps)
            )
    return sensor_writers, viewport_writers, save_sensor, save_viewport


def _write_video_frames(obs, video_ctx, num_envs):
    sensor_writers, viewport_writers, save_sensor, save_viewport = video_ctx
    for env_id in range(num_envs):
        if save_sensor:
            frame = unpack_image_obs(obs, scale=0.5, env_id=env_id).get("combined_image")
            if frame is not None:
                sensor_writers[env_id].write(frame)
        if save_viewport:
            frame = unpack_viewport_cams(obs, env_id=env_id).get("combined_image")
            if frame is not None:
                viewport_writers[env_id].write(frame)


def _show_camera(obs, headless):
    if not headless:
        image = unpack_image_obs(obs).get("combined_image")
        if image is not None:
            cv2.imshow("camera", cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
            cv2.waitKey(1)


def _scene_entity_names(env):
    names = set()
    for attr in ("rigid_objects", "articulations", "sensors", "extras"):
        group = getattr(env.scene, attr, None)
        if hasattr(group, "keys"):
            names.update(group.keys())
    return sorted(names)


def _read_object_pos_w(env, name):
    try:
        obj = env.scene[name]
    except KeyError as error:
        prim_path = _object_prim_path(env, name)
        if prim_path is None:
            raise KeyError(
                f"Object '{name}' not in env.scene and no object_prim_paths entry was provided; "
                f"available scene entities: {_scene_entity_names(env)}"
            ) from error
        return _read_live_prim_centroid_w(env, name, prim_path)
    if not hasattr(obj, "data") or not hasattr(obj.data, "root_pos_w"):
        prim_path = _object_prim_path(env, name)
        if prim_path is None:
            raise TypeError(
                f"Scene entity '{name}' does not expose data.root_pos_w and no object_prim_paths entry was provided"
            )
        return _read_live_prim_centroid_w(env, name, prim_path)
    return obj.data.root_pos_w[:, :3].detach().clone()


def _object_prim_path(env, name):
    mapping = getattr(getattr(env, "cfg", None), "object_prim_paths", {}) or {}
    return mapping.get(name)


def _read_live_prim_centroid_w(env, object_name, prim_path):
    ranges = _read_live_prim_aligned_ranges_w(env, object_name, prim_path)
    positions = []
    for range3d in ranges:
        if range3d.IsEmpty():
            raise KeyError(f"Live USD prim for {object_name!r} has an empty bound: {prim_path}")
        lower = range3d.GetMin()
        upper = range3d.GetMax()
        positions.append(
            (
                (float(lower[0]) + float(upper[0])) * 0.5,
                (float(lower[1]) + float(upper[1])) * 0.5,
                (float(lower[2]) + float(upper[2])) * 0.5,
            )
        )
    return torch.tensor(positions, dtype=torch.float32, device=env.device)


def _read_live_prim_aligned_ranges_w(env, object_name, prim_path):
    try:
        import omni.usd
        from pxr import Usd, UsdGeom
    except ModuleNotFoundError as error:
        raise KeyError(f"pxr/omni unavailable while resolving live USD prim for {object_name!r}") from error

    stage = omni.usd.get_context().get_stage()
    if stage is None:
        raise KeyError("No live USD stage.")
    cache = UsdGeom.BBoxCache(
        Usd.TimeCode.Default(),
        includedPurposes=[UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
    )
    ranges = []
    for env_id in range(env.num_envs):
        prim = _find_live_prim_by_path(stage, prim_path, env_id)
        if prim is None:
            raise KeyError(f"No live USD prim for {object_name!r} at {prim_path!r} for env_id={env_id}")
        bound = cache.ComputeWorldBound(prim)
        ranges.append(bound.ComputeAlignedRange())
    return ranges


def _find_live_prim_by_path(stage, prim_path, env_id):
    for candidate in _live_prim_path_candidates(stage, prim_path, env_id):
        prim = stage.GetPrimAtPath(candidate)
        if prim.IsValid() and prim.IsActive():
            return prim
    return None


def _live_prim_path_candidates(stage, prim_path, env_id):
    raw = str(prim_path)
    yield raw
    env_prefix = _find_live_env_prefix(stage, env_id)
    if env_prefix is None:
        return
    suffix = raw
    if suffix.startswith("{ENV_REGEX_NS}"):
        suffix = suffix[len("{ENV_REGEX_NS}"):]
    if suffix.startswith("/World/envs/env_"):
        parts = suffix.split("/scene", 1)
        if len(parts) == 2:
            suffix = "/scene" + parts[1]
    if suffix.startswith("/root/") or suffix == "/root":
        yield env_prefix + "/scene" + suffix
    if suffix.startswith("/root/"):
        suffix = suffix[len("/root"):]
    if suffix == "/root":
        suffix = ""
    if suffix.startswith("/scene/") or suffix == "/scene":
        yield env_prefix + suffix
    else:
        yield env_prefix + "/scene" + suffix
        yield env_prefix + suffix


def _find_live_env_prefix(stage, env_id):
    expected = f"/World/envs/env_{int(env_id)}"
    if stage.GetPrimAtPath(expected).IsValid():
        return expected
    token = f"/env_{int(env_id)}"
    for prim in stage.Traverse():
        path = str(prim.GetPath())
        if token in path:
            return path[: path.index(token) + len(token)]
    return None


def _set_target(action, robot, arm_slice, gripper_slice, pos_w, quat_w, gripper_cmd):
    pos_b, quat_b = _world_pose_to_root(robot, pos_w, quat_w)
    action[:, arm_slice] = torch.cat((pos_b, quat_b), dim=-1)
    action[:, gripper_slice] = gripper_cmd


def _run_waypoint(
    env, robot, arm_term, arm_slice, gripper_slice, action, obs, name,
    target_tcp_pos_w, target_tcp_quat_w, gripper_cmd, max_steps,
    video_ctx, headless, tcp_offset, arrive_hold_steps=10,
    position_tolerance=0.015, rotation_tolerance_deg=8.0, adaptive=True,
    show_target_frames=False,
):
    target_pos_w, target_quat_w = _tcp_to_control(target_tcp_pos_w, target_tcp_quat_w, tcp_offset)
    _set_target(action, robot, arm_slice, gripper_slice, target_pos_w, target_quat_w, gripper_cmd)
    if show_target_frames:
        visualize_axes(
            target_tcp_pos_w[0].detach().cpu(), target_tcp_quat_w[0].detach().cpu(),
            f"abs_ik_pick_place_{name}_tcp", axis_length=0.12,
        )
    rot_tolerance = torch.deg2rad(torch.tensor(rotation_tolerance_deg, device=env.device)).item()
    print(
        f"Waypoint {name}: {_pose_str('tcp', target_tcp_pos_w, target_tcp_quat_w)} "
        f"{_pose_str('control', target_pos_w, target_quat_w)} "
        f"gripper={'close' if gripper_cmd > 0.5 else 'open'} max_steps={max_steps}"
    )

    reached_once, hold_count, executed_steps = False, 0, 0
    for step in tqdm(range(max_steps), desc=name):
        obs, _, terminated, truncated, _ = _step_env(env, action)
        _write_robot_state(env, locals().get("label", locals().get("name", "step")))
        executed_steps = step + 1
        _write_video_frames(obs, video_ctx, env.num_envs)
        _show_camera(obs, headless)
        if torch.as_tensor(terminated).any() or torch.as_tensor(truncated).any():
            print(f"  WARNING {name}: environment ended at step {executed_steps}.")
            break
        if not adaptive:
            continue
        actual_pos_w, actual_quat_w = _controlled_pose_w(robot, arm_term)
        actual_tcp_pos_w, actual_tcp_quat_w = _control_to_tcp(actual_pos_w, actual_quat_w, tcp_offset)
        pos_error = torch.linalg.vector_norm(actual_tcp_pos_w - target_tcp_pos_w, dim=-1)
        rot_error = math_utils.quat_error_magnitude(actual_tcp_quat_w, target_tcp_quat_w)
        arrived = (pos_error <= position_tolerance) & (rot_error <= rot_tolerance)
        if bool(arrived.all()):
            if not reached_once:
                print(
                    f"  {name}: reached at step {executed_steps}, "
                    f"pos={pos_error.max().item() * 1000:.1f}mm "
                    f"rot={torch.rad2deg(rot_error).max().item():.2f}deg"
                )
            reached_once = True
            hold_count += 1
            if hold_count >= arrive_hold_steps:
                break
        else:
            hold_count = 0

    actual_pos_w, actual_quat_w = _controlled_pose_w(robot, arm_term)
    actual_tcp_pos_w, actual_tcp_quat_w = _control_to_tcp(actual_pos_w, actual_quat_w, tcp_offset)
    error = actual_tcp_pos_w - target_tcp_pos_w
    pos_error = torch.linalg.vector_norm(error, dim=-1)
    rot_error = math_utils.quat_error_magnitude(actual_tcp_quat_w, target_tcp_quat_w)
    if adaptive and not reached_once:
        print(
            f"  WARNING {name}: tolerance not reached in {executed_steps} steps, "
            f"pos={pos_error.max().item() * 1000:.1f}mm "
            f"rot={torch.rad2deg(rot_error).max().item():.2f}deg"
        )
    print(
        f"Reached {name}: {_pose_str('actual_tcp', actual_tcp_pos_w, actual_tcp_quat_w)} "
        f"tcp_err=({error[0, 0]:+.3f},{error[0, 1]:+.3f},{error[0, 2]:+.3f})"
    )
    return obs


def _gripper_command(value, current):
    if value is None:
        return current
    if isinstance(value, str):
        normalized = value.lower()
        if normalized == "open":
            return 0.0
        if normalized == "close":
            return 1.0
        raise ValueError(f"Unknown gripper command {value!r}; expected 'open' or 'close'.")
    return float(value)


def _arm_contexts(env, schema, term_slices, tcp_offset):
    robot = env.scene["robot"]
    contexts = {}
    for arm in schema.arms:
        arm_name = schema.arm_term(arm)
        gripper_name = schema.gripper_term(arm)
        arm_term = env.action_manager.get_term(arm_name)
        home_pos_b, home_quat_b = arm_term._compute_frame_pose()
        control_pos_w, control_quat_w = math_utils.combine_frame_transforms(
            robot.data.root_pos_w[:, :3], robot.data.root_quat_w, home_pos_b, home_quat_b
        )
        tcp_pos_w, tcp_quat_w = _control_to_tcp(control_pos_w, control_quat_w, tcp_offset)
        contexts[arm] = {
            "term": arm_term,
            "home_pos_b": home_pos_b.detach().clone(),
            "home_quat_b": home_quat_b.detach().clone(),
            "home_joint_pos": robot.data.joint_pos[:, arm_term._joint_ids].detach().clone(),
            "arm_slice": _require_term(term_slices, arm_name, 7),
            "gripper_slice": _require_term(term_slices, gripper_name, 1),
            "tcp_pos_w": tcp_pos_w.detach().clone(),
            "tcp_quat_w": tcp_quat_w.detach().clone(),
            "gripper": 0.0,
        }
    return contexts


def _home_tcp_pose_w(env, context, tcp_offset):
    robot = env.scene["robot"]
    control_pos_w, control_quat_w = math_utils.combine_frame_transforms(
        robot.data.root_pos_w[:, :3],
        robot.data.root_quat_w,
        context["home_pos_b"],
        context["home_quat_b"],
    )
    return _control_to_tcp(control_pos_w, control_quat_w, tcp_offset)


def _target_position(env, params, default_offset=(0.0, 0.0, 0.0)):
    position = params.get("position")
    if position is not None:
        base = torch.tensor(position, dtype=torch.float32, device=env.device).repeat(env.num_envs, 1)
    else:
        target = params.get("target")
        if not target:
            raise ValueError("Arm movement requires target=... or position=(x, y, z).")
        base = _read_object_pos_w(env, target)
    offset = params.get("offset", default_offset)
    return base + torch.tensor(offset, dtype=torch.float32, device=env.device).repeat(env.num_envs, 1)


def _pnp_tcp_quat_w(env, schema, params, context):
    quaternion_w = params.get("quaternion")
    if quaternion_w is not None:
        return torch.tensor(
            quaternion_w, dtype=torch.float32, device=env.device
        ).repeat(env.num_envs, 1)

    rpy_b_deg = params.get("tcp_rpy_b_deg", schema.pnp_tcp_rpy_b_deg)
    if rpy_b_deg is None:
        return context["tcp_quat_w"]
    if len(rpy_b_deg) != 3:
        raise ValueError("tcp_rpy_b_deg must contain (roll, pitch, yaw).")
    rpy_b = torch.deg2rad(
        torch.tensor(rpy_b_deg, dtype=torch.float32, device=env.device)
    ).repeat(env.num_envs, 1)
    quat_b = math_utils.quat_from_euler_xyz(
        rpy_b[:, 0], rpy_b[:, 1], rpy_b[:, 2]
    )
    return math_utils.quat_mul(env.scene["robot"].data.root_quat_w, quat_b)

def _arm_skill_phases(env, schema, step, arm, context, hold_steps, gripper_steps, tcp_offset):
    params = step.params
    quat = context["tcp_quat_w"]
    pnp_offsets = None
    if step.name in ("grasp", "place"):
        pnp_offsets = resolve_pnp_offsets(step)
        quat = _pnp_tcp_quat_w(env, schema, params, context)
    grip = context["gripper"]

    if step.name == "grasp":
        object_name = params.get("object")
        if not object_name:
            raise ValueError("grasp requires object=...")
        object_pos = _read_object_pos_w(env, object_name)

        def at(offset):
            return object_pos + torch.tensor(offset, dtype=torch.float32, device=env.device).repeat(env.num_envs, 1)
        home_pos, home_quat = _home_tcp_pose_w(env, context, tcp_offset)

        return [
            ("pre_grasp", at(pnp_offsets.pre_grasp), quat, 0.0, hold_steps, True),
            ("open_gripper", at(pnp_offsets.pre_grasp), quat, 0.0, gripper_steps, False),
            ("grasp", at(pnp_offsets.grasp), quat, 0.0, hold_steps, True),
            ("close_gripper", at(pnp_offsets.grasp), quat, 1.0, gripper_steps, False),
            ("post_grasp", at(pnp_offsets.post_grasp), quat, 1.0, hold_steps, True),
            ("return_home", home_pos, home_quat, 1.0, hold_steps, True),
        ]

    if step.name == "place":
        target = params.get("target")
        if not target:
            raise ValueError("place requires target=...")
        target_pos = _read_object_pos_w(env, target)

        def at(offset):
            return target_pos + torch.tensor(offset, dtype=torch.float32, device=env.device).repeat(env.num_envs, 1)
        home_pos, home_quat = _home_tcp_pose_w(env, context, tcp_offset)

        return [
            ("pre_place", at(pnp_offsets.pre_place), quat, grip, hold_steps, True),
            ("place", at(pnp_offsets.place), quat, grip, hold_steps, True),
            ("open_release", at(pnp_offsets.place), quat, 0.0, gripper_steps, False),
            ("post_place", at(pnp_offsets.post_place), quat, 0.0, hold_steps, True),
            ("return_home", home_pos, home_quat, 0.0, hold_steps, True),
        ]

    if step.name == "move_arm_to":
        target_pos = _target_position(env, params)
        target_quat = params.get("quaternion")
        if target_quat is None:
            target_quat = quat
        else:
            target_quat = torch.tensor(
                target_quat, dtype=torch.float32, device=env.device
            ).repeat(env.num_envs, 1)
        target_grip = _gripper_command(params.get("gripper"), grip)
        return [
            (
                "move_arm_to",
                target_pos,
                target_quat,
                target_grip,
                int(params.get("steps", hold_steps)),
                bool(params.get("adaptive", True)),
            )
        ]

    if step.name in ("open_gripper", "close_gripper"):
        target_grip = 0.0 if step.name == "open_gripper" else 1.0
        return [
            (
                step.name,
                context["tcp_pos_w"],
                quat,
                target_grip,
                int(params.get("steps", gripper_steps)),
                False,
            )
        ]

    if step.name == "waypoint_skill":
        if env.num_envs != 1:
            raise ValueError("Fixed-scene waypoint skills currently require --num_envs 1.")
        template = load_waypoint_skill(params["skill_file"])
        if not template.waypoints:
            raise ValueError(f"Waypoint skill {template.skill_id!r} contains no waypoints.")
        if template.arm != arm:
            raise ValueError(
                f"Waypoint skill {template.skill_id!r} was captured for arm={template.arm!r}, "
                f"but task selected arm={arm!r}."
            )
        captured_tcp_offset = torch.tensor(
            template.tcp_offset,
            dtype=tcp_offset.dtype,
            device=tcp_offset.device,
        )
        if not torch.allclose(tcp_offset[0], captured_tcp_offset, atol=1.0e-6, rtol=0.0):
            raise ValueError(
                f"Waypoint skill {template.skill_id!r} used tcp_offset={template.tcp_offset}, "
                f"but runtime uses {tuple(float(value) for value in tcp_offset[0].tolist())}."
            )

        phases = []
        for phase in expand_waypoint_phases(
            template,
            initial_gripper_closed=grip > 0.5,
            gripper_steps=gripper_steps,
        ):
            waypoint = phase.waypoint
            position = torch.tensor(
                waypoint.tcp_world.position,
                dtype=torch.float32,
                device=env.device,
            ).repeat(env.num_envs, 1)
            quaternion = torch.tensor(
                waypoint.tcp_world.quaternion_wxyz,
                dtype=torch.float32,
                device=env.device,
            ).repeat(env.num_envs, 1)
            phases.append(
                (
                    phase.name,
                    position,
                    quaternion,
                    1.0 if phase.gripper_closed else 0.0,
                    phase.max_steps,
                    phase.adaptive,
                )
            )
        return phases

    raise ValueError(
        f"Unsupported arm skill {step.name!r}. Supported: grasp, place, "
        "move_arm_to, open_gripper, close_gripper, waypoint_skill."
    )


def _waypoint_reference_pose_w(env, template):
    """Resolve the current world pose of a waypoint reference object."""
    reference_name = template.reference_name
    for collection_name in ("rigid_objects", "articulations", "extras"):
        collection = getattr(env.scene, collection_name, {})
        if reference_name not in collection:
            continue
        entity = collection[reference_name]
        data = getattr(entity, "data", None)
        if data is not None and hasattr(data, "root_pos_w"):
            return data.root_pos_w[:, :3].detach().clone(), data.root_quat_w.detach().clone()
        positions, quaternions = entity.get_world_poses()
        return (
            torch.as_tensor(positions[: env.num_envs], dtype=torch.float32, device=env.device),
            torch.as_tensor(quaternions[: env.num_envs], dtype=torch.float32, device=env.device),
        )

    if not template.reference_prim_path:
        raise KeyError(
            f"Waypoint reference {reference_name!r} is not a scene entity and has no reference_prim_path."
        )
    import omni.usd
    from pxr import Usd, UsdGeom

    stage = omni.usd.get_context().get_stage()
    if stage is None:
        raise KeyError("No live USD stage while resolving waypoint reference pose.")
    positions = []
    quaternions = []
    for env_id in range(env.num_envs):
        prim = _find_live_prim_by_path(stage, template.reference_prim_path, env_id)
        if prim is None:
            raise KeyError(
                f"Waypoint reference prim {template.reference_prim_path!r} does not exist "
                f"on the live stage for env_id={env_id}."
            )
        matrix = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
        translation = matrix.ExtractTranslation()
        quaternion = matrix.ExtractRotationQuat()
        imaginary = quaternion.GetImaginary()
        positions.append([float(translation[0]), float(translation[1]), float(translation[2])])
        quaternions.append(
            [float(quaternion.GetReal()), float(imaginary[0]), float(imaginary[1]), float(imaginary[2])]
        )
    return (
        torch.tensor(positions, dtype=torch.float32, device=env.device),
        torch.tensor(quaternions, dtype=torch.float32, device=env.device),
    )


def _execute_waypoint_navigation(
    env, env_cfg, schema, term_slices, action, obs, step, template, video_ctx, headless,
    linear_speed, angular_speed, label, full_navigation_debug,
):
    """Navigate to the captured base pose expressed in the current reference frame."""
    if env.num_envs != 1:
        raise ValueError("Waypoint skill navigation currently requires --num_envs 1.")
    if not template.waypoints:
        raise ValueError(f"Waypoint skill {template.skill_id!r} contains no waypoints.")
    waypoint = template.waypoints[0]
    base_pos_local, base_yaw = _waypoint_base_target_local(env, template, waypoint)

    navigation_params = {
        key: value
        for key, value in step.params.items()
        if key not in {"skill_file", "navigate"}
    }
    navigation_params.setdefault("label", f"{label}:captured_base")
    navigation_params.setdefault("approach_distance", 0.0)
    navigation_params.setdefault("final_xy_tolerance", 0.005)
    navigation_params.setdefault("final_yaw_tolerance_deg", 1.0)
    navigation_step = navigate_to_pose(
        (
            float(base_pos_local[0, 0].item()),
            float(base_pos_local[0, 1].item()),
            float(base_yaw[0].item()),
        ),
        **navigation_params,
    )
    print(
        f"[WaypointSkill] Navigating to captured base pose: "
        f"xy=({base_pos_local[0, 0].item():.3f}, {base_pos_local[0, 1].item():.3f}), "
        f"yaw={base_yaw[0].item():.3f}"
    )
    return _execute_navigation_skill(
        env, env_cfg, schema, term_slices, action, obs, navigation_step, video_ctx, headless,
        linear_speed, angular_speed, label + ":navigate", full_navigation_debug,
    )


def _waypoint_base_target_local(env, template, waypoint):
    """Resolve one captured base pose into the current environment frame."""
    reference_pos_w, reference_quat_w = _waypoint_reference_pose_w(env, template)
    base_reference_pos = torch.tensor(
        waypoint.base_reference.position, dtype=torch.float32, device=env.device
    ).repeat(env.num_envs, 1)
    base_reference_quat = torch.tensor(
        waypoint.base_reference.quaternion_wxyz, dtype=torch.float32, device=env.device
    ).repeat(env.num_envs, 1)
    reference_world = pose_from_position_quaternion(reference_pos_w, reference_quat_w)
    base_reference = pose_from_position_quaternion(base_reference_pos, base_reference_quat)
    base_world = transform_local_pose(reference_world, base_reference)
    base_pos_w, base_quat_w = pose_to_position_quaternion(base_world)
    env_origins = torch.as_tensor(env.scene.env_origins[:, :3], device=env.device, dtype=base_pos_w.dtype)
    base_pos_local = base_pos_w - env_origins
    base_yaw = torch.stack(math_utils.euler_xyz_from_quat(base_quat_w), dim=-1)[:, 2]
    return base_pos_local, base_yaw


def _execute_waypoint_base(
    env, schema, term_slices, contexts, action, obs, step, template, waypoint,
    video_ctx, headless, linear_speed, angular_speed, label,
):
    """Replay one captured base pose directly, without replanning or obstacle inflation."""
    if env.num_envs != 1:
        raise ValueError("Captured base replay currently requires --num_envs 1.")
    if schema.base_term is None:
        raise ValueError(f"Robot '{schema.robot_name}' has no base action term.")
    base_slice = _require_term(term_slices, schema.base_term, 3)
    target_pos_local, target_yaw = _waypoint_base_target_local(env, template, waypoint)
    target_xy = tuple(float(value) for value in target_pos_local[0, :2].detach().cpu().tolist())
    target_yaw_value = float(target_yaw[0].detach().cpu().item())

    xy_tolerance = float(
        step.params.get(
            "base_replay_xy_tolerance",
            step.params.get("final_xy_tolerance", 0.005),
        )
    )
    yaw_tolerance_deg = float(
        step.params.get(
            "base_replay_yaw_tolerance_deg",
            step.params.get("final_yaw_tolerance_deg", 1.0),
        )
    )
    replay_linear_speed = float(
        step.params.get("base_replay_linear_speed", min(float(linear_speed), 0.25))
    )
    replay_angular_speed = float(
        step.params.get("base_replay_angular_speed", min(float(angular_speed), 1.0))
    )
    if xy_tolerance <= 0.0 or yaw_tolerance_deg <= 0.0:
        raise ValueError("Captured base replay tolerances must be positive.")
    if replay_linear_speed <= 0.0 or replay_angular_speed <= 0.0:
        raise ValueError("Captured base replay speeds must be positive.")

    current_xy, current_yaw = _robot_local_xy_yaw(env)
    start_xy = tuple(float(value) for value in current_xy[0].detach().cpu().tolist())
    start_yaw = float(current_yaw[0].detach().cpu().item())
    initial_distance = math.dist(start_xy, target_xy)
    initial_yaw_error = math.atan2(
        math.sin(target_yaw_value - start_yaw),
        math.cos(target_yaw_value - start_yaw),
    )
    if initial_distance <= xy_tolerance and abs(initial_yaw_error) <= math.radians(yaw_tolerance_deg):
        action[:, base_slice] = 0.0
        _log_done(
            "BASE",
            label,
            True,
            f"already at captured pose; dist={initial_distance:.4f}m "
            f"yaw={math.degrees(abs(initial_yaw_error)):.3f}deg",
        )
        return obs

    arrive_hold_steps = int(step.params.get("base_replay_arrive_hold_steps", 5))
    if arrive_hold_steps <= 0:
        raise ValueError("base_replay_arrive_hold_steps must be positive.")
    estimated_duration = (
        initial_distance / replay_linear_speed
        + abs(initial_yaw_error) / replay_angular_speed
    )
    estimated_steps = math.ceil(estimated_duration / _step_dt(env))
    max_steps = int(
        step.params.get(
            "base_replay_max_steps",
            max(60, estimated_steps * 4 + arrive_hold_steps + 10),
        )
    )
    if max_steps <= 0:
        raise ValueError("base_replay_max_steps must be positive.")

    config = WaypointFollowerConfig(
        linear_speed=replay_linear_speed,
        angular_speed=replay_angular_speed,
        max_linear_acceleration=float(step.params.get("base_replay_max_linear_acceleration", 1.0)),
        max_angular_acceleration=float(step.params.get("base_replay_max_angular_acceleration", 2.0)),
        step_dt=_step_dt(env),
        waypoint_tolerance=max(xy_tolerance, 0.01),
        final_xy_tolerance=xy_tolerance,
        final_yaw_tolerance=math.radians(yaw_tolerance_deg),
        linear_gain=float(step.params.get("base_replay_linear_gain", 1.5)),
        angular_gain=float(step.params.get("base_replay_angular_gain", 2.0)),
        orient_to_path=False,
    )
    state = WaypointFollowerState()
    robot = env.scene["robot"]
    arm_overrides = []
    for context in contexts.values():
        setter = getattr(context["term"], "set_joint_position_override", None)
        joint_ids = getattr(context["term"], "_joint_ids", None)
        if callable(setter) and joint_ids is not None:
            setter(robot.data.joint_pos[:, joint_ids].detach().clone())
            arm_overrides.append(context["term"])

    _log_start(
        "BASE",
        label,
        f"capture={waypoint.capture_group or waypoint.name} "
        f"xy=({start_xy[0]:.4f},{start_xy[1]:.4f})->({target_xy[0]:.4f},{target_xy[1]:.4f}) "
        f"yaw={math.degrees(start_yaw):.2f}->{math.degrees(target_yaw_value):.2f}deg "
        f"tol=({xy_tolerance * 1000.0:.1f}mm,{yaw_tolerance_deg:.2f}deg)",
    )
    reached = False
    ended_early = False
    executed_steps = 0
    try:
        for step_index in tqdm(range(max_steps), desc=label):
            local_xy, local_yaw = _robot_local_xy_yaw(env)
            command = compute_waypoint_command(
                tuple(float(value) for value in local_xy[0].detach().cpu().tolist()),
                float(local_yaw[0].detach().cpu().item()),
                [target_xy],
                target_yaw_value,
                state,
                config,
                arrive_hold_steps=arrive_hold_steps,
            )
            action[:, base_slice] = torch.tensor(
                command.xyyaw, dtype=torch.float32, device=env.device
            ).repeat(env.num_envs, 1)
            obs, _, terminated, truncated, _ = _step_env(env, action)
            executed_steps = step_index + 1
            _write_robot_state(env, label)
            _write_video_frames(obs, video_ctx, env.num_envs)
            _show_camera(obs, headless)
            if torch.as_tensor(terminated).any() or torch.as_tensor(truncated).any():
                ended_early = True
                break
            if command.done:
                reached = True
                break
    finally:
        action[:, base_slice] = 0.0
    # Keep both arms frozen through the explicit base stop step as well. If
    # overrides were released first, the preceding IK action could move an arm
    # for one extra physics step at every captured base waypoint.
    obs, _, terminated, truncated, _ = _step_env(env, action)
    for term in arm_overrides:
        term.set_joint_position_override(None)
    _write_robot_state(env, f"{label}:stop")
    ended_early |= bool(torch.as_tensor(terminated).any() or torch.as_tensor(truncated).any())
    final_xy, final_yaw = _robot_local_xy_yaw(env)
    actual_xy = tuple(float(value) for value in final_xy[0].detach().cpu().tolist())
    actual_yaw = float(final_yaw[0].detach().cpu().item())
    distance_error = math.dist(actual_xy, target_xy)
    yaw_error = math.atan2(
        math.sin(target_yaw_value - actual_yaw),
        math.cos(target_yaw_value - actual_yaw),
    )
    succeeded = (
        reached
        and not ended_early
        and distance_error <= xy_tolerance
        and abs(yaw_error) <= math.radians(yaw_tolerance_deg)
    )
    _log_done(
        "BASE",
        label,
        succeeded,
        f"steps={executed_steps}/{max_steps}; dist={distance_error * 1000.0:.1f}mm "
        f"yaw={math.degrees(abs(yaw_error)):.3f}deg",
    )
    if not succeeded:
        raise RuntimeError(
            f"Captured base replay failed for {waypoint.capture_group or waypoint.name!r}: "
            f"distance_error={distance_error:.4f}m, "
            f"yaw_error={math.degrees(abs(yaw_error)):.3f}deg. "
            "Refusing to execute the following arm/gripper waypoint from the wrong base pose."
        )
    return obs


def _execute_waypoint_lift(
    env, schema, term_slices, contexts, action, obs, target_position,
    video_ctx, headless, label,
):
    """Move joint4 while holding both arm joint configurations fixed."""
    if target_position is None:
        return obs
    if schema.lift_term is None:
        raise ValueError(f"Waypoint {label!r} records lift_position but robot has no lift action term.")
    target_position = float(target_position)
    if not 0.0 <= target_position <= 0.46:
        raise ValueError(f"Waypoint lift target must be within [0.0, 0.46], got {target_position}.")

    lift_slice = _require_term(term_slices, schema.lift_term, 1)
    lift_term = env.action_manager.get_term(schema.lift_term)
    lift_joint_ids = getattr(lift_term, "_joint_ids", None)
    if lift_joint_ids is None:
        raise RuntimeError(f"Lift action term {schema.lift_term!r} does not expose controlled joint ids.")
    robot = env.scene["robot"]
    current = robot.data.joint_pos[:, lift_joint_ids]
    action[:, lift_slice] = target_position
    if bool((torch.abs(current - target_position) <= 0.005).all()):
        return obs

    arm_overrides = []
    for context in contexts.values():
        setter = getattr(context["term"], "set_joint_position_override", None)
        joint_ids = getattr(context["term"], "_joint_ids", None)
        if callable(setter) and joint_ids is not None:
            setter(robot.data.joint_pos[:, joint_ids].detach().clone())
            arm_overrides.append(context["term"])

    distance = float(torch.max(torch.abs(current - target_position)).item())
    estimated_steps = max(1, math.ceil(distance / (0.25 * _step_dt(env))))
    max_steps = max(60, estimated_steps * 3)
    hold_count = 0
    reached = False
    _log_start(
        "LIFT",
        label,
        f"joint4={current[0, 0].item():.3f}m -> {target_position:.3f}m",
    )
    try:
        for _ in tqdm(range(max_steps), desc=label):
            obs, _, terminated, truncated, _ = _step_env(env, action)
            _write_robot_state(env, label)
            _write_video_frames(obs, video_ctx, env.num_envs)
            _show_camera(obs, headless)
            if torch.as_tensor(terminated).any() or torch.as_tensor(truncated).any():
                break
            error = torch.abs(robot.data.joint_pos[:, lift_joint_ids] - target_position)
            if bool((error <= 0.005).all()):
                hold_count += 1
                if hold_count >= 5:
                    reached = True
                    break
            else:
                hold_count = 0
    finally:
        for term in arm_overrides:
            term.set_joint_position_override(None)

    actual = float(robot.data.joint_pos[:, lift_joint_ids][0, 0].item())
    _log_done("LIFT", label, reached, f"joint4={actual:.3f}m target={target_position:.3f}m")
    if not reached:
        raise RuntimeError(f"Waypoint lift failed to reach {target_position:.3f}m; actual={actual:.3f}m.")

    # The platform motion changes the controlled TCP poses. Refresh absolute
    # IK hold commands before proceeding to the captured waypoint.
    for context in contexts.values():
        pos_b, quat_b = context["term"]._compute_frame_pose()
        action[:, context["arm_slice"]] = torch.cat((pos_b, quat_b), dim=-1)
    return obs


def _execute_mixed_waypoint_skill(
    env, schema, term_slices, contexts, action, obs, step, template, video_ctx, headless,
    tcp_offset, hold_steps, gripper_steps, arrive_hold_steps,
    position_tolerance, rotation_tolerance_deg, show_target_frames, label,
    base_linear_speed, base_angular_speed,
):
    """Execute captured base and mixed-arm phases in the exact JSON order."""
    captured_tcp_offset = torch.tensor(template.tcp_offset, dtype=tcp_offset.dtype, device=tcp_offset.device)
    if not torch.allclose(tcp_offset[0], captured_tcp_offset, atol=1.0e-6, rtol=0.0):
        raise ValueError(
            f"Waypoint skill {template.skill_id!r} used tcp_offset={template.tcp_offset}, "
            f"but runtime uses {tuple(float(value) for value in tcp_offset[0].tolist())}."
        )

    phases = expand_waypoint_phases(
        template,
        initial_gripper_closed=(
            bool(contexts[template.arm]["gripper"] > 0.5)
            if template.arm in contexts
            else False
        ),
        gripper_steps=gripper_steps,
    )
    replay_base = bool(step.params.get("replay_base", step.params.get("navigate", True)))
    active_capture = None
    for phase_index, phase in enumerate(phases):
        arm = phase.arm
        if arm not in contexts:
            raise ValueError(f"Waypoint {phase.name!r} selected arm={arm!r}, available={tuple(contexts)}.")
        waypoint = phase.waypoint
        capture_key = waypoint.capture_group or f"waypoint:{waypoint.name}"
        if capture_key != active_capture:
            if replay_base:
                obs = _execute_waypoint_base(
                    env,
                    schema,
                    term_slices,
                    contexts,
                    action,
                    obs,
                    step,
                    template,
                    waypoint,
                    video_ctx,
                    headless,
                    base_linear_speed,
                    base_angular_speed,
                    f"{label}[{capture_key}:base]",
                )
            active_capture = capture_key
        obs = _execute_waypoint_lift(
            env,
            schema,
            term_slices,
            contexts,
            action,
            obs,
            waypoint.lift_position,
            video_ctx,
            headless,
            f"{label}[{phase_index}:{phase.name}:lift]",
        )
        phase_step = move_arm_to(
            position=waypoint.tcp_world.position,
            quaternion=waypoint.tcp_world.quaternion_wxyz,
            gripper="close" if phase.gripper_closed else "open",
            steps=phase.max_steps,
            adaptive=phase.adaptive,
            arm=arm,
        )
        obs = _execute_arm_steps(
            env, schema, contexts, action, obs, {arm: phase_step}, video_ctx, headless,
            tcp_offset, hold_steps, gripper_steps, arrive_hold_steps,
            position_tolerance, rotation_tolerance_deg,
            f"{label}[{phase_index}:{arm}:{phase.name}]", show_target_frames,
            require_success=True,
        )
    return obs


def _run_multi_arm_waypoint(
    env, robot, contexts, action, obs, label, targets, video_ctx, headless,
    tcp_offset, arrive_hold_steps, position_tolerance, rotation_tolerance_deg,
    show_target_frames=False, require_success=False,
):
    rot_tolerance = torch.deg2rad(torch.tensor(rotation_tolerance_deg, device=env.device)).item()
    max_steps = max(target["steps"] for target in targets.values())
    adaptive = any(target["adaptive"] for target in targets.values())
    saved_joint_velocity_limits = {}
    joint_position_override_terms = []

    for arm, target in targets.items():
        context = contexts[arm]
        control_pos_w, control_quat_w = _tcp_to_control(
            target["pos_w"], target["quat_w"], tcp_offset
        )
        _set_target(
            action, robot, context["arm_slice"], context["gripper_slice"],
            control_pos_w, control_quat_w, target["gripper"],
        )
        context["gripper"] = target["gripper"]
        if show_target_frames:
            visualize_axes(
                target["pos_w"][0].detach().cpu(),
                target["quat_w"][0].detach().cpu(),
                "abs_ik_skill_" + re.sub(r"[^A-Za-z0-9_]", "_", f"{label}_{arm}"),
                axis_length=0.12,
            )
        print(
            f"  {arm}: {_pose_str('tcp', target['pos_w'], target['quat_w'])} "
            f"gripper={target['gripper']:.1f}"
            + (
                f" joint_speed_limit={target['joint_velocity_limit']:.2f}rad/s"
                if "joint_velocity_limit" in target
                else ""
            )
        )

        joint_velocity_limit = target.get("joint_velocity_limit")
        if joint_velocity_limit is not None:
            joint_velocity_limit = float(joint_velocity_limit)
            if joint_velocity_limit <= 0.0:
                raise ValueError("Return-home joint velocity limit must be positive.")
            joint_ids = context["term"]._joint_ids
            saved_joint_velocity_limits[arm] = (
                joint_ids,
                robot.data.joint_vel_limits[:, joint_ids].clone(),
            )
            joint_pos_target = target.get("joint_pos_target")
            if joint_pos_target is not None:
                max_joint_distance = torch.max(
                    torch.abs(robot.data.joint_pos[:, joint_ids] - joint_pos_target)
                ).item()
                required_steps = math.ceil(
                    2.0 * max_joint_distance / (joint_velocity_limit * _step_dt(env))
                ) + arrive_hold_steps + 5
                max_steps = max(max_steps, required_steps)
                set_joint_position_override = getattr(
                    context["term"], "set_joint_position_override", None
                )
                if set_joint_position_override is not None:
                    set_joint_position_override(joint_pos_target)
                    joint_position_override_terms.append(context["term"])
            robot.write_joint_velocity_limit_to_sim(
                joint_velocity_limit,
                joint_ids=joint_ids,
            )

    hold_count = 0
    reached_once = False
    executed_steps = 0
    ended_early = False
    try:
        for step_index in tqdm(range(max_steps), desc=label):
            obs, _, terminated, truncated, _ = _step_env(env, action)
            _write_robot_state(env, locals().get("label", locals().get("name", "step")))
            _write_video_frames(obs, video_ctx, env.num_envs)
            _show_camera(obs, headless)
            executed_steps = step_index + 1
            if torch.as_tensor(terminated).any() or torch.as_tensor(truncated).any():
                print(f"  WARNING {label}: environment ended at step {executed_steps}.")
                ended_early = True
                break
            if not adaptive:
                continue

            all_arrived = True
            for arm, target in targets.items():
                if not target["adaptive"]:
                    continue
                actual_pos_w, actual_quat_w = _controlled_pose_w(robot, contexts[arm]["term"])
                actual_tcp_pos_w, actual_tcp_quat_w = _control_to_tcp(
                    actual_pos_w, actual_quat_w, tcp_offset
                )
                pos_error = torch.linalg.vector_norm(actual_tcp_pos_w - target["pos_w"], dim=-1)
                rot_error = math_utils.quat_error_magnitude(actual_tcp_quat_w, target["quat_w"])
                all_arrived &= bool(
                    ((pos_error <= position_tolerance) & (rot_error <= rot_tolerance)).all()
                )
            if all_arrived:
                if not reached_once:
                    print(f"  reached TCP target at step {executed_steps}")
                reached_once = True
                hold_count += 1
                if hold_count >= arrive_hold_steps:
                    break
            else:
                hold_count = 0
    finally:
        for term in joint_position_override_terms:
            term.set_joint_position_override(None)
        for joint_ids, velocity_limits in saved_joint_velocity_limits.values():
            robot.write_joint_velocity_limit_to_sim(
                velocity_limits,
                joint_ids=joint_ids,
            )

    phase_ok = (not adaptive or reached_once) and not ended_early
    error_parts = []
    for arm, target in targets.items():
        actual_pos_w, actual_quat_w = _controlled_pose_w(robot, contexts[arm]["term"])
        actual_tcp_pos_w, actual_tcp_quat_w = _control_to_tcp(
            actual_pos_w, actual_quat_w, tcp_offset
        )
        pos_error = torch.linalg.vector_norm(actual_tcp_pos_w - target["pos_w"], dim=-1)
        rot_error = math_utils.quat_error_magnitude(actual_tcp_quat_w, target["quat_w"])
        if target["adaptive"]:
            arm_ok = bool(((pos_error <= position_tolerance) & (rot_error <= rot_tolerance)).all())
            phase_ok &= arm_ok
            error_parts.append(
                f"{arm}:pos={pos_error.max().item() * 1000:.1f}mm "
                f"rot={torch.rad2deg(rot_error).max().item():.2f}deg"
            )
        else:
            error_parts.append(f"{arm}:gripper={target['gripper']:.1f}")
        contexts[arm]["tcp_pos_w"] = target["pos_w"].detach().clone()
        contexts[arm]["tcp_quat_w"] = target["quat_w"].detach().clone()
    _log_done("TCP", label, phase_ok, f"steps={executed_steps}/{max_steps}; " + "; ".join(error_parts))
    if require_success and not phase_ok:
        raise RuntimeError(
            f"Waypoint phase {label!r} did not reach its recorded TCP target. "
            f"{' ; '.join(error_parts)}. Refusing to execute the following waypoint or gripper change."
        )
    return obs


def _execute_arm_steps(
    env, schema, contexts, action, obs, arm_steps, video_ctx, headless,
    tcp_offset, hold_steps, gripper_steps, arrive_hold_steps,
    position_tolerance, rotation_tolerance_deg, label, show_target_frames,
    require_success=False,
):
    for arm in arm_steps:
        control_pos_w, control_quat_w = _controlled_pose_w(
            env.scene["robot"], contexts[arm]["term"]
        )
        tcp_pos_w, tcp_quat_w = _control_to_tcp(
            control_pos_w, control_quat_w, tcp_offset
        )
        contexts[arm]["tcp_pos_w"] = tcp_pos_w.detach().clone()
        contexts[arm]["tcp_quat_w"] = tcp_quat_w.detach().clone()

    phase_lists = {
        arm: _arm_skill_phases(env, schema, step, arm, contexts[arm], hold_steps, gripper_steps, tcp_offset)
        for arm, step in arm_steps.items()
    }
    for arm, step in arm_steps.items():
        if step.name in ("grasp", "place"):
            print(f"[PnPOffsets] {label}:{arm} group={resolve_pnp_offsets(step).name}")
    phase_count = max(len(phases) for phases in phase_lists.values())
    for phase_index in range(phase_count):
        targets = {}
        phase_names = []
        for arm, phases in phase_lists.items():
            if phase_index >= len(phases):
                continue
            phase_name, pos_w, quat_w, grip, steps, adaptive = phases[phase_index]
            phase_names.append(f"{arm}:{phase_name}")
            targets[arm] = {
                "pos_w": pos_w,
                "quat_w": quat_w,
                "gripper": grip,
                "steps": steps,
                "adaptive": adaptive,
            }
            if phase_name in {
                "pre_grasp",
                "grasp",
                "post_grasp",
                "pre_place",
                "place",
                "post_place",
            }:
                targets[arm]["joint_velocity_limit"] = float(
                    arm_steps[arm].params.get(
                        "pnp_joint_speed", DEFAULT_PNP_JOINT_SPEED
                    )
                )
            elif phase_name == "return_home":
                targets[arm]["joint_velocity_limit"] = float(
                    arm_steps[arm].params.get(
                        "return_home_joint_speed", DEFAULT_RETURN_HOME_JOINT_SPEED
                    )
                )
                targets[arm]["joint_pos_target"] = contexts[arm]["home_joint_pos"]
        phase_label = f"{label}[{', '.join(phase_names)}]"
        _log_start("TCP", phase_label)
        obs = _run_multi_arm_waypoint(
            env, env.scene["robot"], contexts, action, obs, phase_label, targets,
            video_ctx, headless, tcp_offset, arrive_hold_steps,
            position_tolerance, rotation_tolerance_deg, show_target_frames,
            require_success=require_success,
        )
    return obs


def _execute_go_home(
    env, schema, contexts, action, obs, step, video_ctx, headless,
    tcp_offset, hold_steps, arrive_hold_steps, position_tolerance,
    rotation_tolerance_deg, label, show_target_frames,
):
    arms = (step.arm,) if step.arm is not None else schema.arms
    robot = env.scene["robot"]
    targets = {}
    for arm in arms:
        if arm not in contexts:
            raise ValueError(f"go_home selected arm {arm!r}; available: {tuple(contexts)}.")
        context = contexts[arm]
        control_pos_w, control_quat_w = math_utils.combine_frame_transforms(
            robot.data.root_pos_w[:, :3],
            robot.data.root_quat_w,
            context["home_pos_b"],
            context["home_quat_b"],
        )
        tcp_pos_w, tcp_quat_w = _control_to_tcp(
            control_pos_w, control_quat_w, tcp_offset
        )
        targets[arm] = {
            "pos_w": tcp_pos_w,
            "quat_w": tcp_quat_w,
            "gripper": context["gripper"],
            "steps": int(step.params.get("steps", hold_steps)),
            "adaptive": bool(step.params.get("adaptive", True)),
            "joint_velocity_limit": float(
                step.params.get("return_home_joint_speed", DEFAULT_RETURN_HOME_JOINT_SPEED)
            ),
            "joint_pos_target": context["home_joint_pos"],
        }

    _log_start("TCP", label, f"return arms={tuple(arms)} to home pose; base/lift unchanged")
    return _run_multi_arm_waypoint(
        env, robot, contexts, action, obs, label, targets, video_ctx,
        headless, tcp_offset, arrive_hold_steps, position_tolerance,
        rotation_tolerance_deg, show_target_frames,
    )


BASE_XYYAW = {
    "forward": (1.0, 0.0, 0.0),
    "backward": (-1.0, 0.0, 0.0),
    "left": (0.0, 1.0, 0.0),
    "right": (0.0, -1.0, 0.0),
    "turn_left": (0.0, 0.0, 1.0),
    "turn_right": (0.0, 0.0, -1.0),
}


def _step_dt(env):
    value = getattr(env, "step_dt", None)
    if value is not None:
        return float(value)
    return float(env.cfg.decimation * env.cfg.sim.dt)


def _run_base_direction(
    env, schema, term_slices, action, obs, direction, amount, speed,
    video_ctx, headless, label,
):
    if schema.base_term is None:
        raise ValueError(f"Robot '{schema.robot_name}' has no base action term.")
    base_slice = _require_term(term_slices, schema.base_term, 3)
    if direction not in BASE_XYYAW:
        raise ValueError(f"Unknown base direction {direction!r}; expected one of {tuple(BASE_XYYAW)}.")
    amount = abs(float(amount))
    speed = abs(float(speed))
    if speed <= 0.0:
        raise ValueError("Base speed must be positive.")

    estimated_steps = max(
        1, int(torch.ceil(torch.tensor(amount / (speed * _step_dt(env)))).item())
    )
    max_steps = max(estimated_steps + 10, estimated_steps * 2)
    direction_vector = torch.tensor(
        BASE_XYYAW[direction], dtype=torch.float32, device=env.device
    )
    command = direction_vector * speed
    commands = command.repeat(env.num_envs, 1)
    action[:, base_slice] = commands

    robot = env.scene["robot"]
    start_position = robot.data.root_pos_w[:, :2].clone()
    start_yaw = torch.stack(
        math_utils.euler_xyz_from_quat(robot.data.root_quat_w), dim=-1
    )[:, 2]
    local_direction = torch.cat(
        (
            direction_vector[:2].repeat(env.num_envs, 1),
            torch.zeros(env.num_envs, 1, device=env.device),
        ),
        dim=1,
    )
    world_direction = math_utils.quat_apply(
        robot.data.root_quat_w, local_direction
    )[:, :2]
    active = torch.ones(env.num_envs, dtype=torch.bool, device=env.device)

    _log_start(
        "BASE",
        label,
        f"direction={direction} amount={amount:.3f}m/rad "
        f"xyyaw=({command[0]:+.3f},{command[1]:+.3f},{command[2]:+.3f}) "
        f"estimated_steps={estimated_steps}",
    )
    ended_early = False
    progress = torch.zeros(env.num_envs, dtype=torch.float32, device=env.device)
    with tqdm(total=estimated_steps, desc=label) as pbar:
        for _ in range(max_steps):
            obs, _, terminated, truncated, _ = _step_env(env, action)
            _write_robot_state(env, label)
            _write_video_frames(obs, video_ctx, env.num_envs)
            _show_camera(obs, headless)
            if torch.as_tensor(terminated).any() or torch.as_tensor(truncated).any():
                print(f"  WARNING {label}: environment ended during base motion.")
                ended_early = True
                break

            if direction.startswith("turn_"):
                current_yaw = torch.stack(
                    math_utils.euler_xyz_from_quat(robot.data.root_quat_w), dim=-1
                )[:, 2]
                turn_sign = direction_vector[2]
                progress = turn_sign * math_utils.wrap_to_pi(current_yaw - start_yaw)
            else:
                displacement = robot.data.root_pos_w[:, :2] - start_position
                progress = torch.sum(displacement * world_direction, dim=1)
            reached = progress >= amount
            active &= ~reached

            progress_fraction = torch.clamp(progress / amount, min=0.0, max=1.0)
            displayed_steps = int(
                torch.floor(progress_fraction.min() * estimated_steps).item()
            )
            if displayed_steps > pbar.n:
                pbar.update(displayed_steps - pbar.n)

            if not active.any():
                if pbar.n < estimated_steps:
                    pbar.update(estimated_steps - pbar.n)
                break
            commands[~active] = 0.0
            action[:, base_slice] = commands

    if active.any():
        print(
            f"  WARNING {label}: {int(active.sum())} environment(s) did not "
            f"reach {amount:.3f} within {max_steps} steps."
        )
    action[:, base_slice] = 0.0
    obs, _, _, _, _ = _step_env(env, action)
    _write_robot_state(env, f"{label}:stop")
    _log_done(
        "BASE",
        label,
        (not active.any()) and not ended_early,
        f"progress={progress.min().item():.3f}/{amount:.3f}",
    )
    return obs


def _scene_usd_path_from_env_cfg(env_cfg):
    scene_asset = getattr(getattr(env_cfg.scene, "scene", None), "spawn", None)
    usd_path = getattr(scene_asset, "usd_path", None)
    if usd_path is None:
        return None
    return str(usd_path)


def _resolve_navigation_map_paths(env_cfg, step):
    map_path = step.params.get("map_path") or step.params.get("map")
    objects_path = step.params.get("objects_path") or step.params.get("objects")
    if map_path is None:
        scene_path = step.params.get("scene") or _scene_usd_path_from_env_cfg(env_cfg)
        if scene_path is None:
            raise ValueError("Navigation requires map_path=... when the env cfg has no scene USD path.")
        map_path = _latest_navigation_map_for_scene(
            scene_path,
            step.params.get("map_dir", "output/navigation_debug/maps"),
        )
    map_path = Path(map_path)
    if objects_path is None:
        candidate = map_path.with_name(f"{map_path.stem}_objects.json")
        objects_path = candidate if candidate.exists() else None
    return map_path, Path(objects_path) if objects_path is not None else None


def _build_or_load_navigation_map(
    env, env_cfg, step, debug_paths, env_id, full_navigation_debug,
):
    map_source = str(step.params.get("map_source") or ("offline" if step.params.get("map_path") or step.params.get("map") else "runtime")).lower()
    if map_source in {"offline", "file", "npz"}:
        map_path, objects_path = _resolve_navigation_map_paths(env_cfg, step)
        return OccupancyGrid.load(map_path), [], map_path, objects_path, map_source
    if map_source != "runtime":
        raise ValueError(f"Unknown navigation map_source={map_source!r}; expected 'runtime' or 'offline'.")

    scene_path = step.params.get("scene") or _scene_usd_path_from_env_cfg(env_cfg)
    config = runtime_config_from_step(step)
    cache_key = int(env_id)
    cache = getattr(env, "_robolab_runtime_navigation_map_cache", None)
    if cache is None:
        cache = {}
        env._robolab_runtime_navigation_map_cache = cache
    if cache_key in cache:
        grid, records, map_path, objects_path = cache[cache_key]
        print(f"[Navigation] reused runtime map for env{env_id}")
        return grid, records, map_path, objects_path, map_source

    grid, records = build_runtime_navigation_map(
        env,
        env_id=int(env_id),
        config=config,
        scene=str(scene_path) if scene_path is not None else None,
    )
    map_path = None
    objects_path = None
    if full_navigation_debug:
        map_path = debug_paths["map_npz"]
        objects_path = debug_paths["objects_json"]
        grid.save(map_path)
        grid.save_metadata(debug_paths["map_json"])
        grid.render_debug(debug_paths["map_png"], max_pixels=int(step.params.get("max_pixels", 2200)))
        save_records(records, objects_path)
    cache[cache_key] = (grid, records, map_path, objects_path)
    return grid, records, map_path, objects_path, map_source


def _latest_navigation_map_for_scene(scene_path, map_dir):
    scene_path = Path(scene_path).resolve()
    candidates = sorted(
        Path(map_dir).glob(f"{scene_path.stem}_*.npz"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for candidate in candidates:
        try:
            grid = OccupancyGrid.load(candidate)
        except Exception:
            continue
        recorded_scene = grid.metadata.get("scene")
        if recorded_scene is None or Path(recorded_scene).resolve() == scene_path:
            return candidate
    raise FileNotFoundError(
        f"No navigation map for scene {scene_path} under {map_dir}. "
        "Run scripts/build_navigation_maps.py first, or pass map_path=... in the skill."
    )


def _navigation_debug_stem(label, target_label):
    clean = re.sub(r"[^A-Za-z0-9_]+", "_", f"{label}_{target_label}").strip("_")
    return clean or "navigation"


def _navigation_debug_paths(label, target_label):
    root = Path(robolab.constants.get_output_dir()) / "navigation_debug"
    stem = _navigation_debug_stem(label, target_label)
    root.mkdir(parents=True, exist_ok=True)
    return {
        "map_npz": root / f"{stem}_map.npz",
        "map_json": root / f"{stem}_map.json",
        "map_png": root / f"{stem}_map.png",
        "objects_json": root / f"{stem}_objects.json",
        "dock_json": root / f"{stem}_dock.json",
        "dock_png": root / f"{stem}_dock.png",
        "path_json": root / f"{stem}_path.json",
        "path_png": root / f"{stem}_path.png",
        "trace_json": root / f"{stem}_trace.json",
    }


def _robot_local_xy_yaw(env):
    robot = env.scene["robot"]
    xy = robot.data.root_pos_w[:, :2] - env.scene.env_origins[:, :2]
    yaw = torch.stack(math_utils.euler_xyz_from_quat(robot.data.root_quat_w), dim=-1)[:, 2]
    return xy, yaw


def _navigation_target_from_step(env, step, records, objects_path, env_id):
    if step.name == "navigate_to_pose":
        x = float(step.params["x"])
        y = float(step.params["y"])
        yaw = step.params.get("yaw")
        target = target_from_xy(x, y, label=step.params.get("label", "pose"))
        return target, float(yaw) if yaw is not None else None, []

    object_name = step.params.get("object") or step.params.get("target")
    if not object_name:
        raise ValueError(f"{step.name} requires object=... or target=....")
    target_radius = float(step.params.get("target_radius", 0.08))
    prim_path = _object_prim_path(env, str(object_name))
    if prim_path is not None:
        return _navigation_target_from_prim_path(env, str(object_name), prim_path, target_radius, env_id), None, [{"source": "object_prim_paths", "name": str(object_name), "prim_path": prim_path}]
    try:
        target = _navigation_target_from_scene_entity(env, str(object_name), target_radius, env_id)
    except (KeyError, TypeError, ValueError):
        if records:
            record, matches = target_record_from_runtime_records(
                records,
                str(object_name),
                include_rejected=not bool(step.params.get("exclude_rejected_targets", False)),
            )
            return _navigation_target_from_record(record, str(object_name), "runtime_records"), None, [record_to_json(record) for record in matches[:25]]
        if objects_path is None:
            raise ValueError(
                f"Navigation target {object_name!r} is not an env.scene entity, "
                "and no runtime/offline object records were available."
            )
        target, matches = target_from_object_records(
            objects_path,
            str(object_name),
            include_rejected=not bool(step.params.get("exclude_rejected_targets", False)),
        )
        return target, None, matches
    return target, None, [target.source]


def _navigation_target_from_prim_path(env, object_name, prim_path, target_radius, env_id):
    ranges = _read_live_prim_aligned_ranges_w(env, object_name, prim_path)
    range3d = ranges[int(env_id)]
    if range3d.IsEmpty():
        raise KeyError(f"Live USD prim for navigation target {object_name!r} has an empty bound: {prim_path}")
    lower_w = range3d.GetMin()
    upper_w = range3d.GetMax()
    origin = env.scene.env_origins[int(env_id), :3].detach().cpu().tolist()
    lower = tuple(float(lower_w[i]) - float(origin[i]) for i in range(3))
    upper = tuple(float(upper_w[i]) - float(origin[i]) for i in range(3))
    center = tuple((lower[i] + upper[i]) * 0.5 for i in range(3))
    target = target_from_xy(
        center[0],
        center[1],
        z=center[2],
        label=str(object_name),
        radius=target_radius,
        lower=lower,
        upper=upper,
    )
    return DockingTarget(
        label=target.label,
        xy=target.xy,
        z=target.z,
        lower=target.lower,
        upper=target.upper,
        radius=target.radius,
        source={"source": "object_prim_paths", "env_id": int(env_id), "name": str(object_name), "prim_path": str(prim_path)},
    )


def _navigation_target_from_scene_entity(env, object_name, target_radius, env_id):
    try:
        from robolab.core.world.world_state import get_world
    except ModuleNotFoundError as error:
        raise TypeError("WorldState is unavailable") from error

    world = get_world(env)
    corners, centroid = world.get_bbox(object_name, env_id=env_id)
    points = torch.tensor([[float(point[0]), float(point[1]), float(point[2])] for point in corners], dtype=torch.float32)
    lower = tuple(float(v) for v in points.amin(dim=0).tolist())
    upper = tuple(float(v) for v in points.amax(dim=0).tolist())
    centroid_xyz = [float(v) for v in centroid.tolist()]
    target = target_from_xy(
        centroid_xyz[0],
        centroid_xyz[1],
        z=centroid_xyz[2],
        label=str(object_name),
        radius=target_radius,
        lower=lower,
        upper=upper,
    )
    return DockingTarget(
        label=target.label,
        xy=target.xy,
        z=target.z,
        lower=target.lower,
        upper=target.upper,
        radius=target.radius,
        source={"source": "env.scene", "env_id": int(env_id), "name": str(object_name), "lower": list(lower), "upper": list(upper), "centroid": centroid_xyz},
    )


def _navigation_target_from_record(record, object_name, source):
    lower = tuple(float(v) for v in record.lower)
    upper = tuple(float(v) for v in record.upper)
    target = target_from_xy(
        (lower[0] + upper[0]) * 0.5,
        (lower[1] + upper[1]) * 0.5,
        z=(lower[2] + upper[2]) * 0.5,
        label=str(object_name),
        lower=lower,
        upper=upper,
    )
    return DockingTarget(
        label=target.label,
        xy=target.xy,
        z=target.z,
        lower=target.lower,
        upper=target.upper,
        radius=target.radius,
        source={"source": source, "query": str(object_name), "selected_record": record_to_json(record)},
    )


def _dock_config_from_step(step):
    return DockingConfig(
        stand_off_min=float(step.params.get("stand_off_min", 0.1)),
        stand_off_max=float(step.params.get("stand_off_max", 0.5)),
        preferred_stand_off=float(step.params.get("preferred_stand_off", 0.70)),
        angular_samples=int(step.params.get("angular_samples", 72)),
        radial_samples=int(step.params.get("radial_samples", 6)),
        min_clearance=float(step.params.get("min_clearance", 0.0)),
        clearance_score_cap=float(step.params.get("clearance_score_cap", 0.60)),
        distance_weight=float(step.params.get("distance_weight", 1.0)),
        clearance_weight=float(step.params.get("clearance_weight", 0.35)),
        start_distance_weight=float(step.params.get("start_distance_weight", 0.05)),
    )


def _path_config_from_step(step):
    return PathPlanningConfig(
        allow_diagonal=not bool(step.params.get("no_diagonal", False)),
        prevent_corner_cutting=not bool(step.params.get("allow_corner_cutting", False)),
        snap_start_goal=not bool(step.params.get("no_snap", False)),
        max_snap_distance=float(step.params.get("max_snap_distance", 1.0)),
        simplify=not bool(step.params.get("no_simplify", False)),
        clearance_weight=float(step.params.get("clearance_weight", 2.0)),
        clearance_decay=float(step.params.get("clearance_decay", 0.20)),
    )


def _follower_config_from_step(env, step, linear_speed, angular_speed):
    return WaypointFollowerConfig(
        linear_speed=float(step.params.get("linear_speed", linear_speed)),
        angular_speed=float(step.params.get("angular_speed", angular_speed)),
        max_linear_acceleration=float(step.params.get("max_linear_acceleration", 2.0)),
        max_angular_acceleration=float(step.params.get("max_angular_acceleration", 3.0)),
        step_dt=_step_dt(env),
        waypoint_tolerance=float(step.params.get("waypoint_tolerance", 0.12)),
        final_xy_tolerance=float(step.params.get("final_xy_tolerance", 0.08)),
        final_yaw_tolerance=math.radians(float(step.params.get("final_yaw_tolerance_deg", 8.0))),
        linear_gain=float(step.params.get("linear_gain", 1.5)),
        angular_gain=float(step.params.get("angular_gain", 2.0)),
        orient_to_path=not bool(step.params.get("no_orient_to_path", False)),
    )


def _write_navigation_trace(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def _plan_navigation_route(
    grid,
    start_xy,
    dock_xy,
    dock_yaw,
    path_config,
    start_yaw,
    approach_distance,
):
    if dock_yaw is None or approach_distance <= 0.0:
        planned = plan_grid_path(
            grid,
            start_xy,
            dock_xy,
            path_config,
            start_yaw=start_yaw,
            goal_yaw=dock_yaw,
        )
        return planned, None, []

    pre_dock_xy = (
        float(dock_xy[0]) - approach_distance * math.cos(float(dock_yaw)),
        float(dock_xy[1]) - approach_distance * math.sin(float(dock_yaw)),
    )
    pre_dock_cell = grid.world_to_grid(pre_dock_xy, clamp=False)
    if not grid.is_free(pre_dock_cell, inflated=True):
        raise ValueError(f"PRE_DOCK_BLOCKED: xy={pre_dock_xy} cell={pre_dock_cell}")
    if not line_is_free(
        grid,
        pre_dock_xy,
        dock_xy,
        prevent_corner_cutting=path_config.prevent_corner_cutting,
    ):
        raise ValueError(f"APPROACH_BLOCKED: pre_dock={pre_dock_xy} dock={dock_xy}")

    planned = plan_grid_path(
        grid,
        start_xy,
        pre_dock_xy,
        path_config,
        start_yaw=start_yaw,
        goal_yaw=dock_yaw,
    )
    return planned, pre_dock_xy, [pre_dock_xy, dock_xy]


def _execute_navigation_skill(
    env, env_cfg, schema, term_slices, action, obs, step, video_ctx, headless,
    linear_speed, angular_speed, label, full_navigation_debug,
):
    if schema.base_term is None:
        raise ValueError(f"Robot '{schema.robot_name}' has no base action term.")
    base_slice = _require_term(term_slices, schema.base_term, 3)
    debug_label = step.params.get("label") or step.params.get("object") or step.params.get("target") or "pose"
    start_xy_tensor, start_yaw_tensor = _robot_local_xy_yaw(env)
    path_config = _path_config_from_step(step)
    full_navigation_debug = bool(
        step.params.get("full_navigation_debug", full_navigation_debug)
    )
    plans = []
    for env_id in range(env.num_envs):
        env_debug_label = f"env{env_id}_{debug_label}" if env.num_envs > 1 else str(debug_label)
        debug_paths = _navigation_debug_paths(label, env_debug_label)
        grid, map_records, map_path, objects_path, map_source = _build_or_load_navigation_map(
            env,
            env_cfg,
            step,
            debug_paths,
            env_id,
            full_navigation_debug,
        )
        start_xy = tuple(float(v) for v in start_xy_tensor[env_id].detach().cpu().tolist())
        start_yaw = float(start_yaw_tensor[env_id].detach().cpu().item())
        target, direct_goal_yaw, matches = _navigation_target_from_step(env, step, map_records, objects_path, env_id)
        approach_distance = float(step.params.get("approach_distance", 0.50))

        if step.name == "navigate_to_pose":
            dock_best = None
            candidates = []
            goal_xy = target.xy
            goal_yaw = direct_goal_yaw
            planned, pre_dock_xy, approach_waypoints = _plan_navigation_route(
                grid,
                start_xy,
                goal_xy,
                goal_yaw,
                path_config,
                start_yaw,
                approach_distance,
            )
        else:
            dock_config = _dock_config_from_step(step)
            _, candidates = find_docking_pose(grid, target, dock_config, start_xy=start_xy)
            dock_best = None
            route_errors = []
            planned = None
            pre_dock_xy = None
            approach_waypoints = []
            for candidate in candidates:
                try:
                    candidate_plan, candidate_pre_dock, candidate_approach = _plan_navigation_route(
                        grid,
                        start_xy,
                        candidate.xy,
                        candidate.yaw,
                        path_config,
                        start_yaw,
                        approach_distance,
                    )
                except ValueError as error:
                    route_errors.append(str(error))
                    continue
                dock_best = candidate
                planned = candidate_plan
                pre_dock_xy = candidate_pre_dock
                approach_waypoints = candidate_approach
                break
            if dock_best is None or planned is None:
                details = "; ".join(route_errors[:5])
                raise ValueError(
                    f"NO_DOCK_ROUTE: env_id={env_id} target={target.label!r} "
                    f"candidates={len(candidates)} errors={details}"
                )
            goal_xy = dock_best.xy
            goal_yaw = dock_best.yaw
            if full_navigation_debug:
                write_docking_result(
                    debug_paths["dock_json"],
                    map_path=map_path,
                    target=target,
                    config=dock_config,
                    best=dock_best,
                    candidates=candidates,
                    max_candidates=int(step.params.get("top_k", 50)),
                )
                render_docking_debug(
                    grid,
                    debug_paths["dock_png"],
                    target=target,
                    best=dock_best,
                    candidates=candidates,
                    max_candidates=int(step.params.get("draw_candidates", 80)),
                    max_pixels=int(step.params.get("max_pixels", 2200)),
                )
        if full_navigation_debug:
            write_path_result(
                debug_paths["path_json"],
                map_path=map_path,
                dock_path=debug_paths["dock_json"] if step.name != "navigate_to_pose" else None,
                config=path_config,
                result=planned,
                final_goal_xy=goal_xy if approach_waypoints else None,
                final_goal_yaw=goal_yaw if approach_waypoints else None,
            )
        render_path_debug(
            grid,
            debug_paths["path_png"],
            result=planned,
            final_goal_xy=goal_xy if approach_waypoints else None,
            final_goal_yaw=goal_yaw if approach_waypoints else None,
            max_pixels=int(step.params.get("max_pixels", 2200)),
        )
        plans.append(
            {
                "env_id": env_id,
                "debug_paths": debug_paths,
                "map_path": map_path,
                "objects_path": objects_path,
                "map_source": map_source,
                "target": target,
                "matches": matches,
                "goal_xy": goal_xy,
                "goal_yaw": goal_yaw,
                "pre_dock_xy": pre_dock_xy,
                "planned": planned,
                "waypoints": [tuple(float(v) for v in xy) for xy in planned.waypoints_xy],
                "approach_waypoints": [tuple(float(v) for v in xy) for xy in approach_waypoints],
            }
        )

    follower_config = _follower_config_from_step(env, step, linear_speed, angular_speed)
    approach_config = replace(
        follower_config,
        linear_speed=float(step.params.get("approach_speed", DEFAULT_NAV_APPROACH_SPEED)),
        waypoint_tolerance=float(step.params.get("approach_waypoint_tolerance", 0.08)),
    )
    route_durations = []
    for plan in plans:
        cruise_duration = plan["planned"].length / max(follower_config.linear_speed, 1e-6)
        approach_length = (
            math.dist(*plan["approach_waypoints"])
            if len(plan["approach_waypoints"]) == 2
            else 0.0
        )
        approach_duration = approach_length / max(approach_config.linear_speed, 1e-6)
        route_durations.append(cruise_duration + approach_duration)
        plan["approach_length"] = approach_length
        plan["total_length"] = plan["planned"].length + approach_length
    estimated_steps = int(
        math.ceil(
            max(route_durations)
            / _step_dt(env)
            * float(step.params.get("step_safety_factor", 5.0))
        )
    )
    max_steps = int(
        step.params.get(
            "max_steps",
            max(int(step.params.get("min_steps", 300)), estimated_steps),
        )
    )
    arrive_hold_steps = int(step.params.get("arrive_hold_steps", 5))
    follower_states = [WaypointFollowerState() for _ in range(env.num_envs)]
    phases = ["cruise" for _ in range(env.num_envs)]

    max_length = max(plan["total_length"] for plan in plans)
    _log_start(
        "NAV",
        label,
        f"target={debug_label} envs={env.num_envs} "
        f"path={max_length:.3f}m max_steps={max_steps} "
        f"speed=(cruise:{follower_config.linear_speed:.2f}m/s,"
        f"approach:{approach_config.linear_speed:.2f}m/s,"
        f"angular:{follower_config.angular_speed:.2f}rad/s)",
    )
    executed_steps = 0
    reached = [False for _ in range(env.num_envs)]
    ended_early = False
    for step_index in tqdm(range(max_steps), desc=label):
        local_xy, local_yaw = _robot_local_xy_yaw(env)
        commands = []
        for env_id in range(env.num_envs):
            if reached[env_id]:
                commands.append((0.0, 0.0, 0.0))
                continue
            plan = plans[env_id]
            is_approach = phases[env_id] == "approach"
            active_waypoints = plan["approach_waypoints"] if is_approach else plan["waypoints"]
            active_config = approach_config if is_approach else follower_config
            command = compute_waypoint_command(
                tuple(float(v) for v in local_xy[env_id].detach().cpu().tolist()),
                float(local_yaw[env_id].detach().cpu().item()),
                active_waypoints,
                plan["goal_yaw"],
                follower_states[env_id],
                active_config,
                arrive_hold_steps=arrive_hold_steps,
            )
            if command.done and not is_approach and plan["approach_waypoints"]:
                phases[env_id] = "approach"
                follower_states[env_id] = WaypointFollowerState()
                commands.append((0.0, 0.0, 0.0))
            elif command.done:
                phases[env_id] = "done"
                reached[env_id] = True
                commands.append((0.0, 0.0, 0.0))
            else:
                commands.append(command.xyyaw)
        action[:, base_slice] = torch.tensor(commands, dtype=torch.float32, device=env.device)
        obs, _, terminated, truncated, _ = _step_env(env, action)
        executed_steps = step_index + 1
        _write_robot_state(env, label)
        _write_video_frames(obs, video_ctx, env.num_envs)
        _show_camera(obs, headless)
        if torch.as_tensor(terminated).any() or torch.as_tensor(truncated).any():
            print(f"  WARNING {label}: environment ended during navigation.")
            ended_early = True
            break
        if all(reached):
            break

    action[:, base_slice] = 0.0
    obs, _, _, _, _ = _step_env(env, action)
    _write_robot_state(env, f"{label}:stop")
    final_xy, final_yaw = _robot_local_xy_yaw(env)
    final_xy_cpu = final_xy.detach().cpu().tolist()
    final_yaw_cpu = final_yaw.detach().cpu().tolist()
    final_errors = []
    for plan in plans:
        env_id = plan["env_id"]
        goal_xy = plan["goal_xy"]
        goal_yaw = plan["goal_yaw"]
        final_error = {
            "env_id": env_id,
            "xy": final_xy_cpu[env_id],
            "yaw": final_yaw_cpu[env_id],
            "distance_to_goal": math.hypot(final_xy_cpu[env_id][0] - goal_xy[0], final_xy_cpu[env_id][1] - goal_xy[1]),
            "yaw_error": math.atan2(math.sin(goal_yaw - final_yaw_cpu[env_id]), math.cos(goal_yaw - final_yaw_cpu[env_id])) if goal_yaw is not None else None,
            "reached": reached[env_id],
        }
        final_errors.append(final_error)
        debug_paths = plan["debug_paths"]
        target = plan["target"]
        if full_navigation_debug:
            _write_navigation_trace(
                debug_paths["trace_json"],
                {
                    "skill": label,
                    "step_name": step.name,
                    "env_id": env_id,
                    "map": str(plan["map_path"]),
                    "map_source": plan["map_source"],
                    "map_png": str(debug_paths["map_png"]),
                    "objects": str(plan["objects_path"]) if plan["objects_path"] is not None else None,
                    "target": {
                        "label": target.label,
                        "xy": list(target.xy),
                        "z": target.z,
                        "source": target.source,
                        "matches": plan["matches"][:10],
                    },
                    "dock_json": str(debug_paths["dock_json"]) if step.name != "navigate_to_pose" else None,
                    "path_json": str(debug_paths["path_json"]),
                    "path_png": str(debug_paths["path_png"]),
                    "route": {
                        "pre_dock_xy": list(plan["pre_dock_xy"]) if plan["pre_dock_xy"] is not None else None,
                        "dock_xy": list(plan["goal_xy"]),
                        "dock_yaw": plan["goal_yaw"],
                        "cruise_length": plan["planned"].length,
                        "approach_length": plan["approach_length"],
                        "total_length": plan["total_length"],
                        "clearance_weight": path_config.clearance_weight,
                        "clearance_decay": path_config.clearance_decay,
                        "approach_speed": approach_config.linear_speed,
                    },
                    "executed_steps": executed_steps,
                    "max_steps": max_steps,
                    "final": final_error,
                },
            )
    if not all(reached):
        print(
            f"  WARNING {label}: {reached.count(False)} environment(s) did not "
            f"reach navigation goal within {max_steps} steps."
        )
    nav_details = []
    for final_error in final_errors:
        yaw_error = final_error["yaw_error"]
        yaw_detail = "none" if yaw_error is None else f"{math.degrees(abs(yaw_error)):.1f}deg"
        nav_details.append(
            f"env{final_error['env_id']}:dist={final_error['distance_to_goal']:.3f}m "
            f"yaw={yaw_detail}"
        )
    _log_done(
        "NAV",
        label,
        all(reached) and not ended_early,
        f"steps={executed_steps}/{max_steps}; " + "; ".join(nav_details),
    )
    print(f"[Navigation] path image: {plans[0]['debug_paths']['path_png']}")
    return obs


def _execute_base_skill(
    env, env_cfg, schema, term_slices, action, obs, step, video_ctx, headless,
    linear_speed, angular_speed, label, full_navigation_debug,
):
    if step.name in ("navigate_to_object", "navigate_to_pose"):
        return _execute_navigation_skill(
            env, env_cfg, schema, term_slices, action, obs, step, video_ctx,
            headless, linear_speed, angular_speed, label, full_navigation_debug,
        )
    if step.name == "move_base":
        direction = str(step.params["direction"]).lower()
        default_speed = angular_speed if direction.startswith("turn_") else linear_speed
        speed = step.params.get("speed") or default_speed
        return _run_base_direction(
            env, schema, term_slices, action, obs, direction,
            step.params["amount"], speed, video_ctx, headless, label,
        )
    if step.name == "delta_base":
        components = (
            ("forward" if step.params["x"] >= 0 else "backward", abs(step.params["x"]), linear_speed),
            ("left" if step.params["y"] >= 0 else "right", abs(step.params["y"]), linear_speed),
            ("turn_left" if step.params["yaw"] >= 0 else "turn_right", abs(step.params["yaw"]), angular_speed),
        )
        for index, (direction, amount, speed) in enumerate(components):
            if amount == 0:
                continue
            obs = _run_base_direction(
                env, schema, term_slices, action, obs, direction, amount, speed,
                video_ctx, headless, f"{label}.{index}:{direction}",
            )
        return obs
    raise ValueError(f"Unsupported base skill {step.name!r}.")


def _run_skill_plan(
    env, env_cfg, schema, obs, *, save_videos, video_mode, headless,
    hold_steps, gripper_steps, arrive_hold_steps, position_tolerance,
    rotation_tolerance_deg, tcp_offset_override, base_linear_speed,
    base_angular_speed, show_target_frames, full_navigation_debug,
):
    skill_plan = tuple(getattr(env_cfg, "skill_plan", None) or ())
    if not skill_plan:
        raise ValueError(
            "Task must define a non-empty task.py skill_plan."
        )
    instruction = getattr(env_cfg, "instruction", None) or "abs_ik_skill_plan"
    if isinstance(instruction, dict):
        instruction = instruction.get("default", "abs_ik_skill_plan")
    video_ctx = _make_video_writers(env, env_cfg, instruction, save_videos, video_mode)
    term_slices = _action_term_slices(env.action_manager)
    action = _make_hold_action(env, schema, term_slices)
    offset_values = tcp_offset_override
    if offset_values is None:
        offset_values = DEFAULT_TCP_OFFSETS.get(schema.robot_name, (0.0, 0.0, 0.0))
    tcp_offset = torch.tensor(
        offset_values, dtype=torch.float32, device=env.device
    ).repeat(env.num_envs, 1)
    contexts = _arm_contexts(env, schema, term_slices, tcp_offset)
    state_name = re.sub(r"[^\w\s]", "", instruction).replace(" ", "_")
    state_logger = RobotStateCsvLogger(
        env, schema, robolab.constants.get_output_dir(), state_name
    )
    env._robolab_robot_state_logger = state_logger
    state_logger.write("reset")
    print(f"[AbsIKSkillPlan] Robot states: {state_logger.paths}")
    print(
        f"[AbsIKSkillPlan] robot={schema.robot_name} arms={schema.arms} "
        f"base_term={schema.base_term} steps={len(skill_plan)}"
    )

    try:
        for index, step in enumerate(skill_plan):
            label = f"{index}:{step.name}"
            if step.name in ("move_base", "delta_base", "navigate_to_object", "navigate_to_pose"):
                obs = _execute_base_skill(
                    env, env_cfg, schema, term_slices, action, obs, step, video_ctx,
                    headless, base_linear_speed, base_angular_speed, label,
                    full_navigation_debug,
                )
                continue
            if step.name == "waypoint_skill":
                template = load_waypoint_skill(step.params["skill_file"])
                if bool(step.params.get("navigate", True)):
                    obs = _execute_waypoint_navigation(
                        env, env_cfg, schema, term_slices, action, obs, step, template,
                        video_ctx, headless, base_linear_speed, base_angular_speed,
                        label, full_navigation_debug,
                    )
                selected_arm = step.arm or template.arm
                if template.arm != "mixed" and selected_arm not in schema.arms:
                    raise ValueError(
                        f"Waypoint skill {template.skill_id!r} selected arm={selected_arm!r}; "
                        f"available={schema.arms}."
                    )
                if template.arm != "mixed" and selected_arm != template.arm:
                    raise ValueError(
                        f"Waypoint skill {template.skill_id!r} was captured for arm={template.arm!r}, "
                        f"but task selected arm={selected_arm!r}."
                    )
                obs = _execute_mixed_waypoint_skill(
                    env, schema, term_slices, contexts, action, obs, step, template, video_ctx, headless,
                    tcp_offset, hold_steps, gripper_steps, arrive_hold_steps,
                    position_tolerance, rotation_tolerance_deg, show_target_frames, label,
                    base_linear_speed, base_angular_speed,
                )
                continue
            if step.name == "go_home":
                obs = _execute_go_home(
                    env, schema, contexts, action, obs, step, video_ctx,
                    headless, tcp_offset, hold_steps, arrive_hold_steps,
                    position_tolerance, rotation_tolerance_deg, label, show_target_frames,
                )
                continue
            if step.name == "dual_arm":
                arm_steps = {
                    "left": step.params["left"],
                    "right": step.params["right"],
                }
            else:
                arm = step.arm or schema.default_arm
                if arm not in schema.arms:
                    raise ValueError(
                        f"Skill {label} selected arm {arm!r}; available: {schema.arms}."
                    )
                arm_steps = {arm: step}
            obs = _execute_arm_steps(
                env, schema, contexts, action, obs, arm_steps, video_ctx,
                headless, tcp_offset, hold_steps, gripper_steps,
                arrive_hold_steps, position_tolerance,
                rotation_tolerance_deg, label, show_target_frames,
            )
    finally:
        state_logger.close()
        if hasattr(env, "_robolab_robot_state_logger"):
            delattr(env, "_robolab_robot_state_logger")
        for writer in video_ctx[0] + video_ctx[1]:
            try:
                writer.release()
            except Exception:
                pass
    return obs


def _success_result_to_list(result):
    tensor = torch.as_tensor(result).detach().cpu().bool().flatten()
    return [bool(value) for value in tensor.tolist()]


def _evaluate_deferred_success(env, env_cfg):
    success_term = getattr(env_cfg, "_deferred_success_termination", None)
    if success_term is None:
        _log_done("TASK", "final_success", None, "no deferred success term configured")
        return None

    params = getattr(success_term, "params", None) or {}
    result = success_term.func(env, **params)
    success = _success_result_to_list(result)
    _log_done("TASK", "final_success", all(success), f"env_success={success}")
    return success


def run_abs_ik_pick_place_episode(
    env, env_cfg, *, pick_object, place_object, arm_selector="default",
    save_videos=True, video_mode="all", headless=False, hold_steps=120,
    gripper_steps=25, arrive_hold_steps=10, position_tolerance=0.015,
    rotation_tolerance_deg=8.0, tcp_offset_override=None,
    base_linear_speed=0.25,
    base_angular_speed=DEFAULT_NAV_ANGULAR_SPEED,
    show_target_frames=False,
    full_navigation_debug=False,
):
    obs, _ = env.reset()
    schema = _schema_from_env(env, env_cfg)
    skill_plan = tuple(getattr(env_cfg, "skill_plan", None) or ())
    if not skill_plan:
        raise ValueError("run_abs_ik_pick_place requires a non-empty task.py skill_plan.")
    obs = _run_skill_plan(
        env, env_cfg, schema, obs,
        save_videos=save_videos, video_mode=video_mode, headless=headless,
        hold_steps=hold_steps, gripper_steps=gripper_steps,
        arrive_hold_steps=arrive_hold_steps,
        position_tolerance=position_tolerance,
        rotation_tolerance_deg=rotation_tolerance_deg,
        tcp_offset_override=tcp_offset_override,
        base_linear_speed=base_linear_speed,
        base_angular_speed=base_angular_speed,
        show_target_frames=show_target_frames,
        full_navigation_debug=full_navigation_debug,
    )
    _evaluate_deferred_success(env, env_cfg)
    return obs

def main():
    run_folder = args_cli.output_folder_name or get_timestamp()
    output_dir = os.path.join(PACKAGE_DIR, "output", "run_abs_ik_pick_place", run_folder)
    os.makedirs(output_dir, exist_ok=True)
    if args_cli.task_file and args_cli.tag:
        raise ValueError("--task-file cannot be combined with --tag.")

    if args_cli.task_file:
        auto_register_full_scene_envs(
            task=args_cli.task_file,
            add_background=args_cli.add_background,
            force_light=args_cli.force_light,
            action_mode="absolute_ik",
        )
    else:
        auto_register_droid_abs_ik_envs(task=args_cli.task)

    if args_cli.task:
        task_envs = get_envs(task=args_cli.task)
    elif args_cli.task_file:
        task_envs = get_envs()
    elif args_cli.tag:
        task_envs = get_envs(tag=args_cli.tag)
    else:
        task_envs = get_envs(task="BananaInBowlTask")
    if not task_envs:
        print("No environments found. Check --task, --task-file, or --tag.")
        simulation_app.close()
        return

    print(f"Running absolute IK pick-place on {len(task_envs)} environments: {task_envs}")
    for task_env in task_envs:
        scene_output_dir = os.path.join(output_dir, task_env)
        os.makedirs(scene_output_dir, exist_ok=True)
        set_output_dir(scene_output_dir)
        env, env_cfg = create_env(
            task_env,
            device=args_cli.device,
            num_envs=args_cli.num_envs,
            use_fabric=True,
            defer_success_termination=not args_cli.allow_success_termination,
        )
        try:
            print(f"Running {task_env}: '{env_cfg.instruction}'")
            run_abs_ik_pick_place_episode(
                env, env_cfg,
                pick_object=args_cli.pick_object,
                place_object=args_cli.place_object,
                arm_selector=args_cli.arm,
                save_videos=args_cli.save_videos,
                video_mode=args_cli.video_mode,
                headless=args_cli.headless,
                hold_steps=args_cli.hold_steps,
                gripper_steps=args_cli.gripper_steps,
                arrive_hold_steps=args_cli.arrive_hold_steps,
                position_tolerance=args_cli.position_tolerance,
                rotation_tolerance_deg=args_cli.rotation_tolerance_deg,
                tcp_offset_override=args_cli.tcp_offset,
                base_linear_speed=args_cli.base_linear_speed,
                base_angular_speed=args_cli.base_angular_speed,
                show_target_frames=args_cli.show_target_frames,
                full_navigation_debug=args_cli.full_navigation_debug,
            )
            end_episode(env)
        finally:
            env.close()
    simulation_app.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Terminated with error: {error}")
        traceback.print_exc()
        simulation_app.close()
        sys.exit(1)
