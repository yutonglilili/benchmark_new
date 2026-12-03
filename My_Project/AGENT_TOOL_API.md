# Lift2 Agent Tool API（唯一权威说明）

本文是本项目当前 Lift2 Agent Tool API 的唯一人工维护说明。审计基于提交
`b9d7acfcd773b1e98df1f79057b6a39ee9234049` 及本轮工作区，核对日期为 2026-12-03（源码/白名单核对；未运行本轮真实 Tool 验收）。若本文与运行时
不一致，以 `robolab/agent_tools/tools/*.py` 中的 `ToolSpec`、任务文件的
`agent_tools` 白名单，以及实际绑定的 `BoundToolPool` 为最终事实；应随即修订
本文，而不是另建第二份 API 文档。

> ASPIRE 每次运行生成的 `inputs/api-reference.md`、`inputs/tool-spec.json` 和
> `agent_tool_manifest.json` 是从同一注册表自动生成的任务级快照，不是另一套
> 人工维护的声明。

以下文件也不属于“当前项目 API 声明”：`history/` 中的旧实验输入是不可变的
provenance 记录；`policies/ASPIRE` 与 `policies/cap-x` 内非 Lift2 suite 的 API 文档
属于 vendored 上游源码和研究对照。它们不会决定 Lift2 Agent 的实际白名单。

## 1. Agent 实际获得什么

项目静态注册表目前有 **30 个 Tool**。任务文件用 `agent_tools` 列出允许的
versioned tool ID；`Lift2ToolSession` 只启动这些 Tool 所需的服务和规划器，再把
它们绑定到一次 episode。Agent 得到的是按任务白名单注入的同名 Python 全局函数，
不是 `tools.xxx` 对象，也得不到 runtime、Isaac scene、成功判定或模型服务 client。

当前范围如下：

- `robolab/tasks/single_skill_tasks/task_*.py` 的 24 个正式任务、
  以及 `configs/benchmark/combo_tasks.yaml` 所选组合任务：实际开放集合以每个任务的 `agent_tools` 白名单为准。历史 campaign 已移除，不再定义正式任务范围。
- 旧的 `open_airfryer.py`、`open_drawer.py`、`open_microwave.py`：28 个 Tool，
  不含 `get_room_context` 和 `get_room_navigation_route`。
- 任一未被当前 task allow-list 选中的 Tool 均不会注入；按名字调用会失败。
- episode 关闭后全部 Tool 失效；任务已终止后，`robot_motion` Tool fail closed，
  只读和 artifact Tool 仍受 episode 是否有效的约束。

Agent prompt 中每个 Tool 只显示 `函数名 + Python signature + ToolSpec summary`。
本文每项的“Agent 可见说明”均逐字抄自当前 ToolSpec；其余内容解释真实实现。

## 2. 全局约定与边界

### 2.1 坐标、手臂与关节

- `arm=0` 是左臂，`arm=1` 是右臂；布尔值不被当作合法 arm。
- 除特别标明外，Cartesian pose 位于 world frame，位置单位为米。
- 对外 Cartesian pose 四元数通常是 `XYZW`；唯一历史例外是
  `solve_ik(..., quaternion_wxyz)` 和 `get_object_pose` 的第二个返回值使用
  `WXYZ`。
- Lift2 TCP 的 local `+X` 是物理接近方向，local `+Y` 是夹爪开合/钳口轴，
  local `+Z` 是 binormal。
- 20D 固定关节顺序是：`joint1, joint2, joint3, joint4, left_joint11..16,
  right_joint21..26, left_joint17, left_joint18, right_joint27, right_joint28`。
  前三项是移动底盘，`joint4` 是双臂共用升降台，最后四项是夹爪。

### 2.2 规划、碰撞与物理保持

- `solve_ik` 是项目自有 URDF 数值 IK，不是 CuRobo；它不规划轨迹、不执行动作、
  不检查自碰撞或环境碰撞。
- `move_hand`/`grasp_object` 的自由空间阶段使用 CuRobo。当前碰撞世界配置为
  `robot_self_only`：检查关节限位、自碰撞，以及已保持物体的 attachment spheres；
  **不**把桌、柜、墙等场景几何加入机械臂碰撞世界。因此 ToolSpec 中
  “collision-aware”不能理解成场景避障。
- CuRobo 可联合规划选中手臂和 `joint4`，固定底盘并强约束另一只手臂。
- `grasp_object` 不建立 fixed joint 或其他人为固定约束。抬升和搬运依赖真实夹爪接触、闭合驱动和摩擦；接触检查与规划器持物几何不会把物体固定到机器人。2026-10-29 用户确认保留此行为。

### 2.3 观测、调试与超时

- `fast`、`diagnostic`、`full` 只改变人类查看的 operator 图片、视频和额外调试
  artifact，不改变 Agent 可用函数、动作语义或 Agent Evidence。
- 每次绑定调用都会做 Python signature 校验，并无条件生成模式无关的
  `agent_evidence/`：完整公开参数/返回值、耗时、异常、前后机器人状态，以及同步的
  head/left-wrist/right-wrist RGB-D、内参和 world/base 外参。运动 Tool 还在语义阶段
  保存执行中观测和状态；失败与异常同样保存最终现场。
- 大型数组不会丢弃或仅保留 shape，而是保存为带 SHA256 的 NPY 文件并由 manifest
  引用。受限推理 Agent 使用 `read_array` 安全读取；RGB 使用 `read_image`。
- Agent workspace 发布上述模式无关原始证据，并从同一证据确定性生成紧凑
  `trial-summary.json`、`trace.json` 和有限关键帧。Agent 默认先读紧凑层，仅在具体问题
  未解决时下钻到 operation manifest、三相机 RGB-D 和数组。operator MP4 与调试图片
  仍不进入推理上下文。外部超时打断的在途 Tool 会封口为 `interrupted` 失败记录，
  不会因缺少正常返回而阻塞整个实验；真正缺失或哈希错误的既有证据仍 fail closed。
- development 证据可以进入 Fix/EvoSearch Agent workspace；validation/evaluation
  即使在原始结果目录保存同样记录，也绝不反馈给策略 Agent。
- `move_hand` 和 `lift_arm` 的 ToolSpec 有 `timeout_s=60` 元数据，但
  `BoundToolPool` 本身没有用它包裹或中断调用。CuRobo 内部另有 60 秒规划上限，
  轨迹执行器也有自己的墙钟保护；两者不能混为“Tool 调用必定 60 秒结束”。

## 3. Tool 总览

| 类别 | Tool | 副作用/外部依赖 |
|---|---|---|
| 观测与感知 | `get_env_observation`, `segment_sam3_text_prompt`, `segment_sam3_point_prompt`, `point_prompt_molmo`, `get_sam3_mask`, `get_object_pose`, `sample_grasp_pose` | 只读；SAM3/Molmo/Contact-GraspNet 按需启动 |
| 状态与 IK | `get_current_joint_positions`, `get_current_eef_pose`, `get_robot_relative_eef_pose`, `get_robot_position`, `solve_ik` | 只读 |
| 手臂与平台 | `move_to_joint_positions`, `goto_home_joint_position`, `move_hand`, `lift_arm`, `move_lift` | robot motion |
| 夹爪与抓取 | `open_gripper`, `close_gripper`, `check_object_in_hand`, `grasp_object` | 除检查外均为 robot motion |
| 导航 | `get_navigation_pose`, `measure_surface_clearance`, `get_room_context`, `get_room_navigation_route`, `navigate_relative`, `find_object_base_rotate`, `navigate_to_pose` | 规划/测量只读；其余按说明运动 |
| Artifact | `save_current_observation`, `write_video` | 写运行目录 artifact |

## 4. 逐 Tool 权威说明

### 4.1 `get_env_observation`

```python
get_env_observation() -> 'tuple[np.ndarray, np.ndarray]'
```

- **Agent 可见说明：** “Return native 160x120 ego RGB and metric depth images in metres.”
- **输入：** 无。
- **输出：** `(rgb, depth)`；head camera 的 `rgb` 为 `uint8 H×W×3`，`depth`
  为 `float32 H×W`、单位米。正无穷深度会被截到该帧最大有限深度。
- **内部逻辑：** 直接读取 `head_camera`，丢弃可能存在的 alpha 通道并 squeeze depth。
- **范围：** 只读；不保存图片，不调用视觉模型。
  这里的“不保存”仅指 Tool 自己不创建 operator artifact；统一 Agent Evidence
  recorder 仍会保存该次调用对应的三相机同步观测。

### 4.2 `segment_sam3_text_prompt`

```python
segment_sam3_text_prompt(rgb: 'np.ndarray', text_prompt: 'str') -> 'list[dict[str, Any]]'
```

- **Agent 可见说明：** “Return SAM3 candidate image masks and model scores for a text prompt; these do not verify object identity.”
- **输入：** RGB 数组和文本类别/描述。
- **输出：** SAM3 原始候选列表；每项由 service client 标准化为包含布尔 `mask`
  及 `score`，并可含 `box`、`label` 的字典。Tool 不替 Agent 按阈值删结果。
- **内部逻辑：** 调 SAM3 text endpoint；diagnostic/full 下额外保存原图和 mask overlay，
  并记录全部分数、mask 像素数和最高分是否超过 benchmark 阈值。
- **范围：** 只处理调用者传入的图；需要 `sam3` 服务，不移动机器人。

### 4.3 `segment_sam3_point_prompt`

```python
segment_sam3_point_prompt(rgb: 'np.ndarray', point_coords: 'tuple[float, float]') -> 'list[dict[str, Any]]'
```

- **Agent 可见说明：** “Return SAM3 candidate masks from one image point; masks and scores are model estimates, not verified object boundaries.”
- **输入：** RGB 数组；图像像素坐标 `(x, y)`。
- **输出：** 与文本分割相同形式的 SAM3 候选列表。
- **内部逻辑：** RGB 转 PIL 后调用 SAM3 point endpoint；调试模式保存原图/overlay并记 trace。
- **范围：** 只读；需要 `sam3`。坐标是像素，不是归一化坐标或世界坐标。

### 4.4 `point_prompt_molmo`

```python
point_prompt_molmo(image: 'np.ndarray', text_prompt: 'str') -> 'dict[str, tuple[int | None, int | None]]'
```

- **Agent 可见说明：** “Request Molmo's estimated pixel location for a described object; the optional coordinates do not verify identity or visibility.”
- **输入：** 图像数组和一个文本描述。
- **输出：** prompt/label 到像素 `(x, y)` 的映射；无法定位时对应 `(None, None)`。
- **内部逻辑：** 图像转 PIL，调用 Molmo point client，解析归一化点到真实像素；有有效点时
  尝试保存带红点 overlay，并记录 artifact 或保存异常。
- **范围：** 只读；需要 `molmo`，不会自动将点送入 SAM3。

### 4.5 `get_sam3_mask`

```python
get_sam3_mask(object_name: 'str') -> 'np.integer'
```

- **Agent 可见说明：** “Return the pixel count of the highest-score SAM3 mask.”
- **输入：** 当前 head view 中目标的文本描述。
- **输出：** 最高分 mask 的像素数，不返回 mask 本身。
- **内部逻辑：** 自行采集 head RGB，调用 text SAM3，取最大 `score` 项并统计布尔 mask。
- **失败/范围：** 没有任何候选时抛 `ValueError`；本函数不要求最高分超过接受阈值，
  因而像素数不等于可靠检测。需要 `sam3`，不运动。

### 4.6 `get_object_pose`

```python
get_object_pose(object_name: 'str', return_bbox_extent: 'bool' = False, min_score: 'float | None' = None, mask: 'np.ndarray | None' = None) -> 'tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray, Any] | tuple[None, None, None, None, None]'
```

- **Agent 可见说明：** “Estimate visible segmented geometry from the current RGB-D view using SAM3 or the supplied mask. Returns (position, quaternion_wxyz, extent, points, obb): position is the world OBB center (3,), quaternion is WXYZ (4,), extent is (3,) only when return_bbox_extent=True, and points is the segmented world point cloud (N, 3). This partial-view OBB is not the physical object origin, center of mass or ground-truth orientation. A low-score detection returns five None values; no detections raises ValueError. Service/geometry errors propagate. For surfaces whose region you have checked in public images, min_score may be set within [0.05, 0.50]. For docking, call table=get_object_pose('kitchen counter') and apple=get_object_pose('apple'), then get_navigation_pose(table[3], apple[3]); never pass the single OBB center at index 0. To lift your own selected segmentation, call get_object_pose('label', mask=selected_mask). The binary mask must match the current RGB-D view; do not move between observing, segmenting and projecting. This uses public depth only, with no object truth query. Omit min_score when supplying mask.”
- **输入：** 文本目标；是否返回 OBB extent；可选 SAM3 阈值 `[0.05, 0.50]`。
- **输出：** world OBB center、`WXYZ` 方向、可选 extent、过滤后的 world 点云、Open3D OBB。
- **内部逻辑：** 当前 head RGB-D → SAM3 最高分 mask → 深度反投影到 world → Open3D
  statistical outlier removal (`20` neighbors, `std_ratio=2`) → oriented bounding box。
- **失败/范围：** 无候选会抛 `ValueError`；最高分低于阈值返回五个 `None`；少于 4 个
  3D inlier 会抛异常。仅估计当前可见表面，不读取仿真真值。

### 4.7 `sample_grasp_pose`

```python
sample_grasp_pose(object_name: 'str', pregrasp_distance_m: 'float' = 0.06, graspnet_top_k: 'int' = 3, grasp_depth_adjustment_m: 'float' = 0.0) -> 'tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray]]] | tuple[None, None]'
```

- **Agent 可见说明：** “Call sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0). It returns (pregrasp_candidates, grasp_candidates), two aligned lists of world-frame Lift2 TCP (position, quaternion_xyzw) pairs. Up to graspnet_top_k direction-filtered, diverse GraspNet proposals come first; hard-rejected proposals are not backfilled. These are followed by a pregrasp-IK-screened subset of fourteen geometric templates when the planner supports screening: robot-relative 44-, 60-, and 72-degree front-down, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, and two OBB-long-axis diagonal-down geometric candidates, then front-down, top-down, forward-horizontal, clearance left-side, and clearance right-side variants shifted 15 mm away from the camera to compensate single-view near-surface center bias; corrected side poses also add 20-25 mm of OBB-scaled table clearance. Standoff is bounded to 0.03-0.18 m, GraspNet top_k to 1-5, and the optional signed grasp-depth adjustment to -0.02 through +0.04 m along each candidate's approach axis. Select the same index from both lists before calling grasp_object. The normal CuRobo screen checks left-arm (arm=0) pregrasp IK with a requested 10 cm joint4 reserve. It does not validate the grasp pose, full approach/lift trajectory, external scene obstacles or physical grasp stability. Backends without that screen may return unscreened geometric proposals. Candidates rejected by the available screen are omitted, so indices are local; do not assume fixed negative indices. A low-score detection returns (None, None); no detections raises ValueError.”
- **输入：** 目标文本；预抓距离 `[0.03,0.18] m`；GraspNet 上限 `1..5`；沿候选
  接近轴的抓取深度修正 `[-0.02,0.04] m`。
- **输出：** 两个等长列表；同一 index 才是一对 pregrasp/grasp。所有 pose 是 world
  Lift2 TCP、四元数 `XYZW`。低分检测返回 `(None, None)`；无检测可抛出 ValueError，筛选后候选可能为空。
- **内部逻辑：** 当前 RGB-D 上 SAM3 → Contact-GraspNet；将 camera grasp frame 转为
  Lift2 TCP，过滤 OBB 外接触、过度向上接近和远侧向内接近，按原分数与机器人侧/向下偏好
  排序并做位置/角度多样性过滤；随后加入 14 种几何模板。每个候选经有 joint4 抬升余量的
  IK/CuRobo 可达性筛选。被硬过滤的 GraspNet proposal 不补齐。
- **范围：** Tool 只产候选，不选择、不执行；index 每次观测都可能变化。需要 SAM3 和
  Contact-GraspNet。这里的筛选不等于完整场景碰撞检查。

### 4.8 `get_current_joint_positions`

```python
get_current_joint_positions() -> 'np.ndarray'
```

- **Agent 可见说明：** “Return the complete fixed-order 20D Lift2 joint state.”
- **输出/逻辑：** 直接读取 articulation，返回上文固定顺序的 `float64 (20,)`。
- **范围：** 只读；不是速度或力矩。

### 4.9 `get_current_eef_pose`

```python
get_current_eef_pose(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'
```

- **Agent 可见说明：** “Return selected TCP world XYZ and XYZW quaternion.”
- **输入/输出：** arm 0/1；返回 world `(position(3,), quaternion_xyzw(4,))`。
- **内部逻辑/范围：** 从 runtime TCP state 读取并把内部 WXYZ 转成 XYZW；只读。

### 4.10 `get_robot_relative_eef_pose`

```python
get_robot_relative_eef_pose(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'
```

- **Agent 可见说明：** “Return selected base-relative TCP XYZ and XYZW quaternion.”
- **输入/输出：** arm 0/1；返回 robot `base_link` frame 下的 TCP XYZ/XYZW。
- **范围：** 只读；不要与 world pose 混用。

### 4.11 `get_robot_position`

```python
get_robot_position() -> 'tuple[np.ndarray, np.ndarray, np.ndarray]'
```

- **Agent 可见说明：** “Return base world XYZ, its XYZW quaternion, and yaw in radians. The quaternion maps base-local vectors into world coordinates. Yaw is the base +X heading about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates.”
- **输出：** world base position、XYZW quaternion、0-D numpy yaw（弧度）。
- **范围：** 只读。

### 4.12 `solve_ik`

```python
solve_ik(position: 'np.ndarray', quaternion_wxyz: 'np.ndarray', arm: 'int' = 0, offset_translation: 'np.ndarray | tuple[float, float, float]' = (0.0, 0.0, 0.0), include_lift: 'bool' = True) -> 'np.ndarray'
```

- **Agent 可见说明：** “Solve one arm IK with current-state warm start and deterministic multi-start recovery, then return a complete 20D target. This is a read-only IK query: it does not plan a trajectory or move the robot. include_lift=True jointly solves the selected arm and joint4 while keeping the mobile base fixed.”
- **输入：** world XYZ；**WXYZ** quaternion；arm；TCP-local offset；是否把 `joint4`
  纳入变量。
- **输出：** 完整 20D target；保留当前底盘、另一臂和夹爪项。
- **内部逻辑：** 先把 world target 转到当前 base frame；offset 按目标 EEF 方向变换后
  从目标平移中扣除。项目 URDF 数值 IK 使用当前状态 warm start、rest cost、12 个确定性
  multistart、每次最多 500 function evaluations，并以 FK 独立验证。
- **范围：** 只读；不调用 CuRobo，不检查碰撞。`include_lift=False` 固定当前 joint4。

### 4.13 `move_to_joint_positions`

```python
move_to_joint_positions(target_joint_positions: 'np.ndarray', max_steps: 'int' = 20, settle_steps: 'int' = 10) -> 'bool'
```

- **Agent 可见说明：** “Directly execute the lift and arm entries of a complete 20D Lift2 joint target. Wheel changes are rejected and finger entries ignored. True reports joint-target completion within tolerance, not a collision-free path or continued object holding.”
- **输入：** 有限的完整 20D target；控制步预算和 settle 步数。
- **输出：** 活跃关节在容差内到达则 `True`，否则 `False`。
- **内部逻辑：** 拒绝修改前三个 base joints；忽略 target 中四个 gripper placeholder，
  保持当前开/关命令；直接位置控制 `joint4` 和双臂项，并记录误差。
- **范围：** robot motion；不做 Cartesian 路径或碰撞规划。通常执行 `solve_ik` 的结果。

### 4.14 `goto_home_joint_position`

```python
goto_home_joint_position(arm: 'int' = 0, max_steps: 'int' = 300, settle_steps: 'int' = 10) -> 'bool'
```

- **Agent 可见说明：** “Return the selected Lift2 arm to its configured initial joint pose. Base joints, shared lift, the other arm, and grippers are preserved.”
- **输入/输出：** arm、控制/settle 步数；到达返回 bool。
- **内部逻辑：** 只向所选臂的 6 个关节发配置 home target，保留其余关节。
- **范围：** robot motion、直接关节控制；不会自动导航或释放物体。

### 4.15 `move_hand`

```python
move_hand(target_pose: 'tuple[np.ndarray, np.ndarray]', arm: 'int' = 0, allow_lift: 'bool' = True) -> 'bool'
```

- **Agent 可见说明：** “Collision-aware motion to a world XYZ/XYZW TCP target. By default CuRobo may coordinate joint4 with the selected arm while the base and other arm remain fixed; set allow_lift=False to lock joint4. Collision checks cover robot self-collision and joint limits only; external scene obstacles are ignored. True reports motion completion, not object retention or task success.”
- **输入：** world `(position, quaternion_xyzw)`；arm；是否允许 joint4。
- **输出：** CuRobo 规划并执行、满足终点判据则 `True`，否则 `False`。
- **内部逻辑：** CuRobo arm planner 规划后交 trajectory executor，随后 `settle_robot()`；
  固定 base 和非选中手臂。若持物，planner 使用 retention attachment spheres。
- **范围：** robot motion；当前只检查 robot self/attachment，不检查场景家具。它不是直线
  `goto`，也不控制夹爪。

### 4.16 `lift_arm`

```python
lift_arm(arm: 'int' = 0) -> 'bool'
```

- **Agent 可见说明：** “Attempt a 10 cm TCP lift along robot-base +Z, preserving orientation: use joint4 travel first, then fixed-lift CuRobo arm c-space planning for any remainder. True reports robot-motion completion, not object elevation or stable holding; external scene obstacles are not checked by the arm planner.”
- **输入/输出：** arm；达到目标返回 bool。
- **内部逻辑：** 目标是当前 TCP 沿 base `+Z` 10 cm。优先只升 joint4、保持闭合后的手臂
  构型；不足部分使用固定 lift 的精确 IK/CuRobo c-space，接触起点被 CuRobo 拒绝时有直接
  关节 fallback；最后也用 Cartesian 误差（3 cm）复核。
- **范围：** robot motion；不会自行抓取、闭夹爪或验证任务成功。

### 4.17 `move_lift`

```python
move_lift(target_position: 'float', max_steps: 'int' = 240) -> 'bool'
```

- **Agent 可见说明：** “Move the shared dual-arm platform to an absolute joint4 position within [0.0, 0.46] meters. target_position is not a world Z coordinate or TCP/end-effector height. max_steps is a simulation control-step budget, not seconds. Returns True only when measured joint4 reaches the target within tolerance; otherwise False. Invalid or out-of-range values raise ValueError.”
- **输入/输出：** joint4 的绝对米值 `[0,0.46]`；最多仿真控制步；到达 1 cm 容差返回 bool。
- **内部逻辑：** 保持其他关节当前命令和夹持力，只移动共用升降平台。
- **范围：** robot motion；左右臂会一起随平台升降，不是 TCP world-Z 控制。

### 4.18 `open_gripper`

```python
open_gripper(arm: 'int' = 0) -> 'None'
```

- **Agent 可见说明：** “Command the selected gripper open for a bounded control interval. When its prior command and measured aperture are already fully open, maintain opening and confirm it over three control steps; otherwise use the normal interval of up to 32 steps. Returns None, without confirming measured opening or object release.”
- **输入/输出：** arm；公开返回恒为 `None`。
- **内部逻辑：** 清理该臂 tracked grasp／持物状态并命令张开，记录实际状态。当前抓取不会建立需要解除的 fixed joint。
- **范围：** robot motion。调用者不能从返回值判断到达，应看状态/trace。

### 4.19 `close_gripper`

```python
close_gripper(arm: 'int' = 0) -> 'bool'
```

- **Agent 可见说明：** “Command the selected gripper closed. Return True when current contact with a task object is detected or both fingers reach the empty closed position. This does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active. Verify grasp retention during subsequent motion using public feedback.”
- **输入/输出：** arm；公开返回恒为 `None`。
- **内部逻辑：** 最多 48 控制步分段收拢，随后保持完全闭合命令/力；采集双指接触快照，
  但单独调用本 Tool 不建立 grasp retention 约束。
- **范围：** robot motion；需要另用 `check_object_in_hand` 判断当前接触。

### 4.20 `check_object_in_hand`

```python
check_object_in_hand(arm: 'int' = 0) -> 'bool'
```

- **Agent 可见说明：** “Return whether the selected gripper is commanded closed and has runtime retention bookkeeping or currently detected contact with a task object on at least one finger. The formal grasp_object path creates no retention attachment. True does not verify semantic identity, bilateral contact, stable holding or successful lifting; False means the reported condition is absent, not proof of an empty hand.”
- **输入/输出：** arm；当前物理持物／双指接触检查通过时为 `True`；不表示存在固定约束。
- **内部逻辑：** 查询 runtime retention/tracked contact；当前检查失败会清理陈旧 tracked state。
- **范围：** 只读。它不返回对象名，也不能单独证明物体已被抬离支撑面。

### 4.21 `grasp_object`

```python
grasp_object(pregrasp_pose: 'tuple[np.ndarray, np.ndarray]', grasp_pose: 'tuple[np.ndarray, np.ndarray]', object_name: 'str', arm: 'int' = 0) -> 'dict[str, Any]'
```

- **Agent 可见说明：** “Execute one explicitly selected pregrasp/grasp pose pair with the selected arm: open the gripper, use CuRobo with joint4 enabled to move to pregrasp, use fixed-lift IK for the short grasp approach, close the gripper, then automatically lift 10 cm along robot-base +Z using joint4 first so the closed arm configuration stays fixed; any distance beyond joint4 travel uses a CuRobo c-space arm plan. Return a result dictionary containing success, phase flags, object_name, failure_phase, and failure_code. success is True when pregrasp, grasp and lift motion criteria are met and the post-lift sample reports finger contact with a task object. This does not verify bilateral contact, the same object before/after lifting, object elevation, semantic identity or continued holding. object_retained aliases that contact sample; gripper_closed reports the close command, not measured finger closure. No synthetic attachment is created. The input object_name is a descriptive label; the returned name can instead be a contacted object's runtime identifier. Inspect phase flags, failure_phase/failure_code and subsequent public observations when deciding how to continue or recover.”
- **输入：** 明确的一对 world Lift2 TCP pose，均为 `(XYZ, XYZW)`；目标文本；arm。
  不接受候选列表，调用者必须先选同一 index。
- **输出：** 始终尽量返回结构化字典。稳定字段包括 `success`, `object_name`, `arm`,
  `pregrasp_reached`, `grasp_reached`, `gripper_closed`, `contact_at_grasp`,
  `contact_after_lift`, `contact_mode_at_grasp`, `contact_mode_after_lift`,
  `object_retained`, `retention_established`, `postgrasp_lift_reached`,
  `phase_durations_s`, `total_duration_s`, `failure_phase`, `failure_code`, `error`,
  `exception_type`。
- **内部逻辑：** validate → open → CuRobo pregrasp（arm+joint4，并预留 10 cm lift 行程）→
  固定 joint4 的数值 IK → 直接关节执行短抓取接近（最多 200 steps）→ close/contact snapshot →
  base `+Z` 10 cm lift → 再读接触并记录实际物理结果；不建立固定约束。
- **成功细节：** 当前 `success` 要求 pregrasp、grasp、lift 到达且抬升后指定目标仍有至少
  一指接触；`contact_mode_after_lift` 会标明 unilateral/bilateral。当前实现的 `retention_established` 固定为 `False`，该字段不表示建立了约束；`success=True` 仍不能保证后续搬运持续成功。
- **失败/范围：** 常见 expected failure 被转换为 dict，不抛给 Agent；检查
  `failure_phase/code`。Tool 自动抬升，但不运输、不放置、不回 home。

导航工具统一使用家具、家电、墙壁及可移动门/抽屉的2cm碰撞栅格。场景登记的自由可抓取小物体按完整子树排除，未抓取、持有、释放后均不进入导航障碍层，也不加入机器人导航轮廓。停靠、跨房间路径和执行遵循同一规则；机器人自身碰撞范围、仿真真实物理碰撞及任务成功判定不变。夹持接触丢失仍会停止本次导航。

### 4.22 `get_navigation_pose`

```python
get_navigation_pose(P_table: 'np.ndarray', P_object: 'np.ndarray') -> 'tuple[float, float, float]'
```

- **Agent 可见说明：** “Inputs P_table and P_object must be segmented world-frame point clouds shaped (N, 3), obtained from get_object_pose(...)[3]; never pass the OBB center at [0]. Example: table=get_object_pose('kitchen counter'); apple=get_object_pose('apple'); goal=get_navigation_pose(table[3], apple[3]). Returns world-frame (x, y, yaw). It combines those point clouds and the Lift2 body model with the runtime occupancy-grid route planner: median object center and a 0.02 m docking search. It first tries the nearest convex-hull edge; for concave/partial supports it falls back to a bounded target-radial search over robot-facing, side, opposite, and diagonal approaches. Every returned pose is checked by navigate_to_pose's planar occupancy-grid planner within the 0.80 m search bounds. Arms and grippers are excluded; current free manipulation props are excluded from both environment occupancy and robot footprint, regardless of grasp state. Furniture, appliances, walls and articulated doors/drawers remain obstacles. Raises ValueError when neither search finds a footprint-free reachable pose within its 0.80 m search bounds. A returned pose does not verify arm reachability, manipulation success or full 3D clearance.”
- **输入：** support/table 与 target 的 world `(N,3)` 点云，通常是
  `get_object_pose(...)[3]`。
- **输出：** world `(x,y,yaw)`。
- **内部逻辑：** 目标点云中位数 → support XY convex hull → 距目标最近边和向外法向 →
  从边界起以 2 cm 递增到 0.80 m 搜索。每个 pose 同时检查局部 support raster 与
  `navigate_to_pose` 使用的家具/墙体/关节部件 2 cm occupancy/SE(2) planner（排除自由可抓取物）。若 convex hull 对凹形或
  局部点云失真，则以目标为中心按“当前机器人侧、左右、对侧、四个对角”从 0.28 m 到
  0.80 m 径向搜索。使用 body-only footprint，并把同一 footprint snapshot/已准备规划传给
  紧接的导航。
- **范围：** 只读但会做完整路径规划；不移动。输入语义不会被验证，错误 mask 会产生错误 pose。

### 4.23 `measure_surface_clearance`

```python
measure_surface_clearance(P_surface: 'np.ndarray', surface_kind: 'str' = 'tabletop_edge') -> 'dict'
```

- **Agent 可见说明：** “Observation-only fine-docking primitive. Given a segmented world-frame surface point cloud P_surface shaped (N,3), report the signed clearance from its nearest XY boundary to the Lift2 chassis/torso collision footprint; arms and grippers are excluded. surface_kind is 'tabletop_edge' or 'vertical_front'. The tool does not move any joint and does not call a vision model. This estimate depends on the supplied partial surface and body model; it does not verify full-scene clearance or a safe next movement.”
- **输入：** 至少 3 个有限 world 点；kind 仅允许上述两个字符串。
- **输出：** `success`, `surface_kind`, `body_clearance_m`, base-center 距离、该方向 body
  extent、最近边界点/边、外法向、推荐前进方向、base pose、点数和 measurement model。
- **内部逻辑：** 点云 XY convex hull，找离 base 最近的 hull 边界，再减去当前 yaw 下 body-only
  footprint 朝表面的 support distance；signed clearance 可为负。
- **范围：** 只读，不调用模型、不移动。两个 kind 当前使用同一几何算法，只作为语义标签。

### 4.24 `get_room_context`

```python
get_room_context() -> 'dict'
```

- **Agent 可见说明：** “Return the current semantic room (kitchen, living_room, dining_room, or bedroom), all named fixed destinations, and a saved floorplan image made from navigate_to_pose's 2 cm occupancy grid with the robot marked. The grid approximates scene geometry; it is not a live full-3D collision guarantee. This tool only observes. Read current_room, which can be None.”
- **输出：** `success`, `current_room`, base world pose、2 cm map 图片路径、resolution/origin/size、
  四个 room polygon 与全部 named destinations，并报告 cache 命中信息。
- **内部逻辑：** 用 base XY 在 `configs/navigation/lift2_rooms_v1.json` polygon 中分类；
  复用导航 runtime 的同一 USD occupancy cache，绘制机器人和固定点。
- **范围：** 只读；只认识 `kitchen`, `living_room`, `dining_room`, `bedroom`。

### 4.25 `get_room_navigation_route`

```python
get_room_navigation_route(destination: 'str') -> 'dict'
```

- **Agent 可见说明：** “Plan a planar footprint/grid-checked route from the current base pose to a named fixed destination such as 'kitchen.transfer' or 'living_room.observation_1'. Returns the world-frame goal, route waypoints, distance, and route map but performs no motion. Pass a successful returned mapping directly to navigate_to_pose to execute it. Planning and execution use the chassis/torso, excluding arm/gripper projections and free manipulation props. Read success explicitly. The route does not prove completed navigation, future contact retention or full 3D clearance.”
- **输入：** `room.point` 或配置支持的 alias。当前固定点为：
  `kitchen.transfer`, `kitchen.observation_1`, `living_room.transfer`,
  `living_room.observation_1`, `living_room.observation_2`, `dining_room.transfer`,
  `bedroom.transfer`, `bedroom.observation_1`。
- **输出：** 成功时含 `route_id`, source/destination room、固定 world goal、SE(2)
  waypoints、path length、route map、2 cm map 元数据、body footprint snapshot；失败会区分
  固定 goal 碰撞与地图连通性失败。
- **内部逻辑：** 同一 2 cm USD map、body-only footprint、8 yaw-bin coarse-room A*，再做连续
  swept-path validation，并缓存 prepared plan 给下一次 `navigate_to_pose(route)`。
- **范围：** 只规划不运动；不会传送。返回的完整 dict 可直接传入 `navigate_to_pose`。

### 4.26 `navigate_relative`

```python
navigate_relative(forward_m: 'float' = 0.0, lateral_m: 'float' = 0.0, delta_yaw: 'float' = 0.0, *, final_xy_tolerance: 'float' = 0.01, final_yaw_tolerance: 'float' = 0.05235987755982989) -> 'dict'
```

- **Agent 可见说明：** “Attempt one bounded base adjustment in the robot's current local frame: +forward_m is forward, +lateral_m is left, and +delta_yaw turns left. Translation is limited to 1 m and yaw to 45 degrees per call. It uses the same full-scene 2 cm occupancy map and Lift2 footprint as navigate_to_pose, tries no fallback candidates, and reports success only within 0.01 m and 3 degrees by default. Optional final_xy_tolerance (0.002..0.01 m) and final_yaw_tolerance (0.25..3 degrees, in radians) can tighten the goal. Intermediate path is not guaranteed to be a hinge arc. Read the result's success field.”
- **输入：** robot-local forward/left 米数和左转弧度；平移范数最多 1 m，绝对 yaw 最多 45°。
- **输出：** 结构化 dict，含 success、请求 local delta/world goal、final pose、位置/yaw 误差、
  `fallback_candidates_used=False` 及底层 planner 诊断。
- **内部逻辑：** 用当前 yaw 把 local delta 变到 world；只规划/执行这一个 body-footprint goal。
  success 要求 backend reached，并满足调用者的端点位置和角度容差。默认仍为1 cm/3°；
  可选 final_xy_tolerance 仅允许0.002–0.01米，final_yaw_tolerance仅允许0.25–3°对应的弧度。
  参数只收紧端点到位要求，不承诺中间轨迹是门铰链圆弧；策略仍需分段并核对接触。
- **范围：** robot motion；无 fallback，不绕障碍“试别的位置”。

### 4.27 `find_object_base_rotate`

```python
find_object_base_rotate(object_name: 'str') -> 'bool'
```

- **Agent 可见说明：** “Search up to five base headings for a SAM3 text-prompt detection with score >0.1, stopping at the first reported detection. May reuse a positive or negative cached result within 0.03 m/5 degrees of the cached base pose without scanning. True is a model detection, not verified identity; False does not prove the object is absent.”
- **输入/输出：** 目标文本；任一停稳视角 SAM3 最高分严格大于 0.1 时 `True`，全部失败 `False`。
- **内部逻辑：** 以调用起始 yaw 为基准依次检查绝对 offset `0°, +72°, +144°, -144°, -72°`；
  第一帧不转，之后以 1.2 rad/s 转到目标并停稳后才渲染/分割。运动步数按角路径/仿真 dt
  计算再加 12 settle（最低 20）。同名正/负结果在 base 平移 ≤3 cm 且 yaw ≤5° 时缓存复用。
- **范围：** robot motion + SAM3；成功时停在发现方向，失败时停在最后方向，不恢复初始 yaw。

### 4.28 `navigate_to_pose`

```python
navigate_to_pose(pose_2d)
```

- **Agent 可见说明：** “Navigate toward a requested world-frame (x, y, yaw) using five candidates: the requested goal followed by poses 10 cm left, right, back, and forward in its local frame. Each candidate route is checked once before execution by sweeping the selected current Lift2 body/full footprint over the furniture/appliance/wall obstacle grid, including articulated doors/drawers. Free manipulation props are excluded from both occupancy and robot footprint in every grasp state. Execution monitors bilateral contact; loss stops motion, refreshes state and returns PAYLOAD_CONTACT_LOST without another candidate. It performs no online collision replanning. Read the explicit success field, not bool(result). success=True only when the requested goal is reached within its tolerances. Grid/footprint checks are not full-3D or future collision guarantees. A reached nearby pose returns success=False and alternative_candidate_reached=True; inspect candidate_number, selected_candidate_pose, requested_goal_reached, movement_performed, and candidate_attempts, then let the calling agent decide what to do next.”
- **输入：** world `(x,y,yaw)`，或 `get_room_navigation_route` 返回的成功 dict。
- **输出：** 结构化 dict，核心字段为 `success`, `candidate_number` (1..5),
  `candidate_count`, `selected_candidate_pose`, `requested_goal_reached`,
  `alternative_candidate_reached`, `movement_performed`, `zero_motion_fallback`,
  `final_pose`, `candidate_attempts`，以及规划/调试信息。
- **内部逻辑：** 候选顺序是原目标、goal-local 左/右/后/前各 10 cm。每个候选在运动前用
  当前 footprint 对完整 USD-derived 2 cm occupancy route 做一次 SE(2) 规划与连续 swept
  validation；执行中没有在线重规划。若已经开始物理移动后执行失败，不再尝试其余 fallback，
  避免在漂移状态复用旧假设。由 docking/room route 紧接调用时会复用 body footprint 和
  prepared plan；普通调用默认使用当前完整 planar footprint。
- **成功语义：** 只有原目标到达才 `success=True`。到达 nearby candidate 是明确的
  `success=False, alternative_candidate_reached=True`，Agent 自己决定下一步；不会把途径点或
  原地不动误报为目标成功。
- **范围：** robot motion；能执行 room route，但绝不是 teleport。

### 4.29 `save_current_observation`

```python
save_current_observation(name: 'str') -> 'None'
```

- **Agent 可见说明：** “Save the active head RGB observation as public evidence. In full mode an external view is also saved for the operator only; it is not a public robot observation. Returns None.”
- **输入/输出：** artifact 名称（会清洗非法字符）；返回 `None`。
- **内部逻辑：** 保存 `observations/<name>_rgb.png`；full 模式若可用，再保存
  `<name>_external_rgb.png`，并写 artifact trace。
- **范围：** 只写当前 run output，不启动动作或录像。

### 4.30 `write_video`

```python
write_video(name: 'str') -> 'None'
```

- **Agent 可见说明：** “Write available previously recorded RGB frames for streams enabled by the evaluation mode; this does not start a new recording. Ego and wrist videos are public; shoulder RGB and external views are operator-only. A saved video does not imply complete episode coverage.”
- **输入/输出：** 文件名 stem；返回 `None`。
- **内部逻辑：** 把 runtime **此前已经采集**的 frame buffers 用 H.264、30 fps 写成 MP4。
  fast/diagnostic 通常写 ego、left/right wrist；full 还可写 rgb 和 external_ego。没有帧的 stream
  被跳过，调用后 buffer 不清空。
- **范围：** artifact Tool；它不自行开始 capture，也不保证写出的播放 fps 等于实际采样频率。

## 5. Agent 可调用边界

允许：

- 当前 task `agent_tools` 选中的直接全局函数；
- 生成程序中正常导入的已安装 Python 库；
- ASPIRE executor 提供的 `INPUTS`, `obs`, `RESULT`。

禁止或不可达：

- `_backend`, `env`, `APIS`, `low_level_env`、Isaac/RoboLab scene object、直接 action/
  joint API；
- task success predicate、USD ground truth、instance privileged metadata；
- SAM3、Molmo、Contact-GraspNet 的 service client 或 HTTP endpoint；
- 未被任务选择的 Tool、原 ASPIRE 的 Franka/R1Pro/LIBERO/BEHAVIOR API；
- episode 终止后的任何 robot-motion Tool。

`BoundToolPool` 不是完整 OS 安全沙箱：它保证项目 Tool 的选择、签名和生命周期 fail-closed，
但普通 Python import 能力仍由上层 code executor/sandbox policy 决定。

## 6. 实现来源与一致性检查

权威实现链：

1. `robolab/agent_tools/tools/*.py`：公开签名、Agent summary、依赖与副作用。
2. `robolab/agent_tools/registry.py`：不可变 catalogue、白名单绑定、生命周期与 trace。
3. `robolab/eval/tool_session.py`：服务/规划器按需启动与 episode manifest。
4. `robolab/core/capabilities/lift2.py`：Tool 组合逻辑。
5. `robolab/core/runtime/lift2.py`、`isaac_lift2.py`：Isaac 执行、导航、相机、接触和 retention。
6. `robolab/core/motion/*.py` 与 `configs/agent_tools/lift2_curobo.yaml`：IK/CuRobo/轨迹细节。
7. 各 task 文件的 `agent_tools`：最终 Agent 可见范围。

静态 `configs/agent_tools/contracts/lift2_tool_contract.json` 是运行 provenance/conformance 输入，
不是第二份人类 API 文档。运行时 `agent_tool_manifest.json` 会同时保存选中 ToolSpec、schema hash、
实现 hash、服务模型 revision 和该 contract 的 hash，从而使实际实验可追溯。
