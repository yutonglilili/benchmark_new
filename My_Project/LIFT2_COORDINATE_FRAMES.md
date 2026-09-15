# CaP-X / ARX Lift2 坐标系与控制契约

本文记录 CaP-X 原生 Lift2 集成的坐标定义、数据边界和不可违反的实现规则。适用链路为：

```text
CaP-X agent / trial / ensemble
  -> Lift2BehaviorCodeEnv
  -> Lift2ControlApi
  -> RoboLabLift2LowLevel
  -> RoboLab / IsaacSim ARX Lift2 task
```

## 1. 基本坐标系

```text
W    IsaacSim 绝对 world
B    Lift2 当前 base_link
P    升降平台 body4
C    相机 ROS optical frame
G    Contact-GraspNet 抓取 frame
F_L  left_link16（左臂末端法兰/夹爪安装 link）
F_R  right_link26（右臂末端法兰/夹爪安装 link）
E_L  left_gripper_center
E_R  right_gripper_center
```

相机 `C` 使用 ROS optical 约定：`+X` 向图像右侧，`+Y` 向图像下方，`+Z` 沿视线向前。

所有 quaternion 对 agent 和 bridge 公共接口统一使用：

```text
[w, x, y, z]，即 WXYZ
```

只有调用 SciPy 时才显式转换成 XYZW；不允许根据数值猜测顺序。

`E_L/E_R` 是物理 TCP，而不是泛称的“末端关节”。以左臂为例，URDF 的固定变换为：

```text
T_F_L_E_L.translation = [0.145, 0, 0] m
T_F_L_E_L.rotation    = I
```

右臂使用同样的局部轴定义。因此 `E` 的 local `+X` 永远是从法兰朝 TCP、穿过两指开口并朝向待抓物体的物理接近方向；local `+Y` 是两指张开/闭合的方向；local `+Z` 是 binormal。这个定义来自 URDF，不能用不同机器人常见的 TCP local `-Z` 约定替代。

## 2. 变换矩阵方向

全文使用：

```text
T_X_Y：把 Y 中的点或姿态转换到 X
p_X = T_X_Y * p_Y
```

例如：

```text
T_W_B  base_link -> world
T_B_C  camera -> base_link
T_C_G  Contact-GraspNet grasp -> camera
T_W_E  Lift2 TCP -> world
```

禁止使用含义不明的 `extrinsics` 名称后凭经验决定乘法方向。

## 3. 公共 world 与内部 base 的边界

移动机器人必须把场景目标锚定在 world。因此，`Lift2ControlApi` 公开的笛卡尔接口全部使用 world：

```text
sample_grasp_pose()       -> world 下的 Lift2 TCP
get_object_pose()         -> world
get_current_eef_pose()    -> world
solve_ik(position, quat)  -> 输入 world
move_hand(target_pose)    -> 输入 world
navigate_to_pose()        -> world x, y, yaw
```

机械臂 IK 仍然只在当前 `base_link` 中计算。每次 IK 使用执行时的当前底盘姿态做一次转换：

```text
T_B_E_target = inverse(T_W_B_current) * T_W_E_target
```

这样底盘不动时等价于普通 base-frame 上肢控制；底盘移动后，同一个 world 目标仍固定在场景原位置。

不得让 agent 手工做 world/base 转换，也不得把名为 world 的变量实际解释为 base。

## 4. 双臂与 joint4

Lift2 对 agent 的机械臂关节状态严格是 12D：

```text
[left_joint11 ... left_joint16,
 right_joint21 ... right_joint26]
```

```text
arm=0  左臂，TCP=left_gripper_center
arm=1  右臂，TCP=right_gripper_center
```

`joint4` 由任务配置。bridge 创建时从 `robot_profile.initial_joint_positions["joint4"]` 读取命令目标；若任务 profile 未携带该字段，则只允许从 articulation 的显式 `init_state.joint_pos["joint4"]` 读取。两者都没有时立即报错，不能用 reset 后的实测值或硬编码常量代替。当前任务配置为 `0.45 m`。它遵循以下规则：

- 不向 agent 暴露 setter。
- 不包含在 12D arm joint vector 中。
- 不参与任何一侧的 IK 优化。
- 每个仿真 step 都把 action 的 lift term 重写为任务固定命令目标。
- FK/IK 另行读取实时测量值作为已知参数，以反映执行器跟踪误差；实测值不能反向覆盖命令目标。

单臂 IK 的变量永远只有该侧六个关节：

```text
q_left*  = IK(T_B_E_L, q4_fixed), shape=(6,)
q_right* = IK(T_B_E_R, q4_fixed), shape=(6,)
```

求解左臂时保留右六关节；求解右臂时保留左六关节。最终返回 12D 目标。

## 5. 动态相机外参

机器人挂载相机不能依赖 Fabric 模式下可能过期的 `sensor.data.pos_w/quat_w_ros`。挂载相机的姿态必须按以下链路实时计算：

```text
实时 articulation joint_pos
  -> Lift2 URDF FK 得到 T_B_parent
  -> camera cfg 固定 offset 得到 T_parent_C
  -> T_B_C = T_B_parent * T_parent_C
  -> T_W_C = T_W_B_current * T_B_C
```

相机 offset 若声明为 OpenGL convention，必须先通过 IsaacLab 的方向转换函数转为 ROS optical。

相机 observation 中：

```text
pose_mat       = T_W_C（公共 CaP-X 语义）
pose_mat_world = T_W_C（显式名称）
pose_mat_base  = T_B_C（内部调试和一致性检查）
```

场景固定相机不属于 Lift2 URDF，可以读取有效 world pose，再显式计算对应的 base pose。

## 6. GraspNet 与 Lift2 TCP

Contact-GraspNet 的局部轴：

```text
+Z  approach
+X  parallel-jaw opening
+Y  binormal
```

Lift2 `left_gripper_center/right_gripper_center` 的物理轴：

```text
+X  approach
+Y  parallel-jaw opening
+Z  binormal
```

固定映射为：

```text
CG +Z -> Lift2 TCP +X
CG +X -> Lift2 TCP +Y
CG +Y -> Lift2 TCP +Z
```

完整转换只执行一次：

```text
T_W_E = T_W_C * T_C_G * T_G_E_fixed
```

IK 接收的已经是 Lift2 TCP，不得在 IK 内再次旋转，不得生成 finger-swapped 姿态重试，也不得在 place 阶段替换成默认 quaternion。

pregrasp 沿同一个 Lift2 TCP 的 approach 轴后退：

```text
p_W_pregrasp = p_W_grasp - distance * R_W_E[:, +X]
```

抓取与放置因此使用完全相同的 `E_L/E_R` 物理 TCP 定义。

### 6.1 sample_grasp_pose 的两条候选路线

两条路线在返回给 agent 之前都必须归一为同一种公共 pose：`T_W_E`，即 Lift2 `gripper_center` 的 world pose。返回值是两个等长列表：

```text
pregrasps[i] = (position_W, quaternion_XYZW_W_E)
grasps[i]    = (position_W, quaternion_XYZW_W_E)
```

| 候选 | 原始输入帧 | 转换 | 最终 grasp | pregrasp |
| --- | --- | --- | --- | --- |
| Contact-GraspNet 6D | `T_C_G` | `T_W_E = T_W_C * T_C_G * T_G_E_fixed` | `T_W_E`，再按可选 `grasp_depth_adjustment_m` 沿 `+X_E` 微调 | 从最终 `R_W_E[:, +X]` 反向退可配置距离 |
| OBB geometric | object OBB center in `W` | 构造指定 approach/opening 轴的 TCP rotation | 观测中心或 visibility-corrected center，再按同一可选深度微调 | 从同一个 `R_W_E[:, +X]` 反向退可配置距离 |

`grasp_depth_adjustment_m` 限制在 `[-0.02, 0.04] m`。正值沿接近方向继续插入，负值退出；它只改变候选 TCP 的最终深度，不替 agent 选择候选或执行动作。

GraspNet 成功时，Tool 返回顺序固定为：完整 6D 最优候选、OBB simple
top-down、围绕 Lift2 TCP local `+X` 接近轴旋转 `+90°` 的候选、围绕同一
轴旋转 `-90°` 的候选。后两者使用右乘局部旋转
`R_W_E_variant = R_W_E_best * R_X(±90°)`，因此抓取点、接近方向和
pregrasp 位置均不变，只有 local `+Y` 夹爪开口方向改变。

两条路线禁止各自采用不同 TCP approach 轴。Contact-GraspNet 的 `+Z` 只存在于其原始 `G` frame；完成 `T_G_E_fixed` 映射后，所有后续 pregrasp、IK、CuRobo 和执行逻辑只认识 Lift2 TCP 的 local `+X`。

Contact-GraspNet 候选选择不会修改其完整 6D pose，但必须在左臂上依次通过 `pregrasp`、`grasp` 和保持相同 orientation 的 `postgrasp = grasp + [0,0,0.10]_B` 三次 IK 预检。分数只用于在这些完整可执行候选中排序；不能选择抓取点可达、却无法完成抬升的候选。

### 6.2 grasp_object 的严格阶段与帧

`grasp_object(pregrasp_pose, grasp_pose, object_name, arm)` 的两个 pose 输入均为 `T_W_E`、四元数 `XYZW`。它不重新解释、不添加偏置，也不把 pose 改为 world/base 以外的帧：

```text
1. open_gripper(arm)
2. solve_ik(T_W_E_pregrasp)
   -> 用执行当刻 T_W_B 计算 T_B_E_pregrasp
   -> Lift2 FK/IK 在 B 中求该侧 6 DoF，joint4 固定
3. move_to_joint_positions(pregrasp solution)
4. solve_ik(T_W_E_grasp) -> T_B_E_grasp
5. move_to_joint_positions(grasp solution)
6. close_gripper(arm)
7. 两根手指必须**当前同时**接触同一非 table 刚体，才视为 held；接触对象名仅是当前状态记录，绝不能把一次历史接触缓存为持续持物
8. held 时 lift_arm：读取当前 T_B_E，目标为
   p_B_E_lift = p_B_E_current + [0,0,0.10]
   再经 T_W_B 转成 T_W_E_lift，交给 CuRobo
9. 抬升后再次确认 held；未持物时第 7 步立即返回 False，不执行抬升
```

`check_object_in_hand` 和 CuRobo 的 carried-object 几何查询均重新读取当前接触传感器。物体在闭合后被挤出、接触在抬升中断开、或物体落回桌面时，当前接触会变为 false，缓存的对象名会被清除；系统不得报告抓取成功，也不得把掉落物体作为 attached obstacle 加入 CuRobo。

步骤 8 的 `+Z_B` 是机器人 base 的竖直方向，并非任意固定的 Isaac world Z。当前 apple 场景底盘不旋转时二者数值相同，但实现和接口语义仍必须以 `B` 为准。

### 6.3 Tool 坐标接口表

| Tool / runtime API | 输入 | 输出 | 内部转换 / 约束 |
| --- | --- | --- | --- |
| `get_camera_observation` | camera name | `rgb/depth`、`K`、`T_W_C`、`T_B_C` | depth point 用 `K` 反投影到 `C`，再由 `T_W_C` 转到 `W` |
| `segment_sam3_*` / `point_prompt_molmo` | image pixel 坐标 / image | mask / pixel 坐标 | 仅图像像素帧，不接受三维 robot pose |
| `sample_grasp_pose` | object name | 成对 `T_W_E`，quaternion `XYZW` | 上表第 6.1 节；不返回 CG `G` frame pose |
| `get_object_pose` | object name | object center / OBB pose in `W`，quaternion `XYZW` | 由 `C` 中深度点经 `T_W_C` 得到 |
| `get_current_eef_pose` | arm | `T_W_E`，`XYZW` | FK 先算 `T_B_E`，再乘 `T_W_B` |
| `get_robot_relative_eef_pose` | arm | `T_B_E`，`XYZW` | 唯一公开的 TCP base-relative 查询 |
| `solve_ik` | `T_W_E`，quaternion `WXYZ` | 完整 20-joint command | 先做 `T_B_E = inverse(T_W_B) * T_W_E`；不接受 CG pose |
| `move_hand` | `T_W_E`，quaternion `XYZW` | bool | CuRobo 在规划前转换为 `T_B_E`；轨迹只控制指定 6 DoF arm |
| `grasp_object` | `pregrasp/grasp: T_W_E`，`XYZW` | bool | 按第 6.2 节执行，不再创建额外 Cartesian offset |
| `lift_arm` | arm | bool | 当前 `T_B_E` 加 `[0,0,0.10]`，转回 `T_W_E` 后经 CuRobo |
| `navigate_to_pose` | `[x_W,y_W,yaw_W]` | bool | 将 world 平面误差旋转到当前 `B` 输出底盘速度 |

四元数顺序是接口的一部分：除 `solve_ik` 的历史 `WXYZ` 参数外，Tool 公开的 Cartesian pose 一律为 `XYZW`。SciPy 边界处必须显式换序；禁止从数值大小推断顺序。

### 6.4 验收记录要求

抓取验收脚本的每个阶段必须记录以下内容，且字段名明确 frame：

```text
target_tcp_world: XYZ / RPY(XYZ intrinsic) / quaternion XYZW
target_tcp_base:  XYZ / RPY(XYZ intrinsic) / quaternion WXYZ
tcp_world:        XYZ / RPY(XYZ intrinsic) / quaternion WXYZ
tcp_base:         XYZ / RPY(XYZ intrinsic) / quaternion WXYZ
physical_approach_axis_tcp_local = [+1, 0, 0]
approach_direction_world = R_W_E * [+1, 0, 0]
```

其中 RPY 仅用于人工阅读，判断姿态等价性必须使用 rotation matrix 或 quaternion，因为 pitch 接近 `+/-90` 度时 Euler 表示存在 gimbal lock 多解。

## 7. 移动底盘动作

移动 Lift2 的 joint-position action schema 必须同时包含：

```text
base_xyyaw
lift
left_arm
left_gripper
right_arm
right_gripper
```

mounted/fixed Lift2 可以继续使用无 base term 的原 schema；移动路由不得复用它。

`navigate_to_pose([x, y, yaw])` 的参数是绝对 world 目标。bridge 根据当前 world 位姿计算误差，再把 world XY 误差旋转到当前 base frame，输出 `vx, vy, wz`。

## 8. 禁止的兼容行为

以下行为会掩盖坐标或机器人模型错误，禁止重新加入：

- 用 `robot_joint_pos` 表示左臂。
- 用 `robot_cartesian_pos` 表示左 TCP。
- 接受 7D `joint4 + 左臂` 作为 arm joint target。
- 无效 `arm` 自动回退到左臂。
- 错误长度数组静默截断、补零或拼接。
- IK 失败后偷偷交换两指方向。
- place quaternion 不可达时换成默认姿态或抓取姿态。
- 将 R1Pro torso API 做成 no-op 或映射到 `joint4`。
- 覆盖 `FrankaControlApiReducedSkillLibrary` 注册名。
- 启动 Panda URDF/PyRoKi 为 Lift2 求解 IK。

接口不符合契约时必须直接抛出包含 shape、arm 或 frame 上下文的错误。

## 9. 回归检查

修改相机、运动学或 bridge 后至少验证：

1. `joint4` 改变 `d` 且其余关节不变时，头相机和两个 TCP 的 base-frame Z 都改变 `d`，不会改变两侧姿态。
2. 左右臂 FK/IK 分别只改变本侧六个关节。
3. IK 输出严格为 `(12,)`；左臂求解保留右六，右臂求解保留左六。
4. reset 后所有 `_step_once()` 都保持 episode lift target。
5. 底盘移动后，固定 world TCP 目标转换出的 `T_B_E` 会随当前 `T_W_B` 正确变化。
6. 抓取调试图投影使用原始 `T_C_G`；右侧数值明确标注 base 或 world，不能混用。
7. `Lift2ControlApi.functions()` 中不存在 Franka 单臂命名、torso API 或 `joint4` setter。

## 10. 2026-08-16 故障经验

苹果高度约 `0.89 m` 而抓取 Z 约 `0.47 m` 的根因，是升降平台抬高后渲染相机已经移动，但读取的 camera world pose 仍停留在初始化状态，误差接近 `joint4 ~= 0.45 m`。

后续平台下降撞桌则暴露了第二个独立问题：旧 bridge 把 `joint4 + 左六关节` 伪装成 7DoF 手臂，使 IK 能修改平台高度；同时 Franka 默认姿态和 Lift2 TCP 轴含义不一致。当前设计分别通过固定 `joint4`、原生双臂 12D API 和唯一 TCP 映射消除这两类问题。
