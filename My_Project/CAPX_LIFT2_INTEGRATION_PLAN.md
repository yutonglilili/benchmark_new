# CaP-X 原生 Lift2 集成与 RoboLab/IsaacSim 评测改造方案

## 1. 文档目标

本方案的目标是把 ARX Lift2 作为 CaP-X 中与 Franka、R1Pro 并列的原生机器人接入，而不是继续把 Lift2 伪装成 Franka，或仅在一个外部 `bridge.py` 中覆盖 CaP-X 的已有机器人实现。

改造完成后应形成两条边界清晰的链路：

```text
CaP-X 原生机器人链路

Lift2BehaviorCodeEnv
  -> Lift2ControlApi
  -> Lift2LowLevelEnv 接口
```

```text
本项目实际评测链路

CaP-X agent / trial / ensemble / multi-turn 逻辑
  -> Lift2BehaviorCodeEnv
  -> Lift2ControlApi
  -> RoboLabLift2LowLevel
  -> RoboLab ManagerBasedRLEnv
  -> IsaacSim 中的 ARX Lift2 与用户任务
```

其中：

- CaP-X 的 agent、代码生成、trial、ensemble、视觉反馈和任务完成判断架构保持原样。
- agent 明确知道自己控制的是 ARX Lift2 移动双臂机器人。
- agent 通过 Lift2 原生 tools 控制左右机械臂、左右夹爪和移动底盘。
- `joint4` 初期由任务固定，不向 agent 开放，不参与 IK。
- RoboLab/IsaacSim 仍然负责场景、物理、传感器、reward、termination 和 task success。
- bridge 只保留 CaP-X low-level 与 RoboLab action/observation 之间的薄适配，不再承载 Franka 兼容层。

## 2. 当前问题

当前 Lift2 接入方式不是一套独立的 CaP-X 机器人 integration：

```text
CodeExecutionEnvBase
  -> FrankaControlApiReducedSkillLibrary
  -> 运行时覆盖为 Lift2FrankaControlApiReducedSkillLibrary
  -> RoboLabLift2Env
```

主要问题如下：

1. YAML 仍然声明 `FrankaControlApiReducedSkillLibrary`，机器人身份与实际硬件不一致。
2. `register_lift2_capx_api()` 运行时覆盖已有 Franka API 名称，影响范围是整个 Python 进程。
3. Lift2 API 继承 Franka 单臂技能库，继承了 Panda 的单臂、7DoF、TCP 和姿态假设。
4. 当前 IK 把 `joint4 + left_joint11...left_joint16` 拼成假的 7DoF 手臂，导致升降平台被机械臂 IK 改动。
5. 当前只支持左臂，右臂和右夹爪没有成为 agent 可选择的等价资源。
6. Panda PyRoKi server 仍以 `panda_description/panda_hand` 启动，与 Lift2 运动学不一致。
7. 抓取坐标转换、IK、相机外参、RoboLab action 写入和调试逻辑都集中在一个文件中，职责混杂。
8. 继承接口中的 `world`、Franka base 和 Lift2 `base_link` 含义不一致，容易产生抓取与放置姿态错误。
9. 隐藏的姿态重试或兼容字段会改变 agent 请求的真实语义，使问题难以定位和复现。

本次改造不在现有 Franka 继承层上继续打补丁，而是建立独立的 Lift2 机器人路径。

## 3. 总体设计原则

### 3.1 Lift2 与 R1Pro、Franka 并列

在 CaP-X 注册表中新增独立名称：

```text
Lift2ControlApi
lift2_robolab_low_level
lift2_behavior_code_env
```

不得覆盖或复用以下注册名称：

```text
FrankaControlApiReducedSkillLibrary
R1ProControlApi
r1pro_b1k_low_level
```

### 3.2 仿照 R1Pro 的架构，不继承 R1Pro 的硬件实现

Lift2 是移动双臂机器人，因此公开工具的组织方式以 R1Pro 为参考：同一个工具通过 `arm=0/1` 选择左右臂，并提供移动底盘工具。

但是不得直接继承 `R1ProControlApi`。R1Pro 的 torso、关节索引、7DoF 双臂、OmniGibson controller 和 PyRoKi 模型均不适用于 Lift2。Lift2 应独立实现相同功能语义下的运动学和低层控制。

### 3.3 工具语义保持稳定

CaP-X agent 调用的工具应表达机器人能力，不表达 IsaacSim action tensor 的布局。示例：

```python
solve_ik(position, quaternion_wxyz, arm=0)
move_hand(target_pose, arm=0)
open_gripper(arm=0)
close_gripper(arm=0)
navigate_to_pose([world_x, world_y, world_yaw])
```

bridge 负责把这些语义映射到 RoboLab。不得要求 agent 知道 action term slice、Isaac joint index、USD prim path 或相机 Fabric 缓存行为。

### 3.4 不增加兼容兜底

不得保留或新增以下行为：

- 用旧单臂键表示左臂。
- 将无效 `arm` 自动回退到左臂。
- 将错误长度的关节数组静默截断或补齐。
- IK 失败后偷偷交换夹爪手指轴再次求解。
- 放置姿态不可达时自动复用抓取 quaternion。
- 将 R1Pro torso 工具做成 no-op。
- 将 torso 工具暗中映射到 `joint4`。
- 同时接受 WXYZ 和 XYZW 并依靠猜测判断顺序。
- 同时接受 world/base 两种坐标但不要求调用方明确区分。

接口不满足契约时应抛出带具体上下文的错误。

## 4. 目标目录与模块划分

建议新增或调整为以下结构：

```text
policies/cap-x/capx/
├── integrations/
│   └── lift2/
│       ├── __init__.py
│       ├── control.py
│       ├── kinematics.py
│       ├── frames.py
│       └── perception.py          # 仅在确有 Lift2 特有封装时创建
├── envs/
│   ├── simulators/
│   │   └── lift2_robolab.py
│   └── tasks/
│       └── lift2/
│           ├── __init__.py
│           └── lift2_behavior.py
└── env_configs/
    └── lift2/
        └── lift2_robolab.yaml

policies/capx_family/
├── evaluate_lift2.py
├── lift2_capx.yaml                # 可迁移或保留为项目级评测配置
├── bridge.py                      # 缩减，最终可改名为 backend.py
├── grasp_debug.py
└── ...
```

模块职责如下。

### 4.1 `integrations/lift2/control.py`

实现 `Lift2ControlApi(ApiBase)`，负责：

- 定义 agent 可见的公开 tools。
- 编写完整 docstring，明确坐标系、单位、quaternion 顺序、数组 shape 和 `arm` 含义。
- 组合 SAM3、Contact-GraspNet 等 CaP-X 原生视觉能力。
- 调用 low-level 的明确机器人能力接口。
- 实现 grasp、pregrasp、place 等高层工具的统一 TCP 语义。

不负责：

- 创建 IsaacSim。
- 解析 RoboLab action term slice。
- 直接读写 Isaac tensor。
- 使用 Franka/R1Pro 关节索引。

### 4.2 `integrations/lift2/kinematics.py`

实现纯 Lift2 URDF 运动学：

- 左臂链：`left_joint11...left_joint16 -> left_gripper_center`。
- 右臂链：`right_joint21...right_joint26 -> right_gripper_center`。
- `joint4` 是固定的已知 FK 参数。
- 左右臂 IK 各自只优化 6 个关节。
- FK/IK 以 `base_link` 为计算基准。
- 提供数值残差和关节限位检查。
- 不依赖 IsaacSim，可以在普通单元测试进程中运行。

建议提供明确接口：

```python
forward_arm(arm: int, q_arm: np.ndarray, q4: float) -> np.ndarray

solve_arm_ik(
    arm: int,
    target_pose_base: np.ndarray,
    initial_q_arm: np.ndarray,
    q4: float,
) -> np.ndarray
```

`target_pose_base` 使用 `T_B_E`，返回值严格为 `(6,)`。

### 4.3 `integrations/lift2/frames.py`

集中定义并测试：

- `T_W_B`：Lift2 `base_link` 到 Isaac world。
- `T_B_C`：相机 ROS optical frame 到 `base_link`。
- `T_C_G`：Contact-GraspNet grasp 到相机。
- `T_E_G` 或固定 `T_G_E`：GraspNet 夹爪定义与 Lift2 TCP 的唯一静态转换。
- `T_B_E`：Lift2 TCP 到 `base_link`。
- WXYZ 与 SciPy XYZW 的显式转换函数。

所有矩阵遵循：

```text
T_X_Y 把 Y 坐标系中的点或姿态转换到 X 坐标系
p_X = T_X_Y * p_Y
```

抓取和放置最终都必须产生同一种 Lift2 TCP 目标 `T_W_E`。TCP 轴转换只能发生一次，且不得藏在 IK 中。

### 4.4 `envs/simulators/lift2_robolab.py`

实现 `RoboLabLift2LowLevel(BaseEnv)`，作为 CaP-X 与 RoboLab 的薄适配器，负责：

- 通过已启动的 IsaacSim 创建单环境 RoboLab task。
- `reset/step/get_observation/compute_reward/task_completed/close`。
- 从 RoboLab 读取 RGB、depth、intrinsics、机器人状态和 task 状态。
- 提供实时的底盘、相机、左右 TCP、关节和夹爪状态。
- 将底盘、双臂和双夹爪命令写入正确 action terms。
- 维护视频和必要的评测 artifact。
- 将 task 配置的 `joint4` 初值保存为 episode lift target，并在每个仿真 step 持续保持。

低层接口应面向 `Lift2ControlApi`，例如：

```python
get_camera_observation(camera_name)
get_base_pose_world()
get_joint4_position()
get_arm_joint_positions(arm)
get_tcp_pose_world(arm)
command_dual_arm_joints(q12)
command_gripper(arm, opening)
command_base_velocity(vx, vy, wz)
step_control(action, steps)
```

不应返回 Franka 单臂兼容 observation key。

### 4.5 `envs/tasks/lift2/lift2_behavior.py`

新增 `Lift2BehaviorCodeEnv(CodeExecutionEnvBase)`，prompt 至少明确：

```text
Robot: ARX Lift2 mobile dual-arm robot
arm=0: left arm
arm=1: right arm
Left TCP: left_gripper_center
Right TCP: right_gripper_center
Quaternion: WXYZ
joint4: fixed by the task and not agent-controllable
```

任务目标仍来自 RoboLab task 的 instruction。CodeExecutionEnv 不实现机器人控制，只负责组装任务 prompt 和 `Lift2ControlApi` 文档。

## 5. Lift2 公开 API 契约

### 5.1 第一阶段公开工具

建议以 R1Pro 的移动双臂工具风格为基线，实现以下 Lift2 API：

```text
get_env_observation
segment_sam3_text_prompt
segment_sam3_point_prompt
point_prompt_molmo
get_sam3_mask
get_object_pose
sample_grasp_pose
grasp_object
find_object_base_rotate
get_navigation_pose

get_robot_position
navigate_to_pose

get_current_joint_positions
get_current_eef_pose
get_robot_relative_eef_pose
solve_ik
move_to_joint_positions
move_hand
lift_arm

open_gripper
close_gripper
check_object_in_hand

save_current_observation
write_video
```

如果当前 apple/plate 任务不需要某个视觉搜索工具，可以晚于核心工具实现，但不得用假实现占位。

其中 `find_object_base_rotate()` 必须通过移动底盘的真实旋转控制搜索目标；`get_navigation_pose()` 必须返回世界系导航目标。两者不得通过直接改写 root pose 或伪造相机观测实现。

### 5.2 `arm` 参数

统一定义：

```text
arm=0 -> 左臂 -> left_joint11...left_joint16 -> left_gripper_center
arm=1 -> 右臂 -> right_joint21...right_joint26 -> right_gripper_center
```

只接受整数 `0` 或 `1`。其他值直接报错。

### 5.3 双臂关节向量

`get_current_joint_positions()` 和 `solve_ik()` 使用严格 12 维双臂向量：

```text
[
  left_joint11, left_joint12, left_joint13,
  left_joint14, left_joint15, left_joint16,
  right_joint21, right_joint22, right_joint23,
  right_joint24, right_joint25, right_joint26,
]
```

具体语义：

```python
q12 = solve_ik(target_position, target_quaternion, arm=0)
```

返回当前完整 12 维双臂目标，只更新左臂六个值，右臂六个值保持当前实测状态。

```python
q12 = solve_ik(target_position, target_quaternion, arm=1)
```

只更新右臂六个值，左臂保持当前实测状态。

```python
move_to_joint_positions(q12)
```

执行完整双臂目标。

向量中明确排除：

- `joint4`。
- 底盘三个轮关节或 base velocity。
- 左右夹爪关节。

### 5.4 暂不公开的工具

初期不公开：

```text
reset_torso
find_object_torso_rotate
任何 joint4 setter
任何直接 Isaac action setter
```

不提供 no-op 或别名。后续如果决定开放升降平台，应单独设计 Lift2 原生 lift tool，并重新定义 agent 权限和碰撞约束。

## 6. 坐标系与姿态契约

### 6.1 public tool 使用世界系

Lift2 是移动机器人。为了使拍照、导航、抓取和放置期间的目标在场景中保持稳定，以下公开目标统一使用 Isaac world frame：

```text
get_current_eef_pose(arm)       -> T_W_E
sample_grasp_pose(...)          -> T_W_E grasp/pregrasp targets
solve_ik(position, quaternion)  -> 输入 T_W_E
move_hand(target_pose, arm)     -> 输入 T_W_E
navigate_to_pose([x, y, yaw])   -> world SE(2)
```

这与 R1Pro 的移动机器人工作流一致。agent 可以规划一个世界中的物体目标，即使底盘在执行前后发生移动，目标仍然指向场景中的同一位置。

### 6.2 IK 只在当前 `base_link` 下求解

world frame 只作为移动任务的公共场景锚点。真正进入上肢 IK 前必须转换：

```text
T_B_E_target = inverse(T_W_B_current) * T_W_E_target
```

然后使用当前固定 `q4` 求解：

```text
FK_B_E(q4_fixed, q_arm) = T_B_E_target
```

因此：

- 底盘移动改变 `T_W_B_current`。
- 同一个 `T_W_E_target` 会得到新的 `T_B_E_target`。
- IK 变量始终只有所选机械臂六个关节。
- 不把 world 坐标直接传给 URDF base-frame FK/IK。

### 6.3 相机外参

机器人挂载相机必须使用实时运动链计算：

```text
实时 articulation joint state
  -> URDF FK 得到相机父 link 的 T_B_parent
  -> 相机固定 mount offset
  -> T_B_C
  -> T_W_C = T_W_B * T_B_C
```

不得依赖可能过期的 `sensor.data.pos_w/quat_w_ros` 来表示随 articulation 运动的相机。

固定场景相机可以读取 world pose，但必须明确其 frame 和时间点。

### 6.4 GraspNet 与 Lift2 TCP

Contact-GraspNet 输出先保持为相机坐标中的 grasp frame：

```text
T_C_G
```

通过唯一、固定且有测试的工具轴转换得到 Lift2 TCP：

```text
T_W_E = T_W_C * T_C_G * T_G_E
```

规则：

- `T_G_E` 在 `frames.py` 中只定义一次。
- `solve_ik()` 直接消费标准 Lift2 TCP，不再做夹爪轴转换。
- place pose 与 grasp pose 使用同一个 Lift2 TCP 约定。
- 不允许在 IK 内尝试 `finger-swapped` quaternion。
- quaternion 公开顺序固定为 WXYZ。
- 所有规范化和顺序转换都使用显式函数。

## 7. `joint4` 固定策略

当前任务配置示例：

```python
initial_joint_positions={"joint4": 0.45}
```

每个 episode reset 后，low-level 必须：

1. 从任务/robot profile 读取 `joint4` 的初始目标，而不是在 bridge 中写死 `0.45`。
2. 保存为 `episode_lift_target`。
3. 所有 hold、arm、gripper 和 base action 都持续向 lift action term 写入该目标。
4. FK/IK 使用当前实测 `joint4`，因为驱动误差可能使实测值与目标有微小差异。
5. 如果实测值与 target 超过明确容差，应报告控制错误，不允许 IK 通过改变 `joint4` 补偿。

严格禁止：

- `joint4` 出现在 12D 双臂关节向量中。
- `joint4` 出现在任一 arm IK 优化变量中。
- `solve_ik()` 返回 `joint4`。
- `move_to_joint_positions()` 接收 `joint4`。
- agent 通过 torso/lift 工具改变 `joint4`。

## 8. RoboLab action space 改造

当前 `joint_position` 路由包含 lift、左右臂和左右夹爪，但移动路由在该模式下选择了不含 base 的 `Lift2JointPositionActionCfg`。为了支持 R1Pro 风格的移动双臂能力，应新增专用配置，避免改变其他任务已使用的 action schema。

建议新增：

```python
class Lift2MobileDualArmJointPositionActionCfg:
    base_xyyaw
    lift
    left_arm
    left_gripper
    right_arm
    right_gripper
```

对应 schema：

```text
robot_name = "arx_lift2"
mode = "joint_position"
arms = ("left", "right")
default_arm = "left"
has_base = True
terms = {
  "base": "base_xyyaw",
  "lift": "lift",
  "left_arm": "left_arm",
  "left_gripper": "left_gripper",
  "right_arm": "right_arm",
  "right_gripper": "right_gripper",
}
```

修改移动 Lift2 route，使 `action_mode == "joint_position"` 时选择这套专用 action config/schema。固定式 Lift2 route 和其他机器人不受影响。

### 8.1 `navigate_to_pose()`

公开输入：

```text
[world_x, world_y, world_yaw]
```

低层闭环：

1. 读取当前 `T_W_B`。
2. 计算 world 平移和 yaw 误差。
3. 将 world 平移误差旋转到当前 base frame。
4. 生成局部 `[vx, vy, wz]`。
5. 对速度和角速度限幅。
6. 每一步同时保持 `joint4`、双臂和夹爪当前目标。
7. 达到位置/yaw 容差并稳定若干步后返回。
8. 超时则抛出包含最终误差的异常。

不得通过直接写 root pose 实现公开导航工具；应使用现有 `Lift2BaseXYYawAction` 的控制通路。

## 9. CaP-X 注册与配置改造

### 9.1 API 注册

在 `capx/integrations/__init__.py` 中增加可选注册：

```python
try:
    from .lift2.control import Lift2ControlApi
    register_api("Lift2ControlApi", lambda env: Lift2ControlApi(env, use_sam3=True))
except ImportError:
    print("Lift2 dependencies not installed, skipping Lift2 API")
```

可选依赖异常只应覆盖明确的缺少依赖情况。不要用宽泛 `except Exception` 吞掉 Lift2 代码自身的实现错误。

### 9.2 low-level 注册

由于 IsaacSim 必须先由 `AppLauncher` 启动，避免在普通 `import capx.envs` 时顶层导入 IsaacLab。可以采用以下二选一方案，优先选择方案 A。

方案 A：YAML 直接延迟实例化：

```yaml
low_level:
  _target_: capx.envs.simulators.lift2_robolab.RoboLabLift2LowLevel
```

`lift2_robolab.py` 的 Isaac 依赖继续放在类构造函数内部，确保 AppLauncher 已运行。

方案 B：启动后显式注册：

```python
register_env("lift2_robolab_low_level", RoboLabLift2LowLevel)
```

不得为了注册 Lift2 而破坏不安装 IsaacLab 时的 CaP-X 普通导入。

### 9.3 高层环境和 YAML

新增项目级或 CaP-X 内配置：

```yaml
env:
  _target_: capx.envs.tasks.lift2.lift2_behavior.Lift2BehaviorCodeEnv
  cfg:
    _target_: capx.envs.tasks.base.CodeExecEnvConfig
    low_level:
      _target_: capx.envs.simulators.lift2_robolab.RoboLabLift2LowLevel
      primary_camera: head_camera
      left_wrist_camera: left_wrist_camera
      right_wrist_camera: right_wrist_camera
    privileged: false
    apis:
      - Lift2ControlApi
    prompt: ${oc.env:CAPX_LIFT2_TASK_PROMPT}
```

移除 Panda PyRoKi server：

```text
capx.serving.launch_pyroki_server
robot: panda_description
target_link: panda_hand
```

保留 CaP-X 原生 SAM3 和 Contact-GraspNet server。

## 10. `capx_family` 与 bridge 改造

### 10.1 `evaluate_lift2.py`

保留职责：

- 在导入 Isaac-dependent 模块前解析参数。
- 启动 `AppLauncher`。
- 加载用户 `task_file`。
- 调用 `register_full_scene_envs()` 生成 RoboLab env cfg。
- 将 env cfg、device、renderer 等 launch context 传给 Lift2 low-level factory。
- 设置任务 instruction 和统一输出目录。
- 调用 CaP-X 原生 launcher。
- 退出时关闭 simulation app。

移除职责：

- `register_lift2_capx_api()`。
- 覆盖 `FrankaControlApiReducedSkillLibrary`。
- 构造任何 Franka/Panda 兼容模块。

### 10.2 `bridge.py`

分阶段处理：

第一阶段可以保留文件名，以降低一次性迁移风险，但将内容缩减为 RoboLab low-level backend 和 launch context。

第二阶段将其改名为更准确的：

```text
policies/capx_family/lift2_backend.py
```

从 bridge 中迁走：

- `_Lift2Kinematics` -> `capx/integrations/lift2/kinematics.py`。
- grasp/TCP 旋转 -> `capx/integrations/lift2/frames.py`。
- `Lift2FrankaControlApiReducedSkillLibrary` -> 删除，由 `Lift2ControlApi` 取代。
- `register_lift2_capx_api()` -> 删除。
- PyRoKi stub 和 `sys.modules` 注入 -> 删除。
- Franka API docstring 拼接 -> 删除。
- `finger-swapped` IK retry -> 删除。

bridge/backend 最终只保留：

- 延迟创建 RoboLab env。
- observation/action 映射。
- reward/termination/video 转发。
- 实时相机与机器人状态读取。
- launch context 注入。

### 10.3 observation contract

删除所有单臂兼容键：

```text
robot_joint_pos
robot_cartesian_pos
robot0_joint_pos
robot1_joint_pos
robot0_cartesian_pos
robot1_cartesian_pos
```

agent 使用公开 tools 获取状态。`get_env_observation()` 保持 R1Pro 风格，只返回视觉 observation；关节、TCP 和底盘状态分别由显式工具返回。

## 11. 感知、抓取和放置流程

目标流程：

```text
head camera RGB/depth
  -> SAM3 segmentation
  -> Contact-GraspNet 得到 T_C_G candidates
  -> 实时 T_W_C
  -> 唯一 T_G_E 轴转换
  -> T_W_E grasp target
  -> solve_ik(T_W_E, arm)
  -> 当前 T_W_B 下转换为 T_B_E
  -> 固定 q4 的所选 6DoF arm IK
  -> 12D dual-arm target
  -> RoboLab joint-position action
```

放置流程必须复用同一个 TCP 契约：

```text
agent 指定 place T_W_E
  -> solve_ik()/move_hand()
  -> T_B_E
  -> 同一个 Lift2 TCP IK
```

不得让 grasp 走 GraspNet frame 转换，而 place 直接把 identity quaternion 当成物理夹爪姿态。公开 API docstring 必须让 agent 以 Lift2 TCP quaternion 表达两者。

## 12. 实施阶段

### 阶段 0：冻结契约并保护现有修改

- 检查主仓库与嵌套 `policies/cap-x` 仓库的 dirty worktree。
- 区分用户已有修改和本次迁移修改，不回退无关内容。
- 将本方案和更新后的坐标文档作为实现依据。
- 为当前错误 API surface 编写失败测试，确保迁移目标可验证。

### 阶段 1：Lift2 纯运动学与坐标模块

- 新增 `kinematics.py` 和 `frames.py`。
- 支持左右臂 FK/IK。
- 固定 `joint4`。
- 固化 TCP 和 quaternion 契约。
- 先在无 IsaacSim 单元测试中验证。

完成标准：左右臂 FK 与 URDF 一致，IK 每臂只返回 6DoF，输入 pose 不被隐藏修改。

### 阶段 2：RoboLab 移动双臂 action schema

- 新增带 `base_xyyaw` 的 joint-position action config/schema。
- 只修改移动 Lift2 的 joint-position route。
- 验证 base、lift、左右臂、左右夹爪 term 和维度。
- 验证 hold action 始终维持 episode lift target。

完成标准：底盘可动，双臂可分别控制，`joint4` 在所有动作期间保持任务值。

### 阶段 3：Lift2 low-level backend

- 将 `RoboLabLift2Env` 收缩/迁移为 `RoboLabLift2LowLevel`。
- 实现左右臂、双夹爪、底盘和实时相机状态接口。
- 保留 task reward、termination、video 和输出路径集成。
- 不再包含任何 agent-facing Franka API。

完成标准：可以在不启动 LLM 的情况下通过脚本控制底盘、左右臂和夹爪完成基本 smoke sequence。

### 阶段 4：Lift2ControlApi

- 新增并注册 `Lift2ControlApi`。
- 按 R1Pro 风格实现 `arm=0/1` 工具。
- 接入现有 SAM3 和 Contact-GraspNet 服务。
- 实现严格 12D 双臂 joint contract。
- 统一 grasp/place TCP。

完成标准：公开函数列表中不出现 Franka、Panda、torso 和单臂兼容接口。

### 阶段 5：CodeEnv、YAML 和 launcher 切换

- 新增 `Lift2BehaviorCodeEnv`。
- YAML 改为 `Lift2ControlApi`。
- 移除 Panda PyRoKi server。
- `evaluate_lift2.py` 不再覆盖 API 注册。
- 保持 CaP-X runner、agent、trial、ensemble 和 multi-turn 调用原样。

完成标准：启动日志和完整 prompt 明确显示 Lift2，API registry 中 Franka/R1Pro/Lift2 彼此独立。

### 阶段 6：清理旧 bridge 路径

- 删除 `Lift2FrankaControlApiReducedSkillLibrary`。
- 删除 `register_lift2_capx_api()`。
- 删除 PyRoKi stub、Franka import 和全局 API 覆盖。
- 删除旧 7D `joint4 + left arm` IK。
- 删除隐藏 orientation retry 和旧兼容 observation keys。
- 更新 `LIFT2_COORDINATE_FRAMES.md`，删除“联合优化 joint4”的旧描述。

完成标准：项目内搜索不到 Lift2 依赖 Franka/Panda API 的路径。

### 阶段 7：端到端评测

- 使用 apple/plate task 执行单次确定性 smoke run。
- 分别强制 `arm=0` 和 `arm=1` 执行抓取可达性测试。
- 测试底盘移动后抓取世界目标仍保持正确。
- 测试抓取、运输和放置全过程 `joint4` 保持不变。
- 再运行正式 CaP-X agent 评测并检查 artifact。

## 13. 测试方案

### 13.1 API surface 测试

验证：

- `Lift2ControlApi` 独立注册。
- 注册 Lift2 不改变 `R1ProControlApi` 和任何 Franka API factory。
- `functions()` 只包含设计允许的工具。
- 双臂函数包含 `arm` 参数。
- 不出现 torso、Panda、单臂兼容工具。

### 13.2 运动学测试

对左右臂分别验证：

- URDF reset pose FK。
- 随机合法关节 FK -> IK -> FK 一致性。
- position 和 orientation 残差。
- 关节限位。
- `q4` 改变时 FK 高度按真实运动链变化。
- IK 输出永远是 `(6,)`，且不修改 `q4`。

### 13.3 坐标变换测试

验证：

- `T_X_Y` 组合方向。
- WXYZ/XYZW 往返。
- `T_W_E -> T_B_E -> T_W_E` 往返。
- 底盘平移和旋转后 world target 保持不变。
- head/left wrist/right wrist 相机外参随关节实时更新。
- GraspNet 2D 投影与 3D TCP frame 使用相同候选。
- grasp 和 place 调用进入 IK 前使用相同 TCP 轴定义。

### 13.4 RoboLab action 测试

验证 action terms：

```text
base_xyyaw: 3
lift: 1
left_arm: 6
left_gripper: 1
right_arm: 6
right_gripper: 1
```

验证：

- 左臂命令不改变右臂目标。
- 右臂命令不改变左臂目标。
- 夹爪互不干扰。
- 导航时双臂与夹爪保持。
- 任意工具执行期间 lift target 都保持任务初值。
- reset 后重新读取当前 episode 的 lift target。

### 13.5 端到端测试

至少覆盖：

1. 头相机观测 -> SAM3 -> GraspNet -> 左臂抓取。
2. 同一流程选择右臂。
3. 抓取后导航或运输 -> place。
4. 底盘先移动再抓取。
5. 抓取姿态和 place 姿态的记录值与实际 TCP 可视化一致。
6. 整个 episode 中 `joint4` 目标和实测曲线。
7. 任务 success、reward、termination 正确传回 CaP-X。
8. CaP-X 输出、RoboLab HDF5、视频和 grasp debug 落在同一个 run 目录。

## 14. 验收标准

只有同时满足以下条件，才认为 Lift2 已作为 CaP-X 原生并列机器人接入完成：

- `list_apis()` 同时包含独立的 `R1ProControlApi` 和 `Lift2ControlApi`。
- Lift2 配置只引用 `Lift2ControlApi`，不引用任何 Franka API。
- agent prompt 明确说明 ARX Lift2、双臂编号、TCP 和 quaternion 约定。
- `arm=0` 只控制左臂，`arm=1` 只控制右臂。
- `solve_ik()` 对外严格返回 12D 双臂目标；内部所选手臂 IK 严格为 6DoF。
- `joint4` 不在 agent action、IK 变量或 12D joint vector 中。
- `joint4` 在 reset、抓取、运输、导航和放置期间保持任务配置目标。
- 移动底盘 action 在 joint-position 评测模式中真实可用。
- public target 是 world-frame Lift2 TCP，arm IK 在当前 `base_link` 中计算。
- 动态相机外参来自当前 articulation/FK，不使用过期缓存。
- grasp 和 place 使用同一个 Lift2 TCP 轴定义。
- 不存在隐藏 quaternion 替换、finger swap retry 或单臂兼容字段。
- 不启动 Panda PyRoKi server。
- `evaluate_lift2.py` 仍使用 CaP-X 原生 runner/agent/trial 流程。
- apple/plate 端到端 smoke run 无桌面穿越、无平台意外下降，且 task result 正常记录。

## 15. 非目标

本次第一阶段明确不做：

- 不让 agent 控制 `joint4`。
- 不把 `joint4` 加入任何机械臂 IK。
- 不修改 R1Pro 或 Franka 工具的原有实现。
- 不为了代码复用建立模糊的 Franka/R1Pro/Lift2 大一统兼容类。
- 不用自动姿态修复或碰撞启发式掩盖接口错误。
- 不改变 CaP-X agent、ensemble、trial 和 multi-turn 的核心评测算法。
- 不把 apple/plate 特定逻辑写进通用 Lift2 API 或 backend。

## 16. 最终边界

完成后的所有权应当稳定为：

```text
CaP-X
  负责 agent、代码执行、工具文档、感知/抓取能力编排、评测流程

Lift2 integration
  负责 Lift2 工具语义、双臂选择、TCP、坐标转换和 FK/IK

RoboLab backend
  负责把 Lift2 语义命令映射为 IsaacSim action/observation

RoboLab task
  负责场景、初始状态、joint4 初值、reward、success 和 termination

IsaacSim
  负责物理、传感器和机器人真实状态
```

这条边界确保 CaP-X 能自然选择 Lift2 完成任务，同时保持 Lift2 的真实移动双臂结构，也避免再次把机器人差异堆积成 bridge 中不可验证的兼容逻辑。
