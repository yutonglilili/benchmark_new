# Cap-X `navigate_to_pose` 完整迁移与严格验收计划

## 1. 不可变更的任务约束

所有四个导航 tool 的测试统一且只使用：

- Task：`robolab/tasks/apple_plate.py`
- Scene：`scene_1_task_2.usda`
- `find_object_base_rotate` 的搜索目标：厨房里的苹果
- `get_navigation_pose(P_table, P_object)` 的输入：四把椅子围着的餐厅餐桌点云，以及该餐桌上餐厅盘子的点云
- `navigate_to_pose([x, y, yaw])` 的目标：餐厅盘子的 docking pose

必须明确区分：

- 餐厅餐桌上的餐厅盘子；
- ApplePlate task 注册的厨房 `model_plate`。

禁止：

- 使用任何其他 task 或 scene；
- 使用 `apple_banana_to_plate_scripted.py`；
- 将厨房 `model_plate` 当成餐厅盘子；
- 将 `/root/kitchen/model_board` 当成餐厅餐桌；
- 修改任务定义或换用更简单的场景来获得测试通过。

测试报告必须写明实际加载的 task 和 scene：

```json
{
  "task_file": "robolab/tasks/apple_plate.py",
  "scene_usd": "scene_1_task_2.usda"
}
```

如果实际运行的 task 或 USD 不一致，诊断脚本必须立即失败，不能继续生成貌似有效的结果。

## 2. 在唯一场景中锁定正确对象

修改前先遍历 `scene_1_task_2.usda` 的 live stage，确认并记录：

1. 厨房苹果的唯一 live prim path；
2. 餐厅餐桌的唯一 live prim path；
3. 餐厅四把椅子的四个 live prim path；
4. 餐厅餐桌上盘子的唯一 live prim path；
5. ApplePlate task 注册的厨房盘子的 live prim path。

餐厅区域不能只依赖 prim 名称判断，还必须验证空间结构：

- 存在一张餐桌；
- 餐桌周围存在四把椅子；
- 四把椅子在 XY 平面上形成合理的围绕关系；
- 餐厅盘子位于餐桌 XY 范围内；
- 餐厅盘子 Z 坐标位于桌面上方；
- 餐厅盘子不是厨房 `model_plate`；
- 餐桌不是厨房 `model_board`。

诊断报告必须保存：

```json
{
  "kitchen_apple_prim": "...",
  "dining_table_prim": "...",
  "dining_chair_prims": ["...", "...", "...", "..."],
  "dining_plate_prim": "...",
  "task_kitchen_plate_prim": "...",
  "dining_plate_is_not_task_kitchen_plate": true
}
```

保存以下人工核验图：

- 全屋俯视图；
- 餐厅局部俯视图；
- 餐桌 AABB/OBB；
- 四把椅子的 AABB/OBB；
- 餐厅盘子真实位置；
- 厨房盘子真实位置；
- 机器人初始位置；
- 墙体；
- 门口和可通行空间。

餐厅盘子和厨房盘子必须使用不同颜色及不同标签。

## 3. 感知失败与 ground-truth 的严格边界

之前的错误 fallback：

```text
SAM3 找不到 table
    ↓
使用 /root/kitchen/model_board
```

必须删除。

新的处理规则：

1. 感知测试优先使用 SAM3 和 RGB-D 获取餐桌及餐厅盘子点云；
2. 如果 SAM3 未识别到餐桌或餐厅盘子：
   - 明确记录 perception failure；
   - 不得替换为无关 prim；
   - 不得继续调用 `get_navigation_pose`；
   - 本项感知测试判失败；
3. ground truth 只用于诊断对比、对象身份验证和 planner 后端碰撞建模；
4. 只有明确标记为 `ground_truth_geometry_diagnostic` 的独立测试，才可直接使用已锁定餐桌及餐厅盘子的真实几何；
5. ground-truth geometry 测试不得冒充 perception 测试成功。

## 4. Cap-X 完整参考调用链

完整迁移以 Cap-X/R1Pro 的真实运行链为唯一参考：

```text
R1ProControl.navigate_to_pose(pose_2d)
    ↓
R1ProB1KEnv._navigate_to_pose(pose_2d)
    ↓
StarterSemanticActionPrimitives._navigate_to_pose(pose_2d)
    ↓
_get_robot_pose_from_2d_pose(pose_2d)
    ↓
_plan_joint_motion(
    embodiment_selection=CuRoboEmbodimentSelection.BASE
)
    ↓
CuRoboMotionGenerator.update_obstacles()
    ↓
CuRoboMotionGenerator.compute_trajectories()
    ↓
path_to_joint_trajectory()
    ↓
add_linearly_interpolated_waypoints(max_inter_dist=0.01)
    ↓
_execute_motion_plan()
    ↓
robot.q_to_action(...)
    ↓
env.step(action)
```

参考源码：

- `cap-x/capx/integrations/r1pro/control.py`：公共 `navigate_to_pose` wrapper；
- `cap-x/capx/envs/simulators/r1pro_b1k.py`：R1Pro 仿真环境转发层；
- `cap-x/capx/third_party/b1k/OmniGibson/omnigibson/action_primitives/starter_semantic_action_primitives.py`：
  - `_navigate_to_pose`；
  - `_get_robot_pose_from_2d_pose`；
  - `_plan_joint_motion`；
  - `_execute_motion_plan`；
- `cap-x/capx/third_party/b1k/OmniGibson/omnigibson/action_primitives/curobo.py`：
  - `CuRoboEmbodimentSelection`；
  - `CuRoboMotionGenerator`；
  - `update_obstacles`；
  - `compute_trajectories`；
  - `path_to_joint_trajectory`；
  - `add_linearly_interpolated_waypoints`。

修改前必须形成逐函数对照表：

| Cap-X 环节 | My_Project 必须具备 |
|---|---|
| 五候选 public wrapper | 同接口、同候选顺序、同调用控制流 |
| 2D pose 转 base target pose | 相同坐标语义 |
| BASE embodiment | Lift2 的 x/y/yaw 可规划关节配置 |
| robot model | Lift2 完整运动学和碰撞模型 |
| `update_obstacles` | 从 live stage 获取完整碰撞几何 |
| CuRobo world update | 实际更新 planner collision world |
| `compute_trajectories` | 相同 planning 参数和控制流 |
| trajectory conversion | 相同 full-joint trajectory 转换语义 |
| waypoint interpolation | `max_inter_dist=0.01` |
| motion execution | 逐步执行 CuRobo trajectory |
| planning failure | 不执行直线 fallback |
| execution failure | 不返回到达成功 |
| timeout | 按 Cap-X 语义传播 |
| attached object | 纳入 collision planning |

任何一层缺失，都不允许声明“完整迁移”或“已与 Cap-X 对齐”。

## 5. Cap-X 使用的仿真数据

Cap-X CuRobo BASE planner 直接访问仿真后端的精确状态，不是从 RGB 或诊断栅格图重建世界。

迁移时必须逐项对应：

| 数据 | 性质 |
|---|---|
| 机器人精确 base/root pose | 仿真后端特权数据 |
| 机器人精确 joint positions | 仿真后端特权数据 |
| link/joint 名称和拓扑 | 静态 robot model 数据 |
| collision spheres/kinematics | 静态 CuRobo robot config 数据 |
| 场景中全部对象 | 仿真后端特权数据 |
| 对象是否为 `visual_only` | 仿真后端特权数据 |
| 每个 link/prim 的 collision mesh | 仿真后端特权数据 |
| collision mesh 精确世界位姿 | 仿真后端特权数据 |
| floor collision mesh | 仿真后端特权数据 |
| 当前抓取对象及 attached link | 仿真后端内部状态 |
| 仿真时间步 | 后端运行配置 |

最终报告必须分别列出：

- agent-visible inputs；
- backend privileged planning inputs；
- static robot-model inputs。

诊断用 occupancy grid PNG/NPZ 不能代替 CuRobo collision world。

## 6. Lift2 CuRobo BASE 模型核验

规划迁移前必须验证：

1. Lift2 CuRobo robot config 中存在移动底座自由度：
   - base x；
   - base y；
   - base yaw；
2. 这些自由度与 IsaacLab 中的实际 base pose 一一对应；
3. BASE embodiment 规划时：
   - 双臂保持当前状态；
   - 夹爪保持当前状态；
   - 升降关节保持当前状态；
   - 只规划移动底座；
   - 完整机器人碰撞体仍参与碰撞检查；
4. Lift2 collision representation 覆盖：
   - 底盘；
   - 立柱；
   - 双臂；
   - 双夹爪；
   - 相机和其他突出结构；
   - attached object；
5. 以下坐标系转换完全正确：
   - USD world frame；
   - environment-local world frame；
   - robot root frame；
   - base footprint frame；
   - CuRobo planning frame。

只允许因为 Lift2 与 R1Pro 机器人模型不同而改变：

- robot USD/YAML 路径；
- joint/link 名称；
- joint mapping；
- joint limit；
- collision sphere/mesh；
- retract configuration。

不允许借机器人结构差异改变 Cap-X 的规划算法和流程。

## 7. 完整迁移 CuRobo BASE 初始化

必须迁移：

- `CuRoboEmbodimentSelection.BASE`；
- BASE 专用 `MotionGen`；
- mesh world collision checker；
- Cap-X 相同的 obstacle cache 逻辑；
- Cap-X 相同的 motion-planning 参数；
- Cap-X 相同的 warmup；
- Cap-X 相同的 CUDA graph/solver 初始化；
- Cap-X 相同的 base joint-limit 特殊处理。

规划参数逐项对照，包括但不限于：

```text
trajopt_tsteps=32
CollisionCheckerType.MESH
num_ik_seeds=128
num_batch_ik_seeds=128
num_batch_trajopt_seeds=1
num_trajopt_noisy_seeds=1
ik_opt_iters=100
optimize_dt=True
num_trajopt_seeds=4
num_graph_seeds=4
self_collision_check=True
fixed_iters_trajopt=True
finetune_trajopt_iters=100
finetune_dt_scale=1.05
interpolation_dt=真实仿真 step dt
```

禁止为了速度或成功率：

- 删减 seeds；
- 关闭碰撞检查；
- 改为简单 planner；
- 默认忽略障碍物；
- 降低验证标准。

## 8. 完整迁移场景碰撞数据更新

每次规划前必须：

1. 获取机器人精确 root pose；
2. 获取机器人精确 joint state；
3. 获取 floor collision geometry；
4. 遍历 live stage 中的场景对象；
5. 跳过机器人自身；
6. 按 Cap-X 逻辑跳过纯 visual 对象；
7. 获取每个有效 prim/link 的 collision mesh；
8. 获取 collision mesh 精确 world transform；
9. 转换到 CuRobo planning frame；
10. 将有效 mesh 加入 CuRobo world；
11. 调用真实 `update_world()`；
12. 如果机器人持有物体，将其作为 attached object；
13. 保存所有加入、忽略和失败的 prim 记录。

餐厅导航时必须证明以下内容实际进入 CuRobo collision world：

- 厨房与餐厅之间的墙；
- 门框；
- 走廊边界；
- 餐桌；
- 四把餐椅；
- 厨房家具；
- 其他会阻挡底盘的固定家具；
- floor；
- Lift2 完整碰撞模型。

每一个 mesh 转换失败都必须保存 prim path 和异常原因。不得静默忽略墙体、家具或其他关键障碍物。

## 9. 完整迁移目标转换和轨迹规划

对于每个 `navigate_to_pose([x, y, yaw])` candidate：

1. 将二维目标转换为 base footprint 的三维 pose；
2. 构造 Cap-X 同语义的 `target_pos` 和 `target_quat`；
3. 调用 `_plan_joint_motion`；
4. 指定 `CuRoboEmbodimentSelection.BASE`；
5. 默认更新完整场景障碍物；
6. 不设置 `ignore_all_obstacles=True`；
7. 调用 CuRobo `compute_trajectories`；
8. 使用与 Cap-X 相同的：
   - `is_local=False`；
   - planning attempts；
   - 60 秒 timeout；
   - finetune trajopt；
   - success ratio；
   - IK failure policy；
9. 无成功轨迹时明确返回或传播 planning failure；
10. 转换为完整 joint trajectory；
11. 使用 `max_inter_dist=0.01` 加密 trajectory；
12. 保存 CuRobo 原始 trajectory 和加密后 trajectory。

CuRobo 失败后禁止自动切换到：

- 当前直线 P 控制；
- A*；
- 栅格 planner；
- teleport；
- 关闭碰撞检查；
- 更近的伪目标；
- 机器人当前位置。

## 10. 完整迁移轨迹执行

CuRobo trajectory 必须在仿真中逐步执行：

1. 将每个 CuRobo waypoint 转成 Lift2 实际控制 action；
2. 保持 Cap-X 的世界系/机体系转换语义；
3. 每个 waypoint 都真实调用环境 step；
4. 每一步记录：
   - planned base pose；
   - commanded base action；
   - measured base pose；
   - tracking error；
   - contact/collision；
   - termination/truncation；
5. planning 成功但执行未到目标，必须记为 execution failure；
6. 机器人只移动一部分不能判定成功；
7. 机器人被墙、椅子或桌子挡住不能判定成功；
8. 当前直线 P 控制不能继续作为 public `navigate_to_pose` 的后端；
9. 当前直线 P 控制不能作为 CuRobo 失败后的隐藏 fallback。

## 11. Cap-X 五候选 wrapper 与严格成功判定

Cap-X public wrapper 的候选生成和调用顺序保持不变：

```python
waypoints = np.linspace(goal, robot_pose, 5)
```

但是诊断和验收必须分别记录：

- Cap-X wrapper 是否返回 `True`；
- 哪个 candidate 被规划成功；
- 哪个 candidate 被实际执行到达；
- 原始请求的餐厅盘子 docking pose 是否真正到达。

报告格式至少包括：

```json
{
  "requested_goal": [0.0, 0.0, 0.0],
  "capx_public_return": true,
  "successful_candidate": [0.0, 0.0, 0.0],
  "successful_candidate_reached": true,
  "requested_goal_reached": false,
  "acceptance_passed": false
}
```

第五个 candidate 是初始 robot pose。即使它执行成功，也不能让“导航到餐厅盘子”的验收通过。

最终验收只认：

```text
requested_goal_reached == true
```

不能仅凭：

```text
capx_public_return == true
```

判定任务成功。

## 12. 四个 tool 的单场景测试

所有测试都启动 `apple_plate.py`，但每项可以重启干净 episode，避免前一项动作污染后一项。

### 12.1 `get_robot_position`

目标：确认 tool 返回实时状态，而非缓存。

步骤：

1. 调用 public `get_robot_position()`；
2. 同一仿真 step 读取 runtime 精确 base pose；
3. 对比 xyz、quaternion、yaw；
4. 执行一次真实位移或旋转；
5. 再次调用 public tool；
6. 再次与同 step runtime pose 对比；
7. 验证第二次结果真实变化。

不能只检查类型、长度或数值是否 finite。

### 12.2 `get_navigation_pose(P_table, P_object)`

输入固定为：

```text
P_table  = 四椅餐厅餐桌的点云
P_object = 餐桌上餐厅盘子的点云
```

分成两个明确隔离的测试：

#### 感知输入测试

- 从机器人相机 RGB-D 和 SAM3 获取餐桌及餐厅盘子点云；
- 感知失败即测试失败；
- 不得替换为厨房 table、厨房 board 或厨房 plate。

#### Ground-truth geometry 诊断

- 使用 live USD 中锁定的餐桌及餐厅盘子真实几何；
- 只验证 `get_navigation_pose` 几何算法；
- 明确标记 privileged diagnostic；
- 不冒充感知测试成功。

栅格调试图必须标出：

- 机器人初始位置；
- 餐桌；
- 四把椅子；
- 餐厅盘子；
- 厨房盘子；
- 墙体；
- 门口；
- tool 输出的 docking pose；
- docking pose 朝向；
- docking pose 是否处于障碍内；
- docking pose 与餐桌边缘、餐厅盘子的距离。

### 12.3 `find_object_base_rotate("apple")`

固定寻找厨房苹果。

保存：

- 每次旋转前后的 base pose；
- 每次目标 yaw；
- 每次相机 RGB；
- 每次 SAM3 mask；
- 每次 SAM3 score；
- 最终找到苹果的帧；
- 苹果估计 XYZRPY；
- 苹果 ground-truth XYZRPY；
- pose 误差；
- 找不到时的完整失败记录。

不得直接查询 ground truth 来冒充视觉检测成功。

### 12.4 `navigate_to_pose`

测试流程固定为：

```text
启动 apple_plate.py
    ↓
识别 scene_1_task_2.usda 中的四椅餐桌和餐厅盘子
    ↓
获得餐桌及餐厅盘子的有效点云
    ↓
get_navigation_pose(P_dining_table, P_dining_plate)
    ↓
验证 docking pose 不在障碍内部
    ↓
navigate_to_pose(docking_pose)
    ↓
CuRobo BASE 获取完整场景 collision geometry
    ↓
规划绕开墙体、家具和餐椅并穿过可通行门口的轨迹
    ↓
逐步执行 CuRobo trajectory
    ↓
验证最终到达原始 dining-plate docking pose
```

目标不得替换为：

- 厨房 task plate；
- 任意手写近距离坐标；
- fallback candidate；
- 机器人当前位置。

## 13. 严格轨迹图和原始证据

导航图必须明确区分：

| 内容 | 要求 |
|---|---|
| CuRobo planned trajectory | 独立颜色和标签 |
| 插值后的执行 waypoint | 独立点序列 |
| measured robot trajectory | 独立颜色和标签 |
| Cap-X 五个 candidate | 只画 candidate marker，不画成规划轨迹 |
| requested dining-plate goal | 明确标记 |
| successful fallback candidate | 明确标记 |
| robot start/final pose | 明确标记 |
| collision geometry | 包含墙、家具、餐桌和四椅 |
| diagnostic occupancy grid | 只用于人工交叉验证 |

禁止再把候选点之间的直线称为“规划轨迹”。

除 PNG 外，必须保存：

- CuRobo 原始 trajectory；
- 插值 trajectory；
- measured trajectory；
- 每步 tracking error；
- CuRobo obstacle manifest；
- planner configuration；
- 每个候选的 planning result；
- 每个候选的 execution result；
- requested goal 最终位置和 yaw 误差。

每个候选至少记录：

```json
{
  "candidate": [0.0, 0.0, 0.0],
  "obstacle_world_updated": true,
  "obstacle_count": 0,
  "planning_success": false,
  "planning_duration_s": 0.0,
  "planned_trajectory": [],
  "planned_trajectory_length_m": 0.0,
  "planned_min_clearance_m": 0.0,
  "execution_success": false,
  "measured_trajectory": [],
  "candidate_final_position_error_m": 0.0,
  "candidate_final_yaw_error_rad": 0.0,
  "requested_goal_position_error_m": 0.0,
  "requested_goal_yaw_error_rad": 0.0
}
```

## 14. 严格正例和负例

### 14.1 正例

从机器人初始位置导航到餐厅盘子的 docking pose，必须同时满足：

```text
CuRobo planning success
AND trajectory collision-free
AND trajectory actually executed
AND no termination
AND no truncation
AND final XY error <= configured position tolerance
AND final yaw error <= configured yaw tolerance
AND reached pose is the original requested dining-plate docking pose
```

### 14.2 负例

所有负例也只使用 `scene_1_task_2.usda`：

| 负例 | 必须结果 |
|---|---|
| goal 位于墙内 | planning failure |
| goal 位于餐桌内部 | planning failure |
| goal 位于餐椅内部 | planning failure |
| goal 位于不可通行封闭区域 | planning failure |
| 起终点直线穿墙但存在门口 | CuRobo 必须绕门，不得穿墙 |
| CuRobo 无轨迹 | failure |
| CuRobo 有轨迹但机器人未执行完 | execution failure |
| 最终 XY 未达到 | failure |
| 最终 yaw 未达到 | failure |
| 只到达 fallback candidate | requested-goal acceptance failure |
| 第五 candidate 回到起点 | requested-goal acceptance failure |
| 机器人只移动一小段 | failure |

## 15. 成功判定红线

最终测试通过条件固定为：

```text
planning_success
AND execution_success
AND requested_goal_position_error <= configured_position_tolerance
AND requested_goal_yaw_error <= configured_yaw_tolerance
AND trajectory_collision_free
AND no_termination
AND no_truncation
```

以下任何条件都不能单独用来判定通过：

- tool 返回 `True`；
- CuRobo API 没有抛异常；
- 返回了非空 trajectory；
- runtime 被调用过；
- robot 产生过位移；
- 到达某个 fallback candidate；
- 最终位置比起点更接近目标；
- 图片看起来大致正确；
- 放宽阈值后能够通过；
- 将目标换成更近、更简单的目标后能够通过。

明确禁止：

- 只检查函数是否被调用；
- 只检查返回类型；
- 只检查 robot 是否移动；
- 用 ground truth 结果冒充 SAM3 结果；
- 忽略 collision mesh 转换失败；
- 在 CuRobo 失败后使用直线 P 控制；
- 删除失败输出；
- mock CuRobo planner 后声明完整迁移；
- 修改测试阈值或换目标掩盖问题。

## 16. 实施及验收顺序

1. 冻结并逐行审计 Cap-X/R1Pro 完整参考实现；
2. 在 `scene_1_task_2.usda` 中锁定厨房苹果、餐桌、四椅、餐厅盘子和厨房盘子的唯一 prim；
3. 建立 Cap-X 到 My_Project 的逐函数、逐配置迁移矩阵；
4. 核验并补齐 Lift2 CuRobo BASE robot model；
5. 迁移 BASE MotionGen 初始化；
6. 迁移完整场景 collision world 更新；
7. 迁移 2D goal 到 base target pose 的转换；
8. 迁移 CuRobo trajectory planning；
9. 迁移 path-to-joint trajectory 和 0.01m 插值；
10. 迁移 trajectory 逐步执行；
11. 保持 Cap-X public 五候选 wrapper；
12. 重构四个 tool 的单场景诊断；
13. 运行结构和配置检查；
14. 运行 collision-world 数据检查；
15. 运行单候选可达正例；
16. 运行隔墙但可绕门正例；
17. 运行全部不可达负例；
18. 运行厨房苹果旋转搜索；
19. 运行餐厅盘子完整导航；
20. 运行项目全量回归；
21. 提交逐项源码和运行证据报告。

## 17. 最终完成标准

只有以下条件全部满足，才可以声明完成：

1. 所有测试只使用 `apple_plate.py`；
2. 实际加载 `scene_1_task_2.usda`；
3. 正确锁定同一场景中的厨房苹果；
4. 正确锁定四椅餐桌；
5. 正确锁定餐桌上的餐厅盘子；
6. 明确区分餐厅盘子与厨房 task plate；
7. `get_navigation_pose` 使用餐桌与餐厅盘子的正确点云；
8. Lift2 具备真实 CuRobo BASE embodiment；
9. 完整场景碰撞 mesh 实际进入 CuRobo world；
10. `navigate_to_pose` 不再依赖直线 P 控制替代实现；
11. CuRobo 生成真实避障 trajectory；
12. trajectory 绕开墙体、家具和餐椅，并经过可通行门口；
13. 机器人真实执行该 trajectory；
14. 最终到达餐厅盘子的原始 docking pose；
15. 所有负例正确失败；
16. 没有 fallback false-positive 被算作通过；
17. 原项目全量回归没有被破坏；
18. 每个关键结论都有源码、JSON、trajectory 和仿真状态证据。

出现以下任意情况时，最终结论只能是“未完成”：

- 仍然使用直线 P 控制；
- 墙体没有进入 CuRobo collision world；
- BASE embodiment 没有真实规划；
- trajectory 没有真实执行；
- 请求目标没有真正到达；
- tool 返回值与真实到达不一致，却被测试判定为通过；
- 任一负例被误判为成功；
- 任一关键层级只做了 stub 或 mock；
- 通过降低测试标准、放宽阈值或替换目标制造通过结果。

## 18. 当前实施状态、证据与后续工作

本节只追加执行状态，不修改前文的约束、参数和最终完成标准。以下严格区分代码实现、离线测试、真实仿真前半段验证和完整导航验收。

### 18.1 已完成的代码修改

- `assets/robots/ARX-lift2/urdf/lift2.urdf` 已加入 `base_footprint_x_joint`、`base_footprint_y_joint`、`base_footprint_rz_joint`，形成 `x -> y -> yaw -> base_link` 链；x/y限制为 `[-5,5] m`，yaw限制为 `[-2π,2π] rad`。
- `assets/robots/ARX-lift2/curobo/robot.yaml` 已配置 BASE cspace。BASE planner只优化三个移动底座虚拟关节，双臂、升降和夹爪锁定到规划前实时状态。
- 新增 `robolab/core/motion/lift2_base_curobo.py`，使用真实 `BatchMotionPlanner(batch=2)`、Cap-X attempt/seeds/cache/trajectory参数、live world update、trajectory提取、`max_inter_distance=0.01`插值、逐waypoint执行和严格原始目标判定。
- 新增 `robolab/core/navigation/curobo_scene.py`，从live USD读取自身带启用`UsdPhysics.CollisionAPI`的collision mesh，排除机器人、转换world frame并保存完整manifest。对目标USD离线核对为522个mesh、294个自身带CollisionAPI、0个只从祖先继承API。
- 修改 regular/swept Warp collision kernel和autograd launch：每个sphere使用固定obstacle workers，按GPU中的`n_per_env`遍历所有有效障碍；cache仍为2048，没有删障碍、关闭碰撞或减少seeds。该逻辑已在Isaac bundled Warp 1.7.1/sm_120上完成PTX编译，原先稳定复现的CUDA illegal access未再出现。
- 已接入 held-object collision：读取held prim path，排除其静态world mesh，按Cap-X默认scale `0.8`转换到TCP frame，接入`left_attached_object`/`right_attached_object`各16个sphere slots，规划后detach，缺少mesh时严格失败。
- runtime、capability、ToolSession、navigation tool和诊断脚本已改为：只使用`apple_plate.py`和`scene_1_task_2.usda`；固定厨房苹果、四椅餐桌、餐厅盘子；保留Cap-X五候选；fallback不能冒充requested goal；不回退到直线P控制、A*、teleport或伪近目标。

### 18.2 已完成的验证

离线全量结果：

```text
158 passed in 2.08s
git diff --check: passed
```

真实Isaac前半段已验证：ApplePlate task和目标USD能启动；camera warm-up完成；`get_robot_position`与同一时刻runtime状态一致；position误差`[0,0,0]`、yaw误差`0`、quaternion L2误差约`1.68e-8`；runtime obstacle map、docking debug map、live collision manifest和SAM3证据能够生成；regular/swept Warp kernel能够编译。

最新证据目录：

```text
/home/sim/benchmark_lyt/My_Project/outputs/navigation_tool_diagnostic/run_20260825_040137
```

其中包含`maps/00_runtime_obstacle_map.png`、`maps/01_docking_goal_debug.png`、occupancy grid、`maps/obstacle_records.json`、餐桌/餐厅盘子几何、实时位置trace、SAM3 mask和partial report。

### 18.3 当前仍未通过的内容

- 尚无证据证明CuRobo已经生成并完整执行了绕墙、门框、走廊、餐桌和餐椅的trajectory。
- 尚无证据证明原始餐厅盘子docking pose达到XY L∞ `<0.005 m`、yaw `<0.03 rad`。
- 尚未完成墙内、桌内、椅内、封闭区域和“直线穿墙但从门绕行”负例验收。
- SAM3餐桌score低于0.1，已严格记录为`PERCEPTION_POSE_NOT_FOUND`；ground-truth geometry没有冒充感知成功。
- 当前fork的`timeout_s=60`只在attempt之间检查，不能安全中断单次IK/TrajOpt CUDA solve。真实诊断首次导航超过12分40秒仍无candidate result，已记录为严格失败并终止明确PID。
- 目前尚未生成有效的raw trajectory、interpolated trajectory、measured trajectory、逐步tracking error、candidate planning/execution结果和requested-goal最终误差。

### 18.4 后续必须继续修改

1. 为IK、TrajOpt和finetune solver实现真正可控的60秒deadline；禁止signal强杀CUDA、后台伪返回、减少seeds、减少iteration、关闭collision或切batch=1。
2. 复用同名Warp mesh handles和三角化结果，区分首次geometry upload与pose update，降低294个mesh首次构建成本；不得删除墙体、家具、地面或用栅格图替代CuRobo world。
3. 完成唯一允许场景中的餐厅盘子正例，保存raw/interpolated/measured trajectory、逐步误差、collision-free证据和原始目标误差。
4. 完成墙、桌、椅、封闭区域负例，以及直线穿墙必须绕门的正例；fallback candidate和第五candidate不能通过requested-goal验收。
5. 调查SAM3低分，保存RGB/depth/mask/score/prompt；若传感器无法识别，必须保留perception failure，不能用GT覆盖。
6. 在真实抓取状态下验证held prim、world mesh禁用、TCP attachment link、sphere fit、detach恢复以及持物碰撞行为。
7. 增加live USD manifest、294 mesh collision smoke、真实timeout、attachment frame变换、未完成执行失败和负例规划integration tests。
8. 计划书前文写有“餐桌不是`/root/kitchen/model_board`”，但live USD中四把椅子实际围绕的餐桌是该prim；实现按空间结构事实使用它，后续报告必须显式说明该文字冲突。

### 18.5 当前严格状态总结

```text
代码迁移主体：已实现
BASE虚拟关节：已实现
live USD collision world：已实现并完成前半段真实验证
Warp illegal-access修复：已实现并完成真实PTX/初始化验证
持物碰撞接入：已实现，尚需真实抓取状态验收
get_robot_position实时性：已通过
地图和docking诊断：已生成
SAM3感知输入：失败，不能用GT覆盖
完整CuRobo餐厅导航：尚未通过
60秒硬截止：尚未完成
正例轨迹证据：尚未生成
负例验收：尚未完成
单元测试：158 passed
最终整体验收：未通过
```

在本节第18.4项剩余工作完成前，不得对外宣称“Cap-X navigate_to_pose已经完整迁移并通过真实导航验收”。
