# Lift2 公开工具手册

本页对应 `2026-12-19-lift2-motion-v7`。先看第 2 节的坐标和关节表，再按第 3 节查工具。第 4 节逐项列出签名、输入输出、实现、限制和 Agent 可见的英文说明。第 5 节给出调用示例和仿真复测范围。

## 1. 可用工具与迁移

[工具注册表](../../robolab/agent_tools/registry.py)提供 29 个接口，34 项正式任务通过各自的 `agent_tools` 白名单绑定。运行中以任务清单和当前会话为准。策略只通过公开接口执行，回合结束后绑定失效。ASPIRE 的 `inputs/api-reference.md` 和 `inputs/workspace-manifest.json` 是自动生成的快照。维护接口时同步更新 [ToolSpec](../../robolab/agent_tools/tools/)、[行为契约](../../configs/agent_tools/contracts/lift2_tool_contract.json)、三种策略的工具清单和本页。历史实验快照保持原样。

- 移除 `get_current_eef_pose` 和 `check_object_in_hand`。新增 `check_navigation_reachability`。已有代码应检查函数名、坐标来源和返回值。旧世界目标数组与新接口形状相同，程序无法根据数值自动识别坐标系。
- 所有运动指令直接返回布尔值。`True` 代表该工具的到位或执行条件成立，`False` 代表未完成。参数非法、求解器或系统异常保留错误原因并抛出。抓取和导航的阶段记录保留在工具跟踪中。调用方不再读取 `result["success"]`。
- 持物状态曾表示由指间接触推断的抓持、丢失和物体身份。公开工具不采集力、接触点或持物标签，也不根据掉落中断导航。Agent 可比较闭合前后指关节位置，再获取新图像。空闭、夹住目标、卡住其他物体和滑落都可能出现，单次开度无法证明物体身份或持续持有。
- 评测独立按[任务稳定状态](../benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#geometry-rules)打分。工具返回的执行结果不会替代终态检查。

## 2. 坐标、机器人和执行规则

### 2.1 坐标

位置、距离用米，角度用弧度。底盘坐标系以调用时的机器人为基准，X 向前，Y 向左，Z 向上，正偏航向左。`arm=0` 为左，`arm=1` 为右。

- **EEF 是法兰盘**。左、右法兰对应 `left_link16`、`right_link26`。`get_robot_relative_eef_pose` 默认返回法兰位姿。
- **TCP 是夹爪中心**。左右分别对应 `left_gripper_center` 和 `right_gripper_center`。在当前 URDF 中，TCP 相对法兰沿局部 X 轴前移 0.145 m，旋转相同。`p_tcp = p_eef + R_eef @ [0.145, 0, 0]`，不能直接给底盘坐标 X 加 0.145。局部 X 为接近方向，Y 为开合轴。
- `get_robot_relative_eef_pose(arm=0, reference="tcp")` 返回 TCP。`sample_grasp_pose`、`grasp_object`、`solve_ik`、`move_hand`、`lift_arm` 使用 TCP。旧代码若将默认查询结果当作夹爪中心，必须显式指定 `reference="tcp"`。不需要再自行加偏移。

| 数据 | 参考系 | 表示 |
|---|---|---|
| 法兰或 TCP 位姿、抓取候选、手臂目标 | 当前底盘 | `(XYZ, XYZW)` |
| 物体包围盒和 IK 输入 | 当前底盘 | `XYZ` 和 `WXYZ` |
| 支撑面、分割点云 | 当前底盘 | `N×3` |
| 停靠结果、两种导航的动作目标 | 当前底盘 | `(x,y,yaw)` 或三个分量 |
| 底盘定位、地图检查、地图路线 | 世界 | 定位用 `XYZ, XYZW, yaw`，地图用 `(x,y,yaw)` |

世界平移目标等于底盘位置加底盘旋转乘局部平移，世界偏航等于当前偏航加局部偏航后归一化。地图检查是唯一直接接收世界目标的公开查询。机器人移动后重新观测、重算候选，不能直接复用旧底盘下的点云。地图执行返回的世界记录仅用于检查。

### 2.2 关节和驱动

按 [ARX 官方 LIFT2 模型](https://github.com/ARXroboticsX/ARX_Model/tree/a45e8dbb4b1844ae7aef62d16182e5f1724da6d3/LIFT2) 的 `lift2.7z` 核对 [项目 URDF](../../assets/robots/ARX-lift2/urdf/lift2.urdf)。模型压缩包 SHA-256 为 `087d769b72d52ea56caacee18c2dbc4dd9c0afdb2871f7d67bd37ed30cc50d5b`。20 个运动关节按名字匹配类型、轴向、上下限、速度和力矩或推力。数组采用项目的 Python 零起始顺序，运行时按名称重排。官方 URDF 将左指列在右臂之前，不能将 XML 顺序、仿真内部顺序或实体机通信包顺序直接当成这个数组。规划用平面虚拟关节不占读数位置。

| 索引 | 名称 | 官方模型范围 | 模型速度上限 | 模型出力上限 |
|---|---|---|---|---|
| 0–2 | joint1, joint2, joint3 | 连续轮角 | 27 rad/s | 17 N·m |
| 3 | joint4 | 0 至 0.46 m | 0.15 m/s | 400 N |
| 4 / 10 | left_joint11 / right_joint21 | −2.094 至 3.1416 rad | 5.5 rad/s | 27 N·m |
| 5 / 11 | left_joint12 / right_joint22 | 0 至 3.665 rad | 5.5 rad/s | 27 N·m |
| 6 / 12 | left_joint13 / right_joint23 | 0 至 3.24 rad | 5.5 rad/s | 27 N·m |
| 7 / 13 | left_joint14 / right_joint24 | ±1.671 rad | 20 rad/s | 7 N·m |
| 8 / 14 | left_joint15 / right_joint25 | ±1.671 rad | 20 rad/s | 7 N·m |
| 9 / 15 | left_joint16 / right_joint26 | ±2.094 rad | 20 rad/s | 7 N·m |
| 16–17 / 18–19 | left_joint17、18 / right_joint27、28 | 每指 0 至 0.044 m | 0.053 m/s | 300 N |

[仿真控制器](../../robolab/robots/lift2.py)将腕部速度限制在 6 rad/s。每指限速 0.05 m/s，限力 100 N，刚度 2300 N/m，阻尼 100 N·s/m。单指质量分别为 0.08924 和 0.089402 kg。指垫静摩擦 1.5、动摩擦 1.2，组合方式为 max。300 N 是模型中的上限。控制参数为本项目的仿真设定，未用实机标定。保留项目指垫几何和 USD 底盘质量 80 kg，官方 base_link 为 21.045 kg，不能据此推算实机动态响应。

CuRobo 按机器人自碰撞和关节限制检查规划路径。手臂规划不加载桌面、目标、其他环境几何或假设的持物模型。底盘地图导航使用家具、墙壁和关节部件占据栅格。局部轮式微调和直接关节指令没有地图规划。PhysX 仍计算真实碰撞和摩擦，不使用吸附或绑定。

### 2.3 参数和返回值

按 29 个注册签名核对。图像、提示或遮罩提供感知来源，手臂和目标确定动作，范围、容差、步数、抓取深度与规划权限改变计算或执行。保存类的名称决定文件路径。删除抓取标签、表面类型标签和尺寸开关。房间、路线、间隙查询直接返回数据，路线不可达时读 `failure_code`，无须额外布尔字段。地图可达性返回 False 是有效查询结果。视觉搜索返回 True 只表示检测到候选。

### 2.4 证据和时间

CAP-X 主要使用返回值、程序输出和回合图像差分。ASPIRE 和 Ours 在开发阶段使用[按工具选择的证据](../../robolab/agent_tools/evidence_profiles.py)。工具可生成的文件与每轮模型实际收到的图像分开管理。`record_video` 控制长录像，公开观测和关键帧独立。关闭录像不会由 `write_video` 补拍。调试模式和人工查看的外部视角不扩展 Agent 的观测权限。

时间参数区分仿真秒、控制步和墙钟时间。夹爪 2 秒是仿真时间。运动求解、执行器、任务总时间各有预算，超时或回合中断可能使工具提前结束。规划失败后应读取错误并重新观测，已执行的物理动作不会回滚。

## 3. Tool 总览

| 工具 | 功能 |
|---|---|
| `get_env_observation` | 读取头部或左右腕部 RGB-D，可附带内外参 |
| `segment_sam3_text_prompt` | 按文字分割 |
| `segment_sam3_point_prompt` | 按像素点分割 |
| `point_prompt_molmo` | 按文字估计像素点 |
| `get_sam3_mask` | 统计最高分遮罩面积 |
| `get_object_pose` | 从图像计算底盘系包围盒和点云 |
| `sample_grasp_pose` | 生成底盘系预抓取和抓取候选 |
| `get_current_joint_positions` | 按名称读取 20 维关节位置 |
| `get_robot_relative_eef_pose` | 读取底盘系法兰或夹爪中心 |
| `get_robot_position` | 读取底盘世界定位 |
| `get_room_context` | 查询房间、地图和固定目的地 |
| `get_room_navigation_route` | 规划到房间内的固定点 |
| `check_navigation_reachability` | 检查世界目标能否到达 |
| `get_navigation_pose` | 从两组点云选择可达停靠点 |
| `measure_surface_clearance` | 估算底盘到表面的间隙 |
| `navigate_relative` | 根据轮子里程执行微调 |
| `navigate_to_pose` | 将底盘目标转到地图后执行 |
| `find_object_base_rotate` | 转动底盘查找物体 |
| `solve_ik` | 计算 20 维 IK 目标 |
| `move_to_joint_positions` | 执行升降台及双臂关节目标 |
| `goto_home_joint_position` | 单臂回到配置的初始关节角 |
| `move_hand` | 规划到指定底盘系 TCP |
| `move_lift` | 设置共享升降台的绝对高度 |
| `lift_arm` | 单臂沿底盘 Z 轴抬升 |
| `open_gripper` | 完全张开并保持 |
| `close_gripper` | 持续闭合，位置稳定即可结束等待 |
| `grasp_object` | 执行 TCP 抓取动作序列，返回是否全部执行完成 |
| `save_current_observation` | 保存当前头部 RGB |
| `write_video` | 导出已有录像 |

## 4. 逐项说明

每节代码块展示公开调用方式，星号后的参数必须按名称传入。中文说明下方是注册表生成的 Agent 英文原文。每个工具按用途和场景（Use）、必填输入（Required）、可选输入及默认值（Optional）、输出和失败条件（Output）、执行流程（Steps）分条列出。Required 中的 Choose one 表示选择一个输入来源，不能因两个参数在 Python 中都默认为 None 就一起省略。

[ToolDescription](../../robolab/agent_tools/contracts.py) 按实际签名生成参数列表，注册时检查说明是否漏写或多写了参数。[各工具的定义](../../robolab/agent_tools/tools/)提供语义、格式和约束。渲染结果写入 `ToolSpec.summary`，同步用于绑定函数的 `__doc__` 和工具清单。

- CAP-X 和 ASPIRE 的 Python 适配器按任务白名单拼接签名和原文。预检使用同一个渲染函数。
- ASPIRE 的工作区在工具说明哈希变化时刷新 API 参考，补充坐标、约束、字段和源码位置。
- Ours 将公开工具原文写入工具池快照和阶段输入。在提供工具目录的阶段，初始提示逐项显示完整说明，按别名查询也能读到同一份说明。生成工具的摘要规则独立保留。

### 4.1 `get_env_observation`

```python
get_env_observation(camera='head_camera', *, include_calibration=False)
```

默认返回头部 `(rgb, depth)`。三路均为 `uint8[120,160,3]` 的 RGB 和 `float32[120,160]` 的深度。深度为相机光轴方向的 Z 值，单位米。若有有限值，正无穷会被替换成本帧最大有限深度，远端像素可能对应背景。按需设置 `include_calibration=True`，返回 `(rgb, depth, K, T_base_camera)`。

- `head_camera` 安装在升降台 body4 上，随 joint4 升降。
- `left_wrist_camera` 安装在左法兰 left_link16 上，随升降台和左臂变化。
- `right_wrist_camera` 安装在右法兰 right_link26 上，随升降台和右臂变化。

三路实测内参均为 `fx = fy ≈ 83.333` 像素，主点为 `(80, 60)`。下方英文说明列出安装变换的前三行，末行为 `[0, 0, 0, 1]`。运行时直接使用返回的 4×4 外参，它把相机光学系（右、下、前）变换到底盘系（前、左、上），已经包含实时关节位姿。腕部无需再乘法兰或 TCP 偏移。相机随机器人运动后需重新取帧。

```python
import numpy as np

rgb, depth = get_env_observation()  # 保留旧调用
views = {
    name: get_env_observation(name, include_calibration=True)
    for name in ("head_camera", "left_wrist_camera", "right_wrist_camera")
}
rgb, depth, K, T = views["right_wrist_camera"]
u, v = 80, 60
z = depth[v, u]
if np.isfinite(z) and z > 0:
    p_camera = z * np.linalg.solve(K, [u, v, 1])
    p_base = T[:3, :3] @ p_camera + T[:3, 3]
```

连续读取三路时不要插入动作。同一仿真步复用渲染，单路调用只请求所选相机。腕部图像可以传给文字或点分割工具。现有 `get_object_pose` 和 `sample_grasp_pose` 仍只使用头部深度，不能传入腕部遮罩。

- **Use** Inspect the scene from the head or check fingers and nearby objects from either wrist.
- **Required** None.
- **Optional**
  - `camera='head_camera'` Choose 'head_camera', 'left_wrist_camera' or 'right_wrist_camera'.
  - `include_calibration=False` True appends the matching intrinsics and camera-to-base transform.
- **Output** (rgb, depth) or (rgb, depth, K, T_base_camera). RGB is uint8 (120, 160, 3). Depth is float32 (120, 160) optical Z in metres. K is 3x3 in pixels. T_base_camera is 4x4 with translation in metres. Unknown cameras raise ValueError.
  - All three cameras at 160x120 have fx = fy ≈ 83.333 px and (cx, cy) = (80, 60).
  - Head optical frame to base uses q = joint4 in metres and approximate [R | t] `[[0,-0.7431,0.6691,0.244118],[-1,0,0,0.001007],[0,-0.6691,-0.7431,0.82+q]]`.
  - Each wrist optical frame maps to its EEF flange with approximate [R | t] `[[0,-0.7441,0.6681,0.0835],[-1,0,0,0],[0,-0.6681,-0.7441,0.0685]]`. The returned T_base_camera already includes the live flange pose.
- **Steps** Read one aligned RGB-D frame. Positive infinity is clipped to the largest finite depth when available. For pixel (u, v), use finite positive z = depth[v, u] and p = z * np.linalg.solve(K, [u, v, 1]) in optical axes (+X right, +Y down, +Z forward). Base XYZ = T_base_camera[:3, :3] @ p + T_base_camera[:3, 3]. Refresh after motion. Only head masks work with get_object_pose and sample_grasp_pose.

### 4.2 `segment_sam3_text_prompt`

```python
segment_sam3_text_prompt(rgb, text_prompt)
```

给定 RGB 数组和文字，调用 SAM3，返回候选字典列表。检查列表非空，再按 `score` 选择 `mask`。同类物体可能有多个候选。服务异常直接上报。

- **Use** Locate candidate regions by description when you have an RGB image.
- **Required**
  - `rgb` RGB image, uint8 array (H, W, 3).
  - `text_prompt` String naming the target or describing its appearance.
- **Optional** None.
- **Output** List of candidate dicts, possibly empty. Keys are mask (boolean H by W), score (number), box (pixel coordinates) and label (prompt). Multiple instances can match.
- **Steps** Run SAM3 on the supplied image and text. Return the candidates without choosing an identity.

### 4.3 `segment_sam3_point_prompt`

```python
segment_sam3_point_prompt(rgb, point_coords)
```

给定 RGB 和图像上的 `(x,y)` 像素点，横坐标在前。返回 SAM3 遮罩与分数列表。可用该方式消除同名物体歧义，选定的遮罩可直接用于几何和抓取。

- **Use** Isolate a visible region by pixel when text could match several objects.
- **Required**
  - `rgb` RGB image, uint8 array (H, W, 3).
  - `point_coords` One (x, y) pixel in rgb, column then row from the top left. Use pixel units.
- **Optional** None.
- **Output** List of candidate dicts with a binary mask (H, W) and numeric score. Check for an empty list.
- **Steps** Prompt SAM3 with the supplied image and point. Return its mask proposals in the image grid.

### 4.4 `point_prompt_molmo`

```python
point_prompt_molmo(image, text_prompt)
```

输入图像和描述，输出按描述索引的像素坐标映射。检查坐标是否缺失或越界。需要三维位置时先用图像点分割，再结合深度。

- **Use** Estimate a pixel for a described target before point-based segmentation.
- **Required**
  - `image` RGB image, uint8 array (H, W, 3).
  - `text_prompt` String describing one target.
- **Optional** None.
- **Output** Dict keyed by the prompt with (x, y) pixel coordinates. Check for missing values, None and image bounds before reuse.
- **Steps** Convert the image to a PIL image and query Molmo. The point is a visual estimate in that image.

### 4.5 `get_sam3_mask`

```python
get_sam3_mask(object_name)
```

按名称在当前头图做文字分割，返回最高分遮罩的像素数。无检测时抛出 ValueError。需要遮罩数组时使用分割工具。

- **Use** Measure apparent target area in the current view when only the pixel count is needed.
- **Required**
  - `object_name` Text describing the target.
- **Optional** None.
- **Output** NumPy integer counting foreground pixels. No detections raise ValueError. Use a segmentation tool for mask arrays.
- **Steps** Read head RGB, run SAM3 text segmentation, select the highest score and sum the binary mask.

### 4.6 `get_object_pose`

```python
get_object_pose(object_name=None, *, min_score=None, mask=None)
```

输入 `object_name` 做文字分割，或只传与当前头图同大小的二值 `mask`。文字阈值默认 0.1，范围 0.05 至 0.50，显式遮罩省略 `min_score`。用内参和深度反投影，转换到底盘系，滤除离群点并拟合 OBB。返回 `(中心 XYZ, WXYZ, 尺寸, 点云, OBB)`。成功时始终提供尺寸，删除 `return_bbox_extent`。低分返回五个 None，无检测或无效几何会抛错。几何只涵盖可见表面。

- **Use** Estimate visible 3D geometry for docking or manipulation from the current head RGB-D frame.
- **Required** Choose one.
  - `object_name` Nonempty text describing the target in the current head image.
  - `mask` Binary array (120, 160) aligned to the current head image. Omit object_name and min_score.
- **Optional**
  - `min_score=None` Text only. None uses 0.1. Allowed range 0.05 to 0.50.
- **Output** Tuple (center XYZ, quaternion WXYZ, extent XYZ, points (N, 3), oriented box) in the current base, metres. Low text score returns five None values. No detection raises ValueError. Insufficient valid points raise RuntimeError.
- **Steps** Select the top text mask or use the supplied mask. Back-project depth, transform to base, filter outliers and fit a box to the visible surface.

### 4.7 `sample_grasp_pose`

```python
sample_grasp_pose(object_name=None, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0, *, arm=0, allow_lift=True, min_score=0.1, mask=None)
```

输入物体描述或当前帧遮罩，调用 Contact-GraspNet，并补充可见 OBB 的几何候选。模型名中的 Contact 指视觉抓取预测。候选按索引成对返回 `(pregrasps, grasps)`，每项为 `(XYZ, XYZW)`。低分或候选全部淘汰可返回 `(None, None)`，无检测或服务故障会抛错。只筛选预抓取 IK，接近、抬升和夹持仍需执行后确认。

同一 episode 内，最近一次输入的深度、相机内参和分割遮罩完全一致时可复用原始视觉预测。每次仍会按照当前机器人状态重新筛选预抓取位姿。允许升降的候选使用独立的 cuRobo 自碰撞 IK 求解器，每批最多 8 个，按原顺序选择。单个候选或固定升降时沿用单目标求解。批量求解与逐个求解可能选出不同的数值解。

- `arm` 和 `allow_lift` 应匹配计划使用的手臂及升降台权限。
- `pregrasp_distance_m` 在 0.03 至 0.18 之间，默认 0.06。狭窄处缩短，空间允许时可拉开。
- `grasp_depth_adjustment_m` 在 −0.02 至 0.04 之间，正值沿 TCP 的 X 轴加深，负值回退。碰撞指垫沿 X 的几何中点在 TCP 后方约 10.43 mm。若闭合后物体仍留在支撑面，重新观察后可尝试增加少量深度。倾斜或向下抓取会同时降低 TCP 高度，需检查桌面间隙。直接执行的 grasp_object 不会擅自修改目标。
- `graspnet_top_k` 为 1 至 5，默认 3。只限制学习模型部分，几何补充可使总数更多。
- 文字 `min_score` 为 0.05 至 0.50。指定 `mask` 时保持默认阈值，跳过文字分割。

- **Use** Propose paired gripper-center (TCP) poses before executing a grasp. No motion.
- **Required** Choose one.
  - `object_name` Nonempty text describing the target in the current head image.
  - `mask` Binary array (120, 160) aligned to the current head image. Omit object_name and min_score.
- **Optional**
  - `pregrasp_distance_m=0.06` Retreat 0.03 to 0.18 m along TCP −X from grasp to pregrasp.
  - `graspnet_top_k=3` Integer 1 to 5 limiting learned proposals only. Geometry can add more.
  - `grasp_depth_adjustment_m=0.0` Shift along TCP +X by −0.02 to +0.04 m. Positive goes deeper. Check support clearance.
  - `arm=0` 0 for left or 1 for right.
  - `allow_lift=True` Allow the shared lift during pregrasp IK screening.
  - `min_score=0.1` Text score threshold from 0.05 to 0.50. Leave at default with mask.
- **Output** Tuple (pregrasps, grasps) of aligned lists. Pair entries at the same index. Each pose is (XYZ metres, XYZW quaternion) in the current base. Low score or no feasible candidates return (None, None). No text detection raises ValueError.
- **Steps** Segment or use mask, combine Contact-GraspNet with box-based poses and screen pregrasp IK. Approach, lift and retention remain unverified.

### 4.8 `get_current_joint_positions`

```python
get_current_joint_positions()
```

返回第 2 节顺序的实测数组。轮子和手臂为弧度，升降台和手指为米。`q[16:18]` 和 `q[18:20]` 分别对应左、右指，0 表示闭合端，0.044 表示张开端。手指行程之和仅供比较开合变化。

- **Use** Read measured joints before editing a target or comparing finger travel.
- **Required** None.
- **Optional** None.
- **Output** NumPy vector (20,). Wheels joint1–3 [0:3] rad, lift joint4 [3] m, left_joint11–16 [4:10] and right_joint21–26 [10:16] rad, left_joint17–18 [16:18] and right_joint27–28 [18:20] m per finger (0 closed, 0.044 open).
- **Steps** Read joint positions and reorder by name. Finger travel alone cannot confirm holding.

### 4.9 `get_robot_relative_eef_pose`

```python
get_robot_relative_eef_pose(arm=0, *, reference='eef')
```

默认查询法兰。给 `move_hand` 或 `solve_ik` 提供目标时，传 `reference="tcp"` 取得夹爪中心。两种查询均返回底盘系 `(XYZ, XYZW)`。传给 `solve_ik` 前将四元数重排成 WXYZ。

- **Use** Read the wrist flange (EEF) or gripper center (TCP) before defining an arm target.
- **Required** None.
- **Optional**
  - `arm=0` 0 for left or 1 for right.
  - `reference='eef'` 'eef' selects the flange. Use 'tcp' for move_hand, grasp_object and solve_ik.
- **Output** Tuple (XYZ metres, XYZW quaternion) in the current base. Reorder to WXYZ for solve_ik.
- **Steps** Read the selected frame relative to the base. TCP is 0.145 m along flange-local +X with the same rotation.

### 4.10 `get_robot_position`

```python
get_robot_position()
```

返回 `(世界 XYZ, XYZW, yaw)`，偏航为标量数组。平面地图使用前两个位置分量和 `float(yaw)`。坐标转换时应使用同一时刻的定位。

- **Use** Localize the base for world map queries or check actual motion.
- **Required** None.
- **Optional** None.
- **Output** Tuple (world XYZ metres, XYZW quaternion, yaw as a scalar array in radians). Map pose is (XYZ[0], XYZ[1], float(yaw)).
- **Steps** Read the base world transform and reorder the quaternion. It rotates base vectors into world axes. Yaw measures base +X about world +Z from world +X.

### 4.11 `get_room_context`

```python
get_room_context()
```

返回当前房间、底盘世界定位、栅格原点和分辨率、地图图像以及 `destinations_world_xyyaw`。以嵌套的房间名和点名查找固定位置。地图分辨率 0.02 m，移动关节部件会更新，未登记的障碍仍可能影响执行。

- **Use** Identify the current room and look up named navigation destinations without moving.
- **Required** None.
- **Optional** None.
- **Output** Dict with current_room (possibly None), rooms, base_pose_world_xyyaw, destinations_world_xyyaw[room][point], map_image path and grid metadata. Poses use world metres and radians. For navigation, request a route by name first.
- **Steps** Classify base XY, load room points and render the 2 cm navigation grid with the robot and destinations marked.

### 4.12 `get_room_navigation_route`

```python
get_room_navigation_route(destination)
```

输入 `room.point` 或房间名，后者使用过渡点。只规划，成功时含 `goal_pose_base_xyyaw`、世界目标和路径、路径长度及路线图。失败检查 `failure_code`。确认含 `goal_pose_base_xyyaw` 再把路线字典交给 `navigate_to_pose`，底盘移动后需要重新请求。

- **Use** Plan a room transfer or observation route without moving.
- **Required**
  - `destination` String 'room.point' from get_room_context or just 'room' for its transfer point.
- **Optional** None.
- **Output** Dict with goal_pose_base_xyyaw, goal_pose_world_xyyaw, waypoints_world_xyyaw, path_length_m and route_image, or failure_code on failure. Poses use metres and radians. Pass the successful dict to navigate_to_pose before moving.
- **Steps** Resolve the destination, check the chassis and torso footprint, plan on the grid and convert the goal to the current base.

### 4.13 `check_navigation_reachability`

```python
check_navigation_reachability(pose_world, *, footprint_scope='body')
```

输入世界 `(x,y,yaw)`。先检查目标轮廓占据，再用与导航相同的 SE(2) 地图规划器检查从当前位置到目标是否有路。返回 bool，不移动机器人。默认 `body` 只投影底盘和躯干，`full` 包含手臂与夹爪。无效数值和未知范围会抛错。成功检查的目标可供随后的导航复用。

- **Use** Check whether the current base can reach a map goal without moving.
- **Required**
  - `pose_world` World (x, y, yaw) in metres and radians, all finite.
- **Optional**
  - `footprint_scope='body'` 'body' projects chassis and torso. 'full' also includes arms and grippers.
- **Output** Bool. True if the planner finds a route, False otherwise. Invalid poses or scopes raise ValueError.
- **Steps** Check the goal and plan on the navigation grid. A matching navigation request can reuse the checked footprint.

### 4.14 `get_navigation_pose`

```python
get_navigation_pose(P_table, P_object, *, min_distance_m=0.28, max_distance_m=0.8)
```

输入同一底盘坐标系的支撑面和物体点云，分别取 `get_object_pose` 返回值的第 4 项。支撑面至少三个不共线的 XY 点，物体至少一个点。先沿支撑面凸包寻找停靠点，必要时绕目标径向搜索。用底盘定位将候选转为世界目标并调用 `check_navigation_reachability`。返回可达的局部 `(x,y,yaw)`，无解会抛错。默认距离 0.28 至 0.80 m，允许 `0 < min_distance_m <= max_distance_m <= 1.5`，按底盘原点至物体 XY 中位数计量。

同一仿真步、起点和机器人轮廓下，候选共享地图连通区域、各个朝向的碰撞图及旋转扫掠结果。连通性预筛只能排除不可达点。返回前仍检查实际路径和连续扫掠。仿真推进或轮廓变化后重新建立查询缓存。

- **Use** Choose a reachable docking pose facing an object on a visible support. No motion.
- **Required**
  - `P_table` Support cloud with at least three noncollinear XY points.
  - `P_object` Target cloud with at least one point. Both clouds must be finite (N, 3) in the same current base, metres, e.g. get_object_pose(...)[3].
- **Optional**
  - `min_distance_m=0.28` Minimum base-origin distance to the target XY median, positive.
  - `max_distance_m=0.8` Maximum distance, at least min_distance_m and at most 1.5 m.
- **Output** Current-base (x, y, yaw) in metres and radians for immediate use with navigate_to_pose. Raises if no candidate qualifies.
- **Steps** Search outward from the support hull, then radially if needed. Transform candidates to world and check map reachability with the body footprint.

### 4.15 `measure_surface_clearance`

```python
measure_surface_clearance(P_surface)
```

输入当前底盘系点云。对 XY 凸包最近边计算原点距离，减去该方向的底盘和躯干投影长度。`body_clearance_m` 为有符号间隙，另返边界、法向和建议前进方向。手臂及夹爪不参与。退化点云或原点位于投影内部会抛错。删除了只用于回显的 `surface_kind`。

- **Use** Estimate chassis and torso clearance before approaching a surface. No motion.
- **Required**
  - `P_surface` Current-base point cloud (N, 3) in metres with at least three finite noncollinear XY points.
- **Optional** None.
- **Output** Dict with signed body_clearance_m, surface_boundary_point_base_xy and recommended_forward_direction_base_xy. Negative clearance indicates projected overlap. Degenerate hulls or a base origin on or inside the hull raise ValueError.
- **Steps** Find the nearest XY hull boundary and subtract body extent in that direction. Arms and grippers are excluded.

### 4.16 `navigate_relative`

```python
navigate_relative(forward_m=0.0, lateral_m=0.0, delta_yaw=0.0, *, final_xy_tolerance=0.01, final_yaw_tolerance=0.052)
```

给定前进、向左和偏航三个分量。平移和带符号的旋转没有单次幅度上限，超过一圈时保留完整转角。用轮关节角增量估计局部位姿，按剩余误差调速并停车。无世界定位、地图避障或备选点。轮式里程计满足容差返回 True。XY 容差 2 至 10 mm，角度容差 0.25° 至 3°，输入用弧度，默认 0.052 rad（约 2.98°）。速度上限和回合预算仍生效，打滑会使里程计和实际运动产生偏差。

- **Use** Move by a local displacement or signed turn when the route is already clear. No map or obstacle checks.
- **Required** None.
- **Optional**
  - `forward_m=0.0` Metres along starting base +X (forward).
  - `lateral_m=0.0` Metres along starting base +Y (left).
  - `delta_yaw=0.0` Radians, positive left. Translation and turn have no magnitude cap. Full turns are preserved.
  - `final_xy_tolerance=0.01` Position tolerance from 0.002 to 0.01 m.
  - `final_yaw_tolerance=0.052` Yaw tolerance in radians corresponding to 0.25 to 3 degrees.
- **Output** Bool. True when wheel odometry reaches both tolerances, False otherwise. Slip can shift the actual endpoint.
- **Steps** Integrate wheel motion, adjust velocities from remaining error and stop. No world localization or alternate goals.

### 4.17 `navigate_to_pose`

```python
navigate_to_pose(pose_2d, *, fallback_offset_m=0.1)
```

传当前底盘系目标或刚生成的可达路线。先转到世界系，使用地图做 SE(2) 轮廓避障规划并跟踪路径。直接给定目标默认用完整轮廓，匹配最近成功检查或路线的目标按相同轮廓范围规划。`fallback_offset_m` 默认 0.10 m，设 0 关闭，最大 0.50 m。原目标规划失败后按目标朝向依次尝试左、右、后、前，开始运动后失败则停止。到达原目标容差内返回 True，位置 0.08 m、偏航 8°。到备选点仍超出原目标容差时返回 False，应用 `get_robot_position` 重新定位。

- **Use** Drive to a dock or room destination with map-based obstacle avoidance.
- **Required**
  - `pose_2d` Current-base (x, y, yaw) in metres and radians (+X forward, +Y left, positive yaw left), or a fresh successful get_room_navigation_route dict.
- **Optional**
  - `fallback_offset_m=0.1` Alternative goal offset from 0 to 0.50 m. Zero disables alternatives.
- **Output** Bool. True only within 0.08 m and 8 degrees of the original goal. False can follow partial motion or arrival at an alternative. Recheck base pose.
- **Steps** Convert to world, plan on the grid and track the path. Use full footprint by default or the matching checked scope. On planning failure try left, right, back, forward in goal axes. Stop retries on execution failure.

### 4.18 `find_object_base_rotate`

```python
find_object_base_rotate(object_name)
```

按相对起始朝向 0°、72°、144°、−144°、−72° 搜索，SAM3 分数超过 0.1 时停止。相同描述且位移在 0.03 m、转角在 5° 内可复用正负结果。若物体已移动，重新采图分割更可靠。

- **Use** Search beyond the current view by rotating the base. The final heading may change.
- **Required**
  - `object_name` Text describing what to look for.
- **Optional** None.
- **Output** Bool. True for a SAM3 score above 0.1, False for no qualifying detection. Neither verifies object identity or absence.
- **Steps** Reuse a matching result within 0.03 m and 5 degrees if cached. Otherwise check the current view and up to four more headings 72 degrees apart, stopping at the first match.

### 4.19 `solve_ik`

```python
solve_ik(position, quaternion_wxyz, arm=0, offset_translation=(0.0, 0.0, 0.0), include_lift=True)
```

给定底盘系位置和 WXYZ 四元数。`offset_translation` 是 TCP 局部偏移，目标取 `p − R @ offset`。从当前状态出发，按 URDF 限位求所选臂，`include_lift=False` 固定升降台。其余关节保留当前值。无解或输入无效会抛异常。只求解，不检查运动路径。

求解器从 URDF 预计算升降轴、手臂到 TCP 的运动学链，使用解析雅可比进行有界最小二乘优化。首先按各段长度之和和可用升降行程排除显然超出工作空间的目标。各初值的解均通过原始 URDF 正运动学复核，验收上限保持 3 cm 和 12°。任一初值达到 2 mm 和 2° 时可提前结束搜索，因此可能选择不同的关节分支。只复用目标变换、手臂、升降权限及所选臂和升降轴读数完全相同的解，返回时重新填入其余关节的实测值。

- **Use** Compute a joint target for the gripper center (TCP) without moving.
- **Required**
  - `position` TCP XYZ vector (3,) in the current base, metres.
  - `quaternion_wxyz` TCP unit quaternion (4,) in WXYZ order. Reorder XYZW pose readings first.
- **Optional**
  - `arm=0` 0 for left or 1 for right.
  - `offset_translation=(0.0, 0.0, 0.0)` TCP-local XYZ correction in metres. Target position is position − R @ offset_translation.
  - `include_lift=True` Allow joint4 to change. False keeps the platform fixed.
- **Output** NumPy vector (20,) in get_current_joint_positions order for move_to_joint_positions. Invalid or unreachable targets can raise.
- **Steps** Apply the offset, solve from measured joints under URDF limits and retain unaffected entries. No collision or path check.

### 4.20 `move_to_joint_positions`

```python
move_to_joint_positions(target_joint_positions, max_steps=20, settle_steps=10)
```

输入第 2 节的 20 维数组。运行时核验有限值、轮角、升降台和双臂范围。拒绝轮子变更，忽略手指目标，保持已有开合命令。直接执行关节目标并检查到位情况，返回 bool。`max_steps` 和 `settle_steps` 分别控制执行和收尾步数。运动前避免使用过期的轮角快照。

- **Use** Execute a joint target from IK or a fresh state vector directly, without path planning.
- **Required**
  - `target_joint_positions` Finite (20,) array in get_current_joint_positions order. Keep wheel angles [0:3] unchanged. Set lift [3] in metres and arms [4:16] in radians. Finger entries [16:20] are ignored.
- **Optional**
  - `max_steps=20` Positive integer control-step budget.
  - `settle_steps=10` Positive integer settling steps before final verification.
- **Output** Bool. True if lift and arms reach and settle within 0.005 m and 0.005 rad respectively, False otherwise. Invalid limits or wheel changes raise.
- **Steps** Validate the target, drive joint4 and both arms, then recheck measured errors. Preserve gripper commands.

### 4.21 `goto_home_joint_position`

```python
goto_home_joint_position(arm=0, max_steps=300, settle_steps=10)
```

按所选臂的六个关节名读取当前机器人配置的初始位置，检查限位，再执行关节运动。保留底盘、升降台、另一臂和夹爪命令。返回是否到位。回到的是配置姿态，六轴通常不会同时为零。

- **Use** Reset one arm to its configured home posture after a maneuver.
- **Required** None.
- **Optional**
  - `arm=0` 0 for left or 1 for right.
  - `max_steps=300` Positive integer control-step budget.
  - `settle_steps=10` Positive integer settling steps before final verification.
- **Output** Bool. True when the selected six joints settle within tolerance, False otherwise.
- **Steps** Load and validate that arm's initial joint values, drive directly and check errors. Keep the base, lift, other arm and gripper commands unchanged.

### 4.22 `move_hand`

```python
move_hand(target_pose, arm=0, allow_lift=True)
```

输入 `(XYZ, XYZW)`，内部转换至规划接口所需的坐标。`allow_lift=True` 可联动升降台，另一臂保持关节角。共享平台移动会改变另一臂的空间高度。`False` 固定平台。CuRobo 按限位和自碰撞检查，返回运动是否完成。

- **Use** Move one gripper center (TCP) to a specified pose for reaching or placing.
- **Required**
  - `target_pose` TCP pair (XYZ metres, XYZW unit quaternion) in the current base. For a measured start pose request reference='tcp'.
- **Optional**
  - `arm=0` 0 for left or 1 for right.
  - `allow_lift=True` Allow joint4 motion. False locks the shared platform. Lift motion also changes the other arm's height.
- **Output** Bool. True for completed motion, False for unsuccessful motion. Invalid targets or planner errors can raise.
- **Steps** Convert the target, plan with CuRobo, execute and settle. Keep base and opposite arm joints fixed. Check joint limits and self-collision only.

### 4.23 `move_lift`

```python
move_lift(target_position, max_steps=240)
```

输入 `target_position`，范围 0 至 0.46 m，对应 joint4 的绝对行程。两臂均随平台移动。默认最多 240 控制步，根据实测位置判定是否到位并返回 bool。越界抛异常。

- **Use** Set the absolute height of the shared platform to raise or lower both arms.
- **Required**
  - `target_position` Absolute joint4 travel from 0 to 0.46 m inclusive. This is independent of TCP or world Z.
- **Optional**
  - `max_steps=240` Positive integer control-step budget.
- **Output** Bool. True when measured joint4 reaches tolerance, False otherwise. Out-of-range targets raise ValueError.
- **Steps** Validate against platform limits, command joint4 and monitor measured travel until arrival or timeout.

### 4.24 `lift_arm`

```python
lift_arm(arm=0, height_m=0.1)
```

输入 `height_m`，默认 0.10 m。高度为 0 时直接成功，负值或非有限值会抛错。以当前 TCP 为起点，保持姿态，固定平台和另一臂，求选中手臂的 IK，再规划关节路径并检查末端误差。运动完成返回 True，无解可能抛异常。

- **Use** Raise one TCP vertically while keeping the shared platform fixed.
- **Required** None.
- **Optional**
  - `arm=0` 0 for left or 1 for right.
  - `height_m=0.1` Finite nonnegative vertical displacement in metres along base +Z. Zero skips motion.
- **Output** Bool. True for a completed lift or zero height, False if motion fails. Invalid height or unreachable IK can raise.
- **Steps** Read the current TCP, preserve orientation, solve selected-arm IK, plan the joint path with CuRobo and verify the TCP endpoint.

### 4.25 `open_gripper`

```python
open_gripper(arm=0)
```

每指目标 0.044 m，每 3 个控制步读取两指位置，最后一步也检查。两指各自距目标小于 0.5 mm 返回 True。张开受阻不会因静止而提前成功。超时或被中断返回 False，错误参数或运行异常带原因抛出。

- **Use** Open one gripper fully to prepare for grasping or release an object.
- **Required** None.
- **Optional**
  - `arm=0` 0 for left or 1 for right.
- **Output** Bool. True when both fingers are within 0.5 mm of full opening. Timeout or interruption returns False. Invalid arm or runtime errors raise.
- **Steps** Command 0.044 m per finger and sample travel every three control steps for up to 2 simulated seconds at default speed. Keep the target active until another command or reset.

### 4.26 `close_gripper`

```python
close_gripper(arm=0)
```

每指目标 0 m。达到 0.5 mm 内，或连续两次采样的两指行程之和变化都小于 0.25 mm 时返回 True。受阻也可能满足，无法用此确认目标。与张开共用按驱动限速计算的仿真预算 `max(2, 1.5 × 0.044 / 单指速度上限 + 0.4)` 秒。默认 0.05 m/s、15 Hz 下最多 30 步，慢速驱动自动延长。命令持续到再次发出开合命令或重置，后续动作不会把受阻位置改成新目标。超时或被中断返回 False，实际异常保留原因。

- **Use** Close one gripper and maintain the closing command during later motions.
- **Required** None.
- **Optional**
  - `arm=0` 0 for left or 1 for right.
- **Output** Bool. True when closed within 0.5 mm per finger or when travel stabilizes, even if blocked. Timeout or interruption returns False. This cannot verify a grasp.
- **Steps** Drive toward zero and sample every three control steps for up to 2 simulated seconds at default speed. Two successive changes below 0.25 mm in summed travel count as stable. Keep closing until commanded otherwise or reset.

### 4.27 `grasp_object`

```python
grasp_object(grasp_pose, *, arm=0, pregrasp_pose=None, lift_height_m=0.1, approach_offset=None, planning_scope='upper_body')
```

只要求提供一个底盘系夹爪中心 `grasp_pose=(XYZ, XYZW)`。其他参数按名称传入。旧调用改为 `grasp_object(grasp, pregrasp_pose=pre, arm=0)`。删除物体名称参数。按顺序调用张开工具、到预抓取位姿、到抓取位姿、调用闭合工具、按 `lift_height_m` 抬臂。没有额外夹爪步数、力检查或接触验证。

- 默认预抓取位置沿 TCP 负 X 退 0.06 m，朝向不变。可传显式 `pregrasp_pose`，或传 `approach_offset=(dx,dy,dz,roll,pitch,yaw)`，两者互斥。偏移使用底盘轴，位置直接相加，旋转为 `Rz(yaw) @ Ry(pitch) @ Rx(roll) @ R_grasp`。
- `planning_scope` 控制到预抓取点的规划。`arm` 固定平台，默认 `upper_body` 允许所选臂联动平台，`whole_body` 同时允许平面底盘、平台和双臂运动。全身模式首次调用才初始化额外规划器，不进行环境避障。底盘移动后会将原始目标重新投影到新底盘系。最后接近和抬升均固定平台以所选臂完成。
- `lift_height_m` 默认 0.10 m，0 跳过抬升。所请求的动作全部完成才返回 True。
- 某阶段返回 False 时立即停止。异常向上传递。各阶段名称、到位情况和耗时保留在诊断记录中。工具不确认抓到了物体。

- **Use** Execute one grasp sequence at a chosen gripper-center (TCP) pose.
- **Required**
  - `grasp_pose` Pair (XYZ metres, XYZW unit quaternion) in the current base at call time.
- **Optional**
  - `arm=0` 0 for left or 1 for right.
  - `pregrasp_pose=None` TCP pose in the same format. By default retreat 0.06 m along TCP −X with unchanged orientation.
  - `lift_height_m=0.1` Nonnegative post-grasp rise in metres. Zero skips it.
  - `approach_offset=None` Instead of pregrasp_pose, add (dx, dy, dz, roll, pitch, yaw) to the grasp in base axes, metres and radians. Rotation is Rz @ Ry @ Rx @ R_grasp.
  - `planning_scope='upper_body'` Pregrasp only. 'arm' fixes lift, 'upper_body' allows lift, 'whole_body' allows base, lift and both arms.
- **Output** Bool. True when every requested motion completes. False stops at the first failed motion. Invalid inputs and execution errors can raise. Verify pickup separately.
- **Steps** Open, plan to pregrasp, approach, close and optionally lift. CuRobo checks self-collision and limits only. Reproject after base motion. Approach and lift use fixed-platform arm IK.

### 4.28 `save_current_observation`

```python
save_current_observation(name)
```

输入文件名标识，保存 `<name>_rgb.png` 至公开输出目录，路径通过输出记录，返回 None。full 模式的外部视角仅供操作者查看。

- **Use** Save a still image of the current head view for later inspection.
- **Required**
  - `name` String filename stem. Use a distinct name for each snapshot.
- **Optional** None.
- **Output** None. The public image path is printed. No image array is returned.
- **Steps** Sanitize the stem and save head RGB as `observations/<name>_rgb.png`. Any external view is operator-only.

### 4.29 `write_video`

```python
write_video(name)
```

输入名称，按已有帧导出头部和双腕视频。缺失或空流跳过，外部视角单独存放。返回 None。视频未开启时可能没有可导出帧。

- **Use** Export previously recorded RGB frames for reviewing a motion.
- **Required**
  - `name` String identifying the video export.
- **Optional** None.
- **Output** None. Only available streams produce files. With recording disabled there may be no frames.
- **Steps** Write buffered frames for enabled cameras and skip empty streams. Head and wrist views are public. This call never starts recording.

## 5. 调用示例和验证范围

### 5.1 先停靠，再重新取候选

```python
table = get_object_pose("living room coffee table")
apple = get_object_pose("apple")
if table[3] is not None and apple[3] is not None:
    goal = get_navigation_pose(table[3], apple[3], min_distance_m=0.40, max_distance_m=0.70)
    nav = navigate_to_pose(goal, fallback_offset_m=0.0)
    if nav:
        pre, grasp = sample_grasp_pose("apple", arm=0, allow_lift=True)
        if pre and grasp:
            result = grasp_object(grasp[0], pregrasp_pose=pre[0], arm=0, lift_height_m=0.10)
            print(result)
            rgb, depth = get_env_observation()
```

### 5.2 自定义接近方向和关节求解

以下片段分别示范替代的调用方式。抓取示例假定 `grasp` 是当前底盘位置下刚获取的非空候选列表。

```python
result = grasp_object(
    grasp_pose=grasp[0], arm=0,
    approach_offset=(-0.04, 0, 0.03, 0, 0, 0),
    lift_height_m=0.08, planning_scope="upper_body",
)
```

```python
position, xyzw = get_robot_relative_eef_pose(arm=1, reference="tcp")
target = solve_ik(position + [0, 0, 0.04], xyzw[[3, 0, 1, 2]], arm=1, include_lift=False)
```

### 5.3 Isaac Sim 逐轴验证

2026-12-18 至 19 日，无头单进程，组合任务 33、seed 25。以下是发送位置指令后读取的左右臂关节角（rad）。第 2 节列出官方模型上下限。测试覆盖 12 个臂关节的两端，每侧依次列出最小和最大目标对应的实测值。

| 臂轴 | 左臂最小 | 左臂最大 | 右臂最小 | 右臂最大 |
|---|---:|---:|---:|---:|
| 1 | -2.093999 | 3.141601 | -2.093976 | 3.141587 |
| 2 | 0.000685 | 3.662144 | 0.000615 | 3.662182 |
| 3 | 0.000237 | 3.239822 | 0.000173 | 3.239706 |
| 4 | -1.670823 | 1.670912 | -1.670906 | 1.670878 |
| 5 | -1.671000 | 1.671000 | -1.671000 | 1.671000 |
| 6 | -2.094001 | 2.094001 | -2.094001 | 2.094001 |

第 2 轴在第 1 轴为 0、第 3 轴约 1.45、第 4 轴约 −1.25 时只到约 2.53 rad。将左右第 1 轴分别转到 +1.57 和 −1.57，第 3、4 轴分别调到 3.24 和 1.40 后，距上限最多约 0.00286 rad。保留原限位。这是直接驱动测试。当前资产关闭 PhysX 机器人内部自碰撞，CuRobo 独立检查自碰撞。任意起点的规划可达性和实机极限仍需分别验证。

- 升降台指令 0 和 0.46 m，保持后约 0.00050 和 0.46000 m。按模型限速 0.15 m/s，下降、上升分别用 50、45 步，旧配置两程各约 27 步。
- 四指均验证空载闭合及张开，读数约 0 和 0.044 m。限速 0.05 m/s 的测试配置各用 15 步，旧组各用 6 步。两臂实测 TCP 相对法兰沿局部 X 正向 0.145 m，旋转相同。
- 三个轮关节连续旋转，没有角度端点。正反转向各 1 rad，三轮实测转角分别约为 (−4.395, −4.395, 4.699) rad 及其反向。底盘每个物理子步保持初始高度，消除横滚、俯仰和对应速度，停车保持平面位置和航向。没有额外的 XY 活动围栏，不能用此模型衡量侧翻风险。

### 5.4 夹爪静态对照（12 月 18 日）

任务 08 的 seed 25，测试支架分别把 200 g、宽 42 mm 的块和约 300 g、直径约 70 mm 的罐体送入两指之间。每组左右手各测两件，闭合后将升降台由 0.30 m 升至 0.40 m，保持 45 个控制步（3 秒），再张开。各组均为 4 次持稳，记录从闭合后到升高并保持结束时，物体相对于指间中点的高度变化和物体沿世界 X 方向的位移。表中取绝对值最大值。测试夹具仅在测试进程中存在。

| 配置 | 单指力上限 / 刚度 / 阻尼（SI） | 相对高度差 mm | 块 X 位移 mm | 罐 X 位移 mm |
|---|---|---:|---:|---:|
| 旧版（整组驱动） | 300 / 12000 / 400 | 0.069 | 5.54 | 8.28 |
| 前次选定（32 N） | 32 / 1200 / 45 | 0.303 | 0.34 | 6.87 |
| 参考 RoboDojo（现用） | 100 / 2300 / 100 | 0.073 | 0.77 | 6.45 |

旧组同时恢复升降台、手臂和轮子的旧出力上限，以及单指旧质量约 64.8 g、静动摩擦 40/40、速度 0.14 m/s。参考组只将 32 N 组的三项驱动改为 [RoboDojo X5 配置](https://github.com/RoboDojo-Benchmark/RoboDojo/blob/d419d611ff7c5541be986c43e63420fa70e792c8/env/robot_manager/robot_config/x5.py#L38-L51) 的值，保留本项目重力、速度、质量和材料。[RoboRSIBench 项目页](https://scalelab-evolve.github.io/roborsibench.github.io/) 未能提供可核验的对应驱动配置，未纳入参数对比。

最初依据测试块横移和出力选择了 32 N 组。第 5.6 节的动态测试显示它在急转、急停时有更大的相对位移，因此改用参考组。比较针对整组配置，不能单独归因于质量、摩擦或某个驱动系数。夹持试验不包含识别和自主对准，也没有测量接触力或证明任意物体都不会滑落或穿透。

### 5.5 导航和规划复测

- 相对移动不读地图或世界位姿。修正轮角周期跳变、位置驱动跨圈回拉、底盘质心相对原点的偏置和转向积分。用仿真真值独立核验，前进、后退 1.1 m 的位置误差约 2.3、3.6 mm，转动 6.4 rad 的转角误差约 0.0011 rad。轮滑和碰撞仍可造成累计误差。
- 地图导航单独验证了底盘目标转世界目标、路径规划和执行。覆盖近距离目标和原地转向。地图没有收录所有可移动小物体，仍需留出余量。
- 三种抓取规划范围均完成动作测试。全身规划器跨回合复用。预热、求解和执行分项数据见[系统性能记录](../architecture.md#performance)。正式实验见[评测流程](../benchmark/BENCHMARK_WORKFLOW.md)。

### 5.6 急停、反向和带载搬运（12 月 19 日）

任务 08、seed 25。测试夹具将物体送入两指间，右臂另有世界 X 方向 4 mm 偏置。左右手分别夹持任务原生饮料罐、600 g 重块、400 g 圆柱、180 g 光滑球、200 g 小块。高 16 cm 的升降台行程结束后移走支架，直接向底盘发送反向速度阶跃。前后各 0.45 m/s 持续 16 步，正反转各 1.2 rad/s 持续 23 步，横移两个方向各 0.4 m/s 持续 12 步，最后停车保持 15 步。每段内每 5 步及段末记录物体根坐标相对两指中点的变化，扣除底盘偏航。表中数值是该组左右手的最大采样位移（mm）。掉落单列。

| 单指力上限 / 刚度 / 阻尼（SI） | 罐 | 重块 | 圆柱 | 小块 | 球 | 完成搬运 |
|---|---:|---:|---:|---:|---|---:|
| 32 / 1200 / 45 | 2.68 | 10.74 | 4.49 | 0.09 | 两次未抬起 | 8/10 |
| 48 / 1800 / 65 | 0.73 | 3.45 | 2.92 | 0.07 | 两次未抬起 | 8/10 |
| **100 / 2300 / 100** | **0.58** | **0.88** | **0.06** | 0.07 | 两次未抬起 | 8/10 |

- 每组的摩擦、质量、限速一致。参考组在罐、重块、圆柱上相对位移最小。保留每指 0.05 m/s、PhysX 位置迭代 128 次、速度迭代 4 次。100 N 是单指驱动力上限，实际施力随误差和速度变化，未读取接触力。
- 单独将位置迭代降至 32 次，完成 8/10，重块最大位移 1.05 mm。单独降速至 0.03 m/s，罐与重块均完成，球体两次失败，重块最大位移 2.31 mm。另在原速度下把五种物体移到指垫 X 方向中点附近，完成 8/10。合计 56 次夹持试验中，44 次非球形载荷完成，12 次球形载荷都未稳定抬起。失败时提前停止后续底盘运动。
- 这些测试在闭合前设置初始位置，闭合后靠物理接触和摩擦搬运。物体真值仅供测试进程记录，没有引入持物标签或修改任务评分。

### 5.7 完整抓取和视觉候选

任务 08 的独立试验通过公开工具执行预抓取、接近、闭合、固定平台抬臂 10 cm，再调用四次 `navigate_relative`，分别发送 `(−0.52,0,0)`、`(0.12,0.24,1.6)`、`(−0.24,−0.12,−1.6)`、`(0.40,0,0)`。这里由测试夹具给定抓取位姿。饮料罐、重块、圆柱和小块各一次抬升约 100.6–100.8 mm，全部通过四段搬运。

同一球体在 TCP 正中时未抬起，另测了 14、45、20 N 三种低力配置，也未抬起。让球心位于 TCP 后方 10.4 或 20 mm 处，两次分别抬升约 100.9 mm 并完成搬运。球心位于前方 5 mm 时失败。支架上的直接闭合测试中，类似深度仍会掉球，接近姿态和闭合时的接触位置都会影响结果。没有统一修改所有候选的深度。

任务 03、seed 25 对场景原生香蕉使用头部图像、SAM3 和抓取候选。左右臂各试默认深度、加深 10.43 mm 和 20 mm。只有右臂一次加深 20 mm 抬起约 95.5 mm，后退 0.5 m、转动 1.6 rad 后高度增量约 95.7 mm。右臂重新采样和重放同一位姿各三次，各覆盖三组驱动，均未复现稳定抓取。12 次尝试中共 1 次成功搬运。样本只覆盖一个 seed 的少量候选，不能据此估计任务成功率。调用方应重新观察物体并调整位姿，动作返回 True 不证明夹住目标。

随后右臂换用其他候选和深度补测 7 次，只有加深 30 mm 的一次抬升 97.4 mm，底盘后退 0.45 m 并转动 0.8 rad 后仍保持。合计 19 次里动作序列返回 True 共 15 次，实际抬起并完成移动 2 次。包含不同候选、驱动和重复试验，不能把 20 或 30 mm 当作通用深度。本次未修改抓取深度默认值，未用任务真值选择抓取点。

### 5.8 公开接口整体验收

2026-12-19 在任务 03、seed 25 的 Isaac Sim 5.0 无头环境运行[逐工具验收脚本](../../scripts/validation/acceptance_test_all_tools.py)。通过物理仿真和正式 ToolSession 调用全部 29 个接口，29 项通过，0 项跳过。服务使用实际 SAM3、Molmo 和 Contact-GraspNet。初次使用 30 步相机预热，独立用例重置后用 5 步刷新。地图使用正式发布缓存，并传入任务的动态对象路径。停靠和间隙测试传入固定几何点云，地图校验与运动在真实仿真中运行。

- 关节目标覆盖双臂 12 轴的正负方向共 24 例。手臂位姿共 22 例，覆盖位移、旋转、固定升降台和超出工作空间的目标。左臂从重置位置后退 5 cm 可以到达，实测误差 10.34 mm 和 3.29°。3 m 外的目标返回 False。替换了旧验收脚本中“后退一定失败”的错误前提。
- 旋转查找验证实际的底盘轨迹执行和图像检测。录像只在专门的录像与回位视频用例开启，公开文件和操作员文件分开检查。两组共 10 段视频逐帧解码，分别为每段 37 和 46 帧。
- 抓取两臂均调用视觉候选并验证动作序列。可尝试多个候选，某一候选失败保留在测试记录里。结果不计作物体搬运成功。独立带载结果见第 5.6、5.7 节。
- 原始整体验收清单在发布版本号前生成，保留当时的 v6 标记和代码哈希。验收使用调整后的驱动和轨迹。跨实验 Warp 内核缓存和预热优化另在组合任务 33 的两个新目录中复测。正式实验用 v7 区分运动实现。

本机留档目录为 `/data-training/lyt/outputs/lift2-validation-20261219/`，含逐工具报告、压力测试 CSV 和原始测量记录压缩包。测试专用支架、载荷、物体真值和计时探针没有进入公开工具。
