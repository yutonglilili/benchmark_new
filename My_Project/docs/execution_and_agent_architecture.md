# 执行层与 Agent 接口

## 分层

```text
robolab/tasks/*.py
        │  scene / instruction / robot_profile / skill_plan / termination
        ▼
环境注册与创建
  registrations/... + core/environments/runtime.py
        │
        ├── scripted_skill ── waypoint / IK / navigation ──► env.step
        │
        └── eval.run_episode ◄── Agent.act_batch ◄── pi0.5 / 本地模型 / 自定义 agent
                                      │
                                      └── 输出必须匹配 RobotActionSchema
```

- 任务层只声明“做什么”，不实现控制循环。
- 环境层提供 Isaac Lab 的 `reset()`、`step(action)`、观测和 `RobotActionSchema`。
- 执行层决定“动作从哪里来”：任务内置技能计划或可插拔 Agent。
- 评测层统一负责 episode、并行环境、HDF5、视频、成功判定和结果汇总。

## 脚本技能执行

正式 API 位于 `robolab.core.execution`：

```python
from robolab.core.execution import ScriptedSkillOptions, run_scripted_skill_episode

result = run_scripted_skill_episode(
    env,
    env_cfg,
    options=ScriptedSkillOptions(video_mode="all", headless=True),
)
```

`run_scripted_skill_episode()` 读取 `env_cfg.skill_plan`，执行绝对 IK、夹爪、底盘、导航和 waypoint，并返回 `ScriptedSkillResult`。CLI `examples/execute_skill_plan.py` 只负责注册任务、创建环境、选择输出目录和调用该 API。

数据输出集中在 `robolab.core.execution.artifacts`，目前包括传感器/viewport 视频和机器人状态 CSV。

## Agent 接口

任何模型或规划器只需实现 `robolab.eval.agent.Agent`：

```python
class MyAgent(Agent):
    def act(self, observation, instruction, *, env_id=0):
        action = my_model(observation, instruction)
        return {"action": action, "viz": None}

    def reset(self, *, env_id=None):
        my_model.reset()
```

可选实现 `act_batch()` 来一次处理多个并行环境。评测循环会严格检查每个动作的长度是否等于环境 `action_manager.total_action_dim`。Agent 必须完成自己的观测预处理和动作空间适配，评测循环不会猜测或补齐动作。

远程模型使用 `InferenceClient`。它实现了 Agent 接口，并进一步标准化：

1. `_extract_observation()`：仿真观测转模型输入；
2. `_pack_request()`：构造服务协议；
3. `_query_server()`：调用模型服务；
4. `_unpack_response()`：解析动作块；
5. `_postprocess_chunk()`：映射到仿真动作空间。

## pi0.5 与 Lift2

入口：

```bash
python policies/pi0_family/evaluate_lift2.py \
  --task-file robolab/tasks/bread_plate.py \
  --policy pi05 \
  --remote-host localhost \
  --remote-port 8000
```

该入口使用 `joint_position` 环境动作模式。Lift2 动作为严格的 15 维：

```text
[lift(1), left_arm(6), left_gripper(1), right_arm(6), right_gripper(1)]
```

`Pi0DroidLift2Agent` 对接 DROID/pi0.5 服务：

- 输入图像：第三人称相机和左腕相机；
- 输入关节：Lift2 左臂 6D 映射到 DROID 7D，第七轴显式为 0；
- 输入夹爪：两指位置取均值形成 1D；
- 模型输出：DROID 8D，即 7 个臂关节和 1 个夹爪；
- 仿真动作：采用前 6 个臂关节，丢弃无 Lift2 对应轴的第七关节；右臂、升降轴保持当前观测值。

这是一套明确的兼容映射，不是运动学重定向。要评测双臂 pi0 模型，应使用 ALOHA 14D 适配器 `--policy pi0_aloha_tupperware`，或实现新的 Lift2 原生 Agent。

## 接入新模型或 Agent

1. 确定任务需要的 `RobotActionSchema.mode`：`joint_position`、`relative_ik` 或 `absolute_ik`。
2. 在 `policies/<agent_name>/` 实现一个 `Agent`；远程服务建议继承 `InferenceClient`。
3. 在该 policy 的薄入口中注册任务，并把相同 `action_mode` 传给 `register_full_scene_envs()`。
4. 用 `run_evaluation(..., agent_factory=...)` 运行统一评测。
5. 不在评测循环中加入模型特例；观测字段、动作维度、频率和坐标约定全部由 Agent 适配器负责。

这样新增模型不会修改任务、环境运行时或评测统计代码。
