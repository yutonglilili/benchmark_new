# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

# isort: skip_file
"""
Run a relative-IK motion sweep against registered tasks.

The action sequence is generated procedurally: each end-effector DOF is moved
positive, then negative, by a small relative delta. This is useful for checking
the relative IK action path on a task/scene without replaying recorded data.

Usage:
    $ python examples/run_rel_ik_demo.py
    $ python examples/run_rel_ik_demo.py --task KitchenOrangePlateTask
    $ python examples/run_rel_ik_demo.py --task-file robolab/lyt_tasks/test_tasks/kitchen_orange_plate.py

Output:
    Per-env videos saved to output/run_rel_ik_demo/<timestamp>/<task_env>/<instruction>[_envN][_viewport].mp4
    fps follows env_cfg.sim render rate.
"""

import argparse
import csv
from dataclasses import dataclass
import cv2  # Must import before isaaclab. Do not remove.
import os
import re
import sys
import traceback

import torch
from isaaclab.app import AppLauncher
from tqdm import tqdm

# =========================
# 运动幅度配置
# =========================
# 手臂末端在 x/y/z 方向每个仿真 step 的相对位移，单位：米。
ARM_TRANSLATION_DELTA = 0.01
# 手臂末端 roll/pitch/yaw 每个仿真 step 的相对旋转量，单位通常按 IsaacLab RelIK 的旋转命令解释为弧度。
ARM_ROTATION_DELTA = 0.01
# 移动底盘在 x/y 方向的速度命令幅度，单位：米/秒。只有机器人 schema 声明 has_base=True 时会自动使用。
BASE_TRANSLATION_DELTA = 0.1
# 移动底盘 yaw 方向的角速度命令幅度，单位：弧度/秒。只有机器人 schema 声明 has_base=True 时会自动使用。
BASE_YAW_DELTA = 0.9
# 每个运动方向持续多少个 env step；每个 phase 会先正向跑 PHASE_STEPS，再反向跑 PHASE_STEPS。
PHASE_STEPS = 30

parser = argparse.ArgumentParser(description="Run relative IK motion sweep on registered task(s).")
parser.add_argument("--num_envs", type=int, default=1, help="Number of environments to spawn.")
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task", nargs="+", default=None,
                    help="List of tasks to run on (default: BananaInBowlTask).")
parser.add_argument("--task-file", nargs="+", default=None,
                    help="Path(s) to task .py file(s) to register and run directly.")
parser.add_argument("--tag", nargs="+", default=None,
                    help="List of tags of tasks to run on.")
parser.add_argument("--num-steps", "--num_steps", type=int, default=None,
                    help="Number of steps per episode. Defaults to one full motion cycle for the selected robot/action schema.")
parser.add_argument("--arm", type=str, default="default", choices=["default", "left", "right", "both", "base", "all"],
                    help="Motion target. default: fixed single-arm tasks move the only arm; mobile dual-arm tasks move the left arm. Mobile dual-arm choices: left, right, both, base, all.")
parser.add_argument("--include-lift", action="store_true",
                    help="Also sweep a lift action term when the robot action schema exposes one.")
parser.add_argument("--lift-delta", "--lift_delta", type=float, default=0.005,
                    help="Lift joint-position delta when --include-lift is set.")
parser.add_argument("--video-mode", "--video_mode", type=str, default="all",
                    choices=["all", "viewport", "sensor", "none"],
                    help="Which videos to save: 'all' (sensor + viewport), 'viewport' only, "
                         "'sensor' only, or 'none' (default: all)")
parser.add_argument("--add-background", action="store_true",
                    help="For --task-file full-scene registration, also add the default background dome.")
parser.add_argument("--force-light", action="store_true",
                    help="For --task-file full-scene registration, add RoboLab fallback light even if the USD has lights.")
parser.add_argument("--output-folder-name", type=str, default=None,
                    help="Folder name under output/run_rel_ik_demo; defaults to a timestamp.")

args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
args_cli.enable_cameras = True
args_cli.save_videos = args_cli.video_mode != "none"
app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import robolab.constants  # noqa
from episodes import _action_term_slices  # noqa
from robolab.constants import PACKAGE_DIR, TASK_DIR, get_timestamp, set_output_dir  # noqa
from robolab.core.environments.factory import auto_discover_and_create_cfgs, get_envs  # noqa
from robolab.core.environments.runtime import create_env, end_episode  # noqa
from robolab.core.observations.observation_utils import generate_image_obs_from_cameras, generate_obs_cfg, unpack_image_obs, unpack_viewport_cams  # noqa
from robolab.core.utils.video_utils import VideoWriter  # noqa
from robolab.registrations.droid.camera_presets import WRIST_LEFT  # noqa
from robolab.registrations.example.full_scene_auto_env_registration import auto_register_full_scene_envs  # noqa
from robolab.robots.action_schema import RobotActionSchema  # noqa
from robolab.robots.droid import DROID_RELIK_SCHEMA, DroidCfg, DroidRelIKActionCfg, ProprioceptionObservationCfg, WristCameraCfg, contact_gripper  # noqa
from robolab.variations.backgrounds import HomeOfficeBackgroundCfg  # noqa
from robolab.variations.camera import EgocentricMirroredCameraCfg  # noqa
from robolab.variations.lighting import SphereLightCfg  # noqa

robolab.constants.VERBOSE = False
robolab.constants.RECORD_IMAGE_DATA = False


def register_rel_ik_envs(task=None):
    ImageObsCfg = generate_image_obs_from_cameras(WRIST_LEFT)
    ViewportCameraCfg = generate_image_obs_from_cameras([EgocentricMirroredCameraCfg])
    ObservationCfg = generate_obs_cfg({
        "image_obs": ImageObsCfg(),
        "proprio_obs": ProprioceptionObservationCfg(),
        "viewport_cam": ViewportCameraCfg(),
    })
    scene_cameras = [c for c in WRIST_LEFT if c is not WristCameraCfg]
    generated = auto_discover_and_create_cfgs(
        task_dir=TASK_DIR,
        task_subdirs=["benchmark"],
        tasks=task,
        pattern="*.py",
        env_prefix="",
        env_postfix="RelIK",
        observations_cfg=ObservationCfg(),
        actions_cfg=DroidRelIKActionCfg(),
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
        env_cfg.robot_action_schema = DROID_RELIK_SCHEMA


@dataclass(frozen=True)
class MotionPhase:
    label: str
    term_names: tuple[str, ...]
    dof_idx: int
    delta: float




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
        return DROID_RELIK_SCHEMA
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


def _make_motion_phases(
    schema: RobotActionSchema,
    term_slices: dict[str, slice],
    *,
    arm_selector: str,
    include_lift: bool,
    lift_delta: float,
) -> list[MotionPhase]:
    phases: list[MotionPhase] = []
    arm_dof_names = ["x", "y", "z", "roll", "pitch", "yaw"]
    arm_deltas = [ARM_TRANSLATION_DELTA] * 3 + [ARM_ROTATION_DELTA] * 3
    selected_arms, include_base = _motion_targets(schema, arm_selector)

    if schema.mode != "relative_ik":
        raise ValueError(f"run_rel_ik_demo requires relative_ik action mode, got {schema.mode} for {schema.robot_name}.")

    if selected_arms:
        arm_terms = tuple(schema.arm_term(arm) for arm in selected_arms)
        for term_name in arm_terms:
            arm_slice = _require_term(term_slices, term_name, "arm relative IK")
            if arm_slice.stop - arm_slice.start < len(arm_dof_names):
                raise ValueError(f"Arm term '{term_name}' must expose at least 6 relative-IK DOFs, got {arm_slice.stop - arm_slice.start}.")
        arm_label = "+".join(selected_arms)
        for dof_idx, (dof_name, dof_delta) in enumerate(zip(arm_dof_names, arm_deltas)):
            phases.append(MotionPhase(f"{arm_label}:{dof_name}", arm_terms, dof_idx, dof_delta))

    if include_base:
        if not schema.base_term or not schema.has_base:
            raise ValueError(f"Robot '{schema.robot_name}' has no mobile base action term.")
        base_slice = _require_term(term_slices, schema.base_term, "base x/y/yaw")
        if base_slice.stop - base_slice.start != 3:
            raise ValueError(f"Base term '{schema.base_term}' must expose exactly 3 DOFs, got {base_slice.stop - base_slice.start}.")
        for dof_name, dof_idx in (("base_x", 0), ("base_y", 1), ("base_yaw", 2)):
            phases.append(MotionPhase(dof_name, (schema.base_term,), dof_idx, BASE_YAW_DELTA if dof_idx == 2 else BASE_TRANSLATION_DELTA))

    if include_lift and schema.lift_term:
        lift_slice = _require_term(term_slices, schema.lift_term, "lift")
        if lift_slice.stop - lift_slice.start < 1:
            raise ValueError(f"Lift term '{schema.lift_term}' has no controllable DOF.")
        phases.append(MotionPhase("lift", (schema.lift_term,), 0, lift_delta))
    elif include_lift:
        print(f"[RelIKDemo] Robot '{schema.robot_name}' has no lift term; ignoring --include-lift.")

    return phases


class RobotStateCsvLogger:
    def __init__(self, env, schema: RobotActionSchema, output_dir: str, instruction_name: str):
        self._env = env
        self._robot = env.scene["robot"]
        self._handles = []
        self._writers = []
        self._joint_groups = []
        self._pose_groups = []
        self.paths = []

        self._pose_groups = self._resolve_pose_groups(schema)
        self._joint_groups = self._resolve_joint_groups(schema)
        if not self._pose_groups and not self._joint_groups:
            return

        header = [
            "step",
            "time_s",
            "phase",
            *[group_name for group_name, _ in self._pose_groups],
            *[group_name for group_name, _ in self._joint_groups],
        ]
        for env_id in range(env.num_envs):
            suffix = f"_env{env_id}" if env.num_envs > 1 else ""
            path = os.path.join(output_dir, f"{instruction_name}{suffix}_robot_states.csv")
            handle = open(path, "w", newline="", buffering=1)
            writer = csv.writer(handle)
            writer.writerow(header)
            self._handles.append(handle)
            self._writers.append(writer)
            self.paths.append(path)

    def _resolve_joint_groups(self, schema: RobotActionSchema) -> list[tuple[str, list[int]]]:
        if not schema.joint_state_groups:
            return []
        name_to_idx = {name: idx for idx, name in enumerate(self._robot.data.joint_names)}
        groups = []
        missing = []
        for group_name, joint_names in schema.joint_state_groups:
            joint_ids = []
            for joint_name in joint_names:
                if joint_name not in name_to_idx:
                    missing.append(joint_name)
                    continue
                joint_ids.append(name_to_idx[joint_name])
            groups.append((group_name, joint_ids))
        if missing:
            raise ValueError(f"Robot state logger could not find joints on robot '{schema.robot_name}': {missing}")
        return groups

    def _resolve_pose_groups(self, schema: RobotActionSchema) -> list[tuple[str, int | None]]:
        groups = []
        missing = []
        body_names = list(self._robot.data.body_names)
        for group_name, source_type, body_name in schema.pose_state_groups:
            if source_type == "root":
                groups.append((group_name, None))
                continue
            if source_type != "body":
                raise ValueError(f"Unsupported pose state source '{source_type}' for group '{group_name}'.")
            body_idx = self._find_body_index(body_names, body_name)
            if body_idx is None:
                missing.append(body_name)
                continue
            groups.append((group_name, body_idx))
        if missing:
            raise ValueError(f"Robot state logger could not find bodies on robot '{schema.robot_name}': {missing}")
        return groups

    @staticmethod
    def _find_body_index(body_names: list[str], body_name: str) -> int | None:
        if body_name in body_names:
            return body_names.index(body_name)
        for idx, candidate in enumerate(body_names):
            if body_name in candidate:
                return idx
        return None

    @staticmethod
    def _format_group(values: torch.Tensor) -> str:
        return "(" + ", ".join(f"{float(value):.4f}" for value in values.tolist()) + ")"

    def _pose_values(self, env_id: int, body_idx: int | None) -> torch.Tensor:
        if body_idx is None:
            pos = self._robot.data.root_pos_w[env_id] - self._env.scene.env_origins[env_id]
            quat = self._robot.data.root_quat_w[env_id]
        else:
            pos = self._robot.data.body_pos_w[env_id, body_idx] - self._env.scene.env_origins[env_id]
            quat = self._robot.data.body_quat_w[env_id, body_idx]
        rpy = _euler_xyz_from_quat(quat.unsqueeze(0))[0]
        return torch.cat((pos, rpy), dim=0).detach().cpu()

    def write(self, step: int, phase: str) -> None:
        if not self._writers:
            return
        joint_pos = self._robot.data.joint_pos.detach().cpu()
        step_dt = getattr(self._env, "step_dt", None)
        if step_dt is None:
            cfg = getattr(self._env, "cfg", None)
            sim_cfg = getattr(cfg, "sim", None)
            step_dt = getattr(cfg, "decimation", 1) * getattr(sim_cfg, "dt", 0.0)
        time_s = step * float(step_dt)
        for env_id, writer in enumerate(self._writers):
            pose_values = [self._format_group(self._pose_values(env_id, body_idx)) for _, body_idx in self._pose_groups]
            joint_values = [self._format_group(joint_pos[env_id, joint_ids]) for _, joint_ids in self._joint_groups]
            writer.writerow([step, f"{time_s:.3f}", phase, *pose_values, *joint_values])

    def close(self) -> None:
        for handle in self._handles:
            handle.close()


def _make_hold_action(env) -> torch.Tensor:
    hold_action = torch.zeros(env.num_envs, env.action_manager.total_action_dim, device=env.device)
    term_slices = _action_term_slices(env.action_manager)
    robot = env.scene["robot"]
    for term_name in env.action_manager.active_terms:
        term = env.action_manager.get_term(term_name)
        if term.__class__.__name__ != "JointPositionAction":
            continue
        joint_ids = getattr(term, "_joint_ids", None)
        if joint_ids is None:
            continue
        term_slice = term_slices[term_name]
        if term_slice.stop - term_slice.start != len(joint_ids):
            continue
        joint_pos = robot.data.joint_pos[:, joint_ids]
        if joint_pos.ndim == 1:
            joint_pos = joint_pos.unsqueeze(-1)
        hold_action[:, term_slice] = joint_pos
    return hold_action


def run_rel_ik_episode(env, env_cfg=None, *, save_videos=True, video_mode="all",
                       headless=False, num_steps=360, arm="default",
                       include_lift=False, lift_delta=0.005):
    obs, _ = env.reset()

    instruction = getattr(env_cfg, "instruction", None) or "rel_ik_demo"
    if isinstance(instruction, dict):
        instruction = instruction.get("default", "rel_ik_demo")
    cleaned_instruction = re.sub(r"[^\w\s]", "", instruction).replace(" ", "_")

    video_fps = 1 / (env_cfg.sim.render_interval * env_cfg.sim.dt) if env_cfg is not None else 15
    save_sensor = save_videos and video_mode in ("all", "sensor")
    save_viewport = save_videos and video_mode in ("all", "viewport")

    video_writers_obs = []
    video_writers_viewport = []
    if save_videos:
        for env_id in range(env.num_envs):
            suffix = f"_env{env_id}" if env.num_envs > 1 else ""
            if save_sensor:
                p = os.path.join(robolab.constants.get_output_dir(), f"{cleaned_instruction}{suffix}.mp4")
                video_writers_obs.append(VideoWriter(p, video_fps))
            if save_viewport:
                p = os.path.join(robolab.constants.get_output_dir(), f"{cleaned_instruction}{suffix}_viewport.mp4")
                video_writers_viewport.append(VideoWriter(p, video_fps))

    schema = _schema_from_env(env, env_cfg)
    term_slices = _action_term_slices(env.action_manager)
    phases = _make_motion_phases(
        schema,
        term_slices,
        arm_selector=arm,
        include_lift=include_lift,
        lift_delta=lift_delta,
    )
    if not phases:
        raise ValueError("No motion phases were generated. Check --arm and --include-lift.")

    steps_per_phase = 2 * PHASE_STEPS
    cycle_len = len(phases) * steps_per_phase
    if num_steps is None:
        num_steps = cycle_len
    hold_action = _make_hold_action(env)
    state_logger = RobotStateCsvLogger(env, schema, robolab.constants.get_output_dir(), cleaned_instruction)

    print(f"[RelIKDemo] robot={schema.robot_name}  mode={schema.mode}  arms={schema.arms}  default_arm={schema.default_arm}  has_base={schema.has_base}")
    print(f"[RelIKDemo] Active action terms: {env.action_manager.active_terms}")
    print(f"[RelIKDemo] Motion phases: {[phase.label for phase in phases]}")
    if state_logger.paths:
        print(f"[RelIKDemo] Robot states: {state_logger.paths}")
    try:
        for step in tqdm(range(num_steps)):
            cycle_step = step % cycle_len
            phase = phases[cycle_step // steps_per_phase]
            within_phase = cycle_step % steps_per_phase
            direction = 1 if within_phase < PHASE_STEPS else -1
            action = hold_action.clone()
            for term_name in phase.term_names:
                term_slice = term_slices[term_name]
                action[:, term_slice.start + phase.dof_idx] = direction * phase.delta
            obs, _, term, trunc, _ = env.step(action)

            state_logger.write(step, phase.label)

            if save_videos:
                for env_id in range(env.num_envs):
                    if save_sensor:
                        frame = unpack_image_obs(obs, scale=0.5, env_id=env_id).get("combined_image")
                        if frame is not None:
                            video_writers_obs[env_id].write(frame)
                    if save_viewport:
                        frame_vp = unpack_viewport_cams(obs, env_id=env_id).get("combined_image")
                        if frame_vp is not None:
                            video_writers_viewport[env_id].write(frame_vp)

            if not headless:
                viz = unpack_image_obs(obs).get("combined_image")
                if viz is not None:
                    cv2.imshow("camera", cv2.cvtColor(viz, cv2.COLOR_RGB2BGR))
                    cv2.waitKey(1)

            if torch.as_tensor(term).any() or torch.as_tensor(trunc).any():
                obs, _ = env.reset()
                hold_action = _make_hold_action(env)
    finally:
        state_logger.close()
        for vw in video_writers_obs + video_writers_viewport:
            try:
                vw.release()
            except Exception:
                pass


def main():
    run_folder = args_cli.output_folder_name or get_timestamp()
    output_dir = os.path.join(PACKAGE_DIR, "output", "run_rel_ik_demo", run_folder)
    os.makedirs(output_dir, exist_ok=True)

    if args_cli.task_file and args_cli.tag:
        raise ValueError("--task-file cannot be combined with --tag.")

    if args_cli.task_file:
        auto_register_full_scene_envs(
            task=args_cli.task_file,
            add_background=args_cli.add_background,
            force_light=args_cli.force_light,
            action_mode="relative_ik",
        )
    else:
        register_rel_ik_envs(args_cli.task)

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

    print(f"Running relative IK demo on {len(task_envs)} environments: {task_envs}")

    for task_env in task_envs:
        scene_output_dir = os.path.join(output_dir, task_env)
        os.makedirs(scene_output_dir, exist_ok=True)
        set_output_dir(scene_output_dir)

        env, env_cfg = create_env(
            task_env,
            device=args_cli.device,
            num_envs=args_cli.num_envs,
            use_fabric=True,
        )
        try:
            print(f"Running {task_env}: '{env_cfg.instruction}'")
            run_rel_ik_episode(
                env,
                env_cfg,
                save_videos=args_cli.save_videos,
                video_mode=args_cli.video_mode,
                headless=args_cli.headless,
                num_steps=args_cli.num_steps,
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
    except Exception as e:
        print(f"Terminated with error: {e}")
        traceback.print_exc()
        simulation_app.close()
        sys.exit(1)
