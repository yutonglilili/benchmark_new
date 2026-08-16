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
E_L  left_gripper_center
E_R  right_gripper_center
```

相机 `C` 使用 ROS optical 约定：`+X` 向图像右侧，`+Y` 向图像下方，`+Z` 沿视线向前。

所有 quaternion 对 agent 和 bridge 公共接口统一使用：

```text
[w, x, y, z]，即 WXYZ
```

只有调用 SciPy 时才显式转换成 XYZW；不允许根据数值猜测顺序。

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
