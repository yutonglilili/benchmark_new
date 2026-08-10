# Lift2 Teleoperation

Standalone keyboard and Meta Quest teleoperation tools for RoboLab Lift2.

## Run

From the RoboLab root:

```bash
python lift2_teleop/run_lift2_teleop.py --mode relative_ik --stream --quest
```

On a remote/headless machine, add --no-video-preview and use the browser UI instead of the local OpenCV window.

If OpenCV reports that HighGUI/`cvWaitKey` is not implemented, run with the browser keyboard channel:

```bash
python lift2_teleop/run_lift2_teleop.py \
  --task-file path/to/task.py \
  --mode absolute_ik \
  --stream \
  --no-video-preview \
  --no-monitor
```

Open `http://127.0.0.1:8080/` on the same machine, or use the server address from another machine, click `Connect`, and keep the page focused while sending keyboard commands.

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

`run_lift2_teleop.py` is the original full episode collector: it retains the arm and Quest controls above and records complete HDF5 episodes. Waypoint capture is intentionally handled by the separate script below.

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

## Fixed-scene waypoint capture

Waypoint capture is a separate script. It does not create HDF5 episodes and defaults to the same `relative_ik` arm control used by `run_lift2_teleop.py`; pass `--action-mode absolute_ik` only when that behavior is explicitly wanted. In Quest mode, `X` atomically saves both arms together with the shared base pose and complete joint position/velocity snapshot, `A` lowers joint4 by one preset, `B` raises it by one preset, and `Y` resets the scene. A lift command at the lowest/highest preset is ignored. Use `--mode keyboard` to disable Quest input; then `P` saves a left-arm point, `O` saves a right-arm point, and `R` resets. Keyboard collection uses a trigger-like clutch: an arm is released while its motion keys are held and latches its joint pose when they are released. Its default arm and base speeds are 3x the earlier collector defaults. Arrow keys move the base in local XY, `[` turns left, and `]` turns right. Number keys `1`/`2`/`3` move lift joint4 to `0.10`/`0.28`/`0.46` m; override these presets with `--lift-heights LOW MID HIGH`.

Quest capture:

```bash
python lift2_teleop/collect_lift2_waypoints.py \
  --task-file robolab/lyt_tasks/test_tasks/cup_from_rack_waypoint_lift2.py \
  --mode quest \
  --waypoint-output assets/skill_library/waypoint/cup_from_rack.json \
  --waypoint-skill-id cup_from_rack \
  --waypoint-reference cup \
  --waypoint-reference-prim /root/kitchen/model_Kitchen_Cup_B09G2WNN61_White_69323
```

Keyboard capture (for a host with GUI-enabled OpenCV):

```bash
python lift2_teleop/collect_lift2_waypoints.py \
  --mode keyboard \
  --task-file robolab/lyt_tasks/test_tasks/cup_from_rack_waypoint_lift2.py \
  --waypoint-output assets/skill_library/waypoint/cup_from_rack.json \
  --waypoint-skill-id cup_from_rack \
  --waypoint-reference cup \
  --waypoint-reference-prim /root/kitchen/model_Kitchen_Cup_B09G2WNN61_White_69323
```

On a headless machine, add `--stream` to keyboard mode and use the browser keyboard page. The page can switch among robot-following third-person views, the head-plus-wrists mosaic, all five views, and individual head/left-wrist/right-wrist cameras. The JSON is written after every capture, so stopping the process does not discard already saved points.

Every point stores its own arm (`left` or `right`), TCP world pose, TCP pose relative to the reference object, base world/reference pose, joint4 lift position, gripper state, and maximum IK steps. Quest X creates a left/right pair with the same `capture_group`, base snapshot, `joint_names`, `joint_positions`, and `joint_velocities`. `waypoint_skill(...)` uses the first point's `base_reference` by default: it resolves the current reference-object pose, calls the existing `navigate_to_pose` planner for that captured base pose, moves joint4 to each recorded lift position while holding both arm joints, and then executes each recorded waypoint in JSON order on the arm stored by that waypoint. Legacy files without the new snapshot fields remain loadable. The upper-body executor still replays `tcp_world`, so object randomization remains out of scope for this fixed-scene stage.

Task usage:

```python
skill_plan = [
    waypoint_skill(
        SKILL_PATH,
        navigate=True,
        linear_speed=0.5,
        final_xy_tolerance=0.05,
        final_yaw_tolerance_deg=5.0,
    )
]
```

Set `navigate=False` only when the task guarantees that the base already starts at the captured pose. Do not pass an `arm` to a mixed-arm skill; the executor takes the arm from each waypoint. Other keyword arguments on `waypoint_skill` are forwarded to the existing navigation executor.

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
