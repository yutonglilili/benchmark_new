# SPDX-License-Identifier: Apache-2.0

"""Episode artifact writers shared by scripted execution."""

from __future__ import annotations

import csv
import os
import re

import cv2
import torch
import isaaclab.utils.math as math_utils

import robolab.constants
from robolab.core.observations.observation_utils import unpack_image_obs, unpack_viewport_cams
from robolab.core.utils.video_utils import VideoWriter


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


def write_robot_state(env, phase):
    logger = getattr(env, "_robolab_robot_state_logger", None)
    if logger is not None:
        logger.write(phase)


def make_video_writers(env, env_cfg, instruction, save_videos, video_mode):
    stem = re.sub(r"[^\w\s]", "", instruction).replace(" ", "_")
    fps = (
        1 / (env_cfg.sim.render_interval * env_cfg.sim.dt)
        if env_cfg is not None
        else 15
    )
    save_sensor = save_videos and video_mode in ("all", "sensor")
    save_viewport = save_videos and video_mode in ("all", "viewport")
    sensor_writers, viewport_writers = [], []
    for env_id in range(env.num_envs):
        suffix = f"_env{env_id}" if env.num_envs > 1 else ""
        if save_sensor:
            sensor_path = os.path.join(
                robolab.constants.get_output_dir(), f"{stem}{suffix}.mp4"
            )
            sensor_writers.append(VideoWriter(sensor_path, fps))
        if save_viewport:
            viewport_path = os.path.join(
                robolab.constants.get_output_dir(),
                f"{stem}{suffix}_viewport.mp4",
            )
            viewport_writers.append(
                VideoWriter(viewport_path, fps)
            )
    return sensor_writers, viewport_writers, save_sensor, save_viewport


def write_video_frames(obs, video_ctx, num_envs):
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


def show_camera(obs, headless):
    if not headless:
        image = unpack_image_obs(obs).get("combined_image")
        if image is not None:
            cv2.imshow("camera", cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
            cv2.waitKey(1)

