# Lift2 Teleoperation

Standalone keyboard and Meta Quest teleoperation tools for RoboLab Lift2.

## Run

From the RoboLab root:

```bash
python lift2_teleop/run_lift2_teleop.py --mode relative_ik --stream --quest
```

On a remote/headless machine, add --no-video-preview and use the browser UI instead of the local OpenCV window.

If no task is selected, the script uses:

```text
robolab/lyt_tasks/test_tasks/kitchen_pnp_lift2.py
```

For a custom full-scene Lift2 task:

```bash
python lift2_teleop/run_lift2_teleop.py --task-file path/to/task.py --mode relative_ik --stream --quest
```

## Controls

Local keyboard:

- Left arm: `W/S`, `A/D`, `Q/E`, `Z/C`, `X` gripper toggle.
- Right arm: `U/J`, `H/K`, `Y/I`, `B/M`, `N` gripper toggle.
- Global: `Enter` start recording, `Backspace` stop/save, `R` reset, `Esc` quit.

Quest:

- Left/right trigger enables pose-follow for the matching arm.
- Left/right squeeze closes the matching gripper.
- Left stick moves the mobile base in XY; right stick horizontal rotates the base.
- Hold X for fine base mode, where the left stick snaps to forward/back/left/right.
- A starts recording; B saves the active demo.
- Y fully resets the scene and discards any active unsaved demo.

## Output

Manual recording writes:

```text
output/lift2_teleop/<timestamp>/<task_env>/teleop_data.hdf5
```

Each demo contains `actions` plus robot joint/root/body state. With `--record-images`, camera frames default to EBench-style separate H264 MP4 sidecar files for `head_camera`, `left_wrist_camera`, and `right_wrist_camera` under `videos/`; the HDF5 demo stores the relative video path metadata. Use `--record-image-format rgb` only when raw RGB arrays are explicitly needed.

## Replay

Replay a saved teleop demo by feeding its recorded `actions` back into the same task and saving an observation video:

```bash
python lift2_teleop/replay_teleop_data.py \
  --task-file robolab/lyt_tasks/test_tasks/kitchen_orange_plate_lift2.py \
  --mode relative_ik \
  --hdf5 output/lift2_teleop/<run>/<task_env>/teleop_data.hdf5 \
  --episode 0 \
  --video-view saved \
  --headless
```

`--record-image-view ebench` records separate head/left-wrist/right-wrist videos. `saved` records the head and wrist camera mosaic, `teleop` records the two third-person views, and `all` records all five views. The default video settings are 640x480, 30 FPS, H264 CRF 21; tune them with `--record-video-width`, `--record-video-height`, `--record-video-fps`, and `--record-video-crf`.
