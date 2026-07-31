# RoboLab Teleoperation Migration Plan

## Goal

把 `/home/sim/sim1` 中用于键盘和 Meta Quest Pro 手柄遥操作的控制逻辑迁移到 RoboLab，用于在 IsaacLab/RoboLab 仿真中控制方舟 Lift2 双臂机器人，并支持人工数采。

本阶段只做迁移计划，不修改现有 Python 代码。

## Source Findings

sim1 的遥操作链路分为四层：

1. 入口脚本
   - `/home/sim/sim1/apps/teleoperation_app.py`
   - 本地键盘模式直接运行 task loop。
   - `--stream/--quest` 模式启动 HTTPS/WebSocket 服务，视频帧从 viewer 捕获，远程按键和 Quest 状态注入到 task。

2. 远程输入和视频流
   - `/home/sim/sim1/stream/server.py`
   - `KeyStateManager` 保存远程键盘集合、reset 请求、Quest controller state。
   - `StreamServer.hook_viewer()` monkey-patch `viewer.is_key_down()`，把远程键盘输入合并到本地键盘输入。
   - WebSocket 只允许一个 active controller，其它连接排队；所有连接都能看视频。
   - `capture_frame(viewer)` 调 `viewer.get_frame()`，JPEG 编码后推给浏览器。

3. Quest WebXR 前端
   - `/home/sim/sim1/stream/web/quest.html`
   - 通过浏览器 Gamepad/WebXR API 发送：
     - `type: "quest_state"`
     - `session_active`
     - `recenter_count`
     - `controllers.left/right`
     - 每个 controller 包含 `connected/tracked/thumbstick/trigger/squeeze/primary/secondary/thumbstick_pressed/pose`
   - `pose.position` 是 controller grip pose 的 XYZ。
   - `pose.orientation` 当前发送顺序是 `[x, y, z, w]`。
   - 两个 thumbstick click 同时按下会递增 `recenter_count`。

4. task 内部控制解释和数采
   - `/home/sim/sim1/tasks/standalone/lift2_cloth_manipulation.py`
   - `_update_gizmos_from_keyboard()` 把键盘输入转换为左右末端 gizmo 位姿和夹爪开合。
   - `_update_gizmos_from_quest()` 把 Quest 状态转换为同一套左右末端 gizmo 位姿和夹爪开合。
   - `_push_targets_from_gizmos_queue_no_clamp()` 把 gizmo 位姿写进 Newton IK objective。
   - `step()` 运行 IK、物理推进，并在 `is_recording` 时调用 recorder。
   - `DualArmRecorder` 保存 `.npz`：`joint_q`、`openness`、`base_transform`。

注意：sim1 README/入口打印中的按键说明和实际代码存在差异。迁移应以 `lift2_cloth_manipulation.py` 实际实现为准。

## RoboLab Target Interfaces

RoboLab 不应直接迁移 sim1 的 Newton/Warp IK 求解层。RoboLab 已有 IsaacLab action manager 和 Lift2 action schema：

- `/home/sim/benchmark_lyt/RoboLab/robolab/robots/lift2.py`
  - `Lift2MobileDualArmRelIKActionCfg`
  - `Lift2MobileDualArmAbsIKActionCfg`
  - `LIFT2_MOBILE_DUAL_ARM_RELIK_SCHEMA`
  - `LIFT2_MOBILE_DUAL_ARM_ABSIK_SCHEMA`
  - action terms:
    - `base_xyyaw`
    - `lift`
    - `left_arm_action`
    - `left_gripper`
    - `right_arm_action`
    - `right_gripper`

现有示例可作为脚本模板：

- `examples/run_rel_ik_demo.py`
  - 适合键盘/手柄连续增量控制。
  - 每个 arm action term 至少 6 DOF：`x/y/z/roll/pitch/yaw`。

- `examples/run_abs_ik_demo.py`
  - 适合 Quest pose 模式。
  - 每个 arm action term 是 7 DOF absolute pose：`position + quaternion`。

- `examples/episodes.py`
  - `_action_term_slices()` 可复用，用 action term 名称切片拼装 `env.step(action)` 的 action tensor。

RoboLab 默认数采走 recorder manager：

- `/home/sim/benchmark_lyt/RoboLab/robolab/core/environments/base.py`
  - `BaseRecorderManagerCfg`
  - 默认记录 initial state、states、actions、end-effector pose、bbox。
  - `robolab.constants.RECORD_IMAGE_DATA` 控制是否记录 policy observations/images。
  - 输出默认是 HDF5。

## Proposed Migration Design

新增一个独立遥操作子包，避免把输入设备逻辑散落到 task/env 内部：

```text
robolab/teleop/
  __init__.py
  input_state.py
  keyboard.py
  quest.py
  stream_server.py
  lift2_mapper.py
  recorder_control.py

examples/run_lift2_teleop.py
```

职责拆分：

- `input_state.py`
  - 定义统一输入状态 dataclass：
    - pressed keys
    - reset request
    - left/right Quest controller state
    - command events: start_record, stop_record, reset

- `stream_server.py`
  - 从 sim1 `StreamServer` 迁移 WebSocket/HTTPS、active controller 队列、Quest state 接收逻辑。
  - 不再 hook Newton viewer。
  - 改成 runner 主循环主动读取 `TeleopInputState`。
  - 视频帧来源改为 RoboLab observation 中的 viewport/sensor image，而不是 `viewer.get_frame()`。

- `keyboard.py`
  - 本地键盘优先使用 OpenCV `cv2.waitKey()` 或 Isaac/Kit 可用输入接口。
  - 远程浏览器键盘复用 WebSocket `keys` 消息。
  - 输出统一 key set，不直接调用 env/action manager。

- `quest.py`
  - 迁移 Quest controller state schema。
  - 处理 deadzone、trigger threshold、recenter anchor、pose delta、平滑、最大步长限制。
  - 修正并明确 quaternion 顺序：前端是 `[x, y, z, w]`，RoboLab/IsaacLab 常用 tensor 通常是 `[w, x, y, z]`，后端必须显式转换。

- `lift2_mapper.py`
  - 把统一输入状态转换为 RoboLab Lift2 action tensor。
  - 使用 `RobotActionSchema` 和 `_action_term_slices()` 定位 action term。
  - 支持两种模式：
    - `relative_ik`：键盘和 Quest thumbstick 主路径，直接输出左右臂 6D delta。
    - `absolute_ik`：Quest trigger pose-follow 主路径，维护左右臂 absolute target pose。
  - 夹爪输出 0/1 binary command，和 `BinaryJointPositionZeroToOneActionCfg` 对齐。
  - 可选底盘/升降控制保留接口，但第一版先聚焦双臂和夹爪。

- `recorder_control.py`
  - 管理人工数采 session。
  - Quest 左手 primary/X：开始 recording。
  - Quest 左手 secondary/Y：停止并保存。
  - Quest 右手 secondary/B：reset env。
  - 键盘也应提供等价快捷键，例如 `enter` 开始、`backspace` 保存、`r` reset。
  - 第一版优先使用 RoboLab recorder manager/HDF5；必要时另加 sim1 兼容 `.npz` 导出。

## Control Mapping

第一版建议迁移实际代码中的映射：

键盘：

- 左臂：
  - `W/S`: +X / -X
  - `A/D`: +Y / -Y
  - `E/Q`: +Z / -Z
  - `Z/C`: +pitch / -pitch
  - `X`: 左夹爪 toggle

- 右臂：
  - `U/J`: +X / -X
  - `H/K`: +Y / -Y
  - `I/Y`: +Z / -Z
  - `B/M`: +pitch / -pitch
  - `N`: 右夹爪 toggle

- 全局：
  - `Shift`: 速度倍率
  - `R`: reset
  - 录制快捷键需新增，避免和夹爪 toggle 冲突。

Quest：

- 左 controller 控左臂，右 controller 控右臂。
- thumbstick:
  - `stick_y` -> X 方向，沿用 sim1 中 `dx = -stick_y * step`
  - `stick_x` -> Y 方向，沿用 `dy = -stick_x * step`
- primary/secondary:
  - 普通控制中可作为 Z 方向上下。
  - 左手 primary/secondary 被保留给 start/stop recording。
  - 右手 secondary 被保留给 reset。
- squeeze:
  - 对应夹爪闭合/打开。
- trigger:
  - 按住时启用 pose-follow。
  - 松开时冻结并清空该手 anchor。
- 双 thumbstick click:
  - recenter/re-anchor。

## Data Collection Plan

第一版主格式使用 RoboLab HDF5：

- 记录 `actions`，这是 policy/replay 最直接可用的数据。
- 记录 robot states 和 end-effector pose，方便调试。
- 根据 `--record-images` 或 `robolab.constants.RECORD_IMAGE_DATA=True` 决定是否记录图像。
- 每次 start recording 前 reset recorder buffer 或设置新的 episode index。
- stop recording 时显式触发 episode export/flush。

兼容 sim1 `.npz` 的计划：

- 后续可加 `--export-sim1-npz`。
- 每 step 从 `robot.data.joint_pos` 抽取 Lift2 关节，按 RoboLab `lift2.py` 中关节名顺序保存。
- 保存字段：
  - `joint_q`
  - `openness`
  - `base_transform`
  - 可选 `actions`
- 该格式只用于和 sim1 数据工具链对接，不作为 RoboLab 主数采格式。

## Implementation Steps

1. 新增 `robolab/teleop/input_state.py`
   - 定义输入状态和线程安全 manager。
   - 从 sim1 `KeyStateManager` 保留锁、reset、Quest deep copy 设计。

2. 新增 `robolab/teleop/stream_server.py`
   - 迁移 sim1 WebSocket/HTTPS active controller 队列。
   - 改造 frame buffer API：runner 传入 RGB frame bytes 或 numpy frame。
   - 暂时可复用 sim1 `stream/web/quest.html`，但建议复制到 RoboLab 自己的静态目录，避免跨项目依赖。

3. 新增 `robolab/teleop/lift2_mapper.py`
   - 初始化时读取 `env_cfg.robot_action_schema`。
   - 校验 schema 是 Lift2 dual arm IK schema。
   - 构造 hold action。
   - 根据键盘/Quest 输入更新内部目标状态。
   - 输出 `torch.Tensor` action。

4. 新增 `examples/run_lift2_teleop.py`
   - 参照 `run_rel_ik_demo.py` 的 AppLauncher、env registration、`create_env()`、`set_output_dir()`。
   - CLI 参数：
     - `--task` / `--task-file` / `--tag`
     - `--mode relative_ik|absolute_ik`
     - `--stream`
     - `--quest`
     - `--host`
     - `--ws-port`
     - `--http-port`
     - `--record-images`
     - `--output-folder-name`
   - 主循环：
     - 读取输入
     - mapper 生成 action
     - `env.step(action)`
     - 写视频帧到 stream server
     - 根据 recorder control 处理 start/stop/reset

5. 数采接入
   - 优先使用 env recorder manager。
   - 为手动 start/stop 提供明确 API 封装。
   - 如果 RoboLab recorder manager 不适合中途开始/停止，再在 runner 中实现轻量 HDF5/NPZ episode writer。

6. 验证
   - 无 Quest：运行键盘模式，验证左右臂 XYZ/pitch 和夹爪。
   - `--stream`：浏览器远程键盘能控制，视频能更新。
   - `--quest` 非 XR：thumbstick/buttons 能控制双臂和夹爪。
   - `--quest` XR：trigger pose-follow 能更新 absolute IK target，recenter 有效。
   - 数采：开始/停止后生成 HDF5，`examples/run_recorded.py` 或新 replay runner 能加载 actions。

## Risks And Decisions

- sim1 的 Newton IK/gizmo 不能直接搬到 RoboLab；RoboLab 应用 action manager。
- Quest quaternion 顺序必须显式转换，否则姿态会错。
- RoboLab relative IK 对旋转量的解释和 sim1 `wp.quat` pose-follow 不同，第一版推荐：
  - 键盘和 thumbstick 使用 `relative_ik`
  - Quest trigger pose-follow 使用 `absolute_ik`
- WebXR 需要 HTTPS 或 localhost secure context。sim1 已带 self-signed cert，迁移时需决定是否复制证书或生成 RoboLab 自己的开发证书。
- OpenCV 本地键盘输入在 headless/无显示环境不可用；stream/Quest 模式应能在远程机器上工作。
- 手动数采中途 start/stop 与 RoboLab recorder manager 的自动 episode export 语义需要实测；如果冲突，用 runner 自己维护人工 episode buffer。

## First Implementation Recommendation

先实现 `relative_ik` 键盘 + Quest thumbstick + HDF5 action recording。这条路径最贴合 RoboLab 已有 `run_rel_ik_demo.py`，风险最低。

随后再实现 Quest trigger pose-follow 的 `absolute_ik` 模式，因为它涉及 controller/world/base 坐标映射、anchor、平滑和 quaternion 顺序转换，调试成本更高。
