from __future__ import annotations

import os
import time
from collections import defaultdict

import h5py
import numpy as np
import torch


class TeleopEpisodeRecorder:
    """Small manual recorder for operator-controlled episodes."""

    def __init__(
        self,
        output_dir: str,
        *,
        filename: str = "teleop_data.hdf5",
        record_images: bool = False,
        record_image_views: str | list[str] | tuple[str, ...] = "saved",
        record_image_every: int = 2,
    ):
        self.output_dir = output_dir
        self.path = os.path.join(output_dir, filename)
        self.record_images = bool(record_images)
        self.record_image_views = _normalize_image_views(record_image_views)
        self.record_image_every = max(1, int(record_image_every))
        self.active = False
        self.episode_index = 0
        self._sample_index = 0
        self._buffers = defaultdict(list)
        os.makedirs(output_dir, exist_ok=True)

    def start(self):
        if self.active:
            return
        self._buffers = defaultdict(list)
        self._sample_index = 0
        self.active = True
        image_msg = ""
        if self.record_images:
            image_msg = f", images={self.record_image_views}, every={self.record_image_every} step(s)"
        print(f"[TeleopRecorder] start demo_{self.episode_index}{image_msg}")

    def stop_and_save(self):
        if not self.active:
            return
        self.active = False
        if not self._buffers.get("actions"):
            print("[TeleopRecorder] no samples; skip save")
            self._buffers = defaultdict(list)
            return
        self._write_episode()
        print(f"[TeleopRecorder] saved demo_{self.episode_index} -> {self.path}")
        self.episode_index += 1
        self._buffers = defaultdict(list)

    def discard(self, reason: str = "discard"):
        if self.active or self._buffers:
            sample_count = len(self._buffers.get("actions", []))
            print(f"[TeleopRecorder] {reason}; discarded {sample_count} samples from demo_{self.episode_index}")
        self.active = False
        self._buffers = defaultdict(list)

    def should_record_image_this_step(self) -> bool:
        return self.active and self.record_images and self._sample_index % self.record_image_every == 0

    def record_step(self, env, action: torch.Tensor, obs=None, image=None):
        if not self.active:
            return
        robot = env.scene["robot"]
        self._buffers["actions"].append(_to_numpy(action))
        self._buffers["joint_pos"].append(_to_numpy(robot.data.joint_pos))
        self._buffers["joint_vel"].append(_to_numpy(robot.data.joint_vel))
        self._buffers["root_pos_w"].append(_to_numpy(robot.data.root_pos_w))
        self._buffers["root_quat_w"].append(_to_numpy(robot.data.root_quat_w))
        self._buffers["body_pos_w"].append(_to_numpy(robot.data.body_pos_w))
        self._buffers["body_quat_w"].append(_to_numpy(robot.data.body_quat_w))
        if self.record_images and image is not None and self._sample_index % self.record_image_every == 0:
            if isinstance(image, dict):
                for name in self.record_image_views:
                    frame = image.get(name)
                    if frame is not None:
                        self._buffers[f"{name}_rgb"].append(np.asarray(frame, dtype=np.uint8))
            else:
                self._buffers["viewport_rgb"].append(np.asarray(image, dtype=np.uint8))
        self._sample_index += 1

    def close(self):
        if self.active:
            self.discard("close without save")

    def _write_episode(self):
        with h5py.File(self.path, "a") as handle:
            data_group = handle.require_group("data")
            demo_name = f"demo_{self.episode_index}"
            if demo_name in data_group:
                del data_group[demo_name]
            group = data_group.create_group(demo_name)
            group.attrs["timestamp"] = time.strftime("%Y-%m-%d %H:%M:%S")
            group.attrs["num_samples"] = len(self._buffers["actions"])
            group.attrs["record_images"] = bool(self.record_images)
            group.attrs["record_image_views"] = ",".join(self.record_image_views)
            group.attrs["record_image_every"] = int(self.record_image_every)
            for key, values in self._buffers.items():
                if not values:
                    continue
                arr = np.stack(values, axis=0)
                kwargs = {}
                if key.endswith("_rgb") or key == "viewport_rgb":
                    kwargs = {"compression": "gzip", "compression_opts": 2}
                group.create_dataset(key, data=arr, **kwargs)
            data_group.attrs["total"] = int(data_group.attrs.get("total", 0)) + len(self._buffers["actions"])


def _normalize_image_views(views):
    if views == "all_views":
        return ("saved", "teleop", "all")
    if isinstance(views, str):
        return (views,)
    normalized = tuple(str(view) for view in views)
    return normalized or ("saved",)


def _to_numpy(value):
    if isinstance(value, torch.Tensor):
        return value.detach().cpu().numpy()
    return np.asarray(value)

