# RoboLab 离散 Waypoint 与关节几何 Skill 方案

本文档把两类操作统一到一个可复用的 skill 框架中：

1. **离散示教 waypoint skill**：适用于杯子倒挂在杯架、盘子放在盘子架、从狭窄容器取物体等不能直接套用基础 PnP 的任务。
2. **关节几何轨迹 skill**：适用于开冰箱门、打开烤箱、拧旋钮、打开水龙头等，目标物体或功能部件沿固定 revolute/prismatic 关节运动的任务。

目标不是保存一条只对某个世界位姿有效的轨迹，而是保存：

```text
skill 模板 + 功能部件/物体坐标系 + 轨迹参数 + 运行时 IK/CuRobo 生成器
```

这样，在 `task.py` 中只需要声明使用哪个 skill、作用于哪个对象以及少量选项；具体的世界坐标目标、底盘停靠位姿和连续控制轨迹都在运行时生成。

## 当前实现范围（固定场景、相对 IK 示教）

当前先完成一个可运行的固定场景 vertical slice，不接入 CuRoBo、随机物体位姿或自动关节几何轨迹：

```text
relative_ik 遥操作（与 run_lift2_teleop.py 默认设置一致）
  -> 按 P 记录实际 TCP 世界位姿、物体相对位姿和底盘位姿
  -> 增量写入 assets/skill_library/waypoint/*.json
  -> task.py 用 waypoint_skill(skill_file, navigate=True) 声明；混合臂由 waypoint 自带 arm 字段决定
  -> run_abs_ik_pick_place.py 用 absolute_ik 顺序执行每个 TCP 点
  -> 夹爪状态变化在到达该点后单独执行
```

本阶段的冰箱任务也先按人工采样 waypoint 执行；基于 USD revolute joint 的轴、铰链中心和半径生成轨迹属于后续阶段。模板里的 `tcp_world` 会被直接重放，因此采集和执行必须使用相同的场景、机器人安装位姿、底盘初始位姿、lift 状态和 TCP offset。`tcp_reference`、`base_reference` 已同时保存，用于后续接入物体位姿变化时的坐标变换。

## 1. 设计结论

### 1.1 不直接重放世界坐标轨迹

一次键盘示教得到的 `T_W_TCP(t)` 只适用于当时的物体和底盘位置。应保留它用于调试，同时把它转换为模板坐标系下的：

```text
T_O_TCP(t)       TCP 相对物体 frame 的轨迹
T_A_TCP(t)       TCP 相对 affordance frame 的轨迹
T_O_Bdock        skill 入口时底盘相对物体的停靠位姿
```

刚性物体运行时使用：

```text
T_W_TCP(t) = T_W_O @ T_O_TCP(t)
```

如果轨迹以把手、阀门、杯子抓取点为参考，则使用：

```text
T_W_TCP(t) = T_W_O @ T_O_A @ T_A_TCP(t)
```

### 1.2 物体 6D pose 不能单独决定动作

物体根位姿只提供物体的整体位置和朝向，不能告诉系统应该抓哪里、从哪个方向接近、沿哪条轴旋转或拉动。每个可操作资产还需要 `affordance frame` 和操作元数据：

```text
handle_frame / valve_frame / grasp_frame
approach_axis
contact_axis
pull or rotation axis
joint name and limits
open direction/sign
success predicate
```

物体 6D pose 的职责是把这些局部定义变换到世界坐标，而不是替代 affordance 语义。

### 1.3 两类 skill 使用不同模板

| 类型 | 模板保存什么 | 运行时怎么做 |
|---|---|---|
| 离散 waypoint | 多个局部 TCP pose、夹爪命令、阶段和容差 | 变换到当前世界位姿，IK/CuRobo 连续规划 |
| 关节几何轨迹 | 初始抓取变换、关节轴、半径/铰链变换、参数范围 | 由关节参数采样局部 TCP pose，再规划和跟踪 |

不要把开门轨迹强行表示成若干固定 xyz offset；也不要把杯架取杯强行表示成普通 `grasp(object)` 的 top grasp。

## 2. 当前 RoboLab 与目标的差距

仓库已有以下可复用基础：

- [`lift2_teleop/teleop_recorder.py:175`](/home/sim/benchmark_lyt/RoboLab/lift2_teleop/teleop_recorder.py:175) 已记录 action、关节、底盘 root 和 body 状态，并能录相机视频。
- 正式环境 recorder 可以记录物体逐帧状态和 EE pose，HDF5 结构见 [`docs_CN/data.md:50`](/home/sim/benchmark_lyt/RoboLab/docs_CN/data.md:50)。
- [`robolab/core/task/skills.py:22`](/home/sim/benchmark_lyt/RoboLab/robolab/core/task/skills.py:22) 的 `PnPOffsets` 已有 `pre_grasp/grasp/post_grasp` 等阶段。
- [`examples/run_abs_ik_pick_place.py:728`](/home/sim/benchmark_lyt/RoboLab/examples/run_abs_ik_pick_place.py:728) 已有读取物体当前位置、生成 waypoint、绝对 IK 跟踪的逻辑。
- [`robolab/core/task/skills.py:241`](/home/sim/benchmark_lyt/RoboLab/robolab/core/task/skills.py:241) 已声明 `press`、`turn`、`open_articulation`，但 runner 目前只实现 `grasp/place/move_arm_to/open/close`，见 [`examples/run_abs_ik_pick_place.py:808`](/home/sim/benchmark_lyt/RoboLab/examples/run_abs_ik_pick_place.py:808)。
- 导航已有 docking candidate 生成和运行时地图规划，见 [`robolab/core/navigation/docking.py:66`](/home/sim/benchmark_lyt/RoboLab/robolab/core/navigation/docking.py:66)。

需要补充的能力：

1. teleop waypoint 采集和阶段标记；
2. 物体/affordance frame 下的相对 pose 计算；
3. articulated asset 的关节轴、铰链中心、局部把手位姿提取；
4. 离散 waypoint 与关节轨迹的统一 runtime executor；
5. skill 数据、版本、成功/失败原因和运行参数的记录；
6. `task.py` 中的稳定调用 API。

## 3. 目录和模块改动

建议新增以下目录，避免继续把所有执行逻辑堆在 `examples/run_abs_ik_pick_place.py` 中：

```text
robolab/core/skills/
  __init__.py
  frames.py                 # pose/frame/四元数和坐标变换
  affordance.py            # 从资产清单或 USD 解析功能部件
  schema.py                 # SkillTemplate、Waypoint、JointMotion 数据类
  library.py                # skill JSON/YAML/HDF5 模板加载和版本校验
  waypoint_runtime.py      # 离散 waypoint -> IK/CuRobo -> env.step
  joint_runtime.py         # revolute/prismatic 轨迹采样和执行
  skill_recorder.py        # skill 执行记录和 HDF5 输出
  validation.py             # IK dry-run、碰撞、连续性和参数检查

scripts/
  collect_skill_waypoints.py       # 启动 teleop，按键停住并保存 waypoint
  inspect_skill_waypoints.py       # 可视化世界/物体/affordance frame
  extract_joint_geometry.py        # 从 USD/Isaac articulation 提取关节几何
  compile_skill_template.py        # 将示教点编译成模板
  replay_skill.py                  # 在指定 scene/seed 中重放和验证

assets/skill_library/
  affordances/
    <asset_id>.yaml
  waypoint/
    <skill_id>.json
  joint/
    <skill_id>.json
  README.md
```

现有的 `robolab/core/task/skills.py` 保留面向 task 的轻量声明，新增的 runtime 包负责真正执行。`examples/run_abs_ik_pick_place.py` 的通用 IK 和日志代码应逐步移动到这些 runtime 模块，原脚本只保留兼容入口。

## 4. Affordance 和资产元数据

### 4.1 资产清单格式

每个可交互资产建立一个独立文件，例如 `assets/skill_library/affordances/model_fridge.yaml`：

```yaml
schema_version: 1
asset_id: model_fridge
usd_path: ../../extwin/container/fridge004/model_fridge.usd
root_prim: /model_fridge
frames:
  main_handle:
    prim_path: /model_fridge/door/handle_frame
    convention: ros_wxyz
    symmetry: none
affordances:
  open_door:
    frame: main_handle
    joint_name: door_joint
    joint_type: revolute
    action_axis_frame: door_hinge_frame
    q_min: 0.0
    q_max: 1.57
    direction_sign: 1
    grasp_to_handle: [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]
    approach_axis: [0.0, 0.0, -1.0]
    success:
      joint_position_at_least: 1.2
```

四元数格式必须在整个库中固定。建议内部统一使用 IsaacLab 当前常用的 `wxyz`，文件中明确记录 `convention: ros_wxyz`，禁止某些 skill 使用 `xyzw` 而不标注。

### 4.2 功能部件 frame 的来源

优先级如下：

1. USD 中显式放置的 `Xform`，例如 `handle_frame`、`valve_frame`、`grasp_frame`。
2. 由 USD 的 mesh、joint、bbox 和人工标注离线生成。
3. 只有在资产结构稳定且规则明确时，才用脚本根据 bbox 推断。

对冰箱门等 articulated asset，离线脚本应通过 `UsdPhysics.RevoluteJoint` / `PrismaticJoint` 读取：

```text
joint type
body0/body1
localPos0/localPos1
localRot0/localRot1
axis
lower/upper limit
```

然后转换为 root frame 下的轴和铰链中心。运行时仍应从 Isaac articulation 读取实际关节状态，以处理 reset 后的随机化和数值误差。

## 5. Waypoint Skill：采集和编译

### 5.1 用户侧采集流程

启动：

```bash
python scripts/collect_skill_waypoints.py \
  --task-file robolab/lyt_tasks/test_tasks/kitchen_pnp_lift2.py \
  --skill-id cup_from_rack_v1 \
  --object cup \
  --affordance cup_side_grasp \
  --arm left \
  --mode relative_ik
```

操作流程：

```text
1. reset scene，确认物体和机器人初始状态
2. 使用键盘/Quest 把 TCP 移到目标位置
3. 停止 TCP，按 P 保存当前点
4. 输入或选择当前 phase，例如 pre_grasp、engage、lift
5. 重复保存 n 个点
6. 按 B 保存当前 demo，按 R 丢弃并重置
```

采集器必须同时保存：

```text
commanded TCP pose       控制目标
actual TCP pose          物理仿真中的实际夹爪中心
control/flange pose      IK action term 实际控制的 frame
T_W_B                    底盘世界位姿
T_W_O                    指定物体世界位姿
T_B_O                    物体相对底盘位姿
T_O_TCP                  TCP 相对物体位姿
joint_pos/joint_vel
gripper command/state
contact/collision flags
phase and waypoint label
```

这里必须使用真实 TCP 中心计算 pose，不能直接把 action term 的 flange pose 当成 TCP pose。现有 runner 已有 flange-to-TCP offset 的转换逻辑，应抽取到 `robolab/core/skills/frames.py` 统一使用。

### 5.2 Waypoint 原始格式

每个 demo 保存为 HDF5 或 JSON，推荐 JSON 作为模板、HDF5 作为原始 episode：

```json
{
  "schema_version": 1,
  "skill_id": "cup_from_rack_v1",
  "asset_id": "cup",
  "affordance": "cup_side_grasp",
  "arm": "left",
  "pose_convention": "wxyz",
  "waypoints": [
    {
      "name": "pre_grasp",
      "phase": "pre_grasp",
      "frame": "affordance",
      "position": [0.00, 0.00, 0.12],
      "quaternion": [1.0, 0.0, 0.0, 0.0],
      "gripper": "open",
      "settle_steps": 10
    },
    {
      "name": "grasp",
      "phase": "engage",
      "frame": "affordance",
      "position": [0.00, 0.00, 0.00],
      "quaternion": [1.0, 0.0, 0.0, 0.0],
      "gripper": "close",
      "settle_steps": 20
    }
  ],
  "dock_pose_in_object": {
    "position": [0.85, 0.0, 0.0],
    "yaw": 3.1415926
  }
}
```

模板中的 pose 默认应是 `T_A_TCP` 或 `T_O_TCP`，不能把一个世界坐标值写进模板后再假装它是相对坐标。

### 5.3 多个示教如何变成一个模板

不要机械地选择第一条示教。编译器应：

1. 按 phase 对齐多条 demo；
2. 对位置使用中位数或截尾均值；
3. 对姿态使用 quaternion sign 对齐后再平均，或使用 SO(3) geodesic median；
4. 记录每个 waypoint 的标准差和允许范围；
5. 对路径做最大步长检查，必要时插值成更密的 waypoint；
6. 保存示教的原始索引，便于回溯；
7. 使用 IK 和碰撞检查筛掉不能到达的点。

最终模板可以保留两种模式：

```text
nominal：编译后的单条稳定 waypoint 序列
distribution：每个 waypoint 的位置/姿态扰动范围，用于数据增强和鲁棒性测试
```

## 6. Joint Geometry Skill：关节轨迹生成

### 6.1 关节轨迹的基本公式

对于 revolute joint，先在 joint frame 中定义抓取时的相对变换：

```text
T_W_H(q)   = T_W_J @ Rot(axis, q - q0) @ T_J_H
T_W_TCP(q) = T_W_H(q) @ T_H_TCP
```

其中：

```text
T_W_J    关节 frame 在世界中的初始变换
axis     关节局部旋转轴
T_J_H    把手/阀门 frame 相对关节 frame 的固定变换
T_H_TCP  示教得到的夹爪相对把手变换
q0       skill 开始时的关节位置
```

对于 prismatic joint：

```text
T_W_H(s) = T_W_J @ Translate(axis * (s - s0)) @ T_J_H
```

脚本不应只均匀采样关节角，还要检查相邻点的位移和姿态变化：

```text
max_translation_step <= translation_step_limit
max_rotation_step <= rotation_step_limit
```

如果相邻点变化太大，自动增加采样数量。

### 6.2 用户侧提取流程

```bash
python scripts/extract_joint_geometry.py \
  --usd assets/extwin/container/fridge004/model_fridge.usd \
  --joint door_joint \
  --handle-prim /model_fridge/door/handle_frame \
  --output assets/skill_library/affordances/model_fridge.yaml
```

脚本输出：

```text
joint type
joint axis
joint anchor/hinge center
body0/body1
local transforms
joint limits
handle frame at q0
handle trajectory preview
```

随后通过 teleop 只做一次“抓住把手”的示教，获得 `T_H_TCP`。打开冰箱门的主体轨迹由脚本根据 USD 关节几何生成，而不是由人工逐帧拖完整个门的动作。

### 6.3 生成模板

```bash
python scripts/compile_skill_template.py \
  --type joint \
  --skill-id open_fridge_door_v1 \
  --affordance assets/skill_library/affordances/model_fridge.yaml \
  --joint door_joint \
  --q-start 0.0 \
  --q-end 1.2 \
  --num-samples 24 \
  --planner curobo \
  --output assets/skill_library/joint/open_fridge_door_v1.json
```

模板中应同时保存：

```text
q_start/q_end
direction_sign
sampling policy
T_H_TCP
gripper command per phase
pre-contact and post-contact poses
joint limits
success condition
```

运行时必须重新读取实际 `q0` 和物体根位姿；模板中的点是局部几何参数，不是当前 episode 的绝对世界点。

## 7. 小范围物体位置和朝向变化如何处理

根据随机化的类型分三种处理。

### 7.1 刚体整体平移/旋转

这是最简单的情况。保持模板中的局部 pose 不变，每个 episode 重新读取：

```text
T_W_O(new)
T_W_A(new)
```

然后重新计算所有 waypoint：

```text
T_W_TCP(new) = T_W_O(new) @ T_O_TCP(template)
```

这样杯子、盘子、容器在允许范围内平移或旋转时，夹爪姿态会自动随物体变化。

### 7.2 功能部件相对物体的位置发生变化

不要只用物体 root pose。每次 reset 后读取或重算：

```text
T_W_O
T_O_A
```

如果资产变体不同，应通过 `asset_id + affordance name` 找到对应的 frame。不同资产不能假设同名把手在同一局部坐标。

### 7.3 随机化导致目标超出可达范围

每次执行 skill 前进行：

```text
1. 读取目标当前 pose
2. 生成 dock pose
3. 对所有关键 waypoint 做 IK dry-run
4. 做碰撞检查、桌面/容器越界检查
5. 失败则返回 SKILL_UNREACHABLE，不强行执行
```

数据采集阶段可以重新采样目标位姿；正式 benchmark 评测阶段则应该记录失败原因，而不是静默把目标重置到容易的位置。

## 8. 运行时执行器

### 8.1 离散 waypoint executor

执行逻辑：

```text
load template
resolve object and affordance
read current T_W_O/T_W_A
transform local waypoint to T_W_TCP
convert TCP pose to robot control/flange pose
call IK or CuRobo
send trajectory chunks to env.step
check position/rotation error
check contact and phase success
advance to next waypoint
```

对每一个点建议使用“到达后保持”而不是固定步数盲走：

```text
position error < tolerance
rotation error < tolerance
连续 hold_steps 满足
```

夹爪开闭应是独立 phase，不能把开闭命令和大幅 TCP 移动混在一条 action 中。

### 8.2 Joint geometry executor

执行逻辑：

```text
load joint template
read current object root and joint q0
resolve joint frame and affordance frame
sample q/s trajectory
transform each sample into world TCP pose
run IK/CuRobo continuous planning
execute pre-contact
close/engage gripper
execute joint-following trajectory
release/retreat
evaluate articulation predicate
```

在接触阶段可以选择两种模式：

```text
open-loop：按生成的 TCP 轨迹执行，适合稳定的仿真关节
closed-loop：每若干步读取关节 q 和 affordance pose，重新计算下一个 TCP target
```

冰箱门和烤箱门建议默认 closed-loop，因为接触、摩擦和关节误差会使实际门角度偏离命令参数。

## 9. `task.py` 的用户接口

建议在 `robolab/core/task/skills.py` 中增加两个 task-level helper：

```python
from robolab.core.task.skills import (
    waypoint_skill,
    joint_skill,
    navigate_to_object,
)

skill_plan = [
    waypoint_skill(
        skill_id="cup_from_rack_v1",
        object="cup",
        affordance="cup_side_grasp",
        arm="left",
        planner="ik",
        options={
            "position_tolerance": 0.012,
            "rotation_tolerance_deg": 8.0,
            "settle_steps": 12,
        },
    ),
    joint_skill(
        skill_id="open_fridge_door_v1",
        object="model_fridge",
        affordance="main_handle",
        joint="door_joint",
        arm="left",
        options={
            "q_target": 1.2,
            "closed_loop": True,
            "planner": "curobo",
        },
    ),
]
```

建议 helper 最终生成统一的 `SkillStep`：

```python
SkillStep(
    name="waypoint_skill",
    arm="left",
    params={
        "skill_id": "cup_from_rack_v1",
        "object": "cup",
        "affordance": "cup_side_grasp",
        "planner": "ik",
        "options": {...},
    },
)
```

task 文件只声明做什么；模板文件负责动作内容；runtime 负责如何执行。这样同一个 `cup_from_rack_v1` 可以被多个任务复用。

### 9.1 可配置选项

建议支持以下 override：

```text
planner: ik | curobo
reference_frame: object | affordance
q_start/q_target 或 s_start/s_target
direction_sign
num_samples
position_tolerance
rotation_tolerance_deg
max_translation_step
max_rotation_step
closed_loop
gripper phase timing
dock purpose / stand-off / yaw constraint
fail_policy: abort | skip | retry
```

默认值放在模板中，task.py 只覆盖确实需要变化的参数。

## 10. 具体代码改动顺序

### Phase A：坐标系和数据基础

新增：

```text
robolab/core/skills/frames.py
robolab/core/skills/schema.py
robolab/core/skills/affordance.py
```

实现：

```text
Pose7 <-> 4x4 transform
quaternion wxyz 规范化
T_W_A、T_A_TCP、T_O_TCP 组合
TCP 与 flange/control frame 转换
批量 env pose 转换
```

同时扩展 teleop recorder：

```text
record_step() 保存 object poses、T_B_O、T_O_TCP
保存 skill metadata 和 randomization seed
增加 waypoint/phase mark
```

正式环境 recorder 的物体状态实现可以参考 [`robolab/core/logging/state_logging_interval.py:17`](/home/sim/benchmark_lyt/RoboLab/robolab/core/logging/state_logging_interval.py:17) 和 [`robolab/core/events/basic_recorders.py:107`](/home/sim/benchmark_lyt/RoboLab/robolab/core/events/basic_recorders.py:107)。

### Phase B：离散 waypoint

新增：

```text
robolab/core/skills/library.py
robolab/core/skills/waypoint_runtime.py
scripts/collect_skill_waypoints.py
scripts/compile_skill_template.py
scripts/replay_skill.py
```

修改：

```text
robolab/core/task/skills.py
examples/run_abs_ik_pick_place.py
robolab/core/environments/config.py
```

其中：

1. `skills.py` 增加 `waypoint_skill(...)`。
2. `validate_skill_plan(...)` 验证 `skill_id`、对象、affordance 和 arm。
3. runner 遇到 `waypoint_skill` 时调用 `WaypointSkillRuntime`。
4. runtime 把模板点转换到世界坐标，再复用现有 IK/CuRobo 接口。
5. 每个 phase 写入执行结果、误差和失败原因。

### Phase C：关节几何 skill

新增：

```text
robolab/core/skills/joint_runtime.py
scripts/extract_joint_geometry.py
```

修改：

```text
robolab/core/task/skills.py       增加 joint_skill(...)
examples/run_abs_ik_pick_place.py 增加 joint_skill dispatch
```

实现 revolute、prismatic 两种基础模型，并提供：

```text
hinge_following
axis_rotation
linear_slide
```

先实现 open-loop 和 IK 轨迹；确认稳定后再接 CuRobo 全局碰撞规划和 closed-loop joint refresh。

### Phase D：导航耦合和批量采集

修改 `navigate_to_object`，使它可以读取 skill 的：

```text
dock_pose_in_object
reach envelope
affordance approach direction
```

导航不再只围绕 object bbox 中心采样，而是优先围绕操作面/把手方向筛选 dock。到达 dock 后执行 arm IK dry-run；失败时生成明确的：

```text
NO_DOCK_POSE
ARM_IK_UNREACHABLE
COLLISION_AT_PRECONTACT
AFFORDANCE_NOT_FOUND
JOINT_LIMIT_INVALID
SKILL_TIMEOUT
```

## 11. 采集和验证命令建议

### 单个 waypoint skill

```bash
python scripts/collect_skill_waypoints.py \
  --task-file <task.py> \
  --skill-id cup_from_rack_v1 \
  --object cup \
  --affordance cup_side_grasp \
  --arm left

python scripts/replay_skill.py \
  --task-file <task.py> \
  --skill assets/skill_library/waypoint/cup_from_rack_v1.json \
  --num-envs 16 \
  --randomize-object-pose
```

### 关节 skill

```bash
python scripts/extract_joint_geometry.py \
  --usd <asset.usd> \
  --joint door_joint \
  --handle-prim <handle_prim> \
  --output <affordance.yaml>

python scripts/compile_skill_template.py \
  --type joint \
  --skill-id open_fridge_door_v1 \
  --affordance <affordance.yaml> \
  --q-start 0.0 \
  --q-end 1.2 \
  --planner ik
```

### 批量数据采集

```bash
python scripts/replay_skill.py \
  --task-file <task.py> \
  --skill <skill.json> \
  --num-envs 128 \
  --episodes 1000 \
  --record-skill-data \
  --reject-invalid
```

输出至少包括：

```text
skill_template.json
resolved_trajectory_env<N>.json
skill_execution.hdf5
skill_results.jsonl
debug_frames.usd or debug_video.mp4
```

## 12. 验收标准

每一个新 skill 进入任务库前，至少通过以下检查：

### 坐标变换

- 物体只平移时，局部 TCP 轨迹不变，世界 TCP 轨迹整体平移。
- 物体只旋转时，TCP 接近方向和姿态同步旋转。
- `T_W_O @ T_O_TCP` 与 teleop 原始世界 pose 在 canonical episode 中误差小于阈值。

### 轨迹

- 相邻 waypoint 位移和旋转变化不超过控制器限制。
- 每个 waypoint 能通过 IK dry-run。
- 轨迹不穿桌面、柜体、冰箱门或其他障碍。
- 夹爪开闭前后有明确的 settle phase。

### 物理效果

- cup skill 后物体确实脱离杯架并保持抓取。
- fridge/oven skill 后 articulation joint 达到目标范围。
- faucet skill 后对应阀门关节或场景状态 predicate 达到成功条件。
- 失败 episode 保留失败原因，不混入成功 demonstrations。

### 随机化鲁棒性

- 至少测试平移、yaw、轻微 roll/pitch 三类扰动。
- 训练/模板拟合使用一组随机 seed，验证使用未见 seed。
- 超出 reach 或碰撞区域时能够显式拒绝，而不是产生错误轨迹。

## 13. 推荐的首个实现切片

不要一开始同时实现冰箱、烤箱、水龙头和杯架。建议按下面顺序落地：

```text
1. cup_from_rack_v1：只做 waypoint 采集、相对 frame、IK replay
2. cup_from_rack_v1：加入物体平移/yaw 随机化
3. open_fridge_door_v1：加入 revolute joint 几何采样
4. open_fridge_door_v1：加入 closed-loop door joint refresh
5. open_oven_door_v1：复用同一 revolute executor
6. turn_valve_v1：加入 axis_rotation
7. navigate_to_object：读取 skill dock/reach metadata
8. 128 并行环境批量采集和失败统计
```

第一阶段只要实现 `cup_from_rack_v1`，就能验证最核心的闭环：

```text
键盘停住记录 TCP
    -> 保存世界和物体相对 pose
    -> 编译 waypoint 模板
    -> 当前物体随机位姿下重新变换
    -> IK/CuRobo 连续执行
    -> HDF5 记录完整子任务结果
```

这个闭环稳定后，关节几何 skill 只需要替换“waypoint 来源”，执行器、记录器、任务调用方式和验证流程都可以复用。

## 14. 最终建议

你的三点思路可以按下面的职责划分实现：

1. 对杯架、盘架等特殊取物任务，采用人工停住并记录的离散 TCP waypoint；模板保存物体/affordance frame 下的 pose，运行时用 IK 或 CuRobo 连续连接。
2. 对冰箱、烤箱、旋钮、水龙头，人工只示教可靠的抓取/接触姿态；主体运动轨迹由 USD articulation 的轴、中心、半径和 joint limit 自动生成。
3. 对小范围物体位姿变化，把局部模板通过 `T_W_O` 或 `T_W_A` 变换到当前 episode；每次执行前重新做 affordance 解析、dock 选择和 IK dry-run。
4. 在 `task.py` 中只调用 `waypoint_skill(...)` 或 `joint_skill(...)`，具体轨迹、坐标变换、规划器和数据记录全部由 skill library/runtime 负责。

这套结构保留了键盘示教对接触细节的价值，同时避免为每个随机物体位姿重复人工示教，也不会把“物体的 6D pose”误当成完整的操作语义。

## 15. 阶段性检查和交付门禁

### 15.1 只看四关：实际推进摘要

实际开发不需要一次检查所有细节，只看下面四个关键关卡即可。每一关都要有固定输入、一个测试命令和机器可读输出。

当前实现状态：固定场景 waypoint 的 schema、混合左右臂采集器、绝对 IK 执行和杯子/冰箱测试任务已经加入。Quest 采集器按左手柄 X 保存左臂点、A 保存右臂点；JSON 顶层为 `arm="mixed"`，每个 waypoint 自带 `arm`。`waypoint_skill(..., navigate=True)` 默认读取首个 waypoint 的 `base_reference`，根据当前参考物体位姿计算目标底盘位姿，复用现有 `navigate_to_pose` 完成导航，然后按 JSON 顺序使用各 waypoint 自带的臂执行上肢动作；设置 `navigate=False` 可跳过导航。上肢目前仍直接执行 `tcp_world`，物体随机位姿适配属于后续阶段。纯 Python 的 schema 与阶段展开测试可在无 Isaac Sim 的环境运行；Isaac Sim 中的实际导航、IK 收敛、抓取/开门效果仍需在 RoboLab 运行环境中执行 smoke test 验证。

| 关卡 | 检查问题 | 通过标准 | 证据 |
|---|---|---|---|
| 1. 坐标变换 | 物体平移/旋转后，局部 waypoint 是否正确变到世界坐标 | 平移使 TCP 轨迹整体平移；旋转使接近方向和夹爪姿态同步旋转；canonical 场景 round-trip 误差在数值阈值内 | `pytest` frame tests、变换前后 JSON |
| 2. 单环境 waypoint | 固定场景中，杯架/盘架等示教 waypoint 能否执行 | 所有关键点 IK 可达，TCP 误差在容差内，物体被正确取出且无碰撞 | replay 视频、`resolved_tcp_trace.json`、HDF5 |
| 3. 随机位姿 | 同一个 skill 遇到小范围平移、yaw、roll/pitch 是否仍然有效 | 至少 10～20 个固定 seed；成功、不可达、碰撞分开统计 | `skill_results.jsonl` 和每个 seed 的失败原因 |
| 4. 关节物理 | 冰箱/烤箱/水龙头的几何轨迹是否真的驱动物体关节 | 轴、方向、半径和 joint limit 与 USD 一致；执行后关节达到 success predicate | `joint_geometry.json`、关节曲线、最终状态 |

推荐顺序只有：

```text
cup_from_rack_v1
  -> 关卡 1
  -> 关卡 2
  -> 关卡 3
open_fridge_door_v1
  -> 关节几何验证
  -> 关卡 4
```

关于“一次性改对”：可以一次完成一个垂直切片，例如 waypoint skill 从采集、模板加载、坐标变换到单环境执行；不应把 waypoint、关节轨迹、导航、CuRobo 和批量 HDF5 一次性合并后再判断。四关中任意一关失败，都先只修该层，不同时修改下一层。

每次代码修改只需要交付三样东西：

```text
一个测试命令
一个固定输入
一个机器可读输出
```

例如单环境 waypoint 的最小检查：

```bash
pytest -q tests/skills/test_frames.py
python scripts/replay_skill.py \
  --task-file <task.py> \
  --skill <skill.json> \
  --num-envs 1 \
  --episodes 1 \
  --headless \
  --save-debug
```

重点检查：

```text
TCP position/rotation error
object_lifted
collision
skill_success
```

视频只作辅助观察，最终以这些数值和状态字段为准。

### 15.2 能否一次性改对

不能对整套功能做“一次性正确”的承诺。原因不是代码量本身，而是这里同时包含四个不同的正确性问题：

```text
坐标系数学是否正确
采集器保存的是否是真实 TCP 和正确时间点
IK/CuRobo 是否能在当前机器人配置中到达
接触后仿真物理是否真的改变了目标状态
```

其中前三项可以通过确定性自动测试证明；最后一项必须在 Isaac Sim 中运行带物理接触的 smoke test 和随机化测试。把所有内容一次性合并，出现失败时无法判断是 frame 乘法错、TCP offset 错、关节轴方向错，还是底盘停靠点不可达。

更可靠的做法是每个阶段形成一个可运行的 vertical slice，并且只有通过当前阶段门禁后才增加下一层依赖。每个阶段都必须提交：

```text
代码
自动化测试
固定输入 fixture
测试命令和输出摘要
失败样例（如果有）
```

### 15.3 Stage 0：先冻结接口和坐标约定

在写 runtime 代码之前，先提交 `schema_version=1` 的接口 fixture：

```text
pose quaternion = wxyz
T_A_B 表示 B frame 在 A frame 中的 pose
T_W_TCP = T_W_O @ T_O_TCP
position 单位 = meter
angle 单位 = radian
```

检查项：

```bash
python -m compileall robolab/core/task robolab/core/skills
```

通过标准：所有新模块能够导入；没有未定义的 frame 名、四元数 convention 或单位。这个阶段不需要启动 Isaac Sim。

### 15.4 Stage 1：纯坐标变换单元测试

新增测试目录：

```text
tests/skills/test_frames.py
tests/skills/fixtures/known_poses.json
```

至少测试以下固定案例：

1. 物体在原点、无旋转，局部点变换后数值不变。
2. 物体只平移，所有 TCP 点整体平移同样的向量。
3. 物体绕 z 轴旋转 90 度，approach axis 和 TCP position 同步旋转。
4. 四元数 `q` 和 `-q` 得到相同旋转。
5. `T_A_B @ inverse(T_A_B)` 等于单位矩阵。
6. TCP offset 从 control/flange 转换前后相互可逆。

命令：

```bash
pytest -q tests/skills/test_frames.py
```

建议把 round-trip 误差门限固定为：

```text
position <= 1e-6 m
rotation <= 1e-6 rad
```

这一步通过后，才允许继续写 waypoint executor。否则不要用视频或人工观察来掩盖坐标系问题。

### 15.5 Stage 2：模板序列化和编译测试

新增：

```text
tests/skills/test_schema.py
tests/skills/fixtures/cup_from_rack_minimal.json
```

测试内容：

```text
JSON -> dataclass -> JSON round-trip
缺少 skill_id/object/frame 时明确报错
非法 quaternion、NaN、错误长度、负采样数明确报错
phase 顺序合法
相邻 waypoint 超过步长限制时编译器拒绝或插值
模板版本不兼容时拒绝加载
```

命令：

```bash
pytest -q tests/skills/test_schema.py
python scripts/inspect_skill_waypoints.py \
  --skill assets/skill_library/waypoint/cup_from_rack_minimal.json \
  --validate-only
```

产物应包含编译后的 waypoint 数量、phase 列表、每一段最大平移/旋转步长和模板 hash。这样可以检查“加载的是否正是刚刚编译的模板”。

### 15.6 Stage 3：不启动物理的 mock executor

先用一个 fake robot/action manager，不依赖 Isaac Sim，验证 executor 的控制逻辑：

```text
输入：固定 T_W_O 和 waypoint 模板
输出：世界 TCP target 序列、control/flange target 序列、gripper 命令
```

新增：

```text
tests/skills/test_waypoint_runtime.py
```

检查：

```text
phase 顺序为 pre_grasp -> engage -> lift -> retreat
每个 target 都来自当前 T_W_O，而不是模板中的旧世界坐标
物体平移/旋转后，输出 target 满足解析变换公式
gripper 命令只在指定 phase 变化
失败的 frame/affordance 在执行前被拒绝
```

命令：

```bash
pytest -q tests/skills/test_waypoint_runtime.py
```

此阶段能够证明“代码生成的目标点是对的”，但不能证明机器人真的能到达。

### 15.7 Stage 4：单环境 Isaac Sim waypoint smoke test

只实现一个最小任务：一个杯子、一个杯架、一个 Lift2、一个 waypoint skill。不要同时接导航、相机随机化和多环境。

命令示例：

```bash
python scripts/replay_skill.py \
  --task-file robolab/lyt_tasks/test_tasks/cup_from_rack_lift2.py \
  --skill assets/skill_library/waypoint/cup_from_rack_v1.json \
  --num-envs 1 \
  --episodes 1 \
  --headless \
  --save-debug
```

每次运行必须输出：

```text
resolved target poses
actual TCP pose
position/rotation error per phase
IK success/failure
collision flag
gripper state
object pose before/after
skill success/failure reason
```

通过标准：

```text
所有 adaptive waypoint 达到容差
夹爪 phase 后物体脱离架子
物体没有被撞飞或穿模
skill result 和 HDF5 episode 数量一致
```

如果此阶段失败，只允许修 waypoint executor、TCP offset、机器人 action schema 或 fixture；不要同时修改随机化和导航。

### 15.8 Stage 5：waypoint 随机位姿测试

固定 20 个 seed，分别测试：

```text
平移 x/y
绕 z 轴 yaw
小范围 roll/pitch
可达边界内和可达边界外
```

命令：

```bash
python scripts/replay_skill.py \
  --task-file <task.py> \
  --skill <skill.json> \
  --seeds 0:19 \
  --randomize-object-pose \
  --reject-invalid \
  --save-results output/skill_validation/cup_from_rack.jsonl
```

验收报告必须区分：

```text
VALID_SUCCESS
EXPECTED_REJECT_UNREACHABLE
UNEXPECTED_IK_FAILURE
UNEXPECTED_COLLISION
UNEXPECTED_PHYSICS_FAILURE
```

不能只报告一个总成功率。否则会把正确拒绝的不可达 pose 和代码 bug 混在一起。

### 15.9 Stage 6：关节几何离线验证

在接入真实机器人执行前，先对一个已知 revolute asset 做纯几何测试。

新增：

```text
tests/skills/test_joint_geometry.py
tests/skills/fixtures/simple_hinge.yaml
```

固定一个简单铰链：

```text
hinge center = (0, 0, 0)
axis = +z
handle radius = 1 m
q = 0, pi/2
```

检查 `q=pi/2` 时把手位置、切向方向和 TCP orientation 是否符合解析解，并测试：

```text
axis 取反时 direction_sign 是否反转
q_start != 0 是否正确计算增量
joint limit 是否被遵守
采样步长是否自动细分
```

命令：

```bash
pytest -q tests/skills/test_joint_geometry.py
python scripts/extract_joint_geometry.py \
  --usd <asset.usd> \
  --joint <joint> \
  --handle-prim <prim> \
  --output /tmp/asset_affordance.yaml \
  --validate-only
```

这一步验证的是“由 USD 关节几何生成的点是否正确”，仍然不等于“机器人能拉开门”。

### 15.10 Stage 7：单环境 articulated physics smoke test

选择一个冰箱或烤箱 asset，固定初始关节角，只验证：

```text
pre-contact 能到达
夹爪接触把手
关节角在物理仿真中随 TCP 运动变化
最终 joint position 达到 success threshold
```

先用 open-loop；只有 open-loop 在固定场景下稳定后，才打开 `closed_loop=True`，每 N 个仿真 step 重新读取关节角并生成下一段目标。

建议保存三个 debug 文件：

```text
joint_geometry.json       轴、中心、半径和采样点
resolved_tcp_trace.json   实际 episode 的 TCP target/actual
skill_execution.hdf5      action、joint、object、contact、phase
```

### 15.11 Stage 8：加入导航

导航必须最后接入，因为它会增加另一个独立失败源。先固定底盘在一个已知 dock pose，确认 arm skill 成功；然后再接：

```text
runtime map
candidate docking pose
A* path
base controller
arm IK dry-run after dock
```

导航阶段要分别报告：

```text
navigation success
dock pose error
arm reachability after dock
manipulation success
```

不能只看最终任务成功率来定位问题。

### 15.12 Stage 9：并行批量采集

最后才启用 `num_envs > 1`。先用 4 个环境，再扩大到 16、64、128。每次扩大都检查：

```text
每个 env 的 demo 不串数据
template hash 和 resolved pose 正确对应 env
reset 后对象状态被重新读取
HDF5 demo 数量、result JSONL 数量和成功统计一致
单 env 和多 env 的同 seed 结果一致到容差范围
```

## 16. 一次实现时的“不可绕过”检查清单

即使实现者希望一次性提交完整代码，也必须把下面命令作为合并前门禁：

```bash
python -m compileall robolab/core/skills robolab/core/task scripts
pytest -q tests/skills
python scripts/inspect_skill_waypoints.py --skill <skill.json> --validate-only
python scripts/extract_joint_geometry.py --usd <asset.usd> --joint <joint> --validate-only
python scripts/replay_skill.py --task-file <task.py> --num-envs 1 --episodes 1 --headless --save-debug
```

其中最后一条必须在 Isaac Sim 环境中运行。没有仿真 smoke test，只能说明 Python 代码可导入，不能说明 skill 正确。

### 16.1 每一步代码完成后要交付什么

每个阶段的提交说明应固定包含：

```text
Changed files
Test command
Pass/fail output summary
Generated artifact paths
Known limitations
```

例如 Stage 4 不应只写“杯子成功拿起”，而应写：

```text
cup_from_rack_v1: 1 env, seed=0
pre_grasp error: 4.1 mm / 2.3 deg
grasp error: 5.0 mm / 3.1 deg
object lifted: true
collision: false
HDF5: output/.../skill_execution.hdf5
```

### 16.2 最重要的证据等级

按可信度从高到低：

```text
纯数学 fixture 的自动测试
模板解析/序列化测试
mock executor 的解析 target 测试
Isaac Sim 单环境确定性 smoke test
Isaac Sim 随机 seed 测试
多环境批量统计
人工观看一段视频
```

视频只能证明“某一次看起来成功”，不能证明坐标变换、模板泛化或数据没有串环境。每一阶段都应优先保存可机器读取的数值结果。

## 17. 推荐的实际协作方式

后续实现建议按下面的提交边界进行，而不是一次修改所有文件：

```text
commit 1: frames.py + schema + tests/skills/test_frames.py
commit 2: waypoint recorder + template fixture + schema tests
commit 3: mock waypoint executor + runtime tests
commit 4: cup_from_rack 单环境 smoke test
commit 5: 物体位姿随机化和拒绝逻辑
commit 6: joint geometry parser + analytic tests
commit 7: fridge/oven articulated smoke test
commit 8: navigation coupling
commit 9: parallel collection and HDF5 audit
```

每个提交都应该可以单独运行对应阶段的测试。这样即使后续 CuRobo 或 Isaac 接口发生变化，也能把问题定位到具体层，而不是重新检查整套系统。
