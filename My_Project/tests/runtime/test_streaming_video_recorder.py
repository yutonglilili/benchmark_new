from __future__ import annotations

import gc
import weakref
from types import SimpleNamespace

import imageio.v2 as imageio
import numpy as np
import pytest

from robolab.core.utils.video_utils import StreamingTurnVideoRecorder
from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime


def _frame(value: int) -> np.ndarray:
    return np.full((16, 16, 3), value, dtype=np.uint8)


def _video_frame_count(path) -> int:
    reader = imageio.get_reader(path)
    try:
        return int(reader.count_frames())
    finally:
        reader.close()


def test_streaming_turn_recorder_writes_turns_and_combined_without_raw_buffer(
    tmp_path,
):
    recorder = StreamingTurnVideoRecorder(tmp_path / "spool", fps=30)
    spool_dir = recorder.spool_dir

    prelude = _frame(1)
    prelude_ref = weakref.ref(prelude)
    recorder.append({"ego": prelude})
    del prelude
    recorder.append({"ego": _frame(2)})
    gc.collect()
    assert prelude_ref() is None

    recorder.finish_turn()

    recorder.start_turn(0)
    for value in (3, 4, 5):
        recorder.append({"ego": _frame(value), "left_wrist": _frame(value + 10)})
    recorder.finish_turn()

    recorder.start_turn(1)
    for value in (6, 7):
        recorder.append({"ego": _frame(value), "left_wrist": _frame(value + 10)})
    recorder.finish_turn()

    output_dir = tmp_path / "trial"
    manifest = recorder.finalize(output_dir)

    assert manifest["errors"] == []
    assert manifest["total_frame_count"] == 7
    assert manifest["cameras"]["ego"]["frame_count"] == 7
    assert manifest["cameras"]["left_wrist"]["frame_count"] == 5
    assert _video_frame_count(output_dir / "video_turn_00_ego.mp4") == 3
    assert _video_frame_count(output_dir / "video_turn_01_ego.mp4") == 2
    assert _video_frame_count(output_dir / "video_combined_ego.mp4") == 7
    assert _video_frame_count(output_dir / "video_combined_left_wrist.mp4") == 5
    assert not spool_dir.exists()


def test_streaming_turn_recorder_finalize_is_idempotent(tmp_path):
    spool_root = tmp_path / "spool"
    recorder = StreamingTurnVideoRecorder(spool_root, fps=30)
    recorder.start_turn(0)
    recorder.append({"rgb": _frame(7)})
    recorder.finish_turn()

    output_dir = tmp_path / "trial"
    first = recorder.finalize(output_dir)
    second = recorder.finalize(output_dir)

    assert second == first
    assert _video_frame_count(output_dir / "video_turn_00.mp4") == 1
    assert _video_frame_count(output_dir / "video_combined.mp4") == 1
    assert (output_dir / "video_turn_00.mp4").samefile(output_dir / "video_combined.mp4")
    assert not spool_root.exists()


def test_streaming_turn_recorder_discard_removes_owned_spool(tmp_path):
    recorder = StreamingTurnVideoRecorder(tmp_path / "spool", fps=30)
    spool_dir = recorder.spool_dir
    recorder.start_turn(0)
    recorder.append({"ego": _frame(9)})

    recorder.discard()

    assert not spool_dir.exists()
    assert recorder.finalized


def _runtime_without_isaac() -> IsaacLift2Runtime:
    runtime = object.__new__(IsaacLift2Runtime)
    runtime.evaluation_mode = "fast"
    runtime._record_frames = False
    runtime._record_wrist = False
    runtime._stream_video_recorder = None
    runtime._stream_retain_turn_frames = False
    runtime._stream_buffer_start_index = 0
    runtime._video_frame_count = 0
    runtime._video_frame_buffers = {
        "rgb": [],
        "ego": [],
        "left_wrist": [],
        "right_wrist": [],
    }
    runtime._frame_buffer = runtime._video_frame_buffers["ego"]
    runtime._wrist_frame_buffer = runtime._video_frame_buffers["left_wrist"]
    values = {
        "head_camera": 1,
        "left_wrist_camera": 2,
        "right_wrist_camera": 3,
    }
    runtime._camera_rgb = lambda name: _frame(values[name])
    return runtime


@pytest.mark.parametrize("floating", [False, True])
def test_video_reads_only_rgb_and_preserves_pixels(floating):
    runtime = _runtime_without_isaac()
    del runtime._camera_rgb
    pixels = np.full((1, 16, 16, 4), 127, dtype=np.uint8)
    pixels[..., 3] = 255
    if floating:
        pixels = pixels.astype(np.float32) / 255.0

    runtime._camera = lambda name: SimpleNamespace(
        # Model TiledCamera's direct RGBA annotator. No data.output/depth,
        # camera poses or intrinsics may be read while recording RGB.
        cfg=SimpleNamespace(height=16, width=16),
        _annotators={'rgba': SimpleNamespace(get_data=lambda: pixels)},
    )
    # No camera poses or intrinsics are supplied: RGB recording needs neither.
    runtime._record_frame()
    for name in ("ego", "left_wrist", "right_wrist"):
        frame = runtime._video_frame_buffers[name][0]
        assert frame.dtype == np.uint8
        np.testing.assert_array_equal(frame, _frame(127))
    pixels[:] = 0
    np.testing.assert_array_equal(runtime._video_frame_buffers["ego"][0], _frame(127))


def test_lift2_streaming_capture_does_not_accumulate_runtime_frames(tmp_path):
    runtime = _runtime_without_isaac()
    runtime.start_streaming_video_capture(tmp_path / "spool")
    runtime.enable_video_capture(True, clear=True)
    runtime.start_streaming_video_turn(0)

    for _ in range(20):
        runtime._record_frame()

    assert runtime.get_video_frame_count() == 21
    assert all(not frames for frames in runtime._video_frame_buffers.values())

    runtime.finish_streaming_video_turn()
    manifest = runtime.finalize_streaming_video_capture(tmp_path / "trial")

    assert manifest is not None
    assert manifest["errors"] == []
    assert manifest["cameras"]["ego"]["frame_count"] == 21
    assert manifest["cameras"]["left_wrist"]["frame_count"] == 21
    assert manifest["cameras"]["right_wrist"]["frame_count"] == 21


def test_lift2_video_differencing_retains_only_current_turn(tmp_path):
    runtime = _runtime_without_isaac()
    runtime.start_streaming_video_capture(
        tmp_path / "spool",
        retain_turn_frames=True,
    )
    runtime.enable_video_capture(True, clear=True)
    runtime.start_streaming_video_turn(0)
    frame_start = runtime.get_video_frame_count()

    runtime._record_frame()
    runtime._record_frame()
    frame_end = runtime.get_video_frame_count()

    assert len(runtime.get_video_frames_range(frame_start, frame_end)) == 2
    assert len(runtime.get_wrist_video_frames_range(frame_start, frame_end)) == 2

    runtime.finish_streaming_video_turn()
    runtime.start_streaming_video_turn(1)

    assert all(not frames for frames in runtime._video_frame_buffers.values())
    runtime.discard_streaming_video_capture()
