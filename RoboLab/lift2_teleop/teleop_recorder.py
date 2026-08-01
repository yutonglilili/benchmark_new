from __future__ import annotations

import os
import time
from collections import defaultdict

import h5py
import numpy as np
import torch

from robolab.core.utils.video_utils import VideoWriter

try:
    import cv2
except ModuleNotFoundError:
    cv2 = None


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
        record_image_format: str = "h264",
        record_image_quality: int = 80,
        record_video_width: int = 640,
        record_video_height: int = 480,
        record_video_fps: int = 30,
        record_video_crf: int = 21,
        status_callback=None,
    ):
        self.output_dir = output_dir
        self.path = os.path.join(output_dir, filename)
        self.record_images = bool(record_images)
        self.record_image_views = _normalize_image_views(record_image_views)
        self.record_image_every = max(1, int(record_image_every))
        self.record_image_format = str(record_image_format).lower()
        if self.record_image_format == "jpeg":
            self.record_image_format = "jpg"
        if self.record_image_format == "mp4":
            self.record_image_format = "h264"
        if self.record_image_format not in ("h264", "jpg", "rgb"):
            raise ValueError(f"Unsupported record_image_format: {record_image_format!r}")
        if self.record_images and self.record_image_format in ("h264", "jpg") and cv2 is None:
            raise RuntimeError("OpenCV is required for compressed image recording. Use --record-image-format rgb to store raw RGB.")
        self.record_image_quality = int(np.clip(int(record_image_quality), 1, 100))
        self.record_video_width = max(2, int(record_video_width))
        self.record_video_height = max(2, int(record_video_height))
        self.record_video_fps = max(1, int(record_video_fps))
        self.record_video_crf = int(np.clip(int(record_video_crf), 0, 51))
        self.active = False
        self.episode_index = 0
        self._sample_index = 0
        self._buffers = defaultdict(list)
        self._video_writers = {}
        self._video_paths = {}
        self._status_callback = status_callback
        os.makedirs(output_dir, exist_ok=True)

    def _emit_status(self, message: str, *, phase: str = "record", **fields):
        if self._status_callback is None:
            return
        try:
            self._status_callback(message, phase=phase, **fields)
        except Exception:
            pass

    @property
    def current_demo_name(self) -> str:
        return f"demo_{self.episode_index}"

    @property
    def sample_count(self) -> int:
        return len(self._buffers.get("actions", []))

    def start(self):
        if self.active:
            self._emit_status(
                f"A pressed: already recording {self.current_demo_name} ({self.sample_count} samples)",
                phase="recording",
                recording=True,
                demo=self.current_demo_name,
                samples=self.sample_count,
            )
            return
        self._buffers = defaultdict(list)
        self._video_writers = {}
        self._video_paths = {}
        self._sample_index = 0
        self.active = True
        image_msg = ""
        if self.record_images:
            image_msg = (
                f", images={self.record_image_views}, every={self.record_image_every} step(s), "
                f"format={self.record_image_format}, quality={self.record_image_quality}, "
                f"video={self.record_video_width}x{self.record_video_height}@{self.record_video_fps}fps crf={self.record_video_crf}"
            )
        print(f"[TeleopRecorder] start demo_{self.episode_index}{image_msg}")
        self._emit_status(
            f"A pressed: recording demo_{self.episode_index}",
            phase="recording",
            recording=True,
            demo=self.current_demo_name,
            samples=0,
        )

    def stop_and_save(self):
        if not self.active:
            self._emit_status("B pressed: no active recording to save", phase="warning", recording=False, samples=self.sample_count)
            return
        self.active = False
        self._close_video_writers()
        if not self._buffers.get("actions"):
            print("[TeleopRecorder] no samples; skip save")
            self._emit_status("B pressed: no samples to save", phase="warning", recording=False, samples=0)
            self._delete_video_files()
            self._buffers = defaultdict(list)
            self._video_paths = {}
            return
        sample_count = len(self._buffers["actions"])
        demo_name = self.current_demo_name
        self._emit_status(
            f"B pressed: saving {demo_name} ({sample_count} samples)",
            phase="saving",
            recording=False,
            demo=demo_name,
            samples=sample_count,
            save_progress=0.0,
        )
        self._write_episode()
        video_msg = ""
        if self._video_paths:
            rel_paths = [os.path.relpath(path, self.output_dir) for path in self._video_paths.values()]
            video_msg = f", videos={rel_paths}"
        print(f"[TeleopRecorder] saved demo_{self.episode_index} -> {self.path}{video_msg}")
        self._emit_status(
            f"Saved {demo_name} -> {self.path}{video_msg}",
            phase="saved",
            recording=False,
            demo=demo_name,
            samples=sample_count,
            save_progress=1.0,
            path=self.path,
        )
        self.episode_index += 1
        self._buffers = defaultdict(list)
        self._video_paths = {}

    def discard(self, reason: str = "discard"):
        if self.active or self._buffers:
            sample_count = len(self._buffers.get("actions", []))
            print(f"[TeleopRecorder] {reason}; discarded {sample_count} samples from demo_{self.episode_index}")
            self._emit_status(
                f"Discarded demo_{self.episode_index}: {reason} ({sample_count} samples)",
                phase="discarded",
                recording=False,
                demo=self.current_demo_name,
                samples=sample_count,
            )
        self.active = False
        self._close_video_writers()
        self._delete_video_files()
        self._buffers = defaultdict(list)
        self._video_paths = {}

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
                        self._record_image_frame(name, frame)
            else:
                self._record_image_frame("viewport", image)
        self._sample_index += 1

    def close(self):
        if self.active:
            self.discard("close without save")

    def _record_image_frame(self, name: str, frame):
        rgb = np.asarray(frame, dtype=np.uint8)
        if self.record_image_format == "h264":
            writer = self._video_writer(name)
            writer.write(self._resize_video_frame(name, rgb))
            return
        if self.record_image_format == "rgb":
            self._buffers[f"{name}_rgb"].append(rgb)
            return
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        ok, encoded = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, int(self.record_image_quality)])
        if not ok:
            raise RuntimeError(f"Failed to JPEG-encode image view {name!r}")
        self._buffers[f"{name}_jpg"].append(np.asarray(encoded, dtype=np.uint8).reshape(-1))

    def _video_frame_size(self, name: str) -> tuple[int, int]:
        if name == "quest":
            return self.record_video_width * 3, self.record_video_height
        return self.record_video_width, self.record_video_height

    def _resize_video_frame(self, name: str, rgb: np.ndarray) -> np.ndarray:
        width, height = self._video_frame_size(name)
        if rgb.shape[1] == width and rgb.shape[0] == height:
            return rgb
        return cv2.resize(rgb, (width, height), interpolation=cv2.INTER_AREA)

    def _video_writer(self, name: str) -> VideoWriter:
        name = str(name)
        writer = self._video_writers.get(name)
        if writer is not None:
            return writer
        video_dir = os.path.join(self.output_dir, "videos")
        os.makedirs(video_dir, exist_ok=True)
        video_path = os.path.join(video_dir, f"{self.current_demo_name}_{name}.mp4")
        writer = VideoWriter(video_path, fps=self.record_video_fps, crf=self.record_video_crf)
        self._video_writers[name] = writer
        self._video_paths[name] = video_path
        self._emit_status(
            f"Recording H264 video {os.path.relpath(video_path, self.output_dir)} "
            f"({self.record_video_width}x{self.record_video_height}@{self.record_video_fps}fps, crf={self.record_video_crf})",
            phase="recording",
            recording=True,
            demo=self.current_demo_name,
            samples=self.sample_count,
        )
        return writer

    def _close_video_writers(self):
        for writer in self._video_writers.values():
            writer.release()
        self._video_writers = {}

    def _delete_video_files(self):
        for path in self._video_paths.values():
            try:
                if path and os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass

    def _write_episode(self):
        with h5py.File(self.path, "a") as handle:
            data_group = handle.require_group("data")
            demo_name = self.current_demo_name
            if demo_name in data_group:
                del data_group[demo_name]
            group = data_group.create_group(demo_name)
            group.attrs["timestamp"] = time.strftime("%Y-%m-%d %H:%M:%S")
            group.attrs["num_samples"] = len(self._buffers["actions"])
            group.attrs["record_images"] = bool(self.record_images)
            group.attrs["record_image_views"] = ",".join(self.record_image_views)
            group.attrs["record_image_every"] = int(self.record_image_every)
            group.attrs["record_image_format"] = self.record_image_format
            group.attrs["record_image_quality"] = int(self.record_image_quality)
            group.attrs["record_video_width"] = int(self.record_video_width)
            group.attrs["record_video_height"] = int(self.record_video_height)
            group.attrs["record_video_fps"] = int(self.record_video_fps)
            group.attrs["record_video_crf"] = int(self.record_video_crf)
            for view_name, video_path in self._video_paths.items():
                group.attrs[f"{view_name}_video_path"] = os.path.relpath(video_path, self.output_dir)
                group.attrs[f"{view_name}_video_encoding"] = "h264"
            items = [(key, values) for key, values in self._buffers.items() if values]
            total_items = max(1, len(items))
            for index, (key, values) in enumerate(items, start=1):
                self._emit_status(
                    f"Saving {demo_name}: writing {key} ({index}/{total_items})",
                    phase="saving",
                    recording=False,
                    demo=demo_name,
                    samples=len(self._buffers["actions"]),
                    save_progress=(index - 1) / total_items,
                    dataset=key,
                )
                if key.endswith("_jpg"):
                    dtype = h5py.vlen_dtype(np.dtype("uint8"))
                    dataset = group.create_dataset(key, (len(values),), dtype=dtype)
                    dataset[:] = values
                    dataset.attrs["image_encoding"] = "jpeg"
                    dataset.attrs["jpeg_quality"] = int(self.record_image_quality)
                else:
                    arr = np.stack(values, axis=0)
                    kwargs = {}
                    if key.endswith("_rgb") or key == "viewport_rgb":
                        kwargs = {"compression": "gzip", "compression_opts": 2}
                    group.create_dataset(key, data=arr, **kwargs)
                self._emit_status(
                    f"Saving {demo_name}: wrote {key} ({index}/{total_items})",
                    phase="saving",
                    recording=False,
                    demo=demo_name,
                    samples=len(self._buffers["actions"]),
                    save_progress=index / total_items,
                    dataset=key,
                )
            data_group.attrs["total"] = int(data_group.attrs.get("total", 0)) + len(self._buffers["actions"])


def _normalize_image_views(views):
    aliases = {
        "ebench": ("head_camera", "left_wrist_camera", "right_wrist_camera", "quest"),
        "all_views": (
            "head_camera",
            "left_wrist_camera",
            "right_wrist_camera",
            "quest",
            "over_shoulder_left_camera",
            "egocentric_mirrored_camera",
            "saved",
            "teleop",
            "all",
        ),
    }
    if isinstance(views, str):
        return aliases.get(views, (views,))
    normalized = []
    for view in views:
        normalized.extend(aliases.get(str(view), (str(view),)))
    return tuple(dict.fromkeys(normalized)) or aliases["ebench"]


def _to_numpy(value):
    if isinstance(value, torch.Tensor):
        return value.detach().cpu().numpy()
    return np.asarray(value)

