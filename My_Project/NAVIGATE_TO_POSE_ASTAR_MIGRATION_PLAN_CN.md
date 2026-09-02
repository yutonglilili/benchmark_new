# `navigate_to_pose` A* 导航迁移计划

## 1. 修改目标

当前 `navigate_to_pose` 使用 CuRobo 生成底盘轨迹。本次修改只替换这个 tool 的底盘规划器，不影响其他 tool 的 CuRobo 功能。导航算法参考已有数采导航 skill，但实现代码必须复制到当前 agent tool/runtime 的独立代码区域，不能直接导入或调用数采 skill 模块：

```text
navigate_to_pose(goal_pose)
    -> 读取机器人当前位姿
    -> 获取或复用二维占据栅格地图
    -> 生成 5 个候选目标 waypoint
    -> 按顺序为每个候选 waypoint 使用独立实现的带 clearance 代价 A* 尝试规划
    -> 选择第一个能够精确到达的可执行候选目标
    -> 将栅格路径简化为 waypoints
    -> WaypointFollower 逐步生成 base_xyyaw=(vx, vy, wz)
    -> IsaacSim 中逐步执行底盘速度命令
    -> 执行后严格检查该候选目标位置和朝向
    -> 到达某个候选目标后返回 true，并返回具体 waypoint 编号
    -> 五个候选目标都失败时返回 false
```

对外接口仍然接收目标位姿：

```python
navigate_to_pose([x, y, yaw])
```

其中 `(x, y, yaw)` 必须是与当前机器人 base pose 一致的世界坐标系目标。

本次修改只改变“如何从当前位置移动到目标位姿”，不改变上游如何生成目标位姿。

职责划分保持为：

```text
find_object_base_rotate
    -> 找到目标，并使机器人停在能看到目标的视角

get_object_pose
    -> 获取桌子和物体的点云及位姿信息

get_navigation_pose
    -> 根据桌子和物体的空间关系生成停靠目标 pose

navigate_to_pose
    -> 根据二维地图，从当前 pose 避障移动到输入的目标 pose
```

`navigate_to_pose` 不重新识别物体，也不重新计算 object docking pose。

## 2. 当前实现及需要替换的部分

### 2.1 Capability 层的五候选点逻辑

文件：

```text
robolab/core/capabilities/lift2.py
```

当前逻辑为：

```text
输入目标 pose
    -> 在目标 pose 与机器人当前 pose 之间生成 5 个候选 waypoint
    -> 按顺序将 candidate 交给当前 CuRobo BASE planner
    -> CuRobo 规划并执行轨迹
    -> 底层返回成功后，上层返回具体 waypoint 编号
```

该逻辑的问题是：

1. 候选点执行依赖 CuRobo。
2. 候选点没有使用新的 clearance-aware A*。
3. 返回结果没有统一说明实际到达的是哪个候选 waypoint。
4. capability 层和 CuRobo planner 的职责边界不清晰。

新逻辑将改为：

```text
输入目标 pose
    -> 检查输入有限且格式正确
    -> 生成 5 个候选 waypoint
    -> 按顺序调用当前 tool 独立实现的 A* 规划和执行入口
    -> 规划成功且执行后确认到达 candidate 时停止尝试
    -> 将成功/失败及具体 waypoint 结果返回给 Agent
```

将移除或绕过：

- 对候选点调用 CuRobo 的逻辑；
- “仅由底层规划器返回 true 就认为到达”的不完整判定。

### 2.2 Runtime facade 对 CuRobo planner 的依赖

文件：

```text
robolab/core/runtime/lift2.py
```

当前 facade 的 `navigate_to_pose` 会调用：

```python
self.__navigation_planner.plan_and_execute(pose_xyyaw_world)
```

其中 `self.__navigation_planner` 是 `Lift2BaseMotionPlanner`，即当前 CuRobo BASE planner。

新实现中，facade 应将请求转发给 Isaac Lift2 backend 中的 A* 导航入口，例如：

```python
return self.__backend.navigate_to_pose(pose_xyyaw_world, ...)
```

或者使用语义更明确的内部方法：

```python
return self.__backend.navigate_to_pose_astar(pose_xyyaw_world, ...)
```

Agent tool 和 capability 不应直接访问 `env.step()`、action tensor 或 simulator 内部状态。这些操作继续封装在 runtime/backend 中。

### 2.3 Isaac backend 当前只执行单个 waypoint

文件：

```text
robolab/core/runtime/isaac_lift2.py
```

当前 backend 的 `navigate_to_pose` 本质上是一个局部 waypoint P 控制器：

```text
输入单个 waypoint
    -> 计算当前位置到 waypoint 的 XY 和 yaw 误差
    -> 生成 vx、vy、wz
    -> 最多执行固定数量的 simulation steps
    -> 返回该 waypoint 是否到达
```

它本身不负责全局避障。全局轨迹当前由 CuRobo 生成。

新实现将在 backend 内形成完整导航闭环：

```text
目标 pose
    -> 当前机器人 pose
    -> occupancy grid
    -> 生成 5 个 candidate waypoint
    -> 为每个 candidate 独立执行 tool 专用 clearance-aware A*
    -> 当前 candidate 的 simplified path waypoints
    -> tool 专用 WaypointFollower
    -> base_xyyaw action
    -> candidate pose validation
```

## 3. 二维占据地图

数采 skill 中已有对应逻辑可作为算法参考，但本次不直接复用其模块。当前 agent tool/runtime 需要维护独立实现，例如：

```text
robolab/core/navigation/agent_tool/__init__.py
robolab/core/navigation/agent_tool/occupancy_grid.py
robolab/core/navigation/agent_tool/map_builder.py
robolab/core/navigation/agent_tool/runtime_map.py
```

### 3.1 首版地图策略

首版使用“每个 episode 首次构建，后续缓存复用”的策略：

```text
第一次调用 navigate_to_pose：
    -> 从当前 Isaac stage 和 scene entities 构建 occupancy grid
    -> 栅格化障碍物 footprint
    -> 按机器人 footprint 和 safety margin 膨胀障碍物
    -> 将地图缓存在 runtime 实例中

后续调用 navigate_to_pose：
    -> 直接复用缓存地图
```

禁止以下行为：

- 每个 waypoint 重新遍历 USD stage；
- 每个仿真 step 重建地图；
- 每次导航都无条件重新解析场景高精度 mesh；
- 将地图构建放到 A* 邻居扩展循环中。

这样可以避免重现此前 CuRobo collision world 构建造成的长时间阻塞。

### 3.2 初始参数

建议首版使用：

```python
RuntimeNavigationMapConfig(
    resolution=0.05,
    height_cutoff=1.5,
    z_min=0.02,
    robot_footprint_radius=0.20,
    safety_margin=0.10,
    map_padding=0.50,
)
```

最终参数需要结合 Lift2 实际底盘外形和仿真测试调整。尤其需要确认 `robot_footprint_radius=0.20` 是否覆盖机器人完整底盘，而不是仅覆盖中心轮组。

### 3.3 坐标系要求

A* 地图、机器人当前 pose 和输入目标 pose 必须使用同一坐标系。

需要核对并保证：

- `get_base_pose_world()` 返回的 XY；
- runtime map 中 obstacle footprint 的 XY；
- `get_navigation_pose` 返回的目标 XY；
- debug 图中 start、goal、path 和 execution trace；

全部位于一致的 world/env-local 坐标系。

如果 runtime map 在构建时减去了 env origin，则当前机器人 pose 和目标 pose 在进入 A* 之前也必须应用同样的转换；A* 结果进入底盘控制器前再转换回执行所需的坐标系。

### 3.4 地图缓存失效

runtime 中增加明确的缓存生命周期：

- 新 episode 或 environment reset 后清空缓存；
- scene path、env id 或地图配置变化时重建；
- 提供显式的 map invalidation 接口；
- 首版不因每个小物体位姿变化自动重建整张地图。

动态障碍物更新不纳入首版主要逻辑。后续可以增加低频刷新或局部重规划，但不能让动态更新重新变成每帧高开销场景扫描。

## 4. 带 clearance 代价的 A*

算法参考文件（只读参考，不允许直接 import）：

```text
robolab/core/navigation/planner.py
```

数采 skill 中的 `plan_grid_path()` 逻辑可作为行为参考，但不能从当前 tool 直接 import。需要将所需逻辑独立复制到 tool 专用 planner 文件：

```text
robolab/core/navigation/agent_tool/planner.py
```

该副本拥有自己的配置、数据结构、状态和诊断接口，后续修改不会改变数采 skill。

### 4.1 规划过程

完整规划逻辑为：

1. 将起点和终点世界 XY 转换为 grid cell。
2. 检查起点和终点是否位于 inflated free space。
3. 如果起点或终点不可通行，在限定距离内 snap 到最近 free cell。
4. 使用 `distance_transform_edt` 计算每个 free cell 到障碍物的 clearance。
5. 使用 8 邻域 A* 搜索路径。
6. 禁止对角线穿越两个相邻障碍物形成的角点。
7. 使用 clearance penalty 降低贴近障碍物路线的优先级。
8. 将连续同方向的 grid cells 简化为较少的 waypoints。
9. 在未发生 snap 时保留原始输入 start/goal XY。

对于本 tool 的候选目标，“能够精确到达”意味着 candidate goal 不能被 snap 到其他位置。`snapped_goal=true` 只能作为该 candidate 不可精确到达的诊断，不能执行 snapped goal，也不能将其视为候选成功。起点在机器人 footprint 或地图离散误差影响下可以按明确规则 snap，但必须保留原始真实 start pose，并在诊断中记录。

### 4.2 带奖励/惩罚的路径代价

当前每条 A* 边的代价包含几何距离和 clearance penalty：

```python
mean_clearance = 0.5 * (
    clearance[current] + clearance[neighbor]
)

clearance_penalty = 1.0 + clearance_weight * exp(
    -mean_clearance / clearance_decay
)

edge_cost = step_cost * clearance_penalty
```

效果是：

- 远离障碍物时 penalty 接近 1；
- 越靠近障碍物，路径代价越高；
- 当两条路线长度相近时，更倾向选择宽通道；
- 它不是单纯最短路，也不是运行时随机奖励。

### 4.3 初始规划参数

建议首版保持已有默认值：

```python
PathPlanningConfig(
    allow_diagonal=True,
    prevent_corner_cutting=True,
    snap_start_goal=True,
    max_snap_distance=1.0,
    simplify=True,
    clearance_weight=2.0,
    clearance_decay=0.20,
)
```

### 4.4 规划失败处理

以下情况必须返回明确失败，不能静默退化为直线运动：

- 地图构建失败；
- 地图没有有效障碍物或边界；
- start/goal 位于地图范围外；
- start 无法在限定距离内 snap 到 free cell；
- goal 无法在限定距离内 snap 到 free cell；
- start 和 goal 所在通行区域不连通；
- A* 没有找到路径。

失败结果需要包含具体 `failure_reason`，并在 debug 模式下保存失败地图。

## 5. WaypointFollower 路径执行

算法参考文件（实现必须独立复制到 tool 专用代码）：

```text
robolab/core/navigation/controller.py
```

当前 Lift2 的 `base_xyyaw` action 已确认是底盘速度命令：

```text
base_xyyaw = (vx, vy, wz)
```

其中 `vx`、`vy` 是机器人本体坐标系下的平移速度，`wz` 是 yaw 角速度。机器人 action term 会按照 environment step time 对速度进行积分。

因此 A* 输出的世界坐标 waypoints 可以采用同样的控制思想，但不能直接调用数采 skill 的 `WaypointFollower`。需要将控制器独立复制为：

```text
robolab/core/navigation/agent_tool/controller.py
```

该独立 controller 只服务 agent tool 的 `navigate_to_pose`，不共享数采 skill 的 follower state、配置或运行时状态。

### 5.1 初始控制参数

建议首版使用：

```python
WaypointFollowerConfig(
    linear_speed=0.25,
    angular_speed=0.5,
    max_linear_acceleration=2.0,
    max_angular_acceleration=3.0,
    step_dt=runtime.get_sim_step_dt(),
    waypoint_tolerance=0.12,
    final_xy_tolerance=0.08,
    final_yaw_tolerance=math.radians(8.0),
    linear_gain=1.5,
    angular_gain=2.0,
    orient_to_path=True,
)
```

`step_dt` 必须读取真实 environment action-step duration，不能固定假设为 `1/15`，除非运行环境的 `step_dt` 确实为该值。

### 5.2 单个候选 waypoint 的执行循环

backend 内部执行逻辑：

```python
state = ToolWaypointFollowerState()

for step_index in range(max_steps):
    current_position, _, current_yaw = get_base_pose_world()

    command = compute_waypoint_command(
        current_xy=(current_position[0], current_position[1]),
        current_yaw=current_yaw,
        waypoints_xy=planned.waypoints_xy,
        goal_yaw=candidate_yaw,
        state=state,
        config=follower_config,
        arrive_hold_steps=5,
    )

    action[base_slice] = command.xyyaw
    step_environment_once()

    if command.done:
        break

action[base_slice] = (0.0, 0.0, 0.0)
step_environment_once()
```

### 5.3 必须保证的停止行为

所有退出路径都必须停止底盘：

- 成功到达；
- A* 规划失败；
- 执行超过 `max_steps`；
- environment terminated；
- environment truncated；
- 执行过程中发生异常。

应使用 `try/finally` 或等价结构，确保 base action 被清零。必要时额外执行一次 simulation step，使零速度命令真正生效。

### 5.4 `max_steps` 计算

不能继续使用当前单 waypoint 控制中的固定小步数。

参考数采 skill 的估计公式，在 tool 专用 controller 中独立实现：

```python
estimated_steps = ceil(
    path_length / (linear_speed * step_dt) * safety_factor
)

max_steps = max(min_steps, estimated_steps)
```

首版建议：

```text
safety_factor = 2.5
min_steps = 60
```

还需要把最终原地调整 yaw 的耗时纳入安全余量。运行时结果必须记录实际执行步数和 max steps。

## 6. 五候选 waypoint 尝试顺序

五候选逻辑必须保留，且每个候选目标都独立尝试 A*：

候选目标的生成公式和顺序保持当前实现不变：

```python
candidate_waypoints = np.linspace(requested_goal, robot_start_pose, 5)
```

即：

- `candidate_index=0` 是原始请求目标；
- `candidate_index=1..3` 是原始目标到起始位姿之间的 fallback；
- `candidate_index=4` 是调用 tool 时的机器人起始位姿；
- 按 `0 -> 4` 顺序尝试，优先精确到达原始请求目标。

本次不改变五候选的生成公式、数量和顺序。如果后续要处理 yaw 在 `-pi/pi` 边界附近的线性插值问题，应另行评估，不能夹带在本次 A* 迁移中。

```text
requested_goal = 输入的目标 pose
candidate_waypoints = 由 requested_goal 和当前 pose 生成的 5 个 pose

for candidate_index, candidate in enumerate(candidate_waypoints):
    1. 使用当前真实机器人 pose 作为 start
    2. 使用 candidate 的 XY 作为 A* goal
    3. 独立调用 agent_tool.planner.plan_grid_path()
    4. 如果无路径、发生不可接受 snap 或不能精确到达 candidate：
           保存该 candidate 的失败诊断
           不执行移动，继续下一个 candidate
    5. 如果规划成功且轨迹可执行：
           执行 agent_tool.controller 的 waypoints
           重新读取真实机器人 pose
           验证 candidate XY 和 yaw
           如果到达：停止尝试并返回该 candidate 的结果
           如果未到达：记录失败，继续下一个 candidate

所有 candidate 都失败 -> success=false
```

重要约束：

- A* 规划成功不等于机器人已经到达；
- candidate 的 XY 必须未发生 goal snap，最终 yaw 由 tool controller 精确跟踪到容差内；
- 只有实际执行后验证 candidate 到达，才返回 `success=true`；
- 如果第一个 candidate 规划成功但执行失败，必须重新从当前真实 pose 为第二个 candidate 规划，不能复用旧路径；
- 每个 candidate 都保存规划结果和失败原因；
- 返回值必须说明尝试过几个 candidate、最终到达哪一个以及其他 candidate 为什么失败。

## 7. 成功与失败语义

新实现保留五个候选 waypoint，但只有实际到达其中一个候选目标才成功。这里的“任意”不是“规划器返回 true 就算成功”，而是“按顺序尝试后，实际到达的那个候选目标”。

### 7.1 成功条件

只有同时满足以下条件才返回 `success=true`：

1. 机器人最终 XY 到当前候选 waypoint XY 的距离不超过 `final_xy_tolerance`；
2. 最终 yaw 误差不超过 `final_yaw_tolerance`；
3. 到达状态连续保持指定的 `arrive_hold_steps`；
4. environment 没有提前 terminated/truncated；
5. 底盘已经减速并停止。

### 7.2 推荐返回结构

为了兼容当前测试脚本，并补充 A* 诊断，建议返回：

```json
{
  "success": true,
  "requested_goal_reached": false,
  "candidate_goal_reached": true,
  "candidate_index": 2,
  "candidate_number": 3,
  "start_pose": [1.72, 4.08, 2.24],
  "requested_goal_pose": [2.31, 3.46, -1.20],
  "candidate_goal_pose": [2.05, 3.62, -1.20],
  "final_pose": [2.27, 3.50, -1.16],
  "distance_to_candidate_goal": 0.056,
  "candidate_yaw_error": 0.040,
  "start_cell": [120, 84],
  "goal_cell": [132, 72],
  "snapped_start": false,
  "snapped_goal": false,
  "path_length": 1.42,
  "path_cost": 2.31,
  "num_path_cells": 31,
  "num_path_waypoints": 6,
  "reached_path_waypoint_index": 5,
  "planning_time_s": 0.018,
  "execution_steps": 127,
  "max_steps": 214,
  "map_cache_hit": true,
  "failure_reason": null,
  "candidate_attempts": [
    {"candidate_index": 0, "planned": false, "executed": false, "failure_reason": "no_path"},
    {"candidate_index": 1, "planned": false, "executed": false, "failure_reason": "goal_inflated_obstacle"},
    {"candidate_index": 2, "planned": true, "executed": true, "reached": true}
  ]
}
```

失败时仍返回同一结构，并设置：

```json
{
  "success": false,
  "requested_goal_reached": false,
  "candidate_goal_reached": false,
  "candidate_index": null,
  "candidate_number": null,
  "candidate_attempts": [
    {"candidate_index": 0, "planned": false, "executed": false, "failure_reason": "no_path"},
    {"candidate_index": 1, "planned": false, "executed": false, "failure_reason": "snapped_goal_not_exact"},
    {"candidate_index": 2, "planned": true, "executed": true, "reached": false, "failure_reason": "execution_timeout"},
    {"candidate_index": 3, "planned": false, "executed": false, "failure_reason": "goal_inflated_obstacle"},
    {"candidate_index": 4, "planned": false, "executed": false, "failure_reason": "no_path"}
  ],
  "failure_reason": "all_candidates_failed"
}
```

### 7.3 candidate 与 path waypoint 字段语义

- `candidate_index`：五个候选目标中实际到达者的从 0 开始下标；
- `candidate_number`：同一候选目标便于人阅读的从 1 开始编号；
- `candidate_goal_pose`：实际到达的候选目标位姿；
- `reached_path_waypoint_index`：A* 轨迹内部最后到达的 path waypoint 下标，只用于执行诊断；
- `num_path_waypoints`：当前 candidate 的 A* 简化轨迹点数量；
- `success`：只由某个 candidate 是否经过执行并被真实 pose 验证到达决定；
- `requested_goal_reached`：单独表示第一个原始目标 pose 是否到达，不能代替 `success`。

如果 A* 为 candidate goal 做了 snap，必须在返回结果中同时说明：

- 原始 requested goal；
- 实际 snapped planning goal；
- 最终机器人 pose；
- 是否真正满足原始 requested goal。

不能执行 snapped candidate goal，也不能因规划器找到了 snapped path 就声称该 candidate 可精确到达。

## 8. CuRobo 调用链处理

需要检查，但默认不修改：

```text
robolab/eval/tool_session.py
```

当前 tool session 会创建：

```python
Lift2BaseMotionPlanner.create(...)
runtime.set_navigation_planner(...)
```

新导航逻辑下，只有 `navigate_to_pose` 的 BASE planning 不应再执行：

- `Lift2BaseMotionPlanner.create()`；
- `collect_live_collision_meshes()`；
- CuRobo world 构建或更新；
- Warp mesh/BVH 构建；
- `plan_and_execute()`；
- CuRobo BASE trajectory tracking。

`tool_session.py` 中可能同时初始化机械臂或其他 tool 所需的 CuRobo。不能因为 BASE navigation 改用 A* 就删除、跳过或延迟整个 session 的 CuRobo 初始化。最小且隔离性最强的方案是保留原有 planner 创建和绑定，让新的 `runtime.navigate_to_pose()` 不再使用该 planner；其他调用者仍可照常使用它。

修改原则：

- 只取消 `navigate_to_pose` 对 BASE CuRobo planner 的调用；planner 的创建和绑定默认保留；
- 保留仍需要 CuRobo 的其他 tool、机械臂、抓取或 IK 功能；
- 如果 planner 对象同时服务其他功能，只增加 BASE navigation 的独立分支，不直接销毁共享对象；
- 不删除 third-party CuRobo 代码；
- 不修改 CuRobo 安装或环境依赖；
- 保留尚被其他功能使用的公共接口。

可能不再被 BASE navigation 调用的代码包括：

```text
robolab/core/motion/lift2_base_curobo.py
runtime.get_navigation_collision_meshes()
runtime.execute_base_pose_trajectory()
```

这些代码不能直接删除。只有确认没有其他 tool 使用后，才可以考虑后续清理；本次计划只要求从 `navigate_to_pose` 正常调用链中断开，不做全局删除。

## 9. 工具描述

需要同步检查：

```text
robolab/agent_tools/tools/navigation.py
```

`navigate_to_pose` 的工具描述需要说明：

- 输入是世界坐标系下的 `[x, y, yaw]`；
- 内部使用二维占据地图；
- 使用带 clearance 代价的 A* 规划避障路径；
- 使用 `base_xyyaw` 速度命令逐 waypoint 执行；
- `success=true` 表示五个候选 waypoint 中有一个已经实际到达；
- 返回具体的 `candidate_index`、`candidate_number` 和 `candidate_goal_pose`；
- `requested_goal_reached` 单独表示原始输入目标 pose 是否也被实际到达；
- 返回实际到达的 candidate、最后到达的 path waypoint、最终 pose、位置误差、yaw 误差和所有候选尝试诊断；
- 无路径、执行超时或环境提前终止时返回 `success=false`；
- 不再使用 CuRobo 进行 BASE trajectory planning。

## 10. Debug 输出

用户已经明确要求保留 `navigate_to_pose` 自己的 debug 图。该 debug 开关与 `get_navigation_pose` 的 debug 独立。

建议输出目录：

```text
navigation_debug/
    navigate_to_pose_call_001_head_camera.mp4
    navigate_to_pose_call_001_overview.png
    navigate_to_pose_call_001_summary.json
    navigate_to_pose_call_001_candidate_01_plan.json
    navigate_to_pose_call_001_move_01_candidate_01_execution_trace.png
    navigate_to_pose_call_001_move_01_candidate_01_execution.json
    ...
```

文件名中的 `call_NNN` 是本次 `navigate_to_pose` tool 调用序号；`move_MM` 是该次调用内实际发生的底盘移动序号；`candidate_CC` 是执行的候选点编号。所有文件都带调用序号，后续调用不会覆盖前一次的输出。候选 5 是保留的零移动起始位姿，如果只选中该候选，不会生成虚假的 execution trace 图片。

### 10.1 `navigate_to_pose_call_NNN_overview.png`

显示：

- 当前调用使用的二维占据地图；
- Agent 传入的原始目标位姿及目标朝向；
- 五个候选位姿及各自编号；
- 已尝试候选的规划路线和状态；
- 最终机器人位姿。

### 10.2 `navigate_to_pose_call_NNN_move_MM_candidate_CC_execution_trace.png`

显示：

- 该次实际底盘移动的规划路线；
- 移动起始位姿、候选目标位姿、最终实际位姿；
- 实际执行的 XY 轨迹、候选编号和移动序号；
- 到达状态、执行步数和失败原因。

### 10.4 JSON 诊断

每个 `navigate_to_pose_call_NNN_candidate_CC_plan.json` 保存：

- 地图配置；
- A* 配置；
- start/goal cell；
- snap 状态；
- raw cell path；
- world path；
- simplified waypoints；
- path length、cost 和 planning time。

每个实际执行过的 `navigate_to_pose_call_NNN_move_MM_candidate_CC_execution.json` 保存：

- follower 配置；
- max steps；
- 实际执行步数；
- 每轮当前 pose；
- 当前 waypoint index；
- 输出的 `(vx, vy, wz)`；
- 最终 pose；
- 最终误差；
- 成功状态或失败原因。

`navigate_to_pose_call_NNN_summary.json` 汇总：

- 原始 requested goal；
- 五个 candidate pose；
- 实际尝试顺序；
- 每个 candidate 是否规划、是否执行、是否到达；
- 每个 candidate 的失败原因；
- 最终选中的 candidate 的 index/number；
- 原始 requested goal 是否也被到达。

`navigate_to_pose_call_NNN_candidate_CC_plan.json` 保存该候选的规划诊断；实际发生移动时，另外保存对应的 `..._execution.json` 逐步 trace。

Debug 关闭时，不保存这些图片和逐步 trace，但导航规划和执行逻辑保持不变。

## 11. 需要修改的文件清单

### 11.1 必须修改

#### `robolab/core/capabilities/lift2.py`

- 保留五候选 waypoint 生成逻辑；
- 将候选点逐个传给 runtime 的独立 A* 尝试接口；
- 只在 runtime 真实确认某个 candidate 到达后返回 success；
- 返回具体 `candidate_index`、`candidate_number` 和 `candidate_goal_pose`；
- 保留 `requested_goal_reached`，区分候选目标到达和原始目标到达。

#### `robolab/core/runtime/lift2.py`

- 取消 `navigate_to_pose` 对 CuRobo BASE planner 的强制依赖；
- 将导航请求转发给 Isaac backend 的 A* 导航实现；
- 暴露导航诊断读取接口；
- 保持 simulator 细节不泄漏到 capability。

#### `robolab/core/runtime/isaac_lift2.py`

- 增加 episode 级 occupancy grid 缓存；
- 接入 tool 专用的 `navigation/agent_tool/planner.py`；
- 接入 tool 专用的 `navigation/agent_tool/controller.py`；
- 使用实际 `step_dt`；
- 逐步写入 `base_xyyaw`；
- 计算合理 `max_steps`；
- 严格判断最终 XY/yaw；
- 确保所有退出路径发送零速度；
- 保存 A* 和 execution debug；
- 返回完整结构化结果。

#### `robolab/eval/tool_session.py`（只检查，默认不修改）

- 保留现有 CuRobo tool 和 planner 初始化、创建及绑定；
- 新 `navigate_to_pose` 在 runtime 内绕过该 planner；
- 确保 `navigate_to_pose` 执行时不创建或更新 BASE CuRobo collision world；
- 不改变 `find_object_base_rotate` 或其他 tool 的 CuRobo/底盘执行路径。

只有在实际实现检查证明 session 中存在“仅因调用 `navigate_to_pose` 才额外创建的专用 CuRobo BASE world”时，才允许对这一个条件分支做最小修改；修改前后必须验证其他 CuRobo tool 的初始化和测试不变。

#### `robolab/agent_tools/tools/navigation.py`

- 更新 `navigate_to_pose` 工具描述；
- 明确输入坐标系；
- 明确 A* 避障、返回合同和 success 语义；
- 不更改其他导航工具逻辑。

### 11.2 算法参考与 tool 独立副本

#### `robolab/core/navigation/planner.py`（仅作参考）

- 只读参考其 clearance-aware A* 行为；
- 不从 agent tool 直接 import；
- 不修改数采 skill 正在使用的实现。

#### `robolab/core/navigation/agent_tool/planner.py`

- 独立复制并实现 A*、clearance penalty、snap、corner-cutting 和路径简化；
- 维护 tool 自己的 config、结果类型和诊断；
- 接受一个 candidate goal，不能在 planner 内偷偷改写为其他目标。

#### `robolab/core/navigation/agent_tool/occupancy_grid.py`

- 独立保存 agent tool 使用的 occupied、inflated、ignored 和坐标转换逻辑；
- 不导入数采 skill 的 `OccupancyGrid` 类型。

#### `robolab/core/navigation/agent_tool/map_builder.py`

- 独立实现场景 obstacle record、footprint rasterization 和 inflation；
- 配置、缓存 key 和 obstacle policy 不与数采 skill 共享可变状态。

#### `robolab/core/navigation/agent_tool/runtime_map.py`

- 独立采集当前 Isaac stage/scene entity 的导航障碍；
- 在 agent tool runtime 生命周期内缓存地图；
- 五个 candidate 共享同一次 tool 调用的地图，不能为每个 candidate 重扫场景。

#### `robolab/core/navigation/controller.py`（仅作参考）

- 只读参考速度控制、加速度限制和到达 hold 行为；
- 不从 agent tool 直接 import。

#### `robolab/core/navigation/agent_tool/controller.py`

- 独立复制 WaypointFollower 所需逻辑；
- 维护 tool 自己的 `ToolWaypointFollowerState` 和配置；
- 不共享数采 skill 的 follower state 或全局缓存。

#### `robolab/core/navigation/runtime_map.py`（仅作参考）

- 只读参考当前 runtime map 的障碍收集方式；
- 不从 agent tool 直接 import；
- 在 `navigation/agent_tool/runtime_map.py` 中独立实现地图构建和 episode 缓存；
- 避免每次导航重复遍历整个 stage；
- 不把动态地图刷新放到每帧执行路径。

### 11.3 测试脚本

#### `tests/scripts/test_navigation_tools_diagnostic.py`

保持当前完整调用顺序：

```text
get_robot_position
    -> find_object_base_rotate("apple")
    -> get_robot_position
    -> get_object_pose("kitchen counter")
    -> get_object_pose("apple")
    -> get_navigation_pose(table_points, object_points)
    -> navigate_to_pose(navigation_pose)
```

只补充 A* 导航结果输出和断言，不改变前几个 tool 的测试逻辑。

测试需要打印：

- 地图是否来自缓存；
- A* 是否成功；
- 是否发生 start/goal snap；
- 路径长度和 cost；
- 原始 path cell 数量；
- simplified waypoint 数量；
- planning time；
- execution steps 和 max steps；
- 最后到达的 waypoint；
- 最终 XY/yaw 误差；
- `success`；
- `requested_goal_reached`；
- `failure_reason`。

## 12. 建议增加或调整的自动化测试

### 12.1 A* 单元测试

覆盖：

- 空闲地图中的基本路径；
- 障碍物绕行；
- 8 邻域规划；
- 禁止 corner cutting；
- clearance penalty 更倾向宽通道；
- 起点 snap；
- 终点 snap；
- snap 超过最大距离时失败；
- start/goal 不连通时失败；
- path simplification 不穿越障碍物。

### 12.2 WaypointFollower 单元测试

覆盖：

- 世界坐标速度到 base 坐标速度转换；
- 线速度和角速度限幅；
- 加速度限制；
- 中间 waypoint 切换；
- 最终 XY 到达后原地调整 yaw；
- yaw 跨 `-pi/pi` 的误差；
- arrive hold steps；
- done 后持续输出零速度。

### 12.3 Runtime mock 测试

不启动 IsaacSim，验证：

- `navigate_to_pose` 调用 A* 而不是 CuRobo；
- A* waypoints 正确传入 follower；
- 每个 step 写入 `base_xyyaw`；
- success、timeout、terminated、truncated 和 exception 都会清零底盘速度；
- 返回结构满足 tool contract；
- 规划失败不会退化为直线控制；
- 地图在同一 episode 内只构建一次。
- agent tool 导航代码没有 import 数采 skill 的 planner、map、controller 或 state。

### 12.4 IsaacSim 集成测试

使用当前 conda 环境运行：

```bash
conda activate lyt_isaac50

python -B tests/scripts/test_navigation_tools_diagnostic.py \
    --yes \
    --headless \
    --debug \
    --renderer realtime
```

重点验证：

1. 其他 tool 所需的 CuRobo 仍正常初始化。
2. `navigate_to_pose` 不再调用 `collect_live_collision_meshes()`。
3. `navigate_to_pose` 不再进入 BASE Warp mesh/BVH 构建卡顿。
4. 首次地图构建完成后，后续 candidate 规划复用 tool 自己的缓存。
5. 每个 candidate 的 A* 路径绕开桌子、柜体、墙和其他 inflated obstacles。
6. 机器人真实运动轨迹与当前 candidate 规划路径基本一致。
7. 最终位置和朝向满足当前 candidate 的容差。
8. debug 图能同时看到五个 candidate 的规划/失败信息、选中 candidate、目标朝向和真实轨迹。
9. 五个 candidate 都不可达时明确返回 `false`，不会无限运行。

## 13. 实施顺序

建议按照以下顺序修改和验证：

### 阶段一：确认并固定接口

1. 确认地图坐标系和 `get_base_pose_world()` 坐标系。
2. 确认 tool session 中 CuRobo BASE planner 和机械臂 CuRobo 的依赖边界。
3. 固定 `navigate_to_pose` 的结构化返回合同。
4. 固定地图、A* 和 follower 的初始配置。

### 阶段二：建立 tool 独立导航实现

1. 将数采 skill 的必要算法复制到 `robolab/core/navigation/agent_tool/` 专用子包，不直接 import skill 模块。
2. 在 runtime 中构建并缓存 tool 自己的 occupancy grid。
3. 生成五个 candidate，并逐个调用 tool planner。
4. 保存每个 candidate 的规划 debug 图和 JSON。
5. 暂不执行机器人，先验证每个 candidate 的路径、障碍膨胀和坐标正确性。

### 阶段三：接入真实执行

1. 将每个 candidate 的 `planned.waypoints_xy` 传入 tool controller。
2. 使用 `base_xyyaw` 逐 simulation step 执行当前 candidate。
3. 增加 max steps、terminated/truncated 检查和 zero-stop。
4. 执行后重新读取真实 pose，验证当前 candidate。
5. 当前 candidate 失败时，从新的真实 pose 为下一个 candidate 重新规划。
6. 记录每个 candidate 的 execution trace。

### 阶段四：替换公开 tool 调用链

1. capability 层保留五候选点循环，但改为调用独立 A* 尝试接口。
2. runtime facade 取消 `navigate_to_pose` 对 CuRobo BASE planner 的依赖。
3. tool session 默认保持不变；由 runtime 的 `navigate_to_pose` 绕过已绑定的 BASE CuRobo planner。
4. 更新 tool 描述和返回合同。
5. 保持 `find_object_base_rotate`、`get_object_pose`、`get_navigation_pose` 和其他 tool 不变。

### 阶段五：完整测试

1. 运行 planner/controller 单元测试。
2. 运行 runtime mock 测试。
3. 使用当前 IsaacSim 场景运行 diagnostic script。
4. 检查 debug 图片和 JSON。
5. 测试不可达目标、地图外目标和执行超时。
6. 确认没有 CuRobo BASE world 构建调用。

## 14. 不修改的范围

本次迁移不修改：

- `find_object_base_rotate`；
- `get_object_pose`；
- SAM3 服务和 mask 逻辑；
- `get_navigation_pose` 的桌面、物体点云和几何算法；
- 机器人初始位置和姿态；
- 场景 USD；
- 机械臂控制；
- 抓取、夹爪和 lift 控制；
- 无关测试脚本；
- CuRobo third-party 源码；
- 与 BASE navigation 无关的 CuRobo 功能。

如果发现现有 `execute_base_pose_trajectory()` 仍被 `find_object_base_rotate` 使用，则必须保留旋转搜索功能，不能因移除 CuRobo BASE planner 而破坏该工具。可以让该接口继续执行短距离/原地旋转的底层速度控制，但不再通过 CuRobo 做全局路径规划。

## 15. 最终完整逻辑

修改完成后，`navigate_to_pose` 的完整工作流应为：

```text
Agent / diagnostic script
    |
    | navigate_to_pose([goal_x, goal_y, goal_yaw])
    v
Lift2 capability
    |
    | 校验输入并保留/生成 5 个候选 waypoint
    v
Lift2 runtime facade
    |
    | 转发给 Isaac backend，不再调用 CuRobo BASE planner
    v
IsaacLift2Runtime
    |
    |-- 读取 current_x, current_y, current_yaw
    |
    |-- 获取 episode 级缓存 occupancy grid
    |      `-- 首次调用时从 scene 构建并 inflation
    |
    |-- for candidate_index in 0..4
    |      |-- 从当前真实 pose 规划 candidate
    |      |      |-- start/goal grid conversion
    |      |      |-- start/goal snap（必要时）
    |      |      |-- clearance map
    |      |      |-- 独立 tool clearance-aware A*
    |      |      `-- waypoint simplification
    |      |
    |      |-- 规划失败 -> 记录原因，尝试下一个 candidate
    |      |
    |      |-- WaypointFollower execution loop
    |      |      |-- 每步读取真实 base pose
    |      |      |-- 计算下一个 (vx, vy, wz)
    |      |      |-- 写入 base_xyyaw
    |      |      |-- env.step()
    |      |      |-- 检查 candidate waypoint / pose
    |      |      `-- timeout / termination 检查
    |      |
    |      `-- 执行后确认 candidate 到达 -> 返回 true 和 candidate 编号
    |
    |-- 写入零速度并停止
    |
    |-- 保存 debug（仅 debug 模式）
    |
    `-- 五个 candidate 都失败 -> 返回 false 和全部尝试诊断
```

最终实现的核心边界是：

```text
get_navigation_pose 决定“去哪里”
navigate_to_pose 决定“如何避障走过去”
```

新的 `navigate_to_pose` 不依赖目标物体名称，不需要重新调用 SAM3，也不依赖 CuRobo collision world。它只依赖当前机器人位姿、输入目标位姿、二维占据地图、tool 自己的 A* planner 和 tool 自己的底盘 waypoint controller。五个候选 waypoint 的生成逻辑仍然保留；A* 只负责逐个验证和执行这些候选目标。

## 16. 本次修订的硬性边界

以下规则优先级高于本文早期章节中可能遗留的旧表述：

1. **保留五候选 waypoint**：不得将 capability 层改成只调用一次目标 pose 的逻辑。
2. **逐候选 A***：每个 candidate 都必须独立进行 A* 规划；规划失败的 candidate 不得执行。
3. **规划成功不等于到达**：执行后必须重新读取机器人真实 pose，确认 candidate XY/yaw 达标。
4. **返回具体 waypoint**：成功结果必须包含 `candidate_index`、`candidate_number` 和 `candidate_goal_pose`；失败结果必须包含全部 candidate 的尝试记录。
5. **完全代码隔离**：不得直接 import 数采 skill 的 planner、map builder、controller、state 或 runtime；需要把借鉴的算法复制到 `robolab/core/navigation/agent_tool/` 独立实现中。
6. **CuRobo 局部替换**：只禁止 `navigate_to_pose` 使用 CuRobo 做 BASE 规划；其他 tool 使用的 CuRobo 初始化、机械臂规划、抓取规划和底盘旋转路径不得被删除或改变。
7. **不改其他 tool**：`find_object_base_rotate`、`get_object_pose`、`get_navigation_pose` 以及无关测试逻辑保持原行为。
