# 面向 Cap-X 与 ASPIRE 的解耦式具身 Agent Benchmark 架构方案

版本：v1.0（2026-08-31）  
适用仓库：`/home/lyt/benchmark_new/My_Project`  
目标平台：RoboLab / Isaac Lab / Lift2  
目标方法：CaP-X、ASPIRE，以及后续可插拔的脚本 Agent、VLA Agent、远程 Agent

## 0. 结论摘要

本项目不应把“ASPIRE 接入”实现成一个调用 `aspire.sim.cap.envs.launch` 的额外入口。正确目标是建立一个独立于 Agent 架构的 benchmark core，然后把 CaP-X 和 ASPIRE 都实现为这个 core 上的 `AgentBackend + Protocol` 插件。

目标依赖关系应当是：

```text
Benchmark Core（任务、实例、环境、episode、结果、artifact）
        ↑                         ↑
        │                         │
Agent Backend                  Protocol Engine
  ├── capx                        ├── baseline
  ├── aspire                      ├── aspire_fix_loop
  ├── pi0                         ├── aspire_evosearch
  └── future agents               └── aspire_skill_build_transfer
        │                         │
        └──────────────┬──────────┘
                       ↓
             RoboLab Environment Adapter
                       ↓
                 Isaac Lab / Lift2
```

其中：

- RoboLab 负责任务、场景、物理、观测、动作、成功判定和底层 tool API；
- ASPIRE/CaP-X 负责各自的 agent 行为和实验协议；
- Benchmark Core 负责公平的 episode 生命周期、实例切分、调度、结果 schema、视频、trace 和聚合；
- Protocol Engine 负责“单次执行”之外的修复、演化、skill 晋升、冻结和跨任务验证。

当前代码已经部分具备 `RoboLab Environment Adapter` 和 ASPIRE native trial runner，但还没有完整实现上面的 `Benchmark Core + ASPIRE Protocol Engine`。这就是目前只有单 trial/campaign smoke test、没有完整 ASPIRE 闭环的根本原因。

---

## 1. 设计目标与不可妥协的约束

### 1.1 评测目标

本 benchmark 计划使用 15 个任务，评测以下能力：

1. **单任务执行能力**：在相同任务和实例上，成功率、尝试次数、代码 block 数、工具调用数和耗时如何。
2. **任务内自进化能力**：失败后能否通过诊断、修复和验证提高成功率并减少重复尝试。
3. **Evolutionary Search 能力**：多个不同程序候选能否并行竞争，并通过 generation-level selection 找到更好的程序。
4. **Skill 累积能力**：前面任务产生的经验能否被压缩为可复用 skill。
5. **Skill 复用能力**：后续 task 是否真正检索并使用了已晋升 skill，而不是仅仅加载了一个空文件。
6. **跨任务泛化能力**：前 9 个 source tasks 冻结 skill library 后，后 6 个 target tasks 的表现是否提高。
7. **效率和稳定性**：成功率提高是否伴随更少的 regeneration、tool call、token、墙钟时间和失败重试。

### 1.2 公平性约束

所有待测 Agent 必须在以下项目上保持一致：

- 同一个 task manifest；
- 同一个 `instance_id` 集合和随机化配置；
- 同一个场景资产版本和机器人版本；
- 同一个 success predicate；
- 同一个 episode timeout 和 retry policy；
- 同一套允许暴露给 agent 的 tool API；
- 同一个模型服务版本、temperature、token budget 和推理参数；
- 同样的视频、trace 和结果保存规则。

Agent 可以不同的只有：

- agent 的内部推理/调度逻辑；
- 是否有 coordinator/actor；
- 是否使用 Fix Loop/Evolutionary Search/Skill Library；
- agent 自己的模型 prompt 和程序生成策略。

### 1.3 禁止的耦合

以下耦合必须禁止：

- 任务文件中直接判断当前 agent 是 CaP-X 还是 ASPIRE；
- Benchmark runner 中出现 `if policy == "aspire"` 的物理控制特例；
- Agent 直接访问 Isaac/USD ground truth；
- Cap-X 和 ASPIRE 各自复制一套 Lift2 tool implementation；
- 成功判定由 agent 自己返回，而不是由环境的 task evaluator 决定；
- 用文件是否存在、子进程 `returncode == 0` 或 `sandboxrc == 0` 代替任务成功判断。

---

## 2. 从开源 benchmark 得到的架构原则

本方案参考了 ManiSkill 3、RoboCasa/RoboCasa365、LIBERO 以及 AgentBench 等开源项目的共同设计，而不是照搬某一个仓库。

| 参考项目 | 可借鉴的模式 | 对本项目的含义 |
|---|---|---|
| [ManiSkill](https://github.com/haosulab/ManiSkill) | 环境注册表、标准 `reset(seed)`/`step(action)`、任务 ID 和统一 episode 接口 | 任务和环境必须通过稳定 ID 和 adapter 暴露，Agent 不应知道 Isaac 内部类名 |
| [RoboCasa](https://github.com/robocasa/robocasa) | 大量 task/scene 组合、配置驱动的 benchmark、统一评测入口 | 15 个任务要由 manifest 驱动，不能为每个 Agent 写一套任务循环 |
| LIBERO/ASPIRE 原版 | debug/held-out 严格隔离，任务级 subagent，Coordinator 只在 barrier 后更新共享 skill | 必须把 instance split 和 stage barrier 变成机器可执行状态机 |
| [AgentBench](https://github.com/THUDM/AgentBench) | task adapter、统一 evaluator、模型/任务组合配置、结构化结果 | Agent backend 和任务 evaluator 通过显式 contract 连接，结果可以跨模型聚合 |
| 常见多任务评测 harness | 每个 run 有唯一 timestamp、manifest、config snapshot、result schema 和 resume 状态 | 输出必须可追踪、可恢复、可比较，不能依赖散落的日志文件 |

关键共同点是：

```text
task/environment adapter ≠ agent implementation ≠ benchmark protocol ≠ result aggregation
```

ASPIRE 原版也符合这个思想，只是它的高层 Coordinator 很多时候通过 `.claude` runbook、subagent prompt 和独立脚本完成，而不是全部封装成一个 Python 函数。

---

## 3. 当前仓库的真实基线

### 3.1 已有且应保留的部分

当前仓库已经有较好的基础设施：

```text
robolab/tasks/*.py
robolab/registrations/full_scene.py
robolab/core/runtime/*
robolab/agent_tools/*
robolab/eval/agent.py
robolab/eval/episode.py
robolab/eval/runner.py
robolab/eval/benchmark_results.py
policies/capx_family/*
policies/aspire_family/bridge.py
policies/aspire_family/tool_adapter.py
policies/ASPIRE/aspire/sim/cap/envs/{launch,runner,trial}.py
```

应继续保留并作为稳定底层：

- RoboLab 任务定义和 scene registration；
- `robolab.agent_tools` 中定义的 tool registry、contract、diagnostic 和 session；
- Lift2 runtime、navigation、IK、grasp、observation；
- CaP-X 当前通过测试的执行链；
- ASPIRE 原生 trial runner 的 timeout、multi-turn、trace 和 recorder。

### 3.2 当前 ASPIRE 接入不是完整闭环的原因

当前 `policies/aspire_family/coordinator.py` 是一个新写的简化 campaign layer。它可以：

```text
顺序启动 task
→ 传递 snapshot 路径
→ 调用 ASPIRE native trial
→ 写 campaign_state.json
```

但它没有等价实现原版的：

```text
Actor/subagent dispatch
→ debug replay
→ failure diagnosis
→ findings.md
→ fix_code.py
→ held-out Stage 2
→ candidate population
→ generation selection
→ skill admission/promotion
→ frozen transfer evaluation
```

此外，当前已暴露出几个必须修复的基础问题：

1. coordinator 使用的 base output path 与 ASPIRE native runner 插入 model 后的实际路径不一致，导致 `stage1_code` 可能为 `null`，成功检测和 skill extraction 可能失效。
2. `returncode == 0` 与 `taskcompleted_1` 没有统一成一个结果判定 contract。
3. `tool_trace.jsonl`、视频和 trial summary 没有完全统一到同一个 episode artifact 目录。
4. timeout 时并不是所有 trial 都能保存 native per-turn/combined 视频。
5. 当前 campaign 只给了 `debug_instances: [1]`，没有真正的 debug/held-out split，也没有随机化实例。
6. 当前 snapshot 只是空 JSON；prompt 读取链路执行过，但没有实际 skill 被使用。
7. `skill_build` 不是 Fix Loop，也不是 Evolutionary Search。

这些问题必须在开始大规模 15-task 实验前修完，否则后续结果无法解释。

---

## 4. 目标项目目录结构

建议新增一个与 `policies/` 平行的 benchmark core，而不是继续把所有逻辑堆到 `policies/aspire_family/coordinator.py`：

```text
My_Project/
├── benchmark/
│   ├── schema.py                 # TaskSpec / InstanceSpec / RunSpec / Result schema
│   ├── catalog.py                # task registry and manifest loader
│   ├── env_api.py                # EnvironmentAdapter contract
│   ├── episode.py                # one deterministic episode lifecycle
│   ├── trial.py                  # one agent program/action trial
│   ├── runner.py                 # sequential/batched/parallel episode runner
│   ├── scheduler.py              # queue, GPU lease, stage barrier, resume
│   ├── artifacts.py              # atomic artifact paths and writers
│   ├── results.py                # normalized result schema and aggregation
│   ├── validation.py             # protocol and fairness checks
│   └── cli.py                    # unified benchmark entrypoint
│
├── adapters/
│   ├── robolab_lift2.py          # task/instance/env adapter
│   ├── aspire_trial.py           # ASPIRE native runner adapter
│   └── capx_trial.py             # CaP-X trial adapter
│
├── agents/
│   ├── base.py                   # AgentBackend contract
│   ├── capx.py                   # CaP-X single-agent backend
│   ├── aspire_actor.py           # ASPIRE Actor backend
│   └── oracle/scripted.py        # optional controls for sanity checks
│
├── protocols/
│   ├── baseline.py               # one-shot baseline
│   ├── aspire_fix_loop.py        # task-local repair protocol
│   ├── aspire_evosearch.py       # population/generation protocol
│   ├── aspire_skill_build.py     # source-task accumulation protocol
│   └── aspire_transfer.py        # frozen-library target evaluation
│
├── skills/
│   ├── schema.py                 # skill record, evidence, admission state
│   ├── store.py                  # versioned immutable snapshots
│   ├── extractor.py              # findings/code → candidate skill
│   ├── reviewer.py               # coordinator admission gate
│   └── retriever.py              # task prompt/context retrieval
│
├── manifests/
│   ├── tasks_15.yaml
│   ├── experiments.yaml
│   └── agents.yaml
│
├── outputs/
│   └── <benchmark>/<experiment>/run_<timestamp>/...
│
└── policies/
    ├── capx_family/              # 保持已有 CaP-X 兼容入口
    └── aspire_family/            # 仅保留薄 adapter/compat entrypoint
```

原则是：`policies/aspire_family` 不再承担整个 benchmark 的生命周期管理；它只负责将 ASPIRE native trial 和 RoboLab 接口接到 `benchmark/` 的 contract。

---

## 5. 四个必须稳定的核心 contract

### 5.1 Task/Instance contract

任务定义只描述任务，不描述 agent：

```python
@dataclass(frozen=True)
class InstanceSpec:
    instance_id: str              # 稳定 ID，例如 apple_plate__debug_001
    seed: int | None              # 若有随机化则必须显式记录
    scene_variant: str | None     # 场景变体/资产版本
    split: Literal["debug", "validation", "heldout"]

@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    task_file: Path
    instruction: str
    instances: tuple[InstanceSpec, ...]
    success_predicate_version: str
    allowed_tool_profile: str
```

`instance_id` 是结果和视频的唯一归属键。不能仅使用 `trial_01`，因为同一个 trial index 在不同 stage、不同代码、不同 scene 下含义不同。

### 5.2 EnvironmentAdapter contract

```python
class EnvironmentAdapter(Protocol):
    def create(self, task: TaskSpec, instance: InstanceSpec, *, device: str): ...
    def reset(self, env, instance: InstanceSpec): ...
    def step(self, env, action_or_program): ...
    def observe(self, env) -> Observation: ...
    def evaluate(self, env) -> SuccessResult: ...
    def capture_video(self, env) -> VideoCapture: ...
    def close(self, env): ...
```

RoboLab adapter 负责：

- 读取 `robolab/tasks/*.py`；
- 注册完整 scene；
- 解析 Lift2 action/observation schema；
- 创建和 reset Isaac 环境；
- 绑定 benchmark instance 到 seed/scene variant；
- 提供环境定义的 success predicate；
- 提供 camera、state、trace 的采集接口。

ASPIRE 和 CaP-X 不应各自重新实现这些内容。

### 5.3 AgentBackend contract

```python
class AgentBackend(Protocol):
    name: str

    def prepare(self, run_context: RunContext) -> None: ...
    def generate(self, observation: Observation, context: AgentContext) -> Program: ...
    def execute(self, program: Program, episode: EpisodeHandle) -> ExecutionResult: ...
    def update_after_trial(self, result: ExecutionResult) -> None: ...
    def finalize(self) -> None: ...
```

更实际的拆法是：

```text
AgentBackend       = 如何生成/执行一个程序
Protocol           = 何时生成、何时修复、何时选择、何时冻结
EnvironmentAdapter = 在哪里执行以及如何判定成功
```

CaP-X backend 可以包装现有 `policies/capx_family`。ASPIRE backend 应包装现有 ASPIRE native trial，而不是重新复制 tool 或 simulator。

### 5.4 Result/Artifact contract

每一次 episode 必须生成一个结构化 `EpisodeResult`：

```json
{
  "schema_version": 2,
  "run_id": "run_20260831_120000",
  "experiment_id": "aspire_skill_build_v1",
  "agent": {"name": "aspire", "model": "gpt-5.4", "git_commit": "..."},
  "task_id": "open_airfryer",
  "instance_id": "open_airfryer__debug_001",
  "split": "debug",
  "stage": "stage1_generate",
  "attempt": 0,
  "success": false,
  "task_completed": false,
  "reward": 0.0,
  "termination": "timeout|agent_finish|success|error",
  "sandbox_returncode": 0,
  "num_code_blocks": 2,
  "num_regenerations": 1,
  "num_finishes": 1,
  "tool_calls": 40,
  "elapsed_s": 177.4,
  "artifacts": {
    "program": ".../code.py",
    "trace": ".../trace.jsonl",
    "summary": ".../summary.json",
    "video_combined": ".../video_combined_ego.mp4",
    "video_turns": [".../video_turn_00_ego.mp4"]
  }
}
```

`termination` 必须显式区分：

```text
success
agent_finish
timeout
environment_error
tool_error
watchdog_kill
```

这样才能回答“为什么结束”，不能依赖人从 summary 文本猜测。

---

## 6. 输出布局和保存规则

每次 benchmark run 必须有唯一 timestamp，不允许把 campaign 永久写到固定的 `outputs/aspire_lift2_3tasks` 根目录：

```text
outputs/
└── unified_benchmark/
    └── aspire_skill_build_v1/
        └── run_20260831_120000/
            ├── run_manifest.json
            ├── environment_manifest.json
            ├── agent_manifest.json
            ├── protocol_manifest.json
            ├── campaign_state.json
            ├── campaign_summary.json
            ├── skills/
            │   ├── library-N0.json
            │   ├── library-N1.json
            │   ├── library-N2.json
            │   └── promotion_ledger.jsonl
            ├── tasks/
            │   └── open_airfryer/
            │       ├── task_manifest.json
            │       ├── stage1_generate/
            │       │   └── instance_open_airfryer__debug_001/
            │       │       ├── episode_result.json
            │       │       ├── code.py
            │       │       ├── all_responses.json
            │       │       ├── trace.jsonl
            │       │       ├── summary.json
            │       │       ├── video_turn_00_ego.mp4
            │       │       ├── video_combined_ego.mp4
            │       │       └── keyframes/
            │       ├── stage1_replay/
            │       ├── findings.md
            │       ├── task_analysis.md
            │       ├── fix_code.py
            │       ├── stage2_heldout/
            │       └── evosearch/
            │           ├── iter_00/
            │           ├── iter_01/
            │           └── evosearch_best_code.py
            └── aggregate/
                ├── by_task.json
                ├── by_split.json
                ├── skill_transfer.json
                └── plots/
```

规则：

1. 目录中同时保存生成阶段的 base path 和实际 model-scoped path，或者干脆由 benchmark core 先计算最终路径后传给 native runner，禁止 runner 和 coordinator 各自插入一次 model 目录。
2. 每个 instance 只有一个明确的 artifact root；`trace`、视频、代码和 result 必须在同一 episode 目录。
3. 每个 trial 都要保存 per-turn 视频和 combined 视频；timeout/exception 也必须执行 best-effort finalization，并在 result 中记录视频是否完整。
4. 视频编码失败不能静默丢失，必须写入 `artifact_errors.jsonl`。
5. 所有 JSON/JSONL 写入使用临时文件 + atomic rename。
6. run manifest 固化任务文件 hash、scene hash、tool contract hash、模型参数、代码 commit 和环境版本。

---

## 7. 15 个任务的任务与实例设计

### 7.1 任务分组

建议将 15 个任务固定分成：

```text
Source/build tasks：task_01 ... task_09
Target/frozen tasks：task_10 ... task_15
```

前 9 个任务用于构建和验证 skill library；后 6 个任务只读取冻结后的 library，不得写回。

任务应覆盖不同能力族，而不是 15 个仅仅换物体名字的任务：

```text
定位与抓取：apple_plate、pick_object、place_object
拉/推/开合：open_airfryer、open_drawer、open_door
移动与接近：navigate_to_object、approach_obstacle
双臂协作：handover、two_arm_lift
姿态/狭窄空间：side_grasp、top_drawer、tight_clearance
复合任务：pick_and_place、open_then_retrieve、multi_stage_manipulation
```

最终的 15 个具体任务名称以 `robolab/tasks/*.py` 中真实存在的任务为准，不能在 manifest 中写不存在的 task。

### 7.2 实例切分

每个任务至少定义三类 instance：

```yaml
task_id: open_airfryer
task_file: robolab/tasks/open_airfryer.py
instances:
  debug:
    - id: open_airfryer__debug_001
      seed: 51001
      scene_variant: kitchen_a
    - id: open_airfryer__debug_002
      seed: 51002
      scene_variant: kitchen_b
  validation:
    - id: open_airfryer__validation_001
      seed: 52001
      scene_variant: kitchen_c
  heldout:
    - id: open_airfryer__heldout_001
      seed: 10001
      scene_variant: kitchen_d
```

当前任务没有随机化，只有固定 instance `[1]`。在随机化实现完成前，必须如实报告为：

```text
repeated-instance robustness
```

而不能报告为：

```text
held-out seed generalization
```

如果暂时无法实现几何随机化，至少应为同一任务制作多个显式 scene variant，并在 manifest 中固化其 hash；不能把相同场景重复 15 次当作泛化实验。

### 7.3 推荐规模

正式论文实验可以采用：

```text
每 task：
  debug      10–15 instances
  validation 5 instances
  heldout    20–50 instances
```

资源不足时可以分阶段：

```text
开发验收：debug 3 + validation 1 + heldout 3
论文主实验：debug 10 + validation 5 + heldout 20
高置信版本：debug 15 + validation 5 + heldout 50
```

但开发验收的输出必须明确标记为 smoke/mini protocol，不能与正式结果混在一起。

---

## 8. ASPIRE 完整 protocol engine

### 8.1 Baseline protocol

用于 CaP-X 与 ASPIRE 的公平单次基线：

```text
每 task、每 instance：
  reset(seed)
  生成一个初始程序
  执行 native trial
  保存完整 artifact
  环境 evaluator 给出成功/失败
```

ASPIRE 的 baseline 仍然可以有原生 multi-turn regeneration，但必须单独记录：

```text
initial code blocks
regeneration count
finish count
tool calls
wall-clock
```

不能把 multi-turn regeneration 误称为任务级 Fix Loop。

### 8.2 Fix Loop protocol

对每个 source task 执行：

```text
Stage 1: debug
  Actor 读取任务说明、已有 skill 和初始观察
  生成 P0
  在 debug instances 执行 P0
  读取 trace/keyframes/summary
  形成 failure hypothesis
  修改为 P1/fix_code.py
  重放到剩余 debug instances
  达到预算或收敛

Coordinator barrier
  读取 findings.md
  审核是否 generalizable
  写 promotion ledger
  生成不可变 library snapshot

Stage 2: held-out
  代码冻结
  仅在 held-out instances 一次性执行
  不允许用 held-out 结果继续修改
```

必须保存：

```text
task_analysis.md
findings.md
fix_code.py
stage1_replay/
stage2_heldout/
stage2_summary.json
```

### 8.3 Evolutionary Search protocol

对低于阈值的 task 启动 Evolutionary Search：

```text
Generation 0:
  candidate_A ... candidate_K
  每个 candidate 在同一组 debug instances 执行
  所有 candidate 完成后才排名

Generation 1:
  top survivors + failure hypotheses + task_analysis
  生成新候选
  再次并行执行

停止条件：
  达到成功率阈值
  或 generation/token/time budget 耗尽

最后：
  validation selection
  固定 evosearch_best_code.py
  held-out evaluation
```

核心要求：

- generation 之间有 barrier；
- 同一 generation 的 candidate 不可读取尚未完成 candidate 的结果；
- candidate-specific hack 不得直接进入 shared skill；
- 选择依据必须使用结构化 success/efficiency 指标，而不是文件更新时间；
- 所有 candidate 的 prompt、程序、trace 和 result 都要保存。

并行不是逻辑正确性的必要条件，但必须是 scheduler 的可选执行策略：

```text
parallelism=1：顺序、最易复现
parallelism=N：候选/任务在独立 GPU/进程并行
```

协议语义不因并行度改变。

### 8.4 Skill build / transfer protocol

前 9 个 source task 使用 chunk barrier：

```text
Chunk 0：task_01 ... task_03
  并行执行 Stage 1
  等待全部返回
  Coordinator 审核 findings
  生成 library-N1

Chunk 1：task_04 ... task_06
  读取 library-N1
  不读取同一 chunk 尚未提交的 skill
  完成后生成 library-N2

Chunk 2：task_07 ... task_09
  读取 library-N2
  完成后生成 library-N3

冻结 library-N3
  禁止任何 target task 写回

task_10 ... task_15
  只读取 library-N3
  运行 frozen transfer/held-out eval
```

chunk 大小可以是 1 或 3/5，但必须在报告中写清楚。若希望严格模拟“每个任务完成后立即可见”，使用 `chunk_size=1`；若希望模拟原版分布式 build，则使用固定 chunk，并在 chunk barrier 后统一 promotion。

Skill admission 不应只依赖“某个成功代码中出现了函数”。建议记录：

```json
{
  "skill_id": "robust_horizontal_pull",
  "source_task": "open_airfryer",
  "failure_signature": "repeated IK/planning failure at handle approach",
  "strategy": "recompute approach direction and retry collision-free pull",
  "evidence": {
    "debug_success_rate": 0.8,
    "validation_success_rate": 0.6,
    "instances": ["..."],
    "artifact_paths": ["..."]
  },
  "generalizable": true,
  "promoted": true,
  "library_version": "N3"
}
```

target 评测完成后不得修改 `library-N3`；所有 target 结果必须记录 `skill_snapshot_in`。

---

## 9. Coordinator 与 scheduler 设计

### 9.1 Coordinator 的职责

Coordinator 只做任务级工作，不做机器人控制：

```text
读取 manifest
建立 run_id 和状态机
分配 task/instance/stage
租用 GPU/worker
等待 stage barrier
读取结构化结果和 findings
更新 skill snapshot
调度下一 stage
写 campaign_state 和 campaign_summary
```

Coordinator 不应：

- 直接调用 `move_hand`；
- 读取 USD ground truth；
- 通过 trial 文件名猜成功；
- 在 held-out 失败后偷偷修改代码；
- 混用不同 Agent 的 tool profile。

### 9.2 Worker 的职责

一个 worker 是一个隔离的 benchmark process：

```text
worker = environment + one AgentBackend + one stage config
```

worker 必须把所有结果通过 `EpisodeResult` 返回，并将 artifact 写入 coordinator 指定的 immutable episode root。

ASPIRE Actor 可以是：

- 当前进程内的 model query；
- 独立 subprocess；
- 外部 Agent/Claude worker；
- 远程服务。

只要输出满足 `ActorResult` contract，Coordinator 不依赖其内部实现。

### 9.3 GPU/并行策略

建议使用显式 GPU lease：

```text
GPU 0: coordinator/lightweight aggregation
GPU 1..N: trial workers or candidate workers
```

每个 worker 的 lease 记录：

```json
{
  "worker_id": "w03",
  "gpu": 3,
  "task_id": "open_drawer",
  "stage": "iter_01_candidate_04",
  "started_at": "...",
  "pid": 12345
}
```

并行调度只发生在安全边界：

- 不同 task 可以并行，但同一 snapshot chunk 内不能互相看到未提交 skill；
- 同一 generation 的 candidate 可以并行，但必须等待整代完成后 selection；
- Stage 2 不得与仍会修改 library 的 Stage 1 混跑；
- 同一个 GPU 同一时刻只能有一个重型 Isaac worker，除非明确验证显存和性能隔离。

---

## 10. CaP-X 与 ASPIRE 如何共享 benchmark core

统一 CLI 建议：

```bash
python -m benchmark.cli run \
  --agent capx \
  --protocol baseline \
  --manifest manifests/tasks_15.yaml \
  --experiment capx_baseline_v1

python -m benchmark.cli run \
  --agent aspire \
  --protocol aspire_fix_loop \
  --manifest manifests/tasks_15.yaml \
  --experiment aspire_fix_v1

python -m benchmark.cli run \
  --agent aspire \
  --protocol aspire_evosearch \
  --manifest manifests/tasks_15.yaml \
  --experiment aspire_evo_v1

python -m benchmark.cli run \
  --agent aspire \
  --protocol aspire_skill_build_transfer \
  --manifest manifests/tasks_15.yaml \
  --experiment aspire_skill_v1
```

内部适配关系：

```text
benchmark.cli
  → ProtocolEngine
      → Scheduler
          → AgentBackend
              → TrialAdapter
                  → RoboLab EnvironmentAdapter
```

CaP-X 和 ASPIRE 共享：

- task manifest；
- instance split；
- RoboLab task loader；
- tool registry 和 contract；
- episode result schema；
- timeout/termination 分类；
- video/trace artifact writer；
- aggregate metrics。

两者不共享：

- program generation prompt；
- multi-turn policy；
- coordinator/actor 逻辑；
- repair/evolution/skill policy。

这样才能比较“agent architecture 的差异”，而不是比较两套不一致的评测器。

---

## 11. 推荐的实验矩阵

### 实验 A：单任务 baseline

目的：测量不演化时的初始能力。

```text
Cap-X baseline：15 tasks × heldout/eval instances
ASPIRE baseline：15 tasks × 相同 instances，允许 native multi-turn，但不更新 skill
```

指标：

- task success rate；
- episode success rate；
- average reward；
- attempts/regenerations/code blocks；
- tool calls；
- elapsed time；
- timeout/error rate。

### 实验 B：任务内 Fix Loop

目的：测量失败诊断和修复能力。

```text
15 tasks 或预筛选低成功率 tasks
debug instances → fix loop
heldout instances → frozen Stage 2
```

核心比较：

```text
ASPIRE baseline vs ASPIRE fix loop
```

### 实验 C：Evolutionary Search

目的：测量多候选策略竞争是否优于单路径修复。

建议起始配置：

```yaml
population_size: 4
max_generations: 3
debug_instances: 5
validation_instances: 3
heldout_instances: 10
parallelism: 1  # 先保证正确性，再改为多 GPU
```

比较：

```text
single fix loop
vs
evolutionary search
```

### 实验 D：9→6 Skill Build/Transfer

目的：验证跨任务 skill 累积和冻结后泛化。

流程：

```text
source task_01..task_09
  每个 task 完成 Stage 1/必要的 validation
  Coordinator 审核并提交 snapshot

冻结 snapshot-N9

target task_10..task_15
  只读取 snapshot-N9
  不写回 library
  在 held-out instances 测试
```

必须比较：

```text
target zero-shot without skills
vs
target with frozen snapshot-N9
```

### 实验 E：Skill ablation

至少做：

```text
N0：无 skill
N3：前三个 source task 后
N6：六个 source task 后
N9：九个 source task 后
```

后 6 个 target task 使用相同实例重复评测，画 success rate / attempts / tool calls 随 library size 的曲线。

### 实验 F：公平性与组件消融

建议增加：

- 相同初始 prompt、不同 protocol；
- 相同 tool API、不同 agent；
- 不使用 skill retrieval；
- 只 retrieval、不允许 skill write；
- 不使用 Evolutionary Search；
- 并行度 1 vs 并行度 N；
- 相同模型 token budget 的总预算比较。

---

## 12. 指标定义

### 12.1 任务完成指标

```text
episode_success = task_completed == true
task_success_rate = successful episodes / episodes
macro_task_success = mean(task_success_rate over tasks)
```

不能用：

```text
subprocess returncode
sandboxrc
agent FINISH
文件存在
```

替代环境成功判定。

### 12.2 自进化指标

对同一个 task 比较 baseline 与 evolved：

```text
Δsuccess_rate
Δattempts_to_success
Δregenerations
Δtool_calls
Δwall_clock
```

建议定义 `attempts_to_success` 为达到第一次成功所需的完整 trial/程序代数，而不是单个 `move_hand` 调用次数。

### 12.3 Skill 指标

每个 skill 必须记录：

```text
extracted
admitted
promoted
retrieved
actually referenced/used
target tasks using it
source evidence
```

尤其要区分：

```text
skill path loaded
vs
non-empty skill injected
vs
agent code actually referenced skill
vs
skill caused measurable improvement
```

### 12.4 泛化指标

对 target task 报告：

```text
zero-shot success rate
frozen-library success rate
transfer gain
per-task gain
per-skill usage
heldout-only confidence interval
```

不能把 debug 实例上的提升当成 held-out 泛化。

---

## 13. 迁移实施计划

### Phase 0：修复当前基础错误

在任何完整实验前必须完成：

1. 统一 coordinator 与 native runner 的最终 output root，修复 `stage1_code: null` 和 `_has_success()` 错误路径。
2. 让每个 native trial 返回结构化 `EpisodeResult`，显式给出 `termination`、`task_completed`、`timeout`。
3. 将 `trace.jsonl`、summary、code、per-turn video、combined video 统一放进 episode artifact root。
4. timeout/exception 也执行视频 finalization，并写 artifact completeness 状态。
5. 写 `campaign_summary.json`，统计 task/stage/instance/skill 级结果。
6. 每个 run 使用 timestamp root，并将 manifest/config/hash 固化。
7. 增加单元测试，覆盖成功、agent finish、timeout、tool exception、路径发现、空 skill 和非空 skill。

### Phase 1：建立 Benchmark Core contract

新增：

```text
benchmark/schema.py
benchmark/env_api.py
benchmark/episode.py
benchmark/artifacts.py
benchmark/results.py
```

先把 CaP-X 当前结果迁移到统一 schema；不改变 CaP-X 的 tool implementation 和行为。

验收：

```text
Cap-X 既有测试全部通过
Cap-X 与新 core 的 success/reward/video/trace 数值一致
```

### Phase 2：把 ASPIRE native trial 包装成 TrialAdapter

`policies/aspire_family/evaluate.py` 只保留：

- 注册 RoboLab env；
- 注册 RoboLab tool API；
- 构造 ASPIRE native config；
- 调用 native trial；
- 将 native summary 转为 `EpisodeResult`。

它不再负责：

- campaign state；
- task queue；
- skill promotion；
- evolution selection。

### Phase 3：实现 Fix Loop Protocol

新增 `protocols/aspire_fix_loop.py`：

- Stage 1 actor job；
- debug replay；
- findings/task_analysis 检查；
- Coordinator promotion gate；
- Stage 2 held-out frozen evaluation；
- 完整状态机和 resume。

先用 3 个任务、每 task 3 个 debug + 3 个 held-out 验证状态机，再扩展到 15 个任务。

### Phase 4：实现 Skill Store 和 9→6 transfer

新增：

```text
skills/schema.py
skills/store.py
skills/extractor.py
skills/reviewer.py
skills/retriever.py
protocols/aspire_skill_build.py
protocols/aspire_transfer.py
```

需要同时保留两种来源：

- 原版 findings/markdown skill 语义；
- 当前 runtime JSON skill helper 的兼容读取。

但实验报告必须明确使用哪一种，不得把二者混为同一个结果。

### Phase 5：实现 Evolutionary Search

新增 `protocols/aspire_evosearch.py`：

- candidate manifest；
- candidate worker；
- generation barrier；
- leaderboard；
- selection；
- validation selection；
- held-out freeze；
- `evosearch_best_code.py`。

先 `population_size=2, generations=1` 做逻辑验收，再扩大到正式预算。

### Phase 6：并行和远程 Agent

最后再加入：

- 多 GPU worker；
- 远程 Actor/模型服务；
- coordinator restart/resume；
- worker heartbeat；
- stale lease recovery；
- 并行视频/trace 压力测试。

并行化不能先于结果 contract 和 barrier 正确性，否则只会把错误并行放大。

---

## 14. “完整 ASPIRE 已打通”的验收标准

只有同时满足以下条件，才能在论文中称为完整 ASPIRE protocol：

### Trial 层

- [ ] ASPIRE native trial 可在 RoboLab 任务上执行；
- [ ] tool API 来自项目统一 registry；
- [ ] success 由 RoboLab task evaluator 判定；
- [ ] success/failure/finish/timeout/error 分类明确；
- [ ] 每个 trial 有 code、responses、trace、summary、per-turn video、combined video；
- [ ] timeout trial 也有完整性状态。

### Fix Loop 层

- [ ] 有真实 debug instances；
- [ ] 有 `task_analysis.md` 和 failure hypothesis；
- [ ] 有 `fix_code.py`；
- [ ] 有固定程序 replay；
- [ ] 有独立 held-out instances；
- [ ] Stage 2 期间代码和 skill library 冻结；
- [ ] Stage 2 失败不会反向调参。

### Evolutionary Search 层

- [ ] 有多个 candidate；
- [ ] 有 generation barrier；
- [ ] 有 leaderboard 和 selection；
- [ ] 有淘汰 hypothesis 记录；
- [ ] 有固定的 best code；
- [ ] 有 held-out validation。

### Skill 层

- [ ] source task 成功后产生 findings/evidence；
- [ ] Coordinator 执行 admission gate；
- [ ] 有 promotion ledger；
- [ ] snapshot-N0/N1/... 内容可比较；
- [ ] target prompt 看到非空 promoted skills；
- [ ] 记录 agent 是否真正引用 skill；
- [ ] target 阶段冻结 library，不写回。

### Benchmark 层

- [ ] 15 个任务由一个 manifest 管理；
- [ ] 前 9 个 source、后 6 个 target 明确；
- [ ] debug/validation/held-out instance 分离；
- [ ] 每个 run 有 timestamp、config、环境和代码 hash；
- [ ] CaP-X 和 ASPIRE 使用同一任务、实例、success evaluator 和结果 schema；
- [ ] 可从任意中断点安全 resume；
- [ ] 有 campaign-level summary 和可复现聚合脚本。

如果只满足 trial 层，应该称为：

```text
ASPIRE native execution integration
```

如果满足 trial + campaign snapshot，但没有修复/验证/skill evidence，应该称为：

```text
ASPIRE campaign orchestration smoke test
```

只有全部层级满足，才可以称为：

```text
complete ASPIRE skill evolution / transfer evaluation
```

---

## 15. 推荐的第一条落地路径

不要直接把当前 3-task campaign 扩展成 15-task。推荐按以下顺序：

```text
1. 修复 output root 和成功检测
2. 用一个已知可成功的 oracle/scripted task 验证 native trial + artifact
3. 用一个 task 验证 ASPIRE Stage 1 → replay → Stage 2
4. 用两个 source task 验证非空 skill snapshot 和 prompt retrieval
5. 用一个 target task 验证 frozen transfer 不写回 library
6. 用两个 candidate、两代验证 Evolutionary Search 状态机
7. 用 3 tasks 运行完整 mini campaign
8. 扩展到 9 source + 6 target
9. 最后增加多 GPU 并行
```

每一步都必须先检查结构化 `EpisodeResult` 和 artifact completeness，再进入下一层。不能因为出现了 `snapshot-N1.json`、`leaderboard.json` 或某个 mp4 文件，就直接宣布对应组件已经生效。

最终要证明的不是“目录里有 ASPIRE 名字”，而是以下因果链真实成立：

```text
失败 trace
  → agent diagnosis
  → generalizable repair
  → debug/validation evidence
  → coordinator admission
  → immutable skill snapshot
  → later agent retrieval/use
  → held-out transfer gain
```

这条因果链成立之后，才有资格用实验结果讨论 ASPIRE 的自进化能力、skill 累积和跨任务泛化。

