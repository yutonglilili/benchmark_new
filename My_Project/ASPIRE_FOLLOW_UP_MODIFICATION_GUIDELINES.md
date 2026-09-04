# ASPIRE 后续修改严格指导文件

本文件是后续在 `/home/lyt/benchmark_new/My_Project` 中实现 ASPIRE 评测、任务编排、并行化和长程技能演化时必须遵守的工程约束。

任何新增代码、重构或实验脚本都必须先对照本文件。若某项需求与本文件冲突，必须先暂停实现并明确记录冲突原因，不得自行选择一个“简化版”或“折中版”流程。

## 1. 总体目标

项目要实现的是：

```text
基于项目自定义 Tool API 和 RoboLab Lift2 环境的
ASPIRE-compatible long-horizon skill evolution benchmark
```

目标不是把 ASPIRE 改写成另一个 agent 框架，也不是把已有代码 replay 包装成“满血 ASPIRE”。完整流程必须真实覆盖：

```text
任务初始化
  → Actor 从零生成 P0 / initial_code.py
  → development/debug 上的 Fix Loop
  → findings 审查与 Skill Library promotion
  → 冻结实验合同
  → Evolutionary Search 候选生成和代际评估
  → validation winner selection
  → winner freeze
  → held-out/evaluation frozen evaluation
```

## 2. 三层职责边界

### 2.1 项目 Campaign Scheduler / Evaluation Orchestrator

项目评测端负责确定性地控制：

- task 清单和 task 顺序；
- 每个 task 的 task file；
- development/debug、validation、held-out/evaluation seed partition；
- 每个阶段可见的输入和输出；
- GPU 数量、GPU 映射和资源上限；
- Isaac Sim 进程数量；
- 每个进程的并行 environment 数量；
- worker/job 并行度；
- timeout、retry、输出目录和断点策略；
- Fix Loop、EvoSearch、validation、held-out 的阶段 barrier；
- Skill Library snapshot 的输入、输出、版本和 hash；
- campaign manifest、结果聚合和最终报告。

这些配置必须来自固定的 manifest 或命令行参数，并在运行开始前冻结。调度器不得让 LLM 临时决定资源数量、seed 划分或任务顺序。

### 2.2 ASPIRE Coordinator / Actor Workflow

ASPIRE Coordinator 是实验流程协调 agent，不是 GPU 调度器。它负责：

- 按当前实验合同创建和管理 Actor 工作流；
- 让 Actor 进行 task exploration；
- 审查 Actor 生成的 `initial_code.py`、修复代码和 findings；
- 组织原生 trial evidence 的分析；
- 推进 Fix Loop；
- 审查并记录 Skill Library promotion/rejection；
- 组织 EvoSearch 候选生成、候选假设和代际演化；
- 读取 development leaderboard、trace 和 artifact；
- 执行固定规则下的 survivor/best candidate 选择；
- 组织 validation 阶段的 Fix-vs-EvoSearch 比较；
- 记录 deviation、停止条件和最终实验报告。

Coordinator 可以读取 execution contract，必须知道当前可用资源和并行限制，但不能自行实现或临时改变底层资源调度。

### 2.3 ASPIRE Native Runtime

现有 ASPIRE runtime 负责：

- `launch`、`runner`、`trial` 生命周期；
- simulator reset 和 seed/instance 映射；
- 初始 code block 执行；
- multi-turn feedback 和 regeneration；
- trial timeout、重试和终止语义；
- reward、task completion、stderr/stdout；
- trace、video、keyframe 和其他 artifact；
- frozen program replay。

不得在项目调度器中复制 `_run_single_trial()` 或重新实现其内部状态机。

## 3. Coordinator 不是硬件调度器

不得要求顶层 Coordinator 自己规划或动态决定：

- 使用几张 GPU；
- 启动多少 Isaac Sim 进程；
- 启动多少 worker；
- 一个 Isaac Sim 进程创建多少 environment；
- 哪个 worker 分配到哪张 GPU；
- CUDA、端口、显存、视频缓存或进程隔离策略；
- 任务的实际执行顺序；
- development、validation、evaluation seed 的边界。

这些必须由项目 Scheduler 在启动 Coordinator 前确定，并通过不可变的 execution contract 传递给 Coordinator。

Coordinator 可以知道以下约束：

```text
GPU count: 1
Isaac process count: 1
environment slots: 4
maximum concurrent jobs: 4
generation barrier: required
library writes during evaluation: forbidden
```

但具体的 multiprocessing、Isaac vectorized environment、queue、partial reset、timeout recovery 和 artifact isolation 必须由执行 backend 实现。

## 4. 项目任务和实验设计的接入方式

每个项目 task 必须通过 task manifest 接入，而不是散落在脚本中的隐式默认值。

推荐 manifest 结构：

```yaml
schema_version: 1
suite: robolab_lift2
tasks:
  - task_id: apple_plate
    task_file: robolab/tasks/apple_plate.py
    development_seeds: [51, 52, 53]
    validation_seeds: [66, 67]
    evaluation_seeds: [1, 2, 3]

execution:
  gpu_ids: [0]
  isaac_processes: 1
  envs_per_process: 1
  max_parallel_jobs: 1

protocol:
  fix_loop: true
  evolutionary_search: true
  candidates_per_generation: 8
  max_generations: 5
```

正式实验使用的 seed 数量必须由 benchmark 合同明确指定。脚本不得凭空把 `[1, 2, 3]`、`[51, ..., 65]` 或其他范围当作全局固定真值。

你的任务顺序和跨任务 Skill Library 设计可以接入 ASPIRE，但应被明确标记为：

```text
ASPIRE-compatible project benchmark protocol
```

不能未经说明地声称它是论文原实验的逐字复现。若 task 顺序、seed partition、library 更新时机或阶段设计与论文不同，必须在 campaign manifest 和最终报告中记录为项目协议扩展。

## 5. 任务级完整流程要求

### Stage 0：P0 生成

- P0 必须由当前项目对应的 ASPIRE Actor/Coordinator workflow 在 task exploration 阶段生成；
- P0 的文件名和来源应明确记录为 `initial_code.py`；
- P0 不能由 evaluator 根据某个失败 trial 隐式推断；
- P0 不能由随机 seed 或 replay helper 自动伪造；
- Actor workspace、prompt、model、budget 和输入 library 必须记录。

### Stage 1：Fix Loop

- Actor 只能访问 manifest 允许的 development/debug seeds；
- 每次 replay 必须经过 ASPIRE native launch/runner/trial；
- Actor 根据 trace、summary、video、tool trace 和错误证据修改代码；
- Coordinator 审查 findings，而不是项目 evaluator 自己“猜测”代码修复；
- 每轮代码、每个 seed 的结果和 evidence 必须保存；
- Fix Loop 结束后生成明确的 `fix_code.py`；
- validation 和 held-out evidence 不得泄漏到 Fix Loop。

### Skill Library Promotion

- Actor 不得直接写共享 Skill Library；
- 只有 Coordinator 能审查并记录 promotion/rejection；
- promotion 必须基于 development evidence、公开 Tool API 和可迁移模式；
- 不得 promotion instance-specific 坐标、seed-specific 常量或 hidden state；
- promotion 完成后必须生成新的 library snapshot 和 hash；
- 并行 worker 不能竞争写入同一个 working library。

### Stage 2：Evolutionary Search

- candidate_A 必须是 Fix Loop policy 的原样副本；
- 其他 candidate 必须由 EvoSearch Actor 生成，并记录假设、父代和差异；
- K 个候选必须在同一 development partition 上真实执行；
- candidate evaluation 不得偷偷嵌套另一套 agent multi-turn loop；
- 每一代所有 candidate/seed job 完成后才允许生成下一代；
- 下一代不能因为某个 worker 先完成就提前启动；
- leaderboard、trace、候选 hash 和淘汰原因必须保存；
- validation/evaluation seed 不得用于候选生成或 EvoSearch 修复；
- EvoSearch 不能被简化为“只生成一次候选然后静态选代码”。

### Validation

- Fix Loop policy 和 EvoSearch best policy 必须在同一 validation partition 上比较；
- validation 结果只能用于 winner selection；
- validation 开始后不得修复 candidate、更新 library 或改变实验合同；
- winner 选择规则必须是固定、可复现并写入 `winner-record.json`；
- 不能无条件默认选择 EvoSearch 结果。

### Held-out / Evaluation

- winner 必须先冻结代码、library、ToolSpec、prompt、model、budget 和 manifest hash；
- held-out/evaluation 阶段只能执行冻结代码；
- 禁止 agent regeneration；
- 禁止 library update；
- 禁止读取其他 evaluation instance 的详细 trace、代码或诊断；
- 所有实例必须进入最终 denominator，失败、超时和 infrastructure error 都要记录。

## 6. Tool API 的绝对边界

Lift2 agent 能看到的 API 只能来自项目定义的 tool registry：

```text
task.agent_tools
  → BoundToolPool
  → Lift2ToolSession
  → Lift2ToolPoolApi
  → render_bound_tool_docs()
  → generated Python functions
```

后续任何适配层都必须：

- 使用项目当前的 tool selection 和 allow-list；
- 使用 `ASPIRE_LIFT2_PROFILE` 及其校验逻辑；
- 保留 tool name、参数、返回值、权限边界和 docstring；
- 保存并校验 `agent_tool_manifest.json`；
- 保存并校验 `tool_contract_validation.json`；
- 保持 `expose_backend_globals=False`。

绝对禁止：

- 把 Franka、LIBERO、R1Pro 或 Robosuite API 混入 Lift2；
- 在 adapter、YAML、prompt-context 或 evaluator 中重新定义同名工具；
- 添加未经过 registry 校验的函数别名；
- 把 `env`、`APIS`、Isaac 对象或 RoboLab backend 暴露给 generated code；
- 用 simulator ground truth 绕过公开 Tool API；
- 因为并行化而复制一套 tool session 或 tool contract。

## 7. ASPIRE 源码修改边界

当前 `policies/ASPIRE` 是：

```text
上游 ASPIRE
  + 当前项目 Lift2 environment delta
  + 项目 Tool API delta
  + 项目代码执行隔离 delta
  + 项目视频/结果记录 delta
  + Lift2 runbook delta
```

因此不得使用原始 ASPIRE checkout 覆盖当前 `policies/ASPIRE`。

原则上保持以下内容不变：

- agent 架构；
- agent prompt 和代码生成协议；
- Tool API contract；
- `launch`、`runner`、`trial` 的内部语义；
- `_run_single_trial()` 的 reset、code block、feedback、regeneration 流程；
- timeout/retry 语义；
- trace、reward、artifact 语义；
- EvoSearch 候选真实执行和排序语义。

允许新增或修改的内容仅限于：

- task manifest 解析；
- task/instance 到 ASPIRE trial 的映射；
- 项目环境注册；
- 项目 Tool API 注册和运行时校验；
- 输出目录和结果 schema 转换；
- Coordinator/Actor workflow 的适配入口；
- 执行 backend 的资源调度；
- 单 GPU 多环境的底层执行实现。

若确实必须修改 vendored ASPIRE 文件，必须同时提交：

1. 修改前后的差异说明；
2. 该修改属于现有 Lift2 delta 还是新增 delta 的说明；
3. 对上游协议语义是否有影响的说明；
4. 单元测试和 native trial 回归测试；
5. tool manifest、seed mapping 和 artifact 兼容性验证。

不能以“方便调度”“减少代码”“先跑起来”为理由修改 agent、tool 或 trial 核心语义。

## 8. 并行化要求

### 默认安全模式

默认配置必须是：

```text
one task at a time
one Isaac Sim process
one environment slot
one active Actor/simulator context
```

在没有完成资源隔离验证前，不得默认打开多进程或多环境。

### 多 worker 模式

如果启用多个 worker，必须验证：

- GPU 显存上限；
- CUDA device mapping；
- Isaac 生命周期隔离；
- perception/model service 端口隔离；
- output/artifact 路径隔离；
- conversation、code、tool session 和 trace 隔离；
- timeout/retry 不会污染其他 job；
- 并行结果与串行结果语义一致。

### 单 Isaac Sim 多环境模式

后续可以将执行 backend 升级为：

```text
one GPU
one Isaac Sim process
multiple isolated environments
```

但每个 environment slot 必须独立拥有：

- episode state；
- task instance/seed；
- agent context；
- generated code；
- tool session；
- trace；
- video/artifact；
- timeout/retry state。

多环境 backend 只能替换执行层，不能改变上层 ASPIRE agent、tool contract、trial 语义或阶段 barrier。

## 9. 必须保留的阶段 barrier

以下 barrier 不能被并行队列打散：

```text
Fix Loop round barrier
Skill promotion barrier
Skill Library freeze barrier
EvoSearch generation barrier
Validation barrier
Winner freeze barrier
Held-out evaluation barrier
```

任何 worker 先完成都不能绕过 barrier 推进下一个阶段。

## 10. 最低验收标准

一次运行只有在以下条件全部满足时，才能称为“完整 ASPIRE-compatible task run”：

1. 有固定且经过校验的 task manifest；
2. P0 明确来自 Actor 的 `initial_code.py`；
3. development/debug partition 与 validation/evaluation partition 不重叠；
4. Fix Loop 的每轮代码、seed 结果和 evidence 完整保存；
5. Skill Library promotion/rejection 有 Coordinator 记录；
6. frozen library、ToolSpec、prompt、budget 和 manifest hash 完整保存；
7. EvoSearch 真实生成并执行 K 个候选；
8. 每一代有完整 leaderboard、trace 和 generation barrier；
9. Fix policy 与 EvoSearch policy 在 validation 上比较；
10. winner 选择规则固定且有记录；
11. held-out/evaluation 使用冻结代码，不发生 regeneration 或 library update；
12. 所有 trial、timeout、失败和 infrastructure error 都计入结果；
13. 生成代码只使用项目 Tool API；
14. native ASPIRE trial 语义未被适配层复制或篡改；
15. 运行结果可以在相同 manifest、代码 hash 和配置下复现。

若其中任何一项不满足，结果必须标记为 partial、baseline、native-only 或 invalid，不能标记为 full ASPIRE。

## 11. 实施顺序

必须按以下顺序推进：

### Phase 0：只读审计

- 固定上游 ASPIRE 与当前项目 Lift2 delta 的版本；
- 审计 native launcher/runner/trial；
- 审计当前 `.claude/lift2` runbook；
- 审计项目 Tool API 和 manifest；
- 确认哪些组件属于 Actor/Coordinator，哪些属于 Python runtime。

### Phase 1：真实 Coordinator/Actor 适配

- 不改变 agent/tool/trial 核心；
- 创建 campaign workspace 和 Actor workspace；
- 把当前 Lift2 runbook 接到项目 task manifest；
- 让 Actor 真正生成 P0；
- 先完成一个 task 的完整 development Fix Loop。

### Phase 2：Skill Library 和冻结

- 接入 Coordinator promotion/rejection；
- 实现 snapshot/hash/freeze barrier；
- 验证 evaluation 期间 library 不可写。

### Phase 3：EvoSearch

- 接入当前 Lift2 EvoSearch runbook；
- candidate_A 使用 Fix Loop policy；
- 实现 K 个 candidate、development 执行、generation barrier 和 winner；
- 不将 LIBERO 专用 evaluator 直接当作 Lift2 evaluator。

### Phase 4：Validation 和 Held-out

- 固定比较 Fix-vs-EvoSearch；
- 生成 winner-record；
- 冻结 winner；
- 完成 held-out/evaluation 全量执行和报告。

### Phase 5：并行 backend

- 先保证单进程语义正确；
- 再实现多 worker 或单 Isaac 多环境；
- 做并行/串行一致性回归；
- 最后才提升并行度。

## 12. 结论

正确的目标架构是：

```text
项目 Campaign Scheduler
    控制 task、seed、顺序、GPU、worker、env、并行度和 barrier

ASPIRE Coordinator/Actor
    执行 task exploration、P0、Fix Loop、Skill promotion、EvoSearch 和 winner selection

ASPIRE Native Runtime
    执行真实 trial、code block、feedback、regeneration、trace 和 artifact

项目 Tool API
    作为 generated code 唯一可见的工具接口
```

后续任何实现都必须同时满足：

```text
项目评测端确定性控制实验边界
ASPIRE 保留原生 agent/workflow/trial 语义
项目 Tool API 不被上游 API 覆盖
完整流程从 P0 真实生成开始
并行只发生在执行 backend
阶段之间保留不可绕过的 barrier
```

