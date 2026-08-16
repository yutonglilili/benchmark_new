# Fixed-scene waypoint skills

This directory contains JSON files captured with `lift2_teleop/collect_waypoints.py`.

Capture the hanging-cup skill:

```bash
python lift2_teleop/collect_waypoints.py \
  --task-file robolab/tasks/cup_from_rack_scripted.py \
  --action-mode absolute_ik \
  --waypoint-output assets/skill_library/waypoint/cup_from_rack_new.json \
  --waypoint-skill-id cup_from_rack \
  --waypoint-reference cup \
  --waypoint-reference-prim /root/kitchen/model_Kitchen_Cup_B09G2WNN61_White_69323 \
  --mode quest --headless
```

Capture the refrigerator-opening skill:

```bash
python lift2_teleop/collect_waypoints.py \
  --task-file robolab/tasks/open_fridge_scripted.py \
  --action-mode absolute_ik \
  --waypoint-output assets/skill_library/waypoint/open_fridge_new.json \
  --waypoint-skill-id open_fridge \
  --waypoint-reference fridge \
  --waypoint-reference-prim /root/kitchen/model_fridge_1 \
  --waypoint-target-body E_door_1 \
  --waypoint-target-body-prim /root/kitchen/model_fridge_1/E_door_1 \
  --mode quest --headless
```

Quest 模式按 `X` 会原子保存左右臂、夹爪、底盘和 joint 状态。键盘模式使用 `P`/`O` 分别保存左臂/右臂。JSON 会在每次采点后立即更新。

Execute either skill plan with the scripted-task entry point:

```bash
python examples/execute_skill_plan.py \
  --task-file robolab/tasks/cup_from_rack_scripted.py \
  --headless

python examples/execute_skill_plan.py \
  --task-file robolab/tasks/open_fridge_scripted.py \
  --headless
```

These tasks use captured world poses and therefore require the same scene,
robot mount, base pose, arm, and TCP offset used during capture. Newly captured
waypoints include `lift_position`; execution restores that recorded height
before applying the corresponding arm motion. The existing cup skill predates
that field and executes at the task's configured lift height.
