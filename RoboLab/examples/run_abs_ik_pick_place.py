"""
脚本功能：
    本脚本用于在 RoboLab / IsaacLab 环境中执行基于 Absolute IK（绝对逆运动学）的固定机械臂的抓取-放置任务。
    脚本通过读取环境中的物体位姿信息，计算抓取目标和放置目标，将 TCP 目标位姿转换为机器人 EEF 位姿，然后通过绝对 IK 控制
    机械臂完成：
        1. 移动到目标物体上方(pre-grasp)
        2. 靠近物体并执行抓取(grasp)
        3. 抬升物体并移动到放置区域(place)
        4. 松开夹爪并返回

主要流程：
    1. 创建 IsaacLab/RoboLab 仿真环境；
    2. 注册任务环境；
    3. 获取机器人、物体、相机信息；
    4. 根据物体世界坐标生成抓取和放置 waypoint;
    5. 使用 Absolute IK 控制机器人执行动作；
    6. 保存执行过程中的相机视频。

使用方法：
    默认运行：
        python examples/run_abs_ik_pick_place.py

    指定任务：
        python examples/run_abs_ik_pick_place.py \
            --task RubiksCubeTask \
            --pick-object rubiks_cube \
            --place-object bowl

    指定任务文件：
        python examples/run_abs_ik_pick_place.py \
            --task-file path/to/task.py \
            --pick-object orange1 \
            --place-object plate_small

输入：
    - task 或 task-file: 需要运行的 RoboLab 任务环境；
    - pick-object: 需要抓取的物体名称；
    - place-object: 目标放置位置/容器名称；
    - TCP-EFF 偏移参数；
    - IK 控制参数(保持步数、夹爪动作步数等)。

输出：
    - 控制过程中的 waypoint 信息；
    - TCP/EFF 实际达到位姿和误差；
    - 保存执行视频：
      output/run_abs_ik_pick_place/<timestamp>/<task_env>/*.mp4

注意：
    本脚本使用固定 waypoint 轨迹执行抓取放置，
    不依赖示教轨迹或策略网络。
"""


import argparse
import cv2  # Must import before isaaclab. Do not remove.
import os
import re
import sys
import traceback

import torch
from isaaclab.app import AppLauncher
from tqdm import tqdm

# Waypoint offsets in world coordinates, in meters. Each waypoint TCP target is
# object_position_world + OFFSET_W. The object root height is used deliberately.
PRE_GRASP_OFFSET_W = [0.0, 0.0, 0.1]
GRASP_OFFSET_W = [-0.01, 0.0, 0.0]
POST_GRASP_OFFSET_W = [0.0, 0.0, 0.1]
PRE_PLACE_OFFSET_W = [0.0, 0.0, 0.1]
PLACE_OFFSET_W = [0.0, 0.0, 0.04]
POST_PLACE_OFFSET_W = [0.0, 0.0, 0.1]

# TCP calibration, following the RealMan-style pose conversion:
#   T_world_tcp = T_world_eef @ T_TCP2FRANKEEF
#   T_world_eef = T_world_tcp @ inv(T_TCP2FRANKEEF)
# For Franka we use no fixed TCP/EEF rotation, only the 22cm extension. The translation is expressed in the local TCP/EEF frame.
TCP2FRANKEEF_TRANSLATION = [0.0, 0.0, 0.18]

parser = argparse.ArgumentParser(description="Run scripted absolute-IK pick-place on registered task(s).")
parser.add_argument("--num_envs", type=int, default=1, help="Number of environments to spawn.")
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task", nargs="+", default=None, help="List of tasks to run on (default: BananaInBowlTask).")
parser.add_argument("--task-file", nargs="+", default=None, help="Path(s) to task .py file(s) to register and run directly.")
parser.add_argument("--tag", nargs="+", default=None, help="List of tags of tasks to run on.")
parser.add_argument("--pick-object", type=str, default="banana", help="Scene object to pick. Default matches BananaInBowlTask.")
parser.add_argument("--place-object", type=str, default="bowl", help="Scene object/container to place over. Default matches BananaInBowlTask.")
parser.add_argument("--hold-steps", "--hold_steps", type=int, default=180, help="Maximum steps to execute each spatial IK waypoint before moving on.")
parser.add_argument("--arrive-hold-steps", "--arrive_hold_steps", type=int, default=10, help="Steps to keep commanding a spatial waypoint after it reaches the target tolerance.")
parser.add_argument("--position-tolerance", "--position_tolerance", type=float, default=0.015, help="TCP position tolerance for spatial waypoints, in meters.")
parser.add_argument("--rotation-tolerance-deg", "--rotation_tolerance_deg", type=float, default=8.0, help="TCP orientation tolerance for spatial waypoints, in degrees.")
parser.add_argument("--gripper-steps", "--gripper_steps", type=int, default=25, help="Steps to hold gripper open/close commands.")
parser.add_argument("--video-mode", "--video_mode", type=str, default="all",choices=["all", "viewport", "sensor", "none"], help="Which videos to save: 'all' (sensor + viewport), 'viewport' only, 'sensor' only, or 'none' (default: all)")
parser.add_argument("--add-background", action="store_true", help="For --task-file full-scene registration, also add the default background dome.")
parser.add_argument("--force-light", action="store_true", help="For --task-file full-scene registration, add RoboLab fallback light even if the USD has lights.")
parser.add_argument("--output-folder-name", type=str, default=None, help="Folder name under output/run_abs_ik_pick_place; defaults to a timestamp.")
parser.add_argument("--tcp2frankeef-translation", type=float, nargs=3, default=TCP2FRANKEEF_TRANSLATION, metavar=("X", "Y", "Z"), help="Translation part of T_TCP2FRANKEEF in the local TCP/EEF frame, in meters.")

args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
args_cli.enable_cameras = True
args_cli.save_videos = args_cli.video_mode != "none"
app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import robolab.constants  # noqa
from robolab.constants import PACKAGE_DIR, TASK_DIR, get_timestamp, set_output_dir  # noqa
from robolab.core.environments.factory import create_env_cfg, get_envs  # noqa
from robolab.core.environments.runtime import create_env, end_episode  # noqa
from robolab.core.observations.observation_utils import unpack_image_obs, unpack_viewport_cams  # noqa
from robolab.core.utils.video_utils import VideoWriter  # noqa
from robolab.core.utils.vis_utils import visualize_axes  # noqa
from robolab.registrations.droid.auto_env_registrations_abs_ik import auto_register_droid_abs_ik_envs  # noqa
from robolab.registrations.example.full_scene_auto_env_registration import (  # noqa
    _ROBOT_MOUNT_REL_POS,
    _ROBOT_MOUNT_REL_ROT,
    _compose_pose,
    _task_scene_path,
    find_robot_mount_pose,
    make_mounted_camera_cfg,
    make_mounted_droid_cfg,
    scene_has_light,
)
from robolab.core.observations.observation_utils import generate_image_obs_from_cameras, generate_obs_cfg  # noqa
from robolab.registrations.droid.camera_presets import WRIST_LEFT  # noqa
from robolab.robots.droid import DroidIKActionCfg, EEF_OFFSET_ROT, ProprioceptionObservationCfg, WristCameraCfg, contact_gripper  # noqa
from robolab.variations.backgrounds import HomeOfficeBackgroundCfg  # noqa
from robolab.variations.camera import EgocentricMirroredCameraCfg  # noqa
from robolab.variations.lighting import SphereLightCfg  # noqa

robolab.constants.VERBOSE = False
robolab.constants.RECORD_IMAGE_DATA = False

_EEF_OFFSET_ROT_T = torch.tensor(EEF_OFFSET_ROT, dtype=torch.float32)


# 计算两个四元数的乘法，用于机器人姿态组合。
def quat_mul(q1: torch.Tensor, q2: torch.Tensor) -> torch.Tensor:
    """
    计算输入四元数的乘积。

    输入:
        q1: 第一个四元数张量，格式为 (..., 4)，表示旋转。
        q2: 第二个四元数张量，格式为 (..., 4)，表示旋转。

    输出:
        返回两个四元数相乘后的四元数张量。

    实现:
        按照四元数乘法公式展开 w,x,y,z 四个分量。
    """
    w1, x1, y1, z1 = q1.unbind(-1)
    w2, x2, y2, z2 = q2.unbind(-1)
    return torch.stack((
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    ), dim=-1)

# 计算四元数的逆，用于坐标系旋转反变换。
def quat_inv(q: torch.Tensor) -> torch.Tensor:
    out = q.clone()
    out[..., 1:] *= -1
    return out

# 计算两个四元数之间的最短角距离，单位为弧度。
def quat_angle_error(q1: torch.Tensor, q2: torch.Tensor) -> torch.Tensor:
    q1 = q1 / torch.clamp(torch.linalg.norm(q1, dim=-1, keepdim=True), min=1e-8)
    q2 = q2 / torch.clamp(torch.linalg.norm(q2, dim=-1, keepdim=True), min=1e-8)
    dot = torch.sum(q1 * q2, dim=-1).abs().clamp(max=1.0)
    return 2.0 * torch.acos(dot)

# 使用四元数旋转向量，用于三维坐标变换。
def quat_rotate(q: torch.Tensor, v: torch.Tensor) -> torch.Tensor:
    qv = torch.cat((torch.zeros_like(v[..., :1]), v), dim=-1)
    return quat_mul(quat_mul(q, qv), quat_inv(q))[..., 1:]

# 将世界坐标系的位置转换到机器人基坐标系。
def world_to_robot_frame(pos_w: torch.Tensor, robot_pos_w: torch.Tensor, robot_quat_w: torch.Tensor) -> torch.Tensor:
    return quat_rotate(quat_inv(robot_quat_w), pos_w - robot_pos_w)

# 将世界坐标系位姿转换为机器人根坐标系位姿。
def world_pose_to_robot_root(robot, pos_w: torch.Tensor, quat_w: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    root_pos_w = robot.data.root_pos_w[:, :3].cpu()
    root_quat_w = robot.data.root_quat_w.cpu()
    root_quat_inv = quat_inv(root_quat_w)
    pos_b = quat_rotate(root_quat_inv, pos_w - root_pos_w)
    quat_b = quat_mul(root_quat_inv, quat_w)
    return pos_b, quat_b

# 根据 TCP 与 EEF 偏移关系，将 TCP 位姿转换为末端执行器位姿。
def tcp_pose_to_eef_pose(tcp_pos_w: torch.Tensor, tcp_quat_w: torch.Tensor, tcp2frankeef_translation: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    eef_quat_w = tcp_quat_w.clone()
    tcp2eef_w = quat_rotate(eef_quat_w, tcp2frankeef_translation)
    eef_pos_w = tcp_pos_w - tcp2eef_w
    return eef_pos_w, eef_quat_w

# 将四元数转换为欧拉角(RPY)。
def quat_to_rpy(q: torch.Tensor) -> torch.Tensor:
    w, x, y, z = q.unbind(-1)
    sinr_cosp = 2.0 * (w * x + y * z)
    cosr_cosp = 1.0 - 2.0 * (x * x + y * y)
    roll = torch.atan2(sinr_cosp, cosr_cosp)

    sinp = 2.0 * (w * y - z * x)
    pitch = torch.asin(torch.clamp(sinp, -1.0, 1.0))

    siny_cosp = 2.0 * (w * z + x * y)
    cosy_cosp = 1.0 - 2.0 * (y * y + z * z)
    yaw = torch.atan2(siny_cosp, cosy_cosp)
    return torch.stack((roll, pitch, yaw), dim=-1) * (180.0 / torch.pi)

# 将位姿转换成便于打印显示的字符串。
def pose_str(label: str, pos: torch.Tensor, quat: torch.Tensor) -> str:
    rpy = quat_to_rpy(quat)[0]
    return (
        f"{label}=xyz({pos[0,0]:.3f},{pos[0,1]:.3f},{pos[0,2]:.3f}) "
        f"rpy({rpy[0]:+.1f},{rpy[1]:+.1f},{rpy[2]:+.1f})"
    )

# 注册完整场景下的绝对 IK 环境。
def register_full_scene_abs_ik_envs(task_files, *, add_background=False, force_light=False):
    """
    注册指定 task 文件对应的 RoboLab 绝对 IK 环境。

    输入:
        task_files: 任务文件路径列表。
        add_background: 是否添加背景。
        force_light: 是否强制添加灯光。

    输出:
        无返回值。

    实现:
        创建机器人、相机、观察配置，并调用 create_env_cfg 注册环境。
    """
    ImageObsCfg = generate_image_obs_from_cameras(WRIST_LEFT)
    ViewportCameraCfg = generate_image_obs_from_cameras([EgocentricMirroredCameraCfg])
    ObservationCfg = generate_obs_cfg({
        "image_obs": ImageObsCfg(),
        "proprio_obs": ProprioceptionObservationCfg(),
        "viewport_cam": ViewportCameraCfg(),
    })
    scene_cameras = [c for c in WRIST_LEFT if c is not WristCameraCfg]

    for task_file in task_files:
        task_path = os.path.abspath(os.path.expanduser(task_file))
        scene_path = _task_scene_path(task_path)
        mount_pos, mount_rot = find_robot_mount_pose(scene_path)
        robot_pos, robot_rot = _compose_pose(mount_pos, mount_rot, _ROBOT_MOUNT_REL_POS, _ROBOT_MOUNT_REL_ROT)
        robot_cfg = make_mounted_droid_cfg(robot_pos, robot_rot)
        mounted_scene_cameras = [make_mounted_camera_cfg(c, robot_pos, robot_rot) for c in scene_cameras]
        mounted_viewport_camera = make_mounted_camera_cfg(EgocentricMirroredCameraCfg, robot_pos, robot_rot)
        lighting_cfg = SphereLightCfg if (force_light or not scene_has_light(scene_path)) else None
        background_cfg = HomeOfficeBackgroundCfg if add_background else None

        print(
            f"[RoboLab] Full-scene AbsIK registration: task={task_path}, "
            f"scene={scene_path}, robot_pos={robot_pos}, robot_rot={robot_rot}, "
            f"lighting={'SphereLightCfg' if lighting_cfg else 'scene'}, "
            f"background={'HomeOfficeBackgroundCfg' if background_cfg else 'none'}"
        )

        create_env_cfg(
            task_path,
            task_dir=TASK_DIR,
            tags="all",
            env_prefix="",
            env_postfix="AbsIK",
            observations_cfg=ObservationCfg(),
            actions_cfg=DroidIKActionCfg(),
            robot_cfg=robot_cfg,
            camera_cfg=[*mounted_scene_cameras, mounted_viewport_camera],
            lighting_cfg=lighting_cfg,
            background_cfg=background_cfg,
            contact_gripper=contact_gripper,
            dt=1 / (60 * 2),
            render_interval=8,
            decimation=8,
            seed=1,
        )

# 创建用于记录传感器和视角视频的视频写入器。
def make_video_writers(env, env_cfg, instruction, save_videos, video_mode):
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

    return video_writers_obs, video_writers_viewport, save_sensor, save_viewport

# 根据当前观测写入视频帧。
def write_video_frames(obs, video_writers_obs, video_writers_viewport, save_sensor, save_viewport, num_envs):
    for env_id in range(num_envs):
        if save_sensor:
            frame = unpack_image_obs(obs, scale=0.5, env_id=env_id).get("combined_image")
            if frame is not None:
                video_writers_obs[env_id].write(frame)
        if save_viewport:
            frame_vp = unpack_viewport_cams(obs, env_id=env_id).get("combined_image")
            if frame_vp is not None:
                video_writers_viewport[env_id].write(frame_vp)

# 在非 headless 模式下显示摄像头画面。
def show_camera(obs, headless):
    if headless:
        return
    viz = unpack_image_obs(obs).get("combined_image")
    if viz is not None:
        cv2.imshow("camera", cv2.cvtColor(viz, cv2.COLOR_RGB2BGR))
        cv2.waitKey(1)

# 获取当前场景中所有实体名称。
def scene_entity_names(env):
    names = set()
    for attr in ("rigid_objects", "articulations", "sensors", "extras"):
        group = getattr(env.scene, attr, None)
        if hasattr(group, "keys"):
            names.update(group.keys())
    return sorted(names)

# 读取指定场景对象的世界坐标位置。
def read_object_pos_w(env, name):
    try:
        obj = env.scene[name]
    except KeyError as exc:
        raise KeyError(f"Object '{name}' is not in env.scene. Available scene keys: {scene_entity_names(env)}") from exc
    if not hasattr(obj, "data") or not hasattr(obj.data, "root_pos_w"):
        raise TypeError(f"Scene entity '{name}' does not expose data.root_pos_w")
    return obj.data.root_pos_w[:, :3].clone()

# 设置机器人绝对 IK 控制目标。
def set_abs_ik_action(action, robot, target_eef_pos_w, target_eef_quat_w, gripper_cmd):
    """
    设置绝对 IK action。

    输入:
        action: IK action 张量。
        robot: 机器人对象。
        target_eef_pos_w: 目标 EEF 世界位置。
        target_eef_quat_w: 目标 EEF 世界姿态。
        gripper_cmd: 夹爪控制值。

    输出:
        无返回值，直接修改 action。

    实现:
        将世界坐标目标转换到机器人 root 坐标，并写入 action。
    """
    action_pos, action_eef_quat = world_pose_to_robot_root(robot, target_eef_pos_w.cpu(), target_eef_quat_w.cpu())
    action_quat = quat_mul(action_eef_quat, quat_inv(_EEF_OFFSET_ROT_T)).to(action.device)
    action[:, :3] = action_pos.to(action.device)
    action[:, 3:7] = action_quat
    action[:, 7] = gripper_cmd

# 获取当前机器人 EEF 世界位姿。
def current_eef_pose_w(env):
    frames = env.scene["frames"]
    eef_idx = frames.data.target_frame_names.index("eef_frame")
    return frames.data.target_pos_w[:, eef_idx, :].cpu(), frames.data.target_quat_w[:, eef_idx, :].cpu()

# 执行一个绝对 IK 路径点控制阶段。
def run_waypoint(
    env, robot, action, obs, name, target_tcp_pos_w, target_tcp_quat_w, gripper_cmd,
    max_steps, video_ctx, headless, tcp2frankeef_translation,
    arrive_hold_steps=10, position_tolerance=0.015, rotation_tolerance_deg=8.0,
    adaptive=True,
):
    """
    执行单个 waypoint 控制。

    空间 waypoint 使用“到达阈值 + 到达后保持”的方式切换：
    - 未进入阈值前持续执行，最多 max_steps；
    - 首次进入位置/姿态阈值后，再继续保持 arrive_hold_steps；
    - gripper-only 阶段可设置 adaptive=False，仍固定执行 max_steps。
    """
    video_writers_obs, video_writers_viewport, save_sensor, save_viewport = video_ctx
    target_eef_pos_w, target_eef_quat_w = tcp_pose_to_eef_pose(
        target_tcp_pos_w.cpu(), target_tcp_quat_w.cpu(), tcp2frankeef_translation
    )
    set_abs_ik_action(action, robot, target_eef_pos_w, target_eef_quat_w, gripper_cmd)
    visualize_axes(target_tcp_pos_w[0].cpu(), target_tcp_quat_w[0].cpu(), f"abs_ik_pick_place_{name}_tcp", axis_length=0.12)
    rot_tol_rad = torch.deg2rad(torch.tensor(rotation_tolerance_deg, dtype=torch.float32)).item()
    print(
        f"Waypoint {name}: "
        f"{pose_str('tcp', target_tcp_pos_w.cpu(), target_tcp_quat_w.cpu())} "
        f"{pose_str('eef', target_eef_pos_w, target_eef_quat_w)} "
        f"gripper={'close' if gripper_cmd > 0.5 else 'open'} "
        f"max_steps={max_steps} "
        f"arrive_hold={arrive_hold_steps if adaptive else 0} "
        f"pos_tol={position_tolerance:.3f}m rot_tol={rotation_tolerance_deg:.1f}deg"
    )

    reached_once = False
    hold_count = 0
    executed_steps = 0

    for step in tqdm(range(max_steps), desc=name):
        obs, _, term, trunc, _ = env.step(action)
        executed_steps = step + 1
        write_video_frames(obs, video_writers_obs, video_writers_viewport, save_sensor, save_viewport, env.num_envs)
        show_camera(obs, headless)
        if torch.as_tensor(term).any() or torch.as_tensor(trunc).any():
            obs, _ = env.reset()

        if not adaptive:
            continue

        actual_eef_pos_w, actual_eef_quat_w = current_eef_pose_w(env)
        actual_tcp_pos_w = actual_eef_pos_w + quat_rotate(actual_eef_quat_w, tcp2frankeef_translation)
        actual_tcp_quat_w = actual_eef_quat_w
        pos_err = torch.linalg.norm(actual_tcp_pos_w - target_tcp_pos_w.cpu(), dim=-1)
        rot_err = quat_angle_error(actual_tcp_quat_w, target_tcp_quat_w.cpu())

        arrived = (pos_err <= position_tolerance) & (rot_err <= rot_tol_rad)
        if bool(arrived.all()):
            if not reached_once:
                print(
                    f"  {name}: reached tolerance at step {executed_steps} "
                    f"pos_err_max={pos_err.max().item() * 1000:.1f}mm "
                    f"rot_err_max={torch.rad2deg(rot_err).max().item():.2f}deg"
                )
            reached_once = True
            hold_count += 1
            if hold_count >= arrive_hold_steps:
                break
        else:
            hold_count = 0

    actual_eef_pos_w, actual_eef_quat_w = current_eef_pose_w(env)
    actual_tcp_pos_w = actual_eef_pos_w + quat_rotate(actual_eef_quat_w, tcp2frankeef_translation)
    actual_tcp_quat_w = actual_eef_quat_w
    err = actual_tcp_pos_w - target_tcp_pos_w.cpu()
    pos_err = torch.linalg.norm(err, dim=-1)
    rot_err = quat_angle_error(actual_tcp_quat_w, target_tcp_quat_w.cpu())
    if adaptive and not reached_once:
        print(
            f"  WARNING {name}: target tolerance not reached within {max_steps} steps "
            f"pos_err_max={pos_err.max().item() * 1000:.1f}mm "
            f"rot_err_max={torch.rad2deg(rot_err).max().item():.2f}deg"
        )
    print(
        f"Reached {name}: "
        f"{pose_str('actual_tcp', actual_tcp_pos_w, actual_tcp_quat_w)} "
        f"{pose_str('actual_eef', actual_eef_pos_w, actual_eef_quat_w)} "
        f"tcp_err=({err[0,0]:+.3f},{err[0,1]:+.3f},{err[0,2]:+.3f}) "
        f"steps={executed_steps}"
    )
    return obs


# 执行完整的绝对 IK 抓取放置任务流程。
def run_abs_ik_pick_place_episode(env, env_cfg, *, pick_object, place_object, save_videos=True,
                                  video_mode="all", headless=False, hold_steps=180,
                                  gripper_steps=25, arrive_hold_steps=10,
                                  position_tolerance=0.015, rotation_tolerance_deg=8.0):
    obs, _ = env.reset()

    instruction = getattr(env_cfg, "instruction", None) or "abs_ik_pick_place"
    if isinstance(instruction, dict):
        instruction = instruction.get("default", "abs_ik_pick_place")
    video_ctx = make_video_writers(env, env_cfg, instruction, save_videos, video_mode)

    frames = env.scene["frames"]
    eef_idx = frames.data.target_frame_names.index("eef_frame")
    eef_pos_w = frames.data.target_pos_w[:, eef_idx, :].cpu().clone()
    eef_quat_w = frames.data.target_quat_w[:, eef_idx, :].cpu().clone()
    target_tcp_quat_w = eef_quat_w.clone()

    pick_pos_w = read_object_pos_w(env, pick_object).cpu()
    place_pos_w = read_object_pos_w(env, place_object).cpu()
    robot = env.scene["robot"]
    robot_pos_w = robot.data.root_pos_w[:, :3].cpu().clone()
    robot_quat_w = robot.data.root_quat_w.cpu().clone()
    tcp2frankeef_translation = torch.tensor(args_cli.tcp2frankeef_translation, dtype=torch.float32).repeat(env.num_envs, 1)
    print(
        "T_TCP2FRANKEEF translation: "
        f"({tcp2frankeef_translation[0,0]:+.4f}, {tcp2frankeef_translation[0,1]:+.4f}, {tcp2frankeef_translation[0,2]:+.4f}) m"
    )

    pick_pos_robot = world_to_robot_frame(pick_pos_w, robot_pos_w, robot_quat_w)
    place_pos_robot = world_to_robot_frame(place_pos_w, robot_pos_w, robot_quat_w)
    print(f"{pick_object} world: ({pick_pos_w[0,0]:.3f}, {pick_pos_w[0,1]:.3f}, {pick_pos_w[0,2]:.3f})")
    print(f"{pick_object} robot: ({pick_pos_robot[0,0]:.3f}, {pick_pos_robot[0,1]:.3f}, {pick_pos_robot[0,2]:.3f})")
    initial_tcp_pos_w = eef_pos_w + quat_rotate(eef_quat_w, tcp2frankeef_translation)
    initial_tcp_quat_w = eef_quat_w.clone()

    print(f"{place_object} world: ({place_pos_w[0,0]:.3f}, {place_pos_w[0,1]:.3f}, {place_pos_w[0,2]:.3f})")
    print(f"{place_object} robot: ({place_pos_robot[0,0]:.3f}, {place_pos_robot[0,1]:.3f}, {place_pos_robot[0,2]:.3f})")
    print(pose_str('initial_eef', eef_pos_w, eef_quat_w))
    print(pose_str('initial_tcp', initial_tcp_pos_w, initial_tcp_quat_w))

    def offset_tensor(offset):
        return torch.tensor(offset, dtype=torch.float32).repeat(env.num_envs, 1)

    pre_grasp = pick_pos_w + offset_tensor(PRE_GRASP_OFFSET_W)
    grasp = pick_pos_w + offset_tensor(GRASP_OFFSET_W)
    post_grasp = pick_pos_w + offset_tensor(POST_GRASP_OFFSET_W)
    pre_place = place_pos_w + offset_tensor(PRE_PLACE_OFFSET_W)
    place = place_pos_w + offset_tensor(PLACE_OFFSET_W)
    post_place = place_pos_w + offset_tensor(POST_PLACE_OFFSET_W)

    action = torch.zeros(env.num_envs, 8, device=env.device)
    try:
        wp_kwargs = {
            "arrive_hold_steps": arrive_hold_steps,
            "position_tolerance": position_tolerance,
            "rotation_tolerance_deg": rotation_tolerance_deg,
        }
        obs = run_waypoint(env, robot, action, obs, "pre_grasp", pre_grasp, target_tcp_quat_w, 0.0, hold_steps, video_ctx, headless, tcp2frankeef_translation, **wp_kwargs)
        obs = run_waypoint(env, robot, action, obs, "open_gripper", pre_grasp, target_tcp_quat_w, 0.0, gripper_steps, video_ctx, headless, tcp2frankeef_translation, adaptive=False, **wp_kwargs)
        obs = run_waypoint(env, robot, action, obs, "grasp", grasp, target_tcp_quat_w, 0.0, hold_steps, video_ctx, headless, tcp2frankeef_translation, **wp_kwargs)
        obs = run_waypoint(env, robot, action, obs, "close_gripper", grasp, target_tcp_quat_w, 1.0, gripper_steps, video_ctx, headless, tcp2frankeef_translation, adaptive=False, **wp_kwargs)
        obs = run_waypoint(env, robot, action, obs, "post_grasp", post_grasp, target_tcp_quat_w, 1.0, hold_steps, video_ctx, headless, tcp2frankeef_translation, **wp_kwargs)
        obs = run_waypoint(env, robot, action, obs, "pre_place", pre_place, target_tcp_quat_w, 1.0, hold_steps, video_ctx, headless, tcp2frankeef_translation, **wp_kwargs)
        obs = run_waypoint(env, robot, action, obs, "place", place, target_tcp_quat_w, 1.0, hold_steps, video_ctx, headless, tcp2frankeef_translation, **wp_kwargs)
        obs = run_waypoint(env, robot, action, obs, "open_release", place, target_tcp_quat_w, 0.0, gripper_steps, video_ctx, headless, tcp2frankeef_translation, adaptive=False, **wp_kwargs)
        obs = run_waypoint(env, robot, action, obs, "post_place", post_place, target_tcp_quat_w, 0.0, hold_steps, video_ctx, headless, tcp2frankeef_translation, **wp_kwargs)
        obs = run_waypoint(env, robot, action, obs, "return_home", initial_tcp_pos_w, initial_tcp_quat_w, 0.0, hold_steps, video_ctx, headless, tcp2frankeef_translation, **wp_kwargs)
    finally:
        for vw in video_ctx[0] + video_ctx[1]:
            try:
                vw.release()
            except Exception:
                pass


def main():
    run_folder = args_cli.output_folder_name or get_timestamp()
    output_dir = os.path.join(PACKAGE_DIR, "output", "run_abs_ik_pick_place", run_folder)
    os.makedirs(output_dir, exist_ok=True)

    if args_cli.task_file and args_cli.tag:
        raise ValueError("--task-file cannot be combined with --tag.")

    if args_cli.task_file:
        register_full_scene_abs_ik_envs(
            args_cli.task_file,
            add_background=args_cli.add_background,
            force_light=args_cli.force_light,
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
        )
        try:
            print(f"Running {task_env}: '{env_cfg.instruction}'")
            run_abs_ik_pick_place_episode(
                env,
                env_cfg,
                pick_object=args_cli.pick_object,
                place_object=args_cli.place_object,
                save_videos=args_cli.save_videos,
                video_mode=args_cli.video_mode,
                headless=args_cli.headless,
                hold_steps=args_cli.hold_steps,
                gripper_steps=args_cli.gripper_steps,
                arrive_hold_steps=args_cli.arrive_hold_steps,
                position_tolerance=args_cli.position_tolerance,
                rotation_tolerance_deg=args_cli.rotation_tolerance_deg,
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
