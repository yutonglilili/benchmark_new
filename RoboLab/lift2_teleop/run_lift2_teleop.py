# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import argparse
import os
import sys
import traceback
import webbrowser

try:
    import cv2  # Must import before isaaclab when available.
except ModuleNotFoundError:
    cv2 = None
import torch
from isaaclab.app import AppLauncher

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(THIS_DIR)
if THIS_DIR not in sys.path:
    sys.path.insert(0, THIS_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

DEFAULT_LIFT2_TASK_FILE = os.path.join(
    PROJECT_ROOT,
    "robolab",
    "lyt_tasks",
    "test_tasks",
    "kitchen_pnp_lift2.py",
)

parser = argparse.ArgumentParser(description="Keyboard / Meta Quest teleoperation for RoboLab Lift2.")
parser.add_argument("--num_envs", type=int, default=1, help="Number of environments. Teleop is intended for 1.")
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task", nargs="+", default=None, help="Registered task env name(s).")
parser.add_argument("--task-file", nargs="+", default=None, help="Task file(s) to register directly.")
parser.add_argument("--tag", nargs="+", default=None, help="Registered task tag(s).")
parser.add_argument("--mode", choices=["relative_ik", "absolute_ik"], default="relative_ik")
parser.add_argument("--num-steps", type=int, default=0, help="0 means run until quit.")
parser.add_argument("--move-step", type=float, default=0.01)
parser.add_argument("--rot-step", type=float, default=0.05)
parser.add_argument("--stream", action="store_true", help="Enable browser stream and remote keyboard input.")
parser.add_argument("--quest", action="store_true", help="Enable Quest page and controller state input.")
parser.add_argument("--host", default="0.0.0.0")
parser.add_argument("--ws-port", type=int, default=8765)
parser.add_argument("--http-port", type=int, default=8080)
parser.add_argument("--quest-pos-scale", type=float, default=1.4)
parser.add_argument("--quest-stick-scale", type=float, default=1.0)
parser.add_argument("--quest-max-pos-step", type=float, default=0.40, help="Max Quest pose-follow translation command per env step, in meters.")
parser.add_argument("--quest-max-rot-step", type=float, default=2.00, help="Max Quest pose-follow rotation command per env step, in radians.")
parser.add_argument("--quest-pos-alpha", type=float, default=1.0, help="Quest pose-follow position smoothing alpha.")
parser.add_argument("--quest-rot-alpha", type=float, default=0.9, help="Quest pose-follow rotation smoothing alpha.")
parser.add_argument("--record-images", action="store_true", help="Record camera frames. Default format streams H264 MP4 sidecar videos and stores paths in teleop_data.hdf5.")
parser.add_argument("--record-image-view", choices=["ebench", "saved", "teleop", "quest", "all", "all_views"], default="ebench", help="Image view stored when --record-images is set. ebench=separate head/left/right camera videos plus quest mosaic, quest=left wrist/head/right wrist mosaic, saved=head+wrist mosaic, teleop=third-person, all=5-view mosaic, all_views=store all groups.")
parser.add_argument("--record-image-every", type=int, default=2, help="Record one image frame every N env steps. Default 2 is about 30 FPS with --teleop-decimation 2.")
parser.add_argument("--record-image-format", choices=["h264", "mp4", "jpg", "jpeg", "rgb"], default="h264", help="Image storage format for --record-images. h264 writes MP4 while recording; jpg/rgb store frames in HDF5.")
parser.add_argument("--record-image-quality", type=int, default=80, help="JPEG quality for --record-image-format jpg/jpeg, from 1 to 100.")
parser.add_argument("--record-video-width", type=int, default=640, help="Recorded H264 video width for --record-image-format h264/mp4.")
parser.add_argument("--record-video-height", type=int, default=480, help="Recorded H264 video height for --record-image-format h264/mp4.")
parser.add_argument("--record-video-fps", type=int, default=30, help="Recorded H264 video FPS.")
parser.add_argument("--record-video-crf", type=int, default=21, help="H264 CRF quality. 18-23 is typical; lower is larger/better.")
parser.add_argument("--monitor", dest="monitor", action="store_true", default=True, help="Open a host browser monitor for selectable teleop/camera views.")
parser.add_argument("--no-monitor", dest="monitor", action="store_false", help="Do not open the host browser monitor.")
parser.add_argument("--video-preview", dest="video_preview", action="store_true", default=True, help="Show local OpenCV preview window for local keyboard control.")
parser.add_argument("--no-video-preview", dest="video_preview", action="store_false", help="Disable local OpenCV preview window.")
parser.add_argument("--output-folder-name", type=str, default=None)
parser.add_argument("--add-background", action="store_true")
parser.add_argument("--force-light", action="store_true")
parser.add_argument("--renderer", choices=["realtime", "pathtracing"], default="realtime")
parser.add_argument("--rendering-mode", choices=["performance", "balanced", "quality"], default=None)
parser.add_argument("--teleop-decimation", type=int, default=2, help="Env decimation for teleop. 2 gives about 60 Hz control at dt=1/120.")
parser.add_argument(
    "--lift-heights",
    type=float,
    nargs=3,
    default=(0.10, 0.28, 0.46),
    metavar=("LOW", "MID", "HIGH"),
    help="joint4 presets selected by keyboard 1/2/3 (default: 0.10 0.28 0.46 m).",
)

args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
args_cli.enable_cameras = True

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import isaaclab.utils.math as math_utils  # noqa: E402
import robolab.constants  # noqa: E402
from input_state import TeleopInputState  # noqa: E402
from keyboard import Cv2KeyboardPoller, cv2_highgui_status  # noqa: E402
from lift2_mapper import Lift2TeleopMapper  # noqa: E402
from stream_server import TeleopStreamServer  # noqa: E402
from teleop_recorder import TeleopEpisodeRecorder  # noqa: E402
from robolab.constants import PACKAGE_DIR, get_timestamp, set_output_dir  # noqa: E402
from robolab.core.environments.factory import get_envs  # noqa: E402
from robolab.core.environments.runtime import create_env, end_episode  # noqa: E402
from robolab.core.observations.observation_utils import unpack_image_obs, unpack_viewport_cams  # noqa: E402
from robolab.registrations.example.full_scene_auto_env_registration import auto_register_full_scene_envs  # noqa: E402

robolab.constants.VERBOSE = False
robolab.constants.RECORD_IMAGE_DATA = False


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


def _make_all_view(viewport, image):
    top = _hstack_to_height([viewport.get("over_shoulder_left_camera"), viewport.get("egocentric_mirrored_camera")], 360)
    bottom = _hstack_to_height([image.get("head_camera"), image.get("left_wrist_camera"), image.get("right_wrist_camera")], 360)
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


def _make_quest_view(image):
    return _hstack_to_height(
        [
            image.get("left_wrist_camera"),
            image.get("head_camera"),
            image.get("right_wrist_camera"),
        ],
        480,
    )


_EBENCH_RECORD_CAMERA_NAMES = ("head_camera", "left_wrist_camera", "right_wrist_camera")
_VIEWPORT_RECORD_CAMERA_NAMES = ("over_shoulder_left_camera", "egocentric_mirrored_camera")


def _expand_record_views(views):
    expanded = set(views or ("teleop", "saved", "all"))
    if "ebench" in expanded:
        expanded.remove("ebench")
        expanded.update(_EBENCH_RECORD_CAMERA_NAMES)
    if "all_views" in expanded:
        expanded.remove("all_views")
        expanded.update(("saved", "teleop", "quest", "all"))
        expanded.update(_EBENCH_RECORD_CAMERA_NAMES)
        expanded.update(_VIEWPORT_RECORD_CAMERA_NAMES)
    return expanded


def _collect_stream_frames(obs, views=None):
    requested = _expand_record_views(views)
    if not requested:
        return {}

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

    image_camera_requests = requested.intersection(_EBENCH_RECORD_CAMERA_NAMES)
    if image_camera_requests:
        image_data = get_image()
        for name in image_camera_requests:
            frame = image_data.get(name)
            if frame is not None:
                frames[name] = frame

    viewport_camera_requests = requested.intersection(_VIEWPORT_RECORD_CAMERA_NAMES)
    if viewport_camera_requests:
        viewport_data = get_viewport()
        for name in viewport_camera_requests:
            frame = viewport_data.get(name)
            if frame is not None:
                frames[name] = frame

    if "teleop" in requested:
        viewport_data = get_viewport()
        teleop_frame = viewport_data.get("combined_image")
        if teleop_frame is None:
            teleop_frame = get_image().get("combined_image")
        if teleop_frame is not None:
            frames["teleop"] = teleop_frame
    if "saved" in requested:
        saved_frame = get_image().get("combined_image")
        if saved_frame is not None:
            frames["saved"] = saved_frame
    if "quest" in requested:
        quest_frame = _make_quest_view(get_image())
        if quest_frame is None:
            quest_frame = get_viewport().get("combined_image")
        if quest_frame is None:
            quest_frame = get_image().get("combined_image")
        if quest_frame is not None:
            frames["quest"] = quest_frame
    if "all" in requested:
        all_frame = _make_all_view(get_viewport(), get_image())
        if all_frame is not None:
            frames["all"] = all_frame
    return frames


def _select_frame(obs):
    return _collect_stream_frames(obs, {"teleop"}).get("teleop")


_LIFT2_FOLLOW_VIEWPORT_CAMERA_LOCAL_POSES = {
    "over_shoulder_left_camera": ((-1.0, 1.0, 1.0), (0.8, 0.0, 0.0)),
    "egocentric_mirrored_camera": ((1.4, 0.0, 1.5), (0.8, 0.0, 0.0)),
}


def _lift2_current_lift_height(robot, fallback: float = 0.46):
    root_pos = torch.as_tensor(robot.data.root_pos_w)
    joint_names = list(getattr(robot.data, "joint_names", ()) or ())
    joint_pos = getattr(robot.data, "joint_pos", None)
    if joint_pos is None or "joint4" not in joint_names:
        return torch.full((root_pos.shape[0],), fallback, device=root_pos.device, dtype=root_pos.dtype)
    return torch.as_tensor(joint_pos, device=root_pos.device, dtype=root_pos.dtype)[:, joint_names.index("joint4")]


def _sync_follow_viewport_cameras(env):
    try:
        robot = env.scene["robot"]
        sensors = env.scene.sensors
        root_pos = torch.as_tensor(robot.data.root_pos_w)
        root_quat = torch.as_tensor(robot.data.root_quat_w)
        lift_height = _lift2_current_lift_height(robot)
        num_envs = root_pos.shape[0]

        for camera_name, (local_eye_base, local_target_base) in _LIFT2_FOLLOW_VIEWPORT_CAMERA_LOCAL_POSES.items():
            camera = sensors.get(camera_name)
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
        if not getattr(env, "_lift2_follow_camera_warned", False):
            print(f"[Lift2Teleop] Could not sync follow cameras: {exc}")
            setattr(env, "_lift2_follow_camera_warned", True)


def _open_monitor_page(url: str):
    if not args_cli.monitor:
        return
    print(f"[Lift2Teleop] Host monitor: {url}")
    try:
        if not webbrowser.open(url, new=1, autoraise=True):
            print("[Lift2Teleop] Could not auto-open host monitor; open the URL manually.")
    except Exception as exc:
        print(f"[Lift2Teleop] Could not auto-open host monitor: {exc}")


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


def _create_teleop_env(task_env: str, input_state: TeleopInputState):
    env, env_cfg = create_env(
        task_env,
        device=args_cli.device,
        num_envs=args_cli.num_envs,
        use_fabric=True,
        renderer=args_cli.renderer,
        rendering_mode=args_cli.rendering_mode,
        defer_success_termination=True,
    )
    _disable_builtin_recorder(env)
    obs, _ = env.reset()
    _sync_follow_viewport_cameras(env)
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
    return env, env_cfg, mapper, obs


def _close_env(env):
    try:
        end_episode(env)
    finally:
        env.close()


def _reset_task_state(env, mapper=None, recorder=None, *, reason: str = "reset"):
    if recorder is not None:
        recorder.discard(f"{reason} without save")
    obs, _ = env.reset()
    _sync_follow_viewport_cameras(env)
    input_state = getattr(mapper, "input_state", None)
    if input_state is not None:
        input_state.clear()
    if mapper is not None:
        mapper.reset_targets()
        reset_action = getattr(env.action_manager, "reset", None)
        if callable(reset_action):
            reset_action()
        # Push a few hold actions after reset so IK/base/gripper targets are aligned
        # with the reset state instead of stale teleop commands.
        for _ in range(3):
            hold_action = mapper.make_action()
            _sync_follow_viewport_cameras(env)
            obs, _, _, _, _ = env.step(hold_action)
    return obs


def _focus_isaac_viewport():
    """Best-effort focus for the interactive Isaac Sim viewport."""

    try:
        import numpy as np
        import omni.usd
        from omni.isaac.core.utils.viewports import set_camera_view
        from pxr import Usd, UsdGeom

        stage = omni.usd.get_context().get_stage()
        if stage is None:
            return

        bbox_cache = UsdGeom.BBoxCache(
            Usd.TimeCode.Default(),
            [UsdGeom.Tokens.default_, UsdGeom.Tokens.render],
            useExtentsHint=True,
        )
        boxes = []
        for prim_path in ("/World/envs/env_0/scene", "/World/envs/env_0/robot", "/World/envs/env_0"):
            prim = stage.GetPrimAtPath(prim_path)
            if prim and prim.IsValid():
                box = bbox_cache.ComputeWorldBound(prim).ComputeAlignedBox()
                if not box.IsEmpty():
                    boxes.append(box)

        if not boxes:
            return

        merged = boxes[0]
        for box in boxes[1:]:
            merged.UnionWith(box)

        center = np.array(merged.GetCenter(), dtype=float)
        size = np.array(merged.GetSize(), dtype=float)
        distance = max(float(size.max()), 3.0)
        target = center + np.array([0.0, 0.0, min(0.5, distance * 0.08)])
        eye = target + np.array([distance * 0.65, -distance * 0.85, distance * 0.45])
        set_camera_view(eye=eye, target=target, camera_prim_path="/OmniverseKit_Persp")
        print(f"[Lift2Teleop] Focused Isaac viewport on /World/envs/env_0: eye={eye.tolist()}, target={target.tolist()}")
    except Exception as exc:
        print(f"[Lift2Teleop] Could not focus Isaac viewport automatically: {exc}")


def _register_envs():
    if args_cli.task_file:
        task_files = args_cli.task_file
    elif args_cli.task is None and args_cli.tag is None:
        task_files = [DEFAULT_LIFT2_TASK_FILE]
        print(f"[Lift2Teleop] No task selected; using default task file: {task_files[0]}")
    else:
        task_files = None

    if task_files:
        auto_register_full_scene_envs(
            task=task_files,
            add_background=args_cli.add_background,
            force_light=args_cli.force_light,
            action_mode=args_cli.mode,
            decimation=args_cli.teleop_decimation,
        )
        return get_envs() if args_cli.task is None else get_envs(task=args_cli.task)
    if args_cli.task:
        return get_envs(task=args_cli.task)
    if args_cli.tag:
        return get_envs(tag=args_cli.tag)
    return get_envs()


def run_task_env(task_env: str, output_dir: str):
    if (args_cli.stream or args_cli.quest or args_cli.video_preview) and cv2 is None:
        raise RuntimeError("OpenCV is required for --stream/--quest/--video-preview in this teleop script.")
    highgui_available, highgui_error = cv2_highgui_status()
    local_highgui_available = highgui_available and not args_cli.headless
    if args_cli.headless and args_cli.video_preview:
        print("[Lift2Teleop] Headless mode: disabling the local OpenCV preview window.")
    if not highgui_available:
        if args_cli.video_preview:
            print("[Lift2Teleop] OpenCV HighGUI is unavailable; disabling local preview window.")
        print("[Lift2Teleop] Local OpenCV keyboard polling is unavailable.")
        if not (args_cli.stream or args_cli.quest):
            raise RuntimeError(
                "Local keyboard control requires OpenCV HighGUI. "
                "Install a GUI-enabled OpenCV build/system GTK support, or rerun with --stream/--quest for browser input. "
                f"OpenCV error: {highgui_error}"
            )
    set_output_dir(output_dir)
    input_state = TeleopInputState()
    keyboard = Cv2KeyboardPoller(input_state, enabled=local_highgui_available)
    stream = None
    if args_cli.stream or args_cli.quest:
        stream = TeleopStreamServer(
            input_state,
            host=args_cli.host,
            ws_port=args_cli.ws_port,
            http_port=args_cli.http_port,
            web_dir=os.path.join(THIS_DIR, "web"),
            use_tls=args_cli.quest,
        )
        stream.start()
        host_for_user = args_cli.host if args_cli.host != "0.0.0.0" else "<this-pc-lan-ip>"
        scheme = stream.http_scheme
        print(f"[Lift2Teleop] Keyboard UI: {scheme}://{host_for_user}:{args_cli.http_port}/")
        print(f"[Lift2Teleop] Quest UI:    {scheme}://{host_for_user}:{args_cli.http_port}/quest.html")
        _open_monitor_page(f"{scheme}://127.0.0.1:{args_cli.http_port}/monitor.html?ws_port={args_cli.ws_port}")

    env, env_cfg, mapper, obs = _create_teleop_env(task_env, input_state)
    recorder = TeleopEpisodeRecorder(
        output_dir,
        record_images=args_cli.record_images,
        record_image_views=args_cli.record_image_view,
        record_image_every=args_cli.record_image_every,
        record_image_format=args_cli.record_image_format,
        record_image_quality=args_cli.record_image_quality,
        record_video_width=args_cli.record_video_width,
        record_video_height=args_cli.record_video_height,
        record_video_fps=args_cli.record_video_fps,
        record_video_crf=args_cli.record_video_crf,
        status_callback=stream.status_callback if stream is not None else None,
    )
    if stream is not None:
        stream.set_status("Ready: A=start recording, B=save, Y=reset, hold X=fine base mode", phase="ready", recording=False, samples=0)
    _focus_isaac_viewport()
    try:
        print("[Lift2Teleop] Quest: A=start recording, B=save recording, Y=reset scene, hold X=fine base mode")
        print("[Lift2Teleop] Quest sticks: left=base XY, right horizontal=base yaw; triggers=arm pose follow, squeeze=gripper")
        step = 0
        last_fine_mode = None
        last_record_sample_report = 0
        while simulation_app.is_running():
            keyboard.poll()
            if input_state.is_pressed("esc"):
                break
            if args_cli.num_steps > 0 and step >= args_cli.num_steps:
                break

            start_record, stop_record = input_state.consume_record_commands()
            if start_record:
                recorder.start()
                last_record_sample_report = 0
            if stop_record:
                recorder.stop_and_save()
                last_record_sample_report = 0

            quest_state = input_state.quest_state()
            fine_mode = bool(quest_state.controllers.get("left") and quest_state.controllers["left"].primary)
            if stream is not None and fine_mode != last_fine_mode:
                if fine_mode:
                    stream.set_status("X held: fine base mode active", phase="control", recording=recorder.active, samples=recorder.sample_count)
                elif last_fine_mode is not None:
                    stream.set_status("X released: normal base mode", phase="control", recording=recorder.active, samples=recorder.sample_count)
                last_fine_mode = fine_mode

            if input_state.consume_reset():
                if stream is not None:
                    stream.set_status("Y pressed: resetting scene and discarding unsaved samples", phase="reset", recording=False, samples=recorder.sample_count)
                recorder.discard("full scene reset without save")
                _close_env(env)
                input_state.clear()
                env, env_cfg, mapper, obs = _create_teleop_env(task_env, input_state)
                _focus_isaac_viewport()
                if stream is not None:
                    stream.set_status("Scene reset complete; ready for teleop", phase="ready", recording=False, samples=0)
                last_fine_mode = None
                continue

            action = mapper.make_action()

            # Record commands can arrive from the websocket thread between the
            # top-of-loop poll and this action, so consume again before stepping.
            start_record, stop_record = input_state.consume_record_commands()
            if start_record:
                recorder.start()
                last_record_sample_report = 0
            if stop_record:
                recorder.stop_and_save()
                last_record_sample_report = 0

            _sync_follow_viewport_cameras(env)
            obs, _, term, trunc, _ = env.step(action)
            default_stream_view = "quest" if args_cli.quest else "teleop"
            needed_views = set()
            if stream is not None:
                needed_views.update(stream.requested_frame_names(default_name=default_stream_view))
            if args_cli.video_preview and local_highgui_available:
                needed_views.add("teleop")
            if recorder.should_record_image_this_step():
                needed_views.update(recorder.record_image_views)
            stream_frames = _collect_stream_frames(obs, needed_views) if needed_views else {}
            frame = stream_frames.get("teleop")
            recorder.record_step(env, action, obs=obs, image=stream_frames)
            if stream is not None and recorder.active and recorder.sample_count - last_record_sample_report >= 60:
                stream.set_status(
                    f"Recording {recorder.current_demo_name}: {recorder.sample_count} samples",
                    phase="recording",
                    recording=True,
                    demo=recorder.current_demo_name,
                    samples=recorder.sample_count,
                )
                last_record_sample_report = recorder.sample_count
            if stream is not None and stream_frames:
                stream.update_frames(stream_frames, default_name=default_stream_view)
            if args_cli.video_preview and local_highgui_available and frame is not None:
                cv2.imshow("Lift2 Teleop", cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))
            if torch.as_tensor(term).any() or torch.as_tensor(trunc).any():
                obs = _reset_task_state(env, mapper, recorder, reason="episode ended")
            step += 1
    finally:
        recorder.close()
        _close_env(env)


def main():
    run_folder = args_cli.output_folder_name or get_timestamp()
    base_output_dir = os.path.join(PACKAGE_DIR, "output", "lift2_teleop", run_folder)
    os.makedirs(base_output_dir, exist_ok=True)
    task_envs = _register_envs()
    if not task_envs:
        raise ValueError("No environments found. Use --task-file with a Lift2 task or pass a registered --task.")
    for task_env in task_envs:
        run_task_env(task_env, os.path.join(base_output_dir, task_env))
    simulation_app.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Terminated with error: {exc}")
        traceback.print_exc()
        simulation_app.close()
        sys.exit(1)
