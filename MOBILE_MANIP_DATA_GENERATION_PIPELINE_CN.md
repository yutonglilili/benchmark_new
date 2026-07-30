# 移动操作数据生成 Pipeline 调研与设计建议

这份文档面向一个比较通用的移动操作数据生成器。目标任务大致是：

```text
移动到某个区域 -> 抓取物体 -> 移动到另一个区域 -> 放置物体
-> 可选执行其他 skill，比如开柜门、拉抽屉、关门、按按钮等
```

你的上肢数据生成思路已经比较清晰：给定目标物体，从仿真环境取物体
`xyz/rpy` 或 pose，构造固定抓取和放置动作，例如 `pre_pick`、`pick`、
`post_pick`、`pre_place`、`place`、`post_place`，后续用 cuRobo 做避碰规划。

真正需要补齐的是移动部分：

1. 移动过程中如何避碰，cuRobo 能不能做；
2. 如何自动得到移动目标位置，而不是让每个 task 手写机器人 `xyzrpy`；
3. 参数、距离、站位规则能不能跨场景通用；
4. 如何做执行后的筛选和数据质量控制。

本文基于本地仓库里的 Habitat-Lab、BEHAVIOR-1K / OmniGibson、EBench /
GenManip、ManiSkill2 代码，以及公开文档，整理它们真实使用的策略，并给出
一个适合你后续实现的通用 pipeline。

## 核心结论

- **cuRobo 可以做上肢避碰，也可以做局部 whole-body planning**。如果你的
  cuRobo robot config 里把移动底盘的 `x/y/yaw` 建模成 active DOF，再把躯干、
  单臂或双臂关节也放进去，它就可以输出包含底盘和上肢的 joint trajectory。
- **cuRobo 不应该单独承担长程导航**。从灶台移动到餐桌、从厨房移动到柜子前，
  这类长距离路径更适合 navmesh、2D occupancy grid、A*、RRT、Nav2 或 oracle
  navigator。cuRobo 更适合最后一米的上肢避碰、站位可达性验证、局部全身调整。
- **移动目标位置不应该由 task py 手写具体机器人 pose**。task 只应该写语义目标：
  `apple`、`stove_counter`、`plate`、`cabinet_handle`。pipeline 应该根据目标
  物体、容器、把手、支撑面等几何信息自动采样机器人站位。
- **最通用的策略是：语义目标 -> 目标交互 pose -> 候选 base stance -> 多级过滤
  -> 选站位 -> 长程导航 -> 上肢/局部全身规划 -> 执行 -> QA 筛选。**
- **执行后筛选不是补丁，而是数据生成 pipeline 的必要组成部分**。应该像
  BEHAVIOR 的 QA 一样，把 task success、碰撞、掉物体、超时、动作平滑度、
  replay success 都作为收录数据的条件。

推荐最终结构：

```text
TaskSpec
  语义 skill 序列

SceneQuery
  查询物体 pose、AABB、容器 affordance、handle pose、房间标签

NavMap
  navmesh / occupancy、路径规划、底盘 footprint 碰撞检测

StanceSampler
  根据目标物体/EEF pose 采样候选机器人站位

StanceValidator
  nav 检查 + footprint 检查 + cuRobo 可达性/避碰验证

BasePlanner
  当前底盘 pose -> 目标站位的长程路径和 base action

SkillPlanner
  PnP / open / close 等 skill 的上肢或局部全身轨迹

Executor
  仿真执行并记录状态、动作、图像

QA
  轨迹质量过滤、replay、最终保存
```

## 调研对象

本地仓库和公开资料里和移动操作相关的主要是：

- Habitat-Lab：navmesh、`PathFinder`、shortest path、oracle navigation、
  object/receptacle accessibility。
- BEHAVIOR-1K / OmniGibson：challenge demos 主要是 JoyLo 人类遥操作；
  但 OmniGibson 的 semantic action primitives 用 cuRobo 做 arm/base/local
  whole-body planning 和碰撞检查。
- EBench / GenManip：Isaac Sim 里 YAML 写 skill sequence，底盘移动主要是
  `move_to` / `base_motion_list` 脚本化执行，上肢用 cuRobo。
- ManiSkill2：有 mobile Panda 任务，但更多是环境初始化时把机器人采样到物体附近；
  不像 Habitat 那样有通用长程导航数据生成流程。

公开参考：

- Habitat-Lab: https://github.com/facebookresearch/habitat-lab
- Habitat-Sim `GreedyGeodesicFollower`: https://aihabitat.org/docs/habitat-sim/habitat_sim.nav.GreedyGeodesicFollower.html
- OmniGibson cuRobo reference: https://behavior.stanford.edu/reference/action_primitives/curobo.html
- BEHAVIOR challenge dataset: https://behavior.stanford.edu/challenge/index.html
- EBench docs: https://internrobotics.github.io/EBench-doc/
- EBench dataset: https://huggingface.co/datasets/InternRobotics/EBench-Dataset
- ManiSkill motion planning docs: https://maniskill.readthedocs.io/en/latest/user_guide/data_collection/motionplanning.html
- MPLib docs: https://motion-planning-lib.readthedocs.io/stable/tutorials/plan_a_path.html

## Habitat-Lab 是怎么做的

Habitat 对“移动目标位置”和“导航避障”的处理最值得借鉴。

### 它生成的是什么数据

Habitat 很多时候生成的是 evaluation episodes，而不是 expert demonstration。
episode 里通常包含 scene、start、goal object / goal position、success metric。
真正的 oracle navigation 轨迹是在运行时由 oracle action 或 shortest path follower
根据 navmesh 生成的。

关键文件：

- `habitat-lab/habitat-lab/habitat/tasks/rearrange/actions/oracle_nav_action.py`
- `habitat-lab/habitat-lab/habitat/tasks/rearrange/utils.py`
- `habitat-lab/habitat-lab/habitat/datasets/rearrange/navmesh_utils.py`
- `habitat-lab/habitat-lab/habitat/datasets/rearrange/samplers/object_sampler.py`
- `habitat-lab/habitat-lab/habitat/datasets/rearrange/samplers/receptacle.py`

### 导航目标怎么来

Habitat 的思路是：

```text
先有语义目标或 PDDL entity
-> 查询目标物体/容器的位置
-> 在目标附近的 navmesh 上找机器人可站的位置
-> 机器人朝向目标
```

`OracleNavAction._get_target_for_idx` 会：

1. 从 PDDL entity 找到目标 object；
2. 查询 object 的 world position；
3. 调 `place_agent_at_dist_from_pos(...)`；
4. 返回一个可导航的 base 目标点和目标 object 位置。

本地代码参考：

- `oracle_nav_action.py:115-138`
- `utils.py:375-407`

这个非常适合你的需求：task 不写机器人 `xyzrpy`，只写“去 apple / plate /
cabinet_handle”，站位由 pipeline 算。

### 底盘移动如何避碰

Habitat 不用 cuRobo 做长程导航。它用 navmesh。

`OracleNavAction._path_to_point` 里：

```python
path = habitat_sim.ShortestPath()
path.requested_start = agent_pos
path.requested_end = point
found_path = self._sim.pathfinder.find_path(path)
```

然后 oracle nav action 会：

```text
看向下一个路径点
如果朝向误差小，就前进
否则原地转向
接近最终目标后，看向目标物体
```

本地代码参考：

- `oracle_nav_action.py:140-155`
- `oracle_nav_action.py:171-221`

底盘执行通过 `BaseVelAction.update_base`，用 `VelocityControl` 积分 base velocity，
再用 `step_filter` 把动作约束到 navmesh 上：

- `actions.py:479-539`

对于非圆柱 footprint 的移动机器人，Habitat 还有 `BaseVelNonCylinderAction`，
用多个 2D offset 点近似机器人底盘形状，而不是只用一个圆：

- `actions.py:542-635`

这对你很重要：通用 pipeline 里不要只检查 base center 是否在可走区域，最好
用 robot footprint 或多个 offset circles 检查整个底盘。

### 站位如何采样和过滤

Habitat 有两个很有用的函数：

1. `unoccluded_navmesh_snap(...)`
2. `embodied_unoccluded_navmesh_snap(...)`

它们做的事情是：

```text
输入：目标点，可能不在 navmesh 上
先尝试 snap 到最近 navmesh 点
如果这个点被遮挡，就在目标附近采样更多 navmesh 点
按距离排序
raycast 检查目标是否可见/未遮挡
可选：用机器人 footprint offset 检查站位是否可行
可选：把真实 robot embodiment 放过去做仿真碰撞检查
输出：base position, base yaw, success
```

本地代码参考：

- `navmesh_utils.py:95-188`
- `navmesh_utils.py:191-401`

核心可迁移逻辑：

```text
candidate base stance =
  在目标物体/容器附近的 navmesh sample

valid base stance =
  在同一个 nav island
  与目标不被遮挡
  robot footprint 不碰撞
  可选真实 physics collision check 通过
```

### 物体和容器采样也会做可达性过滤

Habitat 不只是采样机器人站位。它在采样物体放置和容器选择时，也会剔除不可达目标。

`ObjectSampler` 采样物体放到 receptacle 上后，会用 `is_accessible(...)`
检查这个 object 是否能从 navmesh 访问：

- `object_sampler.py:314-345`

`get_navigable_receptacles(...)` 会检查 receptacle AABB 的多个角点，至少有一部分
可从 navmesh 访问：

- `receptacle.py:1226-1290`

这点很关键。你的 pipeline 也应该在 scene/task instance sampling 阶段就过滤掉
“苹果放在机器人根本到不了的角落”这种无效样本，而不是等执行失败。

### Habitat 可借鉴点

可以直接借鉴：

- navmesh / occupancy map 作为长程导航层；
- 从目标物体/容器位置自动采样机器人站位；
- 用 visibility、nav island、footprint、碰撞检查过滤站位；
- 用 shortest path / A* 生成 base path；
- 用最终 task predicate 和 navigation success metric 过滤 episode。

不要盲目照搬：

- Habitat 的 navmesh footprint 是近似，不能保证手臂、桌面、柜门这类细节不碰。
  对 manipulation stance 必须再加 cuRobo IK / planning 检查。

## BEHAVIOR-1K / OmniGibson 是怎么做的

BEHAVIOR challenge 数据主要是 JoyLo 人类遥操作；但 OmniGibson 的
`StarterSemanticActionPrimitives` 里有很有价值的自动规划逻辑。

关键文件：

- `BEHAVIOR-1K/OmniGibson/omnigibson/action_primitives/starter_semantic_action_primitives.py`
- `BEHAVIOR-1K/OmniGibson/omnigibson/action_primitives/curobo.py`
- `BEHAVIOR-1K/joylo/gello/utils/qa_utils.py`

### Challenge demos 怎么生成

BEHAVIOR 2025/2026 challenge demos 是人用 JoyLo 采集的 whole-body teleoperation。
也就是说，数据里的 base trajectory 和 arm trajectory 主要是人控，不是自动 planner
生成。

但它的 QA 很值得借鉴。JoyLo 的 QA 会对 episode 做 motion、collision、
task_success、failed_grasp、pause 等检查。

### OmniGibson 的 cuRobo 包装

`CuRoboMotionGenerator` 会：

- 加载 robot cuRobo config 和 USD；
- 使用 USD kinematics；
- 创建 mesh collision world；
- 配置 self-collision checking；
- 从当前仿真场景提取 floor 和 object collision meshes；
- 调 `MotionGen` 规划；
- 输出 robot joint trajectory。

本地代码参考：

- `curobo.py:64-210`
- `curobo.py:268-315`
- `curobo.py:546-850`

关键参数包括：

```text
collision_checker_type = MESH
num_ik_seeds = 128
num_trajopt_seeds = 4
num_graph_seeds = 4
self_collision_check = True
collision_activation_distance = configurable
```

`update_obstacles(...)` 会遍历当前 scene objects，把 collision mesh 转成 cuRobo
`WorldConfig`，然后更新 motion generator world：

- `curobo.py:268-315`

### 上肢规划怎么做

`_move_hand(...)` 输入 target EEF pose，构造目标 link 的 target position 和
target quaternion，然后调 `_plan_joint_motion(...)`。

代码里有一句注释非常关键：

```text
curobo motion generator takes a pose but outputs joint positions
```

也就是说：

```text
输入：EEF pose goal
输出：joint trajectory
```

本地代码参考：

- `starter_semantic_action_primitives.py:842-903`
- `starter_semantic_action_primitives.py:905-963`

`_plan_joint_motion(...)` 还会处理 grasped object：

```text
如果手里有物体，就把物体 attached 到 EEF link
规划时考虑 attached object collision
```

这对“拿着苹果从灶台移动到餐桌”很重要。至少在最后一米和上肢规划中，应该把
held object 纳入碰撞检查。

### base / whole-body 规划怎么做

OmniGibson 有两种导航方式。

第一种是用 cuRobo 规划 base：

```text
target base footprint pose -> cuRobo BASE embodiment -> joint trajectory
```

本地代码：

- `starter_semantic_action_primitives.py:1524-1547`

第二种是不规划，直接控制底盘：

```text
转向目标 -> 前进或 holonomic x/y 移动 -> 最后转到目标 yaw
```

本地代码：

- `starter_semantic_action_primitives.py:1615-1677`

cuRobo base planning 的前提是：robot config 里把 base `x/y/yaw` 作为 active DOF。
它可以输出包含 base 和 arm 的 joint trajectory。但这更适合局部运动，不适合
完整长程导航。

### 它如何自动找机器人站位

这是最贴近你问题的部分。

`_navigate_if_needed(...)` 的逻辑：

```text
如果当前 base 下，上肢能直接 reach 目标 EEF pose，就不移动
否则调用 _navigate_to_obj(...)
```

本地代码：

- `starter_semantic_action_primitives.py:1573-1613`

`_sample_pose_near_object(...)`：

1. 如果没有给 EEF pose，先采样 grasp pose；
2. 以目标 EEF pose / object pose 为中心；
3. 在距离区间 `[BASE_POSE_SAMPLING_LOWER_BOUND, BASE_POSE_SAMPLING_UPPER_BOUND]`
   里采样距离；
4. 采样 yaw；
5. 生成候选 2D base pose；
6. 要求 candidate 在目标 object 所在 room；
7. 批量调用 `_validate_poses(...)`。

本地代码：

- `starter_semantic_action_primitives.py:1730-1808`

默认参数：

```text
MAX_ATTEMPTS_FOR_SAMPLING_POSE_NEAR_OBJECT = 200
MAX_ATTEMPTS_FOR_SAMPLING_POSE_FOR_CORRECT_ROOM = 20
BASE_POSE_SAMPLING_LOWER_BOUND = 0.0
BASE_POSE_SAMPLING_UPPER_BOUND = 1.5
DEFAULT_COLLISION_ACTIVATION_DISTANCE = 0.02
```

真正关键的是 `_validate_poses(...)`：

```text
for candidate base pose:
  复制当前 full robot joint positions
  把 base_control_idx 替换成 candidate x/y/yaw
  调 cuRobo check_collisions 检查这个整机姿态是否碰撞
  如果给了 EEF target:
    用 candidate joint position 作为 initial_joint_pos
    调 cuRobo IK / reachability 检查手能不能到目标
  返回 validity mask
```

本地代码：

- `starter_semantic_action_primitives.py:1922-1977`

这就是你要的“如何保证机器人到了这个位置，上肢能拿起苹果且不撞灶台”的核心策略：

```text
不是手写站位
而是采样很多候选站位
每个站位都用底盘 footprint + cuRobo 上肢 reachability + 碰撞检查筛掉
```

### place 的目标站位如何确定

place 时，OmniGibson 会先采样一个满足谓词的物体最终 pose，比如 `OnTop` 或
`Inside`，然后根据 held object pose 和当前 grasp transform 推出 hand pose。

如果这个 hand pose 当前不可达，就采样目标 object 附近的 base pose，再移动过去。

本地代码：

- `starter_semantic_action_primitives.py:691-718`
- `starter_semantic_action_primitives.py:1859-1920`

映射到你的例子：

```text
任务：把苹果放到餐桌的盘子里

1. 从 plate/receptacle 采样 apple final pose
2. 根据 apple final pose + grasp transform 得到 place hand pose
3. 以 place hand pose 或 plate pose 为中心采样 base stance
4. 用 cuRobo 检查这个 stance 下能否完成 pre_place/place/post_place
```

### BEHAVIOR 的筛选机制

JoyLo 的 QA 系统很值得迁移。它的 active metrics 包括：

```text
motion
collision
task_success
ghost_hand_appearance
prolonged_pause
failed_grasp
task_relevant_obj_vel
gripper_in_fov
head_camera_upright_during_navigation
```

本地代码：

- `qa_utils.py:33-43`
- `qa_utils.py:60-116`

碰撞指标包括：

- robot self-collision；
- base / torso / non-arm links 和非 kinematic object 碰撞；
- non-arm links 和非 ground object 碰撞。

本地代码：

- `qa_utils.py:263-355`
- `qa_utils.py:985-1124`

建议你的自动数据生成也采用类似机制：每个 step 记录指标，episode 结束后聚合，
再用 hard / soft 规则决定是否保存。

## EBench / GenManip 是怎么做的

EBench / GenManip 是一个很实用的 Isaac Sim 数据生成框架，但它目前的移动部分更
偏脚本化，不是完全通用的长程导航 pipeline。

关键文件：

- `GenManip/configs/tasks/ebench/mobile_manip/...`
- `GenManip/genmanip/extensions/skills/default/move_to/move_to.py`
- `GenManip/genmanip/extensions/skills/default/pick_and_place/pick_and_place.py`
- `GenManip/genmanip/utils/planner/curobo/base.py`
- `GenManip/genmanip/demogen/workflow/demogen.py`

### 整体数据生成流程

`DemogenWorkflow` 的流程：

```text
加载 task config
初始化 scene
settle physics
创建 PlanningRecorder
按 task_path 执行 skill
skill 失败或 planner exception -> failed
执行完后 settle
计算 goal score
score == 1 -> 保存 trajectory
否则 failed
```

本地代码：

- `demogen.py:143-236`
- `demogen.py:300-399`

### 底盘移动怎么做

`move_to` 支持：

- `delta`：相对移动；
- `align`：相对某个 object 或指定 position 对齐；
- `deltav2` / `alignv2`：符号变体。

本地代码：

- `move_to.py:25-108`

具体执行是把底盘移动拆成很多 1cm 小步：

```text
x_step = dx / max(abs(dx), abs(dy)) * 0.01
y_step = dy / max(abs(dx), abs(dy)) * 0.01
每一步:
  set_joint_position_targets(...)
  delta_move_to(x_step, y_step, yaw_step)
  recorder.load_dynamic_info(..., base_motion=...)
  scene.step()
```

本地代码：

- `move_to.py:134-217`

`pick_and_place` 里也支持 `base_motion_list`，可以在某些 arm target 之前插入
底盘移动。支持的操作同样主要是 `align` 和 `delta`，并且可以用范围随机化。

本地代码：

- `pick_and_place.py:389-469`
- `pick_and_place.py:505-608`

例如：

```yaml
generation_config:
  action_path:
    mode: manual
    actions:
      - type: pick_and_place
        base_motion_list:
          0:
            - type: align
              x: null
              y: [-0.05, 0.05]
              yaw: null
            - type: delta
              x: 0.2
              y: 0.0
              yaw: 0.0
  planner: curobo
```

这种方式适合固定 layout、小范围移动、benchmark 手工设计任务，但不适合直接扩展
到你说的“不同场景、长程、从灶台到餐桌”的通用数据生成。

### 上肢规划怎么做

`pick_and_place._plan_step(...)` 调：

```python
results = embodiment.plan_pose(
    (target["translation"], target["orientation"]),
    sim_js,
    arm=self.config.arm,
)
```

本地代码：

- `pick_and_place.py:609-628`

`BaseEmbodiment.plan_pose(...)` 会把 world-frame 目标 EEF pose 转换到 robot frame，
再交给具体 planner。

本地代码：

- `base.py:287-324`

GenManip 的 cuRobo wrapper 会：

- 创建 `MotionPlanner`；
- 开启 self-collision check；
- 从 USD stage 提取 obstacles；
- 更新 motion planner 和 IK solver 的 world；
- 调 `plan_pose(...)`；
- 返回 interpolated joint positions。

本地代码：

- `GenManip/genmanip/utils/planner/curobo/base.py:96-271`

### 筛选机制

GenManip 目前主要靠：

- planner exception；
- skill exception；
- 最终 goal score；
- success / failed log；
- 可选 failure frame。

本地代码：

- `demogen.py:344-376`
- `demogen.py:378-399`

这对于 scripted demos 足够，但对高质量训练数据来说偏弱。建议补 BEHAVIOR 式 QA：
碰撞次数、掉物体、轨迹平滑度、base path 长度、replay success 等。

## ManiSkill2 是怎么做的

ManiSkill2 有一些 mobile Panda 任务，但它不是最好的长程移动操作数据生成参考。

例子：

- `MoveBucket`：在 bucket 周围按随机半径和角度初始化 base；
- `OpenCabinetDoor/Drawer`：在 cabinet 前方一定距离随机初始化 mobile Panda；
- `PushChair`：围绕目标采样位置和朝向。

本地代码：

- `move_bucket.py:176-198`
- `open_cabinet_door_drawer.py:200-229`
- `push_chair.py:158-185`

这类逻辑可以作为简单站位 prior：

```text
base_pos = target_center + polar_offset(radius_range, theta_range)
base_yaw = face target + noise
```

但它不是通用 navmesh / 长程导航 pipeline。

ManiSkill 的 demonstration replay 会按 success 过滤：

- `trajectory/replay_trajectory.py:468-483`

新 ManiSkill 文档里的 motion planning 主要是 `mplib`，底层用 OMPL-style sampling
planner，适合机械臂轨迹，不是移动操作长程导航的核心答案。

## 回答你的四个问题

### 1. 移动过程中如何避碰，cuRobo 可以做到么？

建议分两层。

#### 长程底盘避碰

用 navmesh / occupancy map / A* / RRT / Nav2。

这层负责：

```text
从灶台附近移动到餐桌附近
从厨房移动到柜子前
从一个房间移动到另一个房间
```

输入输出：

```text
输入：current_base_pose, target_base_stance
输出：base path / base actions
```

避碰方式：

- 用 robot footprint inflation 扩张障碍物；
- 用圆、矩形或多个 offset circles 近似机器人底盘；
- 路径 rollout 时持续检查 footprint 是否碰撞；
- 执行后用 physics contact 再过滤。

#### 最后一米 / 操作站位避碰

用 cuRobo。

cuRobo 适合做：

- 上肢避碰；
- 从候选 base stance 判断 EEF pose 是否可达；
- 局部 whole-body planning；
- 抓着物体时 attached object collision；
- 开柜门 / 拉抽屉时 constrained EEF motion。

推荐组合：

```text
长程导航：navmesh / A* / occupancy planner
局部操作：stance sampling + cuRobo arm / whole-body validation
```

不建议：

```text
只用 cuRobo 从当前点直接规划到远处餐桌
```

原因是 cuRobo 是 motion generation / trajectory optimization，不是完整的导航栈。
它不负责建图、房间级路径搜索、语义导航、动态局部规划等。

### 2. 如何自动得到移动目标位置？

不要让 task 给机器人 pose。task 给语义目标。

例如：

```text
任务：去灶台上拿苹果到餐桌的盘子里
```

task spec 应该类似：

```yaml
skills:
  - type: pick
    object: apple
    source: stove_counter
  - type: place
    object: apple
    target: plate
    relation: on_top
```

pipeline 自动做：

```text
pick:
  apple pose
  -> apple grasp candidates
  -> pre_pick / pick / post_pick EEF poses
  -> 以 pre_pick/pick 为目标采样 base stance
  -> 筛掉不能导航、会撞、手够不到的 stance

place:
  plate pose / receptacle affordance
  -> 采样 apple final pose
  -> 根据 grasp transform 推出 place hand pose
  -> pre_place / place / post_place EEF poses
  -> 以 place hand pose / plate 为目标采样 base stance
  -> 筛掉不能导航、会撞、手够不到的 stance
```

站位采样可以这样：

```text
target_point = object center / grasp pose / place hand pose / handle pose

for i in attempts:
  p = sample_navmesh_point_near(target_point, radius_range)
  yaw = face(target_point - p) + yaw_noise + arm_bias
  candidate = (p.x, p.y, yaw)
```

然后过滤：

```text
if not on_navmesh(candidate): reject
if not same_nav_island(current, candidate): reject
if footprint_collision(candidate): reject
if not visible_or_unoccluded(candidate, target): reject, optional
if not path_exists(current_base, candidate): reject
if not curobo_ik(pre_pick/pre_place, base=candidate): reject
if not curobo_plan(short motion, base=candidate): reject
if carrying object and attached collision fails: reject
```

最后在 valid candidates 里按 score 选：

```text
score =
  - nav path length
  - yaw error
  - 距离 preferred reach band 的偏差
  - joint limit proximity
  - collision margin penalty
  - occlusion penalty
```

可以选最优，也可以从 top-k 里随机选，增加数据多样性。

### 3. 不同场景下距离和参数能通用么？

具体数值不应该完全固定，但规则可以通用。

不要写死：

```text
机器人总是站在物体前 0.7m
```

应该用 robot-normalized 和 target-normalized 参数：

```text
preferred_standoff_min = base_radius + safety_margin
preferred_standoff_max = arm_max_reach - grasp_margin
nav_inflation = base_radius + safety_margin
sampling_radius = preferred_standoff_max + scene_margin
target_visibility_height = camera_height 或 shoulder height
```

目标相关参数从几何和语义里来：

```text
object AABB / OBB
receptacle affordance frame
cabinet front direction
handle pose
support surface normal
visible/exposed side faces
```

skill 相关参数从动作类型来：

```text
pick:
  必须能到 pre_pick / pick / post_pick

place:
  必须能到 pre_place / place / post_place，并考虑 held object collision

open cabinet:
  必须能到 handle pre-grasp / handle grasp / pull path
```

建议默认配置：

```yaml
stance_sampling:
  attempts: 200
  top_k: 5
  distance_min: auto  # base_radius + margin
  distance_max: auto  # arm_max_reach - margin
  yaw_noise_deg: 15
  same_room_required: true
  visibility_check: true
  footprint_collision_check: true
  curobo_ik_check: true
  curobo_short_plan_check: true
```

也就是说：**参数结构通用，具体数值根据机器人尺寸、手臂 reach、目标几何自适应。**

### 4. 执行后筛选怎么做？

建议三层过滤。

#### 执行前过滤

还没跑 physics 前先剔除：

- 找不到语义目标；
- object/receptacle 不可从 navmesh 访问；
- 当前 base 到 candidate stance 没路径；
- candidate stance 底盘 footprint 碰撞；
- cuRobo IK 失败；
- cuRobo arm motion plan 失败；
- 抓着物体时 attached-object collision 失败。

#### 执行中监控

执行时 fail early：

- base path tracking timeout；
- base / torso 发生不允许的碰撞；
- arm 和环境发生不允许的碰撞；
- 抓取后 target object 掉落；
- grasp 失败；
- cabinet/drawer joint 没按预期变化；
- object velocity 爆炸；
- robot joint 接近极限或控制失败；
- 长时间无进展。

#### 执行后过滤

episode 结束后检查：

- 最终 task predicate 是否成功；
- subtask predicate 是否按顺序完成；
- collision count 是否低于阈值；
- base path length / duration 是否合理；
- arm/base velocity、acceleration、jerk 是否过大；
- object 是否稳定放置；
- 图像、depth、state 是否有效；
- replay 是否能复现成功。

建议 hard metrics：

```text
task_success == true
replay_success == true
robot_self_collision_count == 0
base_non_ground_collision_count <= threshold
target_object_dropped_after_grasp == false
timeout == false
no NaN state/action/obs
```

建议 soft metrics：

```text
arm jerk 偏大
base path 过长或绕路
pause 时间过长
planner retry 次数过多
target 不在相机视野
collision margin 太小
```

## 推荐通用 Pipeline

### Stage 0: 场景和导航数据准备

每个 scene 预处理：

```text
加载静态几何和 movable objects
构建 navmesh 或 2D occupancy grid
按 robot footprint inflate obstacles
计算 nav islands / connected components
缓存 support surfaces / receptacles / handles / AABBs
可选：预计算常见 surface 的 reachability map
```

需要缓存的数据：

```text
scene_nav:
  navmesh 或 occupancy grid
  每个 navigable point 的 island id
  room labels
  distance transform

robot:
  base footprint
  base_radius / footprint offsets
  arm reach min/max
  camera height / shoulder height
  cuRobo config

objects:
  world pose
  AABB / OBB
  support surface
  affordance frame
  grasp candidates
  handle candidates
```

### Stage 1: Task Instance Sampling

采样物体和容器布局时就过滤掉不可达样本：

```text
for each target object:
  sample placement on support
  if not accessible_from_navmesh(object): reject

for each target receptacle:
  if not accessible_from_navmesh(receptacle): reject
```

### Stage 2: Skill Expansion

把语义 skill 展开成几何约束。

pick：

```text
object pose -> grasp candidates -> pre_pick / pick / post_pick EEF poses
```

place：

```text
target receptacle -> sampled final object pose
-> 根据 grasp transform 得到 hand pose
-> pre_place / place / post_place EEF poses
```

open cabinet / drawer：

```text
handle link pose -> pre_handle / handle_grasp
-> constrained pull / push trajectory
```

每个 skill 都应该暴露：

```text
first_critical_eef_pose
critical_eef_poses
target_object
target_receptacle / target_handle
allowed_contacts
```

### Stage 3: 候选站位采样

输入一个 interaction target：

```text
target_point = EEF target position 或 object/receptacle affordance point
```

采样：

```text
for i in attempts:
  p = sample_navmesh_point_near(target_point, radius_range)
  yaw = face(target_point - p) + yaw_noise + arm_bias
  candidate = (p.x, p.y, yaw)
```

候选分布可以混合：

- 目标周围 polar ring；
- object/receptacle AABB 侧面；
- counter/cabinet 的 front side；
- same-room navmesh points；
- 最近无遮挡 navmesh points；
- 历史成功站位 memory。

### Stage 4: 候选站位过滤

快速过滤：

```text
on_navmesh(candidate)
same_nav_island(candidate, current_base)
same_room(candidate, target), if required
base_footprint_free(candidate)
target_visible(candidate, target), optional
path_exists(current_base, candidate)
```

机器人级过滤：

```text
把 robot base 设置成 candidate
检查 whole-body static collision
对每个 critical EEF pose:
  cuRobo IK with world collision
对第一个 short motion:
  cuRobo plan_pose
如果手里拿着物体:
  attach object 到 EEF
  collision check attached object
```

选择：

```text
valid_candidates -> score -> choose best 或 sample top-k
```

### Stage 5: 长程底盘路径规划

选好站位后：

```text
path = plan_base_path(current_base, target_stance)
```

可用：

- simulator navmesh `PathFinder.find_path`；
- A* on occupancy grid；
- RRT / RRTConnect in SE(2)；
- Nav2-style global planner。

执行时把 path 转成 base actions：

```text
for waypoint in path:
  rotate toward waypoint
  move to waypoint
final rotate to manipulation yaw
```

holonomic base：

```text
vx, vy, wz
```

differential base：

```text
v, wz
```

建议同时记录：

```text
base pose trajectory
base velocity/action trajectory
```

前者方便 debug 和 replay，后者适合训练策略。

### Stage 6: 上肢 / 局部 whole-body 规划

到达站位后重新查询当前 scene state，再规划上肢：

pick：

```text
update cuRobo obstacles
plan current -> pre_pick
plan pre_pick -> pick
close gripper
plan pick -> post_pick with attached object
```

place：

```text
update cuRobo obstacles
attach held object
plan current -> pre_place
plan pre_place -> place
open gripper
plan place -> post_place
```

open cabinet / drawer：

```text
plan current -> pre_handle
plan pre_handle -> handle
close gripper / attach handle if needed
execute constrained EEF path
validate cabinet/drawer joint changed enough
```

大多数情况下建议 manipulation 时固定 base，只规划 arm/torso。只有在确实需要时，
再启用 cuRobo whole-body local refinement。

### Stage 7: 执行和记录

每一步记录：

```text
obs:
  rgb / depth / segmentation / proprio

actions:
  base action
  arm action
  gripper action

states:
  robot base pose
  robot joint state
  EEF pose
  object poses
  articulated object qpos

metadata:
  skill id
  subgoal id
  target object id
  target receptacle id
  selected stance
  planner diagnostics
```

建议加 phase annotation：

```text
nav_to_pick
pre_pick
pick
post_pick
nav_to_place
pre_place
place
post_place
open_handle
pull
release_handle
```

这对后续训练和调试都很有用。

### Stage 8: 验证、Replay、收录数据

episode 结束后：

```text
检查最终 task predicate
检查 subtask predicate 顺序
统计 collision metrics
统计 motion smoothness
settle 后检查物体稳定性
检查 timeout / planner fallback 次数
从初始状态 replay saved actions
通过则保存为训练数据
失败则保存 debug metadata 或丢弃
```

推荐 acceptance policy：

```yaml
hard:
  task_success: true
  replay_success: true
  robot_self_collision_count: 0
  base_non_ground_collision_count: 0
  target_object_dropped_after_grasp: false
  timeout: false
  nan_or_invalid_obs: false

soft:
  arm_jerk_percentile:
    max_warning: ...
  base_path_efficiency:
    max_warning: ...
  near_collision_margin:
    min_warning: ...
  retries_used:
    max_warning: ...
```

## 推荐接口草图

```python
class MobileManipPipeline:
    def generate_episode(self, task_spec, scene):
        self.scene_query.refresh(scene)
        self.nav_map.build_or_load(scene)

        expanded_skills = self.skill_expander.expand(task_spec, scene)

        for skill in expanded_skills:
            if skill.requires_navigation:
                stance = self.find_stance_for_skill(skill, scene)
                base_traj = self.base_planner.plan(scene.robot.base_pose, stance)
                self.executor.execute_and_record(base_traj, phase=skill.nav_phase)

            arm_traj = self.skill_planner.plan(skill, scene)
            self.executor.execute_and_record(arm_traj, phase=skill.name)

            if not self.online_monitor.skill_ok(skill):
                raise EpisodeRejected(...)

        metrics = self.qa.evaluate(scene, self.recorder)
        if not metrics.accepted:
            raise EpisodeRejected(metrics)

        self.recorder.save()
```

站位搜索：

```python
def find_stance_for_skill(skill, scene):
    target_pose = skill.first_critical_eef_pose
    candidates = stance_sampler.sample(
        target_point=target_pose.position,
        target_object=skill.target_object,
        receptacle=skill.target_receptacle,
        attempts=200,
    )

    valid = []
    for cand in candidates:
        if not nav_map.path_exists(scene.robot.base_pose, cand):
            continue
        if nav_map.footprint_collision(cand):
            continue
        if not scene_query.visible_or_unoccluded(cand, skill.interaction_point):
            continue
        if not curobo.static_collision_free(robot_q_with_base(cand)):
            continue
        if not curobo.can_reach(skill.critical_eef_poses, base_pose=cand):
            continue
        valid.append(cand)

    if not valid:
        raise NoFeasibleStance(skill)
    return choose_top_k(valid, score_fn=stance_score)
```

## 针对你当前系统的实现顺序

建议按这个顺序做，不要一口气上 full whole-body：

1. **先做 `NavMap` 抽象**
   - 有 navmesh 就用 navmesh；
   - 没有 navmesh 就从 USD / collision mesh 构建 2D occupancy；
   - 提供 `sample_near`、`path_exists`、`plan_path`、`footprint_collision`。

2. **做 `StanceSampler`**
   - 输入 target object / receptacle / EEF pose；
   - 输出候选 base `xyyaw`；
   - 用 polar ring、AABB side、front-side prior，而不是 task 写死 pose。

3. **做 `StanceValidator`**
   - nav checks；
   - footprint collision；
   - cuRobo IK；
   - cuRobo short plan；
   - held object attached collision。

4. **做 `NavigateSkill`**
   - 输入语义目标和下一个 manipulation skill；
   - 找 stance；
   - 规划 base path；
   - 执行并记录 base trajectory。

5. **保持现有 PnP skill**
   - 到达站位后重新读取当前 base 和 object pose；
   - 重新生成 EEF targets；
   - 用 cuRobo 做 arm planning。

6. **补 QA**
   - 碰撞；
   - 掉物体；
   - 超时；
   - 平滑度；
   - replay success；
   - 图像/state 有效性。

## cuRobo 在你的系统里应该怎么用

推荐使用 cuRobo 做：

- 上肢避碰；
- 候选站位下的可达性验证；
- 最后一米的局部 whole-body refinement；
- 抓着物体时的 attached object collision；
- 开柜门 / 拉抽屉时的 constrained EEF motion。

推荐使用 navmesh / A* / occupancy planner 做：

- 跨区域、跨房间、灶台到餐桌这种长程底盘路径；
- 粗略底盘避障；
- 非完整约束底盘路径；
- 路径是否存在和路径长度估计。

一句话：

```text
长程移动靠导航图，最后一米靠站位采样 + cuRobo。
```

## 一个完整例子：苹果从灶台到餐桌盘子

### TaskSpec

```yaml
task: apple_stove_to_plate
skills:
  - type: pick
    object: apple
    source: stove_counter
  - type: place
    object: apple
    target: plate
    relation: on_top
```

### Pipeline 展开

```text
1. 查询 apple pose 和 plate pose

2. 生成 apple grasp candidates
   -> pre_pick / pick / post_pick

3. 为 pick 采样 base stance
   -> 在 apple/stove_counter 前方或附近 navmesh 采样
   -> footprint check
   -> path_exists
   -> cuRobo IK/check plan 到 pre_pick/pick
   -> 选一个 stance_pick

4. base planner:
   current_base -> stance_pick
   -> 生成 nav_to_pick actions

5. 到达后重新规划上肢:
   current -> pre_pick -> pick -> close gripper -> post_pick

6. 生成 place target:
   sample apple final pose on plate
   -> derive place hand pose
   -> pre_place / place / post_place

7. 为 place 采样 base stance:
   -> 在 plate/dining_table 附近 navmesh 采样
   -> carrying apple 时做 attached-object reachability/collision check
   -> 选 stance_place

8. base planner:
   current_base -> stance_place
   -> 生成 nav_to_place actions

9. 到达后重新规划上肢:
   current -> pre_place -> place -> open gripper -> post_place

10. settle physics

11. 验证:
    apple on plate
    apple not dropped during transport
    no forbidden collision
    replay success
    trajectory metrics 合格

12. 保存 dataset
```

## 建议默认阈值

先用保守参数起步：

```yaml
generation:
  max_episode_attempts: 100
  max_stance_attempts_per_skill: 200
  max_nav_path_length_ratio: 3.0
  max_base_collision_count: 0
  max_robot_self_collision_count: 0
  max_arm_world_collision_count: 0
  max_object_drop_count: 0
  require_replay_success: true

stance:
  require_same_nav_island: true
  require_visibility: true
  require_curobo_ik_for_all_critical_poses: true
  require_curobo_plan_to_first_pose: true
  top_k_randomization: 5

navigation:
  obstacle_inflation: robot_base_radius + 0.05
  waypoint_pos_tolerance: 0.05
  final_pos_tolerance: 0.08
  final_yaw_tolerance_deg: 10

manipulation:
  curobo_collision_activation_distance: 0.005_to_0.02
  attached_object_collision: true
  settle_steps_after_grasp: 10_to_30
  settle_steps_after_place: 30_to_50
```

这些数字不要当成永久真理。它们只是起步配置。真正通用性来自规则：

```text
机器人尺寸归一化
目标几何归一化
站位采样 + 多级验证
执行后 QA 筛选
```

## 最终建议

你要设计的通用数据生成器，本质上应该是一个 **semantic-to-geometric compiler**：

```text
自然语言 / task spec:
  “把灶台上的苹果拿到餐桌的盘子里”

语义解析:
  apple
  stove_counter
  dining_table
  plate

几何展开:
  pick EEF poses
  place object pose
  place EEF poses

站位规划:
  自动采样 pick stance 和 place stance
  用 navmesh、footprint、visibility、cuRobo reachability 过滤

运动规划:
  navmesh/A* 负责长程 base path
  cuRobo 负责上肢/局部 whole-body

执行:
  仿真执行并记录 actions/states/observations

筛选:
  task predicates + collision + smoothness + replay
```

这样比让 task 文件写死机器人 `xyzrpy` 更鲁棒，也比手工写每个场景的
`base_motion_list` 更可扩展。它综合了 Habitat 的 navmesh accessibility、
OmniGibson 的 cuRobo stance validation、GenManip 的 skill/recording workflow，
以及 BEHAVIOR 的 QA 过滤机制。
