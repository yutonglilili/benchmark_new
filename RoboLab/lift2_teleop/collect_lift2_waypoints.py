# SPDX-License-Identifier: Apache-2.0

"""采集固定场景下的 Lift2 waypoint skill。

键盘操作（使用 ``--mode keyboard``）：

* 左臂末端：
  - ``W / S``：末端沿 +X / -X 移动。
  - ``A / D``：末端沿 +Y / -Y 移动。
  - ``E / Q``：末端沿 +Z / -Z 移动（升高 / 降低）。
  - ``Z / C``：末端绕 Y 轴正向 / 反向旋转。
  - ``X``：切换左夹爪闭合 / 张开（每按一次切换一次）。
* 右臂末端：
  - ``U / J``：末端沿 +X / -X 移动。
  - ``H / K``：末端沿 +Y / -Y 移动。
  - ``I / Y``：末端沿 +Z / -Z 移动（升高 / 降低）。
  - ``B / M``：末端绕 Y 轴正向 / 反向旋转。
  - ``N``：切换右夹爪闭合 / 张开（每按一次切换一次）。
* 速度：按住 ``Shift`` 再控制机械臂，平移和旋转速度变为 2 倍。
* 移动底盘（机器人自身坐标系）：
  - ``方向键上 / 下``：沿底盘 +X / -X 前进或后退。
  - ``方向键左 / 右``：沿底盘 +Y / -Y 横移。
  - ``[ / ]``：底盘左转 / 右转。
* 双臂升降平台 ``joint4``：
  - ``1 / 2 / 3``：移动到低 / 中 / 高三档；默认分别为
    ``0.10 / 0.28 / 0.46 m``，可用 ``--lift-heights LOW MID HIGH`` 修改。
* waypoint 与全局操作：
  - Quest ``X``：同时保存左右臂 TCP、夹爪、底盘和全部 joint pos/vel。
  - Quest ``A / B``：joint4 降低 / 抬高一档；到达最低 / 最高档后忽略。
  - Quest ``Y``：重置场景。
  - 键盘 ``P``：保存当前左臂 waypoint。
  - 键盘 ``O``：保存当前右臂 waypoint。
  - ``R``：重置场景（本地 OpenCV 键盘窗口）；浏览器端点击 ``Reset``。
  - ``Esc``：退出采集。

输入窗口必须保持焦点。本地控制时聚焦 ``Lift2 Waypoint Collector`` 窗口；
无显示器运行时添加 ``--stream --headless``，打开网页、点击 ``Connect`` 后
保持网页焦点。网页上的 ``Start``/``Stop``（以及键盘 Enter/Backspace）属于
通用 episode 录制界面，在本 waypoint 脚本中会被忽略；请使用 ``P``/``O``。
每次按下 ``P`` 或 ``O`` 后，脚本会立即把机械臂、夹爪、底盘和 joint4 的
当前状态写入 waypoint JSON，不需要另外执行保存。

This tool deliberately has a smaller scope than ``run_lift2_teleop.py``: it
controls one environment with the same IK settings as teleop and writes
waypoint JSON immediately when a waypoint key is pressed. It does not create
an HDF5 episode.
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback

try:
    import cv2
    import numpy as np
except ModuleNotFoundError:
    cv2 = None
    np = None

import torch
from isaaclab.app import AppLauncher

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(THIS_DIR)
if THIS_DIR not in sys.path:
    sys.path.insert(0, THIS_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

DEFAULT_TASK_FILE = os.path.join(
    PROJECT_ROOT,
    "robolab",
    "lyt_tasks",
    "test_tasks",
    "kitchen_pnp_lift2.py",
)

parser = argparse.ArgumentParser(description="Collect fixed-scene Lift2 TCP waypoint skills.")
parser.add_argument("--mode", choices=("quest", "keyboard"), default="quest", help="Input device. Default: quest.")
parser.add_argument(
    "--action-mode",
    choices=("relative_ik", "absolute_ik"),
    default="relative_ik",
    help="Arm control mode. Default matches run_lift2_teleop.py: relative_ik.",
)
parser.add_argument("--num_envs", type=int, default=1)
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task", nargs="+", default=None)
parser.add_argument("--task-file", nargs="+", default=None)
parser.add_argument("--tag", nargs="+", default=None)
parser.add_argument("--num-steps", type=int, default=0, help="0 means run until Esc or simulator exit.")
parser.add_argument("--move-step", type=float, default=0.03, help="Keyboard arm translation step; 3x the earlier default.")
parser.add_argument("--rot-step", type=float, default=0.15, help="Keyboard arm rotation step; 3x the earlier default.")
parser.add_argument("--quest-pos-scale", type=float, default=1.4)
parser.add_argument("--quest-stick-scale", type=float, default=1.0)
parser.add_argument("--quest-max-pos-step", type=float, default=0.40)
parser.add_argument("--quest-max-rot-step", type=float, default=2.00)
parser.add_argument("--quest-pos-alpha", type=float, default=1.0)
parser.add_argument("--quest-rot-alpha", type=float, default=0.9)
parser.add_argument("--base-linear-speed", type=float, default=0.75, help="Keyboard base XY speed in m/s.")
parser.add_argument("--base-yaw-speed", type=float, default=1.80, help="Keyboard base yaw speed in rad/s.")
parser.add_argument(
    "--lift-heights",
    type=float,
    nargs=3,
    default=(0.10, 0.28, 0.46),
    metavar=("LOW", "MID", "HIGH"),
    help="joint4 presets selected by keyboard 1/2/3 (default: 0.10 0.28 0.46 m).",
)
parser.add_argument("--waypoint-output", required=True, help="JSON file to create; it must not already exist.")
parser.add_argument("--waypoint-skill-id", required=True)
parser.add_argument("--waypoint-reference", required=True, help="Scene entity name used for relative poses.")
parser.add_argument("--waypoint-reference-prim", default=None, help="USD prim path when the reference is not a scene entity.")
parser.add_argument(
    "--waypoint-target-body",
    default=None,
    help="Moving scene entity or articulation body whose world pose is saved with every waypoint.",
)
parser.add_argument(
    "--waypoint-target-body-prim",
    default=None,
    help="USD prim path when the target body cannot be resolved by name.",
)
parser.add_argument("--waypoint-tcp-offset", type=float, nargs=3, default=(0.145, 0.0, 0.0), metavar=("X", "Y", "Z"))
parser.add_argument("--waypoint-max-steps", type=int, default=60)
parser.add_argument("--stream", action="store_true", help="Keyboard mode: also accept browser keyboard input.")
parser.add_argument("--host", default="0.0.0.0")
parser.add_argument("--ws-port", type=int, default=8765)
parser.add_argument("--http-port", type=int, default=8080)
parser.add_argument("--renderer", choices=("realtime", "pathtracing"), default="realtime")
parser.add_argument("--rendering-mode", choices=("performance", "balanced", "quality"), default=None)
parser.add_argument("--teleop-decimation", type=int, default=2)

args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
if args_cli.num_envs != 1:
    parser.error("Waypoint collection requires --num_envs 1.")
if args_cli.waypoint_target_body_prim is not None and args_cli.waypoint_target_body is None:
    parser.error("--waypoint-target-body-prim requires --waypoint-target-body.")
args_cli.enable_cameras = True

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import isaaclab.utils.math as math_utils  # noqa: E402
from input_state import EdgeTracker, TeleopInputState  # noqa: E402
from keyboard import Cv2KeyboardPoller, cv2_highgui_status  # noqa: E402
from lift2_mapper import Lift2TeleopMapper, action_term_slices  # noqa: E402
from stream_server import TeleopStreamServer  # noqa: E402
from waypoint_collector import WaypointCollector  # noqa: E402

from robolab.core.environments.factory import get_envs  # noqa: E402
from robolab.core.environments.runtime import create_env, end_episode  # noqa: E402
from robolab.core.observations.observation_utils import unpack_image_obs, unpack_viewport_cams  # noqa: E402
from robolab.core.task.task_utils import load_task_from_file  # noqa: E402
from robolab.registrations.example.full_scene_auto_env_registration import auto_register_full_scene_envs  # noqa: E402


class _NoOpRecorderManager:
    active_terms = ()

    def record_pre_step(self):
        pass

    def record_post_step(self):
        pass

    def record_pre_reset(self, env_ids=None):
        pass

    def record_post_reset(self, env_ids=None):
        pass

    def reset(self, env_ids=None):
        return {}

    def export_episodes(self, env_ids=None):
        return None

    def clear(self):
        pass


def _disable_builtin_recorder(env):
    env.recorder_manager = _NoOpRecorderManager()


def _resize_to_height(frame, height):
    if frame is None:
        return None
    if cv2 is None or frame.shape[0] == height:
        return frame
    width = max(1, int(round(frame.shape[1] * (height / frame.shape[0]))))
    return cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)


def _hstack_to_height(frames, height=480):
    valid = [_resize_to_height(frame, height) for frame in frames if frame is not None]
    if not valid:
        return None
    return cv2.hconcat(valid) if cv2 is not None else valid[0]


def _make_quest_view(image):
    return _hstack_to_height(
        [image.get("left_wrist_camera"), image.get("head_camera"), image.get("right_wrist_camera")],
        480,
    )


def _make_all_view(viewport, image):
    top = _hstack_to_height(
        [viewport.get("over_shoulder_left_camera"), viewport.get("egocentric_mirrored_camera")],
        360,
    )
    bottom = _hstack_to_height(
        [image.get("head_camera"), image.get("left_wrist_camera"), image.get("right_wrist_camera")],
        360,
    )
    if top is None:
        return bottom
    if bottom is None:
        return top
    width = max(top.shape[1], bottom.shape[1])

    def pad(frame):
        if frame.shape[1] == width:
            return frame
        pad_left = (width - frame.shape[1]) // 2
        pad_right = width - frame.shape[1] - pad_left
        return cv2.copyMakeBorder(frame, 0, 0, pad_left, pad_right, cv2.BORDER_CONSTANT, value=(0, 0, 0))

    return cv2.vconcat([pad(top), pad(bottom)])


_IMAGE_CAMERA_NAMES = ("head_camera", "left_wrist_camera", "right_wrist_camera")
_VIEWPORT_CAMERA_NAMES = ("over_shoulder_left_camera", "egocentric_mirrored_camera")


def _collect_stream_frames(obs, views):
    requested = set(views or ())
    viewport = None
    image = None

    def get_viewport():
        nonlocal viewport
        if viewport is None:
            viewport = unpack_viewport_cams(obs, env_id=0)
        return viewport

    def get_image():
        nonlocal image
        if image is None:
            image = unpack_image_obs(obs, env_id=0)
        return image

    frames = {}
    for name in requested.intersection(_IMAGE_CAMERA_NAMES):
        frame = get_image().get(name)
        if frame is not None:
            frames[name] = frame
    for name in requested.intersection(_VIEWPORT_CAMERA_NAMES):
        frame = get_viewport().get(name)
        if frame is not None:
            frames[name] = frame
    if "teleop" in requested:
        frame = get_viewport().get("combined_image")
        if frame is not None:
            frames["teleop"] = frame
    if "saved" in requested:
        frame = get_image().get("combined_image")
        if frame is not None:
            frames["saved"] = frame
    if "quest" in requested:
        frame = _make_quest_view(get_image())
        if frame is None:
            frame = get_viewport().get("combined_image")
        if frame is None:
            frame = get_image().get("combined_image")
        if frame is not None:
            frames["quest"] = frame
    if "all" in requested:
        frame = _make_all_view(get_viewport(), get_image())
        if frame is not None:
            frames["all"] = frame
    return frames


_FOLLOW_VIEWPORT_CAMERA_LOCAL_POSES = {
    "over_shoulder_left_camera": ((-1.0, 1.0, 1.0), (0.8, 0.0, 0.0)),
    "egocentric_mirrored_camera": ((1.4, 0.0, 1.5), (0.8, 0.0, 0.0)),
}


def _current_lift_height(robot, fallback=0.46):
    root_pos = torch.as_tensor(robot.data.root_pos_w)
    joint_names = list(getattr(robot.data, "joint_names", ()) or ())
    joint_pos = getattr(robot.data, "joint_pos", None)
    if joint_pos is None or "joint4" not in joint_names:
        return torch.full((root_pos.shape[0],), fallback, device=root_pos.device, dtype=root_pos.dtype)
    return torch.as_tensor(joint_pos, device=root_pos.device, dtype=root_pos.dtype)[:, joint_names.index("joint4")]


def _sync_follow_viewport_cameras(env):
    """Keep both third-person observations rigidly attached to the Lift2 base."""

    try:
        robot = env.scene["robot"]
        root_pos = torch.as_tensor(robot.data.root_pos_w)
        root_quat = torch.as_tensor(robot.data.root_quat_w)
        lift_height = _current_lift_height(robot)
        num_envs = root_pos.shape[0]
        for name, (local_eye_base, local_target_base) in _FOLLOW_VIEWPORT_CAMERA_LOCAL_POSES.items():
            camera = env.scene.sensors.get(name)
            if camera is None:
                continue
            local_eye = torch.tensor(local_eye_base, device=root_pos.device, dtype=root_pos.dtype).repeat(num_envs, 1)
            local_target = torch.tensor(local_target_base, device=root_pos.device, dtype=root_pos.dtype).repeat(num_envs, 1)
            local_eye[:, 2] += lift_height
            local_target[:, 2] += lift_height
            eyes = root_pos + math_utils.quat_apply(root_quat, local_eye)
            targets = root_pos + math_utils.quat_apply(root_quat, local_target)
            camera.set_world_poses_from_view(eyes, targets)
    except Exception as exc:
        if not getattr(env, "_waypoint_follow_camera_warned", False):
            print(f"[WaypointCollector] Could not sync follow cameras: {exc}")
            setattr(env, "_waypoint_follow_camera_warned", True)


def _register_envs():
    task_files = args_cli.task_file
    if task_files is None and args_cli.task is None and args_cli.tag is None:
        task_files = [DEFAULT_TASK_FILE]
        print(f"[WaypointCollector] No task selected; using {task_files[0]}")
    if task_files:
        auto_register_full_scene_envs(
            task=task_files,
            add_background=False,
            force_light=False,
            action_mode=args_cli.action_mode,
            decimation=args_cli.teleop_decimation,
        )
        task_names = [load_task_from_file(path).__name__ for path in task_files]
        return get_envs(task=task_names)
    if args_cli.task:
        return get_envs(task=args_cli.task)
    if args_cli.tag:
        return get_envs(tag=args_cli.tag)
    return get_envs()


def _create_env(task_env: str, input_state: TeleopInputState):
    env, env_cfg = create_env(
        task_env,
        device=args_cli.device,
        num_envs=1,
        use_fabric=True,
        renderer=args_cli.renderer,
        rendering_mode=args_cli.rendering_mode,
        defer_success_termination=True,
    )
    _disable_builtin_recorder(env)
    obs, _ = env.reset()
    mapper = Lift2TeleopMapper(
        env,
        env_cfg,
        input_state,
        move_step=args_cli.move_step,
        rot_step=args_cli.rot_step,
        quest_position_scale=args_cli.quest_pos_scale,
        quest_stick_scale=args_cli.quest_stick_scale,
        quest_max_position_step=args_cli.quest_max_pos_step,
        quest_max_rotation_step=args_cli.quest_max_rot_step,
        quest_position_follow_alpha=args_cli.quest_pos_alpha,
        quest_rotation_follow_alpha=args_cli.quest_rot_alpha,
        lift_presets=tuple(args_cli.lift_heights),
    )
    mapper.reset_targets()
    obs = _prime_control_targets(env, mapper, obs)
    return env, env_cfg, mapper, obs


def _close_env(env):
    try:
        end_episode(env)
    finally:
        env.close()


def _reset_env(env, mapper, input_state):
    input_state.clear()
    obs, _ = env.reset()
    reset_action = getattr(env.action_manager, "reset", None)
    if callable(reset_action):
        reset_action()
    mapper.reset_targets()
    return _prime_control_targets(env, mapper, obs)


def _prime_control_targets(env, mapper, obs):
    """Synchronize keyboard/Quest hold targets with the settled reset pose."""

    for _ in range(3):
        hold_action = mapper.make_action()
        _sync_follow_viewport_cameras(env)
        obs, _, _, _, _ = env.step(hold_action)
    mapper.reset_targets()
    return obs


def _stream_frames(stream, obs, mode):
    if stream is None:
        return
    try:
        default_name = "quest" if mode == "quest" else "teleop"
        requested = stream.requested_frame_names(default_name)
        frames = _collect_stream_frames(obs, requested)
        if frames:
            stream.update_frames(frames, default_name=default_name)
    except Exception as exc:
        if not getattr(stream, "_waypoint_frame_warned", False):
            print(f"[WaypointCollector] Could not update browser frame: {exc}")
            setattr(stream, "_waypoint_frame_warned", True)


def _apply_keyboard_base(env, env_cfg, action, input_state):
    """Overlay arrow-key base commands for this collector only."""
    schema = getattr(env_cfg, "robot_action_schema", None)
    if schema is None or not getattr(schema, "has_base", False):
        return
    term_name = schema.terms.get("base") if hasattr(schema, "terms") else None
    slices = action_term_slices(env.action_manager)
    if term_name not in slices:
        return
    pressed = {key for key in ("up", "down", "left", "right", "[", "]") if input_state.is_pressed(key)}
    if not pressed:
        return
    linear_x = (int("up" in pressed) - int("down" in pressed)) * args_cli.base_linear_speed
    linear_y = (int("left" in pressed) - int("right" in pressed)) * args_cli.base_linear_speed
    yaw = (int("[" in pressed) - int("]" in pressed)) * args_cli.base_yaw_speed
    values = torch.tensor([linear_x, linear_y, yaw], device=env.device, dtype=action.dtype).unsqueeze(0)
    action[:, slices[term_name]] = values


def _start_stream(input_state):
    if args_cli.mode == "quest" or args_cli.stream:
        stream = TeleopStreamServer(
            input_state,
            host=args_cli.host,
            ws_port=args_cli.ws_port,
            http_port=args_cli.http_port,
            web_dir=os.path.join(THIS_DIR, "web"),
            use_tls=args_cli.mode == "quest",
            quest_record_buttons=False,
        )
        stream.start()
        scheme = stream.http_scheme
        host = args_cli.host if args_cli.host != "0.0.0.0" else "<this-pc-lan-ip>"
        page = "quest.html" if args_cli.mode == "quest" else "index.html"
        print(f"[WaypointCollector] Open {scheme}://{host}:{args_cli.http_port}/{page}")
        print(f"[WaypointCollector] Local browser: {scheme}://127.0.0.1:{args_cli.http_port}/{page}")
        print(f"[WaypointCollector] WebSocket: {('wss' if scheme == 'https' else 'ws')}://{host}:{args_cli.ws_port}")
        return stream
    return None


def _open_keyboard_window():
    if args_cli.mode != "keyboard" or args_cli.headless or cv2 is None or np is None:
        return False
    cv2.namedWindow("Lift2 Waypoint Collector", cv2.WINDOW_NORMAL)
    canvas = np.zeros((160, 640, 3), dtype=np.uint8)
    cv2.putText(
        canvas,
        "Focus this window; P=left  O=right  R=reset  Esc=quit",
        (18, 86),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (230, 230, 230),
        1,
        cv2.LINE_AA,
    )
    cv2.imshow("Lift2 Waypoint Collector", canvas)
    cv2.waitKey(1)
    return True


def run_task_env(task_env: str):
    highgui_available, highgui_error = cv2_highgui_status()
    local_keyboard_enabled = args_cli.mode == "keyboard" and highgui_available and not args_cli.headless
    if args_cli.mode == "keyboard" and not local_keyboard_enabled and not args_cli.stream:
        unavailable_reason = "headless mode disables the local OpenCV keyboard window" if args_cli.headless else highgui_error
        raise RuntimeError(
            "Keyboard waypoint collection requires OpenCV HighGUI, or use --stream for browser keyboard input. "
            f"Reason: {unavailable_reason}"
        )

    input_state = TeleopInputState()
    keyboard = Cv2KeyboardPoller(input_state, enabled=local_keyboard_enabled)
    keyboard_window = _open_keyboard_window() if local_keyboard_enabled else False
    stream = _start_stream(input_state)
    env, env_cfg, mapper, obs = _create_env(task_env, input_state)
    collector = WaypointCollector(
        args_cli.waypoint_output,
        skill_id=args_cli.waypoint_skill_id,
        reference_name=args_cli.waypoint_reference,
        reference_prim_path=args_cli.waypoint_reference_prim,
        target_body_name=args_cli.waypoint_target_body,
        target_body_prim_path=args_cli.waypoint_target_body_prim,
        tcp_offset=tuple(args_cli.waypoint_tcp_offset),
        max_steps=args_cli.waypoint_max_steps,
    )
    capture_edge = EdgeTracker()
    print("[WaypointCollector] Quest: X saves both arms/base/all joints, A lowers lift, B raises lift, Y resets.")
    print("[WaypointCollector] Keyboard: P saves left-arm waypoint, O saves right-arm waypoint, R resets, Esc quits.")
    if args_cli.waypoint_target_body is not None:
        target_source = args_cli.waypoint_target_body_prim or "scene/articulation state"
        print(
            f"[WaypointCollector] Target body pose enabled: {args_cli.waypoint_target_body!r} "
            f"from {target_source}."
        )
        initial_target_body_pose = collector.target_body_pose(env)
        print(
            "[WaypointCollector] Initial live target-body pose: "
            f"position={initial_target_body_pose.position}, "
            f"quaternion_wxyz={initial_target_body_pose.quaternion_wxyz}."
        )
    print(
        "[WaypointCollector] Lift presets: "
        + ", ".join(f"{index}={height:.3f}m" for index, height in enumerate(args_cli.lift_heights, start=1))
    )
    print("[WaypointCollector] Keyboard arm mapping is W/S A/D Q/E Z/C and U/J H/K I/Y B/M; X/N toggle grippers.")
    if stream is not None:
        stream.set_status("Ready: Quest X saves both arms; A/B changes lift", phase="ready", points=0)
    try:
        step = 0
        last_lift_report_target = mapper.lift_target_position
        lift_reached_reported = False
        while simulation_app.is_running():
            keyboard.poll()
            if keyboard_window:
                cv2.waitKey(1)
            if args_cli.mode == "quest":
                input_state.set_keys([])
            else:
                input_state.update_quest({})
            # Waypoint mode disables the stream server's normal A/B episode
            # commands. Discard any stale record requests after reconnects.
            input_state.consume_record_commands()
            if input_state.is_pressed("esc"):
                break
            if args_cli.num_steps > 0 and step >= args_cli.num_steps:
                break

            quest = input_state.quest_state()
            left = quest.controllers.get("left")
            right = quest.controllers.get("right")
            if args_cli.mode == "quest":
                capture_arm = None
                capture_all = left is not None and capture_edge.rising("capture_all", left.primary)
                lower_lift = right is not None and capture_edge.rising("lower_lift", right.primary)
                raise_lift = right is not None and capture_edge.rising("raise_lift", right.secondary)
                if lower_lift:
                    mapper.step_lift_preset(-1)
                if raise_lift:
                    mapper.step_lift_preset(1)
            else:
                capture_all = False
                capture_arm = None
                if capture_edge.rising("left_waypoint", input_state.is_pressed("p")):
                    capture_arm = "left"
                if capture_edge.rising("right_waypoint", input_state.is_pressed("o")):
                    capture_arm = "right"
            if input_state.consume_reset():
                print("[WaypointCollector] Resetting scene.")
                obs = _reset_env(env, mapper, input_state)
                capture_edge = EdgeTracker()
                step += 1
                continue

            action = mapper.make_action()
            lift_target = mapper.lift_target_position
            lift_current = mapper.current_lift_position()
            if lift_target != last_lift_report_target:
                last_lift_report_target = lift_target
                lift_reached_reported = False
                if stream is not None and lift_target is not None:
                    stream.set_status(
                        f"Moving joint4 to {lift_target:.3f} m",
                        phase="lift",
                        lift_target=lift_target,
                    )
            if (
                not lift_reached_reported
                and lift_target is not None
                and lift_current is not None
                and abs(lift_current - lift_target) <= 0.005
            ):
                lift_reached_reported = True
                if stream is not None:
                    stream.set_status(
                        f"joint4 reached {lift_current:.3f} m",
                        phase="ready",
                        lift_position=lift_current,
                    )
            if args_cli.mode == "keyboard":
                _apply_keyboard_base(env, env_cfg, action, input_state)
            _sync_follow_viewport_cameras(env)
            obs, _, term, trunc, _ = env.step(action)
            _stream_frames(stream, obs, args_cli.mode)
            if capture_all:
                waypoints = collector.capture_all(env, mapper)
                print(
                    f"[WaypointCollector] Saved {waypoints[0].capture_group}: both arms, "
                    f"base={waypoints[0].base_world.position}, "
                    f"joint4={waypoints[0].lift_position:.3f}m, "
                    f"joints={len(waypoints[0].joint_names)}, "
                    f"target_body_world={waypoints[0].target_body_world}"
                )
                if stream is not None:
                    stream.set_status(
                        f"Saved {waypoints[0].capture_group} (both arms)",
                        phase="waypoint",
                        points=collector.capture_count,
                    )
            elif capture_arm is not None:
                waypoint = collector.capture(env, mapper, capture_arm)
                print(
                    f"[WaypointCollector] Saved {waypoint.name}: "
                    f"arm={waypoint.arm}, "
                    f"tcp_world={waypoint.tcp_world.position}, "
                    f"joint4={waypoint.lift_position:.3f}m, "
                    f"gripper={'closed' if waypoint.gripper_closed else 'open'}, "
                    f"target_body_world={waypoint.target_body_world}"
                )
                if stream is not None:
                    stream.set_status(f"Saved {waypoint.name}", phase="waypoint", points=collector.capture_count)
            step += 1
            if torch.as_tensor(term).any() or torch.as_tensor(trunc).any():
                obs = _reset_env(env, mapper, input_state)
    finally:
        if keyboard_window and cv2 is not None:
            cv2.destroyWindow("Lift2 Waypoint Collector")
        _close_env(env)


def main():
    envs = _register_envs()
    if len(envs) != 1:
        raise ValueError(f"Waypoint collection expects exactly one task environment, got {len(envs)}.")
    run_task_env(next(iter(envs)))
    simulation_app.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Terminated with error: {exc}")
        traceback.print_exc()
        simulation_app.close()
        sys.exit(1)
