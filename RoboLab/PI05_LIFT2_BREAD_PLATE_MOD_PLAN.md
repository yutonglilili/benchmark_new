# Pi0.5 Lift2 Bread Plate 改造方案

## 目标

让当前 RoboLab 仓库能够在 `bread_plate.py` 这个 Lift2 全场景任务上调用 OpenPI 的 `pi0.5` server 做推理评测。

约束条件：

- OpenPI server 在另一终端单独启动。
- 尽量不改 server 端协议。
- 优先走最小改动路线，先跑通，再考虑效果优化。

---

## 当前现状

### 已有能力

- `bread_plate.py` 已经定义了完整任务和成功判定。
- RoboLab 已有 `pi0_family` 推理 client 和 runner。
- RoboLab 已有 Lift2 full-scene task-file 注册入口。
- OpenPI `pi05_droid_jointpos` server 已有现成启动方式。

### 当前不匹配点

现有 `pi0_family` 默认链路是：

- DROID 环境注册
- DROID 观测键
- DROID joint-position 动作

而 `bread_plate.py` 当前是：

- Lift2 full-scene 任务
- Lift2 相机与 proprio 观测键
- `absolute_ik` 动作模式

所以不能直接复用现有 `policies/pi0_family/run.py`。

---

## 推荐路线

采用“最小改动方案”：

- OpenPI server 保持不变，继续使用 `pi05_droid_jointpos`
- RoboLab 侧新增 Lift2 专用 runner
- RoboLab 侧新增 Lift2 专用 client
- 注册 `bread_plate.py` 时强制使用 `joint_position` 动作模式
- client 将 OpenPI 输出的 DROID 8 维动作映射为 Lift2 左臂 joint-position 动作

这样可以避免修改 OpenPI server 和模型输出头。

---

## 需要新增或修改的文件

### 1. 新增 Lift2 专用 runner

建议新增：

- `policies/pi0_family/run_lift2.py`

职责：

- 提供 `--task-file` 参数
- 调用 `robolab.registrations.example.full_scene_auto_env_registration.auto_register_full_scene_envs`
- 注册指定 task file，而不是走 DROID 自动注册
- 注册时显式传 `action_mode="joint_position"`
- 继续复用 `robolab.eval.runner.run_evaluation`

关键点：

- 不再调用 `auto_register_droid_envs(...)`
- 只注册 `bread_plate.py` 这类 Lift2 full-scene task
- policy 名称仍可沿用 `pi05`

---

### 2. 新增 Lift2 专用 client

建议新增：

- `policies/pi0_family/lift2_client.py`

职责：

- 继续用 OpenPI websocket client 连 server
- 从 Lift2 环境中提取观测
- 打包成 OpenPI 现有 `pi05_droid_jointpos` server 仍能接受的请求格式
- 把 server 返回的 DROID 动作 chunk 转成 Lift2 joint-position action tensor

建议观测映射：

- `observation/exterior_image_1_left` <- `viewport_cam.over_shoulder_left_camera`
- `observation/wrist_image_left` <- `image_obs.left_wrist_camera`
- `observation/joint_position` <- `proprio_obs.left_arm_joint_pos`
- `observation/gripper_position` <- `proprio_obs.left_gripper_pos`
- `prompt` <- 任务 instruction

说明：

- server 不知道你是 Lift2 还是 DROID，它只看请求键。
- 只要保持这几个键不变，就可以继续复用 `pi05_droid_jointpos`。

---

### 3. 在 client 中新增 Lift2 动作适配层

这是最关键的改动。

OpenPI `pi05_droid_jointpos` 返回的动作可继续按 `(H, 8)` 理解：

- 前 7 维：单臂 joint positions
- 第 8 维：gripper

但 Lift2 `joint_position` 模式的 env action 不是这 8 维，需要扩成完整 action。

client 里需要根据 `env.action_manager.active_terms` 和 `env_cfg.robot_action_schema` 组装 action：

- `lift`：保持当前值
- `left_arm`：填入 server 输出前 7 维
- `left_gripper`：填入第 8 维，并二值化
- `right_arm`：保持当前 joint pos
- `right_gripper`：保持张开或保持当前值

如果 `joint_position` 模式没有 base term，就不处理底盘。

建议直接参考：

- `lift2_teleop/lift2_mapper.py`
- `robolab/robots/lift2.py`
- `robolab/robots/action_schema.py`

---

### 4. 可选：轻微调整 `bread_plate.py`

当前 `bread_plate.py` 可以保留不动。

runner 注册时传 `action_mode="joint_position"` 会覆盖 task file 里的 `absolute_ik` 设置，这样不用修改任务文件。

如果后面要长期固定给 `pi0.5` 使用，也可以把任务文件本身改成：

- `action_mode="joint_position"`

但不建议现在先改，优先把“任务定义”和“评测动作模式”解耦。

---

## 不建议现在做的改动

### 1. 不建议直接让 Lift2 跑 `absolute_ik`

原因：

- 现成 OpenPI server 输出的是 DROID joint-position 动作，不是 Lift2 absolute-IK 动作
- 如果硬接 absolute-IK，需要改模型输出语义
- 这会牵涉 server、训练数据和动作后处理三端联动

### 2. 不建议先改 OpenPI server

原因：

- 当前最小可行目标是先让 `bread_plate.py` 跑起来
- server 端改动远大于 RoboLab 端 adapter 改动

---

## 需要复用的已有模块

### 环境注册

复用：

- `robolab/registrations/example/full_scene_auto_env_registration.py`

用途：

- 用 task-file 注册 Lift2 full-scene env
- 自动按 `robot_profile` 选择 Lift2 route

### Lift2 route 和观测

复用：

- `robolab/registrations/routes/arx_lift2_mobile_dual_arm.py`
- `robolab/robots/lift2.py`

用途：

- 获取 Lift2 的相机配置
- 获取 proprio 观测键
- 获取 `joint_position` action schema

### 通用评测循环

复用：

- `robolab/eval/runner.py`
- `robolab/eval/base_client.py`

用途：

- 不用重写整体评测框架
- 只换 client_factory 和 env 注册方式

---

## 启动方式

### 终端 1：启动 OpenPI server

保持现有方式：

```bash
XLA_PYTHON_CLIENT_MEM_FRACTION=0.5 uv run scripts/serve_policy.py policy:checkpoint \
    --policy.config=pi05_droid_jointpos \
    --policy.dir=gs://openpi-assets-simeval/pi05_droid_jointpos
```

说明：

- server 不需要知道 `bread_plate.py`
- server 只负责接收标准请求并返回动作

### 终端 2：启动 RoboLab Lift2 runner

新增 runner 后建议这样跑：

```bash
uv run python policies/pi0_family/run_lift2.py \
  --task-file robolab/lyt_tasks/test_tasks/bread_plate.py \
  --policy pi05 \
  --headless
```

可选参数：

- `--remote-host`
- `--remote-port`
- `--remote-uri`

---

## 改完之后的最小验证顺序

### 阶段 1：连通性验证

目标：

- runner 能启动
- task-file 能注册成功
- client 能连上 OpenPI server
- 不出现 action shape mismatch

### 阶段 2：动作语义验证

目标：

- Lift2 左臂会动
- 左夹爪会开合
- 右臂保持不乱动
- 不因为 server 输出导致 base/lift 出现异常抖动

### 阶段 3：任务验证

目标：

- `bread_plate.py` 的成功判定会触发
- 日志里能看到 episode success

### 阶段 4：效果验证

目标：

- 观察 `pi0.5` 在该场景下是否真的能完成任务
- 如果零样本效果差，再考虑数采微调

---

## 风险与限制

### 1. 零样本成功率可能很低

原因：

- `pi0.5` 当前 checkpoint 是按 DROID 训练的
- Lift2 相机、机械臂、场景分布都不同

### 2. 当前方案默认只用左臂

原因：

- OpenPI server 当前只输出单臂 DROID 风格动作
- 最简单映射就是接 Lift2 左臂

### 3. 当前方案不优先支持移动底盘

原因：

- DROID server 输出没有底盘动作
- `bread_plate` 如果物体都在同一台面，先不需要 base

如果后面任务需要 base，必须另加 base 策略层或改模型动作头。

---

## 后续第二阶段工作

如果第一阶段跑通，下一步建议是：

1. 增加 `bread_plate` 的专用 camera selection，对齐 OpenPI 训练分布
2. 加一个 `pi0.5` Lift2 teleop 数据转换脚本
3. 做 Lift2 版本微调
4. 必要时再支持双臂或底盘动作

---

## 最终建议

先做以下最小集合：

1. 新增 `policies/pi0_family/run_lift2.py`
2. 新增 `policies/pi0_family/lift2_client.py`
3. runner 使用 `auto_register_full_scene_envs(..., action_mode="joint_position")`
4. client 做 Lift2 观测映射和动作扩展
5. 保持 OpenPI server 端不变

这是当前成本最低、最容易先跑起来的改法。
