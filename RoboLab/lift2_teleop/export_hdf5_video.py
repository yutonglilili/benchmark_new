# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import h5py
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.core.utils.video_utils import VideoWriter  # noqa: E402

PREFERRED_IMAGE_KEYS = (
    "viewport_rgb",
    "teleop_rgb",
    "saved_rgb",
    "all_rgb",
    "rgb",
    "images",
    "frames",
)


def _demo_names(data_group):
    return sorted(
        (name for name in data_group.keys() if name.startswith("demo_")),
        key=lambda name: int(name.split("_", 1)[1]) if name.split("_", 1)[1].isdigit() else name,
    )


def _dataset_summary(group):
    lines = []
    for key in group.keys():
        value = group[key]
        if isinstance(value, h5py.Dataset):
            lines.append(f"  {key}: shape={value.shape}, dtype={value.dtype}")
        else:
            lines.append(f"  {key}/")
    return "\n".join(lines)


def _looks_like_image_dataset(dataset: h5py.Dataset) -> bool:
    shape = dataset.shape
    if dataset.dtype != np.uint8 or shape[-1] not in (3, 4):
        return False
    if len(shape) == 4:
        _, height, width, _ = shape
        return height >= 16 and width >= 16
    if len(shape) == 5:
        _, _, height, width, _ = shape
        return height >= 16 and width >= 16
    return False


def _resolve_image_key(demo_group, image_key: str) -> str:
    if image_key != "auto":
        if image_key not in demo_group:
            raise KeyError(f"Image dataset '{image_key}' not found in demo. Available datasets:\n{_dataset_summary(demo_group)}")
        dataset = demo_group[image_key]
        if not isinstance(dataset, h5py.Dataset) or not _looks_like_image_dataset(dataset):
            raise ValueError(f"Dataset '{image_key}' is not an RGB/RGBA image sequence. Available datasets:\n{_dataset_summary(demo_group)}")
        return image_key

    for key in PREFERRED_IMAGE_KEYS:
        dataset = demo_group.get(key)
        if isinstance(dataset, h5py.Dataset) and _looks_like_image_dataset(dataset):
            return key

    for key, dataset in demo_group.items():
        if isinstance(dataset, h5py.Dataset) and _looks_like_image_dataset(dataset):
            return key

    raise ValueError(
        "No image sequence dataset found in this demo. This HDF5 probably was collected without --record-images.\n"
        f"Available datasets:\n{_dataset_summary(demo_group)}"
    )


def _iter_frames(dataset: h5py.Dataset, env_id: int):
    shape = dataset.shape
    for idx in range(shape[0]):
        frame = dataset[idx]
        if frame.ndim == 4:
            if env_id < 0 or env_id >= frame.shape[0]:
                raise IndexError(f"env_id {env_id} out of range for image dataset shape {shape}")
            frame = frame[env_id]
        if frame.shape[-1] == 4:
            frame = frame[..., :3]
        if frame.dtype != np.uint8:
            frame = np.clip(frame, 0, 255).astype(np.uint8)
        yield frame


def _export_one(hdf5_path: str, episode: int, image_key: str, output_video: str, fps: float, env_id: int):
    with h5py.File(hdf5_path, "r") as handle:
        data = handle.get("data")
        if data is None:
            raise ValueError(f"No /data group found in {hdf5_path}")
        demo_name = f"demo_{episode}"
        if demo_name not in data:
            raise ValueError(f"{demo_name} not found. Available demos: {_demo_names(data)}")
        demo = data[demo_name]
        resolved_key = _resolve_image_key(demo, image_key)
        dataset = demo[resolved_key]
        os.makedirs(os.path.dirname(os.path.abspath(output_video)), exist_ok=True)
        writer = VideoWriter(output_video, fps=fps)
        count = 0
        try:
            for frame in _iter_frames(dataset, env_id):
                writer.write(frame)
                count += 1
        finally:
            writer.release()
    print(f"[HDF5Video] wrote {count} frames from {demo_name}/{resolved_key} -> {output_video}")


def _default_output_path(hdf5_path: str, episode: int, image_key: str) -> str:
    stem = "auto" if image_key == "auto" else image_key
    return os.path.join(os.path.dirname(os.path.abspath(hdf5_path)), f"demo_{episode}_{stem}.mp4")


def main():
    parser = argparse.ArgumentParser(description="Export stored RGB frames from teleop_data.hdf5 directly to MP4.")
    parser.add_argument("--hdf5", required=True, help="Path to teleop_data.hdf5.")
    parser.add_argument("--episode", type=int, default=0, help="Export /data/demo_<episode>.")
    parser.add_argument("--image-key", default="auto", help="Image dataset name, e.g. viewport_rgb. Default: auto.")
    parser.add_argument("--output-video", default=None, help="Output MP4 path. Default: next to HDF5.")
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--env-id", type=int, default=0, help="Env index if images are stored as (T, N, H, W, C).")
    args = parser.parse_args()

    hdf5_path = os.path.abspath(args.hdf5)
    output_video = args.output_video or _default_output_path(hdf5_path, args.episode, args.image_key)
    _export_one(hdf5_path, args.episode, args.image_key, output_video, args.fps, args.env_id)


if __name__ == "__main__":
    main()
