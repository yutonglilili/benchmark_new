# Fixed-scene waypoint skills

This directory contains JSON files captured with `lift2_teleop/run_lift2_teleop.py`.

Capture the hanging-cup skill:

```bash
python lift2_teleop/run_lift2_teleop.py \
  --task-file robolab/lyt_tasks/test_tasks/cup_from_rack_waypoint_lift2.py \
  --mode absolute_ik \
  --waypoint-output assets/skill_library/waypoint/cup_from_rack.json \
  --waypoint-skill-id cup_from_rack \
  --waypoint-arm left \
  --waypoint-reference cup \
  --waypoint-reference-prim /root/kitchen/model_Kitchen_Cup_B09G2WNN61_White_69323
```

Capture the refrigerator-opening skill:

```bash
python lift2_teleop/run_lift2_teleop.py \
  --task-file robolab/lyt_tasks/test_tasks/open_fridge_waypoint_lift2.py \
  --mode absolute_ik \
  --waypoint-output assets/skill_library/waypoint/open_fridge.json \
  --waypoint-skill-id open_fridge \
  --waypoint-arm left \
  --waypoint-reference fridge \
  --waypoint-reference-prim /root/kitchen/model_fridge
```

Move the selected arm with the existing teleop controls. Stop at each desired pose and press `P` once. The JSON is updated immediately. Gripper state is captured together with every waypoint.

Execute either task with the existing absolute-IK runner:

```bash
python examples/run_abs_ik_pick_place.py \
  --task-file robolab/lyt_tasks/test_tasks/cup_from_rack_waypoint_lift2.py \
  --headless

python examples/run_abs_ik_pick_place.py \
  --task-file robolab/lyt_tasks/test_tasks/open_fridge_waypoint_lift2.py \
  --headless
```

These templates use captured world poses and therefore require the same scene, robot mount, base pose, arm, and TCP offset used during capture. Newly captured waypoints include `lift_position`; replay moves joint4 to that recorded height before executing the corresponding arm motion. Legacy files without the field keep the runtime lift height unchanged.
