# 移动操控任务自动化数据采集与导航方案

## 1. 背景与目标

当前 RoboLab 已经支持在 `task.py` 中显式编写 `skill_plan`，并已有 `grasp(...)`、`place(...)`、`go_home(...)`、`base_forward(...)`、`base_turn_left(...)` 等技能接口。以 `robolab/lyt_tasks/test_tasks/kitchen_pnp_lift2.py` 为例，移动底盘目前主要通过手写的 open-loop 位移和转向组合完成。

对于“将厨房的苹果放到客厅茶几的盘子里”这类长程移动操控任务，手写底盘轨迹会很脆弱：场景变化、目标物体初始位置变化、桌椅遮挡和机器人初始位姿变化都会让固定移动距离失效。因此建议新增一个自动导航技能，将任务流程从：

```python
base_turn_left(1.57),
base_forward(2.0),
grasp(object="apple", ...),
base_turn_right(3.14),
base_forward(1.5),
place(object="apple", target="plate", ...),
```

升级为：

```python
navigate_to_object("apple", purpose="pick", arm="left"),
grasp(object="apple", arm="left", ...),
navigate_to_object("plate", purpose="place", arm="left"),
place(object="apple", target="plate", arm="left", ...),
go_home(),
```

目标是形成一条稳定的数据采集流水线：

1. 在每次执行导航 skill 时，基于当前仿真环境生成二维可通行地图。
2. 在每个 episode 运行时从仿真中读取任务目标物体位置。
3. 根据目标位置、障碍物、机器人底盘尺寸和机械臂可达空间，自动选择合适停靠位姿。
4. 使用经典最短路径算法规划到停靠点的路径。
5. 将路径转换成 Lift2 的 `base_xyyaw` 速度控制命令执行。
6. 到达后继续执行现有 pick/place skill。
7. 自动记录 HDF5、视频、机器人状态、导航元数据和失败原因，用于后续筛选高质量轨迹。

## 2. 当前代码基础

仓库中和本方案直接相关的现有模块如下：

- `robolab/core/task/skills.py`
  - 定义 `SkillStep`、`grasp`、`place`、`move_base`、`delta_base`、`navigate_to_object`、`navigate_to_pose` 等技能描述。
  - `move_base_to` 语义和 `navigate_to_object` 重合，已删除；低层调试仍保留 open-loop 的 `move_base` / `delta_base`。

- `examples/run_abs_ik_pick_place.py`
  - 当前 `skill_plan` 执行入口。
  - `_execute_base_skill(...)` 已识别 `navigate_to_object` / `navigate_to_pose`。
  - `_read_object_pos_w(env, name)` 已能从 `env.scene[name].data.root_pos_w` 获取目标物体世界坐标。
  - grasp/place 的 waypoint 逻辑已经可以复用。

- `robolab/core/world/world_state.py`
  - 已提供 `WorldState.get_pose(...)`、`get_bbox(...)`、`get_aabb(...)`、`get_centroid(...)`。
  - bbox 返回的是 env-local 坐标，适合和导航地图统一坐标系。

- `robolab/core/scenes/utils.py`
  - `import_scene(...)`、`scrape_scene(...)` 能从 USD 中枚举 dynamic、kinematic、static 对象。
  - 若需要查询静态家具几何，需要在地图生成阶段直接解析完整 USD，而不只依赖 task 的 `contact_object_list`。

- `robolab/robots/lift2.py`
  - `Lift2BaseXYYawAction` 已支持 `(vx, vy, wz)` 的底盘速度控制。
  - `LIFT2_MOBILE_DUAL_ARM_ABSIK_SCHEMA` 和 `LIFT2_MOBILE_DUAL_ARM_RELIK_SCHEMA` 都包含 `"base": "base_xyyaw"`。

因此最小闭环不是重写 pick/place，而是在现有 `SkillStep` 和 runner 之间补上：

- 地图构建器。
- 导航规划器。
- 停靠点生成与打分器。
- 路径跟踪控制器。
- 运行日志与可视化工具。

## 3. 外部代码调研：EBench / BEHAVIOR-1K

### 3.1 EBench 与 GenManip

调研来源：

- EBench 主仓库：https://github.com/InternRobotics/EBench
- GenManip 仓库：https://github.com/InternRobotics/GenManip

结论：

- EBench 主仓库本身更像 benchmark 入口，README 中说明它包含 reference baselines 和 convenience scripts；仿真 runtime、`gmp` CLI、数据和资产分散在 GenManip、genmanip-client、HuggingFace 资产等仓库。
- EBench README 明确强调 mobile manipulation、long-horizon、capability diagnosis，但主仓库没有发现直接的“根据目标物体自动采样停靠点并导航过去”的核心实现。
- GenManip 中可见的规划相关代码主要在 `genmanip/utils/planner/curobo/` 和 `genmanip/utils/planner/mplib/`，偏向机械臂 IK / motion planning / collision checking，而不是完整的 house-level base navigation。
- `genmanip/utils/planner/curobo/base.py` 中 `CuroboPlanner` 使用 cuRobo 的 `MotionGen`、`IKSolver`、`WorldConfig`、mesh collision checker 做 manipulator planning。这对我们后续“停靠点候选是否让手臂可达”的第二阶段增强有参考价值，但不适合作为第一版全局二维导航的直接基础。

对 RoboLab 的可借鉴点：

1. EBench/GenManip 的优点是 benchmark/data pipeline 边界清楚，适合参考它的“评测入口与底层 runtime 分离”思路。
2. cuRobo planner 可以作为停靠点验证的增强项：第一版用几何 reachability，第二版对候选 dock pose 调用 IK dry-run 或 cuRobo collision checking。
3. 不建议第一版把 GenManip 的 planner 直接接进导航，因为我们的首要验收是让用户肉眼检查地图、停靠点和路径，A* + debug PNG 更透明。

### 3.2 BEHAVIOR-1K / OmniGibson

调研来源：

- BEHAVIOR-1K 主仓库：https://github.com/StanfordVL/BEHAVIOR-1K
- action primitive 文档：https://behavior.stanford.edu/reference/action_primitives/starter_semantic_action_primitives.html
- 相关源码路径：`OmniGibson/omnigibson/action_primitives/starter_semantic_action_primitives.py`

BEHAVIOR-1K 里最值得参考的是 `StarterSemanticActionPrimitives` 的导航-操控衔接方式：

- `_navigate_if_needed(obj, eef_pose=None)`
  - 先更新障碍物。
  - 若未指定 `eef_pose`，先采样 grasp pose。
  - 调用 `_target_in_reach_of_robot(...)` 判断当前 base pose 下手部目标是否已经可达。
  - 如果可达，不导航；如果不可达，再 `_navigate_to_obj(...)`。

- `_navigate_to_obj(obj, eef_pose=None, skip_obstacle_update=False)`
  - 调用 `_sample_pose_near_object(...)` 在物体附近采样 base pose。
  - 如果没有有效 pose，抛出 planning error。
  - 有效 pose 交给 `_navigate_to_pose(...)` 执行。

- `_sample_pose_near_object(...)`
  - 在目标 eef pose 周围按照半径范围随机采样 2D base pose。
  - yaw 设置为朝向目标，并根据平均机械臂工作空间做偏移。
  - 候选点需要在目标所在房间。
  - 用 `_validate_poses(...)` 批量验证候选点。

- `_validate_poses(...)`
  - 对候选 base pose 先做 collision checking。
  - 如果给定了 eef pose，再把候选 base pose 写入 candidate joint position，并检查手部目标是否可达。
  - 如果机器人手里拿着物体，会把 held object 作为 attached object 参与碰撞检查。

- `_navigate_to_pose(...)`
  - 把 2D pose 转成 base footprint 的 3D pose。
  - 用 cuRobo 只规划 base embodiment 的 joint motion。
  - 再执行 motion plan。

- `_navigate_to_pose_direct(...)`
  - 作为不走 planner 的直接控制版本，循环计算机器人坐标系下的目标误差。
  - 如果朝向误差大，先原地转向；否则发送 holonomic 或 differential base action。
  - 最后再旋转到目标 yaw。

对 RoboLab 的可借鉴点：

1. “先判断当前是否可达，不可达再导航”值得保留。这样如果机器人已经在目标旁边，不会产生多余底盘动作。
2. 停靠点不是只看地图可通行，还要验证手部目标 pose 可达。我们第一版先用几何 reachability；第二版再接 IK/collision dry-run。
3. pick 和 place 的停靠点验证不同。place 时手里有物体，BEHAVIOR-1K 会考虑 attached object；我们至少要在日志中区分 `purpose="pick"` 和 `purpose="place"`，后续给 place 增加更大的 safety margin。
4. 候选点采样可以先围绕目标做圆环采样，再按房间/连通性/碰撞/机械臂可达性过滤；这和我们原方案一致。
5. 可视化很重要。BEHAVIOR-1K 的 `_draw_plan` 会把 plan 映射到 traversability map 上显示；我们应该在每个阶段都导出 PNG/JSON，让用户先验收地图、dock pose 和 path。

差异与取舍：

- BEHAVIOR-1K 依赖 OmniGibson 自带 traversability map、segmentation map、cuRobo motion generator；RoboLab 当前更直接的资产来源是 scene USD 和 `WorldState.get_bbox(...)`。
- BEHAVIOR-1K 的 base navigation 更像基于已有 trav_map / cuRobo 的 motion planning；我们的第一阶段目标是从 RoboLab 房屋 USD 自己生成 occupancy grid，先用 A* 做透明、可调试的全局规划。
- BEHAVIOR-1K 随机采样候选 base pose；RoboLab 第一版建议使用确定性圆环采样加打分，便于复现实验和 debug。

## 4. 总体架构

推荐把系统拆成 5 层：

```text
task.py
  写明任务语义和高层流程
  navigate_to_object -> grasp -> navigate_to_object -> place

Skill API
  robolab.core.task.skills
  新增/扩展 navigate_to_object、navigate_to_pose

Navigation Runtime
  运行时读取目标 pose、当前机器人 pose，并基于当前仿真状态构建/更新地图
  选择停靠点，规划路径，执行底盘控制

Navigation Map
  阶段性验收时可从 USD 离线生成 occupancy grid
  最终 nav skill 内部应从当前仿真环境生成 runtime occupancy grid

Data Collection Runner
  批量运行 task
  记录 HDF5、视频、robot_states.csv、navigation_trace.json
```

建议新增目录：

```text
robolab/core/navigation/
  __init__.py
  map_builder.py
  occupancy_grid.py
  docking.py
  planner.py
  controller.py
  runtime.py
  debug_viz.py

scripts/
  build_navigation_maps.py
  inspect_navigation_map.py
  inspect_navigation_docking.py
  inspect_navigation_path.py

examples/
  run_mobile_manipulation_skill_plan.py
```

也可以先不拆得太细，第一阶段只实现 `map_builder.py`、`docking.py`、`planner.py`、`runtime.py`，待逻辑稳定后再整理。

## 5. 坐标系约定

这一点非常关键，建议在实现前先固定下来：

- 地图坐标使用 scene-local / env-local 坐标，即去掉 `env.scene.env_origins[env_id]` 后的坐标。
- `WorldState.get_pose(..., is_relative=True)` 和 `WorldState.get_bbox(...)` 已经返回 env-local 坐标，应优先使用。
- `env.scene[name].data.root_pos_w` 是 world 坐标，若直接使用，需要减去 `env.scene.env_origins`。
- Lift2 当前位姿可从 `env.scene["robot"].data.root_pos_w/root_quat_w` 读取，同样要转换到 env-local 后给导航使用。
- 最终发送给 `base_xyyaw` 的命令是机器人 base frame 下的 `(vx, vy, wz)`，不是世界坐标速度。

建议统一封装：

```python
def robot_pose_xyyaw_env(env) -> torch.Tensor:
    # return shape: (num_envs, 3), x/y/yaw in env-local frame

def object_pose_xyz_env(env, name: str) -> torch.Tensor:
    # return shape: (num_envs, 3), xyz in env-local frame

def world_xy_to_grid(xy) -> tuple[int, int]:
    # scene-local meter -> grid row/col

def grid_to_world_xy(cell) -> tuple[float, float]:
    # grid row/col -> scene-local meter
```

## 6. 房屋平面化与可通行地图

### 6.1 地图输入

地图生成输入建议为：

- scene USD 路径。
- 地图分辨率，例如 `0.03m` 或 `0.05m`。
- 高度截断规则：`z_min <= z <= 1.5m` 的有体积资产作为障碍物。
- 机器人安全参数：
  - 底盘 footprint 半径或多边形。
  - safety margin，例如 `0.08m ~ 0.15m`。
  - 最小门宽/通道宽过滤阈值。

### 6.2 障碍物定义

用户提出的规则是：“整个房屋里资产在 1.5 米以下有体积的就是障碍物”。建议细化为：

- 对每个 mesh / rigid body / static xform 取世界或 scene-local bbox。
- 只要 bbox 与 `[floor_z + z_epsilon, floor_z + 1.5]` 有交集，就认为它贡献障碍物；不再因为物体小而剔除。
- 对墙、柜子、桌子、沙发、茶几、岛台、电器、门框、苹果、盘子、杯子等都纳入障碍投影。
- 小物体如果放在桌子上，它的 XY 投影会自然和桌子重合；这不会引入额外语义特判。
- 真正被忽略的应主要是高度不在截断范围内的资产，例如吊灯、吊柜上方部分，此外还有地面、相机、材质、机器人自身等非场景障碍元素。

推荐区分三类资产：

```text
static_obstacles:
  墙体、地面上不可移动大件家具、电器、门框等

support_surfaces:
  桌子、茶几、台面、柜台；既是障碍物，也是目标可达性参考面

manipulation_objects:
  苹果、盘子、碗、杯子等任务物体；进入障碍投影，也保留 bbox 供停靠点采样
```

第一版不再按 bbox 尺寸或名称把任务小物体排除出全局障碍。`min_xy_area` 只用于跳过退化 mesh 面片，不用于把整个资产判定为非障碍。

### 6.3 Occupancy Grid 生成

地图结构建议保存为：

```python
@dataclass
class OccupancyGrid:
    resolution: float
    origin_xy: tuple[float, float]
    size_xy: tuple[int, int]
    occupied: np.ndarray       # bool[H, W], 原始障碍
    inflated: np.ndarray       # bool[H, W], 按机器人 footprint 膨胀后
    unknown: np.ndarray | None # 可选
    metadata: dict
```

生成步骤：

1. 打开 scene USD。
2. 遍历需要参与导航的 prim。
3. 对每个 prim 计算 bbox 或 mesh world bound。
4. 判断 bbox 是否低于 1.5m 且有实际体积。
5. 将 bbox 的 XY 投影 rasterize 到 `occupied`。
6. 对 `occupied` 做形态学膨胀，膨胀半径为：

```text
inflate_radius = robot_footprint_radius + safety_margin
```

7. 对过窄通道做一次 connected-component 或 distance-transform 检查。
8. 保存：

```text
assets/navigation_maps/{scene_name}_{hash}.npz
assets/navigation_maps/{scene_name}_{hash}.json
assets/navigation_maps/{scene_name}_{hash}_debug.png
```

如果 USD bbox 对某些复杂物体过粗，第一版可以接受，因为导航只要求保守可通行；后续再用 mesh 三角面投影或物理 collision shape 提升精度。

### 6.4 地图缓存

地图可以离线构建，也可以首次运行自动构建。建议缓存 key 包含：

- scene USD 绝对路径。
- scene 文件 mtime 或 sha1。
- resolution。
- height cutoff。
- robot footprint 参数。
- obstacle filter 参数。

只要 key 未变，就复用已有 `.npz`，避免每个 episode 重建地图。

## 7. 停靠点生成规则

导航的关键不是“到目标点”，而是“到一个既不碰撞、又能操作目标的 base pose”。因此停靠点应该是 `(x, y, yaw)`，不是单纯 `(x, y)`。

### 7.1 输入

```text
target_name: "apple" 或 "plate"
purpose: "pick" 或 "place"
arm: "left" / "right"
target_pose_env: xyz + quat
target_bbox_env: 8 corners
current_robot_pose: x/y/yaw
occupancy_grid: inflated grid
robot_profile: Lift2 几何和机械臂参数
```

### 7.2 候选采样

围绕目标物体 XY 位置采样一圈候选点：

```text
radius range:
  pick: 0.45m ~ 0.85m
  place: 0.50m ~ 0.95m

angle samples:
  每 10 度或 15 度采样一次

yaw:
  默认朝向目标 yaw = atan2(target_y - base_y, target_x - base_x)
```

对每个候选 `(x, y, yaw)` 做过滤：

1. base footprint 不与 `inflated` 障碍碰撞。
2. 候选点所在 grid cell 可通行。
3. 从当前机器人位置到候选点存在路径。
4. 目标点到机器人 base 的距离落在机械臂可达范围内。
5. 目标在所选手臂侧更优：
   - 左臂优先让目标落在机器人局部坐标 `y > 0`。
   - 右臂优先让目标落在机器人局部坐标 `y < 0`。
6. 停靠后 TCP 的 pre-grasp/pre-place offset 不明显穿过桌面或障碍物。

### 7.3 机械臂可达性近似

第一阶段不要引入完整 IK 搜索，可以先做几何近似：

```text
target_in_base = transform_world_to_base(target_xyz, base_xyyaw)
horizontal_distance = norm(target_in_base.xy - arm_shoulder_xy)
height = target_in_base.z

valid if:
  min_reach <= horizontal_distance <= max_reach
  z_min <= height <= z_max
  target 位于对应手臂半空间或中线附近
```

建议初始参数：

```text
min_reach: 0.25m
max_reach: 0.85m
z_min: 0.25m
z_max: 1.35m
preferred_lateral:
  left arm: +0.10m 到 +0.60m
  right arm: -0.60m 到 -0.10m
```

这些参数需要用实际 Lift2 grasp/place 成功率校准。第二阶段可以在候选点上调用 IK dry-run，验证 pre_grasp、grasp、pre_place、place waypoint 都可达。

### 7.4 候选打分

过滤后对候选点打分，选择最低分：

```text
score =
  w_path * path_length
  + w_turn * abs(yaw_delta)
  + w_reach * abs(distance_to_target - preferred_reach)
  + w_side * arm_side_penalty
  + w_clearance * inverse_clearance_penalty
  + w_stability * near_obstacle_or_table_edge_penalty
```

推荐第一版权重：

```text
w_path = 1.0
w_turn = 0.2
w_reach = 0.5
w_side = 0.6
w_clearance = 0.8
w_stability = 0.4
```

若没有任何候选点可行，降级策略：

1. 放宽 arm side 约束。
2. 扩大采样半径。
3. 降低 preferred reach 权重。
4. 若仍失败，记录 `NO_VALID_DOCK_POSE` 并终止该 episode。

## 8. 路径规划

### 8.1 第一版算法

建议第一版使用 A*：

- 8-connected grid。
- cost：
  - 直走 `1.0`
  - 斜走 `sqrt(2)`
  - 靠近障碍物增加 clearance cost
- heuristic：欧氏距离或 octile distance。

相比 Dijkstra，A* 更快；相比 RRT，A* 在二维规则地图上更稳定、可复现、容易调试。

### 8.2 路径后处理

规划出的 cell path 不建议直接逐格跟踪，应做后处理：

1. line-of-sight shortcut，去掉不必要拐点。
2. Douglas-Peucker 或简单角度阈值压缩 waypoint。
3. 对 waypoint 做最小间距限制，例如 `0.15m ~ 0.25m`。
4. 最后一个 waypoint 使用 dock pose 的精确 `(x, y, yaw)`。

### 8.3 动态障碍

最终 `navigate_to_object` 每次执行时应先基于当前仿真环境重建一次全局 runtime map，因此已经被抓起、放下、随机化或移动过的物体都应反映到本次导航地图中。离线 USD 地图只用于阶段性验收，不应作为数据采集时的唯一地图来源。

导航执行过程中如果又出现被推开的椅子、掉落物体、任务物体移动到新位置等动态变化，可以再加入运行时局部更新：

- 每 N step 从 `WorldState.get_bbox(...)` 查询可移动大物体。
- 在局部窗口内更新 occupancy。
- 使用 A* 重新规划当前 pose 到 dock pose。

## 9. 路径执行控制

Lift2 底盘 action 已经是 `base_xyyaw`，输入为机器人 base frame 下的 `(vx, vy, wz)`。因此导航 controller 可以做成一个简单的 waypoint follower。

这里的 waypoint follower 不是新的路径规划器，也不是新的高层 skill。它是路径执行控制器：A* 输出的是一串世界坐标 waypoint，waypoint follower 在每个仿真 step 读取机器人当前 `(x, y, yaw)`，计算“下一个 waypoint 在机器人坐标系下在哪里”，再输出一帧 `base_xyyaw=(vx, vy, wz)` 速度命令。它负责把离散路径真实执行成仿真里的底盘运动。

### 9.1 控制逻辑

对当前 waypoint：

1. 读取机器人 env-local pose `(x, y, yaw)`。
2. 计算世界坐标误差 `dx, dy`。
3. 将误差旋转到 robot base frame，得到 `ex_b, ey_b`。
4. 发送速度：

```text
vx = clamp(k_xy * ex_b, -max_v, max_v)
vy = clamp(k_xy * ey_b, -max_v, max_v)
wz = clamp(k_yaw * yaw_error, -max_w, max_w)
```

5. 若距离 waypoint 小于 `xy_tolerance`，切换到下一个 waypoint。
6. 到最后 dock pose 后，额外执行 yaw 对齐，直到：

```text
position_error < 0.04m
yaw_error < 5deg
stable_steps >= 10
```

### 9.2 推荐参数

```text
max_v: 0.25 m/s
max_w: 0.6 rad/s
k_xy: 1.2
k_yaw: 2.0
waypoint_tolerance: 0.08m
final_xy_tolerance: 0.04m
final_yaw_tolerance: 5deg
replan_if_stuck_steps: 60
max_nav_steps: 根据路径长度 / 速度估算，并加 2x safety
```

### 9.3 卡住检测

每隔固定窗口检查进展：

```text
if distance_to_goal 未减少超过 0.03m，持续 60 step:
  尝试重新规划

if replan 次数 > 2:
  记录 STUCK_DURING_NAVIGATION
  episode 失败
```

如果出现碰撞或物体被推离原位，也应该记录事件，方便后处理筛掉轨迹。

## 10. Skill API 设计

建议新增两个高层 API：

```python
def navigate_to_object(
    object: str,
    *,
    purpose: str,
    arm: str | None = None,
    success: str | None = None,
    distance_range: tuple[float, float] | None = None,
    preferred_distance: float | None = None,
    clearance: float | None = None,
    **params,
) -> SkillStep:
    return _step(
        "navigate_to_object",
        base=True,
        arm=arm,
        success=success,
        object=object,
        purpose=purpose,
        distance_range=distance_range,
        preferred_distance=preferred_distance,
        clearance=clearance,
        **params,
    )


def navigate_to_pose(
    pose: tuple[float, float, float],
    *,
    success: str | None = None,
    **params,
) -> SkillStep:
    return _step(
        "navigate_to_pose",
        base=True,
        success=success,
        pose=pose,
        **params,
    )
```

`validate_skill_plan(...)` 需要把 `"navigate_to_object"`、`"navigate_to_pose"` 加入 `base_skills`。

## 11. task.py 写法建议

以“将厨房苹果放到客厅茶几盘子里”为例：

```python
from robolab.core.task.skills import (
    PnPOffsets,
    navigate_to_object,
    grasp,
    place,
    go_home,
)

PNP_OFFSET_GROUPS = {
    "apple_to_plate": PnPOffsets(
        name="apple_to_plate",
        pre_grasp=(0.0, 0.0, 0.10),
        grasp=(0.0, 0.0, 0.02),
        post_grasp=(0.0, 0.0, 0.12),
        pre_place=(0.0, 0.0, 0.12),
        place=(0.0, 0.0, 0.04),
        post_place=(0.0, 0.0, 0.12),
    ),
}

skill_plan = [
    navigate_to_object(
        "apple",
        purpose="pick",
        arm="left",
        preferred_distance=0.65,
    ),
    grasp(
        object="apple",
        arm="left",
        pnp_offsets=PNP_OFFSET_GROUPS["apple_to_plate"],
        grasp_hint="top",
    ),
    navigate_to_object(
        "plate",
        purpose="place",
        arm="left",
        preferred_distance=0.70,
    ),
    place(
        object="apple",
        target="plate",
        arm="left",
        pnp_offsets=PNP_OFFSET_GROUPS["apple_to_plate"],
        place_hint="inside_or_on",
    ),
    go_home(),
]
```

任务文件只负责声明“做什么”和目标对象名；导航 skill 负责“怎么移动到底盘停靠位姿”。

## 12. Runner 接入方案

当前 `examples/run_abs_ik_pick_place.py` 是最直接的原型接入点：

1. 在 `skills.py` 新增 `navigate_to_object` 和 `navigate_to_pose`。
2. 在 `validate_skill_plan(...)` 中将它们归类为 base skill。
3. 在 runner 的 `_execute_base_skill(...)` 中加入：

```python
if step.name == "navigate_to_object":
    return navigation_runtime.run_to_object(
        env=env,
        schema=schema,
        term_slices=term_slices,
        action=action,
        obs=obs,
        step=step,
        video_ctx=video_ctx,
        headless=headless,
        label=label,
    )
```

4. `navigation_runtime.run_to_object(...)` 内部完成：
   - load/build map。
   - 查询当前 robot pose。
   - 查询 target pose/bbox。
   - 生成 dock candidates。
   - A* 规划路径。
   - 执行 waypoint follower。
   - 保存 navigation trace。

长期看，建议新建 `examples/run_mobile_manipulation_skill_plan.py`，避免把移动导航逻辑继续塞进 `run_abs_ik_pick_place.py`，但第一版可以在该 runner 中先打通。

## 13. 自动化数据采集流程

完整采集脚本建议分两类：正式采集时直接运行 task；地图脚本只作为阶段性验收或 debug 工具。

### 13.1 地图单元验收，可选

```bash
python scripts/build_navigation_maps.py \
  --scene assets/lyt_scenes/my_house.usda \
  --resolution 0.05 \
  --height-cutoff 1.5 \
  --robot lift2
```

输出：

```text
assets/navigation_maps/
  my_house_<hash>.npz
  my_house_<hash>.json
  my_house_<hash>_debug.png
```

这一步用于肉眼检查 USD 初始地图是否合理。正式执行 `navigate_to_object` 时，不应该依赖这份初始地图作为唯一事实来源，而应在 skill 内根据当前仿真环境重新生成 runtime map。

### 13.2 批量执行任务

```bash
python examples/run_mobile_manipulation_skill_plan.py \
  --task-file robolab/lyt_tasks/test_tasks/apple_to_plate_lift2.py \
  --num_envs 8 \
  --num-runs 100 \
  --headless \
  --video-mode none
```

如果仍沿用现有 runner，则可以先扩展：

```bash
python examples/run_abs_ik_pick_place.py \
  --task-file robolab/lyt_tasks/test_tasks/apple_to_plate_lift2.py \
  --num_envs 8 \
  --headless \
  --video-mode none
```

### 13.3 数据落盘

现有 RoboLab 记录格式已经包括：

- `run_i.hdf5`
- `demo_j`
- actions
- observations/proprio
- subtask 状态
- metrics 和 episode results

建议新增每个 demo 的导航记录：

```text
navigation/
  step_index
  skill_index
  target_name
  purpose
  selected_dock_pose_xyyaw
  candidate_count
  rejected_candidate_count
  path_xy
  path_length
  final_position_error
  final_yaw_error
  replan_count
  status
  failure_reason
```

第一版可以写成旁路 JSON：

```text
output/run_mobile_manipulation/<timestamp>/<task>/
  navigation_trace_run0_env0.json
  navigation_trace_run0_env1.json
```

稳定后再并入 HDF5。

## 14. 质量控制与失败分类

自动采集不是只要跑通就行，必须能筛数据。建议每个 episode 输出结构化状态：

```text
SUCCESS
NO_NAV_MAP
NO_VALID_DOCK_POSE
NO_PATH_TO_DOCK
STUCK_DURING_NAVIGATION
NAVIGATION_COLLISION
TARGET_MOVED_DURING_NAVIGATION
ARM_IK_UNREACHABLE_AFTER_DOCK
GRASP_FAILED
PLACE_FAILED
TIMEOUT
```

导航成功条件：

- 到达 dock pose。
- final xy error 小于阈值。
- final yaw error 小于阈值。
- 导航过程中没有明显碰撞。
- 目标物体在导航结束时仍在预期位置附近。

操控成功条件继续使用当前 task termination/subtask，例如 `object_groups_in_containers` 或 `pick_and_place`。

## 15. 可视化与调试

建议每张地图生成 debug PNG：

- 黑色：原始障碍。
- 灰色：膨胀障碍。
- 白色：可通行区域。
- 蓝色：机器人起点。
- 红色：目标物体。
- 绿色：候选停靠点。
- 黄色：最终选择的停靠点。
- 青色：A* 路径。

运行时也建议保存：

```text
nav_debug/
  run0_env0_skill0_map.png
  run0_env0_skill0_candidates.json
  run0_env0_skill0_path.json
```

这样调试失败 episode 时，不需要先打开 Isaac Sim 回放。

## 16. 关键边界情况

### 16.1 目标在桌面上

桌子本身是障碍，目标点可能位于桌面 bbox 内部的 XY 投影上。如果直接检查“目标点可通行”，会误判失败。正确逻辑是：

- 机器人 base 停在桌子外侧可通行区域。
- 目标物体允许位于障碍物上方。
- 停靠点采样围绕目标 XY，但候选 base pose 必须在可通行区域。

### 16.2 目标靠墙或靠角落

采样圆的一大半候选点会落入墙或家具内。需要：

- 采样足够多的角度。
- 允许扩大半径。
- 通过 clearance 和 path length 选择可达候选。

### 16.3 pick 后导航到 place

机器人拿着苹果移动时 footprint 仍主要由底盘决定，但手臂和物体可能伸出。第一版建议：

- pick 后先执行 `post_grasp` 和 `go_home(arm=...)` 或保持一个安全携带姿态。
- 导航期间固定手臂为携带姿态。
- 地图膨胀增加额外 safety margin，例如 `+0.05m`。

### 16.4 多环境并行

`num_envs > 1` 时，地图可以共享，但目标位置、机器人位置、dock pose、path 都是 per-env 的。

建议 runtime 内部所有接口都支持 batched 输入，但第一版可以逐 env 循环规划：

```python
for env_id in range(env.num_envs):
    plan_one_env(env_id)
```

执行时仍可以 batch 控制；如果各 env 路径长度不同，则对已完成 env 的 base command 置零。

### 16.5 地图与实际碰撞不一致

USD bbox 和 PhysX collision 可能不完全一致。建议保守处理：

- 地图用 bbox 或 collision mesh 的较大外包络。
- 膨胀半径稍大。
- 到达停靠点后如果 arm skill 失败，记录 `ARM_IK_UNREACHABLE_AFTER_DOCK`，并把该目标/停靠点加入黑名单统计。

## 17. 阶段性验收路线

按照你的验收方式，后续实现不要一次性把导航 skill 全部做完，而是拆成 4 个肉眼可检查的里程碑。每个阶段都应该能独立运行脚本、导出图片/JSON，并让你先判断“这个中间结果是否合理”。

当前第一阶段已经落地的入口：

```bash
python scripts/build_navigation_maps.py \
  --scene assets/lyt_scenes/goat_1.usda \
  --resolution 0.05 \
  --height-cutoff 1.5 \
  --robot-footprint-radius 0.38 \
  --safety-margin 0.10 \
  --output-dir output/navigation_debug/maps

python scripts/inspect_navigation_map.py \
  --map output/navigation_debug/maps/<map_file>.npz \
  --point 0 0 origin
```

注意：生产环境建议在 Isaac/Omniverse Python 中运行，此时会使用 `pxr` 精确解析 USD 和 payload。普通 Python 环境如果没有 `pxr`，脚本会对 ASCII `.usda` 使用有限 fallback，只能解析文件内联的 Mesh extent，不能完整 compose 外部 payload。

### 阶段 1：USD 生成可通行地图

目标：只做地图，不做停靠点、不做路径、不接 skill。

计划新增能力：

- 从指定 scene USD 读取房屋和家具资产。
- 按规则把 1.5m 以下有体积的资产投影到 XY 平面。
- 根据 Lift2 footprint 和 safety margin 做 obstacle inflation。
- 保存 `.npz` 地图缓存、`.json` 元数据和 `.png` 可视化。
- 可视化图中区分：
  - 原始障碍。
  - 膨胀后障碍。
  - 可通行区域。
  - 地图原点、分辨率和边界。

建议脚本：

```bash
python scripts/build_navigation_maps.py \
  --scene assets/lyt_scenes/goat_1.usda \
  --resolution 0.05 \
  --height-cutoff 1.5 \
  --robot-footprint-radius 0.38 \
  --safety-margin 0.10 \
  --output-dir output/navigation_debug/maps
```

验收产物：

```text
output/navigation_debug/maps/
  goat_1_<hash>.npz
  goat_1_<hash>.json
  goat_1_<hash>_map.png
  goat_1_<hash>_objects.json
```

你需要检查：

1. 墙、桌子、柜子、茶几、厨房岛台等是否确实变成障碍。
2. 房间内部、门口、走廊是否保留出可通行区域。
3. 膨胀后的障碍是否过厚，是否把本来能通过的门全部堵住。
4. 苹果、盘子、杯子等小型任务物体是否保留在 `_objects.json` 中，并在地图上自然投影到所在桌面/台面附近。
5. 坐标范围是否和 USD 场景一致，没有整体平移或旋转错误。

通过标准：

- 至少一个真实房屋场景中，主要房间之间存在连通的可通行区域。
- 障碍物没有明显漏掉大型家具，也没有把整张地图膨胀成不可通行。
- debug PNG 能直接解释地图问题，不需要打开 Isaac Sim 才能判断。

### 阶段 2：根据网格和目标物体计算停靠点

目标：只验证 dock pose 是否合理，暂时不规划路径、不移动机器人。

当前已落地能力：

- 输入已有地图、目标物体名称和目标物体位姿。
- 围绕目标物体或目标 bbox 做确定性采样，生成候选 `(x, y, yaw)`。
- 根据 inflated occupancy grid 过滤碰撞候选。
- 根据目标表面到 base 的距离、障碍物 clearance、当前机器人位置进行打分。
- 导出候选点可视化和排序结果。

入口脚本：

```bash
python scripts/compute_navigation_dock.py \
  --map output/navigation_debug/maps/goat_1_<hash>.npz \
  --target-x 1.25 \
  --target-y 2.10 \
  --target-z 0.82 \
  --target-label apple \
  --image output/navigation_debug/docking/apple_dock.png \
  --output output/navigation_debug/docking/apple_dock.json
```

为了避免这一阶段必须启动完整仿真，脚本建议支持两种目标输入：

```bash
# 方式 A：从仿真或 task.py 中已知目标位置时，直接传 scene-local 坐标。
python scripts/compute_navigation_dock.py \
  --map output/navigation_debug/maps/goat_1_<hash>.npz \
  --target-x 1.25 \
  --target-y 2.10 \
  --target-z 0.82 \
  --target-label apple

# 方式 B：从阶段 1 的 _objects.json 里按名字或路径关键词匹配目标资产。
python scripts/compute_navigation_dock.py \
  --map output/navigation_debug/maps/goat_1_<hash>.npz \
  --objects output/navigation_debug/maps/goat_1_<hash>_objects.json \
  --target-query model_closestool_1

# 方式 C：如果知道目标 bbox，可以直接传 bbox。脚本会绕 bbox 外侧采样。
python scripts/compute_navigation_dock.py \
  --map output/navigation_debug/maps/goat_1_<hash>.npz \
  --target-lower 2.35 -2.35 0.08 \
  --target-upper 2.73 -1.69 0.73 \
  --target-label toilet
```

验收产物：

```text
<map_stem>_dock.png
<map_stem>_dock.json
```

如果没有显式指定 `--image` 和 `--output`，产物会默认写在地图文件旁边。

主要参数含义：

- `--stand-off-min` / `--stand-off-max`
  - base 到目标表面允许的最近/最远距离，单位米。
  - 默认 `0.45m ~ 0.95m`，表示机械臂大致能操作且底盘不会贴到目标。

- `--preferred-stand-off`
  - 最偏好的目标表面距离，默认 `0.70m`。
  - 评分会优先选择接近该距离的候选点。

- `--angular-samples`
  - 围绕目标采样多少个方向，默认 `72`，约每 5 度一个方向。

- `--radial-samples`
  - 每个方向在 `stand-off-min/max` 之间采样多少个距离，默认 `6`。

- `--min-clearance`
  - 候选点在 inflated map 上额外要求的最小 clearance，默认 `0.0`。
  - 因为阶段 1 已经按机器人半径和安全边距膨胀障碍，所以这里默认不再强行加额外距离。

- `--start-x` / `--start-y`
  - 当前机器人 scene-local 位置。提供后，评分会在合理候选中稍微偏向离机器人更近的点。

- `--target-radius`
  - 目标没有 bbox 时可指定一个圆形半径，脚本会把停靠距离理解为“离目标圆表面”的距离。

可视化图中标注：

- 红点：目标物体。
- 灰/黑：障碍和膨胀障碍。
- 绿色：有效候选停靠点。
- 橙色框：目标 bbox，如果提供了 bbox 或从 `_objects.json` 匹配到了 bbox。
- 蓝色箭头：最终选择的停靠位姿与朝向。

你需要检查：

1. 停靠点是否在桌子/茶几外侧，而不是跑到桌子内部。
2. 停靠点是否离目标太远或太近。
3. yaw 是否基本朝向目标。
4. 左臂/右臂选择是否让目标落在对应手臂更容易够到的一侧。
5. 靠墙或靠角落目标是否仍能找到合理停靠点。

通过标准：

- 对 pick 目标和 place 目标分别抽查，最终 dock pose 看起来可操作。
- `_dock.json` 中能看到 `best.xy`、`best.yaw`、`best.stand_off`、`best.clearance` 和候选点排序。
- 没有有效 dock pose 时能输出清楚的失败原因，而不是静默失败。

### 阶段 3：根据地图、起点和停靠点规划路径

目标：只验证全局路径是否合理，暂时不执行底盘控制、不接 skill。

当前已新增能力：

- 输入地图、机器人起点和阶段 2 选出的 dock pose。
- 如果不显式输入机器人起点，默认从 scene USD 中的透明 `lift2_mount_bbox` / `lift2_mount` 等 mount 标记读取起点。
- 使用 A* 在 inflated grid 上规划最短路径。
- 对路径做 shortcut / waypoint 压缩。
- 导出路径可视化和路径 JSON。
- 如果起点或终点落在 inflated obstacle 上，默认会在指定距离内吸附到最近可通行格；如果关闭吸附，则直接失败。
- 无法连通时明确报 `NO_PATH_TO_DOCK` 或 `NO_PATH_TO_GOAL`。

当前脚本：

```bash
python -B scripts/compute_navigation_path.py \
  --map output/navigation_debug/maps/goat_1_5f8ea2462e.npz \
  --dock output/navigation_debug/maps/goat_1_5f8ea2462e_apple_dock.json \
  --output output/navigation_debug/maps/goat_1_5f8ea2462e_mount_to_apple_path.json \
  --image output/navigation_debug/maps/goat_1_5f8ea2462e_mount_to_apple_path.png
```

也可以不经过 dock JSON，直接指定目标点：

```bash
python -B scripts/compute_navigation_path.py \
  --map output/navigation_debug/maps/goat_1_5f8ea2462e.npz \
  --goal-x 4.6359 \
  --goal-y 3.9079 \
  --goal-yaw -1.4835
```

如果想覆盖默认起点，也可以手动输入当前机器人位姿：

```bash
python -B scripts/compute_navigation_path.py \
  --map output/navigation_debug/maps/goat_1_5f8ea2462e.npz \
  --dock output/navigation_debug/maps/goat_1_5f8ea2462e_apple_dock.json \
  --start-x 0.0 \
  --start-y 0.0 \
  --start-yaw 0.0
```

注意：文件名里的 `5f8ea2462e` 是当前默认建图配置生成的实际 hash；如果你改了建图参数，应该用 `output/navigation_debug/maps/` 下新生成的真实文件名，不要把 `<hash>` 这种占位符原样复制到 bash。

脚本输入：

```text
--map:
  阶段 1 生成的 .npz occupancy grid。

--dock:
  阶段 2 生成的 _dock.json，脚本读取其中 best.xy 作为路径终点，读取 best.yaw 作为最终朝向。

--scene:
  可选。用于读取默认 mount 起点的 scene USD。默认从 .npz 的 metadata.scene 读取，所以通常不用传。

--mount-name:
  可选。指定透明 mount prim 名字。默认按 `lift2_mount`、`lift2_mount_bbox`、`arx_lift2_mount`、`mobile_dual_arm_mount`、`robot_mount` 的优先级查找。

--start-x / --start-y:
  当前机器人底盘在 scene-local 坐标系下的位置。可选；如果不传，默认使用 scene USD 中透明 mount 标记的位置。

--start-yaw:
  可选。手动输入时写入 JSON；默认 mount 起点时，如果不传，则使用 mount 朝向叠加 Lift2 注册里同样的 +90 度 yaw 修正。A* 本身暂时只规划平面位置。

--goal-x / --goal-y / --goal-yaw:
  不使用 --dock 时的直接目标位姿输入。

--no-diagonal:
  使用 4 邻接规划。默认是 8 邻接，更短也更自然。

--allow-corner-cutting:
  允许对角线从两个障碍角之间穿过。默认不允许，这样更保守。

--no-snap:
  起点或终点不在可通行 inflated grid 上时直接失败。默认会尝试吸附到最近可通行格。

--max-snap-distance:
  起点/终点最大吸附距离，默认 1.0 m。

--no-simplify:
  不做 waypoint 压缩，直接输出完整 grid path。
```

验收产物：

```text
output/navigation_debug/maps/goat_1_5f8ea2462e_mount_to_apple_path.png
output/navigation_debug/maps/goat_1_5f8ea2462e_mount_to_apple_path.json
```

可视化图中标注：

- 绿色：起点。
- 红色：目标 dock pose。
- 橙色：原始 A* cell path。
- 蓝色：压缩后的 waypoint path。
- 灰/黑：障碍和膨胀障碍。

path JSON 中关键字段：

```text
path.start_xy:
  原始输入起点。

path.goal_xy:
  dock best.xy 或直接输入的 goal。

path.start_cell / path.goal_cell:
  A* 实际使用的 grid cell。如果发生 snap，这两个 cell 可能对应吸附后的可通行格。

path.snapped_start / path.snapped_goal:
  起点或终点是否发生过吸附。

path.cells:
  原始 A* grid cell path。

path.path_xy:
  原始 A* path 对应的世界坐标点。

path.waypoints_xy:
  line-of-sight 压缩后的 waypoint，后续阶段 4 的 waypoint follower 会优先使用它。

path.length / path.cost:
  路径长度和 A* 代价，目前二者都以米为单位。

path.planning_time_s:
  本次路径规划耗时。
```

实测示例：

```text
目标：/root/kitchen/apple_01/mesh
dock：best_xy=(4.636, 3.908), yaw=-85.0 deg
默认起点：从 /root/lift2_mount_bbox 读取，start=(-0.236, 0.435), yaw=90.0 deg
路径：cells=131, waypoints=5, length=7.266 m
```

与上下阶段的衔接：

1. 阶段 1 输出 `goat_1_5f8ea2462e.npz` 和 `goat_1_5f8ea2462e_objects.json`。
2. 阶段 2 读取同一个 `.npz` 和 `_objects.json`，按 `--target-query apple` 生成 `goat_1_5f8ea2462e_apple_dock.json`。
3. 阶段 3 读取同一个 `.npz` 和 `_apple_dock.json`，默认从 scene mount 读取起点，生成 `_mount_to_apple_path.json` 和 `_mount_to_apple_path.png`。
4. 阶段 4 会读取 `_mount_to_apple_path.json` 中的 `waypoints_xy`，用底盘控制器逐点跟踪，最后用 dock 的 `goal_yaw` 对齐目标。

你需要检查：

1. 路径是否穿过障碍物。
2. 路径是否绕行合理，没有因为地图膨胀导致夸张绕远。
3. 终点是否确实落在阶段 2 的 dock pose 附近。
4. 无路场景是否能明确报 `NO_PATH_TO_DOCK`。
5. 压缩后的 waypoint 是否太稀疏，是否可能切过障碍角。

通过标准：

- 至少在一个跨房间任务中，路径从起点连到 dock pose 且不穿障碍。
- path JSON 中包含原始 cell path、压缩 waypoint、长度和规划耗时。
- 失败时 CLI 能在终端输出 `NO_PATH_TO_DOCK` / `NO_PATH_TO_GOAL` 和具体原因。
- debug PNG 可以直接看出路径好坏。

### 阶段 4：添加导航 skill

目标：前三阶段都验收通过后，才把能力接入 `task.py` 的 `skill_plan`。

当前已新增能力：

- 在 `robolab/core/task/skills.py` 中新增 `navigate_to_object(...)` / `navigate_to_pose(...)`。
- 在 skill plan validator 中允许这些 base skill。
- 在 `examples/run_abs_ik_pick_place.py` runner 中识别导航 skill。
- 运行时读取目标位置，复用阶段 1-3 已验收过的地图构建、停靠点和路径规划能力。
- 用 waypoint follower 把 path 转成 Lift2 `base_xyyaw` 命令。
- 导航结束后继续执行已有 `grasp(...)` / `place(...)`。
- 每个导航 skill 会保存 dock、path、trace 三类 debug 文件。

最终 nav skill 应该包含的完整流程：

1. 基于当前仿真环境构建 runtime occupancy grid，而不是只读取最原始 USD 转出来的静态地图。
2. 根据 nav skill 中给出的目标资产名，从当前仿真环境读取目标物体的实时位置/AABB。
3. 用 runtime map 和目标位置计算停靠位姿。
4. 用 runtime map、当前机器人 pose 和停靠位姿计算移动轨迹。
5. 用 waypoint follower 在仿真里发送 `base_xyyaw`，让机器人真实移动到停靠位姿。
6. 保存本次 skill 的 map、dock、path、trace，方便失败后检查。

当前原型限制：

- 当前先接入 scripted `examples/run_abs_ik_pick_place.py` runner；如果后面新增专门的数据采集 runner，可以复用同一套 helper。
- `navigate_to_object` 默认使用 runtime map builder：每次执行 skill 时从当前 live USD stage 和 `WorldState` scene entities 构建 occupancy grid，并保存本次 map snapshot。
- `navigate_to_object` 优先从 `env.scene[name]` / `WorldState` 读取目标实时 bbox；如果目标只是 USD 内部 prim 而不是 scene entity，则从本次 runtime records 中按同一个资产名解析，不要求 task.py 额外传 `query`。
- 阶段 1 的 USD 离线地图仍保留为单元验收和 debug fallback；显式传 `map_source="offline"` 或 `map_path=...` 时才使用。
- 当前是一次性全局规划和 waypoint 跟踪，暂时没有动态重规划和局部避障。

task 写法：

```python
from robolab.core.task.skills import grasp, go_home, navigate_to_object, place

skill_plan = [
    navigate_to_object(
        "apple",
        purpose="pick",
        arm="left",
    ),
    grasp(object="apple", arm="left", pnp_offsets=PNP_OFFSET_GROUPS["apple_to_plate"]),
    navigate_to_object("plate_large", purpose="place", arm="left"),
    place(object="apple", target="plate_large", arm="left", pnp_offsets=PNP_OFFSET_GROUPS["apple_to_plate"]),
    go_home(),
]
```

如果你已经直接知道一个 dock pose，也可以绕过停靠点采样，只做路径规划和跟踪：

```python
skill_plan = [
    navigate_to_pose((4.636, 3.908, -1.484)),
]
```

导航 skill 常用参数：

```text
object:
  `navigate_to_object("apple", ...)` 的第一个参数就是目标资产名，语义应和 `grasp(object="apple")` / `place(target="plate")` 保持一致。

map_source:
  默认是 "runtime"，即每次执行 nav skill 时从当前仿真环境构建地图。离线 .npz 只作为 debug fallback 或阶段性验收输入。

stand_off_min / stand_off_max / preferred_stand_off:
  阶段 2 停靠点采样距离。

linear_speed / angular_speed:
  waypoint follower 的底盘速度上限。默认沿用 runner 的 --base-linear-speed 和 --base-angular-speed。

waypoint_tolerance:
  中间 waypoint 到达半径，默认 0.12 m。

final_xy_tolerance / final_yaw_tolerance_deg:
  终点位置和朝向容差，默认 0.08 m / 8 deg。

max_steps:
  可选。覆盖根据路径长度自动估算的导航步数上限。
```

验收产物：

```text
output/<当前 runner 输出目录>/
  *_robot_states.csv
  navigation_debug/
    0_navigate_to_object_apple_map.npz
    0_navigate_to_object_apple_map.json
    0_navigate_to_object_apple_map.png
    0_navigate_to_object_apple_objects.json
    0_navigate_to_object_apple_dock.json
    0_navigate_to_object_apple_dock.png
    0_navigate_to_object_apple_path.json
    0_navigate_to_object_apple_path.png
    0_navigate_to_object_apple_trace.json
```

如果 `num_envs > 1`，文件名会在目标名前加 env 前缀，例如 `0_navigate_to_object_env0_apple_map.png`、`0_navigate_to_object_env1_apple_path.json`。

通过标准：

- `navigate_to_object` 能把机器人移动到阶段 2 选出的 dock pose 附近。
- 导航 trace 中记录目标、dock pose/path 文件、执行步数、最终位置误差和朝向误差。
- pick/place 仍走现有 skill，不在导航阶段改动 manipulator skill 逻辑。
- 如果导航失败，episode 能以结构化原因结束，不污染成功轨迹数据。

## 18. 建议的第一版最小实现范围

为了最快打通，不建议第一版就做完所有精细能力。最小可用版本建议只包含：

1. 以 bbox 投影生成 2D occupancy grid。
2. 使用固定机器人圆形 footprint 膨胀障碍。
3. 基于目标点圆环采样 dock pose。
4. 用距离范围和左右手半空间近似判断可达。
5. A* 规划 grid path。
6. 简单 waypoint follower 执行 `base_xyyaw`。
7. 每个导航 skill 保存 debug PNG 和 JSON。

这一版足够验证“长程移动 + 现有 pick/place skill”是否能形成稳定自动采集闭环。后续再逐步补 IK dry-run、动态重规划、局部避障和更精确的 mesh/collision map。

## 19. 风险与对应策略

| 风险 | 表现 | 策略 |
| --- | --- | --- |
| bbox 地图过保守 | 明明能过的区域被堵死 | 调低膨胀半径，或对桌面/椅腿改用 mesh 投影 |
| bbox 地图过宽松 | 机器人路径碰撞家具 | 增大 safety margin，记录碰撞事件，使用 collision mesh |
| dock pose 可通行但手臂够不到 | nav 成功，grasp/place 失败 | 加入 IK dry-run 或基于历史失败统计调整 reach 参数 |
| 多 env 路径不同步 | 有些 env 先到，有些还在走 | 已到达 env base command 置零，继续等待其他 env |
| 目标物体随机后靠障碍太近 | 无有效停靠点 | 记录失败并跳过，或在 reset randomization 中约束目标生成区域 |
| 导航耗时过长 | episode timeout | 路径长度预估 episode_length，必要时增加 episode_length_s |

## 20. 推荐实现文件清单

第一批代码改动建议：

```text
robolab/core/task/skills.py
  新增 navigate_to_object / navigate_to_pose
  validate_skill_plan 增加新 base skill

robolab/core/navigation/occupancy_grid.py
  Grid 数据结构、坐标转换、膨胀、连通性

robolab/core/navigation/map_builder.py
  从 USD 生成 occupancy map

robolab/core/navigation/docking.py
  采样和筛选 dock pose

robolab/core/navigation/planner.py
  A* 和路径后处理

robolab/core/navigation/start_pose.py
  从 scene USD 里的透明 Lift2 mount 标记读取默认机器人起点

robolab/core/navigation/controller.py
  waypoint follower，输出 base_xyyaw

robolab/core/navigation/runtime_map.py
  从当前仿真环境构建 runtime occupancy grid，并解析 USD 内部目标资产

robolab/core/navigation/runtime.py
  后续可选：把 runner 内部的 run_to_object / run_to_pose helper 抽成独立 runtime API

scripts/build_navigation_maps.py
  离线建图 CLI

scripts/inspect_navigation_map.py
  地图检查 CLI，读取 npz/json 并重新导出带图例的可视化图

scripts/compute_navigation_dock.py
  停靠点检查 CLI，输入地图和目标物体/目标坐标，输出候选点与最终 dock pose

scripts/compute_navigation_path.py
  路径检查 CLI，输入地图、起点和 dock pose，输出 A* path 与压缩 waypoint

examples/run_mobile_manipulation_skill_plan.py
  长程移动操控采集入口
```

如果想快速原型，也可以先只改：

```text
robolab/core/task/skills.py
examples/run_abs_ik_pick_place.py
robolab/core/navigation/*.py
```

等验证成功后再单独拆新 runner。

## 21. 总结

你的总体思路是对的：对于长程移动操控，任务层不应该手写底盘每一步，而应该只声明“移动到哪个目标附近并做什么”。房屋平面化地图负责全局可通行区域，停靠点生成负责连接导航和机械臂可达性，A* 负责可复现路径，`base_xyyaw` controller 负责把路径稳定执行出来。

最推荐的实现路线是先做一个保守、可调试、可记录失败原因的版本。它不一定一开始就最优，但必须每次失败都能回答三个问题：

1. 地图是不是错了？
2. 停靠点是不是选错了？
3. 路径执行是不是没跟上？

只要这三个问题能从 debug PNG、navigation_trace 和 episode result 里看清楚，后续成功率会很好迭代。
