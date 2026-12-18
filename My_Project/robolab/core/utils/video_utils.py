# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

import atexit
import logging
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import imageio.v2 as imageio
import numpy as np

logger = logging.getLogger(__name__)


class VideoWriter:
    """Streaming H.264 video writer.

    Pipes RGB frames to an ffmpeg subprocess (via imageio-ffmpeg) which encodes
    libx264/yuv420p with +faststart so the output plays in Chrome/Safari/Firefox.
    Memory is bounded by the encoder's lookahead, not by video length.
    """

    def __init__(self, video_path: str, fps: int, *, crf: int = 23, preset: str = "ultrafast", threads: int = 1):
        """Initialize video writer.

        Args:
            video_path: Path to output video file
            fps: Frames per second
            crf: H.264 constant-rate-factor quality. Lower is better/larger.
            preset: x264 preset.
            threads: ffmpeg encoder threads.
        """
        self.video_path = video_path
        self.fps = fps
        self.crf = int(crf)
        self.preset = str(preset)
        self.threads = int(threads)
        self._writer = None
        self._atexit_registered = True
        atexit.register(self.release)

    def write(self, frame: np.ndarray):
        if frame is None:
            print(f"No frame to write to video writer; nothing written to file '{self.video_path}'")
            return

        if self._writer is None:
            # macro_block_size=2 pads odd-dimensioned frames so libx264+yuv420p (even-only) is safe.
            # ultrafast/threads=1 keeps per-encoder CPU low so num_envs=10 doesn't oversubscribe.
            self._writer = imageio.get_writer(
                self.video_path,
                fps=self.fps,
                codec="libx264",
                pixelformat="yuv420p",
                macro_block_size=2,
                ffmpeg_params=[
                    "-filter_threads", "1",
                    "-preset", self.preset,
                    "-threads", str(self.threads),
                    "-crf", str(self.crf),
                    "-movflags", "+faststart",
                ],
            )

        self._writer.append_data(frame)

    def release(self):
        if self._writer is not None:
            try:
                self._writer.close()
            except Exception:
                logger.exception("Failed to close video writer for '%s'", self.video_path)
            self._writer = None
        if self._atexit_registered:
            atexit.unregister(self.release)
            self._atexit_registered = False

    def __del__(self):
        self.release()


@dataclass(frozen=True)
class _VideoSegment:
    camera: str
    turn: int | None
    path: Path
    frame_count: int


class StreamingTurnVideoRecorder:
    """Write synchronized camera frames to bounded per-turn MP4 segments.

    Segments are written below a recorder-owned temporary directory. Finalizing
    moves turn segments to the trial artifact directory and concatenates them
    without re-encoding. The recorder retains no raw frame arrays.
    """

    def __init__(
        self,
        spool_root: str | Path | None,
        *,
        fps: int = 30,
        crf: int = 23,
        preset: str = "ultrafast",
        threads: int = 1,
    ) -> None:
        root = None if spool_root is None else Path(spool_root)
        self._created_spool_root = root is not None and not root.exists()
        if root is not None:
            root.mkdir(parents=True, exist_ok=True)
        self._spool_root = root
        self.spool_dir = Path(
            tempfile.mkdtemp(
                prefix="lift2_video_",
                dir=None if root is None else str(root),
            )
        )
        self.fps = max(1.0, float(fps))
        self.crf = int(crf)
        self.preset = str(preset)
        self.threads = max(1, int(threads))
        self.total_frame_count = 0
        self._current_turn: int | None = None
        self._current_label = "prelude"
        self._writers: dict[str, VideoWriter] = {}
        self._current_counts: dict[str, int] = {}
        self._segments: dict[str, list[_VideoSegment]] = {}
        self._finalized_manifest: dict[str, Any] | None = None

    @property
    def current_turn(self) -> int | None:
        return self._current_turn

    @property
    def finalized(self) -> bool:
        return self._finalized_manifest is not None

    def start_turn(self, turn: int) -> None:
        if self.finalized:
            raise RuntimeError("Cannot start a turn after video finalization")
        self._close_current_segment()
        self._current_turn = int(turn)
        self._current_label = f"turn_{self._current_turn:02d}"

    def finish_turn(self) -> None:
        self._close_current_segment()
        self._current_turn = None
        self._current_label = "tail"

    def append(self, frames: dict[str, np.ndarray]) -> None:
        if self.finalized:
            raise RuntimeError("Cannot append frames after video finalization")
        wrote_frame = False
        for camera, frame in frames.items():
            if frame is None:
                continue
            writer = self._writers.get(camera)
            if writer is None:
                path = self.spool_dir / f"{self._current_label}_{camera}.mp4"
                writer = VideoWriter(
                    str(path),
                    self.fps,
                    crf=self.crf,
                    preset=self.preset,
                    threads=self.threads,
                )
                self._writers[camera] = writer
                self._current_counts[camera] = 0
            writer.write(np.ascontiguousarray(frame))
            self._current_counts[camera] += 1
            wrote_frame = True
        if wrote_frame:
            self.total_frame_count += 1

    def _close_current_segment(self) -> None:
        for camera, writer in tuple(self._writers.items()):
            writer.release()
            path = Path(writer.video_path)
            frame_count = self._current_counts.get(camera, 0)
            if frame_count > 0 and path.is_file() and path.stat().st_size > 0:
                segment = _VideoSegment(
                    camera=camera,
                    turn=self._current_turn,
                    path=path,
                    frame_count=frame_count,
                )
                self._segments.setdefault(camera, []).append(segment)
        self._writers.clear()
        self._current_counts.clear()

    def _remove_owned_spool_root(self) -> None:
        if not self._created_spool_root or self._spool_root is None:
            return
        try:
            self._spool_root.rmdir()
        except OSError:
            pass

    @staticmethod
    def _output_suffix(camera: str) -> str:
        return "" if camera == "rgb" else f"_{camera}"

    def _concat_segments(self, segments: list[_VideoSegment], output_path: Path) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if len(segments) == 1:
            # The completed segment and combined movie are identical. Keep
            # both public names without storing the MP4 twice on one volume.
            fd, name = tempfile.mkstemp(prefix=".video-", dir=output_path.parent)
            os.close(fd)
            temporary = Path(name)
            try:
                temporary.unlink()
                try:
                    os.link(segments[0].path, temporary)
                except OSError:
                    shutil.copy2(segments[0].path, temporary)
                os.replace(temporary, output_path)
            finally:
                temporary.unlink(missing_ok=True)
            return

        import imageio_ffmpeg

        concat_list = self.spool_dir / f"concat_{segments[0].camera}.txt"
        entries = []
        for segment in segments:
            escaped = segment.path.resolve().as_posix().replace("'", "'\\''")
            entries.append(f"file '{escaped}'")
        concat_list.write_text("\n".join(entries) + "\n", encoding="utf-8")
        temporary_output = output_path.with_name(f".{output_path.name}.part.mp4")
        command = [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(temporary_output),
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            temporary_output.unlink(missing_ok=True)
            raise RuntimeError(
                f"ffmpeg concat failed for {segments[0].camera}: "
                f"{result.stderr.strip()}"
            )
        temporary_output.replace(output_path)

    def finalize(self, output_dir: str | Path) -> dict[str, Any]:
        if self._finalized_manifest is not None:
            return self._finalized_manifest

        self._close_current_segment()
        destination = Path(output_dir)
        destination.mkdir(parents=True, exist_ok=True)
        outputs: dict[str, dict[str, Any]] = {}
        errors: list[str] = []

        for camera, segments in sorted(self._segments.items()):
            if not segments:
                continue
            suffix = self._output_suffix(camera)
            combined_path = destination / f"video_combined{suffix}.mp4"
            try:
                self._concat_segments(segments, combined_path)
            except Exception as exc:
                errors.append(str(exc))

            turn_outputs = []
            for segment in segments:
                if segment.turn is None:
                    continue
                turn_path = destination / f"video_turn_{segment.turn:02d}{suffix}.mp4"
                shutil.move(str(segment.path), str(turn_path))
                turn_outputs.append(
                    {
                        "turn": segment.turn,
                        "path": str(turn_path),
                        "frame_count": segment.frame_count,
                    }
                )
            outputs[camera] = {
                "combined_path": str(combined_path) if combined_path.is_file() else None,
                "frame_count": sum(segment.frame_count for segment in segments),
                "turns": turn_outputs,
            }

        manifest: dict[str, Any] = {
            "streaming": True,
            "fps": self.fps,
            "total_frame_count": self.total_frame_count,
            "cameras": outputs,
            "errors": errors,
        }
        self._finalized_manifest = manifest
        if not errors:
            shutil.rmtree(self.spool_dir)
            self._remove_owned_spool_root()
        return manifest

    def discard(self) -> None:
        self._close_current_segment()
        shutil.rmtree(self.spool_dir, ignore_errors=True)
        self._remove_owned_spool_root()
        if self._finalized_manifest is None:
            self._finalized_manifest = {
                "streaming": True,
                "fps": self.fps,
                "total_frame_count": self.total_frame_count,
                "cameras": {},
                "errors": [],
                "discarded": True,
            }
