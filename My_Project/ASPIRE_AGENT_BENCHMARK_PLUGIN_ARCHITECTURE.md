# CaP-X / ASPIRE Lift2 Agent Benchmark Plugin Architecture

状态：当前架构说明（2026-09-01）

本文档是 CaP-X / ASPIRE Lift2 适配、运行时所有权、正式入口、实施状态和验收
边界的唯一架构说明。不存在并行维护的旧合同、兼容入口或第二份实施方案。

## 1. 架构目标

CaP-X 和 ASPIRE 都运行 vendored 原生 Agent 架构，但两者只能控制当前项目的
Lift2 环境，并且只看到当前任务声明的项目 Tool API：

```text
scripts/run_evaluation.sh
  -> lyt_isaac50 Python 3.11
  -> scripts/evaluate.py
     ├── architecture=capx
     │   -> policies/capx_family/evaluate_lift2.py
     │   -> policies/cap-x native launch/runner/trial/CaP-Agent0
     │
     └── architecture=aspire
         -> policies/aspire_family/evaluate.py
         -> policies/ASPIRE native launch/runner/trial
         -> .claude/lift2 Coordinator/Actor protocol

Both:
  -> family Lift2CodeEnv / low-level adapter
  -> family Lift2ToolPoolApi
  -> project Lift2ToolSession
  -> project BoundToolPool selected by task.agent_tools
  -> project Tool implementations
  -> IsaacLift2Runtime / Lift2 robot / RoboLab task
```

完整 Agent 架构不表示恢复官方 Franka、R1Pro、LIBERO、Robosuite 或 BEHAVIOR
机器人 API。机器人、任务、相机、reset/success 和 Tool 语义全部由当前项目
拥有。

## 2. Shared Project Layer

唯一 Tool 语义来源：

```text
robolab/agent_tools/
robolab/eval/tool_session.py
robolab/core/capabilities/lift2.py
robolab/core/runtime/isaac_lift2.py
configs/agent_tools/contracts/lift2_tool_contract.json
```

任务选择流程必须 fail closed：

```text
literal task.agent_tools
  -> project registry validation
  -> family profile support validation
  -> exact ordered BoundToolPool
```

family profile 只能验证支持范围，不能交集裁剪、改名、替换 ToolSpec 或增加静态
helper。两个 family adapter 的职责仅有：

- 从 low-level environment 取得同一个项目 `BoundToolPool`；
- 暴露 `BoundToolPool.functions()`；
- 从 `BoundToolPool.specs` 渲染 canonical docs。

`robolab` 不得 import CaP-X、ASPIRE 或 family policy；跨 Agent 比较位于
`policies/agent_tool_preflight.py`，保持单向依赖。

## 3. CaP-X Plugin

正式路径：

```text
policies/capx_family/evaluate_lift2.py
  -> register RoboLab Lift2 scene/runtime
  -> configure capx.envs.simulators.lift2_robolab
  -> register capx.integrations.lift2.Lift2ToolPoolApi
  -> call policies/cap-x native LaunchArgs/main
```

保留的 CaP-X 推理组件包括原生 code generation、CaP-Agent0、多轮、visual/image/
video feedback、单/多模型 ensemble、原生 trial、trace、video、summary 和 artifact。

本 benchmark 明确不运行：

- CaP-X RL/GRPO；
- Web UI；
- CaP-X skill accumulation 或自动技能库演化；
- reduced/static helper Tool layer。

正式 Lift2 config 强制 `evolve_skill_library=false`、
`skill_library_path=null`。Agent Tool 集合仍完全由当前 task 决定，不替换成所谓
“最少组合”。

## 4. ASPIRE Plugin

执行层：

```text
policies/aspire_family/evaluate.py
  -> register RoboLab Lift2 scene/runtime
  -> configure aspire.sim.cap.envs.simulators.lift2_robolab
  -> register aspire.sim.cap.integrations.lift2.Lift2ToolPoolApi
  -> generate run-local aspire_task_config.yaml
  -> call vendored aspire.sim.cap.envs.launch
  -> native runner/trial/recorder
```

family bootstrap 不实现 Fix Loop、EvoSearch、candidate generation、trace diagnosis
或 promotion。完整协议仍由 vendored Lift2 runbook 驱动：

```text
policies/ASPIRE/aspire/sim/.claude/lift2/fix-loop/
policies/ASPIRE/aspire/sim/.claude/lift2/evosearch/
```

Fix Loop 保留 Coordinator/Actor、development、promotion review、freeze barrier、
fresh-context held-out isolation。EvoSearch 保留 K=8 candidates、development trace
反馈、top-survivor evolution、promotion/freeze、Fix-vs-Evo validation selection 和
held-out winner evaluation。

项目外层只负责启动和输入适配，不保留另一套 Coordinator、协议状态机或兼容
转发入口。

## 5. Instance Contract

两边使用同一显式 CLI：

```bash
--instance-ids 7 42 105
```

trial N 对应列表第 N 项。low-level adapter 把真实 ID 同时传入 reset seed 和
`options["instance_id"]`，并写：

```json
{
  "architecture": "capx-or-aspire",
  "configured_instance_ids": [7, 42, 105],
  "trials": [
    {"trial": 1, "instance_id": 7},
    {"trial": 2, "instance_id": 42},
    {"trial": 3, "instance_id": 105}
  ]
}
```

重复 ID 或 `total_trials` 与 ID 数量不一致会在启动前失败。

## 6. Tool Contract Preflight

两个 evaluator 在 Isaac 启动前生成 `preflight_report.json`，比较：

- exact ordered canonical Tool IDs；
- full ToolSpec manifests；
- public names and Python signatures；
- rendered canonical docs hash；
- project Tool schema hash；
- task/service config hashes；
- Python executable/version and common evaluation context。

实际 `Lift2ToolSession` 创建后，low-level adapter 在任何 Agent Tool 使用前把
`agent_tool_manifest.json` 与预检结果再次比对，并写
`tool_contract_validation.json`。这一步防止仅静态 profile 相同、运行时绑定却
漂移。

## 7. Formal Interpreter And Common Inputs

Host 正式入口默认：

```text
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python
Python 3.11
```

Rootful 容器明确传容器内 Isaac Python。对同一次比较，CaP-X 和 ASPIRE 必须使用
相同：

```text
task file
ordered instance IDs
service config
model/server
evaluation mode
output policy
```

ASPIRE 的 `protocol` 字段用于隔离 native、Fix Loop、EvoSearch development、
validation 和 held-out，不是改变 Tool API 的开关。

## 8. Result Boundary

两边均保留原生 summary/traces/videos，同时增加项目
`benchmark_results.json`。聚合 schema v2：

```text
architectures
  -> architecture
    -> protocols
      -> protocol
        -> tasks
          -> task
            -> trials
```

同名 task 的不同 Agent 不能合并；同一个 ASPIRE task 的 Fix Loop、EvoSearch
development、validation 和 held-out 也不能合并。失败和缺失 trial 必须保留并
明确标记，不能按成功写入。

## 9. Implementation Status

当前代码已完成：当前 Tool API 合同、对称 instance mapping、统一评测参数、固定
Python、完整 Fix Loop/EvoSearch runbook、结构化结果隔离、静态与运行时 ToolSpec
一致性检查。CaP-X 的 RL、Web UI 和 skill accumulation 不属于本次评测范围，未被
列为完整性缺口。

仓库只保留以下正式事实来源：

```text
ASPIRE_AGENT_BENCHMARK_PLUGIN_ARCHITECTURE.md
configs/agent_tools/contracts/lift2_tool_contract.json
policies/cap-x/capx/integrations/lift2/control.py
policies/ASPIRE/aspire/sim/cap/integrations/lift2/control.py
policies/ASPIRE/aspire/sim/.claude/lift2/
```

CaP-X 参数差异仅记录于 `audits/capx_parameter_deltas.yaml`，不在本轮清理中自动
恢复或修改。

## 10. Verification Boundary

无服务验收包括完整 pytest、原版 ASPIRE 轻量协议测试、compileall、shell syntax
和 `git diff --check`。这些只证明代码、合同和协议辅助层一致。

服务由用户启动后还必须分别完成：

1. CaP-X native Agent Lift2 smoke；
2. ASPIRE Fix Loop Lift2 smoke；
3. ASPIRE EvoSearch development/validation/held-out Lift2 smoke。

手写 frozen code、静态 preflight 或 pytest 不能代替真实 Agent smoke。
