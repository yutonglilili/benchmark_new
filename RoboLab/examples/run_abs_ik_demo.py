# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

# isort: skip_file
"""Run absolute-IK target tests against registered RoboLab tasks.

Targets are generated from each selected arm's reset pose in the robot root
frame. The runner supports fixed single-arm robots and mobile dual-arm robots,
including optional base and lift sweeps when exposed by the robot schema.

Usage:
    $ python examples/run_abs_ik_demo.py
    $ python examples/run_abs_ik_demo.py --task BananaInBowlTask
    $ python examples/run_abs_ik_demo.py --task-file robolab/lyt_tasks/test_tasks/kitchen_orange_plate_lift2.py --arm all

Output:
    Videos and robot-state CSV files are saved under
    output/run_abs_ik_demo/<timestamp>/<task_env>/.
"""

import argparse
import csv
from dataclasses import dataclass
import math
import os
import re
import sys
import traceback

import cv2  # Must import before isaaclab. Do not remove.
import torch
from isaaclab.app import AppLauncher
from tqdm import tqdm

BASE_TRANSLATION_DELTA = 0.1
BASE_YAW_DELTA = 0.9

parser = argparse.ArgumentParser(description="Run absolute IK target tests on registered task(s).")
parser.add_argument("--num_envs", type=int, default=1, help="Number of environments to spawn.")
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task", nargs="+", default=None, help="List of tasks to run on (default: BananaInBowlTask).")
parser.add_argument("--task-file", nargs="+", default=None, help="Path(s) to task .py file(s) to register and run directly.")
parser.add_argument("--tag", nargs="+", default=None, help="List of tags of tasks to run on.")
parser.add_argument("--arm", type=str, default="default", choices=["default", "left", "right", "both", "base", "all"],
                    help="Motion target. Mobile dual-arm robots support left, right, both, base, and all.")
parser.add_argument("--include-lift", action="store_true", help="Also test a lift action term when the schema exposes one.")
parser.add_argument("--lift-delta", "--lift_delta", type=float, default=0.05, help="Absolute lift target offset from reset position.")
parser.add_argument("--hold-steps", "--hold_steps", type=int, default=30, help="Steps to hold each target before measuring.")
parser.add_argument("--pos-delta", "--pos_delta", type=float, default=0.05, help="Translation magnitude per arm target (m).")
parser.add_argument("--rot-deg", "--rot_deg", type=float, default=20.0, help="Rotation magnitude per arm target (degrees).")
parser.add_argument("--pos-tol-mm", "--pos_tol_mm", type=float, default=5.0, help="Position pass/fail tolerance (mm).")
parser.add_argument("--rot-tol-deg", "--rot_tol_deg", type=float, default=2.0, help="Rotation pass/fail tolerance (degrees).")
parser.add_argument("--video-mode", "--video_mode", type=str, default="all", choices=["all", "viewport", "sensor", "none"],
                    help="Which videos to save: all, viewport, sensor, or none.")
parser.add_argument("--add-background", action="store_true", help="Add the default background dome for full-scene registration.")
parser.add_argument("--force-light", action="store_true", help="Add RoboLab fallback lighting even when the scene has lights.")
parser.add_argument("--output-folder-name", type=str, default=None, help="Folder name under output/run_abs_ik_demo.")

args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
args_cli.enable_cameras = True
args_cli.save_videos = args_cli.video_mode != "none"
app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import robolab.constants  # noqa
from episodes import _action_term_slices  # noqa
from isaaclab.utils import math as math_utils  # noqa
from robolab.constants import PACKAGE_DIR, TASK_DIR, get_timestamp, set_output_dir  # noqa
from robolab.core.environments.factory import auto_discover_and_create_cfgs, get_envs  # noqa
from robolab.core.environments.runtime import create_env, end_episode  # noqa
from robolab.core.observations.observation_utils import generate_image_obs_from_cameras, generate_obs_cfg, unpack_image_obs, unpack_viewport_cams  # noqa
from robolab.core.utils.video_utils import VideoWriter  # noqa
from robolab.registrations.droid.camera_presets import WRIST_LEFT  # noqa
from robolab.registrations.example.full_scene_auto_env_registration import auto_register_full_scene_envs  # noqa
from robolab.robots.action_schema import RobotActionSchema  # noqa
from robolab.robots.droid import DROID_ABSIK_SCHEMA, DroidCfg, DroidIKActionCfg, ProprioceptionObservationCfg, WristCameraCfg, contact_gripper  # noqa
from robolab.variations.backgrounds import HomeOfficeBackgroundCfg  # noqa
from robolab.variations.camera import EgocentricMirroredCameraCfg  # noqa
from robolab.variations.lighting import SphereLightCfg  # noqa

robolab.constants.VERBOSE = False
robolab.constants.RECORD_IMAGE_DATA = False


@dataclass(frozen=True)
class MotionCase:
    label: str
    arm_terms: tuple[str, ...] = ()
    position_offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_axis: int | None = None
    rotation_rad: float = 0.0
    base_term: str | None = None
    base_dof_idx: int | None = None
    base_command: float = 0.0
    lift_term: str | None = None
    lift_offset: float = 0.0


def register_abs_ik_envs(task=None):
    ImageObsCfg = generate_image_obs_from_cameras(WRIST_LEFT)
    ViewportCameraCfg = generate_image_obs_from_cameras([EgocentricMirroredCameraCfg])
    ObservationCfg = generate_obs_cfg({
        "image_obs": ImageObsCfg(),
        "proprio_obs": ProprioceptionObservationCfg(),
        "viewport_cam": ViewportCameraCfg(),
    })
    scene_cameras = [camera for camera in WRIST_LEFT if camera is not WristCameraCfg]
    generated = auto_discover_and_create_cfgs(
        task_dir=TASK_DIR,
        task_subdirs=["benchmark"],
        tasks=task,
        pattern="*.py",
        env_prefix="",
        env_postfix="AbsIK",
        observations_cfg=ObservationCfg(),
        actions_cfg=DroidIKActionCfg(),
        robot_cfg=DroidCfg,
        camera_cfg=[*scene_cameras, EgocentricMirroredCameraCfg],
        lighting_cfg=SphereLightCfg,
        background_cfg=HomeOfficeBackgroundCfg,
        contact_gripper=contact_gripper,
        dt=1 / (60 * 2),
        render_interval=8,
        decimation=8,
        seed=1,
    )
    for env_cfg in generated.values():
        env_cfg.robot_action_schema = DROID_ABSIK_SCHEMA


def _euler_xyz_from_quat(quat: torch.Tensor) -> torch.Tensor:
    q_w, q_x, q_y, q_z = quat.unbind(-1)
    sin_roll = 2.0 * (q_w * q_x + q_y * q_z)
    cos_roll = 1.0 - 2.0 * (q_x * q_x + q_y * q_y)
    roll = torch.atan2(sin_roll, cos_roll)
    sin_pitch = 2.0 * (q_w * q_y - q_z * q_x)
    pitch = torch.where(
        torch.abs(sin_pitch) >= 1.0,
        torch.sign(sin_pitch) * torch.tensor(torch.pi / 2.0, device=quat.device, dtype=quat.dtype),
        torch.asin(sin_pitch),
    )
    sin_yaw = 2.0 * (q_w * q_z + q_x * q_y)
    cos_yaw = 1.0 - 2.0 * (q_y * q_y + q_z * q_z)
    yaw = torch.atan2(sin_yaw, cos_yaw)
    return torch.stack((roll, pitch, yaw), dim=-1)


def _schema_from_env(env, env_cfg) -> RobotActionSchema:
    schema = getattr(env_cfg, "robot_action_schema", None)
    if schema is not None:
        return schema
    active_terms = set(env.action_manager.active_terms)
    if {"arm_action", "finger_joint"}.issubset(active_terms):
        return DROID_ABSIK_SCHEMA
    raise ValueError(
        "No robot_action_schema found on env_cfg and the action terms are not a known fallback. "
        f"Active action terms: {env.action_manager.active_terms}"
    )


def _motion_targets(schema: RobotActionSchema, selector: str) -> tuple[tuple[str, ...], bool]:
    selector = selector.lower()
    is_mobile_dual_arm = schema.has_base and len(schema.arms) > 1
    if not is_mobile_dual_arm:
        if selector != "default":
            raise ValueError(
                f"--arm={selector} is only valid for mobile dual-arm robots. "
                f"Robot '{schema.robot_name}' should use --arm default."
            )
        return (schema.default_arm,), False
    if selector == "default":
        return (schema.default_arm,), False
    if selector in ("left", "right"):
        if selector not in schema.arms:
            raise ValueError(f"Robot '{schema.robot_name}' does not expose arm '{selector}'. Available arms: {schema.arms}")
        return (selector,), False
    if selector == "both":
        return schema.arms, False
    if selector == "base":
        return (), True
    if selector == "all":
        return schema.arms, True
    raise ValueError(f"Unsupported --arm selector: {selector}")


def _require_term(term_slices: dict[str, slice], term_name: str, purpose: str) -> slice:
    if term_name not in term_slices:
        raise ValueError(f"Action term '{term_name}' for {purpose} is not active. Active terms: {list(term_slices)}")
    return term_slices[term_name]


def _make_motion_cases(schema, term_slices, *, arm_selector, include_lift, lift_delta, pos_delta, rot_rad):
    if schema.mode != "absolute_ik":
        raise ValueError(f"run_abs_ik_demo requires absolute_ik mode, got {schema.mode} for {schema.robot_name}.")
    cases = []
    selected_arms, include_base = _motion_targets(schema, arm_selector)
    if selected_arms:
        arm_terms = tuple(schema.arm_term(arm) for arm in selected_arms)
        for term_name in arm_terms:
            term_slice = _require_term(term_slices, term_name, "arm absolute IK")
            if term_slice.stop - term_slice.start != 7:
                raise ValueError(f"Arm term '{term_name}' must expose 7 absolute pose values, got {term_slice.stop - term_slice.start}.")
        label = "+".join(selected_arms)
        cases.append(MotionCase(f"{label}:hold", arm_terms=arm_terms))
        axis_names = ("x", "y", "z")
        for axis_idx, axis_name in enumerate(axis_names):
            for direction in (1.0, -1.0):
                offset = [0.0, 0.0, 0.0]
                offset[axis_idx] = direction * pos_delta
                sign = "+" if direction > 0 else "-"
                cases.append(MotionCase(f"{label}:{sign}{axis_name}", arm_terms=arm_terms, position_offset=tuple(offset)))
        for axis_idx, axis_name in enumerate(("roll", "pitch", "yaw")):
            for direction in (1.0, -1.0):
                sign = "+" if direction > 0 else "-"
                cases.append(MotionCase(
                    f"{label}:{sign}{axis_name}",
                    arm_terms=arm_terms,
                    rotation_axis=axis_idx,
                    rotation_rad=direction * rot_rad,
                ))
    if include_base:
        if not schema.base_term or not schema.has_base:
            raise ValueError(f"Robot '{schema.robot_name}' has no mobile base action term.")
        base_slice = _require_term(term_slices, schema.base_term, "base x/y/yaw")
        if base_slice.stop - base_slice.start != 3:
            raise ValueError(f"Base term '{schema.base_term}' must expose exactly 3 DOFs.")
        for name, dof_idx, magnitude in (("base_x", 0, BASE_TRANSLATION_DELTA), ("base_y", 1, BASE_TRANSLATION_DELTA), ("base_yaw", 2, BASE_YAW_DELTA)):
            cases.append(MotionCase(f"{name}:+", base_term=schema.base_term, base_dof_idx=dof_idx, base_command=magnitude))
            cases.append(MotionCase(f"{name}:-", base_term=schema.base_term, base_dof_idx=dof_idx, base_command=-magnitude))
    if include_lift and schema.lift_term:
        lift_slice = _require_term(term_slices, schema.lift_term, "lift")
        if lift_slice.stop - lift_slice.start < 1:
            raise ValueError(f"Lift term '{schema.lift_term}' has no controllable DOF.")
        cases.append(MotionCase("lift:+", lift_term=schema.lift_term, lift_offset=lift_delta))
        cases.append(MotionCase("lift:-", lift_term=schema.lift_term, lift_offset=-lift_delta))
    elif include_lift:
        print(f"[AbsIKDemo] Robot '{schema.robot_name}' has no lift term; ignoring --include-lift.")
    return cases


class RobotStateCsvLogger:
    def __init__(self, env, schema: RobotActionSchema, output_dir: str, instruction_name: str):
        self._env = env
        self._robot = env.scene["robot"]
        self._handles = []
        self._writers = []
        self.paths = []
        self._pose_groups = self._resolve_pose_groups(schema)
        self._joint_groups = self._resolve_joint_groups(schema)
        if not self._pose_groups and not self._joint_groups:
            return
        header = ["step", "time_s", "phase", *[name for name, _ in self._pose_groups], *[name for name, _ in self._joint_groups]]
        for env_id in range(env.num_envs):
            suffix = f"_env{env_id}" if env.num_envs > 1 else ""
            path = os.path.join(output_dir, f"{instruction_name}{suffix}_robot_states.csv")
            handle = open(path, "w", newline="", buffering=1)
            writer = csv.writer(handle)
            writer.writerow(header)
            self._handles.append(handle)
            self._writers.append(writer)
            self.paths.append(path)

    def _resolve_joint_groups(self, schema):
        name_to_idx = {name: idx for idx, name in enumerate(self._robot.data.joint_names)}
        groups = []
        missing = []
        for group_name, joint_names in schema.joint_state_groups:
            joint_ids = []
            for joint_name in joint_names:
                if joint_name not in name_to_idx:
                    missing.append(joint_name)
                else:
                    joint_ids.append(name_to_idx[joint_name])
            groups.append((group_name, joint_ids))
        if missing:
            raise ValueError(f"Robot state logger could not find joints on '{schema.robot_name}': {missing}")
        return groups

    def _resolve_pose_groups(self, schema):
        groups = []
        body_names = list(self._robot.data.body_names)
        for group_name, source_type, body_name in schema.pose_state_groups:
            if source_type == "root":
                groups.append((group_name, None))
            elif source_type == "body":
                body_idx = body_names.index(body_name) if body_name in body_names else next((i for i, name in enumerate(body_names) if body_name in name), None)
                if body_idx is None:
                    raise ValueError(f"Robot state logger could not find body '{body_name}' on '{schema.robot_name}'.")
                groups.append((group_name, body_idx))
            else:
                raise ValueError(f"Unsupported pose source '{source_type}'.")
        return groups

    @staticmethod
    def _format(values):
        return "(" + ", ".join(f"{float(value):.4f}" for value in values.tolist()) + ")"

    def _pose_values(self, env_id, body_idx):
        if body_idx is None:
            pos = self._robot.data.root_pos_w[env_id] - self._env.scene.env_origins[env_id]
            quat = self._robot.data.root_quat_w[env_id]
        else:
            pos = self._robot.data.body_pos_w[env_id, body_idx] - self._env.scene.env_origins[env_id]
            quat = self._robot.data.body_quat_w[env_id, body_idx]
        return torch.cat((pos, _euler_xyz_from_quat(quat.unsqueeze(0))[0])).detach().cpu()

    def write(self, step, phase):
        if not self._writers:
            return
        joint_pos = self._robot.data.joint_pos.detach().cpu()
        step_dt = getattr(self._env, "step_dt", None)
        if step_dt is None:
            cfg = self._env.cfg
            step_dt = cfg.decimation * cfg.sim.dt
        for env_id, writer in enumerate(self._writers):
            poses = [self._format(self._pose_values(env_id, body_idx)) for _, body_idx in self._pose_groups]
            joints = [self._format(joint_pos[env_id, ids]) for _, ids in self._joint_groups]
            writer.writerow([step, f"{step * float(step_dt):.3f}", phase, *poses, *joints])

    def close(self):
        for handle in self._handles:
            handle.close()


def _make_hold_action(env, schema, term_slices):
    action = torch.zeros(env.num_envs, env.action_manager.total_action_dim, device=env.device)
    robot = env.scene["robot"]
    for term_name in env.action_manager.active_terms:
        term = env.action_manager.get_term(term_name)
        if term.__class__.__name__ != "JointPositionAction":
            continue
        joint_ids = getattr(term, "_joint_ids", None)
        if joint_ids is None:
            continue
        term_slice = term_slices[term_name]
        if term_slice.stop - term_slice.start == len(joint_ids):
            action[:, term_slice] = robot.data.joint_pos[:, joint_ids]
    for arm in schema.arms:
        term_name = schema.arm_term(arm)
        if term_name not in term_slices:
            continue
        term = env.action_manager.get_term(term_name)
        pos_b, quat_b = term._compute_frame_pose()
        action[:, term_slices[term_name]] = torch.cat((pos_b, quat_b), dim=-1)
    return action


def _capture_arm_poses(env, schema):
    poses = {}
    for arm in schema.arms:
        term_name = schema.arm_term(arm)
        if term_name not in env.action_manager.active_terms:
            continue
        term = env.action_manager.get_term(term_name)
        pos_b, quat_b = term._compute_frame_pose()
        poses[term_name] = (pos_b.detach().clone(), quat_b.detach().clone())
    return poses


def _quat_about_axis(num_envs, axis_idx, angle, device):
    quat = torch.zeros(num_envs, 4, device=device)
    quat[:, 0] = math.cos(angle / 2.0)
    quat[:, 1 + axis_idx] = math.sin(angle / 2.0)
    return quat


def _apply_case(action, case, baselines, env, term_slices):
    targets = {}
    offset = torch.tensor(case.position_offset, device=env.device).unsqueeze(0)
    for term_name in case.arm_terms:
        base_pos, base_quat = baselines[term_name]
        target_pos = base_pos + offset
        target_quat = base_quat
        if case.rotation_axis is not None:
            delta_quat = _quat_about_axis(env.num_envs, case.rotation_axis, case.rotation_rad, env.device)
            target_quat = math_utils.quat_mul(delta_quat, base_quat)
        action[:, term_slices[term_name]] = torch.cat((target_pos, target_quat), dim=-1)
        targets[term_name] = (target_pos, target_quat)
    if case.base_term is not None:
        action[:, term_slices[case.base_term].start + case.base_dof_idx] = case.base_command
    if case.lift_term is not None:
        term = env.action_manager.get_term(case.lift_term)
        joint_ids = term._joint_ids
        target = env.scene["robot"].data.default_joint_pos[:, joint_ids] + case.lift_offset
        limits = env.scene["robot"].data.soft_joint_pos_limits[:, joint_ids]
        target = torch.clamp(target, min=limits[..., 0], max=limits[..., 1])
        action[:, term_slices[case.lift_term]] = target
    return targets


def _measure_targets(env, targets, pos_tol, rot_tol):
    results = []
    for term_name, (target_pos, target_quat) in targets.items():
        term = env.action_manager.get_term(term_name)
        actual_pos, actual_quat = term._compute_frame_pose()
        pos_error = torch.linalg.vector_norm(actual_pos - target_pos, dim=-1)
        rot_error = math_utils.quat_error_magnitude(actual_quat, target_quat)
        max_pos = float(pos_error.max().item())
        max_rot = float(rot_error.max().item())
        results.append((term_name, max_pos, max_rot, max_pos <= pos_tol and max_rot <= rot_tol))
    return results


def run_abs_ik_tests(env, env_cfg=None, *, save_videos=True, video_mode="all", headless=False,
                     hold_steps=30, pos_delta=0.05, rot_deg=20.0, pos_tol_mm=5.0,
                     rot_tol_deg=2.0, arm="default", include_lift=False, lift_delta=0.05):
    obs, _ = env.reset()
    instruction = getattr(env_cfg, "instruction", None) or "abs_ik_demo"
    if isinstance(instruction, dict):
        instruction = instruction.get("default", "abs_ik_demo")
    cleaned_instruction = re.sub(r"[^\w\s]", "", instruction).replace(" ", "_")
    video_fps = 1 / (env_cfg.sim.render_interval * env_cfg.sim.dt) if env_cfg is not None else 15
    save_sensor = save_videos and video_mode in ("all", "sensor")
    save_viewport = save_videos and video_mode in ("all", "viewport")
    sensor_writers = []
    viewport_writers = []
    if save_videos:
        for env_id in range(env.num_envs):
            suffix = f"_env{env_id}" if env.num_envs > 1 else ""
            if save_sensor:
                sensor_writers.append(VideoWriter(os.path.join(robolab.constants.get_output_dir(), f"{cleaned_instruction}{suffix}.mp4"), video_fps))
            if save_viewport:
                viewport_writers.append(VideoWriter(os.path.join(robolab.constants.get_output_dir(), f"{cleaned_instruction}{suffix}_viewport.mp4"), video_fps))

    schema = _schema_from_env(env, env_cfg)
    term_slices = _action_term_slices(env.action_manager)
    cases = _make_motion_cases(
        schema,
        term_slices,
        arm_selector=arm,
        include_lift=include_lift,
        lift_delta=lift_delta,
        pos_delta=pos_delta,
        rot_rad=math.radians(rot_deg),
    )
    if not cases:
        raise ValueError("No absolute IK cases were generated. Check --arm and --include-lift.")
    hold_action = _make_hold_action(env, schema, term_slices)
    baselines = _capture_arm_poses(env, schema)
    state_logger = RobotStateCsvLogger(env, schema, robolab.constants.get_output_dir(), cleaned_instruction)
    pos_tol = pos_tol_mm / 1000.0
    rot_tol = math.radians(rot_tol_deg)
    passed = failed = skipped = global_step = 0

    print(f"[AbsIKDemo] robot={schema.robot_name} mode={schema.mode} arms={schema.arms} default_arm={schema.default_arm} has_base={schema.has_base}")
    print(f"[AbsIKDemo] Active action terms: {env.action_manager.active_terms}")
    print(f"[AbsIKDemo] Motion cases: {[case.label for case in cases]}")
    if state_logger.paths:
        print(f"[AbsIKDemo] Robot states: {state_logger.paths}")

    try:
        for case in cases:
            print(f"\n=== TEST: {case.label} ===")
            action = hold_action.clone()
            targets = _apply_case(action, case, baselines, env, term_slices)
            interrupted = False
            for _ in tqdm(range(hold_steps), desc=case.label):
                if not targets:
                    action = _make_hold_action(env, schema, term_slices)
                    _apply_case(action, case, baselines, env, term_slices)
                obs, _, term, trunc, _ = env.step(action)
                state_logger.write(global_step, case.label)
                global_step += 1
                for env_id in range(env.num_envs):
                    if save_sensor:
                        frame = unpack_image_obs(obs, scale=0.5, env_id=env_id).get("combined_image")
                        if frame is not None:
                            sensor_writers[env_id].write(frame)
                    if save_viewport:
                        frame = unpack_viewport_cams(obs, env_id=env_id).get("combined_image")
                        if frame is not None:
                            viewport_writers[env_id].write(frame)
                if not headless:
                    frame = unpack_image_obs(obs).get("combined_image")
                    if frame is not None:
                        cv2.imshow("camera", cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))
                        cv2.waitKey(1)
                if torch.as_tensor(term).any() or torch.as_tensor(trunc).any():
                    print("  episode terminated/truncated; resetting")
                    obs, _ = env.reset()
                    hold_action = _make_hold_action(env, schema, term_slices)
                    baselines = _capture_arm_poses(env, schema)
                    interrupted = True
                    break
            if interrupted:
                skipped += 1
                print("  result: SKIPPED")
                continue
            if targets:
                results = _measure_targets(env, targets, pos_tol, rot_tol)
                case_ok = all(result[3] for result in results)
                for term_name, pos_error, rot_error, result_ok in results:
                    print(
                        f"  {term_name}: pos_err={pos_error * 1000:7.2f} mm "
                        f"rot_err={math.degrees(rot_error):7.2f} deg "
                        f"[{'PASS' if result_ok else 'FAIL'}]"
                    )
                passed += int(case_ok)
                failed += int(not case_ok)
                print(f"  result: {'PASS' if case_ok else 'FAIL'}")
            else:
                print("  result: COMPLETED")
        print(f"\n=== SUMMARY: {passed} pass / {failed} fail / {skipped} skipped ===")
    finally:
        state_logger.close()
        for writer in sensor_writers + viewport_writers:
            try:
                writer.release()
            except Exception:
                pass


def main():
    run_folder = args_cli.output_folder_name or get_timestamp()
    output_dir = os.path.join(PACKAGE_DIR, "output", "run_abs_ik_demo", run_folder)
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
        register_abs_ik_envs(args_cli.task)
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
    print(f"Running absolute IK demo on {len(task_envs)} environments: {task_envs}")
    for task_env in task_envs:
        scene_output_dir = os.path.join(output_dir, task_env)
        os.makedirs(scene_output_dir, exist_ok=True)
        set_output_dir(scene_output_dir)
        env, env_cfg = create_env(task_env, device=args_cli.device, num_envs=args_cli.num_envs, use_fabric=True)
        try:
            print(f"Running {task_env}: '{env_cfg.instruction}'")
            run_abs_ik_tests(
                env,
                env_cfg,
                save_videos=args_cli.save_videos,
                video_mode=args_cli.video_mode,
                headless=args_cli.headless,
                hold_steps=args_cli.hold_steps,
                pos_delta=args_cli.pos_delta,
                rot_deg=args_cli.rot_deg,
                pos_tol_mm=args_cli.pos_tol_mm,
                rot_tol_deg=args_cli.rot_tol_deg,
                arm=args_cli.arm,
                include_lift=args_cli.include_lift,
                lift_delta=args_cli.lift_delta,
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
