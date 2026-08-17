# Lift2 Tool Pool 独立化与 Agent/Benchmark 解耦实施方案

## 1. 最终目标

本项目中的机器人身份、工具身份、运行时和资产归属统一为 **Lift2**。R1Pro 只作为公开工具行为的对齐基准，不作为命名空间、父类、实现来源、运行时依赖或资产来源。

最终链路固定为：

```text
RoboLab task / benchmark
  -> task.agent_tools（Lift2 canonical tool IDs）
  -> 项目 Tool Registry
  -> 项目 Tool Session
  -> 项目 Lift2 capabilities
  -> 项目 Lift2 runtime / services / CuRobo
  -> RoboLab / IsaacSim 中的 ARX Lift2
```

Agent 只从边界外接入：

```text
任意 Agent 框架
  -> 该框架的薄适配层
  -> 同一个 BoundToolPool
```

合格状态必须同时满足：

1. 删除整个 `/home/sim/benchmark_lyt/My_Project/policies/` 后，项目 Tool Registry、Tool Session、Lift2 runtime、SAM3、Contact-GraspNet、Molmo、CuRobo 和本次范围内的 24 个工具仍可导入、创建和调用。
2. 用户可以编写一个只导入 `robolab` 的普通 Python 脚本，启动 Lift2 环境，取得工具函数，传入参数并得到正常结果，也可以自行组合多个工具完成任务。
3. CaP-X、其他代码生成 Agent、function-calling Agent 或未来 Agent 只能通过适配层使用同一组项目工具；适配层不得重新实现机器人、感知、抓取、运动规划或结果后处理。
4. 与 R1Pro 同名的工具严格对齐其函数签名、默认值、输入和输出、坐标系、四元数顺序、失败语义、副作用和执行流程；Lift2 关节数量、TCP、夹爪、joint4 等硬件差异保留并显式记录。
5. `navigate_to_pose` 不进入本次 Tool Registry，不实现、不注册、不测试其行为，也不作为本次完成条件。

## 2. 不可违反的边界

### 2.1 Lift2 是唯一运行时身份

所有 canonical ID 使用：

```text
lift2.<public_name>@1
```

禁止出现：

```text
r1pro.<public_name>@1
R1ProToolPoolApi
R1ProControlApi 的继承或运行时调用
policies/cap-x/... 的运行时文件读取
```

R1Pro 字样只允许出现在：

- API 对齐报告和设计说明；
- conformance metadata；
- 对齐测试名称和断言说明；
- 解释某项 Lift2 硬件差异的注释。

### 2.2 项目拥有全部工具行为

以下模块由项目拥有，且不得导入 `capx` 或 `policies.*`：

```text
robolab/agent_tools/              工具合同、注册表、绑定、直接调用接口
robolab/core/capabilities/        所有工具行为编排
robolab/core/runtime/             Lift2/IsaacSim 状态和动作实现
robolab/core/motion/              Lift2 FK/IK、坐标转换、CuRobo、轨迹执行
robolab/services/                 感知服务 supervisor、client、server
configs/agent_tools/              服务与 planner 配置
assets/robots/ARX-lift2/          Lift2 URDF、碰撞球和 CuRobo 配置
third_party/contact_graspnet_pytorch/  项目可独立解析的第三方依赖和权重
```

适配层只可以：

- 获取项目创建好的 `BoundToolPool`；
- 把 `functions()`、`specs` 或 manifest 转换成 Agent 框架需要的表示；
- 把 Agent 的调用转发给 `BoundToolPool.invoke()`；
- 转换传输层可序列化格式，但不得改变 API 的公开语义。

### 2.3 Benchmark 不认识 Agent

任务文件只声明 `agent_tools`，不得声明 `capx_apis` 或任何 Agent 专属 profile。Benchmark 根据 task allowlist 绑定工具，不根据 Agent 名称裁剪、替换或降级工具。

Agent 的“是否支持这些工具”检查在适配层连接时进行。Agent 不支持任务要求的工具时必须 fail closed，不能静默取交集。

## 3. 最终 Tool Pool 范围

本次保留并对齐的 Lift2 tools 为：

```text
lift2.get_env_observation@1
lift2.segment_sam3_text_prompt@1
lift2.segment_sam3_point_prompt@1
lift2.point_prompt_molmo@1
lift2.get_navigation_pose@1
lift2.get_sam3_mask@1
lift2.get_object_pose@1
lift2.sample_grasp_pose@1
lift2.grasp_object@1
lift2.get_current_joint_positions@1
lift2.get_current_eef_pose@1
lift2.get_robot_relative_eef_pose@1
lift2.solve_ik@1
lift2.move_to_joint_positions@1
lift2.move_hand@1
lift2.lift_arm@1
lift2.open_gripper@1
lift2.close_gripper@1
lift2.check_object_in_hand@1
lift2.get_robot_position@1
lift2.find_object_base_rotate@1
lift2.save_current_observation@1
lift2.write_video@1
lift2.move_lift@1
```

说明：

- 公共 Python 函数名保持 R1Pro 同名 API，不加 `lift2_` 前缀；Lift2 身份由 canonical ID、runtime 和 adapter 名称表达。
- `move_lift` 是 Lift2 的真实 joint4 能力，标记为 Lift2 extension，不伪装成 R1Pro torso API。
- `get_navigation_pose`、`get_robot_position` 和 `find_object_base_rotate` 是当前已进入 Tool Pool 的空间查询/旋转搜索能力，继续按已有 R1Pro 合同对齐。
- `navigate_to_pose` 明确不在上述列表中。任何旧实现即使仍在 runtime 内部，也不得被 Registry、任务或 Agent 适配层暴露。

## 4. R1Pro 功能合同与 Lift2 硬件差异

每个同名工具都以 `CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md` 中冻结的合同为准，检查以下维度：

```text
public_name
inspect.signature 和参数默认值
输入 dtype / shape / frame / quaternion order
返回 dtype / shape / tuple 结构
无检测、不可达、超时和执行失败语义
机器人动作、debug 图片和视频等副作用
服务依赖、超时和 episode 生命周期
```

允许保留的 Lift2 硬件差异只有：

- 完整关节状态为固定顺序的 20D，而不是 R1Pro 28D；
- `arm=0/1` 分别对应 Lift2 左右 6DoF arm；
- TCP 为 `left_gripper_center` / `right_gripper_center`；
- Lift2 双臂共享真实 joint4，`move_lift` 单独控制；
- Lift2 两指接触用于实现 held-object 状态；
- Contact-GraspNet 到 Lift2 TCP 使用 Lift2 实际几何补偿；
- R1Pro torso reset 在 Lift2 抓取流程中不存在，不能做 no-op 假接口。

四元数合同保持现有对齐结论：

- `move_hand`、`get_current_eef_pose`、`get_robot_relative_eef_pose`、`get_robot_position`、`sample_grasp_pose` 和 `grasp_object` 使用 XYZW；
- `solve_ik` 输入 WXYZ；
- `get_object_pose` 的物体 OBB quaternion 使用 WXYZ。

## 5. CuRobo 最终口径

R1Pro 源码中的公开 `move_hand` 使用一个 `StarterSemanticActionPrimitives` 控制器，通过 `overwrite_arm(arm)` 选择手臂，再调用 `_move_hand`。公开调用显式传入：

```text
ignore_all_obstacles=True
skip_obstacle_update=True
```

因此其工具语义是：忽略外界场景物体，保留机器人模型、自碰撞、关节限制和轨迹优化；不是为左右臂各维护一个由 CaP-X 显式管理的 MotionGen，也不是动态加载场景碰撞物。

Lift2 最终保持一个统一、串行化的 `Lift2ArmMotionPlanner`：

```text
active cspace = joint4 + left 6DoF + right 6DoF
tool frames   = left_gripper_center + right_gripper_center
```

调用 `arm=0/1` 时只约束目标手的 terminal pose，另一只手保持当前状态并参与全身自碰撞。这样实现 R1Pro 的单手调用语义，同时符合 Lift2 两臂共享平台、两臂可能互撞的实际硬件。

规划配置调整为：

- 保留 Lift2 全机碰撞球、自碰撞、关节限位、32-step TrajOpt、100 次上限和 60 秒 timeout；
- 保留左右抓持物 attachment，使被抓物参与机器人自身/双臂碰撞状态；
- 不从 Isaac 场景构建桌子、墙、物体等动态 collision world；
- 把当前 `floor_only` 改成与 R1Pro 公开行为一致的 `robot_self_only`，避免隐藏的额外外界避障语义；
- CuRobo 只替换 `move_hand`，不得改变 `solve_ik`、`move_to_joint_positions`、`grasp_object`、`lift_arm` 的既有执行流程。

## 6. 需要实施的代码修改

### 6.1 修正所有 Lift2 身份

修改 `robolab/agent_tools/tools/*.py`、任务 allowlist、profile 和测试，将全部 `r1pro.*@1` 改为 `lift2.*@1`。不提供旧 `r1pro.*` alias，避免继续保留错误身份。

将 CaP-X 适配器 `R1ProToolPoolApi` 重命名为 `Lift2ToolPoolApi`，同步修改注册名、YAML、launcher、export 和测试。不保留 R1Pro 类名 alias。

项目代码中的摘要、错误信息和普通运行时注释改为 Lift2/Tool Pool 语言。R1Pro 只留在明确的 conformance 说明中。

### 6.2 把 Tool Session 从评测/Agent 语义中抽出

将 session 生命周期整理为项目级 Lift2 Tool Session，职责固定为：

- 根据 task 的精确 tool ID allowlist 从项目 Registry 取定义；
- 计算所需服务和 capability；
- 启动项目服务；
- 创建 Lift2 runtime facade、CuRobo planner 和 capabilities；
- 绑定 `BoundToolPool`；
- 管理 episode、termination、close 和 manifest。

核心 session 不再要求 CaP-X profile，也不读取 Agent 名称。Agent profile 的支持范围检查移动到适配层连接处。

提供项目级公共创建入口，例如：

```python
session = create_lift2_tool_session(
    backend=runtime,
    tool_ids=task.agent_tools,
    output_dir=output_dir,
)
session.begin_episode()
tools = session.bound_tools.functions()
```

`BoundToolPool` 继续提供两种稳定调用方式：

```python
tools["get_env_observation"]()
pool.invoke("lift2.move_hand@1", {"target_pose": target, "arm": 0})
```

### 6.3 建立稳定的 Agent Adapter 边界

在项目侧固定只读边界：

- `BoundToolPool.functions()`：Python callable Agent；
- `BoundToolPool.specs` / manifest：function-calling、MCP 或其他 schema Agent；
- `BoundToolPool.invoke()`：统一 ID + arguments dispatch；
- episode 已结束、工具未授权、参数错误时统一 fail closed。

CaP-X 适配层只继承 CaP-X `ApiBase`，从 env 获取项目 session，再原样暴露 callables 和项目生成的文档。CaP-X 的 Lift2 low-level 只负责适配其 `BaseEnv` 生命周期到项目 runtime/session。

未来任意 Agent 只需实现同样的薄转换，不修改 task、Registry、capabilities、runtime、service 或 CuRobo。

### 6.4 删除项目对 `policies/` 的运行时依赖

`robolab/eval/tool_session.py` 当前会 hash：

```text
policies/cap-x/capx/integrations/r1pro/control.py
```

该读取必须删除。manifest 改为记录：

```text
lift2_tool_contract_sha256
lift2_tool_implementation_sha256
alignment_reference_name
alignment_reference_sha256
curobo_config_sha256
service_models
```

其中合同和实现 hash 只覆盖项目文件；R1Pro 对齐只 hash 项目内冻结的对齐报告或合同 fixture，不能读取 R1Pro 源码。

Contact-GraspNet 从：

```text
policies/cap-x/capx/third_party/contact_graspnet_pytorch
```

迁移到：

```text
third_party/contact_graspnet_pytorch
```

同时迁移 checkpoint、保留 upstream license/NOTICE、更新 `services.yaml` 和 server NOTICE。禁止 symlink 回 `policies/`，也不保留两份会独立漂移的副本。

### 6.5 修正项目直接运行入口

新增一个只依赖项目模块的示例/验收脚本，完成：

1. 启动 IsaacSim `AppLauncher`；
2. 加载 Lift2 task 并注册 RoboLab env；
3. 创建 `IsaacLift2Runtime`；
4. 从 task 的 `agent_tools` 创建项目 Tool Session；
5. reset/begin episode；
6. 通过 Python functions 直接调用观察、感知、状态、运动、夹爪和 artifact tools；
7. 展示由用户代码组合 `get_env_observation -> segment -> sample_grasp_pose -> move_hand`；
8. 正确关闭 session、runtime、服务和 simulation app。

脚本不得导入 `policies`、`capx` 或 Agent profile。其作用不是实现另一套工具，而是证明项目 Tool Pool 本身就是可用 SDK。

### 6.6 收紧 CaP-X 为纯消费者

CaP-X 路径只保留：

```text
Lift2BehaviorCodeEnv
Lift2ToolPoolApi（传输适配）
RoboLabLift2LowLevel（BaseEnv 生命周期适配）
evaluate_lift2.py（Agent launcher）
```

需要修正 Lift2 prompt 的 quaternion 文案，不能再宣称所有 Cartesian API 都使用 WXYZ。CaP-X 删除后项目不受影响；CaP-X 存在时也只能消费项目生成的 tools 和合同。

## 7. 分阶段实施与阶段检查

### 阶段 A：身份和静态合同

改动：canonical IDs、task allowlist、`Lift2ToolPoolApi`、配置、exports、测试和文档。

检查：

- Registry 中不存在任何 `r1pro.*` ID；
- Python symbol 中不存在 `R1ProToolPoolApi`；
- 24 个工具 ID 唯一，public name 唯一；
- 所有同名 API 的 signature/default 与冻结合同完全一致；
- `navigate_to_pose` 不在 Registry 和 task allowlist。

### 阶段 B：Session 与 Adapter 边界

改动：项目 session 去 Agent profile 化；提供项目公共 factory；CaP-X 和 plain-Python adapter 连接同一 pool。

检查：

- benchmark/session 创建过程不导入任何 Agent；
- CaP-X adapter 与 plain Python 对同一个 pool 暴露相同函数、签名和结果；
- unsupported、unknown、not-bound、episode closed 和 terminated motion 均 fail closed；
- Agent adapter 源码中没有机器人、感知和 planner 实现。

### 阶段 C：资产和运行时独立

改动：manifest 溯源、Contact-GraspNet 迁移、配置路径、runtime 文案和 import 边界。

检查：

- `robolab/`、`configs/` 和项目直接运行入口无 `policies/` runtime 路径；
- 所有 project service server 不导入 `capx`；
- Contact-GraspNet health、真实 checkpoint 加载和一次推理通过；
- manifest 只 hash 项目拥有的合同、实现、配置和资产信息。

### 阶段 D：功能逐项对齐

改动：按 23 个 R1Pro 同名工具逐项核对，保留 `move_lift` extension；修正任何残余的 shape、frame、failure 或 side-effect 漂移。

检查：

- observation 的 dtype/shape/Inf 处理；
- SAM3/Molmo 返回和 debug 副作用；
- OBB/GraspNet fallback/坐标转换；
- 20D joint 保持规则和 base 修改拒绝；
- XYZW/WXYZ 边界；
- 双指真实接触 held-object；
- grasp 纠偏、settle、lift 流程；
- 双图保存和四路视频输出。

### 阶段 E：CuRobo 对齐

改动：统一 planner、全身自碰撞、另一臂保持、动态 gripper lock、held-object attachment、`robot_self_only` world policy。

检查：

- 左右臂分别规划并执行；
- 另一臂保持且参与碰撞；
- 双臂互碰目标规划失败；
- 关节限位、轨迹连续性和 32-step/attempt/timeout 合同；
- 左右手各自抓持物 planning；
- 不加载桌面、墙体和任务物体 collision world；
- `solve_ik` 等其他工具行为不因 CuRobo 改造而变化。

### 阶段 F：删除 `policies/` 的独立性验收

不直接删除用户目录，而是在隔离副本或阻断 import/path 的测试环境中验证：

- `policies` 和 `capx` import 被显式禁止；
- 项目 Registry 可列出全部 24 个 tools；
- 项目 session 可按 task allowlist 创建；
- plain Python adapter 可取得函数并调用 fake runtime 单测；
- 独立 IsaacSim 脚本可在真实 Lift2 环境调用 tools；
- SAM3、Contact-GraspNet、Molmo 和 CuRobo 均不访问 `policies/`。

通过后，再运行 CaP-X 回归，证明 Agent 适配仍可用，但其存在与否不影响项目 Tool Pool。

## 8. 最终测试矩阵

必须同时通过：

1. 静态边界测试：AST/import/path 扫描、canonical ID、symbol、manifest 字段。
2. 合同测试：全部工具 signature/default/schema/返回/异常/副作用。
3. Adapter 对等测试：CaP-X 与 plain Python 使用同一 pool。
4. 服务测试：supervisor、health、client/server protocol、模型 revision 和真实推理 smoke。
5. Motion 单测：Lift2 model、frames、trajectory executor、CuRobo 配置和碰撞状态。
6. GPU planner smoke：左右臂、5 mm 目标、双臂自碰撞、attachment、gripper lock。
7. IsaacSim 集成 smoke：真实 reset、观察、状态、机械臂、夹爪、抓取和 artifact。
8. `policies/` 不可见的独立运行 smoke。
9. 原有 RoboLab baseline 回归，确保 benchmark、task success 和非 Agent 评测路径未被破坏。
10. `py_compile`、完整 pytest、`git diff --check`。

## 9. 完成标准

只有以下结果全部成立才算完成：

- 所有工具均以 `lift2.*@1` 标识，运行对象始终是 ARX Lift2；
- R1Pro 只提供冻结的功能合同参考，不参与 import、继承、文件读取、服务、资产或执行；
- 23 个同名工具在可适用维度严格对齐 R1Pro，`move_lift` 被明确标记为 Lift2 extension；
- `navigate_to_pose` 未进入本次公开 Tool Pool；
- Tool 实现、服务、CuRobo、runtime、manifest 和资产全部在项目侧闭合；
- benchmark/task 不知道当前连接的是 CaP-X 还是其他 Agent；
- 任意 Agent 通过薄适配层连接后使用同一 Tool Pool，不产生第二套行为；
- 删除或隐藏 `policies/` 后，项目自带的普通 Python 脚本仍可调用和组合全部公开 tools；
- CaP-X 重新接回时只作为消费者，功能结果与 plain Python 调用一致。
